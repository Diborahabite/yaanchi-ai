"""
app/config.py — Application settings via Pydantic BaseSettings.
Values are read from environment variables or a .env file.
"""

import os
from functools import lru_cache
from pathlib import Path
from dotenv import load_dotenv
from pydantic_settings import BaseSettings, SettingsConfigDict

# Load environment variables from .env
env_path = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(dotenv_path=env_path)


# Centralized, configurable verified support channels so Assistants A, B, and C
# never hallucinate unverified phone numbers or addresses.
# TODO: Replace placeholder notes with verified local hotline/office contacts before production release.
VERIFIED_SUPPORT_CHANNELS: list[str] = [
    "Ministry of Labor and Skills (MoLS) / Local Labor Inspector Office",
    "Factory Trade Union Representative / Workers' Committee",
    "Local Legal Aid Center / Ethiopian Women Lawyers Association (EWLA) (verify active hotline locally)",
]

# Step 5 offline fallback hotline constant.
# TODO: Verify active toll-free worker hotline before production
OFFLINE_HOTLINE_NUMBER: str = "6922"

# Conversation memory configuration (synchronized with frontend index.html):
# Bounded multi-turn window of MAX_HISTORY_TURNS user/assistant turn pairs (in-memory only).
# Set ENABLE_CONVERSATION_MEMORY = False or MAX_HISTORY_TURNS = 0 for strict single-turn stateless requests.
ENABLE_CONVERSATION_MEMORY: bool = True
MAX_HISTORY_TURNS: int = 4


def get_verified_support_channels_block() -> str:
    """Return formatted bulleted string of verified institutional escalation channels."""
    return "\n".join(f"- {ch}" for ch in VERIFIED_SUPPORT_CHANNELS)


def trim_session_history(session_history: list[dict] | None) -> list[dict]:
    """
    Apply centralized conversation memory policy to incoming session_history.
    Returns sanitized {role, content} entries bounded to MAX_HISTORY_TURNS turns,
    or an empty list when ENABLE_CONVERSATION_MEMORY is False.
    """
    if not ENABLE_CONVERSATION_MEMORY or MAX_HISTORY_TURNS <= 0 or not session_history:
        return []
    sanitized: list[dict] = []
    for msg in session_history:
        if isinstance(msg, dict) and msg.get("role") in ("user", "assistant") and msg.get("content"):
            sanitized.append({"role": msg["role"], "content": str(msg["content"])})
    return sanitized[-(MAX_HISTORY_TURNS * 2):]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    # General
    APP_NAME: str = "Yanchi AI"
    VERSION: str = "1.0.0"
    DEBUG: bool = False

    # Code for Africa (CfA) AI Sandbox
    CFA_BASE_URL: str = os.getenv("CFA_BASE_URL", "https://gateway.sandbox.codeforafrica.org")
    CFA_API_BASE_URL: str = os.getenv("CFA_API_BASE_URL", "https://gateway.sandbox.codeforafrica.org")
    CFA_API_KEY: str = os.getenv("CFA_API_KEY", "")
    CFA_AI_API_KEY: str = os.getenv("CFA_AI_API_KEY", "")
    CFA_TEAM_API_KEY: str = os.getenv("CFA_TEAM_API_KEY", "")
    CFA_VECTOR_STORE_ID: str = os.getenv("CFA_VECTOR_STORE_ID", "AFZQIRV5FQ")
    VECTOR_STORE_ID: str = os.getenv("VECTOR_STORE_ID", "AFZQIRV5FQ")
    CFA_MODEL_NAME: str = os.getenv("CFA_MODEL_NAME", "bedrock-amazon-nova-pro-v1-0")

    # AWS Transcribe & S3
    AWS_REGION: str = os.getenv("AWS_REGION", "us-east-1")
    AWS_ACCESS_KEY_ID: str = os.getenv("AWS_ACCESS_KEY_ID", "")
    AWS_SECRET_ACCESS_KEY: str = os.getenv("AWS_SECRET_ACCESS_KEY", "")
    S3_BUCKET_NAME: str = os.getenv("S3_BUCKET_NAME", "")

    # Vector / embedding store
    VECTOR_DB_PATH: str = "./chroma_db"

    # Ghost-mode ephemeral session TTL (seconds)
    EPHEMERAL_SESSION_TTL_SECONDS: int = 300

    # CORS
    ALLOWED_ORIGINS: list[str] = ["*"]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the cached application settings singleton."""
    return Settings()
