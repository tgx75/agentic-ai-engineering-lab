import pytest

from experiments.e2_planning_execution.result_resolver import (
    ResultResolver,
    ResultResolutionError,
)


@pytest.fixture
def resolver():
    return ResultResolver()


@pytest.fixture
def completed_results():
    return {
        "task_001": {
            "operation": "sum",
            "result": 60.0,
            "count": 3,
        },
        "task_002": {
            "items": [10, 20, 30],
            "metadata": {
                "source": "test",
            },
        },
    }


def test_resolve_single_reference(
    resolver,
    completed_results,
):

    arguments = {
        "values": [
            {
                "$ref": "task_001",
                "path": "result",
            },
            20,
        ]
    }

    resolved = resolver.resolve(
        arguments,
        completed_results,
        ["task_001"],
    )

    assert resolved == {"values": [60.0, 20]}


def test_resolve_nested_reference(
    resolver,
    completed_results,
):

    arguments = {
        "input": {
            "previous_result": {
                "$ref": "task_001",
                "path": "result",
            }
        }
    }

    resolved = resolver.resolve(
        arguments,
        completed_results,
        ["task_001"],
    )

    assert resolved["input"]["previous_result"] == 60.0


def test_resolve_multiple_references(
    resolver,
    completed_results,
):

    arguments = {
        "values": [
            {
                "$ref": "task_001",
                "path": "result",
            },
            {
                "$ref": "task_002",
                "path": "items.1",
            },
        ]
    }

    resolved = resolver.resolve(
        arguments,
        completed_results,
        ["task_001", "task_002"],
    )

    assert resolved["values"] == [60.0, 20]


def test_preserve_normal_arguments(
    resolver,
    completed_results,
):

    arguments = {
        "values": [10, 20, 30],
        "label": "test",
    }

    resolved = resolver.resolve(
        arguments,
        completed_results,
        [],
    )

    assert resolved == arguments


def test_reject_unknown_dependency(
    resolver,
    completed_results,
):

    arguments = {
        "value": {
            "$ref": "task_001",
            "path": "result",
        }
    }

    with pytest.raises(ResultResolutionError):

        resolver.resolve(
            arguments,
            completed_results,
            [],
        )


def test_reject_missing_task_result(
    resolver,
):

    arguments = {
        "value": {
            "$ref": "task_001",
            "path": "result",
        }
    }

    with pytest.raises(ResultResolutionError):

        resolver.resolve(
            arguments,
            {},
            ["task_001"],
        )


def test_reject_missing_result_field(
    resolver,
    completed_results,
):

    arguments = {
        "value": {
            "$ref": "task_001",
            "path": "missing",
        }
    }

    with pytest.raises(ResultResolutionError):

        resolver.resolve(
            arguments,
            completed_results,
            ["task_001"],
        )


def test_reject_invalid_reference_structure(
    resolver,
    completed_results,
):

    arguments = {
        "value": {
            "$ref": "task_001",
            "path": "result",
            "extra": "invalid",
        }
    }

    with pytest.raises(ResultResolutionError):

        resolver.resolve(
            arguments,
            completed_results,
            ["task_001"],
        )


def test_resolve_list_index(
    resolver,
    completed_results,
):

    arguments = {
        "value": {
            "$ref": "task_002",
            "path": "items.2",
        }
    }

    resolved = resolver.resolve(
        arguments,
        completed_results,
        ["task_002"],
    )

    assert resolved["value"] == 30


def test_reject_out_of_range_list_index(
    resolver,
    completed_results,
):

    arguments = {
        "value": {
            "$ref": "task_002",
            "path": "items.99",
        }
    }

    with pytest.raises(ResultResolutionError):

        resolver.resolve(
            arguments,
            completed_results,
            ["task_002"],
        )
