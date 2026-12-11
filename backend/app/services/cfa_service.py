"""
app/services/cfa_service.py
Administrative CFA AI Sandbox Integration Service for Yanchi AI.
Uses centralized app.config.get_settings() and open-weight Gemma 3 27B default.
"""

from typing import Any
import httpx

from app.config import get_settings


def get_cfa_credentials() -> tuple[str, str]:
    """Retrieve CFA credentials strictly from centralized settings."""
    settings = get_settings()
    return settings.CFA_BASE_URL.rstrip("/"), settings.CFA_API_KEY


async def query_sandbox_ai(
    prompt: str,
    system_prompt: str | None = None,
    model: str = "default",
    timeout: float | None = None,
) -> dict[str, Any]:
    """
    Query the CFA AI Sandbox API with a user prompt.
    Defaults to open-weight Gemma 3 27B configured via CFA_MODEL_NAME.
    """
    settings = get_settings()
    base_url, api_key = get_cfa_credentials()

    if not api_key or api_key in ("your_actual_team_api_key_here", "your_actual_cfa_key_here", "your_cfa_api_key_here"):
        raise ValueError("CFA_API_KEY is not configured. Please set CFA_API_KEY in your .env file.")

    headers = {
        "Authorization": f"Bearer {api_key}",
        "x-litellm-api-key": api_key,
        "Content-Type": "application/json",
    }

    messages: list[dict[str, str]] = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    messages.append({"role": "user", "content": prompt})

    chosen_model = (
        settings.CFA_MODEL_NAME
        if model in ("default", "", None)
        else model
    )

    payload = {
        "model": chosen_model,
        "messages": messages,
        "max_tokens": 900,
        "temperature": 0.2,
    }

    if base_url.endswith("/v1"):
        endpoint = f"{base_url}/chat/completions"
    elif "/chat/completions" in base_url:
        endpoint = base_url
    else:
        endpoint = f"{base_url}/v1/chat/completions"

    effective_timeout = timeout or settings.REQUEST_TIMEOUT_SECONDS

    async with httpx.AsyncClient() as client:
        response = await client.post(
            endpoint,
            json=payload,
            headers=headers,
            timeout=effective_timeout,
        )
        response.raise_for_status()
        return response.json()
