"""Reproducible synthetic comparison of no-memory, history-only, and long-term memory."""

import json
import statistics
import tempfile
import time
from pathlib import Path

from ..e1_tool_calling.registry import build_default_registry
from ..e2_planning_execution.execution_engine import ExecutionEngine
from ..e2_planning_execution.planner import PlannerError, PlannerValidationError
from ..e2_planning_execution.task_schema import TaskPlan
from .agent import AgentRuntime, AgentRuntimeConfig, MemoryScopeGrant
from .context.context_builder import ContextBuilder
from .context.context_manager import ContextManager
from .context.context_strategy import TokenBudgetStrategy
from .context.token_counter import ApproximateTokenCounter
from .conversation.conversation_manager import ConversationManager
from .memory_extractor import RuleBasedMemoryExtractor
from .memory_manager import MemoryManager
from .memory_retriever import MemoryRetriever
from .schemas.memory_schema import MemoryScope
from .schemas.message_schema import MessageRole
from .storage.database import Database


BACKGROUND = (
    "My project is about sales forecasting using machine learning. "
    "Quarterly sales were 100, 120, and 140."
)
REQUEST = "Calculate the average sales for my forecasting project."
EXPECTED_RESPONSE = "Average quarterly sales: 120.0"
REPETITIONS = 30


class EvaluationPlanner:
    """Deterministic planner: it can act only when scoped context exposes the data."""

    def __init__(self):
        self.requests: list[str] = []

    def plan(self, request: str) -> TaskPlan:
        self.requests.append(request)
        if "Current user request (preserve this as the plan request):\n" not in request:
            raise PlannerValidationError("Context adapter did not preserve the current request")
        current = request.split("Current user request (preserve this as the plan request):\n", 1)[1]
        if not current.strip().casefold().startswith("calculate"):
            raise PlannerError("No tool action requested")
        if "Quarterly sales were 100, 120, and 140" not in request:
            raise PlannerValidationError("Required sales facts were not available to the planner")
        return TaskPlan(
            plan_id="evaluation_sales_average",
            user_request=request,
            tasks=[{
                "task_id": "evaluation_average",
                "description": "Compute mean quarterly sales",
                "tool_name": "calculate_average",
                "arguments": {"values": [100, 120, 140]},
            }],
        )


class EvaluationAnswerer:
    def generate(self, messages):
        for message in messages:
            if message["role"] == "tool":
                result = json.loads(message["content"])
                if result["success"]:
                    data = result["data"]
                    value = data["result"] if isinstance(data, dict) else data
                    return f"Average quarterly sales: {value}"
                return "Sales calculation failed"
        return "The available context does not contain the project sales data."


class NoMemoryExtractor:
    def extract(self, messages, *, scope_type, scope_id):
        return []


def _runtime(database: Database, conversations: ConversationManager, *, long_term: bool) -> AgentRuntime:
    grants = (MemoryScopeGrant(scope_type=MemoryScope.PROJECT, scope_id="eval-project"),) if long_term else ()
    context_manager = ContextManager(ApproximateTokenCounter(), TokenBudgetStrategy())
    return AgentRuntime(
        conversations=conversations,
        context_builder=ContextBuilder(conversations, context_manager),
        memory_manager=MemoryManager(
            database,
            extractor=RuleBasedMemoryExtractor() if long_term else NoMemoryExtractor(),
        ),
        memory_retriever=MemoryRetriever(database),
        planner=EvaluationPlanner(),
        execution_engine=ExecutionEngine(build_default_registry()),
        answer_generator=EvaluationAnswerer(),
        config=AgentRuntimeConfig(token_budget=2048, memory_scopes=grants),
    )


def _percentile(values: list[float], pct: float) -> float:
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, int((len(ordered) - 1) * pct + 0.999999)))
    return ordered[index]


def _run_mode(mode: str, base: Path) -> dict:
    long_term = mode == "long_term_memory"
    database = Database(base / "agent_eval.db")
    conversations = ConversationManager(database)
    runtime = _runtime(database, conversations, long_term=long_term)
    planner = runtime.planner.planner
    latencies = []
    results = []
    planning_requests = []

    # The memory-enabled arm stores a project memory in a real SQLite file in a
    # separate setup conversation, then evaluates new sessions against it.
    if long_term:
        setup = runtime.create_conversation("synthetic project setup")
        setup_result = runtime.run_turn(BACKGROUND, conversation_id=setup.conversation_id)
        if setup_result.failed_stage:
            raise RuntimeError(f"Could not seed evaluation memory: {setup_result.error}")
        if len(setup_result.created_memories) != 1:
            raise RuntimeError("Evaluation setup did not create exactly one project memory")

    for index in range(REPETITIONS):
        conversation = runtime.create_conversation(f"{mode} query {index}")
        if mode == "history_only":
            conversations.add_message(conversation.conversation_id, MessageRole.USER, BACKGROUND)
        started = time.perf_counter()
        result = runtime.run_turn(REQUEST, conversation_id=conversation.conversation_id)
        latencies.append((time.perf_counter() - started) * 1000)
        results.append(result)
        planning_requests.append(planner.requests[-1])

    required_fact = "Quarterly sales were 100, 120, and 140"
    injected = [required_fact in request for request in planning_requests]
    relevant_recalled = [
        any(memory.scope_type is MemoryScope.PROJECT and "sales forecasting" in memory.content.casefold()
            for memory in result.retrieved_memories)
        for result in results
    ]
    plan_success = [result.task_plan_id is not None for result in results]
    tool_success = [result.execution_success is True for result in results]
    final_correct = [result.response == EXPECTED_RESPONSE for result in results]
    leaks = sum(
        memory.scope_type is not MemoryScope.PROJECT or memory.scope_id != "eval-project"
        for result in results for memory in result.retrieved_memories
    )
    returned_memories = sum(len(result.retrieved_memories) for result in results)
    tokens = [result.context_token_usage for result in results if result.context_token_usage is not None]

    return {
        "mode": mode,
        "queries": REPETITIONS,
        "memory_recall_accuracy": sum(relevant_recalled) / REPETITIONS,
        "cross_session_recall_accuracy": (sum(relevant_recalled) / REPETITIONS) if long_term else 0.0,
        "context_injection_success_rate": sum(injected) / REPETITIONS,
        "task_planning_success_rate": sum(plan_success) / REPETITIONS,
        "tool_execution_success_rate": sum(tool_success) / REPETITIONS,
        "final_answer_accuracy": sum(final_correct) / REPETITIONS,
        "scope_leakage": {"leaked": leaks, "returned": returned_memories},
        "mean_context_token_estimate": statistics.mean(tokens) if tokens else 0,
        "token_count_method": ApproximateTokenCounter.method_name,
        "latency_ms": {
            "mean": statistics.mean(latencies),
            "p50": statistics.median(latencies),
            "p95": _percentile(latencies, 0.95),
            "measurements": len(latencies),
        },
    }


def run_evaluation() -> dict:
    modes = ("no_memory", "history_only", "long_term_memory")
    with tempfile.TemporaryDirectory(prefix="e3_agent_eval_") as directory:
        root = Path(directory)
        results = [_run_mode(mode, root / mode) for mode in modes]
    return {
        "dataset": {
            "kind": "synthetic, fixed, hand-labelled scenario",
            "background": BACKGROUND,
            "query": REQUEST,
            "expected_answer": EXPECTED_RESPONSE,
            "repetitions_per_mode": REPETITIONS,
        },
        "results": results,
        "limitations": [
            "Planner and answer generation are deterministic test doubles; these scores validate wiring, not LLM quality.",
            "Token counts use the approximate character heuristic, not a model tokenizer.",
            "The single synthetic project and query cannot estimate general retrieval or reasoning quality.",
            "Latency is local temporary-SQLite end-to-end latency and excludes network/provider latency.",
        ],
    }


if __name__ == "__main__":
    print(json.dumps(run_evaluation(), ensure_ascii=False, indent=2))
