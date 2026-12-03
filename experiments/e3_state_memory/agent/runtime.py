"""Orchestrate E1 tools, E2 plans, and E3 conversation/context/memory services."""

import json
import logging
import re
import threading
from datetime import datetime, timezone
from typing import Callable

from pydantic import ValidationError

from ...e1_tool_calling.registry import build_default_registry
from ...e2_planning_execution.execution_engine import ExecutionEngine
from ...e2_planning_execution.planner import (
    PlannerError,
    PlannerResponseError,
    PlannerValidationError,
    TaskPlanner,
)
from ...e2_planning_execution.task_schema import TaskPlan
from ..context.context_builder import ContextBuilder
from ..conversation.conversation_manager import ConversationManager
from ..memory_extractor import LLMMemoryExtractor, MemoryCandidate
from ..memory_manager import MatchKind, MemoryManager, MemoryValidationError, SaveMemoryResult
from ..memory_retriever import MemoryRetriever
from ..schemas.context_schema import ContextMessage, ContextSnapshot
from ..schemas.conversation_schema import ConversationStatus
from ..schemas.memory_schema import Memory, MemoryScope, MemorySource, MemoryType
from ..schemas.message_schema import Message, MessageRole
from ..storage.database import Database
from ..storage.repositories import ExecutionRepository
from .adapters import AnswerGenerator, LLMAnswerGenerator, PlannerContextAdapter, snapshot_to_chat_messages, task_messages
from .models import AgentRuntimeConfig, AgentTurnResult, MemoryScopeGrant

logger = logging.getLogger(__name__)


class ResponseContextBudgetError(ValueError):
    """The current request and complete execution results cannot fit together."""


ConflictResolver = Callable[[SaveMemoryResult, str], str | None]


class AgentRuntime:
    """A dependency-injected memory-aware runtime with traceable turn persistence."""

    def __init__(self, *, conversations: ConversationManager, context_builder: ContextBuilder,
                 memory_manager: MemoryManager, memory_retriever: MemoryRetriever,
                 planner, execution_engine: ExecutionEngine, answer_generator: AnswerGenerator,
                 config: AgentRuntimeConfig | None = None,
                 conflict_resolver: ConflictResolver | None = None):
        self.conversations = conversations
        self.database: Database = conversations.database
        self.context_builder = context_builder
        self.memory_manager = memory_manager
        self.memory_retriever = memory_retriever
        self.planner = PlannerContextAdapter(planner)
        self.execution_engine = execution_engine
        self.answer_generator = answer_generator
        self.config = config or AgentRuntimeConfig()
        self.conflict_resolver = conflict_resolver
        self.execution_repository = ExecutionRepository(self.database)
        self._execution_lock = threading.RLock()

    @classmethod
    def from_deepseek(cls, database_path="data/agentic_lab.db", *,
                      config: AgentRuntimeConfig | None = None, llm_client=None,
                      conflict_resolver: ConflictResolver | None = None) -> "AgentRuntime":
        """Build a manual DeepSeek runtime; no client or database is created until called."""
        if llm_client is None:
            from common.llm_client import DeepSeekClient
            llm_client = DeepSeekClient()
        database = Database(database_path)
        registry = build_default_registry()
        conversations = ConversationManager(database)
        context_builder = ContextBuilder(
            conversations,
            _default_context_manager(),
        )
        memory_manager = MemoryManager(database, extractor=LLMMemoryExtractor(llm_client))
        return cls(
            conversations=conversations,
            context_builder=context_builder,
            memory_manager=memory_manager,
            memory_retriever=MemoryRetriever(database),
            planner=TaskPlanner(llm_client, registry),
            execution_engine=ExecutionEngine(registry),
            answer_generator=LLMAnswerGenerator(llm_client),
            config=config,
            conflict_resolver=conflict_resolver,
        )

    def create_conversation(self, title: str = "New Conversation", metadata: dict | None = None):
        return self.conversations.create_conversation(title=title, metadata=metadata)

    def run_turn(self, user_request: str, *, conversation_id: str | None = None,
                 title: str = "New Conversation", token_budget: int | None = None) -> AgentTurnResult:
        if not isinstance(user_request, str) or not user_request.strip():
            raise ValueError("user_request must be a non-empty string")
        if conversation_id is None:
            conversation = self.create_conversation(title=title)
            conversation_id = conversation.conversation_id
        else:
            conversation = self.conversations.get_conversation(conversation_id)
            if conversation is None:
                raise KeyError(conversation_id)
            if conversation.status is not ConversationStatus.ACTIVE:
                raise ValueError(f"Conversation {conversation_id} is {conversation.status.value} and read-only")

        user_message = self.conversations.add_message(
            conversation_id, MessageRole.USER, user_request.strip()
        )
        revoked_ids, revocation_error = self._apply_explicit_withdrawal(user_message, conversation_id)

        try:
            snapshot = self._build_context(user_message, conversation_id, token_budget)
        except Exception as exc:
            return self._finish_failed_turn(
                conversation_id, user_message, "context", exc,
                revoked_memories=revoked_ids, memory_extraction_error=revocation_error,
            )

        planning_notice = None
        try:
            plan = self.planner.plan(user_message.content, snapshot)
        except (PlannerValidationError, PlannerResponseError, ValidationError, TypeError) as exc:
            return self._finish_failed_turn(
                conversation_id, user_message, "planning", exc, snapshot=snapshot,
                revoked_memories=revoked_ids, memory_extraction_error=revocation_error,
            )
        except PlannerError as exc:
            # In E2's current contract, the unsupported-tool branch raises the
            # base PlannerError directly. Provider failures are chained from the
            # provider exception; malformed JSON and schema failures use typed
            # subclasses handled above. Keep this narrow so faults never become
            # successful conversational turns.
            if type(exc) is PlannerError and exc.__cause__ is None:
                plan = None
                planning_notice = str(exc)
            else:
                return self._finish_failed_turn(
                    conversation_id, user_message, "planning", exc, snapshot=snapshot,
                    revoked_memories=revoked_ids, memory_extraction_error=revocation_error,
                )
        except Exception as exc:
            return self._finish_failed_turn(
                conversation_id, user_message, "planning", exc, snapshot=snapshot,
                revoked_memories=revoked_ids, memory_extraction_error=revocation_error,
            )

        summary = None
        trace = None
        trace_data = None
        execution_success: bool | None = None
        if plan is not None:
            try:
                with self._execution_lock:
                    # ExecutionEngine.last_trace is mutable instance state; clear it
                    # before each call to prevent linking a previous turn's trace.
                    self.execution_engine.last_trace = None
                    summary = self.execution_engine.execute(plan, save_trace=False)
                    trace = self.execution_engine.last_trace
                if trace is not None and trace.plan_id == plan.plan_id and trace.completed_at:
                    trace_data = trace.to_dict()
                execution_success = bool(summary.get("success"))
            except Exception as exc:
                return self._finish_failed_turn(
                    conversation_id, user_message, "execution", exc, snapshot=snapshot,
                    plan=plan, revoked_memories=revoked_ids,
                    memory_extraction_error=revocation_error,
                )

        records = task_messages(plan, trace_data) if plan is not None and trace_data is not None else []
        response_snapshot = snapshot
        answer_messages = snapshot_to_chat_messages(snapshot)
        if planning_notice:
            answer_messages.insert(0, {
                "role": "system",
                "content": "No executable tool plan was produced. Answer conversationally from context; do not claim tools ran.",
            })
        generation_error = None
        try:
            if records:
                response_snapshot = self._build_response_context(snapshot, records, trace.trace_id)
                pending_id = trace.trace_id
                visible_snapshot = response_snapshot.model_copy(update={
                    "recent_messages": [
                        message for message in response_snapshot.recent_messages
                        if message.metadata.get("agent_runtime_pending_tool_group") != pending_id
                    ]
                })
                answer_messages = snapshot_to_chat_messages(visible_snapshot)
                # `task_record` is E3 persistence metadata, not a Chat Completions
                # message field. Keep the provider payload within its supported
                # message shape while persisting the richer audit record below.
                answer_messages.extend(
                    {key: value for key, value in record.items()
                     if key in {"role", "content", "tool_calls", "tool_call_id"}}
                    for record in records
                )
            if summary is not None:
                answer_messages.insert(0, {
                    "role": "system",
                    "content": "Execution summary: " + json.dumps(summary, ensure_ascii=False, default=str),
                })
            response = self.answer_generator.generate(answer_messages)
            status = "completed" if plan is not None else "completed_without_execution"
        except ResponseContextBudgetError as exc:
            generation_error = str(exc)
            response = "The tools ran, but their complete results could not fit the response context budget."
            status = "response_context_overflow"
        except Exception as exc:
            generation_error = str(exc)
            response = "I could not generate a final answer for this turn. The saved execution records show what completed."
            status = "response_generation_failed"
            logger.exception("Agent answer generation failed")
        if plan is not None and execution_success is False and status == "completed":
            status = "execution_completed_with_errors"

        assistant_metadata = {
            "agent_status": status,
            "execution_success": execution_success,
            "task_plan_id": plan.plan_id if plan else None,
            "trace_id": trace.trace_id if trace_data is not None else None,
            "failed_stage": "response_context" if status == "response_context_overflow" else (
                "response_generation" if generation_error else None
            ),
        }
        assistant_id = self._persist_success_group(
            conversation_id=conversation_id,
            user_message=user_message,
            records=records,
            response=response,
            assistant_metadata=assistant_metadata,
            plan=plan if trace_data is not None else None,
            trace=trace if trace_data is not None else None,
            link_status=("succeeded" if execution_success else "failed") if trace_data is not None else None,
        )

        created, updated, conflicts, extraction_error = self._extract_and_save(user_message)
        return AgentTurnResult(
            conversation_id=conversation_id,
            user_message_id=user_message.message_id,
            assistant_message_id=assistant_id,
            response=response,
            task_plan_id=plan.plan_id if plan else None,
            trace_id=trace.trace_id if trace_data is not None else None,
            execution_success=execution_success,
            context_token_usage=response_snapshot.estimated_tokens,
            context_token_budget=response_snapshot.token_budget,
            retrieved_memories=list(response_snapshot.relevant_memories),
            created_memories=created,
            updated_memories=updated,
            revoked_memories=revoked_ids,
            memory_conflicts=conflicts,
            execution_summary=summary,
            status=status,
            failed_stage=("response_context" if status == "response_context_overflow" else
                          "response_generation" if generation_error else None),
            error=generation_error or planning_notice,
            memory_extraction_error=extraction_error or revocation_error,
        )

    def _build_context(self, user_message: Message, conversation_id: str,
                       token_budget: int | None) -> ContextSnapshot:
        scopes = [(grant.scope_type, grant.scope_id) for grant in self.config.memory_scopes]
        scopes.append((MemoryScope.CONVERSATION, conversation_id))
        return self.context_builder.build_context(
            conversation_id,
            user_message.content,
            token_budget=self.config.token_budget if token_budget is None else token_budget,
            system_instructions=self.config.system_instructions,
            memory_retriever=self.memory_retriever,
            memory_scopes=scopes,
            memory_top_k=self.config.memory_top_k,
            current_message_id=user_message.message_id,
        )

    def _build_response_context(self, snapshot: ContextSnapshot, records: list[dict],
                                trace_id: str) -> ContextSnapshot:
        system = [message for message in snapshot.recent_messages if message.role == "system"]
        history = [message for message in snapshot.recent_messages if message.role != "system"]
        pending_group = []
        expected_calls: set[str] = set()
        for record in records:
            if record["role"] == "assistant":
                tool_calls = record["tool_calls"]
                expected_calls.update(str(call["id"]) for call in tool_calls)
                metadata = {"tool_calls": tool_calls, "agent_runtime_pending_tool_group": trace_id}
            else:
                metadata = {
                    "tool_call_id": record["tool_call_id"],
                    "agent_runtime_pending_tool_group": trace_id,
                }
            pending_group.append(ContextMessage(role=record["role"], content=record["content"], metadata=metadata))

        original_sources = snapshot.metadata.attributes.get("memory_sources", {})
        memories = list(snapshot.relevant_memories)
        for keep_count in range(len(memories), -1, -1):
            selected_memories = memories[:keep_count]
            candidate = self.context_builder.context.build_context(
                snapshot.conversation_id,
                [*history, *pending_group],
                current_message=snapshot.current_message,
                token_budget=snapshot.token_budget,
                system_messages=system,
                summary=snapshot.summary,
                relevant_memories=selected_memories,
            )
            call_ids: set[str] = set()
            result_ids: set[str] = set()
            for message in candidate.recent_messages:
                if message.metadata.get("agent_runtime_pending_tool_group") != trace_id:
                    continue
                calls = message.metadata.get("tool_calls", [])
                if isinstance(calls, list):
                    call_ids.update(str(call["id"]) for call in calls if isinstance(call, dict) and call.get("id"))
                tool_call_id = message.metadata.get("tool_call_id")
                if tool_call_id:
                    result_ids.add(str(tool_call_id))
            if call_ids == expected_calls and result_ids == expected_calls:
                attributes = dict(candidate.metadata.attributes)
                candidate_sources = {
                    memory.memory_id: original_sources[memory.memory_id]
                    for memory in selected_memories
                    if isinstance(original_sources, dict) and memory.memory_id in original_sources
                }
                if candidate_sources:
                    attributes["memory_sources"] = candidate_sources
                attributes["omitted_memory_count"] = (
                    snapshot.metadata.attributes.get("omitted_memory_count", 0)
                    + len(memories) - keep_count
                )
                candidate.metadata = candidate.metadata.model_copy(update={
                    "omitted_message_count": (
                        snapshot.metadata.omitted_message_count
                        + candidate.metadata.omitted_message_count
                    ),
                    "truncated": snapshot.metadata.truncated or candidate.metadata.truncated,
                    "attributes": attributes,
                })
                return candidate
        raise ResponseContextBudgetError(
            "Current request and complete tool-call/result group exceed the configured token budget"
        )

    def _persist_success_group(self, *, conversation_id: str, user_message: Message,
                               records: list[dict], response: str,
                               assistant_metadata: dict, plan: TaskPlan | None,
                               trace, link_status: str | None) -> str:
        """Persist all tool-call messages, final answer, and execution link atomically."""
        with self.database.transaction(immediate=True) as conn:
            conversation = conn.execute(
                "SELECT status FROM conversations WHERE conversation_id=?", (conversation_id,)
            ).fetchone()
            if conversation is None or conversation["status"] != ConversationStatus.ACTIVE.value:
                raise ValueError("Conversation became unavailable before turn persistence")
            sequence = conn.execute(
                "SELECT COALESCE(MAX(sequence_no)+1, 0) FROM messages WHERE conversation_id=?",
                (conversation_id,),
            ).fetchone()[0]
            assistant_id = ""
            for record in records:
                role = MessageRole(record["role"])
                metadata = {}
                if role is MessageRole.ASSISTANT:
                    metadata = {
                        "tool_calls": record["tool_calls"],
                        "agent_record_type": "tool_calls",
                        "e2_task": record["task_record"],
                    }
                elif role is MessageRole.TOOL:
                    metadata = {
                        "tool_call_id": record["tool_call_id"],
                        "agent_record_type": "tool_result",
                        "e2_task": record["task_record"],
                    }
                message = Message(
                    conversation_id=conversation_id,
                    sequence_no=sequence,
                    role=role,
                    content=record["content"],
                    metadata=metadata,
                )
                self.conversations.messages.add(message, conn=conn)
                sequence += 1
            assistant = Message(
                conversation_id=conversation_id,
                sequence_no=sequence,
                role=MessageRole.ASSISTANT,
                content=response,
                metadata=assistant_metadata,
            )
            self.conversations.messages.add(assistant, conn=conn)
            assistant_id = assistant.message_id
            conn.execute(
                "UPDATE conversations SET updated_at=? WHERE conversation_id=? AND status='active'",
                (datetime.now(timezone.utc).isoformat(), conversation_id),
            )
            if plan is not None and trace is not None and link_status is not None:
                self.execution_repository.link(
                    conversation_id, user_message.message_id, plan.plan_id,
                    trace.trace_id, link_status, conn=conn,
                )
        return assistant_id

    def _finish_failed_turn(self, conversation_id: str, user_message: Message,
                            stage: str, exc: Exception, *, snapshot: ContextSnapshot | None = None,
                            plan: TaskPlan | None = None, revoked_memories: list[str] | None = None,
                            memory_extraction_error: str | None = None) -> AgentTurnResult:
        error = f"{type(exc).__name__}: {exc}"
        response = f"I could not complete this turn during {stage}. The user request was saved."
        assistant = self.conversations.add_message(
            conversation_id, MessageRole.ASSISTANT, response,
            metadata={"agent_status": "failed", "failed_stage": stage,
                      "error": error, "task_plan_id": plan.plan_id if plan else None},
        )
        created, updated, conflicts, extraction_error = self._extract_and_save(user_message)
        return AgentTurnResult(
            conversation_id=conversation_id,
            user_message_id=user_message.message_id,
            assistant_message_id=assistant.message_id,
            response=response,
            task_plan_id=plan.plan_id if plan else None,
            execution_success=False if stage == "execution" else None,
            context_token_usage=snapshot.estimated_tokens if snapshot else None,
            context_token_budget=snapshot.token_budget if snapshot else None,
            retrieved_memories=list(snapshot.relevant_memories) if snapshot else [],
            created_memories=created,
            updated_memories=updated,
            revoked_memories=revoked_memories or [],
            memory_conflicts=conflicts,
            status="failed",
            failed_stage=stage,
            error=error,
            memory_extraction_error=extraction_error or memory_extraction_error,
        )

    def _extract_and_save(self, user_message: Message) -> tuple[list[str], list[str], list[str], str | None]:
        created: list[str] = []
        updated: list[str] = []
        conflicts: list[str] = []
        conversation_scope_id = user_message.conversation_id
        try:
            candidates = self.memory_manager.extract_memories(
                [user_message], scope_type=MemoryScope.CONVERSATION,
                scope_id=conversation_scope_id,
            )
            for candidate in candidates:
                if (candidate.source.conversation_id != user_message.conversation_id
                        or candidate.source.message_id != user_message.message_id):
                    raise MemoryValidationError(
                        "Extracted memory source must be the current user message"
                    )
                scoped = self._route_memory_candidate(candidate)
                result = self.memory_manager.save_memory(scoped.memory, scoped.source)
                if result.disposition == "needs_review":
                    resolution = (
                        self.conflict_resolver(result, user_message.content)
                        if self.conflict_resolver
                        else self._explicit_preference_update(result, user_message.content)
                    )
                    if resolution is None:
                        conflicts.extend(match.memory.memory_id for match in result.matches
                                         if match.kind is MatchKind.POTENTIAL_CONFLICT)
                        continue
                    resolved = self.memory_manager.resolve_conflicts(result, resolution=resolution)
                    if resolution == "update_existing":
                        updated.append(resolved.memory_id)
                    elif resolution == "keep_both":
                        created.append(resolved.memory_id)
                elif result.disposition in {"independent_created", "similar_saved_separately"}:
                    created.append(result.memory.memory_id)
            return created, updated, conflicts, None
        except Exception as exc:
            logger.exception("Long-term memory extraction or persistence failed")
            return created, updated, conflicts, f"{type(exc).__name__}: {exc}"

    @staticmethod
    def _explicit_preference_update(result: SaveMemoryResult, request: str) -> str | None:
        """Honor explicit preference-update language only for one related conflict."""
        explicit_update = any(phrase in request.casefold() for phrase in (
            "i now prefer", "i now like", "i changed my preference to",
        ))
        conflicts = [match for match in result.matches if match.kind is MatchKind.POTENTIAL_CONFLICT]
        if (explicit_update and result.memory.memory_type is MemoryType.USER_PREFERENCE
                and len(conflicts) == 1 and conflicts[0].similarity >= 0.2):
            return "update_existing"
        return None

    def _route_memory_candidate(self, candidate: MemoryCandidate) -> MemoryCandidate:
        desired = candidate.scope_hint
        intrinsic_scope = {
            MemoryType.USER_PREFERENCE: MemoryScope.USER,
            MemoryType.PROJECT_CONTEXT: MemoryScope.PROJECT,
            MemoryType.TASK_CONTEXT: MemoryScope.TASK,
        }.get(candidate.memory.memory_type)
        if intrinsic_scope is not None and desired is not intrinsic_scope:
            # A contradictory hint is not authority to move a typed preference
            # or project/task context into another shared scope.
            desired = MemoryScope.CONVERSATION
        if desired is MemoryScope.CONVERSATION:
            grant = None
            scope_type = MemoryScope.CONVERSATION
            scope_id = candidate.source.conversation_id
        else:
            matching_grants = [
                item for item in self.config.memory_scopes
                if item.scope_type is desired
            ]
            # Scope hints express intent, not permission. With no grant or an
            # ambiguous grant set, keep the candidate inside its source session.
            grant = matching_grants[0] if len(matching_grants) == 1 else None
            scope_type = grant.scope_type if grant else MemoryScope.CONVERSATION
            scope_id = grant.scope_id if grant else candidate.source.conversation_id
        data = candidate.memory.model_dump(mode="python")
        data.update(scope_type=scope_type, scope_id=scope_id)
        return MemoryCandidate(Memory.model_validate(data), candidate.source, desired)

    _withdrawal_patterns = (
        re.compile(r"^(?:please\s+)?forget\s+that\s+i\s+prefer\s+(.+?)[.!?]*$", re.I),
        re.compile(r"^(?:please\s+)?forget\s+my\s+preference\s+for\s+(.+?)[.!?]*$", re.I),
        re.compile(r"^i\s+no\s+longer\s+prefer\s+(.+?)[.!?]*$", re.I),
    )

    def _apply_explicit_withdrawal(self, user_message: Message,
                                   conversation_id: str) -> tuple[list[str], str | None]:
        target = None
        for pattern in self._withdrawal_patterns:
            match = pattern.match(user_message.content.strip())
            if match:
                target = match.group(1).strip()
                break
        if not target:
            return [], None
        scopes = [(grant.scope_type, grant.scope_id) for grant in self.config.memory_scopes]
        scopes.append((MemoryScope.CONVERSATION, conversation_id))
        source = MemorySource(conversation_id=conversation_id, message_id=user_message.message_id,
                              excerpt=user_message.content[:2000])
        revoked: list[str] = []
        try:
            for scope_type, scope_id in scopes:
                response = self.memory_retriever.retrieve(
                    target, top_k=max(self.config.memory_top_k, 10),
                    scope_type=scope_type, scope_id=scope_id,
                    memory_type=MemoryType.USER_PREFERENCE,
                )
                normalized_target = " ".join(target.casefold().split()).rstrip(".,!?;:")
                for item in response.results:
                    normalized_content = " ".join(item.content.casefold().split()).rstrip(".,!?;:")
                    if normalized_content == normalized_target and self.memory_manager.withdraw_memory(item.memory_id, source):
                        revoked.append(item.memory_id)
            return revoked, None
        except Exception as exc:
            logger.exception("Explicit memory withdrawal failed")
            return revoked, f"{type(exc).__name__}: {exc}"


def _default_context_manager():
    from ..context.context_manager import ContextManager
    from ..context.token_counter import ApproximateTokenCounter
    return ContextManager(ApproximateTokenCounter())
