import pytest

from experiments.e1_tool_calling.registry import (
    build_default_registry,
)

from experiments.e2_planning_execution.task_schema import (
    Task,
    TaskPlan,
    TaskStatus,
)

from experiments.e2_planning_execution.execution_engine import (
    ExecutionEngine,
)

from experiments.e2_planning_execution.dependency_manager import (
    DependencyManager,
)


def create_task(
    task_id,
    tool_name,
    arguments,
    dependencies=None,
):
    return Task(
        task_id=task_id,
        description=f"Execute {task_id}",
        tool_name=tool_name,
        arguments=arguments,
        dependencies=dependencies or [],
    )


@pytest.fixture
def engine():

    return ExecutionEngine(
        registry=build_default_registry(),
        dependency_manager=DependencyManager(),
    )


def test_execute_single_task(engine):

    plan = TaskPlan(
        plan_id="plan_001",
        user_request="Calculate sum.",
        tasks=[
            create_task(
                "task_001",
                "calculate_sum",
                {"values": [10, 20, 30]},
            )
        ],
    )

    summary = engine.execute(plan)

    task = plan.tasks[0]

    assert task.status == TaskStatus.COMPLETED

    assert task.result["operation"] == "sum"

    assert task.result["result"] == 60.0

    assert task.result["count"] == 3

    assert summary["completed_tasks"] == 1

    assert summary["success"] is True

    assert summary["success"] is True


def test_execute_multiple_independent_tasks(engine):

    plan = TaskPlan(
        plan_id="plan_002",
        user_request="Calculate sum and average.",
        tasks=[
            create_task(
                "task_001",
                "calculate_sum",
                {"values": [10, 20, 30]},
            ),
            create_task(
                "task_002",
                "calculate_average",
                {"values": [10, 20, 30]},
            ),
        ],
    )

    summary = engine.execute(plan)

    # 检查求和任务
    assert plan.tasks[0].result["operation"] == "sum"

    assert plan.tasks[0].result["result"] == 60.0

    assert plan.tasks[0].result["count"] == 3

    # 检查平均值任务
    assert plan.tasks[1].result["operation"] == "average"

    assert plan.tasks[1].result["result"] == 20.0

    assert plan.tasks[1].result["count"] == 3

    assert summary["completed_tasks"] == 2

    assert summary["success"] is True


def test_execute_sequential_dependencies(engine):

    plan = TaskPlan(
        plan_id="plan_003",
        user_request="Execute dependent tasks.",
        tasks=[
            create_task(
                "task_001",
                "calculate_sum",
                {"values": [10, 20, 30]},
            ),
            create_task(
                "task_002",
                "calculate_average",
                {"values": [10, 20, 30]},
                dependencies=["task_001"],
            ),
        ],
    )

    summary = engine.execute(plan)

    assert plan.tasks[0].status == TaskStatus.COMPLETED

    assert plan.tasks[1].status == TaskStatus.COMPLETED

    assert summary["completed_tasks"] == 2


def test_failed_task_blocks_dependent_tasks(engine):

    plan = TaskPlan(
        plan_id="plan_004",
        user_request="Test dependency failure.",
        tasks=[
            create_task(
                "task_001",
                "calculate_average",
                {"values": []},
            ),
            create_task(
                "task_002",
                "calculate_sum",
                {"values": [10, 20]},
                dependencies=["task_001"],
            ),
        ],
    )

    summary = engine.execute(plan)

    assert plan.tasks[0].status == TaskStatus.FAILED

    assert plan.tasks[1].status == TaskStatus.SKIPPED

    assert summary["failed_tasks"] == 1

    assert summary["skipped_tasks"] == 1

    assert summary["success"] is False


def test_independent_task_continues_after_failure(engine):

    plan = TaskPlan(
        plan_id="plan_005",
        user_request="Test failure isolation.",
        tasks=[
            create_task(
                "task_001",
                "calculate_average",
                {"values": []},
            ),
            create_task(
                "task_002",
                "calculate_sum",
                {"values": [10, 20]},
            ),
            create_task(
                "task_003",
                "calculate_sum",
                {"values": [30, 40]},
                dependencies=["task_001"],
            ),
        ],
    )

    summary = engine.execute(plan)

    assert plan.tasks[0].status == TaskStatus.FAILED

    assert plan.tasks[1].status == TaskStatus.COMPLETED

    assert plan.tasks[2].status == TaskStatus.SKIPPED

    assert summary["completed_tasks"] == 1

    assert summary["failed_tasks"] == 1

    assert summary["skipped_tasks"] == 1


def test_unknown_tool_is_marked_failed(engine):

    plan = TaskPlan(
        plan_id="plan_006",
        user_request="Test unknown tool.",
        tasks=[
            create_task(
                "task_001",
                "unknown_tool",
                {},
            )
        ],
    )

    summary = engine.execute(plan)

    assert plan.tasks[0].status == TaskStatus.FAILED

    assert plan.tasks[0].error is not None

    assert summary["failed_tasks"] == 1


def test_execution_order_respects_dependencies(engine):

    plan = TaskPlan(
        plan_id="plan_007",
        user_request="Test topological execution.",
        tasks=[
            create_task(
                "task_003",
                "calculate_sum",
                {"values": [30, 40]},
                dependencies=["task_001", "task_002"],
            ),
            create_task(
                "task_001",
                "calculate_sum",
                {"values": [10, 20]},
            ),
            create_task(
                "task_002",
                "calculate_average",
                {"values": [10, 20, 30]},
            ),
        ],
    )

    summary = engine.execute(plan)

    order = summary["execution_order"]

    assert order.index("task_001") < order.index("task_003")

    assert order.index("task_002") < order.index("task_003")

    assert summary["completed_tasks"] == 3


def test_execution_rejects_invalid_plan_type(engine):

    with pytest.raises(TypeError):

        engine.execute({"plan_id": "invalid"})


def test_execution_summary_counts_pending_tasks(engine):

    plan = TaskPlan(
        plan_id="plan_008",
        user_request="Test execution summary.",
        tasks=[
            create_task(
                "task_001",
                "calculate_sum",
                {"values": [10, 20]},
            ),
            create_task(
                "task_002",
                "calculate_average",
                {"values": [10, 20]},
            ),
        ],
    )

    # 不执行，只检查汇总逻辑
    summary = engine._build_summary(
        plan,
        ["task_001", "task_002"],
    )

    assert summary["total_tasks"] == 2

    assert summary["pending_tasks"] == 2

    assert summary["completed_tasks"] == 0

    assert summary["success"] is False


def test_execution_passes_previous_task_result(engine):

    plan = TaskPlan(
        plan_id="plan_009",
        user_request="Calculate a sum and use its result in another sum.",
        tasks=[
            create_task(
                "task_001",
                "calculate_sum",
                {
                    "values": [10, 20, 30],
                },
            ),
            create_task(
                "task_002",
                "calculate_sum",
                {
                    "values": [
                        {
                            "$ref": "task_001",
                            "path": "result",
                        },
                        20,
                    ],
                },
                dependencies=["task_001"],
            ),
        ],
    )

    summary = engine.execute(plan)

    # Task 1: 10 + 20 + 30 = 60
    assert plan.tasks[0].result["result"] == 60.0

    # Task 2: 60 + 20 = 80
    assert plan.tasks[1].result["result"] == 80.0

    assert plan.tasks[0].status == TaskStatus.COMPLETED

    assert plan.tasks[1].status == TaskStatus.COMPLETED

    assert summary["completed_tasks"] == 2

    assert summary["success"] is True


def test_execution_fails_when_result_reference_is_invalid(engine):

    plan = TaskPlan(
        plan_id="plan_010",
        user_request="Test invalid result reference.",
        tasks=[
            create_task(
                "task_001",
                "calculate_sum",
                {
                    "values": [10, 20, 30],
                },
            ),
            create_task(
                "task_002",
                "calculate_sum",
                {
                    "values": [
                        {
                            "$ref": "task_001",
                            "path": "missing_field",
                        },
                        20,
                    ],
                },
                dependencies=["task_001"],
            ),
        ],
    )

    summary = engine.execute(plan)

    assert plan.tasks[0].status == TaskStatus.COMPLETED

    assert plan.tasks[1].status == TaskStatus.FAILED

    assert "不存在字段" in plan.tasks[1].error

    assert summary["completed_tasks"] == 1

    assert summary["failed_tasks"] == 1

    assert summary["success"] is False


def test_execution_generates_complete_trace(engine):

    plan = TaskPlan(
        plan_id="plan_011",
        user_request="Calculate sum and pass the result.",
        tasks=[
            create_task(
                "task_001",
                "calculate_sum",
                {"values": [10, 20, 30]},
            ),
            create_task(
                "task_002",
                "calculate_sum",
                {
                    "values": [
                        {
                            "$ref": "task_001",
                            "path": "result",
                        },
                        20,
                    ],
                },
                dependencies=["task_001"],
            ),
        ],
    )

    summary = engine.execute(plan)

    trace = engine.last_trace

    assert trace is not None

    data = trace.to_dict()

    assert data["plan_id"] == "plan_011"

    assert len(data["tasks"]) == 2

    assert data["tasks"][0]["status"] == "completed"

    assert data["tasks"][1]["status"] == "completed"

    assert data["tasks"][0]["result"]["result"] == 60.0

    assert data["tasks"][1]["result"]["result"] == 80.0

    assert data["summary"]["completed_tasks"] == 2

    assert summary["success"] is True


def test_execution_trace_records_failed_and_skipped_tasks(engine):

    plan = TaskPlan(
        plan_id="plan_012",
        user_request="Test execution failure and dependency blocking.",
        tasks=[
            create_task(
                "task_001",
                "calculate_average",
                {"values": []},
            ),
            create_task(
                "task_002",
                "calculate_sum",
                {"values": [10, 20]},
                dependencies=["task_001"],
            ),
        ],
    )

    summary = engine.execute(plan)

    data = engine.last_trace.to_dict()

    assert plan.tasks[0].status == TaskStatus.FAILED

    assert plan.tasks[1].status == TaskStatus.SKIPPED

    assert data["tasks"][0]["status"] == "failed"

    assert data["tasks"][1]["status"] == "skipped"

    assert data["summary"]["failed_tasks"] == 1

    assert data["summary"]["skipped_tasks"] == 1

    assert summary["success"] is False


def test_execution_trace_can_be_saved(engine, tmp_path, monkeypatch):

    monkeypatch.chdir(tmp_path)

    plan = TaskPlan(
        plan_id="plan_013",
        user_request="Test trace export.",
        tasks=[
            create_task(
                "task_001",
                "calculate_sum",
                {"values": [10, 20, 30]},
            ),
        ],
    )

    engine.execute(
        plan,
        save_trace=True,
    )

    trace = engine.last_trace

    output_path = tmp_path / "reports" / "traces" / f"{trace.trace_id}.json"

    assert output_path.exists()

    import json

    with output_path.open("r", encoding="utf-8") as file:

        data = json.load(file)

    assert data["plan_id"] == "plan_013"

    assert data["tasks"][0]["status"] == "completed"

    assert data["summary"]["success"] is True


def test_execution_trace_records_resolved_arguments(engine):

    plan = TaskPlan(
        plan_id="plan_014",
        user_request="Calculate a sum and use its result in another calculation.",
        tasks=[
            create_task(
                "task_001",
                "calculate_sum",
                {"values": [10, 20, 30]},
            ),
            create_task(
                "task_002",
                "calculate_sum",
                {
                    "values": [
                        {
                            "$ref": "task_001",
                            "path": "result",
                        },
                        20,
                    ]
                },
                dependencies=["task_001"],
            ),
        ],
    )

    summary = engine.execute(plan)

    trace_data = engine.last_trace.to_dict()

    first_task = trace_data["tasks"][0]
    second_task = trace_data["tasks"][1]

    assert summary["success"] is True

    assert first_task["arguments"] == {"values": [10, 20, 30]}

    assert second_task["arguments"]["values"][0] == {
        "$ref": "task_001",
        "path": "result",
    }

    assert second_task["resolved_arguments"] == {"values": [60.0, 20]}

    assert second_task["result"]["result"] == 80.0
