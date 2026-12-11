"""
app/models/cfa_models.py
Pydantic schemas for the CFA AI Sandbox and Workers' Rights API routes.
Enforces strict 1,000-char caps on questions and history items, and validates languages.
"""

from typing import Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.config import MAX_HISTORY_TURNS, normalize_language


class HistoryMessage(BaseModel):
    model_config = ConfigDict(extra="ignore")
    role: Literal["user", "assistant"]
    content: str = Field(..., min_length=1, max_length=1000)


class CFAChatRequest(BaseModel):
    """Locked-down admin-only request schema (no custom system_prompt or model overrides)."""
    model_config = ConfigDict(extra="forbid")
    prompt: str = Field(..., min_length=1, max_length=1000, description="Prompt (max 1,000 characters)")


class CFAChatResponse(BaseModel):
    success: bool
    data: Optional[dict] = None
    content: Optional[str] = None
    error: Optional[str] = None


class ChatRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=1000, description="Worker question (max 1,000 chars)")
    language: str = Field("am", description="Supported language: 'am', 'en', 'om', or 'ti'")
    session_history: list[HistoryMessage] = Field(
        default_factory=list,
        max_length=MAX_HISTORY_TURNS * 2,
        description="Bounded session history (client assistant turns are stripped server-side)",
    )

    @field_validator("language")
    @classmethod
    def validate_language(cls, value: str) -> str:
        return normalize_language(value, strict=True)


class WorkerQuery(BaseModel):
    message: str = Field(..., min_length=1, max_length=1000, description="Worker question (max 1,000 chars)")
    language: str = Field("am", description="Supported language: 'am', 'en', 'om', or 'ti'")
    session_history: list[HistoryMessage] = Field(
        default_factory=list,
        max_length=MAX_HISTORY_TURNS * 2,
        description="Bounded session history (client assistant turns are stripped server-side)",
    )

    @field_validator("language")
    @classmethod
    def validate_language(cls, value: str) -> str:
        return normalize_language(value, strict=True)


class OvertimeCalculationRequest(BaseModel):
    monthly_salary: float = Field(..., gt=0, description="Basic monthly salary in ETB")
    hours: float = Field(..., ge=0, description="Overtime hours worked")
    rate_type: Literal["day", "night", "rest_day", "holiday"] = Field(
        "day",
        description="'day' (1.5x), 'night' (1.75x), 'rest_day' (2.0x), 'holiday' (2.5x)",
    )
    monthly_hours_divisor: float = Field(
        208.0,
        gt=0,
        description="Default assumption: 208 hrs/month (48 hrs/week × 52/12). Workers may override.",
    )


class OvertimeCalculationResponse(BaseModel):
    hourly_rate_etb: float
    multiplier: float
    overtime_pay_etb: float
    monthly_hours_divisor: float = 208.0
    is_default_divisor: bool = True
