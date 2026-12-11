"""
app/config.py — Single centralized configuration & contact registry for Yanchi AI.
Reads environment variables cleanly without duplicate config readers across services.
"""

from dataclasses import dataclass
from functools import lru_cache
import os
from pathlib import Path
import secrets
from dotenv import load_dotenv
from pydantic_settings import BaseSettings, SettingsConfigDict

# Load environment variables from backend/.env if present
env_path = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(dotenv_path=env_path)

# Ephemeral per-process runtime secret used only if DEVICE_TOKEN_SECRET is unset
_EPHEMERAL_RUNTIME_SECRET = secrets.token_hex(32)


@dataclass(frozen=True)
class SupportContact:
    id: str
    name: str
    amharic_name: str
    category: str
    phone: str
    location: str
    description: str
    amharic_desc: str
    verified: bool
    last_verified_date: str


# TODO: Verify local NGO/union hotlines with local partners before enabling verified=True.
VERIFIED_CONTACTS: list[SupportContact] = [
    SupportContact(
        id="police-emergency",
        name="Ethiopian Police Emergency Line",
        amharic_name="የፖሊስ አስቸኳይ ስልክ መስመር",
        category="emergency",
        phone="991",
        location="Nationwide (Ethiopia)",
        description="Immediate emergency response for physical danger, assault, or unlawful confinement.",
        amharic_desc="አፋጣኝ የአካል አደጋ፣ ጥቃት ወይም ያለፈቃድ መታገት ሲያጋጥም ለድንገተኛ እርዳታ።",
        verified=True,
        last_verified_date="2026-12-08",
    ),
    SupportContact(
        id="mols-inspectorate",
        name="Ministry of Labor and Skills (MoLS) / Local Labor Inspector Office",
        amharic_name="የሥራና ክህሎት ሚኒስቴር / የአካባቢ የሠራተኛ ቁጥጥር ቢሮ",
        category="advocacy",
        phone="",
        location="Addis Ababa & Regional Labor Bureaus",
        description="Government labor inspection office for formal workplace complaints under Proclamation No. 1156/2019.",
        amharic_desc="በአዋጅ ቁጥር 1156/2019 መሠረት የሥራ ቦታ ቅሬታዎችን የሚያስተናግድ የመንግሥት የቁጥጥር ቢሮ።",
        verified=True,
        last_verified_date="2026-12-08",
    ),
    SupportContact(
        id="trade-union",
        name="Factory Trade Union Representative / Workers' Committee",
        amharic_name="የፋብሪካው የሠራተኛ ማህበር ተወካይ / የሠራተኞች ኮሚቴ",
        category="union",
        phone="",
        location="On-site / Industrial Park Union Desk",
        description="Workplace union representative or elected workers' committee for collective grievances.",
        amharic_desc="በፋብሪካው ውስጥ ያሉ የሠራተኛ ማህበር ተወካዮች ወይም የሠራተኞች ኮሚቴ።",
        verified=True,
        last_verified_date="2026-12-08",
    ),
    SupportContact(
        id="legal-aid-office",
        name="Local Legal Aid Center / Ethiopian Women Lawyers Association (EWLA) Office",
        amharic_name="የአካባቢ የሕግ ድጋፍ ቢሮ / የኢትዮጵያ ሴት የሕግ ባለሙያዎች ማኅበር (EWLA)",
        category="legal",
        phone="",
        location="Addis Ababa & Regional Chapters",
        description="Free legal counseling and women's legal aid offices (confirm active local phone locally).",
        amharic_desc="ነፃ የሕግ ምክር እና የሴቶች የሕግ ድጋፍ ቢሮዎች።",
        verified=True,
        last_verified_date="2026-12-08",
    ),
    # Unverified shortcodes / phone numbers explicitly marked verified=False and excluded from production responses
    SupportContact(
        id="ewla-shortcode-unverified",
        name="EWLA Shortcode (Pending Verification)",
        amharic_name="የEWLA አጭር መስመር (ማረጋገጫ የሚጠብቅ)",
        category="legal",
        phone="6922",
        location="Addis Ababa & Regional Offices",
        description="Shortcode pending independent partner verification.",
        amharic_desc="በአካባቢው ማረጋገጫ የሚጠብቅ የስልክ መስመር።",
        verified=False,
        last_verified_date="pending-verification",
    ),
    SupportContact(
        id="mols-shortcode-unverified",
        name="MoLS Shortcode (Pending Verification)",
        amharic_name="የሥራና ክህሎት ሚኒስቴር አጭር መስመር (ማረጋገጫ የሚጠብቅ)",
        category="advocacy",
        phone="8221",
        location="Kazanchis, Addis Ababa",
        description="Shortcode pending independent verification.",
        amharic_desc="ማረጋገጫ የሚጠብቅ የስልክ መስመር።",
        verified=False,
        last_verified_date="pending-verification",
    ),
    SupportContact(
        id="cetu-landline-unverified",
        name="Confederation of Ethiopian Trade Unions (CETU)",
        amharic_name="የኢትዮጵያ ሠራተኛ ማኅበራት ኮንፌዴሬሽን",
        category="union",
        phone="+251 11 551 5444",
        location="Meskel Square, Addis Ababa",
        description="Trade union confederation (phone pending re-verification).",
        amharic_desc="የሠራተኛ ማህበራት ኮንፌዴሬሽን (ስልክ ማረጋገጫ የሚጠብቅ)።",
        verified=False,
        last_verified_date="pending-verification",
    ),
    SupportContact(
        id="aau-clinic-unverified",
        name="AAU Free Legal Aid Clinic",
        amharic_name="የአዲስ አበባ ዩኒቨርሲቲ ነፃ የሕግ ክሊኒክ",
        category="legal",
        phone="+251 11 123 9700",
        location="Sidist Kilo, Addis Ababa",
        description="University legal clinic (phone pending re-verification).",
        amharic_desc="ነፃ የሕግ ክሊኒክ (ስልክ ማረጋገጫ የሚጠብቅ)።",
        verified=False,
        last_verified_date="pending-verification",
    ),
]

# Institutional escalation channels without unverified phone numbers
VERIFIED_SUPPORT_CHANNELS: list[str] = [
    c.name for c in VERIFIED_CONTACTS if c.verified and c.category != "emergency"
]

# Unverified shortcodes must never be emitted in production responses
OFFLINE_HOTLINE_NUMBER: str = ""

# Conversation memory policy (RAM-only; client assistant turns are never trusted)
ENABLE_CONVERSATION_MEMORY: bool = True
MAX_HISTORY_TURNS: int = 4

SUPPORTED_LANGUAGES: set[str] = {"am", "en", "om", "ti"}
_LANGUAGE_ALIASES: dict[str, str] = {
    "am": "am",
    "amharic": "am",
    "am-et": "am",
    "en": "en",
    "english": "en",
    "en-us": "en",
    "en-gb": "en",
    "om": "om",
    "oromo": "om",
    "afaan oromo": "om",
    "afaan oromoo": "om",
    "ti": "ti",
    "tigrinya": "ti",
}


def normalize_language(language: str | None, *, strict: bool = False) -> str:
    """
    Validate and normalize language tags against {'am', 'en', 'om', 'ti'}.
    Raises ValueError when strict=True and value is unsupported.
    """
    raw = (language or "").strip().lower()
    if not raw:
        if strict:
            raise ValueError("Language is required and must be one of: am, en, om, ti.")
        return "am"
    canonical = _LANGUAGE_ALIASES.get(raw)
    if canonical in SUPPORTED_LANGUAGES:
        return canonical
    if strict:
        raise ValueError("Unsupported language. Allowed values are: am, en, om, ti.")
    return "am"


def get_verified_phone_numbers() -> set[str]:
    """Return normalized phone numbers explicitly marked verified=True."""
    verified_nums: set[str] = set()
    for c in VERIFIED_CONTACTS:
        if c.verified and c.phone:
            digits = "".join(ch for ch in c.phone if ch.isdigit())
            if digits:
                verified_nums.add(digits)
                verified_nums.add(c.phone.strip())
    return verified_nums


def get_verified_contacts(*, include_unverified: bool = False) -> list[dict]:
    """Serialize contacts, excluding unverified numbers by default."""
    items: list[dict] = []
    for c in VERIFIED_CONTACTS:
        if not include_unverified and not c.verified:
            continue
        items.append({
            "id": c.id,
            "name": c.name,
            "amharic_name": c.amharic_name,
            "category": c.category,
            "phone": c.phone if c.verified else "",
            "location": c.location,
            "description": c.description,
            "amharic_desc": c.amharic_desc,
            "verified": c.verified,
            "last_verified_date": c.last_verified_date,
        })
    return items


def get_verified_support_channels_block() -> str:
    """Return formatted bulleted string of verified institutional escalation channels."""
    return "\n".join(f"- {ch}" for ch in VERIFIED_SUPPORT_CHANNELS)


def trim_session_history(session_history: list[dict] | None) -> list[dict]:
    """
    Apply centralized conversation memory policy to incoming session_history.
    SECURITY: Strips client-submitted 'assistant' messages so untrusted callers
    cannot inject fabricated assistant turns to steer or jailbreak the LLM.
    Only sanitized 'user' turns (max 1,000 chars each, bounded by MAX_HISTORY_TURNS) are kept.
    """
    if not ENABLE_CONVERSATION_MEMORY or MAX_HISTORY_TURNS <= 0 or not session_history:
        return []
    sanitized: list[dict] = []
    for msg in session_history:
        if not isinstance(msg, dict):
            continue
        role = msg.get("role")
        content = msg.get("content")
        # Never trust client-supplied assistant turns
        if role == "user" and content:
            text = str(content).strip()[:1000]
            if text:
                sanitized.append({"role": "user", "content": text})
    return sanitized[-MAX_HISTORY_TURNS:]


def _parse_allowed_origins(raw: str | None) -> list[str]:
    default_origins = [
        "http://localhost:3000",
        "http://localhost:5173",
        "http://127.0.0.1:3000",
        "http://127.0.0.1:5173",
        "http://localhost:8081",
        "http://localhost:8000",
        "http://127.0.0.1:8000",
    ]
    if not raw:
        return default_origins
    raw_s = raw.strip()
    if raw_s.startswith("["):
        import json
        try:
            parsed = json.loads(raw_s)
            if isinstance(parsed, list):
                cleaned = [str(o).strip() for o in parsed if str(o).strip() and str(o).strip() != "*"]
                return cleaned or default_origins
        except Exception:
            pass
    cleaned = [o.strip() for o in raw_s.split(",") if o.strip() and o.strip() != "*"]
    return cleaned or default_origins


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    # General & Environment
    APP_NAME: str = "Yanchi AI"
    STEALTH_APP_TITLE: str = "Calculator"
    VERSION: str = "1.0.0"
    ENVIRONMENT: str = os.getenv("ENVIRONMENT", "development")
    DEBUG: bool = os.getenv("DEBUG", "false").lower() == "true"

    # Stealth Calculator Unlock Code (configurable, never hardcoded in client JS/TS)
    CALCULATOR_UNLOCK_CODE: str = os.getenv("CALCULATOR_UNLOCK_CODE", "1156=")

    # API Client Auth, Admin Auth & Rate Limiting
    APP_API_KEY: str = os.getenv("APP_API_KEY", "")
    DEV_APP_KEY: str = os.getenv("DEV_APP_KEY", "yanchi-local-dev-key")
    ADMIN_API_TOKEN: str = os.getenv("ADMIN_API_TOKEN", "")
    DEVICE_TOKEN_SECRET: str = os.getenv("DEVICE_TOKEN_SECRET", "") or _EPHEMERAL_RUNTIME_SECRET
    RATE_LIMIT_REQUESTS_PER_MINUTE: int = int(os.getenv("RATE_LIMIT_REQUESTS_PER_MINUTE", "30"))
    REQUEST_TIMEOUT_SECONDS: float = float(os.getenv("REQUEST_TIMEOUT_SECONDS", "18.0"))

    # Code for Africa (CfA) AI Sandbox — Single Config Source of Truth
    CFA_BASE_URL: str = (
        os.getenv("CFA_BASE_URL")
        or os.getenv("CFA_API_BASE_URL")
        or "https://gateway.sandbox.codeforafrica.org"
    ).rstrip("/")
    CFA_API_KEY: str = (
        os.getenv("CFA_API_KEY")
        or os.getenv("CFA_AI_API_KEY")
        or os.getenv("CFA_TEAM_API_KEY")
        or ""
    )
    CFA_VECTOR_STORE_ID: str = (
        os.getenv("CFA_VECTOR_STORE_ID")
        or os.getenv("VECTOR_STORE_ID")
        or "AFZQIRV5FQ"
    )
    # Open-weight Gemma 3 27B default (configurable via CFA_MODEL_NAME)
    CFA_MODEL_NAME: str = os.getenv("CFA_MODEL_NAME", "bedrock-google-gemma-3-27b-it")

    # AWS Transcribe & S3
    AWS_REGION: str = os.getenv("AWS_REGION", "us-east-1")
    AWS_ACCESS_KEY_ID: str = os.getenv("AWS_ACCESS_KEY_ID", "")
    AWS_SECRET_ACCESS_KEY: str = os.getenv("AWS_SECRET_ACCESS_KEY", "")
    S3_BUCKET_NAME: str = os.getenv("S3_BUCKET_NAME", "")

    # Vector / embedding store
    VECTOR_DB_PATH: str = "./chroma_db"

    # Ephemeral session TTL (seconds)
    EPHEMERAL_SESSION_TTL_SECONDS: int = 300

    # Explicit CORS origins (never '*' with credentials)
    ALLOWED_ORIGINS: list[str] = _parse_allowed_origins(os.getenv("ALLOWED_ORIGINS"))

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT.strip().lower() == "production"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the cached application settings singleton."""
    return Settings()
