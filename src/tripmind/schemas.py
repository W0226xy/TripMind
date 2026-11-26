from datetime import datetime
from uuid import UUID
from pydantic import BaseModel, Field, field_validator
from .domain import Clarification, PendingConfirmation, ReferencePlan, RequirementStatus, ResponseStrategy, TravelRequirements

class CreateSessionResponse(BaseModel):
    session_id: str
    requirements: TravelRequirements
    requirements_version: int

class SubmitMessage(BaseModel):
    message: str = Field(min_length=1)
    request_id: str = Field(min_length=8, max_length=64)
    expected_version: int | None = Field(default=None, ge=0)
    @field_validator("message")
    @classmethod
    def not_blank(cls, value):
        if not value.strip(): raise ValueError("消息不能为空")
        return value.strip()
    @field_validator("request_id")
    @classmethod
    def request_id_format(cls, value):
        try: UUID(value)
        except ValueError: raise ValueError("request_id 必须是 UUID")
        return value

class MessageView(BaseModel):
    tool_results: list[dict] = Field(default_factory=list)
    role: str
    content: str
    request_id: str
    created_at: datetime

class SessionView(BaseModel):
    session_id: str
    requirements: TravelRequirements
    missing_fields: list[str]
    status: RequirementStatus
    requirements_version: int
    pending_confirmations: list[PendingConfirmation] = Field(default_factory=list)
    response_strategy: ResponseStrategy = ResponseStrategy.GENERAL
    answerable: bool = True
    required_clarifications: list[Clarification] = Field(default_factory=list)
    optional_fields: list[str] = Field(default_factory=list)
    reference_plan: ReferencePlan | None = None

class SessionListItem(BaseModel):
    session_id: str
    title: str
    status: RequirementStatus
    updated_at: datetime
    requirements_version: int

class MessageResponse(SessionView):
    assistant_message: str
    tool_results: list[dict] = Field(default_factory=list)
