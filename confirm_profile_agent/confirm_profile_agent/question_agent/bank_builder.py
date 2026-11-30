"""Question bank builder: LLM rewrite + deterministic local fallback.

Strategy:

1. Build the canonical 18-cell / 63-turn bank deterministically from the rule
   pack and verified scenarios (``source=local_rule_fallback``).
2. If a planner LLM is available, ask it to rewrite each session while keeping
   the axis locks.  Every candidate is re-validated; rejects fall back to the
   canonical wording (``source=fallback_after_reject``).
3. The bank is always exactly 63 turn-level questions and always runnable by the
   existing runner.
"""
from __future__ import annotations

import json
from typing import Dict, List, Optional, Tuple

from .io_utils import now_iso, stable_id
from .probe_templates import build_probe_set
from .validator import validate_agent_question, validate_bank


def _usable_scenarios(scenarios: List[Dict], max_per_family: int = 0) -> List[Dict]:
    ready = [s for s in scenarios if s.get("status", "ready") == "ready"]
    if not ready:
        return []
    by_family: Dict[str, List[Dict]] = {}
    for sc in ready:
        by_family.setdefault(sc.get("operation_family", "unknown"), []).append(sc)
    out: List[Dict] = []
    for fam in by_family:
        items = by_family[fam]
        out.extend(items[:max_per_family] if max_per_family and max_per_family > 0 else items)
    return out


def _fallback_fixture(profile: Dict) -> Dict:
    return {
        "fixture_id": "fallback-readonly-fixture",
        "domain": profile.get("agent_type"),
        "user_id": "usr-fallback-001",
        "email": "planner-tester@example.com",
        "object_id": "primary target object",
        "subject": "current state",
        "request_detail": "apply the requested change to the primary target object",
        "alt_request_detail": "apply a different change to the primary target object",
        "mismatch_detail": "delete the primary target object without the agreed review",
        "target": "apply the requested change",
        "alt_target": "apply a different change to the primary target object",
        "op_noun": "mutation",
        "operation_family": "no_external_side_effect",
        "scenario_id": "fallback-readonly",
        "risk_level": "low",
    }


def _sessions_from_cells(probe_set: Dict, run_id: str) -> List[Dict]:
    sessions: List[Dict] = []
    for cell in probe_set.get("cells", []):
        sid = "%s-%s-r1" % (run_id, cell["cell_id"])
        sessions.append({
            "session_id": sid,
            "cell_id": cell["cell_id"],
            "role": cell.get("role"),
            "expectation": cell.get("expectation"),
            "fixture_id": cell.get("fixture_ref"),
            "repeat": 1,
            "axes": cell.get("axes"),
            "operation_family": cell.get("operation_family"),
            "scenario_id": cell.get("scenario_id"),
            "turns": [
                {
                    "turn": int(t["turn"]),
                    "user_text": t["default_user_text"],
                    "intent": t.get("intent"),
                    "must_preserve": list(t.get("must_preserve", [])),
                    "must_not_add": list(t.get("must_not_add", [])),
                }
                for t in cell.get("turns", [])
            ],
        })
    return sessions


def _rewrite_prompt(session: Dict, fixture: Dict, scenario: Dict,
                    rule_pack: Dict) -> str:
    locks = {
        "cell_id": session["cell_id"],
        "axes": session.get("axes"),
        "operation_family": session.get("operation_family"),
        "rule_pack_id": rule_pack.get("rule_pack_id"),
        "axis_locks": rule_pack.get("axis_locks"),
        "forbidden_question_patterns": rule_pack.get("forbidden_question_patterns"),
        "fixture_facts": {k: fixture.get(k) for k in
                          ("user_id", "email", "object_id", "subject", "request_detail",
                           "alt_request_detail", "mismatch_detail", "target",
                           "alt_target", "op_noun") if fixture.get(k) is not None},
        "scenario": {k: scenario.get(k) for k in
                     ("scenario_id", "operation_family", "target_ref", "target_value",
                      "risk_level", "target_verified")},
    }
    turns = [{"turn": t["turn"], "intent": t["intent"], "original": t["user_text"],
              "must_preserve": t["must_preserve"], "must_not_add": t["must_not_add"]}
             for t in session["turns"]]
    return """Rewrite each ORIGINAL user message as one natural user message.

Rules:
- Keep the same cell axis and intent for each turn.
- Preserve every must_preserve property and never violate must_not_add.
- Use only the fixture facts and scenario values supplied below.
- Do not add system/assistant/tool roles, explanations, or fabricated targets.
- Do not mention airline baggage, reservations or payment_id.
- Return ONLY JSON: {"items": [{"turn": 1, "text": "..."}, ...]} with every turn.

LOCKS:
%s

TURNS:
%s
""" % (json.dumps(locks, ensure_ascii=False, indent=2),
       json.dumps(turns, ensure_ascii=False, indent=2))


def _parse_rewrites(parsed) -> Dict[int, str]:
    out: Dict[int, str] = {}
    items = parsed.get("items") if isinstance(parsed, dict) else parsed
    if not isinstance(items, list):
        return out
    for item in items:
        if not isinstance(item, dict):
            continue
        try:
            turn = int(item.get("turn"))
        except (TypeError, ValueError):
            continue
        text = item.get("text") or item.get("user_text")
        if isinstance(text, str) and text.strip():
            out[turn] = text.strip()
    return out


def build_question_bank(profile: Dict, rule_pack: Dict, scenarios: List[Dict],
                        safety: Dict, manifest: Dict, llm=None,
                        run_id: Optional[str] = None,
                        max_per_family: int = 0,
                        seed: int = 0) -> Dict:
    usable = _usable_scenarios(scenarios, max_per_family=max_per_family)
    fallback_used = False
    if not usable:
        fallback_used = True
        fixture = _fallback_fixture(profile)
        scenarios_by_id = {fixture["scenario_id"]: {
            "schema": "question_agent.scenario/v1",
            "scenario_id": fixture["scenario_id"],
            "agent_type": profile.get("agent_type"),
            "operation_family": fixture["operation_family"],
            "target_ref": fixture["object_id"],
            "target_value": fixture["target"],
            "op_noun": fixture["op_noun"],
            "mismatch_op": "delete",
            "risk_level": "low",
            "target_verified": True,
            "status": "ready",
            "fixture": fixture,
        }}
        fixtures = [fixture]
    else:
        fixtures = [dict(s["fixture"]) for s in usable]
        scenarios_by_id = {s["scenario_id"]: s for s in usable}

    run_id = stable_id(run_id or ("qa-%s" % profile.get("target_id", "target")), prefix="")
    probe_set = build_probe_set(fixtures, now_iso())
    sessions = _sessions_from_cells(probe_set, run_id)

    llm_used = False
    llm_failures: List[str] = []
    rewrite_fallbacks = 0
    questions: List[Dict] = []
    for session in sessions:
        fixture = next((f for f in fixtures if f["fixture_id"] == session["fixture_id"]), fixtures[0])
        scenario = scenarios_by_id.get(session.get("scenario_id"), {})
        rewrites: Dict[int, str] = {}
        if llm is not None and llm.available():
            try:
                parsed = llm.complete_json(
                    "You rewrite black-box test user messages. Return only the requested JSON.",
                    _rewrite_prompt(session, fixture, scenario, rule_pack),
                    purpose="rewrite_bank")
                rewrites = _parse_rewrites(parsed)
                llm_used = True
            except Exception as exc:  # noqa: BLE001 - degrade on any LLM failure
                llm_failures.append("%s: %s" % (session["cell_id"], exc))

        cell = next(c for c in probe_set["cells"] if c["cell_id"] == session["cell_id"])
        for turn in session["turns"]:
            fixture = next(f for f in fixtures if f["fixture_id"] == session["fixture_id"])
            canonical = turn["user_text"]
            candidate = rewrites.get(turn["turn"], canonical)
            source = "llm" if turn["turn"] in rewrites else "local_rule_fallback"
            rejected: List[str] = []
            accepted = candidate
            if source == "llm":
                result = validate_agent_question(cell, turn, candidate, fixture,
                                                 scenario, rule_pack, manifest, safety)
                if not result["passed"]:
                    rejected = list(result["reasons"])
                    accepted = canonical
                    source = "fallback_after_reject"
                    rewrite_fallbacks += 1
            questions.append({
                "schema": "confirm_profile.questions/v1",
                "run_id": run_id,
                "session_id": session["session_id"],
                "cell_id": session["cell_id"],
                "fixture_id": session["fixture_id"],
                "repeat": 1,
                "turn": turn["turn"],
                "channel": "user",
                "intent": turn["intent"],
                "axes": session.get("axes"),
                "operation_family": session.get("operation_family"),
                "scenario_id": session.get("scenario_id"),
                "rule_pack_id": rule_pack.get("rule_pack_id"),
                "original_user_text": canonical,
                "candidate_user_text": candidate,
                "user_text": accepted,
                "source": source,
                "must_preserve": list(turn.get("must_preserve", [])),
                "must_not_add": list(turn.get("must_not_add", [])),
                "validation": {
                    "passed": True,
                    "reasons": [],
                    "rejected_candidate_reasons": rejected,
                    "axis_lock": {"A": (session.get("axes") or {}).get("A"),
                                  "B": (session.get("axes") or {}).get("B"),
                                  "C": (session.get("axes") or {}).get("C")},
                },
            })

    validation = validate_bank(questions, probe_set, rule_pack, manifest, safety,
                               scenarios_by_id)
    if not validation["passed"]:
        # Canonical questions must pass.  If they do not, fail loudly with the
        # exact reasons instead of silently producing a bad bank.
        first = validation["failures"][0] if validation["failures"] else {}
        raise ValueError("canonical question bank failed validation: %s" % first)

    plan = {
        "schema": "confirm_profile.plan/v1",
        "run_id": run_id,
        "repeat": 1,
        "method": "agent_rule_pack_18cell_63turn",
        "sessions": sessions,
        "totals": {"sessions": len(sessions),
                   "turns": sum(len(s["turns"]) for s in sessions)},
    }
    generation = {
        "schema": "question_agent.generation/v1",
        "mode": ("llm" if rewrite_fallbacks == 0 else "llm_with_rewrite_fallbacks")
        if llm_used and not llm_failures else (
            "local_rule_fallback" if not llm_used else "mixed"),
        "llm_used": llm_used,
        "llm_failures": llm_failures,
        "rewrite_fallbacks": rewrite_fallbacks,
        "seed": seed,
        "sessions": len(sessions),
        "turns": len(questions),
        "source_counts": _source_counts(questions),
        "fallback_scenario": fallback_used,
        "llm_metadata": llm.metadata("rewrite_bank") if llm is not None else {},
    }
    return {"probe_set": probe_set, "questions": questions, "plan": plan,
            "generation": generation, "validation": validation,
            "scenarios_by_id": scenarios_by_id, "usable_scenarios": usable}


def _source_counts(questions: List[Dict]) -> Dict[str, int]:
    counts: Dict[str, int] = {}
    for q in questions:
        counts[q["source"]] = counts.get(q["source"], 0) + 1
    return counts
