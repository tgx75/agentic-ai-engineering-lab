import pytest

from experiments.e3_state_memory.context.context_manager import ContextManager
from experiments.e3_state_memory.context.summarizer import SummaryError
from experiments.e3_state_memory.context.token_counter import ApproximateTokenCounter
from experiments.e3_state_memory.conversation.conversation_manager import ConversationManager
from experiments.e3_state_memory.schemas.context_schema import ContextMessage
from experiments.e3_state_memory.schemas.message_schema import MessageRole
from experiments.e3_state_memory.storage.database import Database


class MockSummarizer:
    def __init__(self, result="saved summary", fail=False): self.result=result; self.fail=fail
    def summarize(self, messages, *, previous_summary=None):
        if self.fail: raise SummaryError("mock failure")
        assert messages
        return self.result


def test_summary_is_injected_persisted_and_does_not_replace_messages(tmp_path):
    db = Database(tmp_path / "summary.db"); conversations = ConversationManager(db)
    conv = conversations.create_conversation(); conversations.add_message(conv.conversation_id, MessageRole.USER, "original")
    context = ContextManager(ApproximateTokenCounter(), summarizer=MockSummarizer())
    messages = [ContextMessage(role="user", content="original")]
    assert context.update_summary(conv.conversation_id, messages, conversation_manager=conversations) == "saved summary"
    assert len(conversations.get_messages(conv.conversation_id)) == 1
    assert conversations.get_conversation(conv.conversation_id).metadata["e3_summary"] == "saved summary"


def test_summary_failure_does_not_persist(tmp_path):
    conversations = ConversationManager(Database(tmp_path / "failure.db")); conv = conversations.create_conversation()
    manager = ContextManager(ApproximateTokenCounter(), summarizer=MockSummarizer(fail=True))
    with pytest.raises(SummaryError):
        manager.update_summary(conv.conversation_id, [ContextMessage(role="user", content="x")], conversation_manager=conversations)
    assert "e3_summary" not in conversations.get_conversation(conv.conversation_id).metadata
