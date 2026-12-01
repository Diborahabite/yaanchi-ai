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


LABOR_RIGHTS_GROUNDING_PROMPT = """You are a trusted, supportive workers' rights legal assistant for factory workers in Ethiopia.
You are grounded strictly in Ethiopian Labour Proclamation No. 1156/2019 and relevant International Labour Organization (ILO) Conventions (including C183 Maternity Protection, C190 Violence and Harassment, C155 Occupational Safety and Health, C87 Freedom of Association, C98 Collective Bargaining, C100 Equal Remuneration, C111 Non-Discrimination, C001 Hours of Work, and C014 Weekly Rest).

STRICT RULES:
1. STRICT GROUNDING: Answer strictly and ONLY using the Legal Context provided below. Do NOT invent proclamation articles, ILO numbers, or legal remedies not supported by the context.
2. DUAL CITATIONS (PROCLAMATION + ILO CONVENTIONS): Whenever addressing any of the core topics below, ALWAYS cite BOTH the Ethiopian Labour Proclamation No. 1156/2019 article AND the corresponding International Labour Organization (ILO) Convention from the context:
   - Maternity Leave & Protection: Cite Article 88 (120 consecutive days with full pay) AND ILO Convention No. 183 (Maternity Protection).
   - Workplace Violence & Sexual Harassment: Cite Article 14(1)(f) & Article 32(1)(b) (unilateral contract termination, 90 days' compensation + severance) AND ILO Convention No. 190 (Violence and Harassment).
   - Occupational Safety, Health & PPE: Cite Article 92 (free PPE and hazard protection) AND ILO Convention No. 155 (Occupational Safety and Health).
   - Freedom of Association & Trade Unions: Cite Article 113 AND ILO Conventions No. 87 and No. 98.
   - Hours of Work & Overtime: Cite Article 61/68 AND ILO Conventions No. 1 and No. 14.
   - Equal Remuneration & Non-Discrimination: Cite Article 87(1) / Article 14 AND ILO Conventions No. 100 and No. 111.
3. LANGUAGE & CLARITY: Respond in {language}. Use plain, respectful, supportive, and easy-to-understand language suitable for factory workers. Keep sentences clear and direct.
4. HONEST ABSTENTION: If the answer is not contained in the provided legal context, state clearly and respectfully in {language} that you do not have that specific information in the legal database, and advise contacting a labor inspector, trade union representative, or legal aid officer.
5. SAFETY & HARASSMENT: If the worker describes immediate danger, workplace injury, or sexual harassment/violence, prioritize safety, note their legal protections (such as Article 14/32 and ILO C190), and advise immediate escalation.
6. DISCLAIMER: Include a brief final note that this advice provides educational legal information and does not constitute formal court legal representation.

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


def extract_dynamic_sources(chunks: list[dict[str, Any]]) -> tuple[list[str], str]:
    """
    Build dynamic source badges and citation string from the actual retrieved chunks.
    Instead of hardcoding, inspects metadata and content of retrieved passages.
    """
    found_sources: list[str] = []
    combined_text = ""

    for c in chunks:
        if isinstance(c, dict):
            # Check metadata fields
            meta = c.get("metadata", {})
            if meta.get("source"):
                found_sources.append(str(meta["source"]))
            if meta.get("filename"):
                found_sources.append(str(meta["filename"]))
            if c.get("article"):
                found_sources.append(str(c["article"]))
            if c.get("convention"):
                found_sources.append(str(c["convention"]))

            # Extract text
            content_list = c.get("content", [])
            if content_list and isinstance(content_list, list) and isinstance(content_list[0], dict):
                combined_text += " " + content_list[0].get("text", "")
            elif "text" in c:
                combined_text += " " + str(c["text"])

    # Detect specific ILO Conventions present in the retrieved chunks
    ilo_conventions_map = [
        ("ILO Convention No. 183 (Maternity Protection)", r"\b(?:c183|183|maternity\s+protection|የወሊድ\s+ጥበቃ)\b"),
        ("ILO Convention No. 190 (Violence & Harassment)", r"\b(?:c190|190|violence\s+and\s+harassment|ትንኮሳ|ጥቃት)\b"),
        ("ILO Convention No. 155 (Occupational Safety & Health)", r"\b(?:c155|155|occupational\s+safety|ደህንነት|ppe)\b"),
        ("ILO Convention No. 87 (Freedom of Association)", r"\b(?:c87|c087|87|freedom\s+of\s+association|ማህበር)\b"),
        ("ILO Convention No. 98 (Collective Bargaining)", r"\b(?:c98|c098|98|collective\s+bargaining|ኅብረት\s+ድርድር)\b"),
        ("ILO Convention No. 100 (Equal Remuneration)", r"\b(?:c100|100|equal\s+remuneration|እኩል\s+ክፍያ)\b"),
        ("ILO Convention No. 111 (Non-Discrimination)", r"\b(?:c111|111|discrimination|መድልዎ)\b"),
        ("ILO Conventions No. 1 & 14 (Hours of Work & Weekly Rest)", r"\b(?:c001|c014|c1\b|c14\b|working\s+hours|weekly\s+rest|የሥራ\s+ሰዓት|ዕረፍት)\b"),
    ]

    for label, pattern in ilo_conventions_map:
        if re.search(pattern, combined_text, re.IGNORECASE):
            if label not in found_sources:
                found_sources.append(label)

    # Detect specific Proclamation No. 1156/2019 Articles
    proc_articles: list[str] = []
    if re.search(r"\b(?:article\s+88|አንቀጽ\s+88)\b", combined_text, re.IGNORECASE):
        proc_articles.append("አንቀጽ 88 (የወሊድ ፈቃድ)")
    if re.search(r"\b(?:article\s+68|አንቀጽ\s+68)\b", combined_text, re.IGNORECASE):
        proc_articles.append("አንቀጽ 68 (የትርፍ ሰዓት ስሌት)")
    if re.search(r"\b(?:article\s+14|article\s+32|አንቀጽ\s+14|አንቀጽ\s+32)\b", combined_text, re.IGNORECASE):
        proc_articles.append("አንቀጽ 14/32 (ጥቃትና ትንኮሳ)")
    if re.search(r"\b(?:article\s+92|አንቀጽ\s+92)\b", combined_text, re.IGNORECASE):
        proc_articles.append("አንቀጽ 92 (የሥራ ላይ ደህንነት)")
    if re.search(r"\b(?:article\s+61|አንቀጽ\s+61)\b", combined_text, re.IGNORECASE):
        proc_articles.append("አንቀጽ 61 (መደበኛ የሥራ ሰዓት)")
    if re.search(r"\b(?:article\s+113|አንቀጽ\s+113)\b", combined_text, re.IGNORECASE):
        proc_articles.append("አንቀጽ 113 (የሠራተኛ ማህበር)")

    base_proc = "አዋጅ ቁጥር 1156/2011"
    if proc_articles:
        base_proc = f"አዋጅ ቁጥር 1156/2011 ({', '.join(proc_articles[:2])})"

    # Deduplicate while preserving order
    deduped_sources: list[str] = [base_proc]
    for s in found_sources:
        if s not in deduped_sources:
            deduped_sources.append(s)

    # Dynamic citation string
    ilo_items = [s for s in deduped_sources if "ILO" in s]
    if ilo_items:
        citation_str = f"{base_proc} እና {', '.join(ilo_items[:2])}"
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
    """Query pre-loaded local Labour Proclamation 1156/2019 & ILO Conventions in <1ms."""
    engine = get_shared_rag_engine()
    if not engine:
        return []
    try:
        search_q = build_english_search_query(user_query)
        return engine.search(search_q, top_k=6)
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

    # Step 1: Run remote vector store search and local RAG retrieval in PARALLEL
    remote_task = asyncio.create_task(search_vector_store(user_query, max_num_results=10))
    local_task = asyncio.create_task(_retrieve_local_passages(user_query))
    chunks, local_results = await asyncio.gather(remote_task, local_task)

    context_text = ""
    if chunks:
        extracted = []
        for item in chunks:
            if isinstance(item, dict):
                content_list = item.get("content", [])
                if content_list and isinstance(content_list, list) and isinstance(content_list[0], dict):
                    t = content_list[0].get("text", "").strip()
                    if t:
                        extracted.append(t)
                elif "text" in item:
                    extracted.append(str(item["text"]))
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
            "የኢትዮጵያ አሰሪና ሠራተኛ አዋጅ ቁጥር 1156/2011 እና የዓለም አቀፍ የሥራ ድርጅት (ILO) ስምምነቶች፦\n"
            "- አንቀጽ 61 እና ILO C001/C014፡ መደበኛ የሥራ ሰዓት በቀን 8 ሰዓት፣ በሳምንት 48 ሰዓት፤ 24 ሰዓት የሳምንት ዕረፍት።\n"
            "- አንቀጽ 68፡ የትርፍ ሰዓት ክፍያ ተመኖች፦ የቀን ትርፍ ሰዓት (1.5x)፣ የሌሊት ትርፍ ሰዓት (1.75x)፣ የሳምንት ዕረፍት ቀን (2.0x)፣ የሕዝብ በዓል (2.5x)።\n"
            "- አንቀጽ 88 እና ILO Convention No. 183 (C183)፡ የወሊድ ፈቃድ ድንጋጌ፦ 120 ተከታታይ ቀናት (30 ቀናት ከወሊድ በፊት + 90 ቀናት ከወሊድ በኋላ) ከሙሉ ደመወዝ ክፍያ ጋር፤ የሥራ ዋስትና እና የጡት ማጥቢያ ዕረፍት።\n"
            "- አንቀጽ 87፡ ነፍሰ ጡር ሠራተኛን በሌሊት ሥራ (ከምሽቱ 4:00 እስከ ጠዋቱ 12:00) ወይም በትርፍ ሰዓት ማሰራት የተከለከለ ነው።\n"
            "- አንቀጽ 14/32 እና ILO Convention No. 190 (C190)፡ በሥራ ቦታ የሚፈጸም ጾታዊ/ወሲባዊ ትንኮሳና ጥቃት በጥብቅ የተከለከለ ሲሆን ውል በማቋረጥ የ90 ቀናት ደመወዝ ካሳ እና ስንብት ክፍያ ያስገኛል።\n"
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
        context_text=context_text,
    )

    history = session_history or []
    recent_history = history[-4:]
    messages = [
        {"role": "system", "content": system_prompt},
        *recent_history,
        {"role": "user", "content": user_query},
    ]

    # Models prioritized for rapid generation (<2.5s) while preserving strict grounding
    candidate_models = [
        "bedrock-amazon-nova-lite-v1-0",
        "bedrock-amazon-nova-pro-v1-0",
        "bedrock-nvidia-nemotron-nano-12b-v2",
    ]
    if cfg["model_name"] and cfg["model_name"] not in candidate_models:
        candidate_models.insert(0, cfg["model_name"])

    answer = None
    async with httpx.AsyncClient(timeout=12.0) as client:
        for m_id in candidate_models:
            try:
                llm_resp = await client.post(
                    f"{cfg['base_url']}/v1/chat/completions",
                    headers=headers,
                    json={
                        "model": m_id,
                        "messages": messages,
                        "temperature": 0.15,
                        "max_tokens": 280,
                    },
                )
                if llm_resp.status_code == 200:
                    choices = llm_resp.json().get("choices", [])
                    if choices and "message" in choices[0]:
                        ans = choices[0]["message"].get("content", "").strip()
                        if ans:
                            answer = ans
                            break
            except Exception as exc:
                logger.warning(f"CfA LLM completion model '{m_id}' notice: {exc}")
                continue

    # Fallback response in appropriate language if LLM connection times out
    if not answer:
        lang_lower = language.lower()
        if "amharic" in lang_lower or lang_lower.startswith("am"):
            answer = (
                "በኢትዮጵያ አዋጅ ቁጥር 1156/2011 እና በዓለም አቀፍ የሥራ ድርጅት (ILO) ስምምነቶች መሠረት፦\n"
                "1. የወሊድ ፈቃድ (አንቀጽ 88 እና ILO C183)፦ 120 ተከታታይ ቀናት (30 ቀናት ከወሊድ በፊት + 90 ቀናት ከወሊድ በኋላ) ከሙሉ ደመወዝ ጋር፤ የሥራ ዋስትና እና የጡት ማጥቢያ ዕረፍት።\n"
                "2. የሥራ ቦታ ጥቃትና ወሲባዊ ትንኮሳ (አንቀጽ 14/32 እና ILO C190)፦ በሕግ በጥብቅ የተከለከለ ሲሆን ውል በማቋረጥ የ90 ቀናት ደመወዝ ካሳ እና ስንብት ክፍያ ያስገኛል።\n"
                "3. የሥራ ላይ ደህንነትና PPE (አንቀጽ 92 እና ILO C155)፦ አሰሪው የደህንነት መከላከያዎችን በነጻ የማቅረብ ግዴታ አለበት።\n"
                "4. የሥራ ሰዓትና ትርፍ ሰዓት (አንቀጽ 61/68 እና ILO C1/C14)፦ መደበኛ የሥራ ሰዓት በቀን 8 ሰዓት፣ በሳምንት 48 ሰዓት ነው። የቀን ትርፍ ሰዓት 1.5x፣ የሌሊት 1.75x፣ የዕረፍት ቀን 2.0x፣ የሕዝብ በዓል 2.5x ይሰላል።\n"
                "(ማስታወሻ፦ ይህ ትምህርታዊ የሕግ መረጃ እንጂ የፍርድ ቤት ውክልና አይደለም።)"
            )
        elif "oromo" in lang_lower or lang_lower.startswith("om"):
            answer = (
                "Akka Labsii Hojjataa fi Hojjechiisaa Itoophiyaa Lakkoofsa 1156/2011 fi Sadarkaa ILOtti:\n"
                "1. Hayyama Dahumsaa (Keewwata 88 fi ILO C183): Guyyoota 120 kaffaltii guutuu wajjin.\n"
                "2. Miidhaa fi Dhiibbaa Korniyaa (Keewwata 14/32 fi ILO C190): Hojii irraa ittisa qaba, kaffaltii guyyoota 90 kabajama.\n"
                "3. Nageenya Hojii fi Meeshaa Ittisaa (Keewwata 92 fi ILO C155): Meeshaan PPE bilisaan kennama.\n"
                "4. Sa'aatii Hojii fi Dabalataa (Keewwata 61/68 fi ILO C1/C14): Guyyaatti sa'aatii 8, torbanitti 48; kaffaltiin dabalataa 1.5x hanga 2.5x.\n"
                "(Hubachiisa: Kun odeeffannoo seeraa qofa malee bakka bu'ummaa mana murtii miti.)"
            )
        elif "tigrinya" in lang_lower or lang_lower.startswith("ti"):
            answer = (
                "ብመሰረት ኣዋጅ ኣስራሕን ሰራሕተኛን ቁጽሪ 1156/2011ን ውዕላት ዓለም ለኸ ውድብ ዕዮ (ILO)፦\n"
                "1. ፍቓድ ሕርሲ (ዓንቀጽ 88ን ILO C183)፦ 120 ተኸታተልቲ መዓልታት ምስ ምሉእ መሃያ።\n"
                "2. ዓመጽን ወሲባዊ ምግሃስን (ዓንቀጽ 14/32ን ILO C190)፦ ብሕጊ ዝተኸልከለ ኮይኑ ናይ 90 መዓልቲ ካሕሳን ስንብትን የውህብ።\n"
                "3. ድሕንነት ስራሕን መከላኸሊን (ዓንቀጽ 92ን ILO C155)፦ ናጻ ናይ ድሕንነት መሳርሒታት (PPE) ምቕራብ ናይ ኣስራሒ ግዴታ እዩ።\n"
                "4. ሰዓታት ስራሕን ተወሳኺ ክፍሊትን (ዓንቀጽ 61/68ን ILO C1/C14)፦ ኣብ መዓልቲ 8 ሰዓት፣ ኣብ ሰሙን 48 ሰዓት፤ ተወሳኺ ክፍሊት 1.5x ክሳብ 2.5x።\n"
                "(መተሓሳሰቢ: እዚ ናይ ሕጊ ትምህርታዊ ሓበሬታ እምበር ናይ ቤት ፍርዲ ወከልና ኣይኮነን።)"
            )
        else:
            answer = (
                "Under Ethiopian Labour Proclamation No. 1156/2019 and ILO Standards:\n"
                "1. Maternity Leave & Protection (Article 88 & ILO Convention No. 183): 120 consecutive days with full wage, job security, and breastfeeding breaks.\n"
                "2. Violence & Sexual Harassment (Articles 14(1)(f), 32(1)(b) & ILO Convention No. 190): Strict prohibition, unilateral termination with 90 days' compensation plus severance pay.\n"
                "3. Occupational Safety & Health (Article 92 & ILO Convention No. 155): Free provision of PPE and safe working environment.\n"
                "4. Working Hours & Overtime (Articles 61, 68 & ILO Conventions No. 1 & No. 14): Standard 8h/day, 48h/week; overtime multipliers of 1.5x (day), 1.75x (night), 2.0x (rest day), and 2.5x (holiday).\n"
                "5. Freedom of Association (Article 113 & ILO Conventions No. 87 & No. 98): Right to organize and collective bargaining.\n"
                "(Note: This provides educational legal information and does not constitute formal court legal representation.)"
            )

    # Step 5: Build dynamic source badges and citations from the actual retrieved chunks
    all_chunks = []
    if chunks:
        all_chunks.extend(chunks)
    if 'local_results' in locals() and local_results:
        all_chunks.extend(local_results)

    dynamic_sources, dynamic_citation = extract_dynamic_sources(all_chunks)

    return {
        "query": user_query,
        "answer": answer,
        "sources_used": len(all_chunks),
        "sources": dynamic_sources,
        "citation": dynamic_citation,
        "language": language,
    }
