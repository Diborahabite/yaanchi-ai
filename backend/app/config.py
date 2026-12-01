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
