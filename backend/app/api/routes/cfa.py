"""
app/api/routes/cfa.py
API endpoints interfacing with the consolidated RAG pipeline, Voice Chat, Wage Calculator,
and locked-down Admin Sandbox endpoint.
"""

import logging
from typing import Optional
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
import httpx

from app.config import get_verified_contacts
from app.core.security import rate_limit_ai, require_admin_auth, require_app_auth
from app.models.cfa_models import (
    CFAChatRequest,
    CFAChatResponse,
    ChatRequest,
    OvertimeCalculationRequest,
    OvertimeCalculationResponse,
    WorkerQuery,
)
from app.services.cfa_service import query_sandbox_ai
from rag_service import ask_labor_rag, strip_pii
from voice_service import process_voice_chat
from app.services.cfa_rag_service import (
    calculate_overtime,
    query_workers_rights_llm,
)

logger = logging.getLogger(__name__)
router = APIRouter()

_fallback_metrics: dict[str, int] = {"total_fallbacks": 0}


@router.get(
    "/contacts",
    summary="Verified Support Contacts",
    description="Returns verified support institutions and emergency lines (excludes unverified numbers).",
    status_code=status.HTTP_200_OK,
)
async def list_verified_contacts():
    return {"contacts": get_verified_contacts(include_unverified=False)}


@router.post(
    "/metrics/fallback",
    summary="Record fallback metric",
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(require_app_auth), Depends(rate_limit_ai)],
)
async def record_fallback_metric():
    _fallback_metrics["total_fallbacks"] += 1
    logger.warning(f"Fallback response served (count={_fallback_metrics['total_fallbacks']})")
    return {"recorded": True}


@router.post(
    "/workers-rights/ask",
    summary="Workers' Rights Legal Guidance (Proclamation 1156/2019)",
    description="Grounded answers via unified RAG pipeline with crisis triage and phone allowlist.",
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(require_app_auth), Depends(rate_limit_ai)],
)
async def ask_workers_rights(query: WorkerQuery):
    try:
        history = [m.model_dump() for m in query.session_history]
        result = await query_workers_rights_llm(
            message=query.message,
            language=query.language,
            session_history=history,
        )
        if result.get("used_fallback"):
            _fallback_metrics["total_fallbacks"] += 1
        return result
    except Exception as exc:
        logger.warning(f"Workers rights query error: {strip_pii(str(exc))}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to process workers' rights query right now.",
        )


@router.post(
    "/workers-rights/calculate-overtime",
    response_model=OvertimeCalculationResponse,
    summary="Deterministic Ethiopian Overtime Calculator (Art. 68)",
    description="Calculates overtime pay according to Proclamation 1156/2019 Art. 68 with customizable 208-hour default assumption.",
    status_code=status.HTTP_200_OK,
)
async def calculate_ot_endpoint(req: OvertimeCalculationRequest):
    try:
        res = calculate_overtime(
            monthly_salary=req.monthly_salary,
            hours=req.hours,
            rate_type=req.rate_type,
            monthly_hours_divisor=req.monthly_hours_divisor,
        )
        return OvertimeCalculationResponse(**res)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        )


@router.post(
    "/chat",
    summary="Labour Rights RAG Chat (CfA Vector Store)",
    description="Grounded Ethiopian labor rights legal guidance via unified RAG pipeline.",
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(require_app_auth), Depends(rate_limit_ai)],
)
async def text_chat(req: ChatRequest):
    try:
        history = [m.model_dump() for m in req.session_history]
        result = await ask_labor_rag(
            user_query=req.query,
            language=req.language,
            session_history=history,
        )
        if result.get("used_fallback"):
            _fallback_metrics["total_fallbacks"] += 1
        return result
    except Exception as exc:
        logger.warning(f"CfA RAG chat error: {strip_pii(str(exc))}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to complete chat request right now.",
        )


@router.post(
    "/voice-chat",
    summary="Labour Rights Voice Chat (Amazon Transcribe + Unified RAG)",
    description="Transcribe factory worker voice audio ephemerally and query the unified RAG pipeline.",
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(require_app_auth), Depends(rate_limit_ai)],
)
async def voice_chat(
    audio: Optional[UploadFile] = File(None, description="Audio file (WAV, MP3, WEBM, M4A, etc.)"),
    file: Optional[UploadFile] = File(None, description="Audio file alias"),
    language_code: str = Form("am-ET", description="Language code: 'am-ET' or 'en-US'"),
    client_transcript: Optional[str] = Form(None, description="Client speech recognition transcript (max 1,000 chars)"),
    transcript: Optional[str] = Form(None, description="Transcript alias"),
    question: Optional[str] = Form(None, description="Question text alias"),
):
    upload = audio or file
    user_transcript = client_transcript or transcript or question

    if user_transcript and len(user_transcript) > 1000:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Transcript/question must not exceed 1,000 characters.",
        )

    if (upload is None or not getattr(upload, "filename", "")) and not user_transcript:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="ድምፅዎ በግልጽ አልተሰማም፤ እባክዎ እንደገና በግልጽ ይሞክሩ። (Audio file or transcript is required)",
        )

    try:
        result = await process_voice_chat(
            audio_file=upload.file if upload else None,
            filename=upload.filename if upload else "worker_voice.wav",
            language_code=language_code,
            client_transcript=user_transcript,
        )
        if result.get("used_fallback"):
            _fallback_metrics["total_fallbacks"] += 1
        return result
    except Exception as exc:
        logger.warning(f"Voice chat error: {strip_pii(str(exc))}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to process voice request right now.",
        )


@router.post(
    "/cfa-chat",
    response_model=CFAChatResponse,
    summary="Admin-Only CFA AI Sandbox Gateway",
    description="Locked behind server-side admin authentication; custom system_prompt and model overrides are disabled.",
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(require_app_auth), Depends(require_admin_auth), Depends(rate_limit_ai)],
)
async def cfa_chat(request: CFAChatRequest) -> CFAChatResponse:
    try:
        data = await query_sandbox_ai(
            prompt=request.prompt,
            system_prompt=None,
            model="default",
        )
        content = None
        choices = data.get("choices", [])
        if choices and "message" in choices[0]:
            content = choices[0]["message"].get("content")
        return CFAChatResponse(success=True, data=data, content=content)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="AI service is not configured on the server.",
        )
    except httpx.HTTPStatusError as exc:
        logger.warning(f"Upstream CFA Sandbox status error: {exc.response.status_code}")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Upstream AI service returned an error.",
        )
    except httpx.RequestError as exc:
        logger.warning(f"Upstream CFA Sandbox connection error: {strip_pii(str(exc))}")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Failed to connect to upstream AI service.",
        )
    except Exception as exc:
        logger.warning(f"Unexpected CFA Sandbox error: {strip_pii(str(exc))}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal error while contacting AI service.",
        )
