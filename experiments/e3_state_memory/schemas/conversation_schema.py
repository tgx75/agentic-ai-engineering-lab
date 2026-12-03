"""
E3.1 — Conversation Schema

定义 Agent 对话的基本数据结构。

Responsibilities:
1. Define conversation status.
2. Define conversation metadata.
3. Validate conversation information.
4. Support serialization and deserialization.
"""

from datetime import datetime, timezone
from enum import Enum
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator


class ConversationStatus(str, Enum):
    """对话生命周期状态。"""

    ACTIVE = "active"
    ARCHIVED = "archived"
    DELETED = "deleted"


class Conversation(BaseModel):
    """表示 Agent 系统中的一个独立对话。"""

    model_config = ConfigDict(
        extra="forbid",
        validate_assignment=True,
    )

    conversation_id: str = Field(
        default_factory=lambda: f"conv_{uuid4().hex[:12]}",
        min_length=1,
        description="对话唯一标识",
    )

    title: str = Field(
        default="New Conversation",
        min_length=1,
        max_length=200,
        description="对话标题",
    )

    status: ConversationStatus = Field(
        default=ConversationStatus.ACTIVE,
        description="对话生命周期状态",
    )

    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="对话创建时间",
    )

    updated_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="对话最近更新时间",
    )

    metadata: dict[str, JsonValue] = Field(
        default_factory=dict,
        description="对话扩展元数据",
    )

    @field_validator("created_at", "updated_at")
    @classmethod
    def validate_timezone(cls, value: datetime) -> datetime:
        """确保时间字段包含时区信息。"""

        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("时间字段必须包含时区信息。")

        return value
