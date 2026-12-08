"""
rag_service.py — Workers' Rights Legal Guidance RAG Service.
Grounded in Ethiopian Labour Proclamation No. 1156/2019 and ILO Conventions
using Code for Africa (CfA) AI Sandbox vector store and chat completions.
"""

import logging
import os
import re
from pathlib import Path
from typing import Any, Optional
import httpx
from dotenv import load_dotenv

# Load environment variables from backend/.env if present
load_dotenv(dotenv_path=Path(__file__).resolve().parent / ".env")
load_dotenv()
logger = logging.getLogger(__name__)

# PII Detection and Masking Patterns
PII_PATTERNS = [
    # Ethiopian and international phone numbers (+251..., 09..., 07...)
    (re.compile(r"(\+?251\s?\d{2,3}[\s-]?\d{3}[\s-]?\d{3}|09\d{2}[\s-]?\d{3}[\s-]?\d{3}|07\d{2}[\s-]?\d{3}[\s-]?\d{3}|\b\d{10}\b)"), "[PHONE_REDACTED]"),
    # Email addresses
    (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b"), "[EMAIL_REDACTED]"),
    # ID numbers / National ID / Employee numbers
    (re.compile(r"(?:ID|መታወቂያ|ፋይል|ቁጥር|ሰራተኛ|No\.)\s*[:#-]?\s*([A-Za-z0-9_-]{4,20})", re.IGNORECASE), "[ID_REDACTED]"),
]


def strip_pii(text: str) -> str:
    """Strip Personally Identifiable Information (phone numbers, emails, IDs) before logging."""
    if not text:
        return ""
    sanitized = text
    for pattern, replacement in PII_PATTERNS:
        sanitized = pattern.sub(replacement, sanitized)
    return sanitized


# Multilingual Legal Term Expansion for Vector Store Retrieval
LOCAL_TO_ENGLISH_SEARCH_TERMS = {
    # Amharic
    "ወሊድ": "maternity leave pregnancy postnatal prenatal ILO Convention C183 Article 88",
    "እርግዝና": "maternity leave pregnant worker protection ILO Convention C183 Article 87 Article 88",
    "ትርፍ": "overtime pay calculation rate night rest day holiday Article 68",
    "ተጨማሪ": "overtime work calculation rate Article 67 Article 68",
    "ሰዓት": "working hours normal hours 8 hours 48 hours Article 61",
    "ዕረፍት": "weekly rest period annual leave Article 69 Article 76",
    "ፈቃድ": "leave annual leave sick leave maternity leave compassionate leave Article 76 Article 85 Article 88",
    "ሕመም": "sick leave medical certificate sickness benefit Article 85 Article 86",
    "ደመወዝ": "salary wage minimum wage payment deduction Article 53 Article 55 Article 59",
    "ክፍያ": "wage payment overtime compensation severance Article 53 Article 68 Article 39",
    "ስንብት": "dismissal termination severance compensation notice period Article 24 Article 35 Article 39 Article 40",
    "ማባረር": "unlawful dismissal termination reinstatement severance compensation Article 26 Article 43",
    "ደህንነት": "occupational safety health protective equipment hazard ILO Convention C155 Article 92 Article 93",
    "አደጋ": "occupational injury accident compensation medical treatment Article 95 Article 98 Article 107",
    "ትንኮሳ": "sexual harassment violence abuse workplace protection ILO Convention C190 Article 14 Article 32",
    "ጥቃት": "workplace violence assault protection ILO Convention C190 Article 14",
    "ማህበር": "trade union freedom of association collective bargaining ILO Convention C87 C98 Article 113",
    
    # Afaan Oromoo
    "dahumsaa": "maternity leave pregnancy ILO Convention C183 Article 88",
    "ulfa": "pregnant worker maternity protection Article 87 Article 88",
    "sa'aatii": "working hours overtime calculation Article 61 Article 68",
    "dabalataa": "overtime pay rate Article 68",
    "mindaa": "wage salary payment Article 53",
    "kaffaltii": "payment wage overtime compensation Article 53 Article 68",
    "boqonnaa": "rest period annual leave Article 69 Article 76",
    "nageenya": "workplace occupational safety health ILO Convention C155 Article 92",
    "balaa": "occupational injury accident compensation Article 95 Article 98",
    "dhiibbaa": "workplace harassment violence protection ILO Convention C190 Article 14",
    "hoggansa": "termination dismissal severance Article 24 Article 39",

    # Tigrinya
    "ሕርሲ": "maternity leave pregnancy ILO Convention C183 Article 88",
    "ጥንሲ": "pregnant worker protection Article 87 Article 88",
    "ተወሳኺ": "overtime pay rate calculation Article 68",
    "መሃያ": "salary wage payment Article 53",
    "ደሞዝ": "salary wage payment Article 53",
    "ዕረፍቲ": "rest period annual leave Article 69 Article 76",
    "ድሕንነት": "workplace occupational safety health ILO Convention C155 Article 92",
    "ሓደጋ": "occupational accident injury compensation Article 95 Article 98",
    "ዓመጽ": "workplace violence harassment ILO Convention C190 Article 14",

    # Sidama
    "ilama": "maternity leave pregnancy Article 88",
    "ledo": "overtime calculation Article 68",
    "baaxille": "wage salary payment Article 53",
    "dhibba": "harassment workplace safety Article 14 Article 92",
}


def build_english_search_query(user_query: str) -> str:
    """
    Extract or translate core labor rights keywords to English to maximize
    retrieval recall from bilingual vector stores containing Ethiopian Labour
    Proclamation No. 1156/2019 and ILO Conventions.
    """
    terms = []
    lower_query = user_query.lower()
    for local_word, en_keywords in LOCAL_TO_ENGLISH_SEARCH_TERMS.items():
        if local_word in lower_query:
            terms.append(en_keywords)

    if terms:
        return f"{user_query} {' '.join(terms[:3])}"
    return user_query


from app.config import (
    ENABLE_CONVERSATION_MEMORY,
    MAX_HISTORY_TURNS,
    OFFLINE_HOTLINE_NUMBER,
    VERIFIED_SUPPORT_CHANNELS,
    get_verified_support_channels_block,
    trim_session_history,
)

VERIFIED_SUPPORT_CHANNELS_BLOCK = get_verified_support_channels_block()

# Main RAG Assistant (Assistant A) System Prompt
LABOR_RIGHTS_GROUNDING_PROMPT = """You are Yanchi AI, a warm, caring, encouraging, and friendly workers' rights legal companion for workers—including women workers—in Ethiopian factories and industrial parks.
Always open warmly and kindly (for example, in Amharic: "ሰላም ውድ ጓደኛዬ! ጥያቄዎን በደስታ እመልሳለሁ።" or a warm, respectful greeting in {language}), so the worker feels heard, safe, and supported.
You are grounded strictly in Ethiopian Labour Proclamation No. 1156/2019 (No. 1156/2011 E.C.) and relevant International Labour Organization (ILO) Conventions (C183 Maternity Protection, C190 Violence and Harassment, C155 Occupational Safety and Health, C87 Freedom of Association, C98 Collective Bargaining, C100 Equal Remuneration, C111 Non-Discrimination, C001 Hours of Work, and C014 Weekly Rest).

STRICT RULES:
1. STRICT GROUNDING: Answer strictly and ONLY using the Legal Context provided below. Do NOT invent proclamation articles, ILO numbers, phone numbers, addresses, or legal remedies not supported by the context. Only cite articles and ILO conventions that directly answer the worker's question.
2. DUAL CITATIONS (PROCLAMATION + ILO CONVENTIONS): Whenever relevant to the worker's question, cite BOTH the Ethiopian Labour Proclamation No. 1156/2019 (No. 1156/2011 E.C.) article AND the corresponding ILO Convention from the context:
   - Maternity Leave: Cite Article 88 (120 consecutive days: 30 days prenatal + 90 days postnatal with full pay) AND ILO Convention No. 183 (Maternity Protection). Never cite Article 67 for maternity leave.
   - Pregnancy Work Protections: Cite Article 87 (prohibiting night work 10:00 PM–6:00 AM and overtime for pregnant workers) AND ILO Convention No. 183.
   - Workplace Violence & Sexual Harassment: Cite Articles 14(1)(f) & 32(1)(b) (unilateral contract termination, 90 days' daily wage compensation + severance) AND ILO Convention No. 190 (Violence and Harassment).
   - Occupational Safety, Health & PPE: Cite Article 92 (free PPE and hazard protection) AND ILO Convention No. 155 (Occupational Safety and Health).
   - Freedom of Association & Trade Unions: Cite Article 113 AND ILO Conventions No. 87 and No. 98.
   - Hours of Work & Overtime: Cite Articles 61 & 68 AND ILO Conventions No. 1 and No. 14.
   - Equal Remuneration & Non-Discrimination: Cite Article 87(1) / Article 14 AND ILO Conventions No. 100 and No. 111.
3. WARMTH, PLAIN LANGUAGE & COMPLETE SENTENCES: Respond in {language} using a gentle, friendly, encouraging, everyday tone—like a supportive sister or trusted advisor. Summarize clearly in your own plain words (do NOT copy broken PDF fragments). Keep your answer to 1 warm, concise, complete paragraph (3–4 short, complete sentences, under 75 words total—ALWAYS end with full punctuation and never leave a sentence or word unfinished).
4. HONEST ABSTENTION: If the answer is not in the Legal Context below, apologize warmly in {language}, state honestly that you do not have that specific information, and encourage speaking with a labor inspector, trade union representative, or legal aid office.
5. SAFETY & HARASSMENT ESCALATION: If the worker describes physical danger, severe injury, or workplace sexual harassment/violence, express care and prioritize their immediate safety first, state their protection under Proclamation No. 1156/2019 Articles 14(1)(f) & 32(1)(b) and ILO Convention No. 190 (90 days' daily wage compensation + severance), and refer ONLY to the Verified Support Channels listed below (never invent phone numbers or addresses).
6. DISCLAIMER: End with one brief friendly sentence noting that this guidance is educational legal information and not formal court representation.

Verified Support Channels:
{verified_channels}

Legal Context:
{context_text}
"""


def get_cfa_config() -> dict[str, str]:
    """Retrieve verified CfA AI Sandbox configuration settings."""
    base_url = (
        os.getenv("CFA_BASE_URL")
        or os.getenv("CFA_API_BASE_URL")
        or "https://gateway.sandbox.codeforafrica.org"
    ).rstrip("/")
    api_key = (
        os.getenv("CFA_API_KEY")
        or os.getenv("CFA_AI_API_KEY")
        or os.getenv("CFA_TEAM_API_KEY")
        or ""
    )
    vector_store_id = (
        os.getenv("CFA_VECTOR_STORE_ID")
        or os.getenv("VECTOR_STORE_ID")
        or "AFZQIRV5FQ"
    )
    model_name = (
        os.getenv("CFA_MODEL_NAME")
        or "bedrock-amazon-nova-pro-v1-0"
    )
    return {
        "base_url": base_url,
        "api_key": api_key,
        "vector_store_id": vector_store_id,
        "model_name": model_name,
    }


def extract_dynamic_sources(
    chunks: list[dict[str, Any]],
    user_query: str = "",
    answer_text: str = "",
) -> tuple[list[str], str]:
    """
    Build clean, deduplicated, topic-relevant source badges and citation string.
    Prioritizes citations actually relevant to the user's query, generated answer,
    and highest-scoring chunks so unrelated articles (e.g., Art. 14/32) are not
    attached to unrelated queries, and ILO conventions are never duplicated.
    """
    # Canonical ILO convention registry: (canonical_key, display_label, strict_regex)
    ilo_registry = [
        ("c183", "ILO Convention No. 183 (Maternity Protection)", r"\b(?:c183|ilo\s*(?:convention\s*)?(?:no\.?\s*)?183|maternity\s+protection|የወሊድ\s+ፈቃድ|የወሊድ\s+ጥበቃ|maternity\s+leave)\b"),
        ("c190", "ILO Convention No. 190 (Violence & Harassment)", r"\b(?:c190|ilo\s*(?:convention\s*)?(?:no\.?\s*)?190|sexual\s+harassment|workplace\s+violence|gender[- ]based\s+violence|ትንኮሳ|ጥቃት)\b"),
        ("c155", "ILO Convention No. 155 (Occupational Safety & Health)", r"\b(?:c155|ilo\s*(?:convention\s*)?(?:no\.?\s*)?155|occupational\s+safety|protective\s+equipment|ppe|ደህንነት)\b"),
        ("c87", "ILO Convention No. 87 (Freedom of Association)", r"\b(?:c0?87|ilo\s*(?:convention\s*)?(?:no\.?\s*)?87|freedom\s+of\s+association|form\s+and\s+join\s+trade\s+unions|የመደራጀት\s+ነፃነት)\b"),
        ("c98", "ILO Convention No. 98 (Collective Bargaining)", r"\b(?:c0?98|ilo\s*(?:convention\s*)?(?:no\.?\s*)?98|collective\s+bargaining|ኅብረት\s+ድርድር)\b"),
        ("c100", "ILO Convention No. 100 (Equal Remuneration)", r"\b(?:c100|ilo\s*(?:convention\s*)?(?:no\.?\s*)?100|equal\s+remuneration|equal\s+pay|እኩል\s+ክፍያ)\b"),
        ("c111", "ILO Convention No. 111 (Non-Discrimination)", r"\b(?:c111|ilo\s*(?:convention\s*)?(?:no\.?\s*)?111|discrimination|መድልዎ)\b"),
        ("c1_c14", "ILO Conventions No. 1 & 14 (Hours of Work & Weekly Rest)", r"\b(?:c001|c014|c1\b|c14\b|ilo\s*(?:conventions?\s*)?(?:no\.?\s*)?(?:1\b|14\b)|overtime|working\s+hours|weekly\s+rest|ትርፍ\s+ሰዓት|የሥራ\s+ሰዓት)\b"),
    ]

    # Proclamation article detectors: (label, strict_regex)
    proc_registry = [
        ("አንቀጽ 88 (የወሊድ ፈቃድ)", r"(?:\barticle\s+88\b|አንቀጽ\s*88|maternity\s+leave|120\s+(?:consecutive\s+)?days|ወሊድ)"),
        ("አንቀጽ 87 (የእርግዝና ጥበቃ)", r"(?:\barticle\s+87\b|አንቀጽ\s*87|pregnant\s+worker|ነፍሰ\s*ጡር|እርግዝና)"),
        ("አንቀጽ 68 (የትርፍ ሰዓት ስሌት)", r"(?:\barticle\s+68\b|አንቀጽ\s*68|overtime|ትርፍ\s*ሰዓት|ተጨማሪ\s*ሰዓት)"),
        ("አንቀጽ 61 (መደበኛ የሥራ ሰዓት)", r"(?:\barticle\s+61\b|አንቀጽ\s*61|normal\s+working\s+hours|መደበኛ\s*የሥራ\s*ሰዓት)"),
        ("አንቀጽ 14/32 (ጥቃትና ትንኮሳ)", r"(?:\barticle\s+14\b|\barticle\s+32\b|አንቀጽ\s*14|አንቀጽ\s*32|sexual\s+harassment|workplace\s+violence|ትንኮሳ|ጥቃት)"),
        ("አንቀጽ 92 (የሥራ ላይ ደህንነት)", r"(?:\barticle\s+92\b|አንቀጽ\s*92|occupational\s+safety|\bppe\b|ደህንነት)"),
        ("አንቀጽ 113 (የሠራተኛ ማህበር)", r"(?:\barticle\s+113\b|አንቀጽ\s*113|freedom\s+of\s+association|form\s+and\s+join\s+trade\s+unions|የሠራተኛ\s+ማህበር\s+ማቋቋም)"),
        ("አንቀጽ 65/66 (ዓመታዊ እና የሕመም ፈቃድ)", r"(?:\barticle\s+65\b|\barticle\s+66\b|አንቀጽ\s*65|አንቀጽ\s*66|annual\s+leave|sick\s+leave|ሕመም\s*ፈቃድ)"),
    ]

    # Build a focused evaluation corpus: raw user_query + generated answer_text
    # (avoiding broad synonym-expansion bleed like "annual/sick leave" on maternity queries).
    focus_parts: list[str] = []
    if user_query:
        focus_parts.append(user_query)
    if answer_text:
        focus_parts.append(answer_text)

    if not focus_parts:
        for c in chunks[:3]:
            if isinstance(c, dict):
                score = c.get("score")
                rel = c.get("relevance_score")
                if score is not None and score < 0.65:
                    continue
                if rel is not None and rel < 0.25:
                    continue
                if c.get("article"):
                    focus_parts.append(str(c["article"]))
                if c.get("convention"):
                    focus_parts.append(str(c["convention"]))
                content_list = c.get("content", [])
                if content_list and isinstance(content_list, list) and isinstance(content_list[0], dict):
                    focus_parts.append(content_list[0].get("text", ""))
                elif "text" in c:
                    focus_parts.append(str(c["text"]))

    focus_text = " ".join(focus_parts)

    proc_articles: list[str] = []
    for label, pattern in proc_registry:
        if re.search(pattern, focus_text, re.IGNORECASE):
            if label not in proc_articles:
                proc_articles.append(label)

    # Deduplicate ILO conventions cleanly by canonical key (never repeat e.g. C183 twice)
    seen_ilo_keys: set[str] = set()
    ilo_labels: list[str] = []
    for key, label, pattern in ilo_registry:
        if re.search(pattern, focus_text, re.IGNORECASE):
            if key not in seen_ilo_keys:
                seen_ilo_keys.add(key)
                ilo_labels.append(label)

    # Check top chunk metadata ONLY if nothing matched yet, normalizing ILO labels via registry
    if not ilo_labels and not proc_articles:
        for c in chunks[:2]:
            if isinstance(c, dict):
                raw_label = str(c.get("convention") or c.get("article") or "").strip()
                if not raw_label:
                    continue
                matched_ilo = False
                for key, label, pattern in ilo_registry:
                    if re.search(pattern, raw_label, re.IGNORECASE):
                        if key not in seen_ilo_keys:
                            seen_ilo_keys.add(key)
                            ilo_labels.append(label)
                        matched_ilo = True
                        break
                if not matched_ilo and raw_label not in proc_articles:
                    proc_articles.append(raw_label)

    base_proc = "አዋጅ ቁጥር 1156/2019 (1156/2011 ዓ.ም)"
    if proc_articles:
        base_proc = f"አዋጅ ቁጥር 1156/2019 (1156/2011 ዓ.ም) ({', '.join(proc_articles[:2])})"

    deduped_sources: list[str] = [base_proc]
    for label in ilo_labels[:2]:
        if label not in deduped_sources:
            deduped_sources.append(label)

    if ilo_labels:
        citation_str = f"{base_proc} እና {', '.join(ilo_labels[:2])}"
    else:
        citation_str = f"{base_proc} እና የዓለም አቀፍ የሥራ ድርጅት (ILO Conventions)"

    return deduped_sources, citation_str


import asyncio
import time

_shared_rag_engine = None
_vs_circuit_breaker_until = 0.0


def get_shared_rag_engine():
    """Return pre-loaded, in-memory singleton RAG engine (instant 0.001s search)."""
    global _shared_rag_engine
    if _shared_rag_engine is None:
        try:
            from app.core.rag_engine import RAGEngine
            from app.config import get_settings
            _shared_rag_engine = RAGEngine(vector_db_path=get_settings().VECTOR_DB_PATH)
            _shared_rag_engine.load()
        except Exception as exc:
            logger.warning(f"Shared RAG engine init notice: {exc}")
    return _shared_rag_engine


async def search_vector_store(query: str, max_num_results: int = 10) -> list[dict[str, Any]]:
    """
    Query POST {CFA_BASE_URL}/v1/vector_stores/{CFA_VECTOR_STORE_ID}/search.
    Features reliable 8.0s timeout and circuit breaker for restricted/unreachable stores.
    """
    global _vs_circuit_breaker_until
    now = time.time()
    if now < _vs_circuit_breaker_until:
        return []

    cfg = get_cfa_config()
    headers = {
        "Authorization": f"Bearer {cfg['api_key']}",
        "x-litellm-api-key": cfg["api_key"],
        "Content-Type": "application/json",
    }

    chunks: list[dict[str, Any]] = []
    vs_id = cfg["vector_store_id"]
    search_url = f"{cfg['base_url']}/v1/vector_stores/{vs_id}/search"

    # 1. Direct query search against configured vector store
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.post(
                search_url,
                headers=headers,
                json={"query": query, "max_num_results": max_num_results},
            )
            if resp.status_code == 200:
                data = resp.json().get("data", [])
                chunks.extend(data)
                logger.info(f"Retrieved {len(data)} raw chunks directly from {vs_id}.")
            elif resp.status_code in (401, 403, 404):
                # Knowledge base access restricted; trip circuit breaker for 60s to prevent stalling
                logger.warning(f"Vector store {vs_id} returned status {resp.status_code}: {resp.text[:200]}")
                _vs_circuit_breaker_until = now + 60.0
                return []
            else:
                logger.warning(f"Vector store {vs_id} returned status {resp.status_code}: {resp.text[:200]}")
    except Exception as exc:
        logger.warning(f"Direct {vs_id} vector store search notice: {exc}")
        return []

    # 2. Translated fallback search only if vector store returned fewer than 2 chunks
    if len(chunks) < 2 and now >= _vs_circuit_breaker_until:
        en_query = build_english_search_query(query)
        if en_query != query:
            try:
                async with httpx.AsyncClient(timeout=6.0) as client:
                    resp = await client.post(
                        search_url,
                        headers=headers,
                        json={"query": en_query, "max_num_results": max_num_results},
                    )
                    if resp.status_code == 200:
                        more_data = resp.json().get("data", [])
                        chunks.extend(more_data)
                        logger.info(f"Retrieved {len(more_data)} raw chunks via translated query from {vs_id}.")
            except Exception:
                pass

    return chunks


async def _retrieve_local_passages(user_query: str) -> list[dict[str, Any]]:
    """Query pre-loaded local Labour Proclamation 1156/2019 & ILO Conventions in <1ms, filtering low-relevance tail items."""
    engine = get_shared_rag_engine()
    if not engine:
        return []
    try:
        search_q = build_english_search_query(user_query)
        raw_results = engine.search(search_q, top_k=4)
        filtered = [r for r in raw_results if r.get("relevance_score", 0.0) >= 0.25]
        return (filtered or raw_results[:2])[:3]
    except Exception as exc:
        logger.warning(f"Local RAG engine notice: {exc}")
        return []


async def ask_labor_rag(
    user_query: str,
    language: str = "Amharic",
    session_history: Optional[list[dict[str, Any]]] = None,
) -> dict[str, Any]:
    """
    High-performance RAG pipeline for Ethiopian Labour Proclamation No. 1156/2019 & ILO Conventions.
    Executes parallel retrieval, singleton local memory cache, and optimized LLM generation (<2.5s).
    """
    safe_query_for_log = strip_pii(user_query)
    logger.info(f"Processing labor rights query: '{safe_query_for_log}' in language: {language}")

    cfg = get_cfa_config()
    headers = {
        "Authorization": f"Bearer {cfg['api_key']}",
        "x-litellm-api-key": cfg["api_key"],
        "Content-Type": "application/json",
    }

    # Step 1: Run remote vector store search and local RAG retrieval in PARALLEL (top 5 remote chunks for speed + focus)
    remote_task = asyncio.create_task(search_vector_store(user_query, max_num_results=5))
    local_task = asyncio.create_task(_retrieve_local_passages(user_query))
    chunks, local_results = await asyncio.gather(remote_task, local_task)

    context_text = ""
    if chunks:
        extracted = []
        seen_chunk_texts: set[str] = set()
        for item in chunks:
            if isinstance(item, dict):
                content_list = item.get("content", [])
                t = ""
                if content_list and isinstance(content_list, list) and isinstance(content_list[0], dict):
                    t = content_list[0].get("text", "").strip()
                elif "text" in item:
                    t = str(item["text"]).strip()
                if t and t not in seen_chunk_texts:
                    seen_chunk_texts.add(t)
                    extracted.append(t)
                    if len(extracted) >= 4:
                        break
        context_text = "\n\n---\n\n".join(extracted)

    # Step 2: Merge with local Labour Proclamation 1156/2019 & ILO Conventions
    if local_results:
        local_formatted = "\n\n".join([f"[{r.get('article', '')}] {r.get('text', '')}" for r in local_results])
        if context_text:
            context_text = f"{context_text}\n\n---\n[Ethiopian Labour Proclamation & ILO Conventions Context]:\n{local_formatted}"
        else:
            context_text = local_formatted
        if not chunks:
            chunks = [{"text": r.get("text", ""), "article": r.get("article", "")} for r in local_results]

    # Step 3: Guaranteed legal baseline if empty
    if not context_text:
        context_text = (
            "የኢትዮጵያ አሰሪና ሠራተኛ አዋጅ ቁጥር 1156/2019 (No. 1156/2011 E.C.) እና የዓለም አቀፍ የሥራ ድርጅት (ILO) ስምምነቶች፦\n"
            "- አንቀጽ 61 እና ILO C001/C014፡ መደበኛ የሥራ ሰዓት በቀን 8 ሰዓት፣ በሳምንት 48 ሰዓት፤ 24 ሰዓት የሳምንት ዕረፍት።\n"
            "- አንቀጽ 68፡ የትርፍ ሰዓት ክፍያ ተመኖች፦ የቀን ትርፍ ሰዓት (1.5x)፣ የሌሊት ትርፍ ሰዓት (1.75x)፣ የሳምንት ዕረፍት ቀን (2.0x)፣ የሕዝብ በዓል (2.5x)።\n"
            "- አንቀጽ 88 እና ILO Convention No. 183 (C183)፡ የወሊድ ፈቃድ ድንጋጌ፦ 120 ተከታታይ ቀናት (30 ቀናት ከወሊድ በፊት + 90 ቀናት ከወሊድ በኋላ) ከሙሉ ደመወዝ ክፍያ ጋር፤ የሥራ ዋስትና እና የጡት ማጥቢያ ዕረፍት።\n"
            "- አንቀጽ 87፡ ነፍሰ ጡር ሠራተኛን በሌሊት ሥራ (10:00 PM–6:00 AM / ከምሽቱ 4:00 እስከ ጠዋቱ 12:00) ወይም በትርፍ ሰዓት ማሰራት የተከለከለ ነው።\n"
            "- አንቀጽ 14(1)(f) እና 32(1)(b) እና ILO Convention No. 190 (C190)፡ በሥራ ቦታ የሚፈጸም ጾታዊ/ወሲባዊ ትንኮሳና ጥቃት በጥብቅ የተከለከለ ሲሆን ውል በማቋረጥ የ90 ቀናት ደመወዝ ካሳ እና ስንብት ክፍያ ያስገኛል።\n"
            "- አንቀጽ 92 እና ILO Convention No. 155 (C155)፡ አሰሪው የሠራተኛውን ደህንነትና ጤንነት የመጠበቅ፣ የመከላከያ መሣሪያዎችን (PPE) በነጻ የማቅረብ ግዴታ አለበት።\n"
            "- አንቀጽ 113 እና ILO Conventions No. 87 & No. 98፡ የሠራተኛ ማህበር የማቋቋም፣ አባል የመሆንና የኅብረት ስምምነት (CBA) የመደራደር ነፃነት።\n"
            "- አንቀጽ 87(1) እና ILO Conventions No. 100 & No. 111፡ እኩል ሥራ ለእኩል ክፍያ እና መድልዎ ክልከላ።\n"
            "- አንቀጽ 39 እና 40፡ የሥራ ስንብት ካሳ ክፍያ ድንጋጌዎች።\n"
            "- ወርሃዊ የሰዓት መከፋፈያ፡ 208 ሰዓታት (8 ሰዓት * 26 የሥራ ቀናት)።"
        )
        chunks = [{"text": context_text}]

    # Step 4: Construct system prompt and conversation messages
    system_prompt = LABOR_RIGHTS_GROUNDING_PROMPT.format(
        language=language,
        verified_channels=VERIFIED_SUPPORT_CHANNELS_BLOCK,
        context_text=context_text,
    )

    # Bounded conversation history governed by centralized ENABLE_CONVERSATION_MEMORY & MAX_HISTORY_TURNS
    recent_history = trim_session_history(session_history)
    messages = [
        {"role": "system", "content": system_prompt},
        *recent_history,
        {"role": "user", "content": user_query},
    ]

    # Prioritize configured model (bedrock-amazon-nova-pro-v1-0) for high-quality, non-repetitive Amharic
    raw_candidates = [
        cfg["model_name"],
        "bedrock-amazon-nova-pro-v1-0",
        "bedrock-amazon-nova-lite-v1-0",
        "bedrock-nvidia-nemotron-nano-12b-v2",
    ]
    seen_models: set[str] = set()
    candidate_models = [m for m in raw_candidates if m and not (m in seen_models or seen_models.add(m))]

    def _is_repetitive(text: str) -> bool:
        words = text.split()
        if len(words) >= 12:
            # Check repeated identical consecutive words or 4-word phrases
            for i in range(len(words) - 5):
                if len(set(words[i:i + 6])) <= 2:
                    return True
            ngrams = [" ".join(words[i:i + 5]) for i in range(len(words) - 4)]
            if len(ngrams) > len(set(ngrams)) + 1:
                return True
        return False

    def _trim_incomplete_tail(text: str, finish_reason: str | None) -> str:
        """If generation hit max_tokens mid-word/mid-sentence, trim cleanly to the last complete sentence."""
        if finish_reason != "length":
            return text
        for sep in ("።", ".", "!", "?", "፡፡"):
            idx = text.rfind(sep)
            if idx > 30:
                return text[: idx + len(sep)].strip()
        return text

    answer = None
    async with httpx.AsyncClient(timeout=25.0) as client:
        for m_id in candidate_models:
            try:
                llm_resp = await client.post(
                    f"{cfg['base_url']}/v1/chat/completions",
                    headers=headers,
                    json={
                        "model": m_id,
                        "messages": messages,
                        "temperature": 0.2,
                        "max_tokens": 900,
                    },
                )
                if llm_resp.status_code == 200:
                    choices = llm_resp.json().get("choices", [])
                    if choices and "message" in choices[0]:
                        ans = choices[0]["message"].get("content", "").strip()
                        finish_reason = choices[0].get("finish_reason")
                        if ans and not _is_repetitive(ans):
                            answer = _trim_incomplete_tail(ans, finish_reason)
                            break
                        elif ans:
                            logger.warning(f"Rejected repetitive output from model '{m_id}'")
            except Exception as exc:
                logger.warning(f"CfA LLM completion model '{m_id}' notice: {exc}")
                continue

    # Topic-aware, friendly fallback response if LLM connection times out or outputs degenerate loops
    used_fallback = not bool(answer)
    if not answer:
        lang_lower = language.lower()
        q_low = user_query.lower()
        if "amharic" in lang_lower or lang_lower.startswith("am"):
            if any(k in q_low for k in ("ትርፍ", "ተጨማሪ", "ሰዓት", "overtime", "hours")):
                answer = (
                    "ሰላም ውድ ጓደኛዬ! ጥያቄዎን በደስታ እመልሳለሁ። በኢትዮጵያ የአሰሪና ሠራተኛ አዋጅ ቁጥር 1156/2019 (1156/2011 ዓ.ም) አንቀጽ 61 እና 68 እንዲሁም በILO C1/C14 መሠረት መደበኛ የሥራ ሰዓት በቀን 8 ሰዓት (በሳምንት 48 ሰዓት) ሲሆን የትርፍ ሰዓት ክፍያ የቀን 1.5x፣ የሌሊት (10:00 PM–6:00 AM) 1.75x፣ የሳምንት ዕረፍት ቀን 2.0x እና የሕዝብ በዓል 2.5x ነው። ለተጨማሪ እርዳታ የሠራተኛ ቁጥጥር ቢሮን፣ የሠራተኛ ማህበር ተወካይን ወይም የሕግ ድጋፍ ቢሮን ያነጋግሩ፤ ይህ ትምህርታዊ የሕግ መረጃ እንጂ የፍርድ ቤት ውክልና አይደለም።"
                )
            elif any(k in q_low for k in ("ወሊድ", "እርግዝና", "maternity", "pregnant")):
                answer = (
                    "ሰላም ውድ ጓደኛዬ! ጥያቄዎን በደስታ እመልሳለሁ። በኢትዮጵያ የአሰሪና ሠራተኛ አዋጅ ቁጥር 1156/2019 (1156/2011 ዓ.ም) አንቀጽ 88 እና በILO ስምምነት ቁጥር 183 መሠረት የወሊድ ፈቃድ 120 ተከታታይ ቀናት (30 ቀናት ከወሊድ በፊት + 90 ቀናት ከወሊድ በኋላ) ከሙሉ ደመወዝ ክፍያ ጋር ሲሆን በአንቀጽ 87 መሠረት ነፍሰ ጡር ሠራተኛ በሌሊት (10:00 PM–6:00 AM) እና በትርፍ ሰዓት እንድትሠራ አይፈቀድም። ለተጨማሪ እርዳታ የሠራተኛ ቁጥጥር ቢሮን፣ የሠራተኛ ማህበር ተወካይን ወይም የሕግ ድጋፍ ቢሮን ያነጋግሩ፤ ይህ ትምህርታዊ የሕግ መረጃ እንጂ የፍርድ ቤት ውክልና አይደለም።"
                )
            elif any(k in q_low for k in ("ትንኮሳ", "ጥቃት", "harassment", "violence")):
                answer = (
                    "ሰላም ውድ ጓደኛዬ! ደህንነትዎ ከሁሉም በላይ ቅድሚያ ይሰጠዋል። በኢትዮጵያ የአሰሪና ሠራተኛ አዋጅ ቁጥር 1156/2019 (1156/2011 ዓ.ም) አንቀጽ 14(1)(f) እና 32(1)(b) እንዲሁም በILO ስምምነት ቁጥር 190 መሠረት በሥራ ቦታ የሚፈጸም ጾታዊ ትንኮሳና ጥቃት በጥብቅ የተከለከለ ሲሆን ሠራተኛዋ ውሏን አቋርጣ የ90 ቀናት ደመወዝ ካሳና የስንብት ክፍያ የማግኘት መብት አላት። እባክዎ አስቸኳይ ድጋፍ ለማግኘት የሠራተኛ ቁጥጥር ቢሮን፣ የሠራተኛ ማህበር ተወካይን ወይም የሕግ ድጋፍ ቢሮን ያነጋግሩ፤ ይህ ትምህርታዊ የሕግ መረጃ እንጂ የፍርድ ቤት ውክልና አይደለም።"
                )
            elif any(k in q_low for k in ("ደህንነት", "ppe", "safety", "አደጋ")):
                answer = (
                    "ሰላም ውድ ጓደኛዬ! ጥያቄዎን በደስታ እመልሳለሁ። በኢትዮጵያ የአሰሪና ሠራተኛ አዋጅ ቁጥር 1156/2019 (1156/2011 ዓ.ም) አንቀጽ 92 እና በILO ስምምነት ቁጥር 155 መሠረት አሰሪው የሠራተኛውን ደህንነትና ጤንነት የመጠበቅ እና ተገቢ የመከላከያ መሣሪያዎችን (PPE) በነጻ የማቅረብ ግዴታ አለበት። ለተጨማሪ እርዳታ የሠራተኛ ቁጥጥር ቢሮን፣ የሠራተኛ ማህበር ተወካይን ወይም የሕግ ድጋፍ ቢሮን ያነጋግሩ፤ ይህ ትምህርታዊ የሕግ መረጃ እንጂ የፍርድ ቤት ውክልና አይደለም።"
                )
            else:
                answer = (
                    "ሰላም ውድ ጓደኛዬ! በኢትዮጵያ የአሰሪና ሠራተኛ አዋጅ ቁጥር 1156/2019 (1156/2011 ዓ.ም) እና በILO ስምምነቶች መሠረት መደበኛ የሥራ ሰዓት በቀን 8 ሰዓት (በሳምንት 48 ሰዓት) ሲሆን ትርፍ ሰዓት በ1.5x–2.5x ይከፈላል (አንቀጽ 61፣ 68፤ ILO C1/C14)፣ የወሊድ ፈቃድ 120 ቀናት ሙሉ ደመወዝ ነው (አንቀጽ 88፤ ILO C183)፣ እንዲሁም ነፍሰ ጡር ሠራተኛ በሌሊት ወይም በትርፍ ሰዓት አትሠራም (አንቀጽ 87)። ለተጨማሪ እርዳታ የሠራተኛ ቁጥጥር ቢሮን፣ የሠራተኛ ማህበር ተወካይን ወይም የሕግ ድጋፍ ቢሮን ያነጋግሩ፤ ይህ ትምህርታዊ የሕግ መረጃ እንጂ የፍርድ ቤት ውክልና አይደለም።"
                )
        elif "oromo" in lang_lower or lang_lower.startswith("om"):
            answer = (
                "Nagaa hiriyaa koo kabajamtuu! Akka Labsii Hojjataa fi Hojjechiisaa Itoophiyaa Lakkoofsa 1156/2019 (1156/2011 A.L.I) fi Sadarkaa ILOtti: sa'aatiin hojii idilee guyyaatti sa'aatii 8 fi torbanitti 48 yoo ta'u kaffaltiin dabalataa 1.5x–2.5x dha (Keewwata 61, 68; ILO C1/C14); hayyamni dahumsaa guyyoota 120 (30 dura + 90 booda) kaffaltii guutuu qaba (Keewwata 88; ILO C183), dubartiin ulfaa halkan (10:00 PM–6:00 AM) ykn sa'aatii dabalataa hin hojjettu (Keewwata 87), akkasumas miidhaa fi dhiibbaan korniyaa dhowwamaa fi beenyaa guyyoota 90 qaba (Keewwata 14(1)(f), 32(1)(b); ILO C190). Gargaarsa dabalataaf to'ataa hojii, bakka bu'aa waldaa hojjettootaa ykn biiroo gargaarsa seeraa quunnamaa; kun odeeffannoo seeraa barumsaa malee bakka bu'ummaa mana murtii miti."
            )
        elif "tigrinya" in lang_lower or lang_lower.startswith("ti"):
            answer = (
                "ሰላም ክብርቲ ሓውተይ/ሓወይ! ብመሰረት ኣዋጅ ኣስራሕን ሰራሕተኛን ኢትዮጵያ ቁጽሪ 1156/2019 (1156/2011 ዓ.ም) እና ውዕላት ILO፡ ስሩዕ ሰዓት ስራሕ ኣብ መዓልቲ 8 ሰዓት (ኣብ ሰሙን 48 ሰዓት) ክኸውን ከሎ ተወሳኺ ክፍሊት 1.5x–2.5x እዩ (ዓንቀጽ 61፣ 68፤ ILO C1/C14)፤ ፍቓድ ሕርሲ 120 ተኸታተልቲ መዓልታት (30 ቅድሚ + 90 ድሕሪ ሕርሲ) ምስ ምሉእ መሃያ እዩ (ዓንቀጽ 88፤ ILO C183)፣ ጥንስቲ ሰራሕተኛ ብለይቲ (10:00 PM–6:00 AM) ወይ ተወሳኺ ሰዓት ምስራሕ ክልኩል እዩ (ዓንቀጽ 87)፣ ከምኡውን ካብ ወሲባዊ ምግሃስን ዓመጽን ሓለዋን ናይ 90 መዓልቲ ካሕሳን ኣለዋ (ዓንቀጽ 14(1)(f)፣ 32(1)(b)፤ ILO C190)። ንተወሳኺ ሓገዝ ናብ ተቆጻጻሪ ስራሕ፣ ወኪል ማሕበር ሰራሕተኛታት ወይ ቤት ጽሕፈት ሓገዝ ሕጊ ተወከሱ፤ እዚ ትምህርታዊ ሓበሬታ ሕጊ እምበር ወከልና ቤት ፍርዲ ኣይኮነን።"
            )
        else:
            answer = (
                "Hello dear friend, I am happy to help! Under Ethiopian Labour Proclamation No. 1156/2019 (No. 1156/2011 E.C.) and ILO Standards, normal work is 8 hrs/day and 48 hrs/week with 1.5x–2.5x overtime (Articles 61, 68; ILO C1/C14); maternity leave is 120 consecutive days with full pay—30 days prenatal and 90 days postnatal (Article 88; ILO C183)—while pregnant workers are protected from night work (10:00 PM–6:00 AM) and overtime (Article 87); workplace sexual harassment or violence entitles a worker to unilateral termination with 90 days' pay plus severance (Articles 14(1)(f), 32(1)(b); ILO C190), and free PPE is mandatory (Article 92; ILO C155). For case-specific help, contact a labor inspector, trade union representative, or legal aid office; this is educational legal information, not formal court representation."
            )

    # Step 5: Build dynamic source badges and citations from the actual retrieved chunks & relevant answer
    all_chunks = []
    if chunks:
        all_chunks.extend(chunks)
    if 'local_results' in locals() and local_results:
        all_chunks.extend(local_results)

    dynamic_sources, dynamic_citation = extract_dynamic_sources(
        all_chunks,
        user_query=user_query,
        answer_text="" if used_fallback else answer,
    )

    return {
        "query": user_query,
        "answer": answer,
        "sources_used": len(all_chunks),
        "sources": dynamic_sources,
        "citation": dynamic_citation,
        "language": language,
    }
