"""
E1 Tool Registry

Responsibilities:
1. Register available Python tools.
2. Generate DeepSeek-compatible tool definitions.
3. Validate LLM-generated arguments.
4. Execute registered functions safely.
"""

import json
import logging

from pydantic import BaseModel, ValidationError

from common.errors import ToolNotFoundError
from common.errors import ToolValidationError
from common.errors import ToolExecutionError

from experiments.e1_tool_calling.schemas import (
    CalculateSumInput,
    CalculateAverageInput,
    FilterRecordsInput,
)

from experiments.e1_tool_calling.tools import (
    calculate_sum,
    calculate_average,
    filter_records,
)

logger = logging.getLogger(__name__)


class ToolRegistry:

    def __init__(self):
        self._tools = {}

    def register(
        self,
        name: str,
        description: str,
        args_model: type[BaseModel],
        function,
    ) -> None:

        if name in self._tools:
            raise ValueError(f"Tool already registered: {name}")

        self._tools[name] = {
            "description": description,
            "args_model": args_model,
            "function": function,
        }

    def get_tool_definitions(self) -> list[dict]:

        definitions = []

        for name, spec in self._tools.items():

            schema = spec["args_model"].model_json_schema()

            definitions.append(
                {
                    "type": "function",
                    "function": {
                        "name": name,
                        "description": spec["description"],
                        "parameters": schema,
                    },
                }
            )

        return definitions

    def execute(
        self,
        name: str,
        arguments: str,
    ) -> dict:

        if name not in self._tools:
            raise ToolNotFoundError(f"Unknown tool: {name}")

        spec = self._tools[name]

        try:
            parsed_arguments = json.loads(arguments)

            validated_arguments = spec["args_model"].model_validate(parsed_arguments)

        except (json.JSONDecodeError, ValidationError, TypeError) as exc:

            raise ToolValidationError(f"Invalid arguments for {name}: {exc}") from exc

        try:

            logger.info("Executing tool: %s", name)

            result = spec["function"](**validated_arguments.model_dump())

            return {
                "success": True,
                "tool": name,
                "data": result,
            }

        except Exception as exc:

            logger.exception("Tool execution failed: %s", name)

            raise ToolExecutionError(f"Execution failed for {name}: {exc}") from exc


def build_default_registry() -> ToolRegistry:

    registry = ToolRegistry()

    registry.register(
        name="calculate_sum",
        description=(
            "Calculate the sum of a list of numerical values. "
            "Use this when the user asks for a total or sum."
        ),
        args_model=CalculateSumInput,
        function=calculate_sum,
    )

    registry.register(
        name="calculate_average",
        description=(
            "Calculate the arithmetic average of numerical values. "
            "Use this when the user asks for a mean or average."
        ),
        args_model=CalculateAverageInput,
        function=calculate_average,
    )

    registry.register(
        name="filter_records",
        description=(
            "Filter a list of structured records by exact field-value "
            "matching. Use this when the user asks to select records "
            "matching a specific field value."
        ),
        args_model=FilterRecordsInput,
        function=filter_records,
    )

    return registry
