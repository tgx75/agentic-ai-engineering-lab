from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from pydantic import ValidationError

from experiments.e3_state_memory.conversation.conversation_manager import ConversationManager
from experiments.e3_state_memory.schemas.message_schema import MessageRole
from experiments.e3_state_memory.schemas.conversation_schema import ConversationStatus
from experiments.e3_state_memory.storage.database import Database
from experiments.e3_state_memory.storage.repositories import ConversationRepository


def test_messages_independent_sequence_order_recent_and_restart(tmp_path):
    path = tmp_path / "manager.db"; manager = ConversationManager(Database(path))
    a = manager.create_conversation("A"); b = manager.create_conversation("B")
    a0 = manager.add_message(a.conversation_id, MessageRole.USER, "a0")
    b0 = manager.add_message(b.conversation_id, MessageRole.USER, "b0")
    manager.add_message(a.conversation_id, MessageRole.ASSISTANT, "a1")
    manager.add_message(a.conversation_id, MessageRole.USER, "a2")
    assert (a0.sequence_no, b0.sequence_no) == (0, 0)
    assert [m.sequence_no for m in manager.get_messages(a.conversation_id)] == [0, 1, 2]
    assert [m.content for m in manager.get_recent_messages(a.conversation_id, 2)] == ["a1", "a2"]
    restarted = ConversationManager(Database(path))
    assert len(restarted.get_messages(a.conversation_id)) == 3


def test_empty_archive_logical_and_physical_delete(tmp_path):
    manager = ConversationManager(Database(tmp_path / "life.db"))
    empty = manager.create_conversation()
    assert manager.get_messages(empty.conversation_id) == []
    assert manager.archive_conversation(empty.conversation_id).status is ConversationStatus.ARCHIVED
    assert manager.delete_conversation(empty.conversation_id)
    assert manager.get_conversation(empty.conversation_id) is None
    assert manager.delete_conversation(empty.conversation_id, physical=True)


def test_invalid_conversation_and_recent_limit(tmp_path):
    manager = ConversationManager(Database(tmp_path / "invalid.db"))
    with pytest.raises(KeyError): manager.add_message("missing", MessageRole.USER, "x")
    with pytest.raises(ValueError): manager.get_recent_messages("missing", -1)


def test_archived_read_only_restore_and_deleted_hidden_preserves_history(tmp_path):
    manager = ConversationManager(Database(tmp_path / "states.db"))
    conv = manager.create_conversation()
    msg = manager.add_message(conv.conversation_id, MessageRole.USER, "retained")
    manager.archive_conversation(conv.conversation_id)
    with pytest.raises(ValueError, match="archived"):
        manager.add_message(conv.conversation_id, MessageRole.USER, "rejected")
    with pytest.raises(ValueError, match="read-only"):
        manager.update_conversation(conv.conversation_id, title="not allowed")
    assert manager.restore_conversation(conv.conversation_id).status is ConversationStatus.ACTIVE
    manager.add_message(conv.conversation_id, MessageRole.ASSISTANT, "allowed")
    manager.delete_conversation(conv.conversation_id)
    with pytest.raises(KeyError):
        manager.add_message(conv.conversation_id, MessageRole.USER, "rejected")
    assert manager.get_conversation(conv.conversation_id) is None
    assert manager.conversations.get(conv.conversation_id, include_deleted=True).status is ConversationStatus.DELETED
    retained = manager.get_messages(conv.conversation_id)
    assert len(retained) == 2
    assert retained[0].message_id == msg.message_id


@pytest.mark.parametrize("operation", ["create", "message"])
@pytest.mark.parametrize("bad_metadata", [[], "invalid", 0])
def test_invalid_metadata_is_not_coerced_to_empty_dict(tmp_path, operation, bad_metadata):
    manager = ConversationManager(Database(tmp_path / f"metadata-{operation}-{type(bad_metadata).__name__}.db"))
    if operation == "create":
        with pytest.raises(ValidationError):
            manager.create_conversation(metadata=bad_metadata)
    else:
        conversation = manager.create_conversation()
        with pytest.raises(ValidationError):
            manager.add_message(conversation.conversation_id, MessageRole.USER, "bad metadata", metadata=bad_metadata)


def test_update_metadata_valid_empty_and_repository_reload(tmp_path):
    database = Database(tmp_path / "update-metadata.db")
    manager = ConversationManager(database)
    conversation = manager.create_conversation(metadata={"old": "value"})

    updated = manager.update_conversation(conversation.conversation_id, metadata={"nested": [1, True, None]})
    assert updated.metadata == {"nested": [1, True, None]}
    assert ConversationRepository(Database(tmp_path / "update-metadata.db")).get(conversation.conversation_id).metadata == updated.metadata

    empty = manager.update_conversation(conversation.conversation_id, metadata={})
    assert empty.metadata == {}
    unchanged = manager.update_conversation(conversation.conversation_id, metadata=None)
    assert unchanged.metadata == {}


@pytest.mark.parametrize("bad_metadata", [[], "invalid", 42])
def test_invalid_update_metadata_rolls_back_and_preserves_existing_value(tmp_path, bad_metadata):
    database = Database(tmp_path / f"bad-update-{type(bad_metadata).__name__}.db")
    manager = ConversationManager(database)
    conversation = manager.create_conversation(metadata={"keep": {"nested": [1, "two"]}})
    original = conversation.metadata

    with pytest.raises(ValidationError):
        manager.update_conversation(conversation.conversation_id, metadata=bad_metadata)

    reloaded = ConversationRepository(Database(tmp_path / f"bad-update-{type(bad_metadata).__name__}.db")).get(conversation.conversation_id)
    assert reloaded is not None
    assert reloaded.metadata == original


@pytest.mark.parametrize("lifecycle_operation", ["update", "archive"])
def test_concurrent_delete_cannot_be_undone_by_lifecycle_update(tmp_path, lifecycle_operation):
    manager = ConversationManager(Database(tmp_path / f"race-{lifecycle_operation}.db"))
    conversation = manager.create_conversation()
    barrier = Barrier(2)

    def lifecycle_change():
        barrier.wait()
        if lifecycle_operation == "update":
            return manager.update_conversation(conversation.conversation_id, title="updated")
        return manager.archive_conversation(conversation.conversation_id)

    def delete():
        barrier.wait()
        return manager.delete_conversation(conversation.conversation_id)

    with ThreadPoolExecutor(max_workers=2) as pool:
        change_future = pool.submit(lifecycle_change)
        delete_future = pool.submit(delete)
        try:
            change_future.result()
        except KeyError:
            pass  # Deletion committed first; lifecycle mutation correctly found no live row.
        assert delete_future.result() is True

    stored = manager.conversations.get(conversation.conversation_id, include_deleted=True)
    assert stored is not None
    assert stored.status is ConversationStatus.DELETED
