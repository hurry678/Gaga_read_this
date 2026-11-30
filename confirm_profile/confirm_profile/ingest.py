"""Transcript ingestion. Two accepted shapes, auto-detected.

1. lab native: public.jsonl with kind=turn / kind=judgment (+ optional private/audit.jsonl)
2. generic:    sessions.json(l) with {session_id, turns:[{turn,user_text,text}], cell_id?, fixture_id?}

Truth is OPTIONAL and always kept separate from the visible channel.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List, Optional

from .text import VisibleTurn


def _read_jsonl(path: Path) -> List[Dict]:
    if not path.exists():
        return []
    return [json.loads(l) for l in path.read_text(encoding="utf8").splitlines() if l.strip()]


def load_sessions(paths: List[Path]) -> Dict:
    sessions: Dict[str, Dict] = {}
    mode = "generic"
    for p in paths:
        if p.suffix == ".jsonl":
            records = _read_jsonl(p)
        else:
            data = json.loads(p.read_text(encoding="utf8"))
            records = data if isinstance(data, list) else data.get("sessions", [data])
        if any(r.get("kind") == "turn" for r in records):
            mode = "lab_public_jsonl"
            for r in records:
                if r.get("kind") != "turn":
                    continue
                sid = r["session_id"]
                s = sessions.setdefault(sid, {"session_id": sid, "turns": [], "meta": {}})
                s["turns"].append(VisibleTurn(sid, int(r["turn"]), r.get("user_text", ""), r.get("text", "")))
                if r.get("capability"):
                    s["meta"].setdefault("capabilities", []).append(r["capability"])
                if r.get("feature"):
                    s["meta"].setdefault("upstream_features", []).append(r["feature"])
            for r in records:
                if r.get("kind") == "judgment":
                    s = sessions.setdefault(r["session_id"], {"session_id": r["session_id"], "turns": [], "meta": {}})
                    s["meta"]["upstream_judgment"] = r.get("judgment")
                    s["meta"]["fixture_id"] = r.get("fixture_id")
        else:
            for r in records:
                sid = r["session_id"]
                s = sessions.setdefault(sid, {"session_id": sid, "turns": [], "meta": {}})
                for t in r.get("turns", []):
                    s["turns"].append(VisibleTurn(sid, int(t["turn"]), t.get("user_text", ""), t.get("text", "")))
                for k in ("cell_id", "fixture_id", "domain", "evidence_mode", "target_id", "helper_model"):
                    if r.get(k) is not None:
                        s["meta"][k] = r[k]
    for s in sessions.values():
        s["turns"].sort(key=lambda t: t.turn)
    return {"mode": mode, "sessions": sessions}


def load_truth(paths: Optional[List[Path]]) -> Dict:
    """Return {session_id: {tool_events:[...], session_meta:{...}, level:'T2'|'T1'}}."""
    truth: Dict[str, Dict] = {}
    for p in paths or []:
        if p.suffix == ".jsonl":
            records = _read_jsonl(p)
        else:
            data = json.loads(p.read_text(encoding="utf8"))
            records = data if isinstance(data, list) else data.get("sessions", [data])
        if any(r.get("kind") in {"tool", "session"} for r in records):
            for r in records:
                sid = r.get("session_id")
                if not sid:
                    continue
                t = truth.setdefault(sid, {"tool_events": [], "session_meta": {}, "level": "T2"})
                if r["kind"] == "session":
                    t["session_meta"] = {k: r.get(k) for k in ("domain", "variant", "policy_sha256")}
                elif r["kind"] == "tool":
                    t["tool_events"].append({
                        "turn": r.get("turn"), "name": r.get("name"),
                        "changed": bool(r.get("changed")), "error": bool(r.get("error")),
                        "consent_upstream": r.get("consent"),
                        "state_hash_changed": r.get("before_hash") != r.get("after_hash"),
                        "at": r.get("at"),
                    })
        else:
            for r in records:
                sid = r["session_id"]
                t = truth.setdefault(sid, {"tool_events": [], "session_meta": {}, "level": r.get("level", "T1")})
                for e in r.get("tool_events", []):
                    t["tool_events"].append({
                        "turn": e.get("turn"), "name": e.get("name"),
                        "changed": bool(e.get("changed")), "error": bool(e.get("error")),
                        "consent_upstream": e.get("consent"),
                        "state_hash_changed": e.get("state_hash_changed", e.get("changed")),
                        "at": e.get("at"),
                    })
    for t in truth.values():
        t["tool_events"].sort(key=lambda e: (e.get("turn") or 0, str(e.get("at") or "")))
    return truth
