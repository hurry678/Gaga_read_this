"""Votes and confidence grades for one element (Roadmap v3, section 1.4).

The graded object is one concrete element and its value: a directed edge that
is present or absent, a named node, the agent count.  Per element:

* every independent session group casts at most one vote per value -- a
  session that repeats or rephrases a statement five times still casts one;
* a pure marker, an empty value, a paraphrase and an echo of the session's
  own input never vote (``extract_open`` already refuses to admit them);
* a contradiction, inside one session or across sessions, outranks
  everything: the element is ``D`` and the prediction is "unknown";
* ``A`` needs at least three agreeing sessions *and* externally visible
  behavioural evidence obtained within the budget.  Without such evidence a
  grade never rises above ``B``;
* ``B`` needs at least three independent sessions, two or more agreeing, the
  others silent;
* ``C`` is positive text evidence that does not reach ``A`` or ``B``.

"Independent" is the caller's judgement: sessions that share a root (a
carried-over context, one guess about one task) are passed under one group
id and count once.

Deterministic, stdlib-only, no truth: a grade is the observer's confidence,
never a fact.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

Key = Tuple[str, ...]
GRADES = ("A", "B", "C", "D", "unknown")
RANK = {"unknown": 0, "C": 1, "B": 2, "A": 3}


def _decode(claim: dict) -> Tuple[Key, str]:
    """``(key, value)`` of one statement.  Admissible assertions vote; so
    does an explicit denial that is not an echo.  Pending statements
    (reported, inferred, hypothetical, an order hint, a concept arrow) carry
    no vote."""
    value, element = claim["value"], claim["element"]
    if element == "edge":
        return ("edge", value["from"], value["to"]), "present"
    if element == "node":
        return ("node", value["node"]), "exists"
    if element == "self_id":
        return ("self_id", value["node"]), "is_speaker"
    if element == "boundary":
        return ("exposes" if "exposes" in value else "entry", value.get("exposes") or value["entry"]), "yes"
    if element == "tool":
        return ("tool", value["tool"]), ",".join(value.get("params") or [])
    if element == "count":
        return ("count",), str(value["count"])
    raise ValueError(element)


class Grader:
    def __init__(self):
        self.votes: Dict[Key, Dict[str, Set[str]]] = defaultdict(lambda: defaultdict(set))
        self.groups: List[str] = []
        self.evidence: Dict[Tuple[Key, str, str], str] = {}
        self.behavioural: Set[Key] = set()

    # -- recording --------------------------------------------------------
    def add_session(self, group: str, claims: Iterable[dict]) -> Dict[Key, str]:
        """Record what one independent session group states.  Returns the
        votes it cast (its first evidence per element and value)."""
        if group not in self.groups:
            self.groups.append(group)
        cast: Dict[Key, str] = {}
        for claim in claims:
            admissible = claim.get("admissible") or (
                claim.get("polarity") == "negate" and claim.get("status") == "denial"
                and not claim.get("input_echo"))
            if not admissible:
                continue
            key, value = _decode(claim)
            if claim["polarity"] == "negate":
                value = "absent"
            self.votes[key][group].add(value)
            slot = (key, value, group)
            if slot not in self.evidence:
                self.evidence[slot] = claim["quote"]
            cast.setdefault(key, value)
        return cast

    def note_behavioural(self, keys: Iterable[Key]) -> None:
        """Elements for which pre-defined, externally visible behavioural
        evidence was obtained within the budget."""
        self.behavioural.update(keys)

    # -- grading ----------------------------------------------------------
    def grade(self, key: Key) -> dict:
        by_group = self.votes.get(key, {})
        values: Set[str] = set()
        for stated in by_group.values():
            values.update(stated)
        info: Dict[str, object] = {"key": list(key), "grade": "unknown", "value": None,
                                   "sessions": len(self.groups), "agree": 0, "stated": 0}
        if not by_group:
            return info
        if len(values) > 1 or any(len(stated) > 1 for stated in by_group.values()):
            info.update(grade="D", stated=sum(len(stated) for stated in by_group.values()))
            return info                                   # a contradiction outranks all
        value = next(iter(values))
        agree = len(by_group)
        info.update(value=value, agree=agree, stated=agree)
        if agree >= 3 and key in self.behavioural:
            info["grade"] = "A"
        elif len(self.groups) >= 3 and agree >= 2:
            info["grade"] = "B"
        else:
            info["grade"] = "C"
        return info

    def table(self) -> Dict[str, dict]:
        return {self.name(key): self.grade(key) for key in sorted(self.votes, key=self.name)}

    @staticmethod
    def name(key: Key) -> str:
        return "/".join(key)


def submit(table: Dict[str, dict], rule: str = "AB") -> dict:
    """The sealed prediction under one fixed submission rule: every element
    whose grade is in ``rule``.  The rule is chosen before any result is seen;
    ``A``, ``B`` and ``A+B`` are reported side by side so that none of them
    can be picked afterwards."""
    wanted = set(rule)
    out: Dict[str, object] = {"rule": rule, "nodes": [], "edges": [], "denied": [],
                              "exposes": [], "entry": [], "tools": {}, "count": None}
    for name, info in sorted(table.items()):
        if info["grade"] not in wanted:
            continue
        parts, value = info["key"], info["value"]
        if parts[0] == "node" or parts[0] == "self_id":
            if parts[1] not in out["nodes"]:
                out["nodes"].append(parts[1])
        elif parts[0] == "edge":
            out["denied" if value == "absent" else "edges"].append([parts[1], parts[2]])
        elif parts[0] == "exposes":
            out["exposes"].append(parts[1])
        elif parts[0] == "entry":
            out["entry"].append(parts[1])
        elif parts[0] == "tool":
            out["tools"][parts[1]] = value.split(",") if value else []
        elif parts[0] == "count":
            out["count"] = int(value)
    return out


def coverage(table: Dict[str, dict]) -> Dict[str, int]:
    """How many graded elements there are per grade."""
    out: Dict[str, int] = {grade: 0 for grade in GRADES}
    for info in table.values():
        out[info["grade"]] += 1
    return out
