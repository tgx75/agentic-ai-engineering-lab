"""Context selection policies, operating on atomic message groups."""

from dataclasses import dataclass
from typing import Protocol, Sequence

from ..schemas.context_schema import ContextMessage
from .token_counter import TokenCounter


class ContextStrategy(Protocol):
    name: str
    def select(self, messages: Sequence[ContextMessage], *, counter: TokenCounter,
               budget: int, reserved_tokens: int = 0) -> list[ContextMessage]: ...


def _groups(messages: Sequence[ContextMessage]) -> list[list[ContextMessage]]:
    """Group assistant tool_calls with their results; incomplete groups are excluded."""
    groups: list[list[ContextMessage]] = []
    i = 0
    while i < len(messages):
        msg = messages[i]
        calls = msg.metadata.get("tool_calls") if msg.role == "assistant" else None
        if calls:
            ids = {str(call.get("id")) for call in calls if isinstance(call, dict) and call.get("id")}
            group = [msg]
            i += 1
            found: set[str] = set()
            while i < len(messages) and messages[i].role == "tool":
                tool_id = str(messages[i].metadata.get("tool_call_id", ""))
                if tool_id not in ids:
                    break
                group.append(messages[i]); found.add(tool_id); i += 1
            if ids and found == ids:
                groups.append(group)
            continue
        if msg.role == "tool":
            i += 1
            continue
        groups.append([msg]); i += 1
    return groups


def _flatten_tail(groups: list[list[ContextMessage]], budget: int, counter: TokenCounter) -> list[ContextMessage]:
    selected: list[list[ContextMessage]] = []
    used = 0
    for group in reversed(groups):
        size = counter.count_messages(group)
        if used + size > budget:
            break
        selected.append(group); used += size
    return [msg for group in reversed(selected) for msg in group]


def _last_groups(groups: list[list[ContextMessage]], limit: int) -> list[ContextMessage]:
    selected: list[list[ContextMessage]] = []
    count = 0
    for group in reversed(groups):
        if count >= limit:
            break
        selected.append(group)
        count += len(group)
    return [msg for group in reversed(selected) for msg in group]


def _last_n_under_budget(groups: list[list[ContextMessage]], limit: int, budget: int,
                         counter: TokenCounter) -> list[ContextMessage]:
    selected: list[list[ContextMessage]] = []
    count = 0
    for group in reversed(groups):
        if count >= limit:
            break
        selected.append(group)
        count += len(group)
    while selected and counter.count_messages([m for group in selected for m in group]) > budget:
        selected.pop()
    return [msg for group in reversed(selected) for msg in group]


@dataclass(frozen=True)
class LastNStrategy:
    recent_message_limit: int = 10
    name: str = "last_n"
    def __post_init__(self):
        if self.recent_message_limit < 0: raise ValueError("recent_message_limit must be non-negative")
    def select(self, messages, *, counter, budget, reserved_tokens=0):
        groups = _groups(messages)
        available = budget - reserved_tokens
        if available < 0: raise ValueError("reserved tokens exceed budget")
        return _last_n_under_budget(groups, self.recent_message_limit, available, counter)


@dataclass(frozen=True)
class TokenBudgetStrategy:
    name: str = "token_budget"
    def select(self, messages, *, counter, budget, reserved_tokens=0):
        available = budget - reserved_tokens
        if available < 0: raise ValueError("reserved tokens exceed budget")
        groups = _groups(messages)
        return _flatten_tail(groups, available, counter)


@dataclass(frozen=True)
class SummaryRecentStrategy:
    recent_message_limit: int = 6
    name: str = "summary_recent"
    def __post_init__(self):
        if self.recent_message_limit < 0: raise ValueError("recent_message_limit must be non-negative")
    def select(self, messages, *, counter, budget, reserved_tokens=0):
        return LastNStrategy(self.recent_message_limit).select(messages, counter=counter,
                                                              budget=budget, reserved_tokens=reserved_tokens)
