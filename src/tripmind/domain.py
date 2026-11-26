from __future__ import annotations
from datetime import date
from enum import StrEnum
from typing import Annotated, Literal
from uuid import uuid4
from pydantic import BaseModel, Field, model_validator
from .tools import ToolQuery

class RequirementStatus(StrEnum):
    COLLECTING = "collecting"
    READY = "ready"

class ValueState(StrEnum):
    UNKNOWN = "unknown"
    KNOWN = "known"
    UNSPECIFIED = "unspecified"

class Travelers(BaseModel):
    adults: int | None = Field(default=None, ge=0, le=50)
    children: int | None = Field(default=None, ge=0, le=50)
    seniors: int | None = Field(default=None, ge=0, le=50)
    total: int | None = Field(default=None, ge=1, le=50)
    composition_confirmed: bool = False

    @model_validator(mode="after")
    def validate_counts(self) -> "Travelers":
        parts = (self.adults, self.children, self.seniors)
        if all(v is not None for v in parts):
            actual = sum(v or 0 for v in parts)
            if actual < 1: raise ValueError("出行人数至少为 1")
            if self.total is not None and self.total != actual: raise ValueError("人数合计与分类人数不一致")
            self.total, self.composition_confirmed = actual, True
        return self

class Budget(BaseModel):
    amount: int = Field(gt=0, le=100_000_000)
    currency: Literal["CNY"] = "CNY"
    scope: Literal["total", "per_person"]

class PendingConfirmation(BaseModel):
    field: str
    proposed_value: str
    reason: str

class ResponseStrategy(StrEnum):
    EXPLORATION = "exploration"
    CONSULTATION = "consultation"
    REFERENCE_PLAN = "reference_plan"
    CONCRETE_PLAN = "concrete_plan"
    MODIFICATION = "modification"
    GENERAL = "general"
    TOOL_LIMITED = "tool_limited"

class Clarification(BaseModel):
    field: str
    question: str
    reason: str

class ReferencePlanDay(BaseModel):
    day: int = Field(ge=1, le=5)
    title: str
    activities: list[str] = Field(min_length=1, max_length=8)

class ReferencePlan(BaseModel):
    plan_id: str = Field(default_factory=lambda: uuid4().hex)
    destination: str
    days: int = Field(ge=1, le=5)
    title: str
    daily: list[ReferencePlanDay] = Field(min_length=1, max_length=5)
    assumptions: list[str] = Field(default_factory=list)
    validation_status: Literal["reference_only"] = "reference_only"
    source_request_id: str | None = None

    @model_validator(mode="after")
    def days_match_plan(self) -> "ReferencePlan":
        if len(self.daily) != self.days or [item.day for item in self.daily] != list(range(1,self.days+1)):
            raise ValueError("参考方案天数与每日安排不一致")
        return self

class TravelRequirements(BaseModel):
    origin: str | None = None
    destination: str | None = None
    start_date: date | None = None
    start_date_state: ValueState = ValueState.UNKNOWN
    days: int | None = Field(default=None, ge=1, le=5)
    travelers: Travelers | None = None
    budget: Budget | None = None
    budget_state: ValueState = ValueState.UNKNOWN
    preferences: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)
    transport: str | None = None
    transport_state: ValueState = ValueState.UNKNOWN
    must_visit: list[str] = Field(default_factory=list)
    excluded_places: list[str] = Field(default_factory=list)
    status: RequirementStatus = RequirementStatus.COLLECTING

    @model_validator(mode="after")
    def state_matches_value(self) -> "TravelRequirements":
        for field, state_field in (("start_date", "start_date_state"), ("budget", "budget_state"), ("transport", "transport_state")):
            if getattr(self, field) is not None: setattr(self, state_field, ValueState.KNOWN)
            elif getattr(self, state_field) == ValueState.KNOWN: raise ValueError(f"{field} 标记为已知但没有值")
        return self

ScalarField = Literal["origin", "destination", "start_date", "days", "budget", "transport", "travelers"]
ListField = Literal["preferences", "constraints", "must_visit", "excluded_places"]
class SetOperation(BaseModel):
    op: Literal["set"]
    field: ScalarField
    value: object
class ClearOperation(BaseModel):
    op: Literal["clear"]
    field: ScalarField
    disposition: Literal["unknown", "unspecified"] = "unknown"
class ListOperation(BaseModel):
    op: Literal["list_add", "list_remove"]
    field: ListField
    values: list[str]
class IncrementOperation(BaseModel):
    op: Literal["increment"]
    field: Literal["travelers.adults", "travelers.children", "travelers.seniors"]
    amount: int = Field(ge=-50, le=50)
ChangeOperation = Annotated[SetOperation | ClearOperation | ListOperation | IncrementOperation, Field(discriminator="op")]
class ExtractionResult(BaseModel):
    tool_queries: list[ToolQuery] = Field(default_factory=list, max_length=3)
    intent: Literal["submit", "modify", "confirm", "general", "unsupported"] = "submit"
    operations: list[ChangeOperation] = Field(default_factory=list)
    pending_confirmations: list[PendingConfirmation] = Field(default_factory=list)
    strategy: ResponseStrategy = ResponseStrategy.GENERAL
    answerable: bool = True
    required_clarifications: list[Clarification] = Field(default_factory=list, max_length=2)
    optional_fields: list[str] = Field(default_factory=list)
    assistant_message: str = ""
    reference_plan: ReferencePlan | None = None
    note: str | None = None
