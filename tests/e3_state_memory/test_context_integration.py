"""Small reproducible labelled context-retention dataset and integration checks."""

from experiments.e3_state_memory.context.context_builder import ContextBuilder
from experiments.e3_state_memory.context.context_manager import ContextManager
from experiments.e3_state_memory.context.context_strategy import LastNStrategy, TokenBudgetStrategy, SummaryRecentStrategy
from experiments.e3_state_memory.context.token_counter import ApproximateTokenCounter
from experiments.e3_state_memory.conversation.conversation_manager import ConversationManager
from experiments.e3_state_memory.schemas.message_schema import MessageRole
from experiments.e3_state_memory.storage.database import Database
import time


DATASET = [
    {"role": "user", "text": "项目代号是 Orion。", "fact": "Orion"},
    {"role": "assistant", "text": "我会记录项目代号。"},
    {"role": "user", "text": "预算上限为 25000 元。", "fact": "25000"},
    {"role": "assistant", "text": "收到，预算上限为 25000 元。"},
    {"role": "user", "text": "后续报告按月比较。", "fact": "按月比较"},
    {"role": "assistant", "text": "明白。"},
]


def test_three_strategies_reproducible_metrics_and_integrity(tmp_path):
    conversations = ConversationManager(Database(tmp_path / "eval.db")); conv = conversations.create_conversation(
        metadata={"e3_summary": "项目代号是 Orion；报告按月比较。"})
    for row in DATASET:
        conversations.add_message(conv.conversation_id,
            MessageRole.USER if row["role"] == "user" else MessageRole.ASSISTANT, row["text"])
    strategies = [LastNStrategy(2), TokenBudgetStrategy(), SummaryRecentStrategy(2)]
    results = {}
    for strategy in strategies:
        builder = ContextBuilder(conversations, ContextManager(ApproximateTokenCounter(), strategy))
        start = time.perf_counter()
        snapshots = [builder.build_context(conv.conversation_id, "继续按月比较 Orion。", token_budget=100,
                                         strategy=strategy, system_instructions="遵守用户要求。")
                     for _ in range(100)]
        elapsed_ms = (time.perf_counter() - start) * 1000 / len(snapshots)
        snapshot = snapshots[-1]
        text = " ".join(m.content for m in snapshot.recent_messages) + " " + (snapshot.summary or "")
        results[strategy.name] = {
            "estimated_tokens": snapshot.estimated_tokens,
            "retention_rate": sum(1 for fact in ("Orion", "25000", "按月比较") if fact in text) / 3,
            "request_preserved": snapshot.current_message.content == "继续按月比较 Orion。",
            "budget_violation": snapshot.estimated_tokens > snapshot.token_budget,
            "mean_construction_ms": elapsed_ms,
        }
    assert all(row["request_preserved"] and not row["budget_violation"] for row in results.values())
    assert set(results) == {"last_n", "token_budget", "summary_recent"}
