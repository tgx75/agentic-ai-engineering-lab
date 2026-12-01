class AgentError(Exception):
    """Base exception for Agent-related errors."""


class ToolNotFoundError(AgentError):
    """Raised when a requested tool does not exist."""


class ToolValidationError(AgentError):
    """Raised when tool arguments fail validation."""


class ToolExecutionError(AgentError):
    """Raised when tool execution fails."""


class MaxToolRoundsExceededError(AgentError):
    """Raised when the tool execution limit is exceeded."""
