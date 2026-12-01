"""
voice_service.py — Workers' Rights Voice Chat Service.
Integrates Amazon Transcribe, Amazon S3, and CfA RAG Pipeline
for factory workers in Ethiopia.
"""

import asyncio
import io
import logging
import os
import time
import uuid
from typing import Any, Optional
import httpx
from dotenv import load_dotenv

from rag_service import ask_labor_rag, strip_pii

load_dotenv()
logger = logging.getLogger(__name__)

# Languages officially supported by Amazon Transcribe
TRANSCRIBE_SUPPORTED_LANGUAGES = {
    "am-ET": "Amharic",
    "en-US": "English (US)",
    "en-GB": "English (UK)",
    "ar-SA": "Arabic",
    "fr-FR": "French",
}


def get_aws_config() -> dict[str, str]:
    """Retrieve AWS credentials and S3 bucket settings."""
    return {
        "region": os.getenv("AWS_REGION", "us-east-1"),
        "access_key": os.getenv("AWS_ACCESS_KEY_ID", ""),
        "secret_key": os.getenv("AWS_SECRET_ACCESS_KEY", ""),
        "s3_bucket": os.getenv("S3_BUCKET_NAME", ""),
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
    max_wait_seconds: int = 40,
) -> Optional[str]:
    """
    Uploads audio file to S3, starts an Amazon Transcribe job,
    polls until COMPLETED or FAILED, extracts transcript, and purges S3 object (ghost mode).
    """
    s3_client, transcribe_client, s3_bucket = get_boto3_clients()
    if not (s3_client and transcribe_client and s3_bucket):
        logger.info("AWS Transcribe or S3 bucket not fully configured, using fallback.")
        return None

    job_id = f"worker-voice-{uuid.uuid4()}"
    ext = filename.split(".")[-1].lower() if "." in filename else "wav"
    if ext not in ("wav", "mp3", "ogg", "flac", "webm", "m4a", "mp4"):
        ext = "wav"
    s3_key = f"voice-queries/{job_id}.{ext}"

    try:
        # 1. Upload audio bytes to S3
        file_obj = io.BytesIO(file_bytes)
        s3_client.upload_fileobj(file_obj, s3_bucket, s3_key)
        media_uri = f"s3://{s3_bucket}/{s3_key}"

        # 2. Start Amazon Transcribe job
        transcribe_client.start_transcription_job(
            TranscriptionJobName=job_id,
            Media={"MediaFileUri": media_uri},
            MediaFormat=ext,
            LanguageCode=language_code,
        )

        # 3. Poll until COMPLETED or FAILED
        start_time = time.time()
        job_status = "IN_PROGRESS"
        transcribe_resp = {}

        while time.time() - start_time < max_wait_seconds:
            transcribe_resp = transcribe_client.get_transcription_job(TranscriptionJobName=job_id)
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
                async with httpx.AsyncClient() as client:
                    t_res = await client.get(transcript_uri)
                    if t_res.status_code == 200:
                        transcripts = (
                            t_res.json()
                            .get("results", {})
                            .get("transcripts", [])
                        )
                        if transcripts:
                            transcribed_text = transcripts[0].get("transcript")

        # 4. Clean up audio from S3 immediately for privacy / ghost mode compliance
        try:
            s3_client.delete_object(Bucket=s3_bucket, Key=s3_key)
        except Exception as del_err:
            logger.warning(f"S3 cleanup notice: {del_err}")

        return transcribed_text
    except Exception as exc:
        logger.warning(f"Amazon Transcribe execution error: {exc}")
        return None


async def transcribe_with_local_sr(file_bytes: bytes, language_code: str = "am-ET") -> Optional[str]:
    """
    Fallback STT using SpeechRecognition (Google STT API for am-ET and en-US).
    Operates in-memory on PCM WAV bytes with zero persistence (ghost mode).
    """
    if not file_bytes or len(file_bytes) < 44:
        return None

    try:
        import speech_recognition as sr
        recognizer = sr.Recognizer()

        # If audio is PCM WAV
        try:
            with sr.AudioFile(io.BytesIO(file_bytes)) as source:
                audio_data = recognizer.record(source)
        except Exception:
            return None

        primary_lang = "am-ET" if language_code.startswith("am") else "en-US"
        try:
            text = recognizer.recognize_google(audio_data, language=primary_lang)
            if text and text.strip():
                return text.strip()
        except Exception:
            pass

        # Try fallback language
        fallback_lang = "en-US" if primary_lang == "am-ET" else "am-ET"
        try:
            text = recognizer.recognize_google(audio_data, language=fallback_lang)
            if text and text.strip():
                return text.strip()
        except Exception:
            pass

        return None
    except Exception as exc:
        logger.info(f"Local speech recognition notice: {exc}")
        return None


async def process_voice_chat(
    audio_file: Any,
    filename: str = "worker_voice.wav",
    language_code: str = "am-ET",
    client_transcript: Optional[str] = None,
    session_history: Optional[list[dict[str, Any]]] = None,
) -> dict[str, Any]:
    """
    Process voice chat query:
    1. Check language support for Amazon Transcribe.
    2. Transcribe voice audio via Amazon Transcribe (or client transcript / fallback).
    3. Pass the transcribed text into the exact same RAG chat pipeline (ask_labor_rag).
    4. Return {"transcript": transcribed_text, "answer": ..., "sources_used": ...}.
    """
    # 1. Check if language is supported by Amazon Transcribe
    if language_code not in TRANSCRIBE_SUPPORTED_LANGUAGES and not (client_transcript and client_transcript.strip()):
        unsupported_msg = (
            f"The selected language code '{language_code}' is currently in development for direct speech recognition. "
            "Please speak in Amharic (am-ET) or English (en-US), or type your question in chat."
        )
        return {
            "transcript": "",
            "answer": unsupported_msg,
            "sources_used": 0,
            "error": "unsupported_voice_language",
        }

    # 2. Read audio bytes
    file_bytes = b""
    try:
        if isinstance(audio_file, bytes):
            file_bytes = audio_file
        elif hasattr(audio_file, "read"):
            if hasattr(audio_file, "seek"):
                audio_file.seek(0)
            res = audio_file.read()
            if asyncio.iscoroutine(res):
                file_bytes = await res
            else:
                file_bytes = res
    except Exception as read_err:
        logger.warning(f"Failed to read audio file bytes: {read_err}")

    # 3. Extract transcript: Client transcript -> Amazon Transcribe -> Local SpeechRecognition
    transcribed_text = None
    if client_transcript and client_transcript.strip():
        transcribed_text = client_transcript.strip()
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

    # 4. If voice was silent or could not be transcribed, return polite message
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
            "answer": unclear_msg,
            "sources_used": 0,
        }

    # 5. Pass into the exact same RAG pipeline as /api/chat
    lang_name = "Amharic" if language_code.startswith("am") else "English"
    rag_result = await ask_labor_rag(
        user_query=transcribed_text,
        language=lang_name,
        session_history=session_history,
    )

    return {
        "transcript": transcribed_text,
        "query": transcribed_text,
        "answer": rag_result.get("answer", ""),
        "sources_used": rag_result.get("sources_used", 0),
        "sources": rag_result.get("sources", []),
        "citation": rag_result.get("citation", ""),
    }
