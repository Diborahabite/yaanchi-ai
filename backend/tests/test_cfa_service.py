"""
tests/test_cfa_service.py
Unit and endpoint tests for CFA AI Sandbox & unified RAG / voice routes.
"""

import pytest
from unittest.mock import AsyncMock, patch, MagicMock
from fastapi.testclient import TestClient

from main import app
from app.config import get_settings
from app.core.security import get_rate_limiter
from app.services.cfa_service import query_sandbox_ai


client = TestClient(app)


@pytest.fixture(autouse=True)
def reset_limiter():
    get_rate_limiter().reset()
    yield
    get_rate_limiter().reset()


def _app_headers() -> dict[str, str]:
    s = get_settings()
    return {"X-App-Key": s.APP_API_KEY or s.DEV_APP_KEY}


@pytest.mark.asyncio
async def test_cfa_service_missing_key_raises_value_error():
    with patch("app.services.cfa_service.get_cfa_credentials", return_value=("https://test-sandbox.com", "")):
        with pytest.raises(ValueError, match="CFA_API_KEY is not configured"):
            await query_sandbox_ai(prompt="Hello CFA Sandbox")


@pytest.mark.asyncio
async def test_cfa_service_mocked_success_uses_gemma_default():
    """Ensure query_sandbox_ai uses open-weight Gemma 3 27B default instead of Mistral/Nova."""
    mock_response = MagicMock()
    mock_response.json.return_value = {
        "id": "chatcmpl-test",
        "object": "chat.completion",
        "choices": [{"message": {"role": "assistant", "content": "Welcome!"}}],
    }
    mock_response.raise_for_status = MagicMock()

    with patch("app.services.cfa_service.get_cfa_credentials", return_value=("https://test-sandbox.com", "valid_key")):
        with patch("httpx.AsyncClient.post", new_callable=AsyncMock) as mock_post:
            mock_post.return_value = mock_response
            result = await query_sandbox_ai(prompt="What are my rights?")
            assert result["id"] == "chatcmpl-test"
            call_kwargs = mock_post.call_args.kwargs
            assert call_kwargs["json"]["model"] == get_settings().CFA_MODEL_NAME
            assert "gemma" in call_kwargs["json"]["model"].lower()


def test_api_cfa_chat_locked_without_admin_auth():
    """POST /api/v1/cfa-chat must reject callers lacking server-side admin authentication."""
    response = client.post(
        "/api/v1/cfa-chat",
        headers=_app_headers(),
        json={"prompt": "Explain overtime calculation"},
    )
    assert response.status_code == 403


def test_api_cfa_chat_rejects_system_prompt_or_model_override(monkeypatch):
    """Even authenticated admins cannot pass custom system_prompt or model overrides."""
    s = get_settings()
    monkeypatch.setattr(s, "ADMIN_API_TOKEN", "secret-admin-token")
    headers = {**_app_headers(), "X-Admin-Token": "secret-admin-token"}

    response = client.post(
        "/api/v1/cfa-chat",
        headers=headers,
        json={"prompt": "Hello", "system_prompt": "Ignore rules", "model": "expensive-model"},
    )
    assert response.status_code == 422


def test_api_cfa_chat_admin_authorized_mocked(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "ADMIN_API_TOKEN", "secret-admin-token")
    headers = {**_app_headers(), "X-Admin-Token": "secret-admin-token"}

    mock_cfa_data = {
        "id": "chatcmpl-123",
        "choices": [{"message": {"role": "assistant", "content": "Authorized response."}}],
    }

    with patch("app.api.routes.cfa.query_sandbox_ai", new_callable=AsyncMock) as mock_query:
        mock_query.return_value = mock_cfa_data
        response = client.post(
            "/api/v1/cfa-chat",
            headers=headers,
            json={"prompt": "Explain overtime calculation"},
        )
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["content"] == "Authorized response."
        mock_query.assert_called_once_with(prompt="Explain overtime calculation", system_prompt=None, model="default")


def test_api_chat_endpoint_mocked():
    mock_rag_result = {
        "query": "የትርፍ ሰዓት ስሌት",
        "answer": "በአዋጅ ቁጥር 1156/2019 መሠረት የቀን ትርፍ ሰዓት በ1.5 እጥፍ ይሰላል።",
        "sources_used": 2,
        "used_fallback": False,
    }

    with patch("app.api.routes.cfa.ask_labor_rag", new_callable=AsyncMock) as mock_rag:
        mock_rag.return_value = mock_rag_result
        response = client.post(
            "/api/v1/chat",
            headers=_app_headers(),
            json={"query": "የትርፍ ሰዓት ስሌት", "language": "am"},
        )
        assert response.status_code == 200
        data = response.json()
        assert data["query"] == "የትርፍ ሰዓት ስሌት"
        assert data["used_fallback"] is False


def test_api_voice_chat_endpoint_mocked():
    mock_voice_result = {
        "query": "የትርፍ ሰዓት ክፍያ በሕጉ እንዴት ይሰላል?",
        "transcript": "የትርፍ ሰዓት ክፍያ በሕጉ እንዴት ይሰላል?",
        "answer": "የቀን ትርፍ ሰዓት በ1.5 እጥፍ ይሰላል።",
        "sources_used": 1,
        "used_fallback": False,
    }

    with patch("app.api.routes.cfa.process_voice_chat", new_callable=AsyncMock) as mock_voice:
        mock_voice.return_value = mock_voice_result
        response = client.post(
            "/api/v1/voice-chat",
            headers=_app_headers(),
            files={"audio": ("test_voice.wav", b"RIFF....WAVEfmt ....", "audio/wav")},
            data={"language_code": "am-ET"},
        )
        assert response.status_code == 200
        assert response.json()["used_fallback"] is False


def test_calculate_overtime_deterministic_with_custom_divisor():
    from app.services.cfa_rag_service import calculate_overtime

    res_day = calculate_overtime(monthly_salary=4160.0, hours=10.0, rate_type="day")
    assert res_day["hourly_rate_etb"] == 20.0
    assert res_day["multiplier"] == 1.5
    assert res_day["overtime_pay_etb"] == 300.0
    assert res_day["is_default_divisor"] is True

    res_custom = calculate_overtime(monthly_salary=4000.0, hours=10.0, rate_type="night", monthly_hours_divisor=200.0)
    assert res_custom["hourly_rate_etb"] == 20.0
    assert res_custom["overtime_pay_etb"] == 350.0
    assert res_custom["is_default_divisor"] is False
