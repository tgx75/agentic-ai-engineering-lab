"""
E2.4.4 — Execution Trace Recorder

职责：
1. 记录整个 TaskPlan 的执行过程。
2. 记录每个 Task 的开始时间和结束时间。
3. 计算任务及整个计划的执行耗时。
4. 记录任务参数、执行结果和错误信息。
5. 统计成功、失败和跳过的任务数量。
6. 将完整执行记录保存为 JSON 文件。

注意：
Execution Trace 用于结构化记录 Agent 的执行过程，
与 common/logging_config.py 中的普通运行日志相互独立。
"""

import json
import logging
import time

from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

logger = logging.getLogger(__name__)


def get_timestamp() -> str:
    """获取当前 UTC 时间，使用 ISO 8601 格式。"""

    return datetime.now(timezone.utc).isoformat()


def serialize_data(data: Any) -> Any:
    """
    将数据转换为可以安全写入 JSON 的格式。

    对于 Pydantic 对象，尝试转换为字典。
    对于其他无法直接序列化的对象，转换为字符串。
    """

    if hasattr(data, "model_dump"):
        return serialize_data(data.model_dump())

    if isinstance(data, dict):
        return {str(key): serialize_data(value) for key, value in data.items()}

    if isinstance(data, (list, tuple)):
        return [serialize_data(item) for item in data]

    if data is None or isinstance(data, (str, int, float, bool)):
        return data

    return str(data)


class ExecutionTrace:
    """负责记录和保存一次 Agent 任务计划的执行过程。"""

    def __init__(self) -> None:

        self.trace_id = f"trace_{uuid4().hex[:12]}"

        self.plan_id: str | None = None

        self.user_request: str | None = None

        self.started_at: str | None = None

        self.completed_at: str | None = None

        self._start_time: float | None = None

        self.execution_order: list[str] = []

        self.tasks: list[dict[str, Any]] = []

        self.summary: dict[str, Any] = {}

    def start_plan(
        self,
        plan_id: str,
        user_request: str,
        execution_order: list[str],
    ) -> None:
        """开始记录一个任务计划。"""

        if self.started_at is not None:
            raise RuntimeError("当前 Trace 已经启动，不能重复启动。")

        self.plan_id = plan_id

        self.user_request = user_request

        self.started_at = get_timestamp()

        self._start_time = time.perf_counter()

        self.execution_order = list(execution_order)

        logger.info(
            "Execution Trace started. Trace ID: %s, Plan ID: %s",
            self.trace_id,
            self.plan_id,
        )

    def start_task(
        self,
        task_id: str,
        tool_name: str,
        arguments: dict[str, Any],
    ) -> None:
        """记录一个任务的开始。"""

        if self.started_at is None:
            raise RuntimeError("请先启动 Plan Trace。")

        if any(item["task_id"] == task_id for item in self.tasks):
            raise ValueError(f"任务已经记录过：{task_id}")

        record = {
            "task_id": task_id,
            "tool_name": tool_name,
            "status": "running",
            "arguments": serialize_data(arguments),
            "resolved_arguments": None,
            "result": None,
            "error": None,
            "started_at": get_timestamp(),
            "completed_at": None,
            "duration_ms": None,
            "_start_time": time.perf_counter(),
        }

        self.tasks.append(record)

    def set_resolved_arguments(
        self,
        task_id: str,
        resolved_arguments: dict[str, Any],
    ) -> None:
        """
        记录 Result Resolver 解析后的实际执行参数。

        Args:
            task_id: 当前任务 ID。
            resolved_arguments: 已解析的实际执行参数。
        """

        record = self._get_task(task_id)

        if record["status"] != "running":
            raise RuntimeError(
                f"任务 {task_id} 当前状态不是 running，无法记录解析参数。"
            )

        if record.get("resolved_arguments") is not None:
            raise ValueError(f"任务 {task_id} 的解析参数已经记录，不能重复覆盖。")

        record["resolved_arguments"] = serialize_data(resolved_arguments)

    def finish_task(
        self,
        task_id: str,
        status: str,
        result: Any = None,
        error: str | None = None,
    ) -> None:
        """记录一个任务的结束及执行结果。"""

        record = self._get_task(task_id)

        if record["status"] != "running":
            raise RuntimeError(f"任务 {task_id} 当前状态不是 running，无法结束。")

        allowed_statuses = {"completed", "failed", "skipped"}

        if status not in allowed_statuses:
            raise ValueError(f"不支持的任务结束状态：{status}")

        if status == "failed" and not error:
            raise ValueError("失败任务必须记录错误信息。")

        record["status"] = status

        record["result"] = serialize_data(result)

        record["error"] = error

        record["completed_at"] = get_timestamp()

        record["duration_ms"] = round(
            (time.perf_counter() - record["_start_time"]) * 1000,
            3,
        )

        del record["_start_time"]

    def _get_task(self, task_id: str) -> dict[str, Any]:
        """根据任务 ID 获取 Trace 记录。"""

        for record in self.tasks:
            if record["task_id"] == task_id:
                return record

        raise KeyError(f"找不到任务 Trace：{task_id}")

    def finish_plan(
        self,
        summary: dict[str, Any],
    ) -> None:
        """结束整个计划并生成执行统计。"""

        if self.started_at is None or self._start_time is None:
            raise RuntimeError("当前 Plan Trace 尚未启动。")

        if self.completed_at is not None:
            raise RuntimeError("当前 Plan Trace 已经结束。")

        unfinished = [
            item["task_id"] for item in self.tasks if item["status"] == "running"
        ]

        if unfinished:
            raise RuntimeError(f"仍有任务正在运行，不能结束 Plan：{unfinished}")

        self.completed_at = get_timestamp()

        duration_ms = round(
            (time.perf_counter() - self._start_time) * 1000,
            3,
        )

        self.summary = {
            **serialize_data(summary),
            "total_trace_tasks": len(self.tasks),
            "completed_tasks": sum(
                item["status"] == "completed" for item in self.tasks
            ),
            "failed_tasks": sum(item["status"] == "failed" for item in self.tasks),
            "skipped_tasks": sum(item["status"] == "skipped" for item in self.tasks),
            "duration_ms": duration_ms,
        }

        self._start_time = None

        logger.info(
            "Execution Trace completed. Trace ID: %s, Duration: %.3f ms",
            self.trace_id,
            duration_ms,
        )

    def to_dict(self) -> dict[str, Any]:
        """生成可以导出为 JSON 的完整 Trace。"""

        if self.completed_at is None:
            raise RuntimeError("Plan Trace 尚未完成，不能导出最终记录。")

        return {
            "trace_id": self.trace_id,
            "plan_id": self.plan_id,
            "user_request": self.user_request,
            "started_at": self.started_at,
            "completed_at": self.completed_at,
            "duration_ms": self.summary["duration_ms"],
            "execution_order": self.execution_order,
            "tasks": self.tasks,
            "summary": self.summary,
        }

    def save(self, output_path: str | Path) -> Path:
        """将 Trace 保存为 JSON 文件。"""

        path = Path(output_path)

        path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        with path.open("w", encoding="utf-8") as file:

            json.dump(
                self.to_dict(),
                file,
                indent=4,
                ensure_ascii=False,
            )

        logger.info("Execution Trace saved: %s", path)

        return path
