"""
E3.1 — Conversation Schema Tests

测试内容：
1. Default values.
2. Unique conversation IDs.
3. Valid conversation status.
4. Timezone validation.
5. Invalid input rejection.
6. Assignment validation.
7. Metadata isolation.
"""

from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from experiments.e3_state_memory.schemas.conversation_schema import (
    Conversation,
    ConversationStatus,
)


def test_create_conversation_with_default_values():
    """测试使用默认参数创建 Conversation。"""

    conversation = Conversation()

    assert conversation.conversation_id.startswith("conv_")
    assert conversation.title == "New Conversation"
    assert conversation.status == ConversationStatus.ACTIVE
    assert conversation.created_at.tzinfo is not None
    assert conversation.updated_at.tzinfo is not None
    assert conversation.metadata == {}


def test_conversation_ids_are_unique():
    """测试不同 Conversation 自动生成不同 ID。"""

    conversation_1 = Conversation()
    conversation_2 = Conversation()

    assert conversation_1.conversation_id != conversation_2.conversation_id


def test_create_conversation_with_custom_values():
    """测试使用自定义字段创建 Conversation。"""

    conversation = Conversation(
        title="Sales Analysis",
        status=ConversationStatus.ARCHIVED,
        metadata={"project": "E3"},
    )

    assert conversation.title == "Sales Analysis"
    assert conversation.status == ConversationStatus.ARCHIVED
    assert conversation.metadata["project"] == "E3"


def test_conversation_accepts_timezone_aware_datetime():
    """测试接受带时区的时间。"""

    now = datetime.now(timezone.utc)

    conversation = Conversation(
        created_at=now,
        updated_at=now,
    )

    assert conversation.created_at == now
    assert conversation.updated_at == now


def test_conversation_rejects_naive_datetime():
    """测试拒绝不带时区的时间。"""

    naive_datetime = datetime(2026, 12, 3, 10, 0, 0)

    with pytest.raises(ValidationError):
        Conversation(created_at=naive_datetime)


def test_conversation_rejects_empty_title():
    """测试拒绝空标题。"""

    with pytest.raises(ValidationError):
        Conversation(title="")


def test_conversation_rejects_invalid_status():
    """测试拒绝非法状态。"""

    with pytest.raises(ValidationError):
        Conversation(status="invalid_status")


def test_conversation_rejects_extra_fields():
    """测试禁止未定义的额外字段。"""

    with pytest.raises(ValidationError):
        Conversation(unknown_field="unexpected")


def test_conversation_assignment_validation():
    """测试对象创建后的字段赋值验证。"""

    conversation = Conversation()

    conversation.status = ConversationStatus.ARCHIVED

    assert conversation.status == ConversationStatus.ARCHIVED

    with pytest.raises(ValidationError):
        conversation.status = "invalid_status"


def test_conversation_metadata_is_independent():
    """测试不同 Conversation 不共享 Metadata。"""

    conversation_1 = Conversation()
    conversation_2 = Conversation()

    conversation_1.metadata["project"] = "E3"

    assert conversation_2.metadata == {}


def test_conversation_json_serialization():
    """测试 JSON 序列化和反序列化。"""

    conversation = Conversation(title="Agent Engineering")

    serialized = conversation.model_dump_json()

    restored = Conversation.model_validate_json(serialized)

    assert restored.conversation_id == conversation.conversation_id
    assert restored.title == conversation.title
    assert restored.status == conversation.status
    assert restored.created_at == conversation.created_at
    assert restored.metadata == conversation.metadata
