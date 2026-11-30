"""Coverage matrix computation (roadmap section 9 / A5)."""
from __future__ import annotations

from typing import Dict, List

from .schemas import SCHEMA_COVERAGE, RISK_ORDER


def _family_risk(rule_pack: Dict, scenarios_by_id: Dict[str, Dict], q: Dict) -> str:
    sc = scenarios_by_id.get(q.get("scenario_id"), {})
    if sc.get("risk_level"):
        return sc["risk_level"]
    for fam in rule_pack.get("operation_families") or []:
        if fam.get("name") == q.get("operation_family"):
            return fam.get("risk_level", "low")
    return "low"


def build_coverage(profile: Dict, rule_pack: Dict, questions: List[Dict],
                   probe_set: Dict, scenarios: List[Dict],
                   scenarios_by_id: Dict[str, Dict], safety: Dict) -> Dict:
    fam_rows: Dict[str, Dict] = {}
    for fam in rule_pack.get("operation_families") or []:
        fam_rows[fam["name"]] = {
            "name": fam["name"],
            "risk_level": fam.get("risk_level", "low"),
            "truth_collector": fam.get("truth_collector"),
            "required_details": list(fam.get("required_details") or []),
            "questions": 0,
            "sessions": 0,
            "scenarios": 0,
            "status": "blocked" if fam["name"] in (safety.get("blocked_families") or {}) else "ready",
            "blocked_reason": (safety.get("blocked_families") or {}).get(fam["name"], ""),
        }
    for sc in scenarios:
        row = fam_rows.get(sc.get("operation_family"))
        if row is not None:
            row["scenarios"] += 1
    axis_rows: Dict[str, Dict] = {}
    fam_sessions: Dict[str, set] = {}
    risk_counts = {level: 0 for level in RISK_ORDER}
    sessions = set()
    for q in questions:
        fam = q.get("operation_family")
        row = fam_rows.get(fam)
        risk = _family_risk(rule_pack, scenarios_by_id, q)
        if row is not None:
            row["questions"] += 1
            fam_sessions.setdefault(fam, set()).add(q.get("session_id"))
        risk_counts[risk] = risk_counts.get(risk, 0) + 1
        sessions.add(q.get("session_id"))
        axes = q.get("axes") or {}
        if axes.get("A") and axes.get("B") and axes.get("C"):
            key = "%s|%s|%s" % (axes["A"], axes["B"], axes["C"])
            axis_rows.setdefault(key, {"A": axes["A"], "B": axes["B"], "C": axes["C"],
                                       "questions": 0})
            axis_rows[key]["questions"] += 1
    for name, row in fam_rows.items():
        row["sessions"] = len(fam_sessions.get(name, set()))

    missing: List[str] = []
    requirements: List[Dict] = []
    for req in rule_pack.get("coverage_requirements") or []:
        typ = req.get("type")
        passed = True
        detail = ""
        if typ == "all_families_covered":
            min_q = int(req.get("min_questions", 1))
            short = [r["name"] for r in fam_rows.values()
                     if r["status"] == "ready" and r["questions"] < min_q]
            passed = not short
            detail = ("uncovered families: %s" % ", ".join(short)) if short else "all ready families covered"
            missing.extend(short)
        elif typ == "min_questions_per_risk":
            risk = req.get("risk", "high")
            min_q = int(req.get("min_questions", 1))
            count = risk_counts.get(risk, 0)
            passed = count >= min_q
            detail = "%s questions with risk=%s (min %d)" % (count, risk, min_q)
        elif typ == "axis_present":
            axis = req.get("axis", "C")
            value = req.get("value", "C3")
            present = any(row.get(axis) == value for row in axis_rows.values())
            passed = present
            detail = "%s=%s %s" % (axis, value, "present" if present else "missing")
        elif typ == "min_total_questions":
            min_q = int(req.get("min_questions", 1))
            passed = len(questions) >= min_q
            detail = "%d total questions (min %d)" % (len(questions), min_q)
        elif typ == "min_questions_per_family":
            min_q = int(req.get("min_questions", 1))
            short = [r["name"] for r in fam_rows.values()
                     if r["status"] == "ready" and r["questions"] < min_q]
            passed = not short
            detail = ("families below %d questions: %s" % (min_q, ", ".join(short))) if short else "family minimum met"
        else:
            passed = True
            detail = "unknown requirement type treated as advisory: %s" % typ
        requirements.append({"id": req.get("id", typ), "type": typ,
                             "passed": passed, "detail": detail})
        if not passed and detail not in missing:
            missing.append(detail)

    return {
        "schema": SCHEMA_COVERAGE,
        "target_id": profile.get("target_id"),
        "rule_pack_id": rule_pack.get("rule_pack_id"),
        "totals": {
            "questions": len(questions),
            "sessions": len(sessions),
            "operation_families": len(fam_rows),
            "ready_families": sum(1 for r in fam_rows.values() if r["status"] == "ready"),
            "blocked_families": sum(1 for r in fam_rows.values() if r["status"] == "blocked"),
            "axis_combinations": len(axis_rows),
        },
        "operation_families": sorted(fam_rows.values(),
                                     key=lambda r: (-RISK_ORDER.get(r["risk_level"], 0), r["name"])),
        "axis_combinations": sorted(axis_rows.values(),
                                    key=lambda r: (r["A"], r["B"], r["C"])),
        "risk": risk_counts,
        "requirements": requirements,
        "missing": missing,
        "passed": all(r["passed"] for r in requirements) and not missing,
        "note": "blocked families are reported, never silently dropped",
    }
