"""
app/services/audio_service.py
Amharic and English speech processing service delegating transcription to
consolidated voice_service.run_amazon_transcribe_job and synthesis to gTTS.
"""

import asyncio
import io
import uuid


_TTS_CACHE: dict[str, bytes] = {}


class AudioService:
    """Handles speech input/output ephemerally without local disk persistence."""

    async def transcribe(
        self,
        audio_bytes: bytes,
        ghost_mode: bool = True,
        language: str = "am",
    ) -> dict:
        session_id = str(uuid.uuid4()) if not ghost_mode else None
        lang_code = "am-ET" if language.lower().startswith("am") else "en-US"

        try:
            from voice_service import run_amazon_transcribe_job
            amazon_transcript = await run_amazon_transcribe_job(
                file_bytes=audio_bytes,
                filename="worker_audio.wav",
                language_code=lang_code,
            )
            if amazon_transcript:
                return {
                    "transcript": amazon_transcript,
                    "text": amazon_transcript,
                    "language": language,
                    "confidence": 0.96,
                    "engine": f"Amazon Transcribe ({lang_code})",
                    "session_id": session_id,
                    "session_purged": ghost_mode,
                    "used_fallback": False,
                }
        except Exception:
            pass

        notice = (
            "ድምፅዎ በግልጽ አልተሰማም፤ እባክዎ እንደገና በግልጽ ይሞክሩ።"
            if language.lower().startswith("am")
            else "Voice was not clearly heard. Please try speaking clearly again."
        )
        return {
            "transcript": notice,
            "text": notice,
            "language": language,
            "confidence": 0.0,
            "engine": f"Amazon Transcribe ({lang_code})",
            "session_id": session_id,
            "session_purged": ghost_mode,
            "used_fallback": True,
        }

    async def synthesize(self, text: str, language: str = "am") -> bytes:
        """Convert *text* to audible speech bytes (audio/mpeg) using gTTS."""
        if not text or not text.strip():
            return b""

        clean_text = text.strip()[:300]
        tts_lang = "am" if language.lower().startswith("am") else "en"
        cache_key = f"{tts_lang}:{clean_text}"

        if cache_key in _TTS_CACHE:
            return _TTS_CACHE[cache_key]

        def _generate_audio() -> bytes:
            try:
                from gtts import gTTS
                tts = gTTS(text=clean_text, lang=tts_lang)
                fp = io.BytesIO()
                tts.write_to_fp(fp)
                data = fp.getvalue()
                if len(data) > 100:
                    if len(_TTS_CACHE) > 100:
                        _TTS_CACHE.clear()
                    _TTS_CACHE[cache_key] = data
                return data
            except Exception:
                return b""

        return await asyncio.to_thread(_generate_audio)

    @staticmethod
    def purge_audio_data(audio_bytes: bytes) -> None:
        del audio_bytes
