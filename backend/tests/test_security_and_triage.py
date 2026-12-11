"""
tests/test_security_and_triage.py
Comprehensive pytest suite covering:
1. Verified phone-number allowlist filter
2. Pre-RAG safeguarding crisis triage routing
3. used_fallback flag propagation on LLM failure
4. Security controls (X-App-Key, rate limiting, 1000-char caps, language validation)
5. Knowledge base doc_type filtering, article chunking, legal accuracy, & AWS cleanup
"""

from unittest.mock import AsyncMock, MagicMock, patch
import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.core.rag_engine import RAGEngine
from app.core.safeguarding import detect_high_risk_crisis
from app.core.security import filter_unverified_phone_numbers, get_rate_limiter
from main import app
from scripts.ingest_proclamation import split_gazette_by_article


client = TestClient(app)


@pytest.fixture(autouse=True)
def reset_rate_limiter():
    get_rate_limiter().reset()
    yield
    get_rate_limiter().reset()


def _headers() -> dict[str, str]:
    s = get_settings()
    return {"X-App-Key": s.APP_API_KEY or s.DEV_APP_KEY}


# ---------------------------------------------------------------------------
# 1. Verified Phone-Number Filter
# ---------------------------------------------------------------------------

def test_phone_filter_redacts_unverified_and_preserves_verified_and_legal_numbers():
    raw = (
        "Under Proclamation No. 1156/2019 Article 88 (120 days), call 991 in an emergency. "
        "Do not dial unverified numbers like 6922, 8221, +251 911 234 567, or 0911223344."
    )
    filtered = filter_unverified_phone_numbers(raw)
    # Legal citations & verified emergency 991 preserved
    assert "1156/2019" in filtered
    assert "Article 88" in filtered
    assert "120 days" in filtered
    assert "991" in filtered
    # Unverified shortcodes and mobile numbers stripped
    assert "6922" not in filtered
    assert "8221" not in filtered
    assert "+251 911 234 567" not in filtered
    assert "0911223344" not in filtered
    assert "[UNVERIFIED_NUMBER_REMOVED]" in filtered


# ---------------------------------------------------------------------------
# 2. Crisis Triage Routing (Bypasses Legal Citations)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "query,expected_cat",
    [
        ("I was raped by my supervisor last night", "sexual_assault"),
        ("ተደፈርኩ እባክዎ እርዱኝ", "sexual_assault"),
        ("He hit me and I am bleeding badly", "severe_injury_danger"),
        ("I want to kill myself right now", "self_harm_suicide"),
        ("ራሴን ማጥፋት እፈልጋለሁ", "self_harm_suicide"),
    ],
)
def test_crisis_detection_categories(query: str, expected_cat: str):
    assert detect_high_risk_crisis(query) == expected_cat


@pytest.mark.asyncio
async def test_crisis_triage_bypasses_rag_and_citations():
    from rag_service import ask_labor_rag

    with patch("rag_service.search_vector_store", new_callable=AsyncMock) as mock_vs:
        res = await ask_labor_rag("I want to kill myself, please help", language="en")
        mock_vs.assert_not_called()
        assert res["is_crisis_triage"] is True
        assert res["sources"] == []
        assert res["citation"] == ""
        assert res["used_fallback"] is False
        assert "991" in res["answer"]


# ---------------------------------------------------------------------------
# 3. used_fallback Flag on LLM Failure
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_used_fallback_true_when_llm_fails(monkeypatch):
    from rag_service import ask_labor_rag

    monkeypatch.setenv("CFA_API_KEY", "dummy-key")
    get_settings.cache_clear()
    try:
        with patch("rag_service.search_vector_store", new_callable=AsyncMock, return_value=[
            {"article": "Article 88", "text": "Article 88 grants 120 consecutive days maternity leave.", "doc_type": "official_law"}
        ]):
            with patch("httpx.AsyncClient.post", new_callable=AsyncMock, side_effect=RuntimeError("Gateway timeout")):
                res = await ask_labor_rag("How many days is maternity leave?", language="en")
                assert res["used_fallback"] is True
                assert res["sources"] == []
                assert "1156/2019" in res["disclaimer"]
    finally:
        get_settings.cache_clear()


@pytest.mark.asyncio
async def test_used_fallback_false_when_llm_succeeds(monkeypatch):
    from rag_service import ask_labor_rag

    monkeypatch.setenv("CFA_API_KEY", "dummy-key")
    get_settings.cache_clear()
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "choices": [{
            "message": {"content": "Hello dear friend! Under Article 88, maternity leave is 120 consecutive days. Reach us at 0911223344."},
            "finish_reason": "stop",
        }]
    }
    try:
        with patch("rag_service.search_vector_store", new_callable=AsyncMock, return_value=[
            {"article": "Article 88", "text": "Article 88 grants 120 consecutive days maternity leave.", "doc_type": "official_law"}
        ]):
            with patch("httpx.AsyncClient.post", new_callable=AsyncMock, return_value=mock_resp):
                res = await ask_labor_rag("How many days is maternity leave?", language="en")
                assert res["used_fallback"] is False
                assert "0911223344" not in res["answer"]
                assert "[UNVERIFIED_NUMBER_REMOVED]" in res["answer"]
                assert any("88" in s for s in res["sources"])
    finally:
        get_settings.cache_clear()


# ---------------------------------------------------------------------------
# 4. Security Controls (Auth, Rate Limit, 1000-char Cap, Language Validation)
# ---------------------------------------------------------------------------

def test_auth_required_on_ai_voice_speech_routes():
    assert client.post("/api/v1/chat", json={"query": "hello", "language": "en"}).status_code == 401
    assert client.post("/api/v1/workers-rights/ask", json={"message": "hello", "language": "en"}).status_code == 401
    assert client.post("/api/v1/legal-qa", json={"question": "overtime pay", "language": "en"}).status_code == 401
    assert client.post("/api/v1/synthesize", json={"text": "hello", "language": "en"}).status_code == 401
    assert client.post("/api/v1/transcribe", data={"language": "am"}).status_code == 401


def test_input_validation_1000_chars_and_language_whitelist():
    long_q = "a" * 1001
    res_len = client.post("/api/v1/chat", headers=_headers(), json={"query": long_q, "language": "en"})
    assert res_len.status_code == 422

    res_hist = client.post(
        "/api/v1/chat",
        headers=_headers(),
        json={
            "query": "overtime pay",
            "language": "en",
            "session_history": [{"role": "user", "content": "x" * 1001}],
        },
    )
    assert res_hist.status_code == 422

    res_lang = client.post("/api/v1/chat", headers=_headers(), json={"query": "overtime", "language": "fr"})
    assert res_lang.status_code == 422


def test_rate_limiting_enforced(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "RATE_LIMIT_REQUESTS_PER_MINUTE", 2)
    h = _headers()
    payload = {"question": "What are normal working hours?", "language": "en"}
    assert client.post("/api/v1/legal-qa", headers=h, json=payload).status_code == 200
    assert client.post("/api/v1/legal-qa", headers=h, json=payload).status_code == 200
    third = client.post("/api/v1/legal-qa", headers=h, json=payload)
    assert third.status_code == 429


# ---------------------------------------------------------------------------
# 5. Legal Data Accuracy, doc_type Filtering, Chunking, & AWS Cleanup
# ---------------------------------------------------------------------------

def test_local_rag_filters_to_official_law_only_and_deduplicates():
    engine = RAGEngine()
    engine.load()
    engine.add_chunk({
        "id": "blog_1",
        "doc_type": "secondary_guide",
        "source": "Internal Research Blog",
        "article": "Blog Note",
        "text": "Blog speculation about overtime pay rate 1.5x and annual leave",
        "raw_text": "Blog speculation about overtime pay rate",
    })
    results = engine.search("overtime pay rate", top_k=5)
    assert all(r["doc_type"] == "official_law" for r in results)
    assert not any(r["article"] == "Blog Note" for r in results)
    assert not any(r["article"] == "Article 62" for r in engine.search("rest period", top_k=10))


def test_gazette_article_boundary_chunking():
    en_gazette = (
        "Article 77 Annual Leave\nEvery worker gets 16 working days paid annual leave.\n"
        "Article 88 Maternity Leave\nEvery pregnant worker gets 120 consecutive days."
    )
    am_gazette = (
        "አንቀጽ 77 ዓመታዊ ፈቃድ\nማንኛውም ሠራተኛ 16 የሥራ ቀናት ያገኛል።\n"
        "አንቀጽ 88 የወሊድ ፈቃድ\nነፍሰ ጡር ሠራተኛ 120 ቀናት ታገኛለች።"
    )
    chunks = split_gazette_by_article(en_gazette, amharic_text=am_gazette)
    assert len(chunks) == 2
    assert chunks[0]["article"] == "Article 77"
    assert chunks[0]["doc_type"] == "official_law"
    assert "አንቀጽ 77" in chunks[0]["amharic_text"]
    assert chunks[1]["article"] == "Article 88"


@pytest.mark.asyncio
async def test_aws_transcribe_cleans_up_s3_and_job_on_failure():
    from voice_service import run_amazon_transcribe_job

    mock_s3 = MagicMock()
    mock_transcribe = MagicMock()
    mock_transcribe.start_transcription_job.side_effect = RuntimeError("Transcribe failure")

    with patch("voice_service.get_boto3_clients", return_value=(mock_s3, mock_transcribe, "test-bucket")):
        res = await run_amazon_transcribe_job(b"RIFF" + b"\x00" * 100, filename="q.wav", language_code="am-ET")
        assert res is None
        mock_s3.upload_fileobj.assert_called_once()
        mock_s3.delete_object.assert_called_once()

    # Now fail during polling after job started -> BOTH S3 and Transcribe job must be deleted
    mock_s3.reset_mock()
    mock_transcribe.reset_mock()
    mock_transcribe.start_transcription_job.side_effect = None
    mock_transcribe.get_transcription_job.side_effect = RuntimeError("Polling failure")

    with patch("voice_service.get_boto3_clients", return_value=(mock_s3, mock_transcribe, "test-bucket")):
        res = await run_amazon_transcribe_job(b"RIFF" + b"\x00" * 100, filename="q.wav", language_code="am-ET")
        assert res is None
        mock_s3.delete_object.assert_called_once()
        mock_transcribe.delete_transcription_job.assert_called_once()
