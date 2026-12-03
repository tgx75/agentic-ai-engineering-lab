"""Candidate memory extraction interfaces and a conservative deterministic extractor."""

from dataclasses import dataclass
import json
import re
from typing import Protocol, Sequence

from pydantic import BaseModel, ConfigDict, Field, JsonValue, ValidationError, field_validator

from .schemas.memory_schema import Memory, MemoryScope, MemorySource, MemoryType
from .schemas.message_schema import Message, MessageRole


@dataclass(frozen=True)
class MemoryCandidate:
    memory: Memory
    source: MemorySource
    scope_hint: MemoryScope = MemoryScope.CONVERSATION

    def __post_init__(self) -> None:
        # Scope hints describe semantic ownership; they do not grant write access.
        value = self.scope_hint
        if isinstance(value, str) and value.upper() in MemoryScope.__members__:
            value = MemoryScope[value.upper()]
        object.__setattr__(self, "scope_hint", MemoryScope(value))


class MemoryExtractor(Protocol):
    def extract(self, messages: Sequence[Message], *, scope_type: MemoryScope,
                scope_id: str) -> list[MemoryCandidate]: ...


def _eligible_memory_messages(messages: Sequence[Message]) -> list[Message]:
    return [
        message for message in messages
        if message.role is MessageRole.USER
        or (message.role is MessageRole.ASSISTANT
            and message.metadata.get("user_confirmed_memory") is True)
    ]


class RuleBasedMemoryExtractor:
    """Extract only explicit, user-authored preference or save requests."""

    _user_identity_pattern = re.compile(
        r"\b(?:my\s+(?:name|role|job|profession)\s+is|i\s+work\s+as)\s+.+|"
        r"\bi\s+am\s+(?:a|an)\s+.+|\bi'm\s+(?:a|an)\s+.+|"
        "\u6211(?:\u7684\u540d\u5b57\u662f|\u53eb|\u662f)\\s*[^\uff0c\u3002\uff01\uff1f]+",
        re.IGNORECASE,
    )
    _project_scope_markers = (
        "project context:", "project background:", "my project", "our project",
        "for this project", "this project", "for the project", "project decision:",
    )
    _task_scope_markers = (
        "task context:", "task background:", "this task", "for this task",
        "for the task", "task decision:",
    )
    _english_typed_markers = (
        (("project background:", "project context:", "our project is about",
          "my project is about", "this project is about"), MemoryType.PROJECT_CONTEXT),
        (("task background:", "task context:", "this task requires",
          "this task involves"), MemoryType.TASK_CONTEXT),
        (("the decision is", "we decided", "project decision:", "task decision:"), MemoryType.DECISION),
    )

    _preference_markers = ("我偏好", "我喜欢", "我更喜欢", "我的偏好是", "i now prefer", "i prefer", "i like")
    _save_markers = ("请记住", "记住", "保存这个事实", "please remember", "remember that")
    _typed_markers = (
        (("项目背景是", "项目背景：", "project context:", "my project is about", "our project is about", "my project focuses on"), MemoryType.PROJECT_CONTEXT),
        (("本任务要求", "任务背景：", "task context:"), MemoryType.TASK_CONTEXT),
        (("我们决定", "最终决策是", "the decision is"), MemoryType.DECISION),
    )

    def extract(self, messages: Sequence[Message], *, scope_type: MemoryScope,
                scope_id: str) -> list[MemoryCandidate]:
        candidates = []
        for message in _eligible_memory_messages(messages):
            text = message.content.strip()
            lowered = text.casefold()
            if any(marker in lowered for marker in (
                "please forget that i prefer", "forget that i prefer",
                "please forget my preference", "i no longer prefer",
            )):
                continue
            memory_type = None
            for marker in self._preference_markers:
                if marker.casefold() in lowered:
                    memory_type = MemoryType.USER_PREFERENCE
                    text = text[lowered.index(marker.casefold()) + len(marker):].strip(" ：:，,。.")
                    break
            if memory_type is None:
                for markers, typed in self._typed_markers:
                    marker = next((marker for marker in markers if marker.casefold() in lowered), None)
                    if marker is not None:
                        memory_type = typed
                        text = text[lowered.index(marker.casefold()) + len(marker):].strip(" ：:，,。.")
                        break
            if memory_type is None:
                for markers, typed in self._english_typed_markers:
                    marker = next((marker for marker in markers if marker in lowered), None)
                    if marker is not None:
                        memory_type = typed
                        text = text[lowered.index(marker) + len(marker):].strip(" \t:,.\u3002")
                        break
            if memory_type is None:
                for marker in self._save_markers:
                    if marker.casefold() in lowered:
                        memory_type = MemoryType.FACT
                        text = text[lowered.index(marker.casefold()) + len(marker):].strip(" ：:，,。.")
                        break
            if memory_type is None and self._user_identity_pattern.search(message.content):
                memory_type = MemoryType.FACT
                text = message.content.strip()
            if not memory_type or not text:
                continue
            if memory_type is MemoryType.PROJECT_CONTEXT:
                text = f"Project context: {text}"
            scope_hint = MemoryScope.CONVERSATION
            if memory_type is MemoryType.USER_PREFERENCE or self._user_identity_pattern.search(message.content):
                scope_hint = MemoryScope.USER
            elif memory_type is MemoryType.PROJECT_CONTEXT or any(
                marker in lowered for marker in self._project_scope_markers
            ):
                scope_hint = MemoryScope.PROJECT
            elif memory_type is MemoryType.TASK_CONTEXT or any(
                marker in lowered for marker in self._task_scope_markers
            ):
                scope_hint = MemoryScope.TASK
            candidate = Memory(scope_type=scope_type, scope_id=scope_id, memory_type=memory_type,
                               content=text, confidence=0.95,
                               metadata={"extraction_method": "explicit_rule"})
            source = MemorySource(conversation_id=message.conversation_id,
                                  message_id=message.message_id, excerpt=message.content[:2000])
            candidates.append(MemoryCandidate(candidate, source, scope_hint))
        return candidates


class MemoryExtractionError(ValueError):
    """Injected LLM returned malformed or ungrounded candidate data."""


class _LLMCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_message_id: str = Field(min_length=1)
    memory_type: MemoryType
    scope_hint: MemoryScope
    content: str = Field(min_length=1, max_length=4000)
    confidence: float = Field(ge=0.0, le=1.0)
    metadata: dict[str, JsonValue] = Field(default_factory=dict)

    @field_validator("scope_hint", mode="before")
    @classmethod
    def normalize_scope_hint(cls, value):
        if isinstance(value, str) and value.upper() in MemoryScope.__members__:
            return MemoryScope[value.upper()]
        return value


class _LLMExtractionPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    candidates: list[_LLMCandidate] = Field(default_factory=list)


class LLMMemoryExtractor:
    """Provider-neutral adapter around a client exposing chat_completion()."""

    def __init__(self, llm_client):
        self.llm_client = llm_client

    def extract(self, messages: Sequence[Message], *, scope_type: MemoryScope,
                scope_id: str) -> list[MemoryCandidate]:
        eligible_messages = _eligible_memory_messages(messages)
        if not eligible_messages:
            return []
        source_map = {message.message_id: message for message in eligible_messages}
        payload = [{"message_id": message.message_id, "role": message.role.value,
                    "content": message.content} for message in eligible_messages]
        prompt = (
            "Extract only explicitly stated, durable preferences, project/task context, facts, or decisions. "
            "Do not infer facts. Each candidate must cite a source_message_id from the supplied messages. "
            "Each candidate must include scope_hint: USER, PROJECT, TASK, or CONVERSATION. "
            "Infer the hint from the cited source; use CONVERSATION if ownership is unclear. "
            "scope_hint is semantic intent only, not storage authorization. Never return scope_id. "
            "Return JSON exactly as {\"candidates\":[{\"source_message_id\":\"...\","
            "\"memory_type\":\"user_preference|project_context|task_context|fact|decision\","
            "\"scope_hint\":\"USER|PROJECT|TASK|CONVERSATION\","
            "\"content\":\"...\",\"confidence\":0.0,\"metadata\":{}}]}. "
            "Return an empty candidates array when no durable explicit information exists."
        )
        try:
            response = self.llm_client.chat_completion([
                {"role": "system", "content": prompt},
                {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
            ], temperature=0.0)
            raw = getattr(response, "content", None)
            if not isinstance(raw, str):
                raise MemoryExtractionError("LLM extractor returned no text content")
            data = json.loads(raw)
            parsed = _LLMExtractionPayload.model_validate(data)
            output = []
            for candidate in parsed.candidates:
                source_message = source_map.get(candidate.source_message_id)
                if source_message is None:
                    raise MemoryExtractionError(
                        f"LLM cited unknown source message: {candidate.source_message_id}")
                memory = Memory(scope_type=scope_type, scope_id=scope_id,
                    memory_type=candidate.memory_type, content=candidate.content,
                    confidence=candidate.confidence, metadata=candidate.metadata)
                source = MemorySource(conversation_id=source_message.conversation_id,
                    message_id=source_message.message_id, excerpt=source_message.content[:2000])
                output.append(MemoryCandidate(memory, source, candidate.scope_hint))
            return output
        except MemoryExtractionError:
            raise
        except (json.JSONDecodeError, ValidationError, TypeError, ValueError) as exc:
            raise MemoryExtractionError(f"LLM memory extraction response is invalid: {exc}") from exc
        except Exception as exc:
            raise MemoryExtractionError("LLM memory extraction failed") from exc
