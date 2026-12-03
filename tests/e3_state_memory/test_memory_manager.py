from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from pydantic import ValidationError

from experiments.e3_state_memory.conversation.conversation_manager import ConversationManager
from experiments.e3_state_memory.memory_extractor import (LLMMemoryExtractor, MemoryExtractionError,
    RuleBasedMemoryExtractor)
from experiments.e3_state_memory.memory_manager import MatchKind, MemoryManager, MemoryValidationError
from experiments.e3_state_memory.schemas.memory_schema import (
    Memory, MemoryScope, MemorySource, MemoryStatus, MemoryType,
)
from experiments.e3_state_memory.schemas.message_schema import MessageRole
from experiments.e3_state_memory.storage.database import Database


def fixture_manager(tmp_path):
    db = Database(tmp_path / "memory-manager.db")
    conversations = ConversationManager(db)
    conv = conversations.create_conversation()
    message = conversations.add_message(conv.conversation_id, MessageRole.USER, "I prefer monthly reports")
    manager = MemoryManager(db, extractor=RuleBasedMemoryExtractor())
    return db, conversations, conv, message, manager


def make_memory(conv, content, **kwargs):
    return Memory(scope_type=MemoryScope.USER, scope_id="user-1",
                  memory_type=MemoryType.FACT, content=content, **kwargs)


def source(message):
    return MemorySource(conversation_id=message.conversation_id, message_id=message.message_id,
                        excerpt=message.content)


def test_rule_extraction_is_explicit_and_source_backed(tmp_path):
    db, conversations, conv, message, manager = fixture_manager(tmp_path)
    candidates = manager.extract_memories([message], scope_type=MemoryScope.USER, scope_id="user-1")
    assert len(candidates) == 1
    assert candidates[0].memory.memory_type is MemoryType.USER_PREFERENCE
    assert candidates[0].source.message_id == message.message_id
    ordinary = conversations.add_message(conv.conversation_id, MessageRole.USER, "What is the weather?")
    assert manager.extract_memories([ordinary], scope_type=MemoryScope.USER, scope_id="user-1") == []
    assert db


@pytest.mark.parametrize("text,memory_type", [
    ("项目背景是 Orion compute cluster", MemoryType.PROJECT_CONTEXT),
    ("本任务要求校验 2026-11 数据", MemoryType.TASK_CONTEXT),
    ("我们决定每周发布", MemoryType.DECISION),
    ("记住这个事实：发票周期是 30 天", MemoryType.FACT),
])
def test_extractor_classifies_explicit_memory_types(tmp_path, text, memory_type):
    db = Database(tmp_path / f"type-{memory_type.value}.db")
    conversations = ConversationManager(db); conv = conversations.create_conversation()
    message = conversations.add_message(conv.conversation_id, MessageRole.USER, text)
    extractor = RuleBasedMemoryExtractor()
    candidate = extractor.extract([message], scope_type=MemoryScope.PROJECT, scope_id="p1")[0]
    assert candidate.memory.memory_type is memory_type
    expected_scope = {
        MemoryType.PROJECT_CONTEXT: MemoryScope.PROJECT,
        MemoryType.TASK_CONTEXT: MemoryScope.TASK,
        MemoryType.DECISION: MemoryScope.CONVERSATION,
        MemoryType.FACT: MemoryScope.CONVERSATION,
    }[memory_type]
    assert candidate.scope_hint is expected_scope


@pytest.mark.parametrize("text,expected_type,expected_scope", [
    ("My name is Alex.", MemoryType.FACT, MemoryScope.USER),
    ("我叫 Alex。", MemoryType.FACT, MemoryScope.USER),
    ("我更喜欢月度报告。", MemoryType.USER_PREFERENCE, MemoryScope.USER),
    ("My project is about Agentic AI Engineering Lab", MemoryType.PROJECT_CONTEXT, MemoryScope.PROJECT),
    ("This task requires validating agent memory routes", MemoryType.TASK_CONTEXT, MemoryScope.TASK),
    ("Please remember that the temporary status code is ORBIT 73.",
     MemoryType.FACT, MemoryScope.CONVERSATION),
])
def test_rule_extractor_assigns_scope_hint_from_explicit_source_semantics(
    tmp_path, text, expected_type, expected_scope
):
    db = Database(tmp_path / "explicit-scope-hint.db")
    conversations = ConversationManager(db)
    conversation = conversations.create_conversation()
    message = conversations.add_message(conversation.conversation_id, MessageRole.USER, text)
    candidate = RuleBasedMemoryExtractor().extract(
        [message], scope_type=MemoryScope.CONVERSATION, scope_id=conversation.conversation_id
    )[0]
    assert candidate.memory.memory_type is expected_type
    assert candidate.scope_hint is expected_scope


def test_assistant_memory_requires_explicit_user_confirmation(tmp_path):
    db = Database(tmp_path / "assistant-confirmation.db")
    conversations = ConversationManager(db); conv = conversations.create_conversation()
    ordinary = conversations.add_message(conv.conversation_id, MessageRole.ASSISTANT, "I prefer monthly reports")
    confirmed = conversations.add_message(conv.conversation_id, MessageRole.ASSISTANT,
        "I prefer monthly reports", metadata={"user_confirmed_memory": True})
    extractor = RuleBasedMemoryExtractor()
    assert extractor.extract([ordinary], scope_type=MemoryScope.USER, scope_id="u") == []
    confirmed_candidates = extractor.extract([confirmed], scope_type=MemoryScope.USER, scope_id="u")
    assert len(confirmed_candidates) == 1
    assert confirmed_candidates[0].scope_hint is MemoryScope.USER


def test_llm_extractor_excludes_unconfirmed_assistant_messages(tmp_path):
    db = Database(tmp_path / "llm-assistant-confirmation.db")
    conversations = ConversationManager(db)
    conversation = conversations.create_conversation()
    unconfirmed = conversations.add_message(
        conversation.conversation_id, MessageRole.ASSISTANT, "My name is Alex."
    )
    confirmed = conversations.add_message(
        conversation.conversation_id, MessageRole.ASSISTANT, "My name is Alex.",
        metadata={"user_confirmed_memory": True},
    )

    class MockLLM:
        calls = 0

        def chat_completion(self, messages, **kwargs):
            self.calls += 1
            source_id = confirmed.message_id
            return type("Response", (), {"content": (
                '{"candidates":[{"source_message_id":"' + source_id + '",'
                '"memory_type":"fact","scope_hint":"USER","content":"My name is Alex",'
                '"confidence":0.9,"metadata":{}}]}'
            )})()

    llm = MockLLM()
    extractor = LLMMemoryExtractor(llm)
    assert extractor.extract([unconfirmed], scope_type=MemoryScope.CONVERSATION,
                             scope_id=conversation.conversation_id) == []
    assert llm.calls == 0
    extracted = extractor.extract([unconfirmed, confirmed], scope_type=MemoryScope.CONVERSATION,
                                  scope_id=conversation.conversation_id)
    assert len(extracted) == 1
    assert extracted[0].source.message_id == confirmed.message_id
    assert extracted[0].scope_hint is MemoryScope.USER


def test_extractor_routes_project_statements_updates_and_explicit_withdrawals(tmp_path):
    db, conversations, conv, message, manager = fixture_manager(tmp_path)
    extractor = RuleBasedMemoryExtractor()
    project = conversations.add_message(
        conv.conversation_id, MessageRole.USER,
        "My project is about sales forecasting with machine learning.",
    )
    update = conversations.add_message(
        conv.conversation_id, MessageRole.USER, "I now prefer weekly reports."
    )
    withdrawal = conversations.add_message(
        conv.conversation_id, MessageRole.USER,
        "Please forget that I prefer monthly reports.",
    )
    project_candidate = extractor.extract(
        [project], scope_type=MemoryScope.CONVERSATION, scope_id=conv.conversation_id
    )[0]
    update_candidate = extractor.extract(
        [update], scope_type=MemoryScope.CONVERSATION, scope_id=conv.conversation_id
    )[0]
    assert project_candidate.memory.memory_type is MemoryType.PROJECT_CONTEXT
    assert project_candidate.memory.content.startswith("Project context:")
    assert update_candidate.memory.memory_type is MemoryType.USER_PREFERENCE
    assert extractor.extract(
        [withdrawal], scope_type=MemoryScope.CONVERSATION, scope_id=conv.conversation_id
    ) == []


def test_llm_extractor_is_injectable_and_candidates_remain_unpersisted(tmp_path):
    db, conversations, conv, message, manager = fixture_manager(tmp_path)

    class MockResponse:
        content = ('{"candidates":[{"source_message_id":"' + message.message_id + '",'
                  '"memory_type":"user_preference","content":"monthly reports",'
                  '"scope_hint":"USER","confidence":0.8,"metadata":{}}]}')

    class MockLLM:
        def chat_completion(self, messages, **kwargs):
            self.messages = messages
            return MockResponse()

    extractor = LLMMemoryExtractor(MockLLM())
    candidate = manager.extract_memories([message], scope_type=MemoryScope.USER, scope_id="u1")
    assert len(candidate) == 1  # The configured manager remains rule-based.
    proposed = extractor.extract([message], scope_type=MemoryScope.USER, scope_id="u1")
    assert proposed[0].source.message_id == message.message_id
    assert proposed[0].scope_hint is MemoryScope.USER
    assert "scope_hint" in extractor.llm_client.messages[0]["content"]
    assert manager.repository.list_all() == []


@pytest.mark.parametrize("response", [
    '{"candidates":[{"source_message_id":"missing","memory_type":"fact","content":"guess","confidence":0.9}]}',
    '{"candidates":[{"source_message_id":"x","memory_type":"unknown","content":"x","confidence":2}]}',
    '{"candidates":[{"source_message_id":"x","memory_type":"fact","scope_hint":"GLOBAL","content":"x","confidence":0.9}]}',
    '{"candidates":[{"source_message_id":"x","memory_type":"fact","scope_hint":"USER","scope_id":"other-user","content":"x","confidence":0.9}]}',
    'not json',
])
def test_llm_extractor_rejects_invalid_or_ungrounded_candidates(tmp_path, response):
    _, _, _, message, _ = fixture_manager(tmp_path)

    class MockResponse: content = response
    class MockLLM:
        def chat_completion(self, messages, **kwargs): return MockResponse()

    with pytest.raises(MemoryExtractionError):
        LLMMemoryExtractor(MockLLM()).extract([message], scope_type=MemoryScope.USER, scope_id="u")


def test_validation_rejects_missing_or_mismatched_sources_and_empty_content(tmp_path):
    db, conversations, conv, message, manager = fixture_manager(tmp_path)
    candidate = make_memory(conv, "A stable fact")
    with pytest.raises(MemoryValidationError, match="does not exist"):
        manager.save_memory(candidate, MemorySource(conversation_id=conv.conversation_id, message_id="missing"))
    other = conversations.create_conversation()
    with pytest.raises(MemoryValidationError, match="does not belong"):
        manager.save_memory(candidate, MemorySource(conversation_id=other.conversation_id, message_id=message.message_id))
    with pytest.raises(MemoryValidationError, match="content is empty"):
        manager.save_memory(candidate.model_copy(update={"content": "   "}), source(message))
    with pytest.raises(ValidationError):
        Memory(scope_type="invalid", scope_id="x", memory_type="fact", content="bad")


def test_exact_duplicate_adds_provenance_without_duplicate_memory(tmp_path):
    db, conversations, conv, message, manager = fixture_manager(tmp_path)
    first = manager.save_memory(make_memory(conv, "Monthly report preference"), source(message))
    second_message = conversations.add_message(conv.conversation_id, MessageRole.USER, "Please remember monthly report preference")
    duplicate = manager.save_memory(make_memory(conv, "  MONTHLY   report preference "), source(second_message))
    assert first.disposition == "independent_created"
    assert duplicate.disposition == "duplicate_source_added"
    assert duplicate.memory.memory_id == first.memory.memory_id
    assert len(manager.repository.list_all()) == 1
    assert len(manager.repository.list_sources(first.memory.memory_id)) == 2


def test_concurrent_duplicate_save_creates_one_memory_and_keeps_both_sources(tmp_path):
    db, conversations, conv, message, manager = fixture_manager(tmp_path)
    second_message = conversations.add_message(conv.conversation_id, MessageRole.USER, "remember same stable fact")
    barrier = Barrier(2)

    def save(source_message):
        barrier.wait()
        return manager.save_memory(make_memory(conv, "same stable fact"), source(source_message))

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = [pool.submit(save, message), pool.submit(save, second_message)]
        saved = [future.result() for future in results]
    assert len(manager.repository.list_all()) == 1
    memory_id = saved[0].memory.memory_id
    assert saved[1].memory.memory_id == memory_id
    assert len(manager.repository.list_sources(memory_id)) == 2


def test_similar_memories_are_independent_and_scopes_never_merge(tmp_path):
    db, conversations, conv, message, manager = fixture_manager(tmp_path)
    one = manager.save_memory(make_memory(conv, "monthly sales report preference"), source(message))
    similar = manager.find_duplicates(make_memory(conv, "monthly sales report format"), similar_threshold=0.55)
    assert similar and similar[0].kind is MatchKind.SIMILAR
    similar_message = conversations.add_message(conv.conversation_id, MessageRole.USER, "monthly sales report preference format")
    similar_saved = manager.save_memory(make_memory(conv, "monthly sales report preference format"), source(similar_message))
    assert similar_saved.disposition == "similar_saved_separately"
    assert similar_saved.memory.memory_id != one.memory.memory_id
    other_scope = Memory(scope_type=MemoryScope.PROJECT, scope_id="p2", memory_type=MemoryType.FACT,
                         content="monthly sales report preference")
    assert manager.find_duplicates(other_scope) == []
    assert manager.classify_memory(other_scope).kind is MatchKind.INDEPENDENT
    assert one.memory.scope_id == "user-1"


def test_conflicting_preference_requires_explicit_resolution_and_keeps_history(tmp_path):
    db, conversations, conv, message, manager = fixture_manager(tmp_path)
    preference = Memory(scope_type=MemoryScope.USER, scope_id="user-1", memory_type=MemoryType.USER_PREFERENCE,
                        content="monthly reports", metadata={"conflict_key": "report_frequency"})
    saved = manager.save_memory(preference, source(message))
    updated_message = conversations.add_message(conv.conversation_id, MessageRole.USER, "I prefer weekly reports")
    candidate = preference.model_copy(update={"memory_id": "new-pref", "content": "weekly reports"})
    conflict = manager.save_memory(candidate, source(updated_message))
    assert conflict.disposition == "needs_review"
    assert manager.repository.get("new-pref") is None
    updated = manager.resolve_conflicts(conflict, resolution="update_existing")
    assert updated.memory_id == saved.memory.memory_id
    assert updated.content == "weekly reports"
    assert updated.metadata["previous_values"][0]["content"] == "monthly reports"
    assert len(manager.repository.list_sources(updated.memory_id)) == 2


def test_conflict_keep_both_is_explicit_and_retains_candidate_source(tmp_path):
    db, conversations, conv, message, manager = fixture_manager(tmp_path)
    base = Memory(scope_type=MemoryScope.USER, scope_id="user-1", memory_type=MemoryType.USER_PREFERENCE,
                  content="monthly reports")
    manager.save_memory(base, source(message))
    alternate_message = conversations.add_message(conv.conversation_id, MessageRole.USER, "weekly reports")
    conflict = manager.save_memory(base.model_copy(update={"memory_id": "alternate", "content": "weekly reports"}),
                                   source(alternate_message))
    persisted = manager.resolve_conflicts(conflict, resolution="keep_both")
    assert persisted.memory_id == "alternate"
    assert manager.repository.list_sources(persisted.memory_id)[0].message_id == alternate_message.message_id


def test_update_archive_restore_expiry_and_soft_delete(tmp_path):
    db, conversations, conv, message, manager = fixture_manager(tmp_path)
    saved = manager.save_memory(make_memory(conv, "finance fact"), source(message)).memory
    updated = manager.update_memory(saved.memory_id, content="updated finance fact", confidence=0.7)
    assert updated.metadata["previous_values"][0]["content"] == "finance fact"
    assert manager.archive_memory(saved.memory_id).status.value == "archived"
    assert manager.restore_memory(saved.memory_id).status.value == "active"
    assert manager.delete_memory(saved.memory_id)
    assert manager.repository.get(saved.memory_id).status.value == "deleted"
    assert manager.repository.list_all() == []


def test_restore_only_allows_archived_unexpired_memories(tmp_path):
    db, conversations, conv, message, manager = fixture_manager(tmp_path)
    archived = manager.save_memory(make_memory(conv, "restorable fact"), source(message)).memory
    manager.archive_memory(archived.memory_id)
    assert manager.restore_memory(archived.memory_id).status is MemoryStatus.ACTIVE

    deleted = manager.save_memory(make_memory(conv, "deleted fact"), source(message)).memory
    manager.delete_memory(deleted.memory_id)
    with pytest.raises(KeyError):
        manager.restore_memory(deleted.memory_id)

    now = datetime.now(timezone.utc)
    expired = make_memory(
        conv, "expired archived fact", status=MemoryStatus.ARCHIVED,
        created_at=now - timedelta(days=2), updated_at=now - timedelta(days=2),
        expires_at=now - timedelta(days=1),
    )
    manager.repository.create(expired)
    with pytest.raises(MemoryValidationError, match="Expired"):
        manager.restore_memory(expired.memory_id)
    assert manager.repository.get(expired.memory_id).status is MemoryStatus.ARCHIVED


def test_concurrent_restore_and_delete_never_resurrects_deleted_memory(tmp_path):
    db, conversations, conv, message, manager = fixture_manager(tmp_path)
    saved = manager.save_memory(make_memory(conv, "concurrent lifecycle fact"), source(message)).memory
    manager.archive_memory(saved.memory_id)
    barrier = Barrier(2)

    def run(operation):
        barrier.wait()
        try:
            return operation(saved.memory_id)
        except (KeyError, MemoryValidationError) as exc:
            return exc

    with ThreadPoolExecutor(max_workers=2) as pool:
        restore = pool.submit(run, manager.restore_memory)
        delete = pool.submit(run, manager.delete_memory)
        restore_result, delete_result = restore.result(), delete.result()

    assert not isinstance(delete_result, Exception)
    assert delete_result is True
    if isinstance(restore_result, Exception):
        assert isinstance(restore_result, (KeyError, MemoryValidationError))
    else:
        assert restore_result.status is MemoryStatus.ACTIVE
    assert manager.repository.get(saved.memory_id).status is MemoryStatus.DELETED


def test_expired_active_memory_is_not_a_duplicate_and_keeps_old_provenance(tmp_path):
    db, conversations, conv, message, manager = fixture_manager(tmp_path)
    now = datetime.now(timezone.utc)
    expired = make_memory(
        conv, "same stable preference", memory_id="expired-memory",
        created_at=now - timedelta(days=2), updated_at=now - timedelta(days=2),
        expires_at=now - timedelta(days=1), status=MemoryStatus.ACTIVE,
    )
    manager.repository.create(expired)
    manager.repository.add_source(expired.memory_id, source(message))
    old_sources = manager.repository.list_sources(expired.memory_id)

    new_message = conversations.add_message(
        conv.conversation_id, MessageRole.USER, "I still prefer the same stable preference"
    )
    new_source = source(new_message)
    replacement = make_memory(conv, "same stable preference", memory_id="replacement-memory")
    result = manager.save_memory(replacement, new_source)

    assert result.disposition == "independent_created"
    assert result.memory.memory_id == replacement.memory_id
    assert manager.repository.get(expired.memory_id).expires_at == expired.expires_at
    assert manager.repository.list_sources(expired.memory_id) == old_sources
    assert manager.repository.list_sources(replacement.memory_id) == [new_source]


def test_concurrent_updates_are_serialized_and_keep_both_values_in_history(tmp_path):
    db, conversations, conv, message, manager = fixture_manager(tmp_path)
    saved = manager.save_memory(make_memory(conv, "original stable fact"), source(message)).memory
    barrier = Barrier(2)

    def update(value):
        barrier.wait()
        return manager.update_memory(saved.memory_id, content=value)

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(update, "first concurrent revision"),
                   pool.submit(update, "second concurrent revision")]
        [future.result() for future in futures]
    current = manager.repository.get(saved.memory_id)
    assert current.content in {"first concurrent revision", "second concurrent revision"}
    previous = {entry["content"] for entry in current.metadata["previous_values"]}
    assert previous == {"original stable fact", "first concurrent revision", "second concurrent revision"} - {current.content}


def test_expired_memory_is_rejected_and_failed_save_rolls_back(tmp_path):
    db, conversations, conv, message, manager = fixture_manager(tmp_path)
    now = datetime.now(timezone.utc)
    expired = make_memory(conv, "expired fact", created_at=now - timedelta(days=2),
                          updated_at=now - timedelta(days=2), expires_at=now - timedelta(days=1))
    with pytest.raises(MemoryValidationError, match="Expired"):
        manager.save_memory(expired, source(message))
    with pytest.raises(RuntimeError):
        with db.transaction() as conn:
            manager.repository.create(make_memory(conv, "transaction rollback"), conn=conn)
            raise RuntimeError("rollback")
    assert manager.repository.list_all() == []
