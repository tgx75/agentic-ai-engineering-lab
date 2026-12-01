"""
E1 Python Tools

These functions perform deterministic operations.
The LLM selects tools, but Python executes them.
"""

from typing import Any


def calculate_sum(values: list[float]) -> dict[str, Any]:
    """Calculate the sum of numerical values."""

    result = sum(values)

    return {
        "operation": "sum",
        "result": result,
        "count": len(values),
    }


def calculate_average(values: list[float]) -> dict[str, Any]:
    """Calculate the arithmetic mean."""

    if not values:
        raise ValueError("Cannot calculate average of an empty list.")

    result = sum(values) / len(values)

    return {
        "operation": "average",
        "result": result,
        "count": len(values),
    }


def filter_records(
    records: list[dict[str, Any]],
    field: str,
    value: str | int | float,
) -> dict[str, Any]:
    """Filter records using exact field-value matching."""

    matched_records = [
        record for record in records if field in record and record[field] == value
    ]

    return {
        "operation": "filter",
        "field": field,
        "value": value,
        "matched_count": len(matched_records),
        "records": matched_records,
    }
