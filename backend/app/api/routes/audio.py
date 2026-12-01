"""
app/api/routes/audio.py
Endpoints for Amharic speech transcription and text-to-speech synthesis.
All audio processing is ephemeral — no audio data is ever persisted.
"""

from typing import Optional
from fastapi import APIRouter, File, Form, HTTPException, Response, UploadFile, status, Request

from app.services.audio_service import AudioService

router = APIRouter()
_audio_service = AudioService()

# Maximum upload size: 25 MB (covers long field recordings in M4A/AAC)
MAX_AUDIO_BYTES = 25 * 1024 * 1024

# Accepted MIME types — includes M4A, AAC, WEBM, FLAC as well as WAV/MP3/OGG
ACCEPTED_AUDIO_MIME = {
    "audio/wav", "audio/x-wav", "audio/wave",
    "audio/mpeg", "audio/mp3",
    "audio/ogg", "application/ogg",
    "audio/mp4", "audio/x-m4a", "audio/aac", "audio/x-aac",
    "audio/webm", "video/webm",
    "audio/flac", "audio/x-flac",
    "audio/3gpp", "audio/3gpp2",
    "application/octet-stream",  # generic fallback browsers sometimes send
}


@router.post(
    "/transcribe",
    summary="Transcribe Amharic Audio",
    description=(
        "Upload an audio file containing spoken Amharic (or English). "
        "Accepted formats: WAV, MP3, OGG, M4A, AAC, WEBM, FLAC, 3GPP. "
        "The audio is processed ephemerally and never stored. "
        "ghost_mode=true (default) ensures zero session retention."
    ),
    status_code=status.HTTP_200_OK,
)
async def transcribe_audio(
    file: UploadFile | None = File(None, description="Audio file to transcribe (WAV, MP3, OGG, M4A, AAC, WEBM, FLAC, 3GPP)."),
    audio: UploadFile | None = File(None, description="Audio file alias (WAV, MP3, OGG, M4A, AAC, WEBM, FLAC, 3GPP)."),
    ghost_mode: bool = Form(True, description="Purge session data immediately after transcription."),
    language: str = Form("am", description="BCP-47 language tag: 'am' or 'en'."),
) -> dict:
    """
    Transcribe uploaded audio to text.

    Accepts WAV, MP3, OGG, M4A/AAC, WEBM, FLAC, 3GPP via field 'file' or 'audio'.
    Returns transcript, language, confidence score, and session_purged flag.
    Cleans up memory in a try...finally block (ghost_mode=true).
    """
    if language not in ("am", "en"):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="language must be 'am' (Amharic) or 'en' (English).",
        )

    upload = None
    for candidate in (file, audio):
        if candidate is not None and getattr(candidate, "filename", ""):
            upload = candidate
            break
    if upload is None:
        upload = file or audio

    if upload is None or not getattr(upload, "filename", ""):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="ድምፅዎ በግልጽ አልተሰማም፤ እባክዎ እንደገና በግልጽ ይሞክሩ።",
        )

    # Resolve MIME type — derive from extension if browser sends generic content-type
    content_type = (upload.content_type or "").split(";")[0].strip().lower()
    filename = upload.filename or ""
    ext_mime_map = {
        ".m4a": "audio/x-m4a", ".aac": "audio/aac",
        ".wav": "audio/wav",    ".mp3": "audio/mpeg",
        ".ogg": "audio/ogg",   ".flac": "audio/flac",
        ".webm": "audio/webm", ".3gp": "audio/3gpp",
        ".mp4": "audio/mp4",
    }
    for ext, mime in ext_mime_map.items():
        if filename.lower().endswith(ext):
            content_type = content_type or mime
            break

    if content_type and content_type not in ACCEPTED_AUDIO_MIME:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=(
                f"Unsupported audio format: '{content_type}' (file: '{filename}'). "
                "Accepted formats: WAV, MP3, OGG, M4A, AAC, WEBM, FLAC."
            ),
        )

    audio_bytes = b""
    try:
        audio_bytes = await upload.read()

        if len(audio_bytes) == 0:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="ድምፅዎ በግልጽ አልተሰማም፤ እባክዎ እንደገና በግልጽ ይሞክሩ።",
            )

        if len(audio_bytes) > MAX_AUDIO_BYTES:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"Audio file exceeds the maximum allowed size of {MAX_AUDIO_BYTES // (1024*1024)} MB.",
            )

        result = await _audio_service.transcribe(
            audio_bytes=audio_bytes,
            ghost_mode=ghost_mode,
            language=language,
        )

        result["filename"] = filename or "(unnamed)"
        result["detected_format"] = content_type or "unknown"
        result["size_bytes"] = len(audio_bytes)
        return result
    finally:
        if audio_bytes:
            AudioService.purge_audio_data(audio_bytes)


@router.post(
    "/synthesize",
    summary="Text-to-Speech Synthesis",
    description=(
        "Convert a legal response text to spoken audio. "
        "Returns audio/wav bytes for playback in the mobile client. "
        "Supports both application/json and form-data payloads."
    ),
    response_class=Response,
    status_code=status.HTTP_200_OK,
)
async def synthesize_speech(
    request: Request,
    text: Optional[str] = Form(None, description="Text to synthesise (form-data)."),
    language: Optional[str] = Form(None, description="BCP-47 language tag: 'am' or 'en'."),
) -> Response:
    """
    Synthesise speech from *text* and return raw audio bytes.

    In the stub implementation this returns an empty WAV payload.
    Wire up Google Cloud Text-to-Speech or a local TTS model for production.
    """
    content_type = request.headers.get("content-type", "")
    target_text = text
    target_lang = language or "am"

    if "application/json" in content_type:
        try:
            body = await request.json()
            target_text = body.get("text", target_text)
            target_lang = body.get("language", target_lang)
        except Exception:
            pass

    if not target_text or not target_text.strip():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Field 'text' is required and must not be empty.",
        )

    if target_lang not in ("am", "en"):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="language must be 'am' or 'en'.",
        )

    audio_bytes = await _audio_service.synthesize(text=target_text, language=target_lang)

    return Response(
        content=audio_bytes,
        media_type="audio/mpeg",
        headers={"X-Session-Purged": "true"},
    )

