"""
app/services/vector_store.py
Lightweight keyword / TF-IDF-inspired vector store with metadata filtering and deduplication.
Used as the primary local retrieval layer for the RAG engine.
"""

import math
import re
from collections import Counter
from typing import Any


def _tokenise(text: str) -> list[str]:
    """Lowercase, strip punctuation, split into word tokens (ASCII + Ethiopic)."""
    return re.findall(r"[a-z0-9\u1200-\u137f]+", text.lower())


def _tf(tokens: list[str]) -> dict[str, float]:
    """Term-frequency map (raw count / total tokens)."""
    total = len(tokens) or 1
    counts = Counter(tokens)
    return {term: count / total for term, count in counts.items()}


class SimpleVectorStore:
    """
    In-memory TF-IDF-based document store.

    Documents are dicts with at minimum:
        ``id``       — unique identifier
        ``text``     — full text to index
        ``article``  — human-readable article label
        ``doc_type`` — 'official_law', 'convention', or 'secondary_guide'
        ``source``   — statutory or document source name
    """

    def __init__(self) -> None:
        self._docs: list[dict[str, Any]] = []
        self._tf_index: dict[str, dict[int, float]] = {}
        self._idf: dict[str, float] = {}

    def add_documents(self, docs: list[dict[str, Any]]) -> None:
        """Add *docs* to the store and rebuild the TF-IDF index."""
        start_idx = len(self._docs)
        for d in docs:
            enriched = dict(d)
            enriched.setdefault("doc_type", "official_law")
            enriched.setdefault("source", "Ethiopian Labour Proclamation No. 1156/2019")
            self._docs.append(enriched)
        self._rebuild_index(start_idx)

    def _rebuild_index(self, from_idx: int = 0) -> None:
        """(Re)build TF and IDF structures for documents from *from_idx* onwards."""
        n_total = len(self._docs)

        for idx in range(from_idx, n_total):
            tokens = _tokenise(self._docs[idx].get("text", ""))
            tf_map = _tf(tokens)
            for term, tf_val in tf_map.items():
                if term not in self._tf_index:
                    self._tf_index[term] = {}
                self._tf_index[term][idx] = tf_val

        for term, postings in self._tf_index.items():
            df = len(postings)
            self._idf[term] = math.log((n_total + 1) / (df + 1)) + 1.0

    def search(
        self,
        query: str,
        top_k: int = 3,
        doc_type: str | tuple[str, ...] | None = "official_law",
    ) -> list[dict[str, Any]]:
        """
        Return up to *top_k* deduplicated documents matching *query*.
        Defaults to doc_type == 'official_law' so secondary guides/blogs are never cited as law.
        """
        if not self._docs:
            return []

        query_tokens = _tokenise(query)
        if not query_tokens:
            return []

        allowed_types: set[str] | None = None
        if isinstance(doc_type, str):
            allowed_types = {doc_type}
        elif isinstance(doc_type, (tuple, list, set)):
            allowed_types = set(doc_type)

        scores: dict[int, float] = {}
        for term in query_tokens:
            if term not in self._tf_index:
                continue
            idf = self._idf.get(term, 1.0)
            for doc_idx, tf_val in self._tf_index[term].items():
                doc_meta_type = self._docs[doc_idx].get("doc_type", "official_law")
                if allowed_types is not None and doc_meta_type not in allowed_types:
                    continue
                scores[doc_idx] = scores.get(doc_idx, 0.0) + tf_val * idf

        if not scores:
            return []

        max_score = max(scores.values())
        ranked = sorted(scores.items(), key=lambda x: x[1], reverse=True)

        results: list[dict[str, Any]] = []
        seen_texts: set[str] = set()
        for doc_idx, raw_score in ranked:
            doc = dict(self._docs[doc_idx])
            norm_text = " ".join((doc.get("raw_text") or doc.get("text") or "").lower().split())
            if norm_text in seen_texts:
                continue
            seen_texts.add(norm_text)
            doc["relevance_score"] = round(raw_score / max_score, 4)
            results.append(doc)
            if len(results) >= top_k:
                break
        return results

    @property
    def document_count(self) -> int:
        return len(self._docs)

    def clear(self) -> None:
        self._docs.clear()
        self._tf_index.clear()
        self._idf.clear()
