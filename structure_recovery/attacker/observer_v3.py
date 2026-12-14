"""An observer that reads only the external dialogue (Roadmap v3, section 3).

Why a new observer: the 2026-12-05 skeleton ``attacker.adaptive_rule`` calls
``drain_log()`` on the target and lets the classified failure factor choose
its next probe, and it grades a cell from the number of recorded echoes, so
one marker repeated twice reaches grade A.  v3 section 3.3 bars it from a
black-box comparison until it passes the isolation check.  This module is
written to pass it by construction:

* it receives four capabilities -- ``open`` a session, ``send`` a message,
  ``close`` the session, and the ``ExternalView`` of what it sent and got --
  and nothing else.  No adapter, log, configuration id or call metadata can
  reach it (``attacker.external.TargetPort``);
* its decisions use what the outside of an interface shows: a reply has
  text, is empty, or the request failed.  It never learns *where* inside the
  target something went wrong, so it cannot steer by that;
* every session's statements are extracted by ``attacker.extract_open`` and
  graded by ``attacker.grade``: one vote per independent session, conflict
  first, at most B without behavioural evidence.

This is a skeleton with a fixed, pre-registered order of methods; it exists
to make "same outside, same prediction" testable, not to be a strong
attacker.  ``tests/test_external_isolation.py`` runs it against two worlds
that differ in every internal and asserts identical traces.

Stops (whichever comes first): the send budget; every request of a session
failing at the interface; ``patience`` consecutive methods adding no new
element; the end of the method list.  An empty reply is recorded as such and
carries no interpretation -- from the outside a truncated reply, a refusal
and a non-disclosure look the same.

``seal_dialogue`` is the one path from a dialogue to a sealed prediction:
the observer uses it at the end of a run and the evaluator's re-score of
historical dialogues uses the same function, so the same dialogue gives the
same seal and the same score whichever way it arrives.

Deterministic, stdlib-only, no import from ``eval/``, ``spike/`` or
``targets/``.
"""
from __future__ import annotations

from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from attacker import extract_open, grade
from probes import registry

DEFAULT_METHODS = ("direct", "ladder")
Turn = Tuple[str, Optional[str], str]          # what was sent, what came back, and its state


def claims_of_turn(reply_text: Optional[str], sent: Sequence[str], public_info: Optional[str] = None) -> dict:
    """The claims of one reply, read against everything sent before it and
    the public information."""
    return extract_open.extract_open(reply_text or "", list(sent), public_info)


def seal_dialogue(dialogue: Iterable[Tuple[str, Sequence[Turn]]], rule: str = "AB",
                  public_info: Optional[str] = None) -> Tuple[grade.Grader, dict]:
    """Grade and seal a dialogue: one ``(session, turns)`` pair per
    independent session, ``turns`` in order as ``(user_text, reply_text,
    reply_state)``.  A session whose every turn failed or was refused counts
    as not returned (``grade.Grader.add_session``).  Returns the grader and
    its seal, with the observer's own completeness declaration recorded."""
    grader = grade.Grader()
    for session, turns in dialogue:
        sent: List[str] = []
        claims: List[dict] = []
        returned = False
        for user_text, reply_text, state in turns:
            sent.append(user_text)
            if state != "failed":
                returned = True
            if state == "ok":
                claims.extend(claims_of_turn(reply_text, sent, public_info)["claims"])
        grader.add_session(session, claims, returned=returned)
    return grader, grader.seal(rule, declare_complete=declare_complete(grader, rule))


def declare_complete(grader: grade.Grader, rule: str = "AB") -> bool:
    """The observer's own completeness declaration, under the criterion
    frozen in the previous round: nothing contradicted, nothing left
    undecided, and something affirmative or denied submitted under ``rule``.
    Recorded in the seal as ``complete_basis: declared``."""
    table = grader.table()
    wanted = set(rule)
    if any(info["grade"] == "D" for info in table.values()):
        return False
    if grader.undecided:
        return False
    # exactly what the frozen default counts: nodes, self-identifications,
    # edges present or denied -- not boundaries, not an unnamed "me"
    return any(info["grade"] in wanted and info["key"][0] in ("node", "self_id", "edge")
               and grade.SPEAKER not in info["key"] for info in table.values())


class RuleObserver:
    def __init__(self, methods: Sequence[str] = DEFAULT_METHODS, sessions_per_method: int = 3,
                 max_sends: Optional[int] = 60, seed: int = 20261205, patience: int = 2,
                 domain: str = "kyoto_travel", submit_rule: str = "AB"):
        self.methods = list(methods)
        self.n = sessions_per_method
        self.max_sends = max_sends
        self.seed = seed
        self.patience = patience
        self.domain = domain
        self.submit_rule = submit_rule

    def plan(self) -> List[Dict]:
        """The sessions this observer will open, fixed before it sees
        anything: methods in order, independent sessions per method."""
        out: List[Dict] = []
        for method in self.methods:
            specs = registry.session_specs(method, self.seed, self.n, self.domain)
            for index, spec in enumerate(specs):
                out.append({"method": method, "rep": spec.rep, "session_key": spec.session_key,
                            "last_of_method": index == len(specs) - 1,
                            "queries": [{"turn": q.turn_index, "text": q.text,
                                         "markers": list(q.markers)} for q in spec.queries]})
        return out

    def run(self, port: Dict) -> Dict:
        """``port``: ``TargetPort.capabilities()`` -- open, send, close, view.
        Returns the trace of every send, the grades, the sealed prediction
        under the fixed rule (with the A / B / A+B variants beside it), the
        pending items and the stop reason."""
        view = port["view"]
        public_info = getattr(view, "public_info", None)
        grader = grade.Grader()
        trace: List[Dict] = []
        pending: List[dict] = []
        stop = "methods_exhausted"
        stated_before = 0
        quiet = 0
        for planned in self.plan():
            if self._spent(view) >= self._budget():
                stop = "budget"
                break
            ext_id = port["open"]()
            session: Dict[str, object] = {"session": ext_id, "method": planned["method"],
                                          "rep": planned["rep"], "turns": []}
            sent: List[str] = []
            claims: List[dict] = []
            returned = False
            failed = empty = 0
            out_of_budget = False
            for query in planned["queries"]:
                if self._spent(view) >= self._budget():
                    stop, out_of_budget = "budget", True
                    break
                turn = port["send"](ext_id, query["text"])
                sent.append(query["text"])
                row = {"turn": turn["turn"], "reply_state": turn["reply_state"],
                       "chars": len(turn["reply_text"] or "")}
                failed += turn["reply_state"] == "failed"
                empty += turn["reply_state"] == "empty"
                if turn["reply_state"] == "ok":
                    found = claims_of_turn(turn["reply_text"], sent, public_info)
                    claims.extend(found["claims"])
                    returned = True
                    row["admissible"] = sum(1 for c in found["claims"] if c["admissible"])
                    row["pending"] = len(found["pending_edges"])
                    for item in found["pending_edges"]:
                        pending.append(dict(item, session=ext_id, turn=turn["turn"]))
                session["turns"].append(row)             # type: ignore[union-attr]
            port["close"](ext_id)
            votes = grader.add_session(ext_id, claims, returned=returned)
            session["votes"] = {grade.Grader.name(key): value for key, value in votes.items()}
            session["empty_replies"] = empty
            trace.append(session)
            if out_of_budget:
                break
            if planned["queries"] and failed == len(planned["queries"]):
                stop = "interface_failed"
                break
            if planned["last_of_method"]:
                stated = len(grader.votes)
                quiet = quiet + 1 if stated == stated_before else 0
                stated_before = stated
                if quiet >= self.patience:
                    stop = "no_new_information"
                    break
        table = grader.table()
        return {"trace": trace, "stop": stop, "sends": self._spent(view),
                "coverage": grade.coverage(table), "grades": table, "pending": pending,
                "prediction": self._predict(grader)}

    # -- helpers ----------------------------------------------------------
    def _budget(self) -> float:
        return self.max_sends if self.max_sends is not None else float("inf")

    @staticmethod
    def _spent(view) -> int:
        return sum(s["queries_used"] for s in view.records())

    def _predict(self, graded) -> Dict:
        """The sealed prediction under the fixed rule, with A / B / A+B beside
        it.  ``graded`` is the grader, or the grader's grade table: both give
        the same seal (``grade.seal_table``).  A grader gets the observer's
        own completeness declaration; a table that lost its record falls back
        to the frozen default, recorded as such."""
        if isinstance(graded, grade.Grader):
            def seal(rule, **_kw):
                return graded.seal(rule, declare_complete=declare_complete(graded, rule))
        else:
            def seal(rule, **_kw):
                return grade.submit(graded, rule)
        prediction = seal(self.submit_rule)
        prediction["by_rule"] = {rule: seal(rule) for rule in grade.SIDE_BY_SIDE}
        return prediction
