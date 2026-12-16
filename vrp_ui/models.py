from datetime import datetime, timedelta
from math import isfinite
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, BeforeValidator, Field, model_validator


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


def nonblank(value: str) -> str:
    if not value.strip():
        raise ValueError("Expected nonblank text")
    return value


FiniteNumber = Annotated[float, BeforeValidator(validate_number)]
NonBlankText = Annotated[str, AfterValidator(nonblank)]


class ParameterDefinition(BaseModel):
    key: NonBlankText
    label: NonBlankText
    description: str
    category: NonBlankText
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
    id: NonBlankText
    name: NonBlankText
    overrides: dict[str, FiniteNumber] = Field(default_factory=dict)


class Region(BaseModel):
    id: NonBlankText
    name: NonBlankText
    effective_hour: int = Field(strict=True, ge=0, le=23)
    parameters: dict[str, FiniteNumber]
    hubs: list[Hub] = Field(default_factory=list)


class ChangeEvent(BaseModel):
    timestamp: NonBlankText
    actor: NonBlankText
    region_id: NonBlankText
    region_name: NonBlankText
    scope: Literal["region", "hub"]
    target_id: NonBlankText
    target_name: NonBlankText
    parameter: NonBlankText
    old_value: FiniteNumber | None
    new_value: FiniteNumber | None

    @model_validator(mode="after")
    def validate_event(self) -> "ChangeEvent":
        try:
            timestamp = datetime.fromisoformat(self.timestamp)
        except ValueError as exc:
            raise ValueError("History timestamp must be ISO 8601 UTC") from exc
        if timestamp.utcoffset() != timedelta(0):
            raise ValueError("History timestamp must be ISO 8601 UTC")
        if self.old_value == self.new_value:
            raise ValueError("History event must record a change")
        if self.scope == "region":
            if self.target_id != self.region_id:
                raise ValueError("Region history target must match region ID")
            if self.old_value is None or self.new_value is None:
                raise ValueError("Region history requires old and new values")
        return self


class AppData(BaseModel):
    version: int = Field(default=1, strict=True, ge=1, le=1)
    regions: list[Region] = Field(min_length=1)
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
