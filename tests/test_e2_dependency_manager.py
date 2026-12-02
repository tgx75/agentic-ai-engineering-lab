import pytest

from experiments.e2_planning_execution.task_schema import (
    Task,
    TaskPlan,
)

from experiments.e2_planning_execution.dependency_manager import (
    DependencyManager,
    DependencyError,
    CircularDependencyError,
)


@pytest.fixture
def manager():
    return DependencyManager()


def create_task(
    task_id,
    dependencies=None,
):
    return Task(
        task_id=task_id,
        description=f"Execute {task_id}",
        tool_name="calculate_sum",
        arguments={"values": [10, 20]},
        dependencies=dependencies or [],
    )


def test_independent_tasks(manager):

    plan = TaskPlan(
        plan_id="plan_001",
        user_request="Execute independent tasks.",
        tasks=[
            create_task("task_001"),
            create_task("task_002"),
            create_task("task_003"),
        ],
    )

    order = manager.get_execution_order(plan)

    assert order == [
        "task_001",
        "task_002",
        "task_003",
    ]


def test_sequential_dependencies(manager):

    plan = TaskPlan(
        plan_id="plan_002",
        user_request="Execute sequential tasks.",
        tasks=[
            create_task("task_001"),
            create_task("task_002", ["task_001"]),
            create_task("task_003", ["task_002"]),
        ],
    )

    order = manager.get_execution_order(plan)

    assert order == [
        "task_001",
        "task_002",
        "task_003",
    ]


def test_parallel_branches(manager):

    plan = TaskPlan(
        plan_id="plan_003",
        user_request="Execute parallel branches.",
        tasks=[
            create_task("task_001"),
            create_task("task_002"),
            create_task(
                "task_003",
                ["task_001", "task_002"],
            ),
        ],
    )

    order = manager.get_execution_order(plan)

    assert order.index("task_001") < order.index("task_003")

    assert order.index("task_002") < order.index("task_003")


def test_detects_circular_dependency(manager):

    plan = TaskPlan(
        plan_id="plan_004",
        user_request="Test circular dependency.",
        tasks=[
            create_task("task_001", ["task_003"]),
            create_task("task_002", ["task_001"]),
            create_task("task_003", ["task_002"]),
        ],
    )

    with pytest.raises(CircularDependencyError):

        manager.get_execution_order(plan)


def test_independent_task_detection(manager):

    plan = TaskPlan(
        plan_id="plan_005",
        user_request="Find independent tasks.",
        tasks=[
            create_task("task_001"),
            create_task("task_002"),
            create_task("task_003", ["task_001"]),
        ],
    )

    independent = manager.get_independent_tasks(plan)

    assert independent == [
        "task_001",
        "task_002",
    ]


def test_dependency_validation(manager):

    plan = TaskPlan(
        plan_id="plan_006",
        user_request="Validate dependencies.",
        tasks=[
            create_task("task_001"),
            create_task("task_002", ["task_001"]),
        ],
    )

    manager.validate_dependencies(plan)


def test_rejects_dependency_added_after_validation(manager):

    plan = TaskPlan(
        plan_id="plan_007",
        user_request="Test invalid dependency.",
        tasks=[
            create_task("task_001"),
            create_task("task_002"),
        ],
    )

    # 模拟运行过程中被外部代码修改的非法依赖
    plan.tasks[1].dependencies = ["task_999"]

    with pytest.raises(DependencyError):

        manager.get_execution_order(plan)
