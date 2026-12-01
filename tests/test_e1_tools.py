import pytest

from experiments.e1_tool_calling.tools import (
    calculate_sum,
    calculate_average,
    filter_records,
)


def test_calculate_sum():

    result = calculate_sum([10, 20, 30])

    assert result["result"] == 60
    assert result["count"] == 3


def test_calculate_average():

    result = calculate_average([10, 20, 30])

    assert result["result"] == 20
    assert result["count"] == 3


def test_calculate_average_empty_list():

    with pytest.raises(ValueError):
        calculate_average([])


def test_filter_records():

    records = [
        {"name": "A", "sales": 100},
        {"name": "B", "sales": 200},
        {"name": "C", "sales": 100},
    ]

    result = filter_records(
        records=records,
        field="sales",
        value=100,
    )

    assert result["matched_count"] == 2
    assert len(result["records"]) == 2
