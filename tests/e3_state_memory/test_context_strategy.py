import pytest

from experiments.e3_state_memory.context.context_strategy import LastNStrategy, TokenBudgetStrategy, SummaryRecentStrategy
from experiments.e3_state_memory.context.token_counter import ApproximateTokenCounter
from experiments.e3_state_memory.schemas.context_schema import ContextMessage


def test_last_n_keeps_order_and_whole_tool_call_group():
    messages = [ContextMessage(role="user", content="old"),
        ContextMessage(role="assistant", content="", metadata={"tool_calls": [{"id": "x"}]}),
        ContextMessage(role="tool", content="result", metadata={"tool_call_id": "x"}),
        ContextMessage(role="assistant", content="final")]
    selected = LastNStrategy(2).select(messages, counter=ApproximateTokenCounter(), budget=100)
    assert [m.role for m in selected] == ["assistant", "tool", "assistant"]


def test_incomplete_tool_sequences_are_excluded():
    messages = [ContextMessage(role="assistant", content="", metadata={"tool_calls": [{"id": "x"}]}),
                ContextMessage(role="assistant", content="answer")]
    selected = TokenBudgetStrategy().select(messages, counter=ApproximateTokenCounter(), budget=100)
    assert [m.content for m in selected] == ["answer"]


def test_budget_reserve_and_invalid_strategies():
    strategy = TokenBudgetStrategy(); counter = ApproximateTokenCounter()
    with pytest.raises(ValueError): strategy.select([], counter=counter, budget=2, reserved_tokens=3)
    with pytest.raises(ValueError): LastNStrategy(-1)
    with pytest.raises(ValueError): SummaryRecentStrategy(-1)


def test_budget_selects_only_contiguous_suffix_when_middle_group_is_too_large():
    messages = [ContextMessage(role="user", content="old"),
                ContextMessage(role="user", content="oversized " * 1000),
                ContextMessage(role="user", content="new")]
    selected = TokenBudgetStrategy().select(messages, counter=ApproximateTokenCounter(), budget=20)
    assert [message.content for message in selected] == ["new"]


def test_last_n_trims_oldest_complete_groups_to_fit_budget():
    counter = ApproximateTokenCounter()
    messages = [ContextMessage(role="user", content="old " * 30),
                ContextMessage(role="assistant", content="middle"),
                ContextMessage(role="user", content="new")]
    selected = LastNStrategy(3).select(messages, counter=counter, budget=12)
    assert [message.content for message in selected] == ["new"]
    assert counter.count_messages(selected) <= 12


def test_multiple_tool_call_groups_are_kept_or_dropped_atomically():
    messages = [
        ContextMessage(role="assistant", content="", metadata={"tool_calls": [{"id": "a"}]}),
        ContextMessage(role="tool", content="A", metadata={"tool_call_id": "a"}),
        ContextMessage(role="assistant", content="", metadata={"tool_calls": [{"id": "b"}]}),
        ContextMessage(role="tool", content="B", metadata={"tool_call_id": "b"}),
    ]
    selected = TokenBudgetStrategy().select(messages, counter=ApproximateTokenCounter(), budget=100)
    assert selected == messages
    too_small = TokenBudgetStrategy().select(messages, counter=ApproximateTokenCounter(), budget=11)
    assert too_small == []
