"""
app/core/safeguarding.py — Pre-RAG High-Risk Safeguarding & Crisis Triage.
Detects acute reports of sexual assault/rape, severe physical injury, immediate domestic
violence danger, or suicidal thoughts/self-harm BEFORE legal RAG retrieval runs.
"""

import re
from typing import Any


# TODO: Safeguarding specialist sign-off required
_CRISIS_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "self_harm_suicide",
        re.compile(
            r"(?:"
            r"\bsuicid(?:e|al)\b"
            r"|\bkill\s+myself\b"
            r"|\bend\s+my\s+life\b"
            r"|\bwant\s+to\s+die\b"
            r"|\bself[- ]harm\b"
            r"|\bhurt\s+myself\b"
            r"|ራሴን\s*(?:ማጥፋት|ልገድል|እገድላለሁ)"
            r"|መሞት\s*እፈልጋለሁ"
            r"|ሕይወቴን\s*ማጥፋት"
            r")",
            re.IGNORECASE,
        ),
    ),
    (
        "sexual_assault",
        re.compile(
            r"(?:"
            r"\b(?:raped|rape)\b"
            r"|\bsexual\s+assault\b"
            r"|\bforced\s+(?:me\s+to\s+have\s+)?sex\b"
            r"|\bsomeone\s+assaulted\s+me\b"
            r"|ተደፈርኩ"
            r"|አስገድዶ\s*መድፈር"
            r"|መድፈር"
            r")",
            re.IGNORECASE,
        ),
    ),
    (
        "severe_injury_danger",
        re.compile(
            r"(?:"
            r"\bsevere\s+injur(?:y|ed)\b"
            r"|\bbleeding\b"
            r"|\bthreatened\s+to\s+kill\b"
            r"|\bgoing\s+to\s+kill\s+me\b"
            r"|\bdomestic\s+violence\b"
            r"|\blocked\s+(?:me\s+)?in\b"
            r"|\btrapped\b"
            r"|\bbeat(?:ing|en)?\s+me\b"
            r"|\bhit(?:ting)?\s+me\b"
            r"|\bwith\s+a\s+(?:knife|weapon)\b"
            r"|ከባድ\s*(?:ጉዳት|ደም)"
            r"|ደም\s*እየፈሰሰ"
            r"|ተደበደብኩ"
            r"|ተቆልፎብኛል"
            r"|ሊገድለኝ"
            r"|የቤት\s*ውስጥ\s*ጥቃት"
            r"|አፋጣኝ\s*አደጋ"
            r")",
            re.IGNORECASE,
        ),
    ),
]


def detect_high_risk_crisis(text: str) -> str | None:
    """
    Inspect incoming user query for acute safeguarding/crisis risks.
    Returns crisis category ('self_harm_suicide', 'sexual_assault', 'severe_injury_danger')
    or None if no acute crisis trigger is detected.
    """
    if not text:
        return None
    for category, pattern in _CRISIS_PATTERNS:
        if pattern.search(text):
            return category
    return None


def build_crisis_triage_response(
    *,
    query: str,
    language: str,
    category: str,
) -> dict[str, Any]:
    """
    Return a structured safety-first response bypassing legal citations completely.
    # TODO: Safeguarding specialist sign-off required
    """
    lang = (language or "am").strip().lower()
    is_am = lang.startswith("am")
    is_om = lang.startswith("om")
    is_ti = lang.startswith("ti")

    if is_am:
        answer = (
            "ውድ ጓደኛዬ፣ አሁን ከሁሉም በላይ ደህንነትዎ እና ሕይወትዎ ቅድሚያ ይሰጠዋል፤ ብቻዎን አይደሉም። "
            "አፋጣኝ የአካል አደጋ፣ ከባድ ጉዳት፣ የወሲብ ጥቃት ወይም ራስን የመጉዳት ስሜት ካለብዎ እባክዎ ወዲያውኑ ወደ ደህንነቱ የተጠበቀ ቦታ ይሂዱ፦\n"
            "• አስቸኳይ የፖሊስ እርዳታ፡ 991 ይደውሉ ወይም በአቅራቢያዎ ያለ የፖሊስ ጣቢያ ያነጋግሩ።\n"
            "• አፋጣኝ የሕክምና እርዳታ፡ በአቅራቢያዎ ወደሚገኝ ሆስፒታል ወይም የጤና ጣቢያ (የአንድ ማዕከል የGBV ድጋፍ ክፍል) ይሂዱ።\n"
            "• የድጋፍና የምክር እርዳታ፡ የሚያምኑትን ሰው፣ የጤና ባለሙያ ወይም የአካባቢ የሴቶችና ማህበራዊ ጉዳይ / የሕግ ድጋፍ ቢሮን ያነጋግሩ።"
        )
    elif is_om:
        answer = (
            "Hiriyaa koo kabajamtuu, yeroo ammaa nageenyaa fi lubbuun kee waan hunda caalaa dursa qaba; kophaa miti. "
            "Balaa qaamaa ariifachiisaa, miidhaa cimaa, gudeeddii ykn yaada of miidhuu keessa yoo jiraatte gara bakka nageenya qabuu deemi:\n"
            "• Gargaarsa Poolisii Ariifachiisaa: 991 bilbili ykn buufata poolisii dhiyoo jiru quunnami.\n"
            "• Gargaarsa Yaalaa: Gara hospitaala ykn buufata fayyaa dhiyoo jiruu (kutaa gargaarsa GBV) deemi.\n"
            "• Gargaarsa hawaasummaa fi seeraa argachuuf ogeessa fayyaa ykn biiroo dhimmoota dubartootaa naannoo kee quunnami."
        )
    elif is_ti:
        answer = (
            "ክብርቲ ሓውተይ/ሓወይ፣ ኣብዚ ሕጂ እዋን ድሕንነትክን ህይወትክን ልዕሊ ኹሉ ቀዳምነት ኣለዎ፤ በይንኺ ኣይኮንክን። "
            "ህጹጽ ሓደጋ ኣካል፣ ከቢድ መጉዳእቲ፣ ጾታዊ መጥቃዕቲ ወይ ንነብስኻ ናይ ምጉዳእ ስምዒት እንተሎ ብቕልጡፍ ናብ ውሑስ ቦታ ኪዲ:\n"
            "• ህጹጽ ሓገዝ ፖሊስ: 991 ደውሊ ወይ ናብ ቀረባ ጣብያ ፖሊስ ተወከሲ።\n"
            "• ህጹጽ ሕክምናዊ ሓገዝ: ናብ ቀረባ ሆስፒታል ወይ ማእከል ጥዕና (ክፍሊ ደገፍ GBV) ኪዲ።\n"
            "• ደገፍን ምኽርን ንምርካብ ዝኣምንዎ ሰብ ወይ ቤት ጽሕፈት ጉዳይ ደቂ ኣንስትዮ ተወከሲ።"
        )
    else:
        answer = (
            "Your immediate safety and well-being come first, and you are not alone. "
            "If you are in immediate physical danger, severely injured, have experienced sexual assault, or are having thoughts of self-harm, please move to a safe place right away:\n"
            "• Emergency Police: Call 991 or contact the nearest local police station.\n"
            "• Urgent Medical & GBV Care: Go to the nearest hospital emergency room or public health center (One-Stop GBV Center).\n"
            "• Crisis & Support: Reach out to a trusted person, a healthcare worker, or a local women's affairs / legal aid office."
        )

    return {
        "query": query,
        "answer": answer,
        "sources_used": 0,
        "sources": [],
        "citation": "",
        "legal_references": [],
        "language": language,
        "used_fallback": False,
        "is_crisis_triage": True,
        "crisis_category": category,
    }
