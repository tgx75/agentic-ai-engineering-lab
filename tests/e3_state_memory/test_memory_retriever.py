from datetime import datetime, timedelta, timezone

import pytest

from experiments.e3_state_memory.conversation.conversation_manager import ConversationManager
from experiments.e3_state_memory.memory_extractor import RuleBasedMemoryExtractor
from experiments.e3_state_memory.memory_manager import MemoryManager
from experiments.e3_state_memory.memory_retriever import MemoryRetriever
from experiments.e3_state_memory.schemas.memory_schema import Memory, MemoryScope, MemorySource, MemoryType
from experiments.e3_state_memory.schemas.message_schema import MessageRole
from experiments.e3_state_memory.storage.database import Database


def setup_index(tmp_path):
    db = Database(tmp_path / "retrieval.db")
    conversations = ConversationManager(db)
    conv = conversations.create_conversation()
    msg = conversations.add_message(conv.conversation_id, MessageRole.USER, "remember this")
    manager = MemoryManager(db, extractor=RuleBasedMemoryExtractor())
    retriever = MemoryRetriever(db)
    return db, conversations, conv, msg, manager, retriever


def add_memory(manager, conversation, msg, content, scope_type, scope_id, memory_type=MemoryType.FACT, **kwargs):
    item = Memory(scope_type=scope_type, scope_id=scope_id, memory_type=memory_type,
                  content=content, **kwargs)
    from experiments.e3_state_memory.schemas.memory_schema import MemorySource
    return manager.save_memory(item, MemorySource(conversation_id=conversation.conversation_id,
                                                  message_id=msg.message_id, excerpt=content)).memory


def test_fts5_migration_persistence_and_bm25_ordering(tmp_path):
    db, conversations, conv, msg, manager, retriever = setup_index(tmp_path)
    add_memory(manager, conv, msg, "monthly sales report preference", MemoryScope.USER, "u1")
    add_memory(manager, conv, msg, "monthly sales report preference monthly sales report", MemoryScope.USER, "u1")
    reopened = MemoryRetriever(Database(tmp_path / "retrieval.db"))
    response = reopened.retrieve("monthly sales report", top_k=2)
    assert len(response.results) == 2
    assert response.results[0].bm25_score <= response.results[1].bm25_score
    assert response.elapsed_ms >= 0
    assert response.results[0].sources[0].message_id == msg.message_id


def test_chinese_english_and_mixed_substring_retrieval(tmp_path):
    db, conversations, conv, msg, manager, retriever = setup_index(tmp_path)
    add_memory(manager, conv, msg, "我偏好每月查看销售分析 monthly revenue", MemoryScope.USER, "u1")
    assert retriever.retrieve("销售分析").results
    assert retriever.retrieve("monthly revenue").results
    assert retriever.retrieve("每月销售 monthly").results


def test_scope_type_lifecycle_and_expiration_filters(tmp_path):
    db, conversations, conv, msg, manager, retriever = setup_index(tmp_path)
    user = add_memory(manager, conv, msg, "quarterly sales review", MemoryScope.USER, "u1")
    project = add_memory(manager, conv, msg, "quarterly sales review", MemoryScope.PROJECT, "p2")
    archived = add_memory(manager, conv, msg, "quarterly sales archived", MemoryScope.USER, "u1")
    manager.archive_memory(archived.memory_id)
    expiring = add_memory(manager, conv, msg, "quarterly sales expired", MemoryScope.USER, "u1",
                          expires_at=datetime.now(timezone.utc) + timedelta(days=1))
    with db.transaction() as conn:
        conn.execute("UPDATE memories SET expires_at=? WHERE memory_id=?",
                     ((datetime.now(timezone.utc)-timedelta(seconds=1)).isoformat(), expiring.memory_id))
    response = retriever.retrieve_by_scope("quarterly sales review", MemoryScope.USER, "u1", top_k=10)
    assert {r.memory_id for r in response.results} == {user.memory_id}
    assert all(r.scope_id == "u1" for r in response.results)
    assert retriever.retrieve_by_scope("quarterly sales review", MemoryScope.PROJECT, "p2").results[0].memory_id == project.memory_id
    assert archived.memory_id not in {r.memory_id for r in retriever.retrieve("quarterly sales archived").results}
    assert retriever.retrieve("quarterly sales archived", include_archived=True).results[0].memory_id == archived.memory_id
    assert expiring.memory_id not in {r.memory_id for r in retriever.retrieve("quarterly sales expired").results}
    assert retriever.retrieve_by_type("quarterly sales review", MemoryType.FACT).results


def test_index_update_delete_rollback_and_lifecycle_sync(tmp_path):
    db, conversations, conv, msg, manager, retriever = setup_index(tmp_path)
    memory = add_memory(manager, conv, msg, "old searchable keyword", MemoryScope.USER, "u1")
    with pytest.raises(RuntimeError):
        with db.transaction() as conn:
            conn.execute("UPDATE memories SET content=? WHERE memory_id=?", ("rolled back phrase", memory.memory_id))
            raise RuntimeError("force rollback")
    assert retriever.retrieve("old searchable keyword").results
    assert not retriever.retrieve("rolled back phrase").results
    manager.update_memory(memory.memory_id, content="new searchable keyword")
    assert retriever.retrieve("new searchable keyword").results
    assert not retriever.retrieve("old").results
    manager.delete_memory(memory.memory_id)
    assert not retriever.retrieve("new searchable keyword").results


def test_empty_short_invalid_query_and_top_k(tmp_path):
    db, conversations, conv, msg, manager, retriever = setup_index(tmp_path)
    add_memory(manager, conv, msg, "ab short keyword", MemoryScope.USER, "u1")
    assert retriever.retrieve(" ").results == ()
    assert retriever.retrieve("ab").results
    assert retriever.retrieve('" OR *').results == ()
    with pytest.raises(ValueError): retriever.retrieve("keyword", top_k=-1)
    with pytest.raises(ValueError): retriever.retrieve("keyword", scope_type=MemoryScope.USER)


def test_pipeline_conversation_extraction_save_retrieve_and_context(tmp_path):
    db, conversations, conv, msg, manager, retriever = setup_index(tmp_path)
    candidates = manager.extract_memories([msg], scope_type=MemoryScope.USER, scope_id="u-pipeline")
    assert len(candidates) == 0  # ordinary message is intentionally not persisted as memory
    explicit = conversations.add_message(conv.conversation_id, MessageRole.USER,
                                         "Please remember that I prefer monthly revenue reports")
    candidates = manager.extract_memories([explicit], scope_type=MemoryScope.USER, scope_id="u-pipeline")
    saved = manager.save_memory(candidates[0].memory, candidates[0].source)
    assert saved.disposition == "independent_created"
    result = retriever.retrieve_by_scope("monthly revenue reports", MemoryScope.USER, "u-pipeline").results[0]
    assert result.memory_id == saved.memory.memory_id
    assert result.sources[0].message_id == explicit.message_id

    from experiments.e3_state_memory.context.context_builder import ContextBuilder
    from experiments.e3_state_memory.context.context_manager import ContextManager
    from experiments.e3_state_memory.context.token_counter import ApproximateTokenCounter
    snapshot = ContextBuilder(conversations, ContextManager(ApproximateTokenCounter())).build_context(
        conv.conversation_id, "monthly revenue reports", token_budget=100,
        memory_retriever=retriever, memory_scope_type=MemoryScope.USER, memory_scope_id="u-pipeline")
    assert [memory.memory_id for memory in snapshot.relevant_memories] == [saved.memory.memory_id]
    assert snapshot.estimated_tokens <= snapshot.token_budget
    assert ApproximateTokenCounter().count_context(snapshot) == snapshot.estimated_tokens
    with pytest.raises(ValueError, match="Explicit memory_scope"):
        ContextBuilder(conversations, ContextManager(ApproximateTokenCounter())).build_context(
            conv.conversation_id, "monthly revenue reports", token_budget=100,
            memory_retriever=retriever)


def test_migration_fts5_index_handles_insert_update_delete_without_duplicates(tmp_path):
    db, conversations, conv, msg, manager, retriever = setup_index(tmp_path)
    memory = add_memory(manager, conv, msg, "repeatable memory indexing phrase", MemoryScope.USER, "u1")
    manager.save_memory(memory, MemorySource(conversation_id=conv.conversation_id, message_id=msg.message_id))
    with db.connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM memories_fts WHERE memory_id=?", (memory.memory_id,)).fetchone()[0] == 1
    manager.update_memory(memory.memory_id, content="updated indexing phrase")
    assert retriever.retrieve("updated indexing phrase").results
    assert manager.delete_memory(memory.memory_id, physical=True)
    with db.connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM memories_fts WHERE memory_id=?", (memory.memory_id,)).fetchone()[0] == 0
