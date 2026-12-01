"""
app/models/cfa_models.py
Pydantic schemas for the CFA AI Sandbox API integration.
"""

from typing import Any, Optional
from pydantic import BaseModel, Field


class CFAChatRequest(BaseModel):
    prompt: str = Field(..., min_length=1, description="Prompt to send to CFA AI Sandbox")
    system_prompt: Optional[str] = Field(
        None,
        description="Optional system instruction for the model"
    )
    model: str = Field(
        "default",
        description="Target model identifier in the CFA Sandbox"
    )


class CFAChatResponse(BaseModel):
    success: bool
    data: Optional[dict[str, Any]] = None
    content: Optional[str] = None
    error: Optional[str] = None


class WorkerQuery(BaseModel):
    message: str = Field(..., description="Worker's legal or workplace question")
    language: str = Field("Amharic", description="Language: Amharic, Afaan Oromoo, Tigrinya, or English")
    session_history: list[dict[str, Any]] = Field(default_factory=list, description="Prior conversation history")


class OvertimeCalculationRequest(BaseModel):
    monthly_salary: float = Field(..., gt=0, description="Basic monthly salary in ETB")
    hours: float = Field(..., ge=0, description="Overtime hours worked")
    rate_type: str = Field("day", description="'day' (1.5x), 'night' (1.75x), 'rest_day' (2.0x), 'holiday' (2.5x)")


class OvertimeCalculationResponse(BaseModel):
    hourly_rate_etb: float
    multiplier: float
    overtime_pay_etb: float


