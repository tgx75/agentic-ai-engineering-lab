from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from experiments.e3_state_memory.schemas.context_schema import ContextMessage, ContextMetadata, ContextSnapshot
from experiments.e3_state_memory.schemas.conversation_schema import Conversation
from experiments.e3_state_memory.schemas.message_schema import Message, MessageRole
from experiments.e3_state_memory.schemas.memory_schema import (
    Memory, MemoryScope, MemorySource, MemoryStatus, MemoryType,
)


def valid_memory(**overrides):
    data = dict(scope_type=MemoryScope.USER, scope_id="user-1",
                memory_type=MemoryType.USER_PREFERENCE, content="Monthly reports",
                confidence=0.8)
    data.update(overrides)
    return Memory(**data)


@pytest.mark.parametrize("kind", list(MemoryType))
def test_all_memory_types(kind):
    assert valid_memory(memory_type=kind).memory_type is kind


@pytest.mark.parametrize("scope", list(MemoryScope))
def test_all_memory_scopes(scope):
    assert valid_memory(scope_type=scope).scope_type is scope


def test_memory_validation_boundaries_and_lifecycle():
    now = datetime.now(timezone.utc)
    memory = valid_memory(confidence=0, created_at=now, updated_at=now,
                          expires_at=now + timedelta(seconds=1))
    assert memory.status is MemoryStatus.ACTIVE
    with pytest.raises(ValidationError):
        valid_memory(confidence=1.01)
    with pytest.raises(ValidationError):
        valid_memory(expires_at=now - timedelta(seconds=1), created_at=now)
    with pytest.raises(ValidationError):
        valid_memory(created_at=datetime(2026, 1, 1))


def test_memory_assignment_and_json_round_trip():
    memory = valid_memory()
    memory.status = MemoryStatus.ARCHIVED
    with pytest.raises(ValidationError):
        memory.confidence = 2
    restored = Memory.model_validate_json(memory.model_dump_json())
    assert restored == memory


def test_source_requires_message_and_timezone():
    assert MemorySource(conversation_id="c1", message_id="m1").message_id == "m1"
    with pytest.raises(ValidationError):
        MemorySource(conversation_id="c1", message_id="m1", created_at=datetime(2026, 1, 1))


def test_context_nested_validation_and_serialization():
    context = ContextSnapshot(conversation_id="c1", current_message=ContextMessage(
        role="user", content="Question"), recent_messages=[ContextMessage(role="assistant", content="Answer")],
        relevant_memories=[valid_memory()], estimated_tokens=10, token_budget=10)
    assert ContextSnapshot.model_validate_json(context.model_dump_json()) == context
    with pytest.raises(ValidationError):
        ContextSnapshot(conversation_id="c1", token_budget=0)


def test_context_rejects_negative_estimate_and_naive_time():
    with pytest.raises(ValidationError):
        ContextSnapshot(conversation_id="c1", token_budget=5, estimated_tokens=-1)
    with pytest.raises(ValidationError):
        ContextSnapshot(conversation_id="c1", token_budget=5, created_at=datetime(2026, 1, 1))


def test_context_token_budget_boundary_and_overflow():
    assert ContextSnapshot(conversation_id="c1", token_budget=5, estimated_tokens=5)
    assert ContextSnapshot(conversation_id="c1", token_budget=5, estimated_tokens=0)
    with pytest.raises(ValidationError):
        ContextSnapshot(conversation_id="c1", token_budget=5, estimated_tokens=6)


@pytest.mark.parametrize("model_factory", [
    lambda metadata: Conversation(metadata=metadata),
    lambda metadata: Message(conversation_id="c1", sequence_no=0, role=MessageRole.USER, content="x", metadata=metadata),
    lambda metadata: valid_memory(metadata=metadata),
    lambda metadata: ContextMessage(role="user", content="x", metadata=metadata),
    lambda metadata: ContextMetadata(attributes=metadata),
])
def test_metadata_accepts_json_values_and_serializes(model_factory):
    metadata = {"string": "s", "number": 2.5, "boolean": True, "null": None,
                "nested": {"items": [1, "two", False, None]}}
    model = model_factory(metadata)
    assert model.__class__.model_validate_json(model.model_dump_json()) == model


@pytest.mark.parametrize("model_factory", [
    lambda metadata: Conversation(metadata=metadata),
    lambda metadata: Message(conversation_id="c1", sequence_no=0, role=MessageRole.USER, content="x", metadata=metadata),
    lambda metadata: valid_memory(metadata=metadata),
    lambda metadata: ContextMessage(role="user", content="x", metadata=metadata),
    lambda metadata: ContextMetadata(attributes=metadata),
])
def test_metadata_rejects_non_json_objects(model_factory):
    with pytest.raises(ValidationError):
        model_factory({"bad": object()})
