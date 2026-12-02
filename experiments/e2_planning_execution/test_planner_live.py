"""使用真实 DeepSeek API 测试 Task Planner。"""

from common.llm_client import DeepSeekClient

from experiments.e1_tool_calling.registry import (
    build_default_registry,
)

from experiments.e2_planning_execution.planner import (
    TaskPlanner,
)


def main():

    client = DeepSeekClient()

    registry = build_default_registry()

    planner = TaskPlanner(
        llm_client=client,
        registry=registry,
    )

    request = (
        "First, calculate the sum of 10, 20, and 30. "
        "Then, take the result of the first calculation, "
        "add 20 to it, and calculate the average of these two values. "
        "The second task must depend on the first task."
    )

    plan = planner.plan(request)

    print("\n" + "=" * 55)
    print("GENERATED TASK PLAN")
    print("=" * 55)

    print(plan.model_dump_json(indent=4))

    print("\nTotal tasks:", len(plan.tasks))

    print("=" * 55)


if __name__ == "__main__":
    main()
