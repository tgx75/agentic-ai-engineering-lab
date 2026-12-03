"""Candidate memory extraction interfaces and a conservative deterministic extractor."""

from dataclasses import dataclass
import json
from typing import Protocol, Sequence

from pydantic import BaseModel, ConfigDict, Field, JsonValue, ValidationError

from .schemas.memory_schema import Memory, MemoryScope, MemorySource, MemoryType
from .schemas.message_schema import Message, MessageRole


@dataclass(frozen=True)
class MemoryCandidate:
    memory: Memory
    source: MemorySource


class MemoryExtractor(Protocol):
    def extract(self, messages: Sequence[Message], *, scope_type: MemoryScope,
                scope_id: str) -> list[MemoryCandidate]: ...


class RuleBasedMemoryExtractor:
    """Extract only explicit, user-authored preference or save requests."""

    _preference_markers = ("我偏好", "我喜欢", "我更喜欢", "我的偏好是", "i prefer", "i like")
    _save_markers = ("请记住", "记住", "保存这个事实", "please remember", "remember that")
    _typed_markers = (
        (("项目背景是", "项目背景：", "project context:"), MemoryType.PROJECT_CONTEXT),
        (("本任务要求", "任务背景：", "task context:"), MemoryType.TASK_CONTEXT),
        (("我们决定", "最终决策是", "the decision is"), MemoryType.DECISION),
    )

    def extract(self, messages: Sequence[Message], *, scope_type: MemoryScope,
                scope_id: str) -> list[MemoryCandidate]:
        candidates = []
        for message in messages:
            explicitly_confirmed_assistant = (
                message.role == MessageRole.ASSISTANT
                and message.metadata.get("user_confirmed_memory") is True
            )
            if message.role != MessageRole.USER and not explicitly_confirmed_assistant:
                continue
            text = message.content.strip()
            lowered = text.casefold()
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
                for marker in self._save_markers:
                    if marker.casefold() in lowered:
                        memory_type = MemoryType.FACT
                        text = text[lowered.index(marker.casefold()) + len(marker):].strip(" ：:，,。.")
                        break
            if not memory_type or not text:
                continue
            candidate = Memory(scope_type=scope_type, scope_id=scope_id, memory_type=memory_type,
                               content=text, confidence=0.95,
                               metadata={"extraction_method": "explicit_rule"})
            source = MemorySource(conversation_id=message.conversation_id,
                                  message_id=message.message_id, excerpt=message.content[:2000])
            candidates.append(MemoryCandidate(candidate, source))
        return candidates


class MemoryExtractionError(ValueError):
    """Injected LLM returned malformed or ungrounded candidate data."""


class _LLMCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_message_id: str = Field(min_length=1)
    memory_type: MemoryType
    content: str = Field(min_length=1, max_length=4000)
    confidence: float = Field(ge=0.0, le=1.0)
    metadata: dict[str, JsonValue] = Field(default_factory=dict)


class _LLMExtractionPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    candidates: list[_LLMCandidate] = Field(default_factory=list)


class LLMMemoryExtractor:
    """Provider-neutral adapter around a client exposing chat_completion()."""

    def __init__(self, llm_client):
        self.llm_client = llm_client

    def extract(self, messages: Sequence[Message], *, scope_type: MemoryScope,
                scope_id: str) -> list[MemoryCandidate]:
        source_map = {message.message_id: message for message in messages}
        payload = [{"message_id": message.message_id, "role": message.role.value,
                    "content": message.content} for message in messages]
        prompt = (
            "Extract only explicitly stated, durable preferences, project/task context, facts, or decisions. "
            "Do not infer facts. Each candidate must cite a source_message_id from the supplied messages. "
            "Return JSON exactly as {\"candidates\":[{\"source_message_id\":\"...\","
            "\"memory_type\":\"user_preference|project_context|task_context|fact|decision\","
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
                output.append(MemoryCandidate(memory, source))
            return output
        except MemoryExtractionError:
            raise
        except (json.JSONDecodeError, ValidationError, TypeError, ValueError) as exc:
            raise MemoryExtractionError(f"LLM memory extraction response is invalid: {exc}") from exc
        except Exception as exc:
            raise MemoryExtractionError("LLM memory extraction failed") from exc
