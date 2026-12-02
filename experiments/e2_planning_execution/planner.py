"""
E2.2 — Task Planner

负责：
1. 接收用户的自然语言请求。
2. 获取 Tool Registry 中可用的工具。
3. 调用 DeepSeek 生成结构化任务计划。
4. 解析 LLM 返回的 JSON。
5. 使用 TaskPlan 进行 Pydantic 验证。
6. 检查计划中引用的工具是否真实存在。

注意：Planner 只负责制定计划，不负责执行工具。
"""

import json
import logging
import re
from typing import Any

from pydantic import ValidationError

from common.llm_client import DeepSeekClient
from experiments.e1_tool_calling.registry import ToolRegistry
from experiments.e2_planning_execution.task_schema import TaskPlan

logger = logging.getLogger(__name__)


class PlannerError(Exception):
    """任务规划过程中的基础异常。"""


class PlannerResponseError(PlannerError):
    """LLM 返回内容无法解析或不符合要求。"""


class PlannerValidationError(PlannerError):
    """任务计划没有通过结构或工具检查。"""


class TaskPlanner:
    """使用 DeepSeek 将用户请求转换为结构化任务计划。"""

    def __init__(
        self,
        llm_client: DeepSeekClient,
        registry: ToolRegistry,
    ) -> None:

        self.llm_client = llm_client
        self.registry = registry

        # 获取当前 Registry 中真实注册的工具名称
        self.available_tools = self._get_available_tools()

        if not self.available_tools:
            raise PlannerValidationError("Tool Registry 中没有可用工具。")

    def _get_available_tools(self) -> dict[str, dict[str, Any]]:
        """获取工具名称及其定义。"""

        definitions = self.registry.get_tool_definitions()

        tools = {}

        for item in definitions:

            function = item.get("function", {})

            name = function.get("name")

            if not name:
                continue

            tools[name] = function

        return tools

    def _build_system_prompt(self) -> str:
        """构建任务规划 Prompt。"""

        tool_descriptions = []

        for name, spec in self.available_tools.items():

            tool_descriptions.append(
                {
                    "name": name,
                    "description": spec.get("description", ""),
                    "parameters": spec.get("parameters", {}),
                }
            )

        tools_json = json.dumps(
            tool_descriptions,
            ensure_ascii=False,
            indent=2,
        )

        prompt = """
        
你是一个严谨的 AI Task Planner。
你的任务是将用户的自然语言请求拆解为一系列结构化任务。

目前系统允许使用的工具如下：

{tools_json}

请严格遵守以下规则：

1. 只能使用上述工具，不允许创造不存在的工具。
2. 每个任务必须有唯一的 task_id。
3. 每个任务必须包含：
   - task_id
   - description
   - tool_name
   - arguments
   - dependencies
4. dependencies 必须引用其他真实任务的 task_id。
5. 不允许任务依赖自身。
6. 不允许循环依赖。
7. 如果任务之间没有依赖关系，dependencies 使用空列表。
8. 优先生成简单、清晰、可执行的任务。
9. 不要拆分出没有必要的任务。
10. 不要在规划阶段执行任何工具。
11. 如果用户请求无法通过现有工具完成，不要虚构工具。
    应在最终 JSON 的 error 字段中说明原因，并返回空 tasks。
12. 不要虚构用户没有提供的数据。
13. 任务 arguments 必须符合对应工具的参数结构。

14. 如果一个任务需要使用前序任务的计算结果，
    必须使用结构化结果引用，不能使用字符串引用。

15. 结果引用必须严格采用以下格式：

    {
        "$ref": "task_001",
        "path": "result"
    }

16. 禁止使用以下字符串格式：

    "$task_001.result"

17. 引用的 task_id 必须同时出现在当前任务的 dependencies 中。

18. path 必须相对于前序任务的 Task.result 对象进行解析，
    而不是相对于整个 Task 对象。

19. 注意：Execution Engine 保存的是 Tool Registry 返回的 data 字段，
    不包含外层 success、tool、data 包装。

    例如 calculate_sum 的 Task.result 为：

    {
        "operation": "sum",
        "result": 60.0,
        "count": 3
    }

    如果需要引用计算得到的 60.0，
    必须使用：

    {
        "$ref": "task_001",
        "path": "result"
    }

    不允许使用 "result.result"。

20. 注意：$ref 的 path 是相对于前序任务的 task.result
    字典而言的，而不是相对于整个 Task 对象。

21. 如果前序任务 calculate_sum 返回：
    {
        "operation": "sum",
        "result": 60.0,
        "count": 3
    }

    那么引用其中的计算结果必须使用：

    {
        "$ref": "task_001",
        "path": "result"
    }

22. 禁止使用 "result.result" 作为上述结果的引用路径。

23. 不得在 path 中重复添加 task.result 这一层。

24. 如果需要引用 operation 字段，使用 "operation"。

25. 如果需要引用 count 字段，使用 "count"。

26. 结果引用可以出现在 arguments 的字典或列表内部，
    但必须保持上述结构化格式.

只允许返回 JSON，不要返回 Markdown 代码块或其他解释文字。

成功时使用以下格式：

{{
    "plan_id": "plan_001",
    "user_request": "用户原始请求",
    "tasks": [
        {{
            "task_id": "task_001",
            "description": "任务描述",
            "tool_name": "calculate_sum",
            "arguments": {{
                "values": [10, 20, 30]
            }},
            "dependencies": [],
            "status": "pending"
        }}
    ]
}}


跨任务依赖示例：

如果用户要求先计算总和，再使用总和计算平均值，
应该返回类似以下结构：

{{
    "plan_id": "plan_002",
    "user_request": "Calculate the sum and then calculate the average.",
    "tasks": [
        {{
            "task_id": "task_001",
            "description": "Calculate the sum of 10, 20, and 30.",
            "tool_name": "calculate_sum",
            "arguments": {{
                "values": [10, 20, 30]
            }},
            "dependencies": [],
            "status": "pending"
        }},
        {{
            "task_id": "task_002",
            "description": "Calculate the average using the previous result and 20.",
            "tool_name": "calculate_average",
            "arguments": {{
                "values": [
                    {{
                        "$ref": "task_001",
                        "path": "result"
                    }},
                    20
                ]
            }},
            "dependencies": ["task_001"],
            "status": "pending"
        }}
    ]
}}

注意：
- 第二个任务必须依赖第一个任务。
- $ref 必须是 JSON 对象，不能是字符串。
- path 指向前序任务结果中的字段。
- 不得提前猜测或填写前序任务的计算结果。

如果当前工具无法支持用户请求，返回：

{{
    "plan_id": "plan_001",
    "user_request": "用户原始请求",
    "tasks": [],
    "error": "无法完成请求的原因"
}}
"""

        return prompt.replace("{tools_json}", tools_json)

    @staticmethod
    def _extract_json(content: str) -> dict:
        """从 LLM 响应中提取 JSON 对象。"""

        if not content or not content.strip():
            raise PlannerResponseError("DeepSeek 返回了空内容。")

        text = content.strip()

        # 兼容模型偶尔返回 Markdown JSON 代码块的情况
        text = re.sub(
            r"^```(?:json)?\s*",
            "",
            text,
            flags=re.IGNORECASE,
        )

        text = re.sub(r"\s*```$", "", text)

        try:
            data = json.loads(text)

        except json.JSONDecodeError as exc:

            raise PlannerResponseError(f"无法解析 DeepSeek 返回的 JSON: {exc}") from exc

        if not isinstance(data, dict):
            raise PlannerResponseError("任务计划必须是一个 JSON 对象。")

        return data

    def _validate_tools(self, plan: TaskPlan) -> None:
        """检查所有任务引用的工具是否存在。"""

        for task in plan.tasks:

            if task.tool_name not in self.available_tools:

                raise PlannerValidationError(
                    f"任务 {task.task_id} 引用了不存在的工具: " f"{task.tool_name}"
                )

    def plan(self, user_request: str) -> TaskPlan:
        """
        根据用户请求生成任务计划。

        Args:
            user_request: 用户的自然语言请求。

        Returns:
            验证通过的 TaskPlan。
        """

        if not user_request or not user_request.strip():

            raise ValueError("用户请求不能为空。")

        logger.info("Generating task plan for user request.")

        messages = [
            {
                "role": "system",
                "content": self._build_system_prompt(),
            },
            {
                "role": "user",
                "content": user_request.strip(),
            },
        ]

        try:

            message = self.llm_client.chat_completion(
                messages=messages,
                temperature=0.0,
                max_tokens=3000,
            )

        except Exception as exc:

            raise PlannerError(f"调用 DeepSeek 生成任务计划失败: {exc}") from exc

        # 提取模型返回内容
        data = self._extract_json(message.content or "")

        # 处理模型无法完成请求的情况
        if "error" in data:

            if data.get("tasks") != []:

                raise PlannerResponseError("无法完成的请求必须返回空 tasks。")

            raise PlannerError(f"当前工具无法完成请求: {data['error']}")

        # Pydantic 验证任务计划
        try:

            plan = TaskPlan.model_validate(data)

        except ValidationError as exc:

            raise PlannerValidationError(f"TaskPlan 数据验证失败: {exc}") from exc

        # 验证工具名称
        self._validate_tools(plan)

        logger.info(
            "Task plan generated successfully. " "Plan ID: %s, Tasks: %d",
            plan.plan_id,
            len(plan.tasks),
        )

        return plan
