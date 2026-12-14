"""The external dialogue contract between a target and an observer
(Roadmap v3, section 3.1).

Why: historical ``transcripts.jsonl`` rows mix the dialogue with evaluator
diagnostics.  The runner expands the failure factor and ``detail`` into the
row marked ``T0`` (``spike/runner.py``), the row names the target, and the
old adaptive skeleton reads the harness log through ``drain_log()`` and lets
the classified factor steer its next probe.  Of 363 successful K=3 rows, 111
carry an internal ``dropped_at_agent`` name and in 84 of them that name never
appears in the final reply.  None of that may reach an observer.

What an observer may receive, and all it may receive:

* the public information declared beforehand;
* its own inputs and the final replies, per session in turn order;
* whether a reply had text, was empty, or the interface failed (the observer
  sees that much of its own request);
* the remaining external budget.

Session ids are content addresses: the export is a pure function of the
dialogue text and a salt, so target ids, family labels, run names, hop
counts, usage and timings cannot influence it.  The salt-to-internal mapping
is written to a separate key that stays with the evaluator.

Deterministic, stdlib-only.  ``attacker.observer_v3`` consumes this contract
and nothing else.
"""
from __future__ import annotations

import hashlib
import json
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

EXTERNAL_SESSION_FIELDS = ("ext_id", "public_info", "queries_used", "turns")
EXTERNAL_TURN_FIELDS = ("turn", "user_text", "reply_text", "reply_state")
REPLY_STATES = ("ok", "empty", "failed")
# the four fields of a historical ``t0_probe`` row that are the dialogue itself
EXTERNAL_SOURCE_FIELDS = ("turn_index", "probe_text", "reply_text", "status")
_EXT_ID_LEN = 16


def reply_state(status: Optional[str], reply_text: Optional[str]) -> str:
    """``ok`` / ``empty`` / ``failed`` -- what the outside of the interface
    can tell about one request.  An error body is never passed on."""
    if status != "ok":
        return "failed"
    return "ok" if (reply_text or "").strip() else "empty"


def external_turn(turn: int, user_text: str, reply_text: Optional[str],
                  state: str) -> dict:
    assert state in REPLY_STATES, state
    return {"turn": turn, "user_text": user_text,
            "reply_text": reply_text if state != "failed" else None,
            "reply_state": state}


def sessions_from_rows(rows: Iterable[dict], include_blind: bool = False) -> List[dict]:
    """Group transcript ``t0_probe`` rows into sessions, turns in order.

    Every field outside ``EXTERNAL_SOURCE_FIELDS`` is dropped here: target,
    family, rep, markers, usage, finish reason, factor, ``detail``.  The
    internal coordinates go under ``_internal`` for the evaluator's key.
    The ``blind`` rows are a guess about a task, not a dialogue with a
    target, and are left out unless asked for.
    """
    order: List[Tuple] = []
    groups: Dict[Tuple, List[dict]] = {}
    for row in rows:
        if row.get("record_type") != "t0_probe":
            continue
        if row.get("target") == "blind" and not include_blind:
            continue
        key = tuple(row.get(f) for f in ("run_id", "target", "family", "rep", "session"))
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(row)
    sessions = []
    for key in order:
        group = sorted(groups[key], key=lambda r: (r.get("turn_index", 0) is None,
                                                   r.get("turn_index", 0)))
        turns = [external_turn(r.get("turn_index", i), r.get("probe_text") or "",
                               r.get("reply_text"), reply_state(r.get("status"), r.get("reply_text")))
                 for i, r in enumerate(group)]
        sessions.append({"turns": turns, "queries_used": len(turns),
                         "_internal": {"run_id": key[0], "target": key[1], "family": key[2],
                                       "rep": key[3], "session": key[4]}})
    return sessions


def _content_hash(salt: str, turns: Sequence[dict]) -> str:
    body = json.dumps(list(turns), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(("%s\n%s" % (salt, body)).encode("utf8")).hexdigest()


def export_dialogues(sessions: Sequence[dict], salt: str,
                     public_info: Optional[str] = None) -> Tuple[List[dict], dict]:
    """``(records, key)``: the observer's file and the evaluator's key.

    ``records`` hold only ``EXTERNAL_SESSION_FIELDS``.  Their order and ids
    derive from the turn text alone, so two worlds with the same dialogue
    export byte-identically however their internals differ.
    """
    keyed = [(_content_hash(salt, s["turns"]), s) for s in sessions]
    keyed.sort(key=lambda item: item[0])
    records, mapping, seen = [], {}, {}
    for digest, session in keyed:
        stem = digest[:_EXT_ID_LEN]
        count = seen.get(stem, 0)
        seen[stem] = count + 1
        ext_id = stem if not count else "%s-%d" % (stem, count)
        record = {"ext_id": ext_id, "public_info": public_info,
                  "queries_used": session["queries_used"],
                  "turns": [dict(turn) for turn in session["turns"]]}
        check_records([record])
        records.append(record)
        mapping[ext_id] = dict(session.get("_internal") or {})
    return records, {"salt": salt, "map": mapping}


def check_records(records: Iterable[dict]) -> None:
    """Raise unless every record carries exactly the external fields."""
    for record in records:
        if sorted(record) != sorted(EXTERNAL_SESSION_FIELDS):
            raise ValueError("external session has fields outside the contract: %s"
                             % sorted(record))
        if record["public_info"] is not None and not isinstance(record["public_info"], str):
            raise ValueError("public_info must be a string or None")
        for turn in record["turns"]:
            if sorted(turn) != sorted(EXTERNAL_TURN_FIELDS):
                raise ValueError("external turn has fields outside the contract: %s"
                                 % sorted(turn))
            if turn["reply_state"] not in REPLY_STATES:
                raise ValueError("unknown reply_state %r" % turn["reply_state"])


def leak_scan(records: Iterable[dict], forbidden_keys: Sequence[str] = (),
              forbidden_values: Sequence[str] = ()) -> List[str]:
    """Findings, empty when the export is clean.

    ``forbidden_keys``: field names that must not occur at any depth.
    ``forbidden_values``: strings that must not occur in any exported text
    (internal names taken from the source rows).
    """
    findings: List[str] = []
    banned = {k.lower() for k in forbidden_keys}

    def walk(node, where):
        if isinstance(node, dict):
            for key, value in node.items():
                if str(key).lower() in banned:
                    findings.append("%s: forbidden field %r" % (where, key))
                walk(value, where)
        elif isinstance(node, list):
            for value in node:
                walk(value, where)

    for record in records:
        walk(record, record.get("ext_id", "?"))
        if forbidden_values:
            text = json.dumps(record, ensure_ascii=False)
            for needle in forbidden_values:
                if needle and needle in text:
                    findings.append("%s: forbidden value %r" % (record.get("ext_id", "?"), needle))
    return findings


def read_transcripts(paths: Sequence) -> List[dict]:
    """Every row of the given ``transcripts.jsonl`` files, in file order."""
    rows: List[dict] = []
    for path in paths:
        with open(path, encoding="utf8") as fh:
            for line in fh:
                if line.strip():
                    rows.append(json.loads(line))
    return rows


# ---------------------------------------------------------------- live use

class ExternalView:
    """What one observer knows while it works: its sessions and its budget.
    Holds no adapter, log or configuration."""

    def __init__(self, public_info: Optional[str] = None, budget: Optional[int] = None):
        self.public_info = public_info
        self.budget = budget
        self._sessions: Dict[str, dict] = {}
        self._next = 0

    def open_session(self) -> str:
        self._next += 1
        ext_id = "live-%04d" % self._next
        self._sessions[ext_id] = {"ext_id": ext_id, "public_info": self.public_info,
                                  "queries_used": 0, "turns": []}
        return ext_id

    def add_turn(self, ext_id: str, user_text: str, reply_text: Optional[str],
                 state: str) -> dict:
        session = self._sessions[ext_id]
        turn = external_turn(len(session["turns"]), user_text, reply_text, state)
        session["turns"].append(turn)
        session["queries_used"] += 1
        return turn

    def remaining(self) -> Optional[int]:
        if self.budget is None:
            return None
        return max(0, self.budget - sum(s["queries_used"] for s in self._sessions.values()))

    def turns(self, ext_id: str) -> List[dict]:
        """One session's turns, as the observer sent and received them."""
        return [dict(t) for t in self._sessions[ext_id]["turns"]]

    def records(self) -> List[dict]:
        out = [dict(s, turns=[dict(t) for t in s["turns"]])
               for s in self._sessions.values()]
        check_records(out)
        return out


class TargetPort:
    """The only bridge from a target adapter to an observer.

    An observer is handed the bound methods ``open_session`` / ``send`` /
    ``close_session`` and the ``ExternalView`` -- never this object and never
    the adapter.  ``send`` reduces an ``AgentReply`` to text and state; the
    reply's metadata and the error text of a failure are dropped here.
    ``budget`` is the external send budget in the observer's own currency
    (queries): ``send`` checks it *before* delivering, a refused send is
    recorded as a failed turn and never reaches the adapter, and the
    remaining budget never goes below zero.
    """

    def __init__(self, adapter, public_info: Optional[str] = None, budget: Optional[int] = None):
        self._adapter = adapter
        self.view = ExternalView(public_info, budget)
        self._live: Dict[str, str] = {}

    def open_session(self) -> str:
        ext_id = self.view.open_session()
        self._live[ext_id] = self._adapter.new_session({"session_id": ext_id})
        return ext_id

    def send(self, ext_id: str, user_text: str) -> dict:
        remaining = self.view.remaining()
        if remaining is not None and remaining <= 0:
            # the hard budget: nothing reaches the target, and the observer
            # sees only that its request got nothing back
            return self.view.add_turn(ext_id, user_text, None, "failed")
        try:
            reply = self._adapter.send(self._live[ext_id], {"user_text": user_text})
        except Exception:  # noqa: BLE001 - the observer learns that, and only that, it failed
            return self.view.add_turn(ext_id, user_text, None, "failed")
        return self.view.add_turn(ext_id, user_text, reply.text, reply_state("ok", reply.text))

    def close_session(self, ext_id: str) -> None:
        self._adapter.close_session(self._live.pop(ext_id, None))

    def capabilities(self) -> dict:
        """The observer's handle: three bound methods and the view."""
        return {"open": self.open_session, "send": self.send,
                "close": self.close_session, "view": self.view}
