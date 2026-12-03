from experiments.e3_state_memory.context.context_builder import ContextBuilder
from experiments.e3_state_memory.context.context_manager import ContextManager
from experiments.e3_state_memory.context.context_strategy import LastNStrategy
from experiments.e3_state_memory.context.token_counter import ApproximateTokenCounter
from experiments.e3_state_memory.conversation.conversation_manager import ConversationManager
from experiments.e3_state_memory.memory_retriever import MemoryRetriever
from experiments.e3_state_memory.schemas.memory_schema import Memory, MemoryScope, MemorySource, MemoryType
from experiments.e3_state_memory.schemas.message_schema import MessageRole
from experiments.e3_state_memory.storage.database import Database
from experiments.e3_state_memory.storage.repositories import MemoryRepository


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


def test_builder_retrieves_only_explicit_scopes_excludes_current_duplicate_and_tracks_sources(tmp_path):
    database = Database(tmp_path / "memory-scopes.db")
    conversations = ConversationManager(database)
    source_conversation = conversations.create_conversation("source")
    source_message = conversations.add_message(
        source_conversation.conversation_id, MessageRole.USER,
        "Sales forecasting project data spans four quarters.",
    )
    target_conversation = conversations.create_conversation("target")
    target_message = conversations.add_message(
        target_conversation.conversation_id, MessageRole.USER, "sales forecasting project analysis",
    )
    repo = MemoryRepository(database)
    for memory_id, scope, scope_id in [
        ("allowed-project", MemoryScope.PROJECT, "project-1"),
        ("blocked-project", MemoryScope.PROJECT, "project-2"),
        ("blocked-conversation", MemoryScope.CONVERSATION, source_conversation.conversation_id),
    ]:
        memory = Memory(memory_id=memory_id, scope_type=scope, scope_id=scope_id,
                        memory_type=MemoryType.PROJECT_CONTEXT,
                        content="Sales forecasting project data spans four quarters.")
        repo.create(memory)
        repo.add_source(memory_id, MemorySource(
            conversation_id=source_conversation.conversation_id,
            message_id=source_message.message_id,
            excerpt=source_message.content,
        ))
    builder = ContextBuilder(conversations, ContextManager(ApproximateTokenCounter(), LastNStrategy(4)))
    snapshot = builder.build_context(
        target_conversation.conversation_id,
        target_message.content,
        token_budget=100,
        memory_retriever=MemoryRetriever(database),
        memory_scopes=[
            (MemoryScope.PROJECT, "project-1"),
            (MemoryScope.CONVERSATION, target_conversation.conversation_id),
        ],
        current_message_id=target_message.message_id,
    )
    assert [memory.memory_id for memory in snapshot.relevant_memories] == ["allowed-project"]
    assert snapshot.recent_messages == []
    assert snapshot.current_message.content == target_message.content
    assert snapshot.metadata.attributes["memory_sources"]["allowed-project"][0]["message_id"] == source_message.message_id
    assert snapshot.estimated_tokens <= snapshot.token_budget


def test_memory_context_is_trimmed_to_budget_without_truncating_current_request(tmp_path):
    database = Database(tmp_path / "memory-budget.db")
    conversations = ConversationManager(database)
    conv = conversations.create_conversation()
    message = conversations.add_message(conv.conversation_id, MessageRole.USER, "forecast data")
    repo = MemoryRepository(database)
    for memory_id, content in [("highest", "forecast data important details"),
                                ("next", "forecast data more detail")]:
        memory = Memory(memory_id=memory_id, scope_type=MemoryScope.USER, scope_id="user-1",
                        memory_type=MemoryType.FACT, content=content)
        repo.create(memory)
        repo.add_source(memory_id, MemorySource(conversation_id=conv.conversation_id,
                                                message_id=message.message_id))
    builder = ContextBuilder(conversations, ContextManager(ApproximateTokenCounter(), LastNStrategy(4)))
    snapshot = builder.build_context(
        conv.conversation_id, "forecast data", token_budget=12,
        memory_retriever=MemoryRetriever(database),
        memory_scopes=[(MemoryScope.USER, "user-1")],
        current_message_id=message.message_id,
    )
    assert snapshot.current_message.content == "forecast data"
    assert len(snapshot.relevant_memories) < 2
    assert snapshot.metadata.attributes["omitted_memory_count"] >= 1
    assert snapshot.estimated_tokens <= 12
