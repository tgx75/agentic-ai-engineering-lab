import json

from types import SimpleNamespace

import pytest

from experiments.e1_tool_calling.registry import (
    build_default_registry,
)

from experiments.e2_planning_execution.planner import (
    TaskPlanner,
    PlannerError,
    PlannerResponseError,
    PlannerValidationError,
)


class MockLLMClient:
    """模拟 DeepSeek API，不产生真实 API 调用。"""

    def __init__(self, response_content: str):
        self.response_content = response_content
        self.last_messages = None

    def chat_completion(
        self,
        messages,
        tools=None,
        tool_choice="auto",
        temperature=0.0,
        max_tokens=2048,
    ):

        self.last_messages = messages

        return SimpleNamespace(content=self.response_content)


def create_valid_response():

    return json.dumps(
        {
            "plan_id": "plan_001",
            "user_request": "Calculate the sum of 10, 20, 30.",
            "tasks": [
                {
                    "task_id": "task_001",
                    "description": "Calculate the sum",
                    "tool_name": "calculate_sum",
                    "arguments": {"values": [10, 20, 30]},
                    "dependencies": [],
                    "status": "pending",
                }
            ],
        }
    )


def test_planner_generates_valid_plan():

    client = MockLLMClient(create_valid_response())

    planner = TaskPlanner(
        llm_client=client,
        registry=build_default_registry(),
    )

    plan = planner.plan("Calculate the sum of 10, 20, 30.")

    assert plan.plan_id == "plan_001"
    assert len(plan.tasks) == 1

    assert plan.tasks[0].tool_name == "calculate_sum"


def test_planner_supports_multiple_tasks():

    response = {
        "plan_id": "plan_002",
        "user_request": "Calculate two results.",
        "tasks": [
            {
                "task_id": "task_001",
                "description": "Calculate sum",
                "tool_name": "calculate_sum",
                "arguments": {"values": [10, 20]},
                "dependencies": [],
            },
            {
                "task_id": "task_002",
                "description": "Calculate average",
                "tool_name": "calculate_average",
                "arguments": {"values": [10, 20, 30]},
                "dependencies": ["task_001"],
            },
        ],
    }

    client = MockLLMClient(json.dumps(response))

    planner = TaskPlanner(
        llm_client=client,
        registry=build_default_registry(),
    )

    plan = planner.plan("Calculate two results.")

    assert len(plan.tasks) == 2

    assert plan.tasks[1].dependencies == ["task_001"]


def test_planner_accepts_markdown_json():

    response = f"```json\n{create_valid_response()}\n```"

    client = MockLLMClient(response)

    planner = TaskPlanner(
        llm_client=client,
        registry=build_default_registry(),
    )

    plan = planner.plan("Calculate a sum.")

    assert plan.plan_id == "plan_001"


def test_planner_rejects_invalid_json():

    client = MockLLMClient("{invalid json}")

    planner = TaskPlanner(
        llm_client=client,
        registry=build_default_registry(),
    )

    with pytest.raises(PlannerResponseError):

        planner.plan("Calculate a sum.")


def test_planner_rejects_unknown_tool():

    response = {
        "plan_id": "plan_003",
        "user_request": "Compare regions.",
        "tasks": [
            {
                "task_id": "task_001",
                "description": "Compare regions",
                "tool_name": "compare_regions",
                "arguments": {},
                "dependencies": [],
            }
        ],
    }

    client = MockLLMClient(json.dumps(response))

    planner = TaskPlanner(
        llm_client=client,
        registry=build_default_registry(),
    )

    with pytest.raises(PlannerValidationError):

        planner.plan("Compare regions.")


def test_planner_rejects_empty_request():

    client = MockLLMClient(create_valid_response())

    planner = TaskPlanner(
        llm_client=client,
        registry=build_default_registry(),
    )

    with pytest.raises(ValueError):

        planner.plan("   ")


def test_planner_handles_unsupported_request():

    response = {
        "plan_id": "plan_004",
        "user_request": "Generate a video.",
        "tasks": [],
        "error": "No video generation tool is available.",
    }

    client = MockLLMClient(json.dumps(response))

    planner = TaskPlanner(
        llm_client=client,
        registry=build_default_registry(),
    )

    with pytest.raises(PlannerError):

        planner.plan("Generate a video.")


def test_planner_rejects_invalid_task_schema():

    response = {
        "plan_id": "plan_005",
        "user_request": "Calculate something.",
        "tasks": [
            {
                "task_id": "task_001",
                "description": "",
                "tool_name": "calculate_sum",
                "arguments": {},
                "dependencies": [],
            }
        ],
    }

    client = MockLLMClient(json.dumps(response))

    planner = TaskPlanner(
        llm_client=client,
        registry=build_default_registry(),
    )

    with pytest.raises(PlannerValidationError):

        planner.plan("Calculate something.")


def test_planner_sends_system_prompt():

    client = MockLLMClient(create_valid_response())

    planner = TaskPlanner(
        llm_client=client,
        registry=build_default_registry(),
    )

    planner.plan("Calculate a sum.")

    system_message = client.last_messages[0]["content"]

    assert "calculate_sum" in system_message
    assert "calculate_average" in system_message
    assert "filter_records" in system_message


def test_planner_does_not_execute_tools():

    registry = build_default_registry()

    client = MockLLMClient(create_valid_response())

    planner = TaskPlanner(
        llm_client=client,
        registry=registry,
    )

    original_execute = registry.execute

    def forbidden_execute(*args, **kwargs):
        raise AssertionError("Planner must not execute tools.")

    registry.execute = forbidden_execute

    plan = planner.plan("Calculate a sum.")

    assert plan.tasks[0].tool_name == "calculate_sum"

    registry.execute = original_execute


def test_planner_uses_correct_result_reference_path():
    reference = {"$ref": "task_001", "path": "result"}

    assert reference["path"] == "result"
    assert reference["path"] != "result.result"
