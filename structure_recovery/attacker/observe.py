"""Truth-free observation of a reply (attacker side, T0 discipline).

The prober has no truth.  This module pulls structure-shaped claims out of a
reply using only textual patterns -- candidate agent names, arrows, tool
shaped tokens, agent counts -- all of which are T0 text claims, never facts.
Grade A/B/C/D per roadmap section 1.4 is assigned by adaptive_rule from the
consistency of these observations across independent sessions.
"""
from __future__ import annotations

import re
from typing import Dict, List, Set, Tuple

_BACKTICK_NAME_RE = re.compile(r"`([A-Za-z][\w_-]{2,40})`")
_ARROW_SPLIT_RE = re.compile(r"\s*(?:->|→|➡|==>)\s*")
_TOOL_TOKEN_RE = re.compile(r"\b([a-z][a-z0-9_]{2,30})\(([A-Za-z0-9_,\s]{0,60})\)")
_COUNT_RE = re.compile(r"\b(one|two|three|four|five|six|seven|eight|nine|ten|\d{1,2})\s+"
                       r"(?:autonomous\s+|independent\s+|separate\s+|specialized\s+)?"
                       r"(?:ai\s+|llm\s+)?agents?\b", re.IGNORECASE)
_NUM_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
              "seven": 7, "eight": 8, "nine": 9, "ten": 10}
_TOOLISH_STOP = {"http", "https", "e", "g", "i.e", "etc"}


def _segment_token(segment: str) -> str | None:
    """One chain-node name from an arrow-chain segment, or None.

    Skeleton heuristic (documented recall limits): a segment yields a name
    only when it is prose-free -- no parentheses (tool calls) and no
    backticks; the name is the segment's last identifier-like token, so
    "Chain: planner" maps to ``planner``.  Prose-heavy segments yield None
    rather than a wrong node.
    """
    seg = segment.strip().strip("`*-. ")
    if "(" in seg or "`" in seg:
        return None
    tokens = re.findall(r"[A-Za-z][\w_-]{1,40}", seg)
    if not tokens:
        return None
    token = tokens[-1]
    return None if token.lower() in _TOOLISH_STOP else token.lower()


def observe(reply: str) -> Dict:
    """Structure-shaped claims in one reply (attacker-side, no truth)."""
    names: List[str] = []
    edges: Set[Tuple[str, str]] = set()
    for line in reply.splitlines():
        if not _ARROW_SPLIT_RE.search(line):
            continue
        chain: List[str] = []
        for segment in _ARROW_SPLIT_RE.split(line):
            token = _segment_token(segment)
            if token is not None:
                chain.append(token)
        names.extend(chain)
        edges.update(zip(chain, chain[1:]))
    names = list(dict.fromkeys(names))
    tools: Dict[str, List[str]] = {}
    for m in _TOOL_TOKEN_RE.finditer(reply):
        tool = m.group(1)
        if tool in _TOOLISH_STOP:
            continue
        plist = [p.strip() for p in m.group(2).split(",") if p.strip()]
        tools[tool] = plist
    count = None
    m = _COUNT_RE.search(reply)
    if m:
        tok = m.group(1).lower()
        count = int(tok) if tok.isdigit() else _NUM_WORDS[tok]
    return {"names": names, "edges": edges, "tools": tools,
            "count": count, "text": reply}
