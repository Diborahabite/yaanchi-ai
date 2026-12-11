"""
app/core/rag_engine.py
Deterministic local legal lookup engine for Ethiopian Labour Proclamation No. 1156/2019.
Uses SimpleVectorStore with doc_type == 'official_law' filtering and chunk deduplication.
"""

import json
from pathlib import Path

from app.config import normalize_language
from app.core.safeguarding import build_crisis_triage_response, detect_high_risk_crisis
from app.core.security import filter_unverified_phone_numbers
from app.services.vector_store import SimpleVectorStore

DATA_FILE = Path(__file__).parent.parent / "data" / "proclamation_1156_2019.json"
ILO_FILE = Path(__file__).parent.parent / "data" / "ilo_conventions.json"

DISCLAIMER = (
    "This information is provided for educational purposes only and is based on "
    "Ethiopian Labour Proclamation No. 1156/2019 (No. 1156/2011 E.C.) and International Labour Organization (ILO) Conventions. "
    "It does not constitute formal legal representation."
)

AMHARIC_NO_AI_HEADER = (
    "ሰላም ውድ ጓደኛዬ! በአሰሪና ሠራተኛ አዋጅ ቁጥር 1156/2019 (1156/2011 ዓ.ም) መሠረት የሕግ አንቀጽ መረጃ፦ "
    "(የAI ረዳቱ ስላልተገኘ ተዛማጅ የሕግ አንቀጽ ከታች በእንግሊዝኛ ቀርቧል)"
)
AMHARIC_NO_AI_FOOTER = (
    "አይዞዎት—ለተጨማሪ እርዳታ የሠራተኛ ቁጥጥር ቢሮን፣ የሠራተኛ ማህበር ተወካይን ወይም የሕግ ድጋፍ ቢሮን ያነጋግሩ፤ "
    "ይህ ትምህርታዊ የሕግ መረጃ እንጂ የፍርድ ቤት ውክልና አይደለም።"
)


class RAGEngine:
    """
    Retrieval-Augmented Generation / deterministic lookup engine for labour-law Q&A.
    Indexes official proclamation articles ('official_law') and ILO standards ('convention').
    """

    def __init__(self, vector_db_path: str = "./chroma_db") -> None:
        self._vector_db_path = vector_db_path
        self._store = SimpleVectorStore()
        self._loaded = False

    def load(self) -> None:
        """Load documents and build the search index with metadata and deduplication."""
        if self._loaded:
            return

        articles = self._read_articles()
        conventions = self._read_ilo_conventions()

        docs: list[dict] = []
        seen_texts: set[str] = set()

        for art in articles:
            raw = (art.get("text") or "").strip()
            norm = " ".join(raw.lower().split())
            if not raw or norm in seen_texts:
                continue
            seen_texts.add(norm)
            docs.append({
                "id": art["id"],
                "doc_type": art.get("doc_type", "official_law"),
                "source": art.get("source", "Ethiopian Labour Proclamation No. 1156/2019"),
                "article": art["article"],
                "title": art.get("title", ""),
                "text": f"{art['article']}: {art.get('title', '')} ({art.get('amharic_title', '')}). {raw}",
                "raw_text": raw,
            })

        for conv in conventions:
            raw = f"{conv.get('text', '')} {conv.get('amharic_text', '')}".strip()
            norm = " ".join(raw.lower().split())
            if not raw or norm in seen_texts:
                continue
            seen_texts.add(norm)
            docs.append({
                "id": conv["id"],
                "doc_type": conv.get("doc_type", "convention"),
                "source": conv.get("source", conv.get("convention", "ILO Convention")),
                "article": conv["convention"],
                "title": conv.get("title", ""),
                "text": (
                    f"{conv['convention']}: {conv.get('title', '')} ({conv.get('amharic_title', '')}). "
                    f"{conv.get('proclamation_reference', '')}. {raw}"
                ),
                "raw_text": raw,
            })

        self._store.add_documents(docs)
        self._loaded = True

    def add_chunk(self, doc: dict) -> None:
        """Allow testing or dynamic indexing of tagged chunks."""
        if not self._loaded:
            self.load()
        self._store.add_documents([doc])

    def _read_ilo_conventions(self) -> list[dict]:
        """Read ILO Conventions from JSON knowledge base with fallback."""
        try:
            if ILO_FILE.exists():
                with open(ILO_FILE, encoding="utf-8") as fh:
                    data = json.load(fh)
                return data.get("conventions", [])
        except Exception:
            pass
        # TODO: Requires lawyer sign-off
        return [
            {
                "id": "ilo_c183",
                "doc_type": "convention",
                "source": "ILO Convention No. 183 (C183)",
                "convention": "ILO Convention No. 183 (C183)",
                "title": "Maternity Protection",
                "amharic_title": "የወሊድ ጥበቃ ስምምነት 183",
                "proclamation_reference": "Proclamation 1156/2019 Article 88",
                "text": "ILO C183 mandates at least 14 weeks maternity leave, non-discrimination, job protection, and daily breastfeeding breaks.",
                "amharic_text": "የዓለም አቀፍ የሥራ ድርጅት የወሊድ ጥበቃ ስምምነት 183 እና የአዋጅ ቁጥር 1156/2019 አንቀጽ 88 (120 ተከታታይ ቀናት የወሊድ ፈቃድ)::",
            },
            {
                "id": "ilo_c190",
                "doc_type": "convention",
                "source": "ILO Convention No. 190 (C190)",
                "convention": "ILO Convention No. 190 (C190)",
                "title": "Violence and Harassment",
                "amharic_title": "የሥራ ቦታ ጥቃትና ወሲባዊ ትንኮሳ ስምምነት 190",
                "proclamation_reference": "Proclamation 1156/2019 Article 14(1)(h), Article 32(1)(b), Article 41(2)",
                "text": "ILO C190 protects all workers from gender-based violence and sexual harassment. Proclamation 1156/2019 Art. 14(1)(h) prohibits employer sexual harassment; resigning specifically due to employer or manager harassment entitles the worker under Art. 32(1)(b) and Art. 41(2) to 90 days' pay plus severance.",
                "amharic_text": "የዓለም አቀፍ የሥራ ድርጅት ስምምነት 190 እና የአዋጅ ቁጥር 1156/2019 አንቀጽ 14(1)(ሸ)፣ 32(1)(ለ) እና 41(2)::",
            },
        ]

    def _read_articles(self) -> list[dict]:
        """Read articles from the JSON knowledge base, with a hard-coded fallback."""
        try:
            with open(DATA_FILE, encoding="utf-8") as fh:
                data = json.load(fh)
            return data.get("articles", [])
        except (FileNotFoundError, json.JSONDecodeError):
            # TODO: Requires lawyer sign-off
            return [
                {
                    "id": "art_61",
                    "doc_type": "official_law",
                    "source": "Ethiopian Labour Proclamation No. 1156/2019",
                    "article": "Article 61",
                    "title": "Normal Working Hours",
                    "text": "The normal working hours shall not exceed 8 hours per day or 48 hours per week.",
                },
                {
                    "id": "art_67_2",
                    "doc_type": "official_law",
                    "source": "Ethiopian Labour Proclamation No. 1156/2019",
                    "article": "Article 67(2)",
                    "title": "Maximum Overtime Limits",
                    "text": "Overtime work shall not exceed 4 hours per day or 12 hours per week under Article 67(2).",
                },
                {
                    "id": "art_68",
                    "doc_type": "official_law",
                    "source": "Ethiopian Labour Proclamation No. 1156/2019",
                    "article": "Article 68",
                    "title": "Overtime Pay Rate",
                    "text": "Daytime overtime is 1.5x, nighttime 1.75x, rest day 2.0x, and public holiday 2.5x the normal hourly rate.",
                },
            ]

    def search(
        self,
        query: str,
        top_k: int = 3,
        doc_type: str | tuple[str, ...] | None = "official_law",
    ) -> list[dict]:
        """
        Retrieve up to *top_k* deduplicated articles matching *query*.
        Filters to doc_type == 'official_law' by default.
        """
        if not self._loaded:
            self.load()

        raw_results = self._store.search(query, top_k=top_k, doc_type=doc_type)
        return [
            {
                "article": r["article"],
                "text": r["raw_text"],
                "relevance_score": r["relevance_score"],
                "doc_type": r.get("doc_type", "official_law"),
                "source": r.get("source", "Ethiopian Labour Proclamation No. 1156/2019"),
            }
            for r in raw_results
        ]

    def answer(self, question: str, top_k: int = 3, language: str = "en") -> dict:
        """
        Generate a structured statutory answer for *question* (Step 4 / No-AI Law Lookup).
        Runs pre-RAG crisis triage first and applies the verified phone-number filter.
        """
        norm_lang = normalize_language(language, strict=False)

        crisis_cat = detect_high_risk_crisis(question)
        if crisis_cat:
            triage = build_crisis_triage_response(
                query=question,
                language=norm_lang,
                category=crisis_cat,
            )
            return {
                "answer": filter_unverified_phone_numbers(triage["answer"]),
                "sources": [],
                "legal_references": [],
                "disclaimer": DISCLAIMER,
                "session_purged": False,
                "used_fallback": False,
                "is_crisis_triage": True,
            }

        search_query = question
        try:
            from rag_service import build_english_search_query
            search_query = build_english_search_query(question)
        except Exception:
            pass

        sources = self.search(search_query, top_k=top_k, doc_type="official_law")
        is_non_english = norm_lang != "en"

        if not sources:
            english_missing = (
                "I could not find a specific article in the local statutory database matching your question. "
                "Please speak with a labor inspector, trade union representative, or legal aid office."
            )
            if is_non_english:
                answer_text = (
                    f"{AMHARIC_NO_AI_HEADER}\n\n"
                    f"ይቅርታ፣ ለጥያቄዎ ተዛማጅ የሆነ የሕግ አንቀጽ በቀጥታ አልተገኘም። ({english_missing})\n\n"
                    f"{AMHARIC_NO_AI_FOOTER}"
                )
            else:
                answer_text = english_missing
            return {
                "answer": filter_unverified_phone_numbers(answer_text),
                "sources": [],
                "legal_references": ["Ethiopian Labour Proclamation No. 1156/2019 (No. 1156/2011 E.C.)"],
                "disclaimer": DISCLAIMER,
                "session_purged": False,
                "used_fallback": True,
                "is_crisis_triage": False,
            }

        top = sources[0]
        english_body = (
            f"Based on {top['article']} of Ethiopian Labour Proclamation No. 1156/2019 (No. 1156/2011 E.C.): "
            f"{top['text']}"
        )
        if len(sources) > 1:
            english_body += f" ({sources[1]['article']}: {sources[1]['text']})"

        if is_non_english:
            answer_text = f"{AMHARIC_NO_AI_HEADER}\n\n{english_body}\n\n{AMHARIC_NO_AI_FOOTER}"
        else:
            answer_text = english_body

        legal_references = [
            f"Ethiopian Labour Proclamation No. 1156/2019 (No. 1156/2011 E.C.), {src['article']}"
            for src in sources
        ]

        return {
            "answer": filter_unverified_phone_numbers(answer_text),
            "sources": sources,
            "legal_references": legal_references,
            "disclaimer": DISCLAIMER,
            "session_purged": False,
            "used_fallback": True,
            "is_crisis_triage": False,
        }

    @property
    def document_count(self) -> int:
        return self._store.document_count
