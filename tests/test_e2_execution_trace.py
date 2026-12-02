import json

import pytest

from experiments.e2_planning_execution.execution_trace import (
    ExecutionTrace,
)


@pytest.fixture
def trace():

    recorder = ExecutionTrace()

    recorder.start_plan(
        plan_id="plan_001",
        user_request="Calculate the sum.",
        execution_order=["task_001"],
    )

    return recorder


def test_trace_creation(trace):

    assert trace.plan_id == "plan_001"

    assert trace.user_request == "Calculate the sum."

    assert trace.execution_order == ["task_001"]

    assert trace.started_at is not None


def test_record_task_success(trace):

    trace.start_task(
        task_id="task_001",
        tool_name="calculate_sum",
        arguments={"values": [10, 20, 30]},
    )

    trace.finish_task(
        task_id="task_001",
        status="completed",
        result={"result": 60},
    )

    record = trace.tasks[0]

    assert record["status"] == "completed"

    assert record["result"]["result"] == 60

    assert record["error"] is None

    assert record["duration_ms"] >= 0

    assert record["completed_at"] is not None


def test_record_task_failure(trace):

    trace.start_task(
        task_id="task_001",
        tool_name="calculate_sum",
        arguments={"values": []},
    )

    trace.finish_task(
        task_id="task_001",
        status="failed",
        error="Invalid input.",
    )

    assert trace.tasks[0]["status"] == "failed"

    assert trace.tasks[0]["error"] == "Invalid input."


def test_record_skipped_task(trace):

    trace.start_task(
        task_id="task_001",
        tool_name="calculate_sum",
        arguments={},
    )

    trace.finish_task(
        task_id="task_001",
        status="skipped",
    )

    assert trace.tasks[0]["status"] == "skipped"


def test_reject_duplicate_task(trace):

    trace.start_task(
        "task_001",
        "calculate_sum",
        {"values": [1, 2]},
    )

    with pytest.raises(ValueError):

        trace.start_task(
            "task_001",
            "calculate_sum",
            {"values": [3, 4]},
        )


def test_reject_unknown_task(trace):

    with pytest.raises(KeyError):

        trace.finish_task(
            "unknown_task",
            status="completed",
        )


def test_reject_invalid_status(trace):

    trace.start_task(
        "task_001",
        "calculate_sum",
        {"values": [1, 2]},
    )

    with pytest.raises(ValueError):

        trace.finish_task(
            "task_001",
            status="pending",
        )


def test_reject_failure_without_error(trace):

    trace.start_task(
        "task_001",
        "calculate_sum",
        {"values": []},
    )

    with pytest.raises(ValueError):

        trace.finish_task(
            "task_001",
            status="failed",
        )


def test_finish_plan_and_generate_summary(trace):

    trace.start_task(
        "task_001",
        "calculate_sum",
        {"values": [10, 20, 30]},
    )

    trace.finish_task(
        "task_001",
        status="completed",
        result={"result": 60},
    )

    trace.finish_plan(
        {
            "total_tasks": 1,
            "success": True,
        }
    )

    data = trace.to_dict()

    assert data["plan_id"] == "plan_001"

    assert data["summary"]["completed_tasks"] == 1

    assert data["summary"]["failed_tasks"] == 0

    assert data["summary"]["duration_ms"] >= 0


def test_reject_export_before_completion(trace):

    with pytest.raises(RuntimeError):

        trace.to_dict()


def test_save_trace_to_json(trace, tmp_path):

    trace.start_task(
        "task_001",
        "calculate_sum",
        {"values": [10, 20, 30]},
    )

    trace.finish_task(
        "task_001",
        status="completed",
        result={"result": 60},
    )

    trace.finish_plan({"success": True})

    output = tmp_path / "traces" / "trace.json"

    saved_path = trace.save(output)

    assert saved_path.exists()

    with saved_path.open("r", encoding="utf-8") as file:

        data = json.load(file)

    assert data["tasks"][0]["result"]["result"] == 60


def test_plan_cannot_finish_with_running_task(trace):

    trace.start_task(
        "task_001",
        "calculate_sum",
        {"values": [1, 2]},
    )

    with pytest.raises(RuntimeError):

        trace.finish_plan({"success": True})


def test_plan_cannot_start_twice(trace):

    with pytest.raises(RuntimeError):

        trace.start_plan(
            "plan_002",
            "Another request",
            [],
        )


def test_record_resolved_arguments(trace):

    trace.start_task(
        task_id="task_001",
        tool_name="calculate_sum",
        arguments={
            "values": [
                {"$ref": "task_000", "path": "result"},
                20,
            ]
        },
    )

    resolved_arguments = {"values": [60.0, 20]}

    trace.set_resolved_arguments(
        task_id="task_001",
        resolved_arguments=resolved_arguments,
    )

    assert trace.tasks[0]["resolved_arguments"] == resolved_arguments


def test_reject_resolved_arguments_for_unknown_task(trace):

    with pytest.raises(KeyError):

        trace.set_resolved_arguments(
            task_id="unknown_task",
            resolved_arguments={"values": [1, 2]},
        )


def test_reject_duplicate_resolved_arguments(trace):

    trace.start_task(
        task_id="task_001",
        tool_name="calculate_sum",
        arguments={"values": [1, 2]},
    )

    trace.set_resolved_arguments(
        task_id="task_001",
        resolved_arguments={"values": [1, 2]},
    )

    with pytest.raises(ValueError):

        trace.set_resolved_arguments(
            task_id="task_001",
            resolved_arguments={"values": [3, 4]},
        )
