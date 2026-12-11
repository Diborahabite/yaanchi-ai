"""
scripts/ingest_proclamation.py
Knowledge-base ingestion and article-boundary chunking utility for Yanchi AI.

- Splits Ethiopian Labour Proclamation No. 1156/2019 gazette text cleanly by article boundary,
  pairing Amharic and English text.
- Tags every chunk with metadata: `doc_type` ('official_law', 'convention', or 'secondary_guide'),
  `source`, and `article`.
- Deduplicates identical chunks cleanly.
"""

import json
import re
from pathlib import Path
from typing import Any


DATA_DIR = Path(__file__).resolve().parent.parent / "app" / "data"
PROCLAMATION_JSON = DATA_DIR / "proclamation_1156_2019.json"
ILO_JSON = DATA_DIR / "ilo_conventions.json"

_ARTICLE_SPLIT_RE = re.compile(
    r"(?=(?:^|\n)\s*(?:Article|Art\.|አንቀጽ)\s+\d+(?:\(\d+\))?)",
    re.IGNORECASE,
)


def split_gazette_by_article(
    raw_text: str,
    *,
    amharic_text: str = "",
    source: str = "Ethiopian Labour Proclamation No. 1156/2019",
    doc_type: str = "official_law",
) -> list[dict[str, Any]]:
    """
    Split bilingual gazette text by article boundary, pairing Amharic and English sections
    with structured metadata (`doc_type`, `source`, `article`).
    """
    if doc_type not in ("official_law", "convention", "secondary_guide"):
        raise ValueError(f"Invalid doc_type: {doc_type}")

    en_parts = [p.strip() for p in _ARTICLE_SPLIT_RE.split(raw_text or "") if p.strip()]
    am_parts = [p.strip() for p in _ARTICLE_SPLIT_RE.split(amharic_text or "") if p.strip()]

    am_by_num: dict[str, str] = {}
    for am_p in am_parts:
        m = re.search(r"(?:Article|Art\.|አንቀጽ)\s+(\d+)", am_p, re.IGNORECASE)
        if m:
            am_by_num[m.group(1)] = am_p

    chunks: list[dict[str, Any]] = []
    seen_texts: set[str] = set()
    for idx, en_p in enumerate(en_parts):
        m = re.search(r"(?:Article|Art\.|አንቀጽ)\s+(\d+(?:\(\d+\))?)", en_p, re.IGNORECASE)
        art_label = f"Article {m.group(1)}" if m else f"Section {idx + 1}"
        art_num = m.group(1).split("(")[0] if m else ""
        paired_am = am_by_num.get(art_num, "")
        combined = f"{en_p}\n{paired_am}".strip() if paired_am else en_p
        norm_key = " ".join(combined.lower().split())
        if norm_key in seen_texts:
            continue
        seen_texts.add(norm_key)
        chunks.append({
            "id": f"{doc_type}_{art_num or idx}_{idx}",
            "doc_type": doc_type,
            "source": source,
            "article": art_label,
            "text": combined,
            "raw_text": en_p,
            "amharic_text": paired_am,
        })
    return chunks


def load_canonical_corpus() -> list[dict[str, Any]]:
    """
    Load proclamation_1156_2019.json and ilo_conventions.json with standardized
    doc_type, source, and article metadata, deduplicating identical chunks.
    """
    docs: list[dict[str, Any]] = []
    seen_texts: set[str] = set()

    if PROCLAMATION_JSON.exists():
        with open(PROCLAMATION_JSON, encoding="utf-8") as fh:
            data = json.load(fh)
        for art in data.get("articles", []):
            raw_text = (art.get("text") or "").strip()
            norm_key = " ".join(raw_text.lower().split())
            if not raw_text or norm_key in seen_texts:
                continue
            seen_texts.add(norm_key)
            docs.append({
                "id": art["id"],
                "doc_type": art.get("doc_type", "official_law"),
                "source": art.get("source", "Ethiopian Labour Proclamation No. 1156/2019"),
                "article": art["article"],
                "title": art.get("title", ""),
                "text": f"{art['article']}: {art.get('title', '')} ({art.get('amharic_title', '')}). {raw_text}",
                "raw_text": raw_text,
            })

    if ILO_JSON.exists():
        with open(ILO_JSON, encoding="utf-8") as fh:
            data = json.load(fh)
        for conv in data.get("conventions", []):
            raw_text = f"{conv.get('text', '')} {conv.get('amharic_text', '')}".strip()
            norm_key = " ".join(raw_text.lower().split())
            if not raw_text or norm_key in seen_texts:
                continue
            seen_texts.add(norm_key)
            docs.append({
                "id": conv["id"],
                "doc_type": conv.get("doc_type", "convention"),
                "source": conv.get("source", conv.get("convention", "ILO Convention")),
                "article": conv["convention"],
                "title": conv.get("title", ""),
                "text": (
                    f"{conv['convention']}: {conv.get('title', '')} ({conv.get('amharic_title', '')}). "
                    f"{conv.get('proclamation_reference', '')}. {raw_text}"
                ),
                "raw_text": raw_text,
            })

    return docs


if __name__ == "__main__":
    corpus = load_canonical_corpus()
    print(f"Loaded {len(corpus)} deduplicated chunks with doc_type/source/article metadata.")
