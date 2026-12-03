"""Validated long-term memory records and their provenance."""

from datetime import datetime, timezone
from enum import Enum
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator, model_validator


class MemoryType(str, Enum):
    USER_PREFERENCE = "user_preference"
    PROJECT_CONTEXT = "project_context"
    TASK_CONTEXT = "task_context"
    FACT = "fact"
    DECISION = "decision"


class MemoryStatus(str, Enum):
    ACTIVE = "active"
    ARCHIVED = "archived"
    DELETED = "deleted"


class MemoryScope(str, Enum):
    """Memory ownership domain; scope IDs are opaque and authorized by the caller."""

    USER = "user"
    PROJECT = "project"
    CONVERSATION = "conversation"
    TASK = "task"


class MemorySource(BaseModel):
    """Reference to the message that supports a memory."""

    model_config = ConfigDict(extra="forbid", validate_assignment=True)

    conversation_id: str = Field(min_length=1)
    message_id: str = Field(min_length=1)
    excerpt: str | None = Field(default=None, max_length=2000)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @field_validator("created_at")
    @classmethod
    def timezone_required(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("created_at must be timezone-aware")
        return value


class Memory(BaseModel):
    """A validated memory item with an explicit scope and lifecycle."""

    model_config = ConfigDict(extra="forbid", validate_assignment=True)

    memory_id: str = Field(default_factory=lambda: f"mem_{uuid4().hex}", min_length=1)
    scope_type: MemoryScope
    scope_id: str = Field(min_length=1)
    memory_type: MemoryType
    content: str = Field(min_length=1, max_length=4000)
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    status: MemoryStatus = MemoryStatus.ACTIVE
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    expires_at: datetime | None = None
    metadata: dict[str, JsonValue] = Field(default_factory=dict)

    @field_validator("created_at", "updated_at", "expires_at")
    @classmethod
    def timezone_required(cls, value: datetime | None) -> datetime | None:
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise ValueError("timestamps must be timezone-aware")
        return value

    @model_validator(mode="after")
    def expiration_after_creation(self) -> "Memory":
        if self.expires_at is not None and self.expires_at <= self.created_at:
            raise ValueError("expires_at must be later than created_at")
        return self
