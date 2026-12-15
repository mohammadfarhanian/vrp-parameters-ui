from math import isfinite
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, Field, model_validator


def validate_number(value: object) -> float:
    """Accept real, finite configuration numbers."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("Expected a numeric value")

    try:
        number = float(value)
    except OverflowError as exc:
        raise ValueError("Expected a finite numeric value") from exc

    if not isfinite(number):
        raise ValueError("Expected a finite numeric value")

    return number


FiniteNumber = Annotated[float, BeforeValidator(validate_number)]


class ParameterDefinition(BaseModel):
    key: str
    label: str
    description: str
    category: str
    unit: str | None = None
    minimum: FiniteNumber
    maximum: FiniteNumber
    step: FiniteNumber = Field(gt=0)
    default: FiniteNumber

    @model_validator(mode="after")
    def validate_range(self) -> "ParameterDefinition":
        if self.minimum > self.maximum:
            raise ValueError(f"Invalid range for {self.key}")
        if not self.minimum <= self.default <= self.maximum:
            raise ValueError(f"Default value for {self.key} is outside its range")
        return self


class Hub(BaseModel):
    id: str
    name: str
    overrides: dict[str, FiniteNumber] = Field(default_factory=dict)


class Region(BaseModel):
    id: str
    name: str
    effective_hour: int = Field(ge=0, le=23)
    parameters: dict[str, FiniteNumber]
    hubs: list[Hub] = Field(default_factory=list)


class ChangeEvent(BaseModel):
    timestamp: str
    actor: str
    region_id: str
    region_name: str
    scope: Literal["region", "hub"]
    target_id: str
    target_name: str
    parameter: str
    old_value: FiniteNumber | None
    new_value: FiniteNumber | None


class AppData(BaseModel):
    version: int = 1
    regions: list[Region]
    history: list[ChangeEvent] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_unique_ids(self) -> "AppData":
        region_ids = [region.id for region in self.regions]
        if len(region_ids) != len(set(region_ids)):
            raise ValueError("Region IDs must be unique")

        for region in self.regions:
            hub_ids = [hub.id for hub in region.hubs]
            if len(hub_ids) != len(set(hub_ids)):
                raise ValueError(f"Hub IDs must be unique within {region.name}")
        return self
