"""
E3.1 — Message Schema

定义 Agent 对话中的消息数据结构。

Responsibilities:
1. Define message roles.
2. Define message metadata.
3. Validate message information.
4. Support serialization and deserialization.
"""

from datetime import datetime, timezone
from enum import Enum
from uuid import uuid4

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    field_validator,
)


class MessageRole(str, Enum):
    """对话消息角色。"""

    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"
    TOOL = "tool"


class Message(BaseModel):
    """表示 Conversation 中的一条消息。"""

    model_config = ConfigDict(
        extra="forbid",
        validate_assignment=True,
    )

    message_id: str = Field(
        default_factory=lambda: f"msg_{uuid4().hex[:12]}",
        min_length=1,
        description="消息唯一标识",
    )

    conversation_id: str = Field(
        ...,
        min_length=1,
        description="所属 Conversation ID",
    )

    sequence_no: int = Field(
        ...,
        ge=0,
        description="消息在当前 Conversation 中的顺序",
    )

    role: MessageRole = Field(
        ...,
        description="消息角色",
    )

    content: str = Field(
        ...,
        description="消息正文",
    )

    timestamp: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="消息创建时间",
    )

    metadata: dict[str, JsonValue] = Field(
        default_factory=dict,
        description="消息扩展信息，例如 Tool Calling 信息",
    )

    @field_validator("timestamp")
    @classmethod
    def validate_timezone(cls, value: datetime) -> datetime:
        """确保时间字段包含时区信息。"""

        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("消息时间必须包含时区信息。")

        return value
