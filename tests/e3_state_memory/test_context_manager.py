import pytest

from experiments.e3_state_memory.context.context_manager import ContextManager
from experiments.e3_state_memory.context.context_strategy import TokenBudgetStrategy
from experiments.e3_state_memory.context.token_counter import ApproximateTokenCounter
from experiments.e3_state_memory.schemas.context_schema import ContextMessage


def test_context_budget_order_current_request_and_snapshot():
    manager = ContextManager(ApproximateTokenCounter(), TokenBudgetStrategy())
    history = [ContextMessage(role="user", content="old fact"), ContextMessage(role="assistant", content="old answer")]
    current = ContextMessage(role="user", content="current request")
    snapshot = manager.build_context("c", history, current_message=current, token_budget=100,
                                     system_messages=[ContextMessage(role="system", content="rules")])
    assert snapshot.current_message == current
    assert snapshot.recent_messages[0].role == "system"
    assert snapshot.estimated_tokens <= snapshot.token_budget
    assert snapshot.metadata.attributes["token_count_method"] == "approximate_character_heuristic"


def test_required_context_overflow_and_long_current_message():
    manager = ContextManager(ApproximateTokenCounter())
    current = ContextMessage(role="user", content="very long " * 1000)
    with pytest.raises(ValueError, match="exceed token budget"):
        manager.build_context("c", [], current_message=current, token_budget=5)


def test_truncate_requires_current_user_request():
    manager = ContextManager(ApproximateTokenCounter(), TokenBudgetStrategy())
    with pytest.raises(ValueError, match="Current user request"):
        manager.truncate_context([ContextMessage(role="user", content="cannot fit")], token_budget=0)


def test_summary_and_system_current_budget_overflow_are_explicit():
    manager = ContextManager(ApproximateTokenCounter())
    current = ContextMessage(role="user", content="当前请求不能截断")
    with pytest.raises(ValueError, match="exceed token budget"):
        manager.build_context("c", [], current_message=current, token_budget=30,
                              summary="摘要内容 " * 100)
    with pytest.raises(ValueError, match="exceed token budget"):
        manager.build_context("c", [], current_message=current, token_budget=5,
                              system_messages=[ContextMessage(role="system", content="系统指令 " * 20)])


def test_all_strategies_return_snapshots_within_budget_and_keep_chinese_request():
    from experiments.e3_state_memory.context.context_strategy import LastNStrategy, SummaryRecentStrategy

    messages = [ContextMessage(role="user", content="早期内容 " * 10),
                ContextMessage(role="assistant", content="近期内容")]
    current = ContextMessage(role="user", content="请保留当前中文请求")
    for strategy in (LastNStrategy(3), TokenBudgetStrategy(), SummaryRecentStrategy(3)):
        manager = ContextManager(ApproximateTokenCounter(), strategy)
        snapshot = manager.build_context("c", messages, current_message=current, token_budget=100,
                                        summary="历史摘要", strategy=strategy)
        assert snapshot.estimated_tokens <= snapshot.token_budget
        assert snapshot.current_message.content == "请保留当前中文请求"
        assert "近期内容" in " ".join(m.content for m in snapshot.recent_messages)
