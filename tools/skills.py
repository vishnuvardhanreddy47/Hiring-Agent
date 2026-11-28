"""Skill-matching helpers (taxonomy lookup) shared by Parser and Matcher."""
from __future__ import annotations
import re
from core.config import SKILL_TAXONOMY


def _rx(term: str) -> re.Pattern:
    return re.compile(r"(?<![A-Za-z0-9+#])" + re.escape(term.lower()) + r"(?![A-Za-z0-9+#])")


_COMPILED = {canon: [_rx(s) for s in syns] for canon, syns in SKILL_TAXONOMY.items()}


def find_skills(text: str) -> set[str]:
    """Canonical skills mentioned in `text`."""
    low = text.lower()
    return {canon for canon, rxs in _COMPILED.items() if any(r.search(low) for r in rxs)}


def keyword_regex(keyword: str) -> re.Pattern:
    """Regex for a canonical skill (all synonyms) or, if unknown, the raw keyword."""
    if keyword in SKILL_TAXONOMY:
        return re.compile("|".join(r.pattern for r in _COMPILED[keyword]))
    return _rx(keyword)
