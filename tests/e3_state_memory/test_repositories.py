import pytest
import sqlite3

from experiments.e3_state_memory.schemas.conversation_schema import Conversation
from experiments.e3_state_memory.schemas.memory_schema import Memory, MemoryScope, MemorySource, MemoryType
from experiments.e3_state_memory.storage.database import Database, DatabaseError
from experiments.e3_state_memory.storage.repositories import ConversationRepository, MemoryRepository, MessageRepository
from experiments.e3_state_memory.conversation.conversation_manager import ConversationManager
from experiments.e3_state_memory.schemas.message_schema import MessageRole


def test_conversation_crud_json_and_invalid_id(tmp_path):
    db = Database(tmp_path / "repo.db"); repo = ConversationRepository(db)
    model = Conversation(metadata={"n": [1, True, None]})
    repo.create(model)
    assert repo.get(model.conversation_id) == model
    model.title = "Updated"; repo.update(model)
    assert repo.get(model.conversation_id).title == "Updated"
    assert repo.get("missing") is None
    assert len(repo.list()) == 1


def test_message_unique_and_foreign_key_constraints(tmp_path):
    db = Database(tmp_path / "msg.db"); manager = ConversationManager(db)
    c = manager.create_conversation()
    m = manager.add_message(c.conversation_id, MessageRole.USER, "hi")
    with pytest.raises(DatabaseError):
        MessageRepository(db).add(m)
    from experiments.e3_state_memory.schemas.message_schema import Message
    with pytest.raises(DatabaseError):
        MessageRepository(db).add(Message(conversation_id="missing", sequence_no=0, role="user", content="x"))


def test_memory_roundtrip_and_source_association(tmp_path):
    db = Database(tmp_path / "memory.db"); manager = ConversationManager(db)
    c = manager.create_conversation(); msg = manager.add_message(c.conversation_id, MessageRole.USER, "remember")
    repo = MemoryRepository(db)
    memory = Memory(scope_type=MemoryScope.TASK, scope_id="task-1", memory_type=MemoryType.FACT,
                    content="fact", metadata={"nested": {"a": [1, None]}})
    repo.create(memory); repo.add_source(memory.memory_id, MemorySource(conversation_id=c.conversation_id, message_id=msg.message_id))
    assert repo.get(memory.memory_id) == memory
    with db.connection() as conn:
        assert conn.execute("SELECT message_id FROM memory_sources").fetchone()[0] == msg.message_id


def test_duplicate_memory_and_source_fk_rejected(tmp_path):
    db = Database(tmp_path / "dup.db"); repo = MemoryRepository(db)
    memory = Memory(scope_type="user", scope_id="u", memory_type="fact", content="x")
    repo.create(memory)
    with pytest.raises(DatabaseError): repo.create(memory)
    with pytest.raises(DatabaseError): repo.add_source(memory.memory_id, MemorySource(conversation_id="none", message_id="none"))


def test_execution_link_requires_matching_message_conversation_and_cascades(tmp_path):
    db = Database(tmp_path / "links.db"); manager = ConversationManager(db)
    c1 = manager.create_conversation(); c2 = manager.create_conversation()
    m1 = manager.add_message(c1.conversation_id, MessageRole.USER, "one")
    m2 = manager.add_message(c2.conversation_id, MessageRole.USER, "two")
    with db.transaction() as conn:
        conn.execute("INSERT INTO execution_links VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                     ("e1", c1.conversation_id, m1.message_id, "p1", "t1", "completed", "now", "now"))
    with pytest.raises(DatabaseError):
        with db.transaction() as conn:
            conn.execute("INSERT INTO execution_links VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                         ("e2", c1.conversation_id, m2.message_id, "p2", "t2", "completed", "now", "now"))
    assert manager.delete_conversation(c1.conversation_id, physical=True)
    with db.connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM execution_links WHERE execution_link_id='e1'").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM messages WHERE message_id=?", (m2.message_id,)).fetchone()[0] == 1
