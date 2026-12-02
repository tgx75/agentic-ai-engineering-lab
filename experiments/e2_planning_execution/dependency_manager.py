"""
E2.3 — Dependency Manager

负责：
1. 检查任务依赖关系。
2. 检测循环依赖。
3. 使用拓扑排序生成执行顺序。
4. 识别可以独立执行的任务。

本模块只负责调度，不执行 Python 工具。
"""

import logging

from collections import deque

from experiments.e2_planning_execution.task_schema import (
    TaskPlan,
)

logger = logging.getLogger(__name__)


class DependencyError(Exception):
    """任务依赖管理过程中的基础异常。"""


class CircularDependencyError(DependencyError):
    """任务之间存在循环依赖。"""


class DependencyManager:
    """管理 TaskPlan 中的任务依赖关系。"""

    def validate_dependencies(self, plan: TaskPlan) -> None:
        """
        检查所有任务的依赖是否合法。

        TaskPlan 已经负责基础 ID 验证。
        这里进一步检查依赖关系是否形成循环。
        """

        task_ids = {task.task_id for task in plan.tasks}

        for task in plan.tasks:

            for dependency in task.dependencies:

                if dependency not in task_ids:

                    raise DependencyError(
                        f"任务 {task.task_id} " f"依赖不存在的任务 {dependency}"
                    )

                if dependency == task.task_id:

                    raise DependencyError(f"任务 {task.task_id} 不能依赖自身。")

        # 通过拓扑排序检测循环依赖
        self.get_execution_order(plan)

    def get_execution_order(
        self,
        plan: TaskPlan,
    ) -> list[str]:
        """
        使用 Kahn 算法执行拓扑排序。

        Returns:
            按正确依赖顺序排列的 task_id 列表。

        Raises:
            CircularDependencyError:
                当任务之间存在循环依赖时。
        """

        tasks = {task.task_id: task for task in plan.tasks}

        # 计算每个任务的入度
        in_degree = {task_id: 0 for task_id in tasks}

        # 建立依赖关系图
        graph = {task_id: [] for task_id in tasks}

        for task in plan.tasks:

            for dependency in task.dependencies:

                if dependency not in tasks:

                    raise DependencyError(f"未知依赖任务: {dependency}")

                # dependency → 当前任务
                graph[dependency].append(task.task_id)

                in_degree[task.task_id] += 1

        # 初始化没有前置依赖的任务
        queue = deque(
            task.task_id for task in plan.tasks if in_degree[task.task_id] == 0
        )

        execution_order = []

        while queue:

            current_id = queue.popleft()

            execution_order.append(current_id)

            # 更新后续任务的入度
            for next_id in graph[current_id]:

                in_degree[next_id] -= 1

                if in_degree[next_id] == 0:

                    queue.append(next_id)

        # 如果排序数量少于任务数量，说明存在循环
        if len(execution_order) != len(tasks):

            remaining = [task_id for task_id in tasks if task_id not in execution_order]

            raise CircularDependencyError(
                "检测到循环依赖，涉及任务: " + ", ".join(remaining)
            )

        logger.info(
            "Dependency sorting completed. " "Total tasks: %d",
            len(execution_order),
        )

        return execution_order

    def get_independent_tasks(
        self,
        plan: TaskPlan,
    ) -> list[str]:
        """
        获取没有前置依赖的任务。

        这些任务在满足其他执行条件时，
        可以独立开始执行。
        """

        return [task.task_id for task in plan.tasks if not task.dependencies]
