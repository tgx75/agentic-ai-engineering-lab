"""
E1 Tool Schemas

Pydantic models define the valid input arguments
for every registered Python tool.
"""

from typing import Union

from pydantic import BaseModel, Field, ConfigDict


class CalculateSumInput(BaseModel):
    """Input schema for calculating a sum."""

    model_config = ConfigDict(extra="forbid")

    values: list[float] = Field(
        min_length=1,
        max_length=1000,
        description="A non-empty list of numerical values.",
    )


class CalculateAverageInput(BaseModel):
    """Input schema for calculating an average."""

    model_config = ConfigDict(extra="forbid")

    values: list[float] = Field(
        min_length=1,
        max_length=1000,
        description="A non-empty list of numerical values.",
    )


class FilterRecordsInput(BaseModel):
    """Input schema for filtering structured records."""

    model_config = ConfigDict(extra="forbid")

    records: list[dict[str, Union[str, int, float]]] = Field(
        min_length=1, max_length=1000, description="A list of structured records."
    )

    field: str = Field(min_length=1, description="The record field to filter.")

    value: Union[str, int, float] = Field(description="The exact value to match.")
