"""Provider-neutral context snapshot schemas."""

from datetime import datetime, timezone
from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator, model_validator

from .memory_schema import Memory
from .message_schema import Message


class ContextMessage(BaseModel):
    """LLM-facing message with optional source identifier."""

    model_config = ConfigDict(extra="forbid", validate_assignment=True)

    role: str = Field(min_length=1)
    content: str
    message_id: str | None = None
    metadata: dict[str, JsonValue] = Field(default_factory=dict)


class ContextMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)

    strategy: str = Field(default="token_budget", min_length=1)
    truncated: bool = False
    omitted_message_count: int = Field(default=0, ge=0)
    attributes: dict[str, JsonValue] = Field(default_factory=dict)


class ContextSnapshot(BaseModel):
    """A serializable, measured context; token estimation is done elsewhere."""

    model_config = ConfigDict(extra="forbid", validate_assignment=True)

    conversation_id: str = Field(min_length=1)
    current_message: ContextMessage | None = None
    summary: str | None = None
    recent_messages: list[ContextMessage] = Field(default_factory=list)
    relevant_memories: list[Memory] = Field(default_factory=list)
    estimated_tokens: int = Field(default=0, ge=0)
    token_budget: int = Field(gt=0)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    metadata: ContextMetadata = Field(default_factory=ContextMetadata)

    @field_validator("created_at")
    @classmethod
    def timezone_required(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("created_at must be timezone-aware")
        return value

    @model_validator(mode="after")
    def budget_consistent(self) -> "ContextSnapshot":
        if self.estimated_tokens > self.token_budget:
            raise ValueError("estimated_tokens must not exceed token_budget")
        return self

    @classmethod
    def from_message(cls, message: Message) -> ContextMessage:
        return ContextMessage(role=message.role.value, content=message.content,
                              message_id=message.message_id, metadata=message.metadata)
