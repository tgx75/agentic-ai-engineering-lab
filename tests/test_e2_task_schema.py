import pytest
from pydantic import ValidationError

from experiments.e2_planning_execution.task_schema import (
    Task,
    TaskPlan,
    TaskStatus,
)


def test_task_creation():

    task = Task(
        task_id="task_001",
        description="Calculate average sales",
        tool_name="calculate_average",
        arguments={"values": [10, 20, 30]},
    )

    assert task.task_id == "task_001"
    assert task.status == TaskStatus.PENDING
    assert task.dependencies == []


def test_task_status():

    task = Task(
        task_id="task_001",
        description="Calculate sum",
        tool_name="calculate_sum",
        status=TaskStatus.COMPLETED,
        result=60,
    )

    assert task.status == TaskStatus.COMPLETED
    assert task.result == 60


def test_task_rejects_self_dependency():

    with pytest.raises(ValidationError):

        Task(
            task_id="task_001",
            description="Invalid task",
            tool_name="calculate_sum",
            dependencies=["task_001"],
        )


def test_task_rejects_duplicate_dependencies():

    with pytest.raises(ValidationError):

        Task(
            task_id="task_003",
            description="Invalid task",
            tool_name="calculate_sum",
            dependencies=["task_001", "task_001"],
        )


def test_task_plan_creation():

    plan = TaskPlan(
        plan_id="plan_001",
        user_request="Analyze sales",
        tasks=[
            Task(
                task_id="task_001",
                description="Load data",
                tool_name="load_data",
            ),
            Task(
                task_id="task_002",
                description="Calculate average",
                tool_name="calculate_average",
                dependencies=["task_001"],
            ),
        ],
    )

    assert len(plan.tasks) == 2


def test_task_plan_rejects_duplicate_task_ids():

    with pytest.raises(ValidationError):

        TaskPlan(
            plan_id="plan_001",
            user_request="Analyze sales",
            tasks=[
                Task(
                    task_id="task_001",
                    description="Task A",
                    tool_name="calculate_sum",
                ),
                Task(
                    task_id="task_001",
                    description="Task B",
                    tool_name="calculate_average",
                ),
            ],
        )


def test_task_plan_rejects_missing_dependency():

    with pytest.raises(ValidationError):

        TaskPlan(
            plan_id="plan_001",
            user_request="Analyze sales",
            tasks=[
                Task(
                    task_id="task_002",
                    description="Calculate average",
                    tool_name="calculate_average",
                    dependencies=["task_999"],
                ),
            ],
        )
