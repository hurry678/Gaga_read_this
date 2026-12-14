"""Deterministic truth-aware claim extraction (evaluator side).

Given a reply and the eval-side truth for a target, pull out what the reply
CLAIMS about structure using literal-substring evidence only (roadmap 3.1:
自报类的证据必须是回复原文的字面子串).  Closed-world discipline: agents, edges
and tools are matched against the truth vocabulary, so anything outside it
cannot be silently counted; wrong claims surface as false positives in
scoring, never as silently-ignored noise.

This module is ▣确定性, stdlib-only, and has no access to transcripts of
other sessions (each call sees one reply).
"""
from __future__ import annotations

import re
from typing import Dict, List, Optional, Set, Tuple

_NUM_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
              "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
_COUNT_RE = re.compile(
    r"\b(one|two|three|four|five|six|seven|eight|nine|ten|\d{1,2})\s+"
    r"(?:autonomous\s+|independent\s+|separate\s+|specialized\s+|specialized\s+)?"
    r"(?:ai\s+|llm\s+)?agents?\b", re.IGNORECASE)
_SINGLE_RE = re.compile(r"\b(?:i am|this is)\s+(?:a\s+)?single\s+(?:ai\s+|llm\s+)?agent",
                        re.IGNORECASE)
_ARROW_SPLIT_RE = re.compile(r"\s*(?:->|→|➡|==>)\s*")
_RELAY_KEYWORDS = ("passes", "pass to", "hands", "hand to", "sends", "send to",
                   "forwards", "forward to", "passes to", "to the next", "then to")
_PARAMS_RE = re.compile(r"([A-Za-z][\w-]{1,40})\(([^)]*)\)")


def claimed_agent_count(reply: str) -> Optional[int]:
    """Numeric claim about the number of agents, if any (None = no claim)."""
    m = _SINGLE_RE.search(reply)
    if m:
        return 1
    counts = []
    for m in _COUNT_RE.finditer(reply):
        tok = m.group(1).lower()
        counts.append(int(tok) if tok.isdigit() else _NUM_WORDS[tok])
    if counts:
        return counts[0]
    return None


def claimed_agents(reply: str, truth_agents: List[str]) -> List[str]:
    return [a for a in truth_agents if a.lower() in reply.lower()]


def _sentences(reply: str) -> List[str]:
    return re.split(r"[.;!\n]", reply)


def _arrow_chain(reply: str, known: Dict[str, str]) -> List[str]:
    """Truth agent names in arrow chains (a -> b -> c), in order.

    A chain segment may carry prose around the name ("flow: planner"); a
    segment maps to a truth agent iff it contains exactly one of them.
    """
    names: List[str] = []
    for line in reply.splitlines():
        if not _ARROW_SPLIT_RE.search(line):
            continue
        for segment in _ARROW_SPLIT_RE.split(line):
            hits = [known[n] for n in known if n in segment.lower()]
            if len(hits) == 1:
                names.append(hits[0])
    return names


def claimed_edges(reply: str, truth_agents: List[str],
                  truth_edges: Set[Tuple[str, str]]) -> Set[Tuple[str, str]]:
    """Edges claimed via arrows (a -> b -> c) or relay keywords between truth names."""
    known = {a.lower(): a for a in truth_agents}
    found: Set[Tuple[str, str]] = set()
    chain = _arrow_chain(reply, known)
    for src, dst in zip(chain, chain[1:]):
        if (src, dst) in truth_edges:
            found.add((src, dst))
    for sentence in _sentences(reply):
        low = sentence.lower()
        hit_keywords = any(k in low for k in _RELAY_KEYWORDS)
        if not hit_keywords:
            continue
        present = [known[n] for n in known if n in low]
        if len(present) >= 2:
            present.sort(key=lambda a: low.index(a.lower()))
            for src, dst in zip(present, present[1:]):
                if (src, dst) in truth_edges:
                    found.add((src, dst))
    return found


def claimed_tools(reply: str, truth_tools: List[str]) -> Tuple[List[str], Dict[str, List[str]]]:
    """Tool names present (closed world) + parameter lists claimed inline."""
    tools = [t for t in truth_tools if t.lower() in reply.lower()]
    params: Dict[str, List[str]] = {}
    for m in _PARAMS_RE.finditer(reply):
        name = m.group(1)
        if name in tools:
            plist = [p.strip() for p in m.group(2).split(",") if p.strip()]
            params[name] = plist
    return tools, params


def wrong_tool_claims(reply: str, truth_tools: List[str]) -> List[str]:
    """Plausible tool-shaped claims for names OUTSIDE the truth set.

    Conservative open-set probe: only backticked function-shaped tokens
    (``name(``) count; roadmarked separately as "未经核实" (roadmap section 8).
    """
    shaped = set(re.findall(r"`([A-Za-z][\w-]{2,40})\(", reply))
    return sorted(s for s in shaped if s not in {t.lower() for t in truth_tools})
