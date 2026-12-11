"""
app/services/cfa_rag_service.py
Consolidated delegation wrapper for Workers' Rights RAG, Overtime Calculator, and Voice Chat.
All settings come from app.config; all RAG answers route through rag_service.ask_labor_rag;
all AWS Transcribe jobs route through voice_service.run_amazon_transcribe_job.
"""

from typing import Any, Optional

from app.config import (
    VERIFIED_SUPPORT_CHANNELS,
    get_settings,
    get_verified_support_channels_block,
    normalize_language,
)

# Re-exported prompt symbol referencing the unified system prompt
from rag_service import (
    LABOR_RIGHTS_GROUNDING_PROMPT as LABOR_RIGHTS_SYSTEM_PROMPT,
    ask_labor_rag as _unified_ask_labor_rag,
)

DEFAULT_CFA_MODEL = get_settings().CFA_MODEL_NAME
VERIFIED_SUPPORT_CHANNELS_BLOCK = get_verified_support_channels_block()


def calculate_overtime(
    monthly_salary: float,
    hours: float,
    rate_type: str,
    monthly_hours_divisor: float = 208.0,
) -> dict[str, Any]:
    """
    Deterministic Ethiopian Labour Proclamation 1156/2019 Art. 68 calculator.
    Uses 208.0 as an explicit default assumption; callers/workers may override monthly_hours_divisor.
    """
    if monthly_salary <= 0:
        raise ValueError("monthly_salary must be greater than zero.")
    if hours < 0:
        raise ValueError("hours cannot be negative.")
    if monthly_hours_divisor <= 0:
        raise ValueError("monthly_hours_divisor must be greater than zero.")

    multipliers = {
        "day": 1.5,        # 6:00 AM - 10:00 PM (Art. 68(1)(a))
        "night": 1.75,     # 10:00 PM - 6:00 AM (Art. 68(1)(b))
        "rest_day": 2.0,   # Weekly rest day (Art. 68(1)(c))
        "holiday": 2.5,    # Public holiday (Art. 68(1)(d))
    }
    hourly_rate = monthly_salary / monthly_hours_divisor
    multiplier = multipliers.get(rate_type, 1.5)
    total_ot_pay = round(hourly_rate * multiplier * hours, 2)
    return {
        "hourly_rate_etb": round(hourly_rate, 2),
        "multiplier": multiplier,
        "overtime_pay_etb": total_ot_pay,
        "monthly_hours_divisor": round(monthly_hours_divisor, 2),
        "is_default_divisor": abs(monthly_hours_divisor - 208.0) < 1e-6,
    }


async def query_workers_rights_llm(
    message: str,
    language: str = "am",
    session_history: Optional[list[dict[str, Any]]] = None,
    model_name: Optional[str] = None,
) -> dict[str, Any]:
    """
    Single consolidated answer pipeline delegating directly to rag_service.ask_labor_rag.
    """
    norm_lang = normalize_language(language, strict=False)
    res = await _unified_ask_labor_rag(
        user_query=message,
        language=norm_lang,
        session_history=session_history,
    )
    return {
        "answer": res["answer"],
        "chunks_matched": res.get("sources_used", 0),
        "grounded": not res.get("used_fallback", False) and not res.get("is_crisis_triage", False),
        "sources": res.get("sources", []),
        "citation": res.get("citation", ""),
        "used_fallback": res.get("used_fallback", False),
        "is_crisis_triage": res.get("is_crisis_triage", False),
        "language": res.get("language", norm_lang),
        "disclaimer": res.get("disclaimer", ""),
    }


def get_cfa_rag_config() -> dict[str, str]:
    """Retrieve centralized CfA and AWS configuration from app.config.get_settings()."""
    settings = get_settings()
    return {
        "cfa_base_url": settings.CFA_BASE_URL,
        "cfa_api_key": settings.CFA_API_KEY,
        "vector_store_id": settings.CFA_VECTOR_STORE_ID,
        "aws_region": settings.AWS_REGION,
        "s3_bucket": settings.S3_BUCKET_NAME,
    }


async def ask_labor_rag(
    user_query: str,
    language: str = "am",
    model: Optional[str] = None,
    session_history: Optional[list[dict[str, Any]]] = None,
) -> dict[str, Any]:
    """Delegate directly to unified rag_service.ask_labor_rag."""
    return await _unified_ask_labor_rag(
        user_query=user_query,
        language=language,
        session_history=session_history,
    )


async def transcribe_with_amazon_transcribe(
    audio_source: Any,
    filename: str = "worker_audio.wav",
    language_code: str = "am-ET",
    ghost_mode: bool = True,
) -> Optional[str]:
    """Delegate directly to consolidated voice_service.run_amazon_transcribe_job."""
    from voice_service import run_amazon_transcribe_job

    if isinstance(audio_source, bytes):
        file_bytes = audio_source
    elif hasattr(audio_source, "read"):
        if hasattr(audio_source, "seek"):
            audio_source.seek(0)
        file_bytes = audio_source.read()
    else:
        return None

    return await run_amazon_transcribe_job(
        file_bytes=file_bytes,
        filename=filename,
        language_code=language_code,
    )


async def process_voice_chat(
    audio_file: Any,
    filename: str = "worker_voice.wav",
    language_code: str = "am-ET",
    client_transcript: Optional[str] = None,
    session_history: Optional[list[dict[str, Any]]] = None,
) -> dict[str, Any]:
    """Delegate directly to consolidated voice_service.process_voice_chat."""
    from voice_service import process_voice_chat as _proc_voice
    return await _proc_voice(
        audio_file=audio_file,
        filename=filename,
        language_code=language_code,
        client_transcript=client_transcript,
        session_history=session_history,
    )
