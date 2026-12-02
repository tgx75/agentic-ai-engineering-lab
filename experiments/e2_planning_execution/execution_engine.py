"""
E2.4 — Execution Engine

职责：
1. 获取 Dependency Manager 生成的执行顺序。
2. 按照拓扑顺序执行任务。
3. 复用 E1 Tool Registry。
4. 使用 Result Resolver 解析跨任务结果引用。
5. 更新任务状态、执行结果和错误信息。
6. 当前任务失败时，阻止依赖它的任务继续执行。
7. 保留不依赖失败任务的独立任务执行机会。
8. 使用 Execution Trace 记录完整执行过程。
9. 支持将执行记录导出为 JSON 文件。
"""

import json
import logging
from pathlib import Path
from typing import Any

from experiments.e1_tool_calling.registry import ToolRegistry

from experiments.e2_planning_execution.task_schema import (
    TaskPlan,
    TaskStatus,
)

from experiments.e2_planning_execution.dependency_manager import (
    DependencyManager,
)

from experiments.e2_planning_execution.result_resolver import (
    ResultResolver,
)

from experiments.e2_planning_execution.execution_trace import (
    ExecutionTrace,
)

logger = logging.getLogger(__name__)


class ExecutionError(Exception):
    """执行引擎基础异常。"""


class ExecutionEngine:
    """负责按照任务依赖关系执行 TaskPlan。"""

    def __init__(
        self,
        registry: ToolRegistry,
        dependency_manager: DependencyManager | None = None,
        result_resolver: ResultResolver | None = None,
    ) -> None:

        self.registry = registry

        self.dependency_manager = dependency_manager or DependencyManager()

        self.result_resolver = result_resolver or ResultResolver()

        # 保存最近一次执行的 Trace
        self.last_trace: ExecutionTrace | None = None

    def execute(
        self,
        plan: TaskPlan,
        save_trace: bool = False,
    ) -> dict[str, Any]:
        """
        执行完整任务计划，并记录 Execution Trace。

        Args:
            plan:
                已通过 Planner 验证的 TaskPlan。

            save_trace:
                是否将完整执行记录保存为 JSON 文件。

        Returns:
            包含执行顺序、任务统计和最终状态的字典。
        """

        if not isinstance(plan, TaskPlan):
            raise TypeError("plan 必须是 TaskPlan 类型。")

        # --------------------------------------------------
        # 1. 验证任务依赖关系
        # --------------------------------------------------

        self.dependency_manager.validate_dependencies(plan)

        execution_order = self.dependency_manager.get_execution_order(plan)

        task_map = {task.task_id: task for task in plan.tasks}

        logger.info(
            "Starting execution. Plan ID: %s, Tasks: %d",
            plan.plan_id,
            len(execution_order),
        )

        # --------------------------------------------------
        # 2. 创建并启动 Execution Trace
        # --------------------------------------------------

        trace = ExecutionTrace()

        self.last_trace = trace

        trace.start_plan(
            plan_id=plan.plan_id,
            user_request=plan.user_request,
            execution_order=execution_order,
        )

        # --------------------------------------------------
        # 3. 按照拓扑排序执行任务
        # --------------------------------------------------

        for task_id in execution_order:

            task = task_map[task_id]

            # 保留原有逻辑：非 PENDING 任务不重复执行
            if task.status != TaskStatus.PENDING:

                logger.warning(
                    "Task %s is not pending. Current status: %s",
                    task_id,
                    task.status.value,
                )

                continue

            # 先记录任务开始。
            # 即使之后因为依赖失败而跳过，也会留下 Trace。
            trace.start_task(
                task_id=task_id,
                tool_name=task.tool_name,
                arguments=task.arguments,
            )

            # --------------------------------------------------
            # 4. 检查前置任务是否成功完成
            # --------------------------------------------------

            failed_dependencies = [
                dependency
                for dependency in task.dependencies
                if task_map[dependency].status != TaskStatus.COMPLETED
            ]

            if failed_dependencies:

                task.status = TaskStatus.SKIPPED

                task.error = (
                    "Skipped because prerequisite tasks "
                    "did not complete successfully: " + ", ".join(failed_dependencies)
                )

                # 同步记录 SKIPPED 状态
                trace.finish_task(
                    task_id=task_id,
                    status="skipped",
                    error=task.error,
                )

                logger.warning(
                    "Task %s skipped. Dependencies not completed: %s",
                    task_id,
                    failed_dependencies,
                )

                continue

            # --------------------------------------------------
            # 5. 开始正式执行任务
            # --------------------------------------------------

            task.status = TaskStatus.RUNNING

            task.error = None

            logger.info(
                "Executing task %s using tool %s",
                task_id,
                task.tool_name,
            )

            try:

                # 收集已经成功完成的直接依赖任务结果
                completed_results = {
                    dependency_id: task_map[dependency_id].result
                    for dependency_id in task.dependencies
                    if task_map[dependency_id].status == TaskStatus.COMPLETED
                }

                # 解析当前任务参数中的结果引用
                resolved_arguments = self.result_resolver.resolve(
                    arguments=task.arguments,
                    completed_results=completed_results,
                    allowed_dependencies=task.dependencies,
                )

                trace.set_resolved_arguments(
                    task_id=task_id,
                    resolved_arguments=resolved_arguments,
                )

                logger.info(
                    "Resolved arguments for task %s",
                    task_id,
                )

                # 转换为 JSON 字符串，交给 E1 Registry
                arguments_json = json.dumps(
                    resolved_arguments,
                    ensure_ascii=False,
                )

                # 调用 E1 Tool Registry
                result = self.registry.execute(
                    name=task.tool_name,
                    arguments=arguments_json,
                )

                # 检查工具返回格式
                if not isinstance(result, dict):

                    raise ExecutionError(
                        f"Tool {task.tool_name} " "returned an invalid result format."
                    )

                if result.get("success") is not True:

                    raise ExecutionError(
                        f"Tool {task.tool_name} " "did not report successful execution."
                    )

                # 保存工具实际计算的数据
                task.result = result.get("data")

                task.status = TaskStatus.COMPLETED

                # --------------------------------------------------
                # 6. 将成功结果写入 Trace
                # --------------------------------------------------

                trace.finish_task(
                    task_id=task_id,
                    status="completed",
                    result=task.result,
                )

                logger.info(
                    "Task %s completed successfully.",
                    task_id,
                )

            except Exception as exc:

                task.status = TaskStatus.FAILED

                task.error = str(exc)

                # --------------------------------------------------
                # 7. 将失败信息写入 Trace
                # --------------------------------------------------

                trace.finish_task(
                    task_id=task_id,
                    status="failed",
                    error=task.error,
                )

                logger.exception(
                    "Task %s failed.",
                    task_id,
                )

                # 不直接终止整个计划。
                # 后续独立任务仍然可以继续执行。

        # --------------------------------------------------
        # 8. 汇总整个任务计划的执行结果
        # --------------------------------------------------

        summary = self._build_summary(
            plan=plan,
            execution_order=execution_order,
        )

        # --------------------------------------------------
        # 9. 结束整个 Execution Trace
        # --------------------------------------------------

        trace.finish_plan(summary)

        # --------------------------------------------------
        # 10. 可选：保存 JSON Trace
        # --------------------------------------------------

        if save_trace:

            output_path = Path("reports") / "traces" / f"{trace.trace_id}.json"

            trace.save(output_path)

            logger.info(
                "Execution Trace exported: %s",
                output_path,
            )

        logger.info(
            "Execution finished. Summary: %s",
            summary,
        )

        return summary

    @staticmethod
    def _build_summary(
        plan: TaskPlan,
        execution_order: list[str],
    ) -> dict[str, Any]:
        """统计任务执行结果。"""

        status_counts = {status.value: 0 for status in TaskStatus}

        for task in plan.tasks:

            status_counts[task.status.value] += 1

        total = len(plan.tasks)

        completed = status_counts["completed"]

        failed = status_counts["failed"]

        skipped = status_counts["skipped"]

        return {
            "plan_id": plan.plan_id,
            "execution_order": execution_order,
            "total_tasks": total,
            "completed_tasks": completed,
            "failed_tasks": failed,
            "skipped_tasks": skipped,
            "pending_tasks": status_counts["pending"],
            "running_tasks": status_counts["running"],
            "success": (completed == total and failed == 0 and skipped == 0),
        }
