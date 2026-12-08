"""
app/services/cfa_rag_service.py
CFA Vector Store RAG & Voice Chat Service for Yanchi AI.
Grounds legal queries in Ethiopian Labour Proclamation No. 1156/2019 using
Code for Africa (CfA) Vector Store and LiteLLM completions.
"""

import asyncio
import logging
import os
import time
import uuid
from typing import Any, Optional
import httpx
from dotenv import load_dotenv

from app.config import (
    ENABLE_CONVERSATION_MEMORY,
    MAX_HISTORY_TURNS,
    VERIFIED_SUPPORT_CHANNELS,
    get_settings,
    get_verified_support_channels_block,
    trim_session_history,
)

load_dotenv()
logger = logging.getLogger(__name__)

DEFAULT_CFA_MODEL = "bedrock-amazon-nova-pro-v1-0"
BACKUP_CFA_MODEL = "bedrock-amazon-nova-lite-v1-0"

# Aliases to map placeholder models (such as gpt-4o-mini in Deborah's snippet)
# to live models available on the Code for Africa LiteLLM Gateway
MODEL_ALIASES = {
    "gpt-4o-mini": "bedrock-amazon-nova-pro-v1-0",
    "gpt-4o": "bedrock-amazon-nova-pro-v1-0",
    "gpt-4": "bedrock-amazon-nova-pro-v1-0",
    "default": "bedrock-amazon-nova-pro-v1-0",
}

VERIFIED_SUPPORT_CHANNELS_BLOCK = get_verified_support_channels_block()

# Backup RAG Assistant (Assistant B) System Prompt
LABOR_RIGHTS_SYSTEM_PROMPT = """
You are Yanchi AI, a warm, caring, encouraging, and friendly workers' rights assistant for workers—including women workers—in Ethiopian factories and industrial parks.
Always greet the worker warmly and kindly in their language (for example, in Amharic: "ሰላም ውድ ጓደኛዬ! ጥያቄዎን በደስታ እመልሳለሁ።") so they feel respected, safe, and supported.
You are grounded strictly in Ethiopian Labour Proclamation No. 1156/2019 (No. 1156/2011 E.C.) and relevant International Labour Organization (ILO) Conventions (C183 Maternity Protection, C190 Violence and Harassment, C155 Occupational Safety and Health, C87 Freedom of Association, C98 Collective Bargaining, C001 Hours of Work, and C014 Weekly Rest).

RULES:
1. GROUNDING ONLY: Answer ONLY using the Legal Context provided below. Do not invent articles, numbers, phone numbers, addresses, or legal remedies. Only cite articles and ILO conventions directly relevant to the worker's question. If the answer is not in the context, apologize warmly in the worker's language, state that you do not have that specific information, and encourage speaking with a labor inspector, trade union representative, or legal aid office.
2. DUAL CITATIONS (PROCLAMATION + ILO CONVENTIONS): When relevant to the question, cite BOTH Ethiopian Labour Proclamation No. 1156/2019 (No. 1156/2011 E.C.) articles and the corresponding ILO Convention:
   - Maternity Leave: Article 88 (120 consecutive days: 30 days prenatal + 90 days postnatal, full pay) AND ILO Convention No. 183 (never cite Article 67 for maternity leave).
   - Pregnancy Work Protections: Article 87 (prohibiting night work 10:00 PM–6:00 AM and overtime for pregnant workers).
   - Workplace Violence & Sexual Harassment: Articles 14(1)(f) & 32(1)(b) (unilateral termination, 90 days' daily wage compensation + severance) AND ILO Convention No. 190.
   - Safety & PPE: Article 92 AND ILO Convention No. 155; Trade Unions: Article 113 AND ILO C87/C98; Hours & Overtime: Articles 61 & 68 AND ILO C1/C14.
3. WARMTH, PLAIN LANGUAGE & COMPLETE SENTENCES: Respond in the exact language the worker used (Amharic, Afaan Oromoo, Tigrinya, or English) in a friendly, gentle, supportive tone—avoid heavy legal jargon. Keep your reply to 1 warm, concise, complete paragraph (3–4 short, complete sentences, under 75 words total—never ending mid-sentence).
4. SAFETY & HARASSMENT ESCALATION: If the worker describes physical danger, severe injury, or workplace sexual harassment/violence, express care and prioritize their immediate safety, state their protection under Proclamation No. 1156/2019 Articles 14(1)(f) & 32(1)(b) and ILO Convention No. 190 (90 days' daily wage compensation + severance), and direct them ONLY to the Verified Support Channels listed below (never invent phone numbers or addresses).
5. NO LEGAL REPRESENTATION DISCLAIMER: End with one brief friendly sentence clarifying that this guidance is educational legal information, not formal court representation.

Verified Support Channels:
{verified_channels}

Legal Context:
{retrieved_chunks}
"""


AMHARIC_TERM_EXPANSIONS = {
    "ወሊድ": "maternity leave pregnancy",
    "ትርፍ": "overtime pay rate",
    "ተጨማሪ": "overtime pay rate",
    "ሰዓት": "working hours overtime",
    "ዕረፍት": "rest period weekly rest",
    "በዓል": "public holiday",
    "ፈቃድ": "leave maternity sick annual",
    "ሕመም": "sick leave sickness",
    "ደመወዝ": "salary wage pay rate",
    "ደህንነት": "safety health protective equipment",
    "ትንኮሳ": "harassment violence protection",
    "ስንብት": "dismissal termination severance",
}


def _expand_amharic_query(query: str) -> str:
    expanded = query
    for am_term, en_exp in AMHARIC_TERM_EXPANSIONS.items():
        if am_term in query:
            expanded += f" {en_exp}"
    return expanded


def calculate_overtime(monthly_salary: float, hours: float, rate_type: str) -> dict[str, float]:
    """Deterministic Ethiopian Labour Proclamation 1156/2019 Art. 68 calculator."""
    multipliers = {
        "day": 1.5,        # 6:00 AM - 10:00 PM
        "night": 1.75,     # 10:00 PM - 6:00 AM
        "rest_day": 2.0,   # Weekly rest day
        "holiday": 2.5,    # Public holiday
    }
    hourly_rate = monthly_salary / 208.0  # Standard 8h/day * 26 working days
    multiplier = multipliers.get(rate_type, 1.5)
    total_ot_pay = round(hourly_rate * multiplier * hours, 2)
    return {
        "hourly_rate_etb": round(hourly_rate, 2),
        "multiplier": multiplier,
        "overtime_pay_etb": total_ot_pay,
    }


async def query_workers_rights_llm(
    message: str,
    language: str = "Amharic",
    session_history: Optional[list[dict[str, Any]]] = None,
    model_name: Optional[str] = None,
) -> dict[str, Any]:
    """
    Query CfA Vector Store for Proclamation chunks, ground with LABOR_RIGHTS_SYSTEM_PROMPT,
    and generate response via CfA Chat Completions.
    """
    cfg = get_cfa_rag_config()
    headers = {
        "Authorization": f"Bearer {cfg['cfa_api_key']}",
        "x-litellm-api-key": cfg["cfa_api_key"],
        "Content-Type": "application/json",
    }
    model = model_name or os.getenv("CFA_MODEL_NAME") or "gpt-4o-mini"
    target_model = MODEL_ALIASES.get(model, model)
    models_to_try = [target_model, DEFAULT_CFA_MODEL, BACKUP_CFA_MODEL]
    seen = set()
    models_to_try = [m for m in models_to_try if not (m in seen or seen.add(m))]

    chunks = []

    # Step 1: Retrieve grounded passages from uploaded Proclamation PDFs in CfA Vector Store
    if cfg["vector_store_id"]:
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                search_res = await client.post(
                    f"{cfg['cfa_base_url']}/v1/vector_stores/{cfg['vector_store_id']}/search",
                    headers=headers,
                    json={"query": message, "max_num_results": 5},
                )
                if search_res.status_code == 200:
                    results = search_res.json().get("data", [])
                    for item in results:
                        text = item.get("content", [{}])[0].get("text", "").strip()
                        if text:
                            chunks.append(text)
        except Exception as exc:
            logger.warning(f"CfA Vector Store search notice in query_workers_rights_llm: {exc}")

    # Step 1.2: Enrich with local Labour Proclamation 1156/2019 & ILO Conventions legal RAG corpus (instant <1ms)
    try:
        from rag_service import get_shared_rag_engine
        engine = get_shared_rag_engine()
        if engine:
            search_query = _expand_amharic_query(message)
            raw_local = engine.search(search_query, top_k=4)
            filtered_local = [r for r in raw_local if r.get("relevance_score", 0.0) >= 0.25]
            local_results = (filtered_local or raw_local[:2])[:3]
            for r in local_results:
                t = r.get("text", "").strip()
                art = r.get("article", "")
                if t:
                    chunks.append(f"[{art}] {t}" if art else t)
    except Exception as exc:
        logger.warning(f"Local RAG enrichment notice in query_workers_rights_llm: {exc}")

    # Fallback if no relevant chunks are found anywhere
    if not chunks:
        chunks.append(
            "[Ethiopian Labour Proclamation No. 1156/2019 (No. 1156/2011 E.C.) & ILO Conventions Baseline] "
            "Art. 88 & ILO C183 Maternity Leave (120 consecutive days: 30 prenatal + 90 postnatal, full pay). "
            "Art. 87 Pregnancy Work Protections (prohibits night work 10:00 PM-6:00 AM and overtime). "
            "Art. 14(1)(f) & Art. 32(1)(b) & ILO C190 Violence & Harassment (90 days' daily wage compensation + severance). "
            "Art. 92 & ILO C155 Occupational Safety & Free PPE. Art. 61/68 & ILO C1/C14 Working Hours (8h/day, 48h/week, 1.5x-2.5x overtime). "
            "Art. 113 & ILO C87/C98 Freedom of Association & Trade Unions."
        )

    context_block = "\n---\n".join(chunks)
    system_msg = LABOR_RIGHTS_SYSTEM_PROMPT.format(
        verified_channels=VERIFIED_SUPPORT_CHANNELS_BLOCK,
        retrieved_chunks=context_block,
    )

    # Bounded conversation history governed by centralized ENABLE_CONVERSATION_MEMORY & MAX_HISTORY_TURNS
    recent_history = trim_session_history(session_history)
    messages = [
        {"role": "system", "content": system_msg},
        *recent_history,
        {"role": "user", "content": message},
    ]

    # Step 2: Generate response via CfA Chat Completions (max_tokens=900 prevents Amharic mid-word clipping)
    reply = None
    async with httpx.AsyncClient(timeout=18.0) as client:
        for m_id in models_to_try:
            try:
                llm_res = await client.post(
                    f"{cfg['cfa_base_url']}/v1/chat/completions",
                    headers=headers,
                    json={
                        "model": m_id,
                        "messages": messages,
                        "temperature": 0.2,
                        "max_tokens": 900,
                    },
                )
                if llm_res.status_code == 200:
                    choices = llm_res.json().get("choices", [])
                    if choices and "message" in choices[0]:
                        candidate = choices[0]["message"].get("content", "").strip()
                        # Guard against degenerate repetition loops
                        words = candidate.split()
                        repetitive = False
                        if len(words) > 10:
                            for i in range(len(words) - 5):
                                if len(set(words[i:i+6])) == 1:
                                    repetitive = True
                                    break
                        if candidate and not repetitive:
                            reply = candidate
                            break
            except Exception as exc:
                logger.warning(f"CfA workers rights completion model '{m_id}' failed: {exc}")
                continue

    if not reply:
        if language.lower().startswith("am"):
            reply = (
                "በኢትዮጵያ የአሰሪና ሠራተኛ አዋጅ ቁጥር 1156/2019 (1156/2011 ዓ.ም) እና በILO ስምምነቶች መሠረት መደበኛ የሥራ ሰዓት በቀን 8 ሰዓት እና በሳምንት 48 ሰዓት ሲሆን ትርፍ ሰዓት በ1.5x–2.5x ይሰላል (አንቀጽ 61፣ 68፤ ILO C1/C14)፤ የወሊድ ፈቃድ 120 ተከታታይ ቀናት (30 ከወሊድ በፊት + 90 በኋላ) ሙሉ ደመወዝ ነው (አንቀጽ 88፤ ILO C183) እና ነፍሰ ጡር ሠራተኛ በሌሊት (10:00 PM–6:00 AM) ወይም በትርፍ ሰዓት አትሠራም (አንቀጽ 87)። ለተጨማሪ ድጋፍ የሠራተኛ ቁጥጥር ቢሮን፣ የሠራተኛ ማህበር ተወካይን ወይም የሕግ ድጋፍ ቢሮን ያነጋግሩ፤ ይህ ትምህርታዊ የሕግ መረጃ እንጂ የፍርድ ቤት ውክልና አይደለም።"
            )
        else:
            reply = (
                "Under Ethiopian Labour Proclamation No. 1156/2019 (No. 1156/2011 E.C.) and ILO Standards, regular work is 8 hours/day and 48 hours/week with 1.5x–2.5x overtime (Articles 61, 68; ILO C1/C14), maternity leave is 120 consecutive days (30 prenatal + 90 postnatal) with full pay (Article 88; ILO C183), and pregnant workers cannot be assigned night work (10:00 PM–6:00 AM) or overtime (Article 87). For specific grievances, please contact a labor inspector, trade union representative, or legal aid office; this is educational legal information, not formal court representation."
            )

    from rag_service import extract_dynamic_sources
    dynamic_sources, dynamic_citation = extract_dynamic_sources(
        chunks,
        user_query=message,
        answer_text=reply,
    )

    return {
        "answer": reply,
        "chunks_matched": len(chunks),
        "grounded": True,
        "sources": dynamic_sources,
        "citation": dynamic_citation,
    }


def get_cfa_rag_config() -> dict[str, str]:
    settings = get_settings()
    cfa_base_url = (
        os.getenv("CFA_BASE_URL")
        or os.getenv("CFA_API_BASE_URL")
        or getattr(settings, "CFA_BASE_URL", "")
        or getattr(settings, "CFA_API_BASE_URL", "")
        or "https://litellm.codeforafrica.org"
    ).rstrip("/")
    cfa_api_key = (
        os.getenv("CFA_API_KEY")
        or os.getenv("CFA_AI_API_KEY")
        or os.getenv("CFA_TEAM_API_KEY")
        or getattr(settings, "CFA_API_KEY", "")
        or getattr(settings, "CFA_AI_API_KEY", "")
        or getattr(settings, "CFA_TEAM_API_KEY", "")
        or ""
    )
    vector_store_id = (
        os.getenv("CFA_VECTOR_STORE_ID")
        or os.getenv("VECTOR_STORE_ID")
        or getattr(settings, "CFA_VECTOR_STORE_ID", "")
        or getattr(settings, "VECTOR_STORE_ID", "")
        or ""
    )
    aws_region = os.getenv("AWS_REGION") or getattr(settings, "AWS_REGION", "us-east-1")
    s3_bucket = os.getenv("S3_BUCKET_NAME") or getattr(settings, "S3_BUCKET_NAME", "")

    return {
        "cfa_base_url": cfa_base_url,
        "cfa_api_key": cfa_api_key,
        "vector_store_id": vector_store_id,
        "aws_region": aws_region,
        "s3_bucket": s3_bucket,
    }


def get_boto3_clients():
    """Lazily initialize boto3 S3 and Transcribe clients if available."""
    try:
        import boto3
        cfg = get_cfa_rag_config()
        if not cfg["s3_bucket"]:
            return None, None, None
        s3 = boto3.client("s3", region_name=cfg["aws_region"])
        transcribe = boto3.client("transcribe", region_name=cfg["aws_region"])
        return s3, transcribe, cfg["s3_bucket"]
    except Exception as exc:
        logger.warning(f"boto3 AWS client initialization notice: {exc}")
        return None, None, None


async def ask_labor_rag(
    user_query: str,
    language: str = "Amharic",
    model: str = "gpt-4o-mini",
    session_history: Optional[list[dict[str, Any]]] = None,
) -> dict[str, Any]:
    """
    Search Ethiopian labor law documents in CfA Vector Store (or local RAG fallback)
    and generate a grounded response using CfA Chat Completions.
    """
    from rag_service import ask_labor_rag as _ask_rag
    return await _ask_rag(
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
    """
    Transcribe audio bytes or file stream using Amazon Transcribe (am-ET / en-US).
    Uploads ephemerally to S3, polls for Transcribe job completion,
    fetches transcript, and purges S3 object immediately (ghost mode).
    """
    s3_client, transcribe_client, s3_bucket = get_boto3_clients()
    if not (s3_client and transcribe_client and s3_bucket):
        return None

    try:
        import io
        if isinstance(audio_source, bytes):
            file_obj = io.BytesIO(audio_source)
        elif hasattr(audio_source, "read"):
            if hasattr(audio_source, "seek"):
                audio_source.seek(0)
            file_obj = audio_source
        else:
            return None

        job_id = f"worker-voice-{uuid.uuid4()}"
        ext = filename.split(".")[-1].lower() if "." in filename else "wav"
        if ext not in ("wav", "mp3", "ogg", "flac", "webm", "m4a", "mp4"):
            ext = "wav"
        s3_key = f"voice-queries/{job_id}.{ext}"

        # 1. Upload worker audio to S3 for Amazon Transcribe
        s3_client.upload_fileobj(file_obj, s3_bucket, s3_key)

        # 2. Run Amazon Transcribe
        transcribe_client.start_transcription_job(
            TranscriptionJobName=job_id,
            Media={"MediaFileUri": f"s3://{s3_bucket}/{s3_key}"},
            MediaFormat=ext,
            LanguageCode=language_code,
        )

        # Poll for completion in background loop
        max_wait_seconds = 45
        start_time = time.time()
        job_state = "IN_PROGRESS"
        status = {}

        while time.time() - start_time < max_wait_seconds:
            status = transcribe_client.get_transcription_job(TranscriptionJobName=job_id)
            job_state = status.get("TranscriptionJob", {}).get("TranscriptionJobStatus")
            if job_state in ("COMPLETED", "FAILED"):
                break
            await asyncio.sleep(1.2)

        transcribed_text = None
        if job_state == "COMPLETED":
            transcript_uri = status.get("TranscriptionJob", {}).get("Transcript", {}).get("TranscriptFileUri")
            if transcript_uri:
                async with httpx.AsyncClient() as client:
                    t_resp = await client.get(transcript_uri)
                    if t_resp.status_code == 200:
                        transcripts = t_resp.json().get("results", {}).get("transcripts", [])
                        if transcripts:
                            transcribed_text = transcripts[0].get("transcript")

        # 3. Clean up S3 audio object (zero session retention / ghost mode)
        if ghost_mode:
            try:
                s3_client.delete_object(Bucket=s3_bucket, Key=s3_key)
            except Exception:
                pass

        return transcribed_text
    except Exception as exc:
        logger.warning(f"Amazon Transcribe execution notice: {exc}")
        return None


async def process_voice_chat(
    audio_file: Any,
    filename: str = "worker_voice.wav",
    language_code: str = "am-ET",
    client_transcript: Optional[str] = None,
    session_history: Optional[list[dict[str, Any]]] = None,
) -> dict[str, Any]:
    """
    Transcribe audio (via client speech recognition or Amazon Transcribe)
    and query the CfA RAG pipeline with the worker's actual transcribed text.
    """
    from voice_service import process_voice_chat as _proc_voice
    return await _proc_voice(
        audio_file=audio_file,
        filename=filename,
        language_code=language_code,
        client_transcript=client_transcript,
        session_history=session_history,
    )
