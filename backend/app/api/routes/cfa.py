"""
app/api/routes/cfa.py
API endpoints interfacing with the CFA AI Sandbox and Vector Store RAG pipeline.
"""

from typing import Optional
from fastapi import APIRouter, File, Form, HTTPException, UploadFile, status
from pydantic import BaseModel
import httpx

from app.models.cfa_models import (
    CFAChatRequest,
    CFAChatResponse,
    WorkerQuery,
    OvertimeCalculationRequest,
    OvertimeCalculationResponse,
)
from app.services.cfa_service import query_sandbox_ai
from rag_service import ask_labor_rag
from voice_service import process_voice_chat
from app.services.cfa_rag_service import (
    query_workers_rights_llm,
    calculate_overtime,
)

router = APIRouter()


class ChatRequest(BaseModel):
    query: str
    language: str = "Amharic"
    session_history: list[dict] = []


@router.post(
    "/workers-rights/ask",
    summary="Workers' Rights Legal Guidance (Proclamation 1156/2019)",
    description="Grounded answers using Ethiopian Labour Proclamation No. 1156/2019, safety escalation, and CfA Vector Store.",
    status_code=status.HTTP_200_OK,
)
async def ask_workers_rights(query: WorkerQuery):
    """
    Direct endpoint for Deborah's /api/v1/workers-rights/ask architecture.
    """
    try:
        return await query_workers_rights_llm(
            message=query.message,
            language=query.language,
            session_history=query.session_history,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Workers rights query error: {str(exc)}",
        )


@router.post(
    "/workers-rights/calculate-overtime",
    response_model=OvertimeCalculationResponse,
    summary="Deterministic Ethiopian Overtime Calculator (Art. 68)",
    description="Calculates overtime pay according to Proclamation 1156/2019 Art. 68 and 208-hour standard divisor.",
    status_code=status.HTTP_200_OK,
)
async def calculate_ot_endpoint(req: OvertimeCalculationRequest):
    try:
        res = calculate_overtime(
            monthly_salary=req.monthly_salary,
            hours=req.hours,
            rate_type=req.rate_type,
        )
        return OvertimeCalculationResponse(**res)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Overtime calculation error: {str(exc)}",
        )


@router.post(
    "/chat",
    summary="Labour Rights RAG Chat (CfA Vector Store)",
    description="Grounded Ethiopian labor rights legal guidance using CfA Vector Store & LiteLLM completions.",
    status_code=status.HTTP_200_OK,
)
async def text_chat(req: ChatRequest):
    """
    Search uploaded labor law documents in CfA Vector Store and generate a grounded response.
    """
    try:
        return await ask_labor_rag(
            user_query=req.query,
            language=req.language,
            session_history=req.session_history,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"CfA RAG chat error: {str(exc)}",
        )


@router.post(
    "/voice-chat",
    summary="Labour Rights Voice Chat (Amazon Transcribe + CfA RAG)",
    description="Transcribe factory worker voice audio via Amazon Transcribe (or ephemeral fallback) and query CfA RAG.",
    status_code=status.HTTP_200_OK,
)
async def voice_chat(
    audio: Optional[UploadFile] = File(None, description="Audio file (WAV, MP3, WEBM, M4A, etc.)"),
    file: Optional[UploadFile] = File(None, description="Audio file alias"),
    language_code: str = Form("am-ET", description="Language code: 'am-ET' for Amharic, 'en-US' for English"),
    client_transcript: Optional[str] = Form(None, description="Client speech recognition transcript if captured"),
    transcript: Optional[str] = Form(None, description="Transcript alias"),
    question: Optional[str] = Form(None, description="Question text alias"),
):
    upload = audio or file
    user_transcript = client_transcript or transcript or question

    if (upload is None or not getattr(upload, "filename", "")) and not user_transcript:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="ድምፅዎ በግልጽ አልተሰማም፤ እባክዎ እንደገና በግልጽ ይሞክሩ። (Audio file or transcript is required)",
        )

    try:
        return await process_voice_chat(
            audio_file=upload.file if upload else None,
            filename=upload.filename if upload else "worker_voice.wav",
            language_code=language_code,
            client_transcript=user_transcript,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Voice chat error: {str(exc)}",
        )


@router.post(
    "/cfa-chat",
    response_model=CFAChatResponse,
    summary="Query CFA AI Sandbox",
    description="Forward user prompts to the CFA AI Sandbox completions endpoint securely.",
    status_code=status.HTTP_200_OK,
)
async def cfa_chat(request: CFAChatRequest) -> CFAChatResponse:
    try:
        data = await query_sandbox_ai(
            prompt=request.prompt,
            system_prompt=request.system_prompt,
            model=request.model,
        )
        # Extract assistant text if standard OpenAI format
        content = None
        try:
            choices = data.get("choices", [])
            if choices and "message" in choices[0]:
                content = choices[0]["message"].get("content")
        except Exception:
            pass

        return CFAChatResponse(success=True, data=data, content=content)

    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except httpx.HTTPStatusError as e:
        raise HTTPException(
            status_code=e.response.status_code,
            detail=f"CFA Sandbox API error: {e.response.text}",
        )
    except httpx.RequestError as e:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Failed to connect to CFA Sandbox API: {str(e)}",
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Internal server error while calling CFA Sandbox: {str(e)}",
        )

