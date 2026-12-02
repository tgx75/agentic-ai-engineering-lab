"""
E2.1 — Task Schema

定义 E2 中任务、执行状态和任务计划的数据结构。
"""

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, ConfigDict, model_validator


class TaskStatus(str, Enum):
    """任务执行状态。"""

    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"


class Task(BaseModel):
    """表示 Agent 需要执行的一个独立任务。"""

    model_config = ConfigDict(extra="forbid")

    task_id: str = Field(
        ...,
        min_length=1,
        description="任务唯一标识",
    )

    description: str = Field(
        ...,
        min_length=1,
        description="任务描述",
    )

    tool_name: str = Field(
        ...,
        min_length=1,
        description="需要调用的工具名称",
    )

    arguments: dict[str, Any] = Field(
        default_factory=dict,
        description="工具执行参数",
    )

    dependencies: list[str] = Field(
        default_factory=list,
        description="当前任务依赖的其他任务 ID",
    )

    status: TaskStatus = Field(
        default=TaskStatus.PENDING,
        description="任务执行状态",
    )

    result: Any = Field(
        default=None,
        description="任务执行结果",
    )

    error: str | None = Field(
        default=None,
        description="任务失败时的错误信息",
    )

    @model_validator(mode="after")
    def validate_dependencies(self):
        """禁止任务依赖自身，且不允许重复依赖。"""

        if self.task_id in self.dependencies:
            raise ValueError("任务不能依赖自身")

        if len(self.dependencies) != len(set(self.dependencies)):
            raise ValueError("任务依赖列表不能包含重复 ID")

        return self


class TaskPlan(BaseModel):
    """表示 Agent 为用户请求生成的完整执行计划。"""

    model_config = ConfigDict(extra="forbid")

    plan_id: str = Field(
        ...,
        min_length=1,
        description="执行计划唯一标识",
    )

    user_request: str = Field(
        ...,
        min_length=1,
        description="用户的原始请求",
    )

    tasks: list[Task] = Field(
        ...,
        min_length=1,
        description="执行计划中的任务列表",
    )

    @model_validator(mode="after")
    def validate_plan(self):
        """检查任务 ID 唯一性及依赖关系是否合法。"""

        task_ids = [task.task_id for task in self.tasks]

        if len(task_ids) != len(set(task_ids)):
            raise ValueError("Task ID 必须唯一")

        available_ids = set(task_ids)

        for task in self.tasks:
            for dependency in task.dependencies:
                if dependency not in available_ids:
                    raise ValueError(
                        f"任务 {task.task_id} 依赖不存在的任务 " f"{dependency}"
                    )

        return self
