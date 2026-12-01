import json
import pytest

from common.errors import (
    ToolValidationError,
    ToolNotFoundError,
)

from experiments.e1_tool_calling.registry import (
    build_default_registry,
)


def test_registry_contains_three_tools():

    registry = build_default_registry()

    definitions = registry.get_tool_definitions()

    names = {item["function"]["name"] for item in definitions}

    assert names == {
        "calculate_sum",
        "calculate_average",
        "filter_records",
    }


def test_registry_executes_average():

    registry = build_default_registry()

    result = registry.execute(
        name="calculate_average",
        arguments=json.dumps({"values": [10, 20, 30]}),
    )

    assert result["success"] is True
    assert result["data"]["result"] == 20


def test_registry_rejects_invalid_arguments():

    registry = build_default_registry()

    with pytest.raises(ToolValidationError):

        registry.execute(
            name="calculate_average",
            arguments=json.dumps({"values": []}),
        )


def test_registry_rejects_unknown_tool():

    registry = build_default_registry()

    with pytest.raises(ToolNotFoundError):

        registry.execute(
            name="unknown_tool",
            arguments="{}",
        )


def test_registry_rejects_invalid_json():

    registry = build_default_registry()

    with pytest.raises(ToolValidationError):

        registry.execute(
            name="calculate_sum",
            arguments="{invalid json}",
        )


def test_registry_rejects_extra_arguments():

    registry = build_default_registry()

    with pytest.raises(ToolValidationError):

        registry.execute(
            name="calculate_sum",
            arguments=json.dumps(
                {
                    "values": [10, 20],
                    "extra": 100,
                }
            ),
        )


def test_registry_rejects_missing_arguments():

    registry = build_default_registry()

    with pytest.raises(ToolValidationError):

        registry.execute(
            name="calculate_sum",
            arguments=json.dumps({}),
        )


def test_registry_rejects_non_numeric_values():

    registry = build_default_registry()

    with pytest.raises(ToolValidationError):

        registry.execute(
            name="calculate_sum",
            arguments=json.dumps(
                {
                    "values": ["abc", "def"],
                }
            ),
        )
