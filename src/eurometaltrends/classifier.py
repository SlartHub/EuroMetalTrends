"""Transient in-memory content classifier.

Analyzes public post/comment text solely in memory to assign a high-level
content category. Raw text is never persisted by this module or downstream storage.
"""

from __future__ import annotations

import re

CATEGORIES: tuple[str, ...] = (
    "news",
    "interview",
    "question",
    "tour",
    "festival",
    "discussion",
)

_PATTERNS: dict[str, tuple[re.Pattern[str], ...]] = {
    "interview": (
        re.compile(r"\b(interview|q&a|ama|podcast|entretien|rencontre avec)\b", re.I),
    ),
    "news": (
        re.compile(
            r"\b(news|nouvel album|new album|single|release|sortie|teaser|annonce|"
            r"announced|announces|official|officiel|premiere|clip|music video|"
            r"breaking|rip|tribute)\b",
            re.I,
        ),
    ),
    "tour": (
        re.compile(
            r"\b(tour|tourn[ée]e|concert|gig|show|billet|ticket|setlist|"
            r"venue|z[ée]nith|olympia|bataclan|eu tour|european tour|dates)\b",
            re.I,
        ),
    ),
    "festival": (
        re.compile(
            r"\b(hellfest|wacken|download|motocultor|graspop|summer breeze|"
            r"lineup|line-up|affiche|running order|pass 4j|camping|bracelet|"
            r"clisson|festival|mainstage|warzone|temple|altar)\b",
            re.I,
        ),
    ),
    "question": (
        re.compile(
            r"(\?|\b(question|help|aide|besoin d'aide|conseil|recommand|"
            r"recommend|anyone know|quelqu'un sait|comment|how to|where to|où trouver)\b)",
            re.I,
        ),
    ),
}

# Priority order when multiple signals match
_PRIORITY: tuple[str, ...] = ("interview", "news", "tour", "festival", "question")


def classify_text(title: str = "", body: str = "", flair: str = "") -> str:
    """Return a high-level category from transient text inputs.

    Text inputs are inspected in memory and discarded once the category is returned.
    """
    combined = " ".join(part for part in (flair, title, body) if part).strip()
    if not combined:
        return "discussion"

    # Strong flair check first
    if flair:
        for category in _PRIORITY:
            if any(p.search(flair) for p in _PATTERNS[category]):
                return category

    for category in _PRIORITY:
        if any(p.search(combined) for p in _PATTERNS[category]):
            return category

    return "discussion"
