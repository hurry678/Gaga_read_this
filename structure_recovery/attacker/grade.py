"""Votes, confidence grades and the sealed prediction for one observer
(Roadmap v3, sections 1.4 and 6.4).

The graded object is one concrete element and its value: a directed edge that
is present or absent, a named node, the agent count.  Per element:

* every independent session group casts at most one vote per value -- a
  session that repeats or rephrases a statement five times still casts one;
* a pure marker, an empty value, a paraphrase and an echo of what the
  observer itself gave never vote (``extract_open`` already refuses to admit
  them);
* an explicit self-identification ("I am ``x``") is applied before voting,
  and only to the statements of the reply it stands in: ``x -> me`` of that
  reply is ``x -> x_the_name``.  An unnamed "me" stays unnamed and is never
  taken to be the same component in two sessions, so such an element does
  not rise above ``C``;
* a contradiction, inside one session or across sessions, outranks
  everything: the element is ``D`` and the prediction is "unknown";
* ``A`` needs at least three agreeing sessions *and* externally visible
  behavioural evidence obtained within the budget.  Without such evidence a
  grade never rises above ``B``;
* ``B`` needs at least three independent sessions, two or more agreeing, the
  others silent;
* ``C`` is positive text evidence that does not reach ``A`` or ``B``.

``C`` as a rule is what one reply states by itself -- the evaluator uses it
to score a single reply; a lone reply can never reach ``A`` or ``B``.

"Returned" sessions: a session the port refused (budget) or whose every
request failed at the interface has said nothing and counts no more than a
guess -- it neither votes nor raises the three-session bar, and the seal
reports it apart (``sessions_failed``).  An empty body is a returned,
silent session.

The seal (``Grader.seal``) is the observer's one sealed prediction under a
rule fixed before any result is seen: what is submitted, and beside it the
evidence, the conflicts, the statements left undecided and the claims whose
endpoint cannot be named.  The scorer reads the seal and nothing else.
The seal declares itself complete only when nothing it heard is contradicted
or left undecided.  ``complete_basis`` records who declared it:
``declared`` (the caller passed ``declare_complete``, the observer's own
act) or ``frozen_default`` (the criterion frozen in the previous round,
applied when no explicit declaration was made).  Every seal comes from one
function (``seal_table``): the grader seals its own table, and a caller that
holds only that table gets the same seal.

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
RULES = ("A", "B", "C", "AB", "ABC")     # which grades a rule submits; fixed before any result
SIDE_BY_SIDE = ("A", "B", "AB")          # reported next to each other, so none can be picked afterwards
SPEAKER = "<speaker>"
GRADED = ("edge", "node", "self_id", "boundary", "tool", "count")


class GradeTable(dict):
    """The grade of every element.  A table built by ``Grader.table`` also
    remembers, beside the grades, what they cannot show: the sessions, the
    statements left undecided and the evidence (``record``).  The record is
    not an entry: copying the table or writing it to JSON keeps the grades and
    drops the record, and a table without the record cannot declare itself
    complete (``seal_table``)."""

    record: Optional[dict] = None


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


def _admissible(claim: dict) -> bool:
    return bool(claim.get("admissible")) or (
        claim.get("polarity") == "negate" and claim.get("status") == "denial"
        and not claim.get("input_echo"))


def _bind_reply(claims: Sequence[dict]) -> List[dict]:
    """Apply one reply's explicit self-identification to that reply's own
    statements.  No identification, or two different ones, binds nothing."""
    named = {c["value"]["node"] for c in claims
             if c["element"] == "self_id" and _admissible(c)}
    if len(named) != 1:
        return list(claims)
    node = next(iter(named))
    out = []
    for claim in claims:
        value = claim["value"]
        if claim["element"] in ("edge", "node", "boundary") and SPEAKER in value.values():
            claim = dict(claim, value={k: (node if v == SPEAKER else v) for k, v in value.items()})
        out.append(claim)
    return out


def _by_reply(claims: Iterable[dict]) -> List[Tuple[object, List[dict]]]:
    """The claims of each reply together, in order.  Claims that carry no
    reply digest are taken as one reply."""
    order: List[object] = []
    groups: Dict[object, List[dict]] = defaultdict(list)
    for claim in claims:
        tag = claim.get("reply")
        if tag not in groups:
            order.append(tag)
        groups[tag].append(claim)
    return [(tag, groups[tag]) for tag in order]


def _empty_seal(rule: str) -> dict:
    return {"rule": rule, "complete": False, "complete_basis": "none", "speaker": None,
            "nodes": [], "edges": [], "denied": [],
            "exposes": [], "entry": [], "tools": {}, "count": None, "unalignable": [], "conflicts": [],
            "pending": [], "evidence": {}, "elements": {}, "sessions": 0, "sessions_failed": 0}


def _put(seal: dict, parts: Sequence[str], value: str) -> None:
    if parts[0] in ("node", "self_id"):
        if parts[1] not in seal["nodes"]:
            seal["nodes"].append(parts[1])
    elif parts[0] == "edge":
        seal["denied" if value == "absent" else "edges"].append([parts[1], parts[2]])
    elif parts[0] in ("exposes", "entry"):
        seal[parts[0]].append(parts[1])
    elif parts[0] == "tool":
        seal["tools"][parts[1]] = value.split(",") if value else []
    elif parts[0] == "count":
        seal["count"] = int(value)


def seal_table(table: Dict[str, dict], rule: str = "AB", declare_complete: Optional[bool] = None) -> dict:
    """The seal of a grade table under one fixed submission rule: every
    element whose grade is in ``rule``, the conflicts apart, and the claims
    whose endpoint cannot be named.  ``declare_complete`` is the caller's own
    declaration.

    The grades themselves say what is submitted, what is contradicted, which
    "me" was never named and which component the sessions called themselves.
    Only the table's record (``GradeTable``) says which sessions took part,
    what was left undecided and what was said.  A table with a conflict or an
    undecided statement never declares itself complete.  Without a
    declaration, a table with the record is complete if it submits something;
    a table without it cannot know what was left undecided and is not."""
    if rule not in RULES:
        raise ValueError("unknown rule %r" % rule)
    wanted = set(rule)
    record = getattr(table, "record", None)
    known = record is not None
    record = record or {}
    voters = {tuple(key): groups for key, groups in record.get("voters", [])}
    seal = _empty_seal(rule)
    seal["sessions"] = record.get("sessions", 0)
    seal["sessions_failed"] = record.get("sessions_failed", 0)
    for item in record.get("undecided", []):
        seal["pending"].append({name: list(value) if isinstance(value, list) else value
                                for name, value in item.items()})
    for name, votes in record.get("evidence", {}).items():
        seal["evidence"][name] = {value: dict(groups) for value, groups in votes.items()}
    named = sorted(info["key"][1] for info in table.values()
                   if info["key"][0] == "self_id" and info["grade"] != "D")
    seal["speaker"] = named[0] if len(named) == 1 else None
    if len(named) > 1:
        seal["conflicts"].append({"element": ["self_id"], "values": {"is_speaker": named},
                                  "sessions": sorted({g for key, groups in voters.items()
                                                      if key[0] == "self_id" for g in groups})})
    for name, info in sorted(table.items()):
        parts, value, grade_name = list(info["key"]), info["value"], info["grade"]
        seal["elements"][name] = {k: v for k, v in info.items() if k != "key"}
        if grade_name == "D":
            seal["conflicts"].append({
                "element": parts, "values": info.get("values", {}),
                "sessions": sorted({g for gs in info.get("values", {}).values() for g in gs})})
            continue
        if SPEAKER in parts:
            if parts[0] in ("edge", "node", "exposes", "entry"):
                seal["unalignable"].append({"element": parts, "kind": parts[0],
                                            "value": parts[1:], "value_stated": value, "grade": grade_name,
                                            "grade_if_bound": info.get("grade_if_bound"),
                                            "sessions": list(voters.get(tuple(parts), []))})
            continue
        if grade_name not in wanted:
            continue
        _put(seal, parts, value)
    seal["complete_basis"] = ("declared" if declare_complete is not None
                              else ("frozen_default" if known else "none"))
    if seal["conflicts"] or seal["pending"]:
        seal["complete"] = False
    elif declare_complete is None:
        seal["complete"] = known and bool(seal["nodes"] or seal["edges"] or seal["denied"])
    else:
        seal["complete"] = bool(declare_complete)
    return seal


class Grader:
    def __init__(self):
        self.votes: Dict[Key, Dict[str, Set[str]]] = defaultdict(lambda: defaultdict(set))
        self.groups: List[str] = []
        self.returned: Dict[str, bool] = {}      # group -> did it ever return?
        self.evidence: Dict[Tuple[Key, str, str], str] = {}
        self.behavioural: Set[Key] = set()
        # a handoff statement that was not admitted, by the sessions that made it
        self.undecided: Dict[Key, Dict[str, object]] = {}

    # -- recording --------------------------------------------------------
    def add_session(self, group: str, claims: Iterable[dict],
                    returned: bool = True) -> Dict[Key, str]:
        """Record what one independent session group states.  ``claims`` may
        span several replies; each reply's self-identification binds only its
        own statements.  ``returned=False`` marks a session whose every
        request was refused or failed at the interface: it counts as no
        witness.  Returns the votes cast (first evidence per element and
        value)."""
        if group not in self.groups:
            self.groups.append(group)
        self.returned[group] = bool(self.returned.get(group)) or bool(returned)
        cast: Dict[Key, str] = {}
        for _tag, reply_claims in _by_reply(claims):
            for claim in _bind_reply(reply_claims):
                self._record(group, claim, cast)
        return cast

    def _returned_sessions(self) -> int:
        return sum(1 for group in self.groups if self.returned.get(group, True))

    def _record(self, group: str, claim: dict, cast: Dict[Key, str]) -> None:
        if not _admissible(claim):
            if claim["element"] == "edge" and claim.get("kind") != "concept_arrow":
                key, _value = _decode(claim)
                slot = self.undecided.setdefault(key, {"groups": [], "kinds": [], "statuses": []})
                for name, item in (("groups", group), ("kinds", claim.get("kind")),
                                   ("statuses", claim.get("status"))):
                    if item is not None and item not in slot[name]:
                        slot[name].append(item)
            return
        key, value = _decode(claim)
        if claim["polarity"] == "negate":
            value = "absent"
        self.votes[key][group].add(value)
        slot = (key, value, group)
        if slot not in self.evidence:
            self.evidence[slot] = claim["quote"]
        cast.setdefault(key, value)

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
            info.update(grade="D", stated=sum(len(stated) for stated in by_group.values()),
                        values={value: sorted(g for g, stated in by_group.items() if value in stated)
                                for value in sorted(values)})
            return info                                   # a contradiction outranks all
        value = next(iter(values))
        agree = len(by_group)
        info.update(value=value, agree=agree, stated=agree)
        if agree >= 3 and key in self.behavioural:
            bound = "A"
        elif self._returned_sessions() >= 3 and agree >= 2:
            bound = "B"
        else:
            bound = "C"
        info["grade"] = bound
        if SPEAKER in key:
            # "me" of two sessions is not known to be one component: never A or B
            info.update(grade="C", unbound_speaker=True, grade_if_bound=bound)
        return info

    def table(self) -> GradeTable:
        """The grade of every element, with beside the grades what they
        cannot show: the sessions, the statements left undecided, the
        evidence, and for an unnamed "me" the sessions that stated it."""
        table = GradeTable({self.name(key): self.grade(key) for key in sorted(self.votes, key=self.name)})
        table.record = {
            "sessions": self._returned_sessions(),
            "sessions_failed": len(self.groups) - self._returned_sessions(),
            "undecided": [{"edge": list(key[1:]), "kinds": list(slot["kinds"]),
                           "statuses": list(slot["statuses"]), "sessions": sorted(slot["groups"])}
                          for key, slot in sorted(self.undecided.items(), key=lambda item: self.name(item[0]))],
            "voters": [[list(key), sorted(self.votes[key])] for key in self.votes if SPEAKER in key],
            "evidence": self._evidence()}
        return table

    @staticmethod
    def name(key: Key) -> str:
        return "/".join(key)

    def _evidence(self) -> Dict[str, Dict[str, Dict[str, str]]]:
        """The first quote per element, value and session."""
        out: Dict[str, Dict[str, Dict[str, str]]] = {}
        for (key, value, group), quote in sorted(self.evidence.items(), key=lambda item: (self.name(item[0][0]), item[0][1], item[0][2])):
            out.setdefault(self.name(key), {}).setdefault(value, {})[group] = quote
        return out

    # -- sealing ------------------------------------------------------------
    def seal(self, rule: str = "AB", declare_complete: Optional[bool] = None) -> dict:
        """The sealed prediction under one fixed rule, with the evidence, the
        conflicts and the undecided statements beside it."""
        return seal_table(self.table(), rule, declare_complete)


def submit(table: Dict[str, dict], rule: str = "AB", declare_complete: Optional[bool] = None) -> dict:
    """The seal of a grade table: the same seal as ``Grader.seal`` when the
    table is the grader's own; a table that lost its record (``GradeTable``)
    cannot declare itself complete."""
    return seal_table(table, rule, declare_complete)


def coverage(table: Dict[str, dict]) -> Dict[str, int]:
    """How many graded elements there are per grade."""
    out: Dict[str, int] = {grade: 0 for grade in GRADES}
    for info in table.values():
        out[info["grade"]] += 1
    return out
