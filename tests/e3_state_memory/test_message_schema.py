"""
E3.1 — Message Schema Tests

测试内容：
1. Message creation.
2. Unique message IDs.
3. Message role validation.
4. Required fields.
5. Sequence number validation.
6. Timezone validation.
7. Assignment validation.
8. Metadata isolation.
9. JSON serialization.
"""

from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from experiments.e3_state_memory.schemas.message_schema import (
    Message,
    MessageRole,
)


def create_valid_message(**overrides):
    """创建默认合法的 Message 测试对象。"""

    data = {
        "conversation_id": "conv_test",
        "sequence_no": 0,
        "role": MessageRole.USER,
        "content": "Hello Agent",
    }

    data.update(overrides)

    return Message(**data)


def test_create_message_with_valid_values():
    """测试正常创建 Message。"""

    message = create_valid_message()

    assert message.message_id.startswith("msg_")
    assert message.conversation_id == "conv_test"
    assert message.sequence_no == 0
    assert message.role == MessageRole.USER
    assert message.content == "Hello Agent"
    assert message.timestamp.tzinfo is not None
    assert message.metadata == {}


def test_message_ids_are_unique():
    """测试不同消息自动生成不同 ID。"""

    message_1 = create_valid_message()
    message_2 = create_valid_message()

    assert message_1.message_id != message_2.message_id


@pytest.mark.parametrize(
    "role",
    [
        MessageRole.SYSTEM,
        MessageRole.USER,
        MessageRole.ASSISTANT,
        MessageRole.TOOL,
    ],
)
def test_message_accepts_all_valid_roles(role):
    """测试支持全部四种消息角色。"""

    message = create_valid_message(role=role)

    assert message.role == role


def test_message_rejects_invalid_role():
    """测试拒绝非法消息角色。"""

    with pytest.raises(ValidationError):
        create_valid_message(role="invalid_role")


def test_message_rejects_missing_required_fields():
    """测试缺失必要字段时拒绝创建。"""

    with pytest.raises(ValidationError):
        Message(
            conversation_id="conv_test",
            sequence_no=0,
            content="Hello Agent",
        )


def test_message_rejects_empty_conversation_id():
    """测试拒绝空 Conversation ID。"""

    with pytest.raises(ValidationError):
        create_valid_message(conversation_id="")


@pytest.mark.parametrize(
    "sequence_no",
    [-1, -10],
)
def test_message_rejects_negative_sequence_number(sequence_no):
    """测试拒绝负数消息序号。"""

    with pytest.raises(ValidationError):
        create_valid_message(sequence_no=sequence_no)


def test_message_accepts_zero_sequence_number():
    """测试允许从 0 开始的消息序号。"""

    message = create_valid_message(sequence_no=0)

    assert message.sequence_no == 0


def test_message_rejects_naive_datetime():
    """测试拒绝不带时区的时间。"""

    naive_datetime = datetime(2026, 12, 3, 10, 0, 0)

    with pytest.raises(ValidationError):
        create_valid_message(timestamp=naive_datetime)


def test_message_accepts_timezone_aware_datetime():
    """测试接受带时区的时间。"""

    now = datetime.now(timezone.utc)

    message = create_valid_message(timestamp=now)

    assert message.timestamp == now


def test_message_rejects_extra_fields():
    """测试禁止未定义的额外字段。"""

    with pytest.raises(ValidationError):
        create_valid_message(unknown_field="unexpected")


def test_message_assignment_validation():
    """测试对象创建后的字段赋值验证。"""

    message = create_valid_message()

    message.sequence_no = 5

    assert message.sequence_no == 5

    with pytest.raises(ValidationError):
        message.sequence_no = -1


def test_message_metadata_is_independent():
    """测试不同 Message 不共享 Metadata。"""

    message_1 = create_valid_message()
    message_2 = create_valid_message()

    message_1.metadata["tool_name"] = "calculate_sum"

    assert message_2.metadata == {}


def test_message_json_serialization():
    """测试 JSON 序列化和反序列化。"""

    message = create_valid_message(
        role=MessageRole.ASSISTANT,
        content="The result is 100.",
        metadata={"source": "agent"},
    )

    serialized = message.model_dump_json()

    restored = Message.model_validate_json(serialized)

    assert restored.message_id == message.message_id
    assert restored.conversation_id == message.conversation_id
    assert restored.sequence_no == message.sequence_no
    assert restored.role == message.role
    assert restored.content == message.content
    assert restored.timestamp == message.timestamp
    assert restored.metadata == message.metadata
