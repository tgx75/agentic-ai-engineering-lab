"""
E2 — Agent Planning and Execution Entry Point

功能：
1. 接收用户的自然语言请求。
2. 调用 DeepSeek 生成结构化任务计划。
3. 验证任务计划及依赖关系。
4. 调用 Execution Engine 执行任务。
5. 展示每个任务的执行状态和结果。
6. 可选导出完整 Execution Trace。
"""

import argparse
import json
import logging
import sys
from pathlib import Path

from common.llm_client import DeepSeekClient

from experiments.e1_tool_calling.registry import (
    build_default_registry,
)

from experiments.e2_planning_execution.planner import (
    TaskPlanner,
    PlannerError,
)

from experiments.e2_planning_execution.execution_engine import (
    ExecutionEngine,
)

logger = logging.getLogger(__name__)


def print_section(title: str) -> None:
    """打印统一格式的标题。"""
    print("\n" + "=" * 60)
    print(title)
    print("=" * 60)


def run_agent(
    question: str,
    save_trace: bool = False,
) -> dict:
    """
    执行完整的 Agent 工作流程。

    Args:
        question: 用户的自然语言请求。
        save_trace: 是否保存执行记录。

    Returns:
        包含计划、执行摘要及任务结果的字典。
    """

    # --------------------------------------------------
    # 1. 初始化 LLM
    # --------------------------------------------------

    print_section("STEP 1 — INITIALIZE LLM")

    llm_client = DeepSeekClient()

    print("DeepSeek client initialized.")

    # --------------------------------------------------
    # 2. 初始化 Tool Registry
    # --------------------------------------------------

    print_section("STEP 2 — INITIALIZE TOOL REGISTRY")

    registry = build_default_registry()

    available_tools = registry.get_tool_definitions()

    print("Available tools:")

    for tool in available_tools:
        name = tool["function"]["name"]
        print(f"  - {name}")

    # --------------------------------------------------
    # 3. 生成任务计划
    # --------------------------------------------------

    print_section("STEP 3 — GENERATE TASK PLAN")

    planner = TaskPlanner(
        llm_client=llm_client,
        registry=registry,
    )

    plan = planner.plan(question)

    print("Task plan generated successfully.")

    print("\nGenerated TaskPlan:")

    print(
        plan.model_dump_json(
            indent=4,
        )
    )

    # --------------------------------------------------
    # 4. 执行任务计划
    # --------------------------------------------------

    print_section("STEP 4 — EXECUTE TASK PLAN")

    engine = ExecutionEngine(
        registry=registry,
    )

    summary = engine.execute(
        plan=plan,
        save_trace=True,
    )

    # --------------------------------------------------
    # 5. 展示任务执行结果
    # --------------------------------------------------

    print_section("STEP 5 — TASK EXECUTION RESULTS")

    for task in plan.tasks:

        print(f"\nTask ID: {task.task_id}")
        print(f"Description: {task.description}")
        print(f"Tool: {task.tool_name}")
        print(f"Status: {task.status.value}")

        if task.result is not None:

            print(
                "Result:",
                json.dumps(
                    task.result,
                    ensure_ascii=False,
                    indent=4,
                ),
            )

        if task.error:

            print("Error:", task.error)

    # --------------------------------------------------
    # 6. 展示执行摘要
    # --------------------------------------------------

    print_section("STEP 6 — EXECUTION SUMMARY")

    print(
        json.dumps(
            summary,
            ensure_ascii=False,
            indent=4,
        )
    )

    # --------------------------------------------------
    # 7. 导出 Execution Trace
    # --------------------------------------------------

    if save_trace:

        print_section("STEP 7 — EXECUTION TRACE")

        trace = engine.last_trace

        if trace is None:
            raise RuntimeError("Execution Trace 未生成。")

        trace_path = Path("reports") / "traces" / f"{trace.trace_id}.json"

        print(f"Trace ID: {trace.trace_id}")
        print(f"Trace saved: {trace_path}")

    print_section("AGENT EXECUTION FINISHED")

    if summary["success"]:
        print("Execution completed successfully.")
    else:
        print("Execution finished with failed or skipped tasks.")

    return {
        "plan": plan,
        "summary": summary,
        "trace_id": (
            engine.last_trace.trace_id if engine.last_trace is not None else None
        ),
    }


def main() -> int:
    """命令行程序入口。"""

    parser = argparse.ArgumentParser(
        description="E2 Agent Planning and Execution System"
    )

    parser.add_argument(
        "--question",
        type=str,
        required=True,
        help="用户的自然语言请求",
    )

    parser.add_argument(
        "--save-trace",
        action="store_true",
        help="将完整执行记录保存为 JSON",
    )

    args = parser.parse_args()

    try:

        result = run_agent(
            question=args.question,
            save_trace=args.save_trace,
        )

        return 0 if result["summary"]["success"] else 2

    except PlannerError as exc:

        print_section("PLANNING ERROR")
        print(str(exc))

        logger.exception("Task planning failed.")

        return 1

    except Exception as exc:

        print_section("EXECUTION ERROR")
        print(f"{type(exc).__name__}: {exc}")

        logger.exception("Agent execution failed.")

        return 1


if __name__ == "__main__":
    sys.exit(main())
