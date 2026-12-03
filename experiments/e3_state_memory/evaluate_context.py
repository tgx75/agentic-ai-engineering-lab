"""Reproducible local comparison of context strategies using temporary SQLite."""

import json
import math
import statistics
import tempfile
import time
from pathlib import Path

from .context.context_builder import ContextBuilder
from .context.context_manager import ContextManager
from .context.context_strategy import LastNStrategy, SummaryRecentStrategy, TokenBudgetStrategy
from .context.token_counter import ApproximateTokenCounter
from .conversation.conversation_manager import ConversationManager
from .schemas.message_schema import MessageRole
from .storage.database import Database


def _tool_sequences_complete(messages) -> bool:
    for index, message in enumerate(messages):
        calls = message.metadata.get("tool_calls") if message.role == "assistant" else None
        if not calls:
            continue
        expected = {str(call["id"]) for call in calls if isinstance(call, dict) and call.get("id")}
        actual = set()
        cursor = index + 1
        while cursor < len(messages) and messages[cursor].role == "tool":
            actual.add(str(messages[cursor].metadata.get("tool_call_id", "")))
            cursor += 1
        if not expected or actual != expected:
            return False
    return True


def run_evaluation(*, repetitions: int = 200) -> dict:
    with tempfile.TemporaryDirectory(prefix="e3-context-eval-") as temp_dir:
        manager = ConversationManager(Database(Path(temp_dir) / "evaluation.sqlite"))
        conversation = manager.create_conversation(metadata={
            "e3_summary": "项目代号 Orion；后续报告按月比较。",
        })
        rows = [
            (MessageRole.USER, "项目代号是 Orion。", {}),
            (MessageRole.ASSISTANT, "我会记录项目代号。", {}),
            (MessageRole.USER, "预算上限为 25000 元。", {}),
            (MessageRole.ASSISTANT, "预算上限已记录。", {}),
            (MessageRole.USER, "后续报告按月比较。", {}),
            (MessageRole.ASSISTANT, "明白。", {}),
            (MessageRole.ASSISTANT, "", {"tool_calls": [{"id": "call_1"}]}),
            (MessageRole.TOOL, "计算结果 42", {"tool_call_id": "call_1"}),
            (MessageRole.ASSISTANT, "计算完成。", {}),
        ]
        for role, content, metadata in rows:
            manager.add_message(conversation.conversation_id, role, content, metadata=metadata)

        strategies = [LastNStrategy(4), TokenBudgetStrategy(), SummaryRecentStrategy(4)]
        counter = ApproximateTokenCounter()
        output = {}
        for strategy in strategies:
            builder = ContextBuilder(manager, ContextManager(counter, strategy))
            durations = []
            for _ in range(repetitions):
                start = time.perf_counter_ns()
                snapshot = builder.build_context(conversation.conversation_id,
                    "继续按月比较 Orion。", token_budget=160, strategy=strategy,
                    system_instructions="遵守用户要求。")
                durations.append((time.perf_counter_ns() - start) / 1_000_000)
            retained_text = " ".join(m.content for m in snapshot.recent_messages)
            retained_text += " " + (snapshot.summary or "")
            facts = ("Orion", "25000", "按月比较")
            ordered = sorted(durations)
            output[strategy.name] = {
                "estimated_tokens": snapshot.estimated_tokens,
                "context_retention_rate": sum(fact in retained_text for fact in facts) / len(facts),
                "important_fact_retention": sum(fact in retained_text for fact in facts),
                "current_request_preserved": snapshot.current_message.content == "继续按月比较 Orion。",
                "tool_sequence_integrity": _tool_sequences_complete(snapshot.recent_messages),
                "budget_violation": snapshot.estimated_tokens > snapshot.token_budget,
                "mean_latency_ms": statistics.mean(durations),
                "p95_latency_ms": ordered[max(0, math.ceil(len(ordered) * 0.95) - 1)],
                "repetitions": repetitions,
            }
        return {"counter": counter.method_name, "budget": 160, "results": output}


if __name__ == "__main__":
    print(json.dumps(run_evaluation(), ensure_ascii=False, indent=2))
