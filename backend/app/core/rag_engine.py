"""
app/core/rag_engine.py
Retrieval-Augmented Generation engine for Ethiopian Labour Law Q&A.
Uses the SimpleVectorStore for retrieval and builds structured answers
from the proclamation_1156_2019.json knowledge base.
"""

import json
import os
from pathlib import Path

from app.services.vector_store import SimpleVectorStore

# Path to legal knowledge bases (relative to project root)
DATA_FILE = Path(__file__).parent.parent / "data" / "proclamation_1156_2019.json"
ILO_FILE = Path(__file__).parent.parent / "data" / "ilo_conventions.json"

DISCLAIMER = (
    "This information is provided for educational purposes only and is based on "
    "Ethiopian Labour Proclamation No. 1156/2019 and International Labour Organization (ILO) Conventions. "
    "It does not constitute formal legal representation."
)


class RAGEngine:
    """
    Retrieval-Augmented Generation engine for labour-law Q&A.

    On startup:
    1. Loads article documents from Ethiopian Labour Proclamation 1156/2019.
    2. Loads International Labour Organization (ILO) Conventions.
    3. Indexes both in SimpleVectorStore using TF-IDF.

    On query:
    1. Retrieves the top-k most relevant articles and ILO standards.
    2. Synthesises a structured answer with dual legal citations.
    """

    def __init__(self, vector_db_path: str = "./chroma_db") -> None:
        # vector_db_path kept for interface compatibility; not used by SimpleVectorStore
        self._vector_db_path = vector_db_path
        self._store = SimpleVectorStore()
        self._loaded = False

    # ------------------------------------------------------------------
    # Initialisation
    # ------------------------------------------------------------------

    def load(self) -> None:
        """Load documents and build the search index."""
        if self._loaded:
            return

        articles = self._read_articles()
        conventions = self._read_ilo_conventions()

        docs = [
            {
                "id": art["id"],
                "article": art["article"],
                "title": art.get("title", ""),
                "text": f"{art['article']}: {art.get('title', '')} ({art.get('amharic_title', '')}). {art['text']}",
                "raw_text": art["text"],
            }
            for art in articles
        ]

        for conv in conventions:
            docs.append({
                "id": conv["id"],
                "article": conv["convention"],
                "title": conv.get("title", ""),
                "text": f"{conv['convention']}: {conv.get('title', '')} ({conv.get('amharic_title', '')}). {conv.get('proclamation_reference', '')}. {conv['text']} {conv.get('amharic_text', '')}",
                "raw_text": f"{conv['text']} {conv.get('amharic_text', '')}",
            })

        self._store.add_documents(docs)
        self._loaded = True

    def _read_ilo_conventions(self) -> list[dict]:
        """Read ILO Conventions from JSON knowledge base with fallback."""
        try:
            if ILO_FILE.exists():
                with open(ILO_FILE, encoding="utf-8") as fh:
                    data = json.load(fh)
                return data.get("conventions", [])
        except Exception:
            pass
        return [
            {
                "id": "ilo_c183",
                "convention": "ILO Convention No. 183 (C183)",
                "title": "Maternity Protection",
                "amharic_title": "የወሊድ ጥበቃ ስምምነት 183",
                "proclamation_reference": "Proclamation 1156/2019 Article 88",
                "text": "ILO C183 mandates at least 14 weeks maternity leave, non-discrimination, job protection, and daily breastfeeding breaks.",
                "amharic_text": "የዓለም አቀፍ የሥራ ድርጅት የወሊድ ጥበቃ ስምምነት 183 እና የአዋጅ ቁጥር 1156/2011 አንቀጽ 88 (120 ተከታታይ ቀናት የወሊድ ፈቃድ)::",
            },
            {
                "id": "ilo_c190",
                "convention": "ILO Convention No. 190 (C190)",
                "title": "Violence and Harassment",
                "amharic_title": "የሥራ ቦታ ጥቃትና ወሲባዊ ትንኮሳ ስምምነት 190",
                "proclamation_reference": "Proclamation 1156/2019 Article 14(1)(f) and Article 32(1)(b)",
                "text": "ILO C190 protects all workers from gender-based violence and sexual harassment. Proclamation 1156/2019 grants unilateral contract termination, 90 days' compensation, and severance.",
                "amharic_text": "የዓለም አቀፍ የሥራ ድርጅት ስምምነት 190 እና የአዋጅ ቁጥር 1156/2011 አንቀጽ 14/32 (የ90 ቀናት ካሳ እና ስንብት)::",
            },
            {
                "id": "ilo_c155",
                "convention": "ILO Convention No. 155 (C155)",
                "title": "Occupational Safety and Health",
                "amharic_title": "የሥራ ላይ ደህንነትና ጤንነት ስምምነት 155",
                "proclamation_reference": "Proclamation 1156/2019 Article 92",
                "text": "ILO C155 mandates free personal protective equipment (PPE) and safe machinery. Workers have the right to remove themselves from imminent danger.",
                "amharic_text": "የዓለም አቀፍ የሥራ ድርጅት ስምምነት 155 እና የአዋጅ ቁጥር 1156/2011 አንቀጽ 92 (ነፃ የደህንነት መከላከያ መሣሪያ PPE)::",
            },
        ]

    def _read_articles(self) -> list[dict]:
        """Read articles from the JSON knowledge base, with a hard-coded fallback."""
        try:
            with open(DATA_FILE, encoding="utf-8") as fh:
                data = json.load(fh)
            return data.get("articles", [])
        except (FileNotFoundError, json.JSONDecodeError):
            # Minimal fallback so the engine still works without the data file
            return [
                {
                    "id": "art_61",
                    "article": "Article 61",
                    "title": "Normal Working Hours",
                    "text": "The normal working hours shall not exceed 8 hours per day or 48 hours per week.",
                },
                {
                    "id": "art_68",
                    "article": "Article 68",
                    "title": "Overtime Pay Rate",
                    "text": "An employee who works overtime on a normal working day is entitled to 1.5x the normal hourly rate.",
                },
                {
                    "id": "art_69",
                    "article": "Article 69",
                    "title": "Rest Day and Holiday Overtime",
                    "text": "An employee required to work on a rest day or public holiday is entitled to 2.0x the normal hourly rate.",
                },
                {
                    "id": "art_70",
                    "article": "Article 70",
                    "title": "Maximum Overtime Hours",
                    "text": "Overtime shall not exceed 2 hours per day and 10 hours per week.",
                },
            ]

    # ------------------------------------------------------------------
    # Query
    # ------------------------------------------------------------------

    def search(self, query: str, top_k: int = 3) -> list[dict]:
        """
        Retrieve the top-k most relevant articles for *query*.

        Returns a list of dicts with keys:
            article, text (raw), relevance_score
        """
        if not self._loaded:
            self.load()

        raw_results = self._store.search(query, top_k=top_k)
        return [
            {
                "article": r["article"],
                "text": r["raw_text"],
                "relevance_score": r["relevance_score"],
            }
            for r in raw_results
        ]

    def answer(self, question: str, top_k: int = 3) -> dict:
        """
        Generate a structured answer for *question*.

        Returns
        -------
        dict with keys:
            answer, sources, legal_references, disclaimer, session_purged
        """
        sources = self.search(question, top_k=top_k)

        if not sources:
            return {
                "answer": (
                    "I could not find a specific article directly addressing your question. "
                    "Please consult the full text of Ethiopian Labour Proclamation No. 1156/2019 "
                    "or seek advice from a qualified labour lawyer."
                ),
                "sources": [],
                "legal_references": ["Ethiopian Labour Proclamation No. 1156/2019"],
                "disclaimer": DISCLAIMER,
                "session_purged": False,
            }

        # Build a plain-text answer from the top source
        top = sources[0]
        answer_text = (
            f"Based on {top['article']} of Ethiopian Labour Proclamation No. 1156/2019: "
            f"{top['text']}"
        )
        if len(sources) > 1:
            answer_text += (
                f" Additionally, {sources[1]['article']} states: {sources[1]['text']}"
            )

        legal_references = [
            f"Proclamation No. 1156/2019, {src['article']}" for src in sources
        ]

        return {
            "answer": answer_text,
            "sources": sources,
            "legal_references": legal_references,
            "disclaimer": DISCLAIMER,
            "session_purged": False,
        }

    @property
    def document_count(self) -> int:
        return self._store.document_count

