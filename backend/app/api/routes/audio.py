"""
app/api/routes/audio.py
Endpoints for speech transcription and text-to-speech synthesis.
Protected by X-App-Key / X-Device-Token and rate limiting.
"""

from typing import Optional
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, Response, UploadFile, status

from app.config import normalize_language
from app.core.security import rate_limit_ai, require_app_auth
from app.services.audio_service import AudioService

router = APIRouter()
_audio_service = AudioService()

MAX_AUDIO_BYTES = 25 * 1024 * 1024

ACCEPTED_AUDIO_MIME = {
    "audio/wav", "audio/x-wav", "audio/wave",
    "audio/mpeg", "audio/mp3",
    "audio/ogg", "application/ogg",
    "audio/mp4", "audio/x-m4a", "audio/aac", "audio/x-aac",
    "audio/webm", "video/webm",
    "audio/flac", "audio/x-flac",
    "audio/3gpp", "audio/3gpp2",
    "application/octet-stream",
}


@router.post(
    "/transcribe",
    summary="Transcribe Audio",
    description="Upload audio for ephemeral transcription. Requires X-App-Key or X-Device-Token.",
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(require_app_auth), Depends(rate_limit_ai)],
)
async def transcribe_audio(
    file: UploadFile | None = File(None),
    audio: UploadFile | None = File(None),
    ghost_mode: bool = Form(True),
    language: str = Form("am"),
) -> dict:
    try:
        norm_lang = normalize_language(language, strict=True)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))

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

    content_type = (upload.content_type or "").split(";")[0].strip().lower()
    filename = upload.filename or ""
    ext_mime_map = {
        ".m4a": "audio/x-m4a", ".aac": "audio/aac",
        ".wav": "audio/wav",    ".mp3": "audio/mpeg",
        ".ogg": "audio/ogg",    ".flac": "audio/flac",
        ".webm": "audio/webm",  ".3gp": "audio/3gpp",
        ".mp4": "audio/mp4",
    }
    for ext, mime in ext_mime_map.items():
        if filename.lower().endswith(ext):
            content_type = content_type or mime
            break

    if content_type and content_type not in ACCEPTED_AUDIO_MIME:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Unsupported audio format. Accepted formats: WAV, MP3, OGG, M4A, AAC, WEBM, FLAC.",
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
                detail=f"Audio file exceeds maximum size of {MAX_AUDIO_BYTES // (1024*1024)} MB.",
            )

        result = await _audio_service.transcribe(
            audio_bytes=audio_bytes,
            ghost_mode=ghost_mode,
            language=norm_lang,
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
    description="Convert response text (max 1,000 chars) to spoken audio. Requires X-App-Key or X-Device-Token.",
    response_class=Response,
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(require_app_auth), Depends(rate_limit_ai)],
)
async def synthesize_speech(
    request: Request,
    text: Optional[str] = Form(None),
    language: Optional[str] = Form(None),
) -> Response:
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

    if not target_text or not str(target_text).strip():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Field 'text' is required and must not be empty.",
        )

    if len(str(target_text)) > 1000:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Field 'text' must not exceed 1,000 characters.",
        )

    try:
        norm_lang = normalize_language(target_lang, strict=True)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))

    audio_bytes = await _audio_service.synthesize(text=str(target_text), language=norm_lang)

    return Response(
        content=audio_bytes,
        media_type="audio/mpeg",
        headers={"X-Session-Purged": "true"},
    )
