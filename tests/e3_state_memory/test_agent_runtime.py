import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from experiments.e1_tool_calling.registry import build_default_registry
from experiments.e2_planning_execution.execution_engine import ExecutionEngine
from experiments.e2_planning_execution.planner import (
    PlannerError, PlannerResponseError, PlannerValidationError,
)
from experiments.e2_planning_execution.task_schema import TaskPlan
from experiments.e3_state_memory.agent import AgentRuntime, AgentRuntimeConfig, MemoryScopeGrant
from experiments.e3_state_memory.context.context_builder import ContextBuilder
from experiments.e3_state_memory.context.context_manager import ContextManager
from experiments.e3_state_memory.context.context_strategy import TokenBudgetStrategy
from experiments.e3_state_memory.context.token_counter import ApproximateTokenCounter
from experiments.e3_state_memory.conversation.conversation_manager import ConversationManager
from experiments.e3_state_memory.memory_extractor import MemoryCandidate, RuleBasedMemoryExtractor
from experiments.e3_state_memory.memory_manager import MemoryManager
from experiments.e3_state_memory.memory_retriever import MemoryRetriever
from experiments.e3_state_memory.schemas.memory_schema import MemoryScope, MemoryType
from experiments.e3_state_memory.schemas.message_schema import MessageRole
from experiments.e3_state_memory.storage.database import Database


class ScriptedPlanner:
    def __init__(self, *, fail_validation=False, invalid_arguments=False):
        self.requests = []
        self.fail_validation = fail_validation
        self.invalid_arguments = invalid_arguments

    def plan(self, request):
        self.requests.append(request)
        if self.fail_validation:
            raise PlannerValidationError("invalid scripted plan")
        current_request = request.split(
            "Current user request (preserve this as the plan request):\n", 1
        )[-1].strip().casefold()
        if not current_request.startswith("calculate"):
            raise PlannerError("No tool task is needed for this context statement")
        memory_line = next((line for line in request.splitlines() if "Project context:" in line), "")
        if "sales forecasting" not in memory_line:
            raise PlannerValidationError("planner did not receive the project memory")
        import re
        memory_content = memory_line.split("content=", 1)[-1]
        values = [float(value) for value in re.findall(r"\b\d+(?:\.\d+)?\b", memory_content)]
        if not values:
            raise PlannerValidationError("project memory did not contain numeric sales data")
        return TaskPlan(
            plan_id="plan_sales_average",
            user_request=request,
            tasks=[{
                "task_id": "average_sales",
                "description": "Calculate mean sales from the saved project context",
                "tool_name": "calculate_average",
                "arguments": {"values": [] if self.invalid_arguments else values},
            }],
        )


class CapturingAnswerGenerator:
    def __init__(self, *, fail=False):
        self.calls = []
        self.fail = fail

    def generate(self, messages):
        self.calls.append(messages)
        if self.fail:
            raise RuntimeError("simulated response generation failure")
        tool = next((item for item in messages if item["role"] == "tool"), None)
        if tool:
            payload = json.loads(tool["content"])
            if not payload["success"]:
                return "The requested calculation failed."
            value = payload["data"]
            if isinstance(value, dict):
                value = value["result"]
            return f"Average sales is {value}."
        return "Project context saved for this conversation."


class FailingExtractor:
    def extract(self, messages, *, scope_type, scope_id):
        raise RuntimeError("simulated extraction failure")


class DependencyFailurePlanner:
    def plan(self, request):
        return TaskPlan(
            plan_id="plan_dependency_failure",
            user_request=request,
            tasks=[
                {"task_id": "bad_average", "description": "Fail validation",
                 "tool_name": "calculate_average", "arguments": {"values": []}},
                {"task_id": "dependent_sum", "description": "Blocked by failed average",
                 "tool_name": "calculate_sum", "arguments": {"values": [3, 4]},
                 "dependencies": ["bad_average"]},
            ],
        )


class LargeToolCallPlanner:
    def plan(self, request):
        return TaskPlan(
            plan_id="plan_large_tool_context",
            user_request=request,
            tasks=[{
                "task_id": "large_average",
                "description": "Average a long list",
                "tool_name": "calculate_average",
                "arguments": {"values": list(range(100))},
            }],
        )


class FixedPlanPlanner:
    def __init__(self, plan):
        self.plan_value = plan

    def plan(self, request):
        return self.plan_value.model_copy(deep=True)


class ChainedPlannerFailure:
    def plan(self, request):
        try:
            raise ConnectionError("provider unavailable")
        except ConnectionError as cause:
            raise PlannerError("planning provider failed") from cause


class MalformedPlannerResponse:
    def plan(self, request):
        raise PlannerResponseError("invalid planner JSON")


def make_runtime(tmp_path: Path, *, planner=None, answerer=None, extractor=None,
                 grants=(), conflict_resolver=None, token_budget=1000):
    database = Database(tmp_path / "agent-runtime.db")
    conversations = ConversationManager(database)
    counter = ApproximateTokenCounter()
    context_manager = ContextManager(counter, TokenBudgetStrategy())
    runtime = AgentRuntime(
        conversations=conversations,
        context_builder=ContextBuilder(conversations, context_manager),
        memory_manager=MemoryManager(database, extractor=extractor or RuleBasedMemoryExtractor()),
        memory_retriever=MemoryRetriever(database),
        planner=planner or ScriptedPlanner(),
        execution_engine=ExecutionEngine(build_default_registry()),
        answer_generator=answerer or CapturingAnswerGenerator(),
        config=AgentRuntimeConfig(
            token_budget=token_budget,
            memory_scopes=tuple(MemoryScopeGrant(**grant) if isinstance(grant, dict) else grant for grant in grants),
        ),
        conflict_resolver=conflict_resolver,
    )
    return database, conversations, runtime


def test_project_memory_crosses_sessions_and_drives_e2_plan_and_e1_tool(tmp_path):
    project = MemoryScopeGrant(scope_type=MemoryScope.PROJECT, scope_id="sales-project-1")
    planner = ScriptedPlanner()
    answerer = CapturingAnswerGenerator()
    db, conversations, runtime = make_runtime(
        tmp_path, planner=planner, answerer=answerer, grants=[project]
    )
    first = runtime.create_conversation("Project setup")
    first_turn = runtime.run_turn(
        "My project is about sales forecasting using machine learning. "
        "Quarterly sales were 100, 120, and 140.",
        conversation_id=first.conversation_id,
    )
    assert first_turn.status == "completed_without_execution"
    assert len(first_turn.created_memories) == 1
    saved = runtime.memory_manager.repository.get(first_turn.created_memories[0])
    assert saved.scope_type is MemoryScope.PROJECT
    assert saved.scope_id == "sales-project-1"

    second = runtime.create_conversation("Analysis")
    result = runtime.run_turn(
        "Calculate the average sales for my forecasting project.",
        conversation_id=second.conversation_id,
    )
    assert result.execution_success is True
    assert result.response == "Average sales is 120.0."
    assert result.task_plan_id == "plan_sales_average"
    assert result.trace_id
    assert [memory.memory_id for memory in result.retrieved_memories] == [saved.memory_id]
    assert "user: My project is about" not in planner.requests[-1]
    assert "Project context: sales forecasting" in planner.requests[-1]
    assert source_message_id(saved.memory_id, conversations, first.conversation_id) in planner.requests[-1]
    assert result.user_message_id != first_turn.user_message_id
    assert runtime.execution_engine.last_trace.user_request == "Calculate the average sales for my forecasting project."

    history = conversations.get_messages(second.conversation_id)
    assert [item.role for item in history] == [
        MessageRole.USER, MessageRole.ASSISTANT, MessageRole.TOOL, MessageRole.ASSISTANT,
    ]
    tool_call_record = history[1]
    assert tool_call_record.metadata["tool_calls"][0]["function"]["name"] == "calculate_average"
    assert history[2].metadata["tool_call_id"] == "average_sales"
    assert tool_call_record.metadata["e2_task"]["task_id"] == "average_sales"
    assert tool_call_record.metadata["e2_task"]["effective_arguments"] == {
        "values": [100.0, 120.0, 140.0]
    }
    assert history[-1].content == result.response

    with db.connection() as conn:
        link = conn.execute(
            "SELECT conversation_id, message_id, plan_id, trace_id, status FROM execution_links WHERE trace_id=?",
            (result.trace_id,),
        ).fetchone()
    assert tuple(link) == (second.conversation_id, result.user_message_id,
                           result.task_plan_id, result.trace_id, "succeeded")
    assert "trace" not in tool_call_record.metadata

    # A new Database/Repository/Runtime instance sees the same persisted project memory.
    reopened_planner = ScriptedPlanner()
    reopened_db, reopened_conversations, reopened_runtime = make_runtime(
        tmp_path, planner=reopened_planner, grants=[project]
    )
    third = reopened_runtime.create_conversation("after restart")
    after_restart = reopened_runtime.run_turn(
        "Calculate the average sales for my forecasting project.",
        conversation_id=third.conversation_id,
    )
    assert after_restart.execution_success is True
    assert after_restart.retrieved_memories[0].memory_id == saved.memory_id


def test_scope_grants_isolate_user_project_task_and_conversation_memories(tmp_path):
    user = MemoryScopeGrant(scope_type=MemoryScope.USER, scope_id="user-17")
    project = MemoryScopeGrant(scope_type=MemoryScope.PROJECT, scope_id="project-A")
    task = MemoryScopeGrant(scope_type=MemoryScope.TASK, scope_id="task-9")
    db, conversations, runtime = make_runtime(tmp_path, grants=[user, project, task])
    source_conversation = runtime.create_conversation("source")
    source_message = conversations.add_message(source_conversation.conversation_id, MessageRole.USER,
                                               "Sales forecasting project analysis")
    for memory_id, scope_type, scope_id, memory_type in [
        ("user-memory", MemoryScope.USER, "user-17", MemoryType.USER_PREFERENCE),
        ("project-memory", MemoryScope.PROJECT, "project-A", MemoryType.PROJECT_CONTEXT),
        ("other-project", MemoryScope.PROJECT, "project-B", MemoryType.PROJECT_CONTEXT),
        ("task-memory", MemoryScope.TASK, "task-9", MemoryType.TASK_CONTEXT),
        ("conversation-memory", MemoryScope.CONVERSATION, source_conversation.conversation_id, MemoryType.FACT),
    ]:
        memory = runtime.memory_manager.repository.create
        from experiments.e3_state_memory.schemas.memory_schema import Memory, MemorySource
        created = Memory(memory_id=memory_id, scope_type=scope_type, scope_id=scope_id,
                         memory_type=memory_type, content=f"Sales forecasting project analysis {memory_id}")
        memory(created)
        runtime.memory_manager.repository.add_source(
            memory_id, MemorySource(conversation_id=source_conversation.conversation_id,
                                    message_id=source_message.message_id, excerpt=source_message.content)
        )

    isolated = runtime.create_conversation("isolated target")
    isolated_source = conversations.add_message(
        isolated.conversation_id, MessageRole.USER, "Sales forecasting private note"
    )
    from experiments.e3_state_memory.schemas.memory_schema import Memory, MemorySource
    current_conversation_memory = Memory(
        scope_type=MemoryScope.CONVERSATION, scope_id=isolated.conversation_id,
        memory_type=MemoryType.FACT, content="Sales forecasting private note for current conversation",
    )
    runtime.memory_manager.repository.create(current_conversation_memory)
    runtime.memory_manager.repository.add_source(
        current_conversation_memory.memory_id,
        MemorySource(conversation_id=isolated.conversation_id,
                     message_id=isolated_source.message_id, excerpt=isolated_source.content),
    )
    result = runtime.run_turn("Sales forecasting project analysis", conversation_id=isolated.conversation_id)
    found = {memory.memory_id for memory in result.retrieved_memories}
    assert found == {"user-memory", "project-memory", "task-memory", current_conversation_memory.memory_id}
    assert "other-project" not in found
    assert "conversation-memory" not in found


def test_memory_update_conflict_resolution_and_explicit_withdrawal(tmp_path):
    user = MemoryScopeGrant(scope_type=MemoryScope.USER, scope_id="user-23")
    db, conversations, runtime = make_runtime(tmp_path, grants=[user])
    conversation = runtime.create_conversation("preferences")
    initial = runtime.run_turn("I prefer monthly sales reports.", conversation_id=conversation.conversation_id)
    assert len(initial.created_memories) == 1
    memory_id = initial.created_memories[0]

    updated = runtime.run_turn("I now prefer weekly sales reports.", conversation_id=conversation.conversation_id)
    assert updated.updated_memories == [memory_id]
    current = runtime.memory_manager.repository.get(memory_id)
    assert "weekly sales reports" in current.content
    assert "monthly sales reports" in current.metadata["previous_values"][0]["content"]
    assert len(runtime.memory_manager.repository.list_sources(memory_id)) == 2

    # Create a separate memory to verify that a user withdrawal is audited and excluded.
    another = conversations.add_message(conversation.conversation_id, MessageRole.USER,
                                       "I prefer monthly sales reports.")
    from experiments.e3_state_memory.schemas.memory_schema import Memory, MemorySource
    second_memory = Memory(scope_type=MemoryScope.USER, scope_id="user-23",
                           memory_type=MemoryType.USER_PREFERENCE, content="monthly sales reports")
    runtime.memory_manager.repository.create(second_memory)
    runtime.memory_manager.repository.add_source(
        second_memory.memory_id,
        MemorySource(conversation_id=conversation.conversation_id,
                     message_id=another.message_id, excerpt=another.content),
    )
    withdrawn = runtime.run_turn("Please forget that I prefer monthly sales reports.",
                                 conversation_id=conversation.conversation_id)
    assert second_memory.memory_id in withdrawn.revoked_memories
    assert runtime.memory_manager.repository.get(second_memory.memory_id).status.value == "deleted"
    sources = runtime.memory_manager.repository.list_sources(second_memory.memory_id)
    assert len(sources) == 2
    assert sources[-1].excerpt == "Please forget that I prefer monthly sales reports."
    assert second_memory.memory_id not in {m.memory_id for m in withdrawn.retrieved_memories}


def test_failed_planning_and_response_generation_keep_failure_state_traceable(tmp_path):
    db, conversations, runtime = make_runtime(tmp_path, planner=ScriptedPlanner(fail_validation=True))
    conversation = runtime.create_conversation()
    failed = runtime.run_turn("Calculate an average.", conversation_id=conversation.conversation_id)
    assert failed.status == "failed"
    assert failed.failed_stage == "planning"
    assert failed.execution_success is None
    history = conversations.get_messages(conversation.conversation_id)
    assert [message.role for message in history] == [MessageRole.USER, MessageRole.ASSISTANT]
    assert history[-1].metadata["failed_stage"] == "planning"

    successful_planner = ScriptedPlanner()
    answerer = CapturingAnswerGenerator(fail=True)
    db2, conversations2, runtime2 = make_runtime(tmp_path / "answer-failure", planner=successful_planner,
                                                 answerer=answerer,
                                                 grants=[MemoryScopeGrant(scope_type=MemoryScope.PROJECT,
                                                                          scope_id="sales-project-1")])
    setup = runtime2.create_conversation()
    runtime2.run_turn("My project is about sales forecasting. Quarterly sales were 100 and 120.",
                      conversation_id=setup.conversation_id)
    analysis = runtime2.create_conversation()
    partial = runtime2.run_turn("Calculate average sales for the sales forecasting project.",
                                 conversation_id=analysis.conversation_id)
    assert partial.status == "response_generation_failed"
    assert partial.execution_success is True
    assert partial.trace_id
    assert partial.assistant_message_id
    assert len(conversations2.get_messages(analysis.conversation_id)) == 4


def test_chained_planner_provider_failure_is_not_routed_as_conversation(tmp_path):
    _, conversations, runtime = make_runtime(tmp_path, planner=ChainedPlannerFailure())
    conversation = runtime.create_conversation()
    result = runtime.run_turn("Tell me a joke.", conversation_id=conversation.conversation_id)
    assert result.status == "failed"
    assert result.failed_stage == "planning"
    assert result.execution_success is None
    history = conversations.get_messages(conversation.conversation_id)
    assert [message.metadata.get("failed_stage") for message in history] == [None, "planning"]


def test_planner_response_parse_failure_is_not_routed_as_conversation(tmp_path):
    _, conversations, runtime = make_runtime(tmp_path, planner=MalformedPlannerResponse())
    conversation = runtime.create_conversation()
    result = runtime.run_turn("Tell me a joke.", conversation_id=conversation.conversation_id)
    assert result.status == "failed"
    assert result.failed_stage == "planning"
    assert result.execution_success is None
    assert conversations.get_messages(conversation.conversation_id)[-1].metadata["failed_stage"] == "planning"


def test_memory_extraction_failure_does_not_erase_successful_turn(tmp_path):
    db, conversations, runtime = make_runtime(tmp_path, extractor=FailingExtractor())
    conversation = runtime.create_conversation()
    result = runtime.run_turn("My project is about sales forecasting.",
                              conversation_id=conversation.conversation_id)
    assert result.status == "completed_without_execution"
    assert "simulated extraction failure" in result.memory_extraction_error
    assert len(conversations.get_messages(conversation.conversation_id)) == 2


def test_tool_failure_is_recorded_as_failed_execution_without_false_success(tmp_path):
    project = MemoryScopeGrant(scope_type=MemoryScope.PROJECT, scope_id="sales-project-1")
    db, conversations, runtime = make_runtime(
        tmp_path, planner=ScriptedPlanner(invalid_arguments=True), grants=[project]
    )
    setup = runtime.create_conversation()
    runtime.run_turn("My project is about sales forecasting. Quarterly sales were 100 and 120.",
                     conversation_id=setup.conversation_id)
    conversation = runtime.create_conversation()
    result = runtime.run_turn("Calculate average sales for the sales forecasting project.",
                              conversation_id=conversation.conversation_id)
    assert result.status == "execution_completed_with_errors"
    assert result.execution_success is False
    assert result.trace_id
    history = conversations.get_messages(conversation.conversation_id)
    assert history[2].metadata["agent_record_type"] == "tool_result"
    assert json.loads(history[2].content)["success"] is False
    with db.connection() as conn:
        row = conn.execute("SELECT status FROM execution_links WHERE trace_id=?", (result.trace_id,)).fetchone()
    assert row["status"] == "failed"


def test_context_budget_overflow_persists_failure_without_running_tools(tmp_path):
    db, conversations, runtime = make_runtime(tmp_path, token_budget=1)
    conversation = runtime.create_conversation()
    result = runtime.run_turn("Calculate average sales.", conversation_id=conversation.conversation_id)
    assert result.status == "failed"
    assert result.failed_stage == "context"
    assert result.execution_success is None
    assert [message.role for message in conversations.get_messages(conversation.conversation_id)] == [
        MessageRole.USER, MessageRole.ASSISTANT,
    ]


def test_complete_tool_group_that_cannot_fit_is_not_sent_to_answer_model(tmp_path):
    answerer = CapturingAnswerGenerator()
    db, conversations, runtime = make_runtime(
        tmp_path, planner=LargeToolCallPlanner(), answerer=answerer, token_budget=110,
    )
    conversation = runtime.create_conversation()
    result = runtime.run_turn("Calculate average of configured values.",
                              conversation_id=conversation.conversation_id)
    assert result.status == "response_context_overflow"
    assert result.execution_success is True
    assert result.failed_stage == "response_context"
    assert answerer.calls == []
    history = conversations.get_messages(conversation.conversation_id)
    assert [message.role for message in history] == [
        MessageRole.USER, MessageRole.ASSISTANT, MessageRole.TOOL, MessageRole.ASSISTANT,
    ]


def test_unresolved_memory_conflict_is_reported_without_overwriting_existing_value(tmp_path):
    user = MemoryScopeGrant(scope_type=MemoryScope.USER, scope_id="user-33")
    db, conversations, runtime = make_runtime(tmp_path, grants=[user])
    conversation = runtime.create_conversation()
    first = runtime.run_turn("I prefer monthly sales reports.", conversation_id=conversation.conversation_id)
    memory_id = first.created_memories[0]
    second = runtime.run_turn("I prefer weekly sales reports.", conversation_id=conversation.conversation_id)
    assert second.memory_conflicts == [memory_id]
    assert runtime.memory_manager.repository.get(memory_id).content == "monthly sales reports"


def test_dependency_failure_is_traced_and_dependent_tool_is_not_run(tmp_path):
    db, conversations, runtime = make_runtime(
        tmp_path, planner=DependencyFailurePlanner(), answerer=CapturingAnswerGenerator()
    )
    conversation = runtime.create_conversation()
    result = runtime.run_turn("Run the dependent calculation.", conversation_id=conversation.conversation_id)
    assert result.status == "execution_completed_with_errors"
    assert result.execution_success is False
    assert result.execution_summary["failed_tasks"] == 1
    assert result.execution_summary["skipped_tasks"] == 1
    history = conversations.get_messages(conversation.conversation_id)
    tool_results = [message for message in history if message.role is MessageRole.TOOL]
    assert [json.loads(message.content)["status"] for message in tool_results] == ["failed", "skipped"]
    task_calls = [message for message in history
                  if message.role is MessageRole.ASSISTANT and "tool_calls" in message.metadata]
    assert [message.metadata["e2_task"]["task_id"] for message in task_calls] == [
        "bad_average", "dependent_sum"
    ]
    assert task_calls[1].metadata["e2_task"]["dependencies"] == ["bad_average"]
    assert task_calls[1].metadata["e2_task"]["status"] == "skipped"


@pytest.mark.parametrize("tasks,expected_order,expected_statuses", [
    ([
        {"task_id": "independent_a", "description": "first", "tool_name": "calculate_sum",
         "arguments": {"values": [1, 2]}},
        {"task_id": "independent_b", "description": "second", "tool_name": "calculate_sum",
         "arguments": {"values": [3, 4]}},
    ], ["independent_a", "independent_b"], ["completed", "completed"]),
    ([
        {"task_id": "dependent_b", "description": "depends on a", "tool_name": "calculate_sum",
         "arguments": {"values": [{"$ref": "independent_a", "path": "result"}]},
         "dependencies": ["independent_a"]},
        {"task_id": "independent_a", "description": "base", "tool_name": "calculate_sum",
         "arguments": {"values": [1, 2]}},
    ], ["independent_a", "dependent_b"], ["completed", "completed"]),
    ([
        {"task_id": "chain_c", "description": "third", "tool_name": "calculate_average",
         "arguments": {"values": [{"$ref": "chain_b", "path": "result"}]},
         "dependencies": ["chain_b"]},
        {"task_id": "chain_b", "description": "second", "tool_name": "calculate_sum",
         "arguments": {"values": [{"$ref": "chain_a", "path": "result"}]},
         "dependencies": ["chain_a"]},
        {"task_id": "chain_a", "description": "first", "tool_name": "calculate_sum",
         "arguments": {"values": [1, 2]}},
    ], ["chain_a", "chain_b", "chain_c"], ["completed", "completed", "completed"]),
    ([
        {"task_id": "bad", "description": "fails", "tool_name": "calculate_average",
         "arguments": {"values": []}},
        {"task_id": "independent_ok", "description": "independent", "tool_name": "calculate_sum",
         "arguments": {"values": [8, 9]}},
    ], ["bad", "independent_ok"], ["failed", "completed"]),
    ([
        {"task_id": "prerequisite", "description": "fails", "tool_name": "calculate_average",
         "arguments": {"values": []}},
        {"task_id": "blocked", "description": "must be skipped", "tool_name": "calculate_sum",
         "arguments": {"values": [1, 2]}, "dependencies": ["prerequisite"]},
    ], ["prerequisite", "blocked"], ["failed", "skipped"]),
])
def test_task_history_preserves_topological_order_dependencies_and_outcomes(
    tmp_path, tasks, expected_order, expected_statuses
):
    plan = TaskPlan(plan_id="plan_dag_audit", user_request="execute DAG", tasks=tasks)
    answerer = CapturingAnswerGenerator()
    _, conversations, runtime = make_runtime(
        tmp_path, planner=FixedPlanPlanner(plan), answerer=answerer
    )
    conversation = runtime.create_conversation()
    result = runtime.run_turn("Execute this task plan.", conversation_id=conversation.conversation_id)
    assert result.trace_id
    history = conversations.get_messages(conversation.conversation_id)
    calls = [message for message in history
             if message.role is MessageRole.ASSISTANT and "tool_calls" in message.metadata]
    results = [message for message in history if message.role is MessageRole.TOOL]
    assert [message.metadata["e2_task"]["task_id"] for message in calls] == expected_order
    assert [message.metadata["e2_task"]["task_id"] for message in results] == expected_order
    assert [message.metadata["e2_task"]["status"] for message in calls] == expected_statuses
    assert [json.loads(message.content)["status"] for message in results] == expected_statuses
    # Every call is followed immediately by its own result; independent/dependent
    # task calls are never grouped into a purported parallel invocation.
    task_events = [message for message in history if message.metadata.get("agent_record_type")]
    assert [message.role for message in task_events] == [
        role for _ in expected_order for role in (MessageRole.ASSISTANT, MessageRole.TOOL)
    ]
    for call, result_message in zip(calls, results):
        call_data = call.metadata["e2_task"]
        assert call_data == result_message.metadata["e2_task"]
        assert call.metadata["tool_calls"][0]["id"] == call_data["task_id"]
        assert result_message.metadata["tool_call_id"] == call_data["task_id"]
        assert json.loads(call.metadata["tool_calls"][0]["function"]["arguments"]) == call_data[
            "effective_arguments"
        ]
    if "chain_b" in expected_order:
        assert calls[1].metadata["e2_task"]["resolved_arguments"] == {"values": [3]}
        assert calls[2].metadata["e2_task"]["resolved_arguments"] == {"values": [3]}
    assert answerer.calls
    assert all("task_record" not in message for message in answerer.calls[-1])


def test_memory_candidate_scope_routing_is_explicit_and_type_based(tmp_path):
    grants = [
        MemoryScopeGrant(scope_type=MemoryScope.USER, scope_id="user-actual"),
        MemoryScopeGrant(scope_type=MemoryScope.PROJECT, scope_id="project-actual"),
        MemoryScopeGrant(scope_type=MemoryScope.TASK, scope_id="task-actual"),
    ]
    _, conversations, runtime = make_runtime(tmp_path, grants=grants)
    conversation = runtime.create_conversation()
    source = conversations.add_message(conversation.conversation_id, MessageRole.USER, "source")
    from experiments.e3_state_memory.schemas.memory_schema import Memory, MemorySource
    cases = [
        (MemoryType.USER_PREFERENCE, MemoryScope.USER, (MemoryScope.USER, "user-actual")),
        (MemoryType.PROJECT_CONTEXT, MemoryScope.PROJECT, (MemoryScope.PROJECT, "project-actual")),
        (MemoryType.TASK_CONTEXT, MemoryScope.TASK, (MemoryScope.TASK, "task-actual")),
        # FACT and DECISION scope follows source semantics, not MemoryType.
        (MemoryType.FACT, MemoryScope.USER, (MemoryScope.USER, "user-actual")),
        (MemoryType.FACT, MemoryScope.PROJECT, (MemoryScope.PROJECT, "project-actual")),
        (MemoryType.DECISION, MemoryScope.TASK, (MemoryScope.TASK, "task-actual")),
        (MemoryType.FACT, MemoryScope.CONVERSATION,
         (MemoryScope.CONVERSATION, conversation.conversation_id)),
        (MemoryType.DECISION, MemoryScope.CONVERSATION,
         (MemoryScope.CONVERSATION, conversation.conversation_id)),
        # A contradictory type/hint pair is contained to the source session.
        (MemoryType.USER_PREFERENCE, MemoryScope.PROJECT,
         (MemoryScope.CONVERSATION, conversation.conversation_id)),
    ]
    for memory_type, scope_hint, expected_scope in cases:
        candidate = MemoryCandidate(
            Memory(scope_type=MemoryScope.CONVERSATION, scope_id=conversation.conversation_id,
                   memory_type=memory_type, content="scope audit candidate"),
            MemorySource(conversation_id=conversation.conversation_id,
                         message_id=source.message_id, excerpt="source"),
            scope_hint,
        )
        routed = runtime._route_memory_candidate(candidate)
        assert (routed.memory.scope_type, routed.memory.scope_id) == expected_scope

    # Multiple matching grants do not let the runtime guess a destination.
    ambiguous_runtime = make_runtime(
        tmp_path / "ambiguous",
        grants=[*grants, MemoryScopeGrant(scope_type=MemoryScope.PROJECT, scope_id="project-other")],
    )[2]
    project_candidate = MemoryCandidate(
        Memory(scope_type=MemoryScope.CONVERSATION, scope_id=conversation.conversation_id,
               memory_type=MemoryType.PROJECT_CONTEXT, content="ambiguous project"),
        MemorySource(conversation_id=conversation.conversation_id,
                     message_id=source.message_id, excerpt="source"),
        MemoryScope.PROJECT,
    )
    routed = ambiguous_runtime._route_memory_candidate(project_candidate).memory
    assert (routed.scope_type, routed.scope_id) == (MemoryScope.CONVERSATION, conversation.conversation_id)


def test_user_fact_routes_to_user_scope_and_cross_session_retrieval_requires_grant(tmp_path):
    user_grant = MemoryScopeGrant(scope_type=MemoryScope.USER, scope_id="user-alex")
    _, conversations, runtime = make_runtime(tmp_path, grants=[user_grant])
    first = runtime.create_conversation("identity source")
    saved = runtime.run_turn("My name is Alex.", conversation_id=first.conversation_id)
    assert len(saved.created_memories) == 1
    memory = runtime.memory_manager.repository.get(saved.created_memories[0])
    assert memory.memory_type is MemoryType.FACT
    assert (memory.scope_type, memory.scope_id) == (MemoryScope.USER, "user-alex")

    second = runtime.create_conversation("authorized recall")
    recalled = runtime.run_turn("What is my name, Alex?", conversation_id=second.conversation_id)
    assert memory.memory_id in {item.memory_id for item in recalled.retrieved_memories}

    # A separate runtime without that USER grant cannot retrieve the same row.
    unauthorized_runtime = make_runtime(tmp_path, grants=[])[2]
    third = unauthorized_runtime.create_conversation("unauthorized recall")
    denied = unauthorized_runtime.run_turn("What is my name, Alex?", conversation_id=third.conversation_id)
    assert memory.memory_id not in {item.memory_id for item in denied.retrieved_memories}
    assert conversations.get_conversation(first.conversation_id) is not None


def test_ungranted_user_fact_is_downgraded_to_its_conversation(tmp_path):
    _, conversations, runtime = make_runtime(tmp_path)
    first = runtime.create_conversation()
    result = runtime.run_turn("My name is Alex.", conversation_id=first.conversation_id)
    memory = runtime.memory_manager.repository.get(result.created_memories[0])
    assert (memory.scope_type, memory.scope_id) == (MemoryScope.CONVERSATION, first.conversation_id)
    second = runtime.create_conversation()
    recalled = runtime.run_turn("What is my name, Alex?", conversation_id=second.conversation_id)
    assert memory.memory_id not in {item.memory_id for item in recalled.retrieved_memories}
    assert conversations.get_conversation(second.conversation_id) is not None


def test_project_and_task_scope_cross_session_isolation(tmp_path):
    project_a = MemoryScopeGrant(scope_type=MemoryScope.PROJECT, scope_id="project-a")
    task_a = MemoryScopeGrant(scope_type=MemoryScope.TASK, scope_id="task-a")
    _, _, runtime_a = make_runtime(tmp_path, grants=[project_a, task_a])
    first = runtime_a.create_conversation("project and task source")
    project_result = runtime_a.run_turn(
        "My project is about Agentic AI Engineering Lab.", conversation_id=first.conversation_id
    )
    task_result = runtime_a.run_turn(
        "This task requires validating Scope routing.", conversation_id=first.conversation_id
    )
    project_memory = runtime_a.memory_manager.repository.get(project_result.created_memories[0])
    task_memory = runtime_a.memory_manager.repository.get(task_result.created_memories[0])
    assert (project_memory.scope_type, project_memory.scope_id) == (MemoryScope.PROJECT, "project-a")
    assert (task_memory.scope_type, task_memory.scope_id) == (MemoryScope.TASK, "task-a")

    project_b = MemoryScopeGrant(scope_type=MemoryScope.PROJECT, scope_id="project-b")
    task_b = MemoryScopeGrant(scope_type=MemoryScope.TASK, scope_id="task-b")
    runtime_b = make_runtime(tmp_path, grants=[project_b, task_b])[2]
    isolated = runtime_b.create_conversation("other project and task")
    no_project = runtime_b.run_turn(
        "What is Agentic AI Engineering Lab?", conversation_id=isolated.conversation_id
    )
    no_task = runtime_b.run_turn(
        "What does Scope routing require?", conversation_id=isolated.conversation_id
    )
    assert project_memory.memory_id not in {item.memory_id for item in no_project.retrieved_memories}
    assert task_memory.memory_id not in {item.memory_id for item in no_task.retrieved_memories}

    same_scope_runtime = make_runtime(tmp_path, grants=[project_a, task_a])[2]
    authorized = same_scope_runtime.create_conversation("same project and task")
    project_recall = same_scope_runtime.run_turn(
        "Recall Agentic AI Engineering Lab", conversation_id=authorized.conversation_id
    )
    task_recall = same_scope_runtime.run_turn(
        "Recall Scope routing", conversation_id=authorized.conversation_id
    )
    assert project_memory.memory_id in {item.memory_id for item in project_recall.retrieved_memories}
    assert task_memory.memory_id in {item.memory_id for item in task_recall.retrieved_memories}


def test_unowned_fact_remains_conversation_scoped(tmp_path):
    _, _, runtime = make_runtime(tmp_path)
    first = runtime.create_conversation("temporary fact")
    result = runtime.run_turn(
        "Please remember that the temporary status code is ORBIT 73.",
        conversation_id=first.conversation_id,
    )
    memory = runtime.memory_manager.repository.get(result.created_memories[0])
    assert (memory.scope_type, memory.scope_id) == (MemoryScope.CONVERSATION, first.conversation_id)
    second = runtime.create_conversation("must not inherit temporary fact")
    recalled = runtime.run_turn("What is ORBIT 73?", conversation_id=second.conversation_id)
    assert memory.memory_id not in {item.memory_id for item in recalled.retrieved_memories}


def test_multiple_user_grants_never_choose_an_arbitrary_scope(tmp_path):
    grants = [
        MemoryScopeGrant(scope_type=MemoryScope.USER, scope_id="user-one"),
        MemoryScopeGrant(scope_type=MemoryScope.USER, scope_id="user-two"),
    ]
    _, _, runtime = make_runtime(tmp_path, grants=grants)
    conversation = runtime.create_conversation()
    result = runtime.run_turn("My name is Alex.", conversation_id=conversation.conversation_id)
    memory = runtime.memory_manager.repository.get(result.created_memories[0])
    assert (memory.scope_type, memory.scope_id) == (MemoryScope.CONVERSATION, conversation.conversation_id)


def test_extractor_cannot_attach_candidate_to_another_message_or_conversation(tmp_path):
    from experiments.e3_state_memory.memory_extractor import MemoryCandidate
    from experiments.e3_state_memory.schemas.memory_schema import Memory, MemorySource

    class ForgedSourceExtractor:
        def __init__(self, forged_source):
            self.forged_source = forged_source

        def extract(self, messages, *, scope_type, scope_id):
            return [MemoryCandidate(
                Memory(scope_type=scope_type, scope_id=scope_id,
                       memory_type=MemoryType.FACT, content="forged provenance"),
                self.forged_source,
                MemoryScope.USER,
            )]

    db, conversations, runtime = make_runtime(tmp_path)
    foreign_conversation = runtime.create_conversation("foreign source")
    foreign_message = conversations.add_message(
        foreign_conversation.conversation_id, MessageRole.USER, "foreign source"
    )
    runtime.memory_manager.extractor = ForgedSourceExtractor(MemorySource(
        conversation_id=foreign_conversation.conversation_id,
        message_id=foreign_message.message_id,
        excerpt=foreign_message.content,
    ))
    target = runtime.create_conversation("target")
    result = runtime.run_turn("My name is Alex.", conversation_id=target.conversation_id)
    assert result.created_memories == []
    assert "current user message" in result.memory_extraction_error
    assert runtime.memory_manager.repository.list_all() == []


def test_scope_configuration_rejects_implicit_conversation_or_duplicate_grants():
    with pytest.raises(ValidationError, match="derived from the active conversation"):
        MemoryScopeGrant(scope_type=MemoryScope.CONVERSATION, scope_id="conversation-id")
    grant = MemoryScopeGrant(scope_type=MemoryScope.PROJECT, scope_id="project-id")
    with pytest.raises(ValidationError, match="duplicate grants"):
        AgentRuntimeConfig(memory_scopes=(grant, grant))


def source_message_id(memory_id, conversations, conversation_id):
    memory = conversations.database
    with memory.connection() as conn:
        row = conn.execute(
            "SELECT message_id FROM memory_sources WHERE memory_id=?", (memory_id,)
        ).fetchone()
    assert row is not None
    assert conversations.get_messages(conversation_id)[0].message_id == row["message_id"]
    return row["message_id"]


def test_write_failure_rolls_back_tool_group_and_execution_link(tmp_path, monkeypatch):
    project = MemoryScopeGrant(scope_type=MemoryScope.PROJECT, scope_id="sales-project-1")
    db, conversations, runtime = make_runtime(tmp_path, grants=[project])
    first = runtime.create_conversation()
    runtime.run_turn("My project is about sales forecasting. Quarterly sales were 100 and 120.",
                     conversation_id=first.conversation_id)
    second = runtime.create_conversation()
    original_add = conversations.messages.add

    def fail_on_tool_message(message, *, conn=None):
        if message.role is MessageRole.TOOL:
            raise RuntimeError("simulated SQLite message write failure")
        return original_add(message, conn=conn)

    monkeypatch.setattr(conversations.messages, "add", fail_on_tool_message)
    with pytest.raises(RuntimeError, match="simulated SQLite message write failure"):
        runtime.run_turn("Calculate average sales for the sales forecasting project.",
                         conversation_id=second.conversation_id)
    assert [message.role for message in conversations.get_messages(second.conversation_id)] == [MessageRole.USER]
    with db.connection() as conn:
        count = conn.execute("SELECT COUNT(*) FROM execution_links WHERE conversation_id=?",
                             (second.conversation_id,)).fetchone()[0]
    assert count == 0
