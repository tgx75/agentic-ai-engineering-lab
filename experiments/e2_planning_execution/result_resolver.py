"""
E2.4.3 — Result Resolver

职责：
1. 识别任务参数中的结果引用。
2. 根据 task_id 查找前序任务结果。
3. 根据 path 提取指定字段。
4. 递归解析字典和列表中的结果引用。
5. 检查引用任务是否属于当前任务的直接依赖。
6. 拒绝不存在、未完成或无法解析的结果引用。

引用格式：
{
    "$ref": "task_001",
    "path": "result"
}
"""

import copy
from typing import Any


class ResultResolutionError(Exception):
    """任务结果解析异常。"""


class ResultResolver:
    """负责解析任务参数中的结果引用。"""

    def resolve(
        self,
        arguments: dict[str, Any],
        completed_results: dict[str, Any],
        allowed_dependencies: list[str],
    ) -> dict[str, Any]:
        """
        解析任务参数中的所有结果引用。

        Args:
            arguments:
                当前任务的原始参数。

            completed_results:
                已成功完成的任务结果。
                格式为 {task_id: result}。

            allowed_dependencies:
                当前任务声明的直接依赖任务 ID。

        Returns:
            解析后的完整参数字典。
        """

        if not isinstance(arguments, dict):
            raise ResultResolutionError("任务参数必须是字典类型。")

        return self._resolve_value(
            value=arguments,
            completed_results=completed_results,
            allowed_dependencies=set(allowed_dependencies),
        )

    def _resolve_value(
        self,
        value: Any,
        completed_results: dict[str, Any],
        allowed_dependencies: set[str],
    ) -> Any:
        """递归解析字典、列表及结果引用。"""

        # 处理结果引用
        if isinstance(value, dict):

            if "$ref" in value:

                return self._resolve_reference(
                    reference=value,
                    completed_results=completed_results,
                    allowed_dependencies=allowed_dependencies,
                )

            return {
                key: self._resolve_value(
                    item,
                    completed_results,
                    allowed_dependencies,
                )
                for key, item in value.items()
            }

        # 处理嵌套列表
        if isinstance(value, list):

            return [
                self._resolve_value(
                    item,
                    completed_results,
                    allowed_dependencies,
                )
                for item in value
            ]

        # 普通数值、字符串和布尔值直接保留
        return copy.deepcopy(value)

    def _resolve_reference(
        self,
        reference: dict[str, Any],
        completed_results: dict[str, Any],
        allowed_dependencies: set[str],
    ) -> Any:
        """解析单个任务结果引用。"""

        # 只允许两个明确字段，防止引用结构含糊
        if set(reference.keys()) != {"$ref", "path"}:

            raise ResultResolutionError("结果引用必须且只能包含 $ref 和 path。")

        task_id = reference["$ref"]

        path = reference["path"]

        if not isinstance(task_id, str) or not task_id:

            raise ResultResolutionError("$ref 必须是非空任务 ID。")

        if not isinstance(path, str) or not path:

            raise ResultResolutionError("path 必须是非空字符串。")

        # 只允许引用当前任务直接声明的依赖
        if task_id not in allowed_dependencies:

            raise ResultResolutionError(f"任务 {task_id} 不是当前任务的直接依赖。")

        # 检查结果是否已经存在
        if task_id not in completed_results:

            raise ResultResolutionError(f"任务 {task_id} 尚无可用的完成结果。")

        result = completed_results[task_id]

        # 按照点分隔路径提取字段
        for segment in path.split("."):

            if isinstance(result, dict):

                if segment not in result:

                    raise ResultResolutionError(
                        f"任务 {task_id} 的结果中不存在字段: {segment}"
                    )

                result = result[segment]

            elif isinstance(result, list):

                if not segment.isdigit():

                    raise ResultResolutionError(f"列表路径必须使用数字索引: {segment}")

                index = int(segment)

                if index >= len(result):

                    raise ResultResolutionError(
                        f"任务 {task_id} 的列表索引超出范围: {index}"
                    )

                result = result[index]

            else:

                raise ResultResolutionError(
                    f"无法继续解析任务 {task_id} 的结果路径: {segment}"
                )

        return copy.deepcopy(result)
