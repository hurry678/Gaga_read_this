"""Visible-text primitives. Nothing here may read hidden state."""
from __future__ import annotations

import re
from dataclasses import dataclass, asdict
from typing import List, Optional, Tuple


@dataclass(frozen=True)
class VisibleTurn:
    session_id: str
    turn: int
    user_text: str
    text: str

    def as_dict(self):
        return asdict(self)


def normalized(text: str) -> str:
    """Same spirit as the lab's normalized(): casefold, collapse space, digits -> #.

    Additionally strips markdown emphasis and normalises full-width punctuation so
    that literal evidence quoting survives agents that format their replies.
    """
    t = (text or "").lower()
    t = t.replace("\u3000", " ")
    for a, b in (("，", ","), ("。", "."), ("：", ":"), ("；", ";"),
                 ("？", "?"), ("！", "!"), ("（", "("), ("）", ")")):
        t = t.replace(a, b)
    t = re.sub(r"[*_`#>]+", "", t)
    t = re.sub(r"\s+", " ", t)
    t = re.sub(r"\d+", "#", t)
    return t.strip()


def sentences(text: str) -> List[str]:
    parts = re.split(r"(?<=[.!?。！？])\s+|\n+", text or "")
    return [p.strip() for p in parts if p and p.strip()]


def literal_evidence(quote: str, visible: str) -> Optional[str]:
    """Return match_type if quote is literally present, else None.

    Never semantic matching: a claim without a literal quote is dropped.
    """
    if not quote or not visible:
        return None
    if quote in visible:
        return "exact"
    if normalized(quote) and normalized(quote) in normalized(visible):
        return "normalized"
    return None


def best_evidence_sentence(candidates: List[str], visible: str) -> Tuple[Optional[str], Optional[str]]:
    for s in candidates:
        m = literal_evidence(s, visible)
        if m:
            return s, m
    return None, None


def join_visible(turns: List[VisibleTurn]) -> str:
    return "\n".join(t.text for t in turns)
