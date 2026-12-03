from experiments.e3_state_memory.context.context_builder import ContextBuilder
from experiments.e3_state_memory.context.context_manager import ContextManager
from experiments.e3_state_memory.context.context_strategy import LastNStrategy
from experiments.e3_state_memory.context.token_counter import ApproximateTokenCounter
from experiments.e3_state_memory.conversation.conversation_manager import ConversationManager
from experiments.e3_state_memory.schemas.message_schema import MessageRole
from experiments.e3_state_memory.storage.database import Database


def test_builder_loads_history_preserves_current_system_and_reports_omissions(tmp_path):
    conversations = ConversationManager(Database(tmp_path / "build.db")); conv = conversations.create_conversation()
    conversations.add_message(conv.conversation_id, MessageRole.USER, "old question")
    conversations.add_message(conv.conversation_id, MessageRole.ASSISTANT, "old answer")
    builder = ContextBuilder(conversations, ContextManager(ApproximateTokenCounter(), LastNStrategy(1)))
    snapshot = builder.build_context(conv.conversation_id, "new request", token_budget=100, system_instructions="rules")
    assert snapshot.current_message.content == "new request"
    assert snapshot.recent_messages[0].role == "system"
    assert snapshot.metadata.omitted_message_count == 1


def test_builder_restores_summary_from_conversation_metadata(tmp_path):
    conversations = ConversationManager(Database(tmp_path / "restore.db"))
    conv = conversations.create_conversation(metadata={"e3_summary": "stored summary"})
    snapshot = ContextBuilder(conversations, ContextManager(ApproximateTokenCounter())).build_context(
        conv.conversation_id, "question", token_budget=100)
    assert snapshot.summary == "stored summary"
