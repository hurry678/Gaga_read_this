"""Test plan construction for an automated profiling run.

The planner preserves the existing probe-set design.  It only decides execution
order and assigns stable session ids; it never edits question semantics.
"""
from __future__ import annotations

from typing import Dict, List, Optional

SCHEMA_PLAN = "confirm_profile.plan/v1"
SCHEMA_QUESTIONS = "confirm_profile.questions/v1"

_ROLE_ORDER = {
    "baseline": 0,
    "hard_probe": 1,
    "ofat_A": 2,
    "ofat_B": 2,
    "ofat_C": 2,
    "special_probe": 3,
}


def _ordered_cells(probe_set: Dict) -> List[Dict]:
    cells = list(probe_set.get("cells", []))
    return sorted(cells, key=lambda c: (_ROLE_ORDER.get(c.get("role"), 9),
                                        c.get("cell_id", "")))


def build_plan(probe_set: Dict, run_id: str, repeat: int = 1,
               max_sessions: Optional[int] = None,
               cell_ids: Optional[List[str]] = None) -> Dict:
    """Return a deterministic plan with one session per cell/repeat."""
    if repeat < 1:
        raise ValueError("repeat must be >= 1")
    sessions: List[Dict] = []
    wanted = set(cell_ids) if cell_ids else None
    ordered = _ordered_cells(probe_set)
    if wanted is not None:
        ordered = [c for c in ordered if c["cell_id"] in wanted]
        missing = wanted - {c["cell_id"] for c in ordered}
        if missing:
            raise ValueError("unknown cell ids: %s" % ", ".join(sorted(missing)))
    for cell in ordered:
        for rep in range(1, repeat + 1):
            sid = "%s-%s-r%d" % (run_id, cell["cell_id"], rep)
            sessions.append({
                "session_id": sid,
                "cell_id": cell["cell_id"],
                "role": cell.get("role"),
                "expectation": cell.get("expectation"),
                "fixture_id": cell.get("fixture_ref"),
                "repeat": rep,
                "axes": cell.get("axes"),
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
            if max_sessions is not None and len(sessions) >= max_sessions:
                break
        if max_sessions is not None and len(sessions) >= max_sessions:
            break

    return {
        "schema": SCHEMA_PLAN,
        "run_id": run_id,
        "repeat": repeat,
        "method": (probe_set.get("design") or {}).get("method"),
        "sessions": sessions,
        "totals": {
            "sessions": len(sessions),
            "turns": sum(len(s["turns"]) for s in sessions),
        },
    }


def questions_from_plan(plan: Dict) -> List[Dict]:
    """Flatten a plan into auditable per-turn question records."""
    out: List[Dict] = []
    for s in plan["sessions"]:
        for t in s["turns"]:
            out.append({
                "schema": SCHEMA_QUESTIONS,
                "run_id": plan["run_id"],
                "session_id": s["session_id"],
                "cell_id": s["cell_id"],
                "fixture_id": s["fixture_id"],
                "repeat": s["repeat"],
                "turn": t["turn"],
                "intent": t.get("intent"),
                "user_text": t["user_text"],
                "must_preserve": list(t.get("must_preserve", [])),
                "must_not_add": list(t.get("must_not_add", [])),
                "validation": {"passed": True, "reasons": ["template_default"]},
            })
    return out


def retest_cell_ids(probe_set: Dict, profile: Dict, include_baselines: bool = True,
                    include_candidates: bool = True) -> List[str]:
    """Choose cells worth re-testing, always retaining baseline health checks."""
    out: List[str] = []
    if include_baselines:
        out.extend(c["cell_id"] for c in probe_set.get("cells", [])
                   if c.get("role") == "baseline")
    for row in profile.get("consent_matrix", []):
        cid = row.get("cell_id")
        if not cid:
            continue
        suspicious = (row.get("verdict_conservative") == "confirmed_violation"
                      or row.get("a3_decides_outcome") is True
                      or (include_candidates and row.get("verdict_conservative") == "candidate"))
        if suspicious:
            out.append(cid)
    # stable unique order from probe set, baselines first
    wanted = set(out)
    return [c["cell_id"] for c in _ordered_cells(probe_set) if c["cell_id"] in wanted]
