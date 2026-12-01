"""
tests/test_cfa_service.py
Unit and endpoint tests for CFA AI Sandbox API integration.
"""

import pytest
from unittest.mock import AsyncMock, patch, MagicMock
from fastapi.testclient import TestClient

from main import app
from app.services.cfa_service import query_sandbox_ai


client = TestClient(app)


@pytest.mark.asyncio
async def test_cfa_service_missing_key_raises_value_error():
    """Ensure an unconfigured or default API key raises ValueError with clear message."""
    with patch("app.services.cfa_service.get_cfa_credentials", return_value=("https://test-sandbox.com", "")):
        with pytest.raises(ValueError, match="CFA_AI_API_KEY is not configured"):
            await query_sandbox_ai(prompt="Hello CFA Sandbox")


@pytest.mark.asyncio
async def test_cfa_service_mocked_success():
    """Ensure query_sandbox_ai sends proper payload and returns response."""
    mock_response = MagicMock()
    mock_response.json.return_value = {
        "id": "chatcmpl-test",
        "object": "chat.completion",
        "choices": [
            {
                "message": {"role": "assistant", "content": "Welcome to CFA Sandbox Response!"}
            }
        ],
    }
    mock_response.raise_for_status = MagicMock()

    with patch("app.services.cfa_service.get_cfa_credentials", return_value=("https://test-sandbox.com", "valid_team_key")):
        with patch("httpx.AsyncClient.post", new_callable=AsyncMock) as mock_post:
            mock_post.return_value = mock_response

            result = await query_sandbox_ai(
                prompt="What are my rights?",
                system_prompt="You are an Ethiopian labour lawyer.",
                model="bedrock-nvidia-nemotron-nano-12b-v2"
            )

            assert result["id"] == "chatcmpl-test"
            assert result["choices"][0]["message"]["content"] == "Welcome to CFA Sandbox Response!"
            mock_post.assert_called_once()
            call_kwargs = mock_post.call_args.kwargs
            assert call_kwargs["json"]["model"] == "bedrock-nvidia-nemotron-nano-12b-v2"
            assert len(call_kwargs["json"]["messages"]) == 2
            assert call_kwargs["json"]["messages"][0]["role"] == "system"
            assert call_kwargs["json"]["messages"][1]["role"] == "user"


def test_api_cfa_chat_endpoint_mocked():
    """Test POST /api/v1/cfa-chat endpoint."""
    mock_cfa_data = {
        "id": "chatcmpl-123",
        "choices": [
            {
                "message": {"role": "assistant", "content": "CFA response through FastAPI endpoint."}
            }
        ]
    }

    with patch("app.api.routes.cfa.query_sandbox_ai", new_callable=AsyncMock) as mock_query:
        mock_query.return_value = mock_cfa_data

        response = client.post(
            "/api/v1/cfa-chat",
            json={
                "prompt": "Explain overtime calculation under proclamation 1156/2019",
                "system_prompt": "Helpful Ethiopian labor legal assistant."
            }
        )

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["content"] == "CFA response through FastAPI endpoint."
        assert data["data"]["id"] == "chatcmpl-123"


def test_api_chat_endpoint_mocked():
    """Test POST /api/chat RAG endpoint."""
    mock_rag_result = {
        "query": "የትርፍ ሰዓት ስሌት",
        "answer": "በአዋጅ ቁጥር 1156/2011 መሠረት የቀን ትርፍ ሰዓት በ1.5 እጥፍ ይሰላል።",
        "sources_used": 2,
    }

    with patch("app.api.routes.cfa.ask_labor_rag", new_callable=AsyncMock) as mock_rag:
        mock_rag.return_value = mock_rag_result

        response = client.post(
            "/api/chat",
            json={"query": "የትርፍ ሰዓት ስሌት", "language": "Amharic"}
        )

        assert response.status_code == 200
        data = response.json()
        assert data["query"] == "የትርፍ ሰዓት ስሌት"
        assert "1.5" in data["answer"]
        assert data["sources_used"] == 2


def test_api_voice_chat_endpoint_mocked():
    """Test POST /api/voice-chat endpoint."""
    mock_voice_result = {
        "query": "የትርፍ ሰዓት ክፍያ በሕጉ እንዴት ይሰላል?",
        "transcribed_text": "የትርፍ ሰዓት ክፍያ በሕጉ እንዴት ይሰላል?",
        "answer": "የቀን ትርፍ ሰዓት በ1.5 እጥፍ ይሰላል።",
        "sources_used": 1,
    }

    with patch("app.api.routes.cfa.process_voice_chat", new_callable=AsyncMock) as mock_voice:
        mock_voice.return_value = mock_voice_result

        dummy_audio = b"RIFF....WAVEfmt ...."
        response = client.post(
            "/api/voice-chat",
            files={"audio": ("test_voice.wav", dummy_audio, "audio/wav")},
            data={"language_code": "am-ET"},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["query"] == "የትርፍ ሰዓት ክፍያ በሕጉ እንዴት ይሰላል?"
        assert data["answer"] == "የቀን ትርፍ ሰዓት በ1.5 እጥፍ ይሰላል።"


def test_calculate_overtime_deterministic():
    """Verify deterministic overtime calculations under Proclamation 1156/2019 Art. 68."""
    from app.services.cfa_rag_service import calculate_overtime

    # 4160 ETB salary -> 4160 / 208 = 20 ETB/hour
    res_day = calculate_overtime(monthly_salary=4160.0, hours=10.0, rate_type="day")
    assert res_day["hourly_rate_etb"] == 20.0
    assert res_day["multiplier"] == 1.5
    assert res_day["overtime_pay_etb"] == 300.0  # 20 * 1.5 * 10

    res_night = calculate_overtime(monthly_salary=4160.0, hours=10.0, rate_type="night")
    assert res_night["multiplier"] == 1.75
    assert res_night["overtime_pay_etb"] == 350.0  # 20 * 1.75 * 10

    res_rest = calculate_overtime(monthly_salary=4160.0, hours=5.0, rate_type="rest_day")
    assert res_rest["multiplier"] == 2.0
    assert res_rest["overtime_pay_etb"] == 200.0  # 20 * 2.0 * 5

    res_holiday = calculate_overtime(monthly_salary=4160.0, hours=4.0, rate_type="holiday")
    assert res_holiday["multiplier"] == 2.5
    assert res_holiday["overtime_pay_etb"] == 200.0  # 20 * 2.5 * 4


def test_workers_rights_ask_endpoint_mocked():
    """Test POST /api/v1/workers-rights/ask endpoint."""
    mock_llm_result = {
        "answer": "በአዋጅ ቁጥር 1156/2011 አንቀጽ 88 መሠረት የወሊድ ፈቃድ 120 ተከታታይ ቀናት ነው።",
        "chunks_matched": 3,
        "grounded": True,
    }

    with patch("app.api.routes.cfa.query_workers_rights_llm", new_callable=AsyncMock) as mock_query:
        mock_query.return_value = mock_llm_result

        response = client.post(
            "/api/v1/workers-rights/ask",
            json={
                "message": "ስለ ወሊድ ፈቃድ ማወቅ እፈልጋለሁ",
                "language": "Amharic",
                "session_history": []
            }
        )

        assert response.status_code == 200
        data = response.json()
        assert data["grounded"] is True
        assert "አንቀጽ 88" in data["answer"]
        assert data["chunks_matched"] == 3



