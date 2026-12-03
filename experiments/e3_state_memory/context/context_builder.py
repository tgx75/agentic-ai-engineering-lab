"""Load persisted conversation history and build an LLM-ready snapshot."""

from typing import Sequence

from ..schemas.memory_schema import MemoryScope
from ..schemas.context_schema import ContextMessage
from ..schemas.message_schema import MessageRole
from .context_manager import ContextManager


class ContextBuilder:
    def __init__(self, conversation_manager, context_manager: ContextManager):
        self.conversations = conversation_manager
        self.context = context_manager

    def build_context(self, conversation_id: str, current_user_message: str, *, token_budget: int,
                      system_instructions: str | None = None, strategy=None,
                      memory_retriever=None, memory_scope_type=None, memory_scope_id: str | None = None,
                      memory_scopes: Sequence[tuple[MemoryScope, str]] | None = None,
                      memory_top_k: int = 5, current_message_id: str | None = None):
        conversation = self.conversations.get_conversation(conversation_id)
        if conversation is None: raise KeyError(conversation_id)
        history = [self.context_message(m) for m in self.conversations.get_messages(conversation_id)
                   if m.message_id != current_message_id]
        stored_summary = conversation.metadata.get("e3_summary")
        if stored_summary is not None and not isinstance(stored_summary, str):
            raise ValueError("Stored e3_summary must be a string")
        current = ContextMessage(role=MessageRole.USER.value, content=current_user_message)
        systems = [ContextMessage(role="system", content=system_instructions)] if system_instructions else []
        if strategy is not None and strategy.name != "summary_recent":
            stored_summary = None
        relevant_memories = []
        memory_sources: dict[str, list[dict[str, str | None]]] = {}
        if memory_retriever is not None:
            scopes = list(memory_scopes or ())
            if memory_scope_type is not None or memory_scope_id is not None:
                if memory_scope_type is None or not memory_scope_id:
                    raise ValueError("memory_scope_type and memory_scope_id must be supplied together")
                legacy_scope = (MemoryScope(memory_scope_type), memory_scope_id)
                if legacy_scope not in scopes:
                    scopes.append(legacy_scope)
            if not scopes:
                raise ValueError("Explicit memory_scope_type and memory_scope_id are required for memory context")
            if memory_top_k < 0:
                raise ValueError("memory_top_k must be non-negative")
            found = {}
            for scope_type, scope_id in dict.fromkeys(scopes):
                response = memory_retriever.retrieve(current_user_message, top_k=memory_top_k,
                    scope_type=scope_type, scope_id=scope_id)
                for result in response.results:
                    found.setdefault(result.memory_id, result)
            ordered = sorted(found.values(), key=lambda result: (
                result.bm25_score is None,
                result.bm25_score if result.bm25_score is not None else 0.0,
                -result.created_at.timestamp(),
            ))[:memory_top_k]
            relevant_memories = [result.memory for result in ordered]
            memory_sources = {
                result.memory_id: [
                    {"conversation_id": source.conversation_id, "message_id": source.message_id}
                    for source in result.sources
                ]
                for result in ordered
            }
        snapshot = self.context.build_context(conversation_id, history, current_message=current,
                    token_budget=token_budget, system_messages=systems,
                    summary=stored_summary, strategy=strategy, relevant_memories=relevant_memories)
        if memory_sources:
            attributes = dict(snapshot.metadata.attributes)
            attributes["memory_sources"] = memory_sources
            snapshot.metadata = snapshot.metadata.model_copy(update={"attributes": attributes})
        return snapshot

    @staticmethod
    def context_message(message):
        metadata = dict(message.metadata)
        tool_calls = metadata.get("tool_calls")
        if tool_calls:
            metadata["tool_calls"] = tool_calls
        return ContextMessage(role=message.role.value, content=message.content,
                              message_id=message.message_id, metadata=metadata)
