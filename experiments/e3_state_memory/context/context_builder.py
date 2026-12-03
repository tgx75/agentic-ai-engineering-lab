"""Load persisted conversation history and build an LLM-ready snapshot."""

from ..schemas.context_schema import ContextMessage
from ..schemas.message_schema import MessageRole
from .context_manager import ContextManager


class ContextBuilder:
    def __init__(self, conversation_manager, context_manager: ContextManager):
        self.conversations = conversation_manager
        self.context = context_manager

    def build_context(self, conversation_id: str, current_user_message: str, *, token_budget: int,
                      system_instructions: str | None = None, strategy=None):
        conversation = self.conversations.get_conversation(conversation_id)
        if conversation is None: raise KeyError(conversation_id)
        history = [self.context_message(m) for m in self.conversations.get_messages(conversation_id)]
        stored_summary = conversation.metadata.get("e3_summary")
        if stored_summary is not None and not isinstance(stored_summary, str):
            raise ValueError("Stored e3_summary must be a string")
        current = ContextMessage(role=MessageRole.USER.value, content=current_user_message)
        systems = [ContextMessage(role="system", content=system_instructions)] if system_instructions else []
        if strategy is not None and strategy.name != "summary_recent":
            stored_summary = None
        return self.context.build_context(conversation_id, history, current_message=current,
                    token_budget=token_budget, system_messages=systems,
                    summary=stored_summary, strategy=strategy)

    @staticmethod
    def context_message(message):
        metadata = dict(message.metadata)
        tool_calls = metadata.get("tool_calls")
        if tool_calls:
            metadata["tool_calls"] = tool_calls
        return ContextMessage(role=message.role.value, content=message.content,
                              message_id=message.message_id, metadata=metadata)
