"""
voice_service.py — Consolidated Workers' Rights Voice Chat Service.
Integrates Amazon Transcribe, Amazon S3 (with guaranteed try...finally deletion of both
S3 object and Transcribe job using asyncio.to_thread), and the unified RAG pipeline.
"""

import asyncio
import io
import logging
import time
import uuid
from typing import Any, Optional
import httpx

from app.config import get_settings
from rag_service import ask_labor_rag

logger = logging.getLogger(__name__)

# Languages officially supported by Amazon Transcribe here
TRANSCRIBE_SUPPORTED_LANGUAGES = {
    "am-ET": "Amharic",
    "en-US": "English (US)",
    "en-GB": "English (UK)",
}


def get_aws_config() -> dict[str, str]:
    """Retrieve AWS settings from centralized app.config.get_settings()."""
    settings = get_settings()
    return {
        "region": settings.AWS_REGION,
        "access_key": settings.AWS_ACCESS_KEY_ID,
        "secret_key": settings.AWS_SECRET_ACCESS_KEY,
        "s3_bucket": settings.S3_BUCKET_NAME,
    }


def get_boto3_clients():
    """Lazily initialize boto3 S3 and Transcribe clients."""
    try:
        import boto3
        cfg = get_aws_config()
        if not cfg["s3_bucket"]:
            return None, None, None

        kwargs = {"region_name": cfg["region"]}
        if cfg["access_key"] and cfg["secret_key"]:
            kwargs["aws_access_key_id"] = cfg["access_key"]
            kwargs["aws_secret_access_key"] = cfg["secret_key"]

        s3 = boto3.client("s3", **kwargs)
        transcribe = boto3.client("transcribe", **kwargs)
        return s3, transcribe, cfg["s3_bucket"]
    except Exception as exc:
        logger.warning(f"boto3 AWS client initialization notice: {exc}")
        return None, None, None


async def run_amazon_transcribe_job(
    file_bytes: bytes,
    filename: str = "worker_voice.wav",
    language_code: str = "am-ET",
    max_wait_seconds: int = 35,
) -> Optional[str]:
    """
    Upload audio to S3, run an Amazon Transcribe job using asyncio.to_thread for all
    blocking boto3 calls, and ALWAYS purge BOTH the S3 object and the Transcribe job
    inside a try...finally block regardless of success or failure.
    """
    if not file_bytes:
        return None

    s3_client, transcribe_client, s3_bucket = get_boto3_clients()
    if not (s3_client and transcribe_client and s3_bucket):
        logger.info("AWS Transcribe or S3 bucket not configured, using fallback.")
        return None

    job_id = f"worker-voice-{uuid.uuid4()}"
    ext = filename.split(".")[-1].lower() if "." in filename else "wav"
    if ext not in ("wav", "mp3", "ogg", "flac", "webm", "m4a", "mp4"):
        ext = "wav"
    s3_key = f"voice-queries/{job_id}.{ext}"

    uploaded_to_s3 = False
    started_transcribe_job = False

    try:
        # 1. Upload audio bytes to S3 off the event loop
        file_obj = io.BytesIO(file_bytes)
        await asyncio.to_thread(s3_client.upload_fileobj, file_obj, s3_bucket, s3_key)
        uploaded_to_s3 = True
        media_uri = f"s3://{s3_bucket}/{s3_key}"

        # 2. Start Amazon Transcribe job off the event loop
        await asyncio.to_thread(
            transcribe_client.start_transcription_job,
            TranscriptionJobName=job_id,
            Media={"MediaFileUri": media_uri},
            MediaFormat=ext,
            LanguageCode=language_code,
        )
        started_transcribe_job = True

        # 3. Poll until COMPLETED or FAILED
        start_time = time.time()
        job_status = "IN_PROGRESS"
        transcribe_resp: dict[str, Any] = {}

        while time.time() - start_time < max_wait_seconds:
            transcribe_resp = await asyncio.to_thread(
                transcribe_client.get_transcription_job,
                TranscriptionJobName=job_id,
            )
            job_status = transcribe_resp.get("TranscriptionJob", {}).get("TranscriptionJobStatus")
            if job_status in ("COMPLETED", "FAILED"):
                break
            await asyncio.sleep(1.2)

        transcribed_text = None
        if job_status == "COMPLETED":
            transcript_uri = (
                transcribe_resp.get("TranscriptionJob", {})
                .get("Transcript", {})
                .get("TranscriptFileUri")
            )
            if transcript_uri:
                async with httpx.AsyncClient(timeout=10.0) as client:
                    t_res = await client.get(transcript_uri)
                    if t_res.status_code == 200:
                        transcripts = t_res.json().get("results", {}).get("transcripts", [])
                        if transcripts:
                            transcribed_text = transcripts[0].get("transcript")

        return transcribed_text
    except Exception as exc:
        logger.warning(f"Amazon Transcribe execution notice: {exc}")
        return None
    finally:
        # 4. Ephemeral cleanup: delete BOTH S3 object and Transcribe job immediately
        if uploaded_to_s3:
            try:
                await asyncio.to_thread(s3_client.delete_object, Bucket=s3_bucket, Key=s3_key)
            except Exception as del_err:
                logger.warning(f"S3 object cleanup notice: {del_err}")
        if started_transcribe_job:
            try:
                await asyncio.to_thread(
                    transcribe_client.delete_transcription_job,
                    TranscriptionJobName=job_id,
                )
            except Exception as job_err:
                logger.warning(f"Transcribe job cleanup notice: {job_err}")


async def transcribe_with_local_sr(file_bytes: bytes, language_code: str = "am-ET") -> Optional[str]:
    """
    Fallback STT using SpeechRecognition (Google STT API for am-ET and en-US) in a worker thread.
    """
    if not file_bytes or len(file_bytes) < 44:
        return None

    def _run_sr() -> Optional[str]:
        try:
            import speech_recognition as sr
            recognizer = sr.Recognizer()
            try:
                with sr.AudioFile(io.BytesIO(file_bytes)) as source:
                    audio_data = recognizer.record(source)
            except Exception:
                return None

            primary_lang = "am-ET" if language_code.startswith("am") else "en-US"
            for lang_try in (primary_lang, "en-US" if primary_lang == "am-ET" else "am-ET"):
                try:
                    text = recognizer.recognize_google(audio_data, language=lang_try)
                    if text and text.strip():
                        return text.strip()
                except Exception:
                    continue
            return None
        except Exception as exc:
            logger.info(f"Local speech recognition notice: {exc}")
            return None

    return await asyncio.to_thread(_run_sr)


async def process_voice_chat(
    audio_file: Any,
    filename: str = "worker_voice.wav",
    language_code: str = "am-ET",
    client_transcript: Optional[str] = None,
    session_history: Optional[list[dict[str, Any]]] = None,
) -> dict[str, Any]:
    """
    Process voice chat query through the single consolidated STT + RAG pipeline.
    """
    if language_code not in TRANSCRIBE_SUPPORTED_LANGUAGES and not (client_transcript and client_transcript.strip()):
        unsupported_msg = (
            f"The selected language code '{language_code}' is not supported for speech recognition. "
            "Supported voice languages are Amharic (am-ET) and English (en-US)."
        )
        return {
            "transcript": "",
            "answer": unsupported_msg,
            "sources_used": 0,
            "used_fallback": True,
            "error": "unsupported_voice_language",
        }

    file_bytes = b""
    try:
        if isinstance(audio_file, bytes):
            file_bytes = audio_file
        elif hasattr(audio_file, "read"):
            if hasattr(audio_file, "seek"):
                audio_file.seek(0)
            res = audio_file.read()
            file_bytes = await res if asyncio.iscoroutine(res) else res
    except Exception as read_err:
        logger.warning(f"Failed to read audio file bytes: {read_err}")

    transcribed_text = None
    if client_transcript and client_transcript.strip():
        transcribed_text = client_transcript.strip()[:1000]
    elif file_bytes:
        transcribed_text = await run_amazon_transcribe_job(
            file_bytes=file_bytes,
            filename=filename,
            language_code=language_code,
        )
        if not transcribed_text:
            transcribed_text = await transcribe_with_local_sr(
                file_bytes=file_bytes,
                language_code=language_code,
            )

    if not transcribed_text or not transcribed_text.strip():
        if language_code.startswith("am"):
            unclear_msg = (
                "ድምፅዎ በግልጽ አልተሰማም፤ እባክዎ ጥያቄዎን በማይክሮፎኑ በድጋሚ በግልጽ ይናገሩ ወይም ከታች ባለው የጽሑፍ መፃፊያ ይጠይቁ።"
            )
        else:
            unclear_msg = (
                "Your voice could not be clearly transcribed. Please speak clearly into the microphone again or type your question in chat."
            )
        return {
            "transcript": "",
            "unclear_audio": True,
            "answer": unclear_msg,
            "sources_used": 0,
            "used_fallback": True,
        }

    lang_code = "am" if language_code.startswith("am") else "en"
    rag_result = await ask_labor_rag(
        user_query=transcribed_text,
        language=lang_code,
        session_history=session_history,
    )

    return {
        "transcript": transcribed_text,
        "query": transcribed_text,
        "answer": rag_result.get("answer", ""),
        "sources_used": rag_result.get("sources_used", 0),
        "sources": rag_result.get("sources", []),
        "citation": rag_result.get("citation", ""),
        "used_fallback": rag_result.get("used_fallback", False),
        "is_crisis_triage": rag_result.get("is_crisis_triage", False),
        "disclaimer": rag_result.get("disclaimer", ""),
    }
