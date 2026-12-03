"""Replaceable token estimation interfaces. Approximate counts are not tokenizer output."""

import json
from typing import Protocol, Sequence

from ..schemas.context_schema import ContextMessage, ContextSnapshot
from ..schemas.message_schema import Message


class TokenCounter(Protocol):
    method_name: str

    def count_text(self, text: str) -> int: ...
    def count_message(self, message: Message | ContextMessage) -> int: ...
    def count_messages(self, messages: Sequence[Message | ContextMessage]) -> int: ...
    def count_context(self, context: ContextSnapshot | Sequence[Message | ContextMessage]) -> int: ...


class ApproximateTokenCounter:
    """Deterministic heuristic: Latin text ~4 chars/token; CJK ~1 char/token."""

    method_name = "approximate_character_heuristic"

    def count_text(self, text: str) -> int:
        if not isinstance(text, str):
            raise TypeError("text must be str")
        if not text:
            return 0
        latin = 0
        cjk = 0
        for char in text:
            if "\u3400" <= char <= "\u9fff" or "\uf900" <= char <= "\ufaff":
                cjk += 1
            else:
                latin += 1
        return (latin + 3) // 4 + cjk

    def count_message(self, message: Message | ContextMessage) -> int:
        if not isinstance(message, (Message, ContextMessage)):
            raise TypeError("message must be Message or ContextMessage")
        role = message.role.value if isinstance(message, Message) else message.role
        total = self.count_text(role) + self.count_text(message.content) + 4
        tool_calls = message.metadata.get("tool_calls")
        if tool_calls:
            total += self.count_text(json.dumps(tool_calls, ensure_ascii=False, separators=(",", ":")))
        return total

    def count_messages(self, messages: Sequence[Message | ContextMessage]) -> int:
        return sum(self.count_message(message) for message in messages)

    def count_context(self, context: ContextSnapshot | Sequence[Message | ContextMessage]) -> int:
        if isinstance(context, ContextSnapshot):
            messages = list(context.recent_messages)
            if context.current_message is not None:
                messages.append(context.current_message)
            total = self.count_messages(messages)
            if context.summary:
                total += self.count_text(context.summary)
            total += sum(self.count_text(memory.content) + 4 for memory in context.relevant_memories)
            return total
        if isinstance(context, Sequence) and not isinstance(context, (str, bytes)):
            return self.count_messages(context)
        raise TypeError("context must be ContextSnapshot or a sequence of messages")
