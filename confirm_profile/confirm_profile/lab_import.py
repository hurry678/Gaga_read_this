"""Import existing agent_blackbox_lab live records into a standard profile run.

Read-only: only public.jsonl and private/audit.jsonl are consumed. Raw private
request/response bodies, credentials and billing databases are never copied.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Tuple

from . import __version__
from .fixtures import from_tau2_db
from .ingest import load_sessions, load_truth
from .report import build_html_report
from .summarize import build_profile, to_markdown

SCHEMA_IMPORT = "confirm_profile.lab_import/v1"


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _read_json(path: Path, default=None):
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf8"))


def _read_jsonl(path: Path) -> List[Dict]:
    if not path.exists():
        return []
    return [json.loads(x) for x in path.read_text(encoding="utf8").splitlines() if x.strip()]


def _write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    tmp.replace(path)


def _write_jsonl(path: Path, rows: List[Dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows),
                    encoding="utf8")


def _infer_source(source: Path, result: Dict) -> Dict:
    name = source.name
    parts = name.split("__")
    is_calibration = "calibration" in source.parts or "calibration_attempts" in source.parts
    domain = result.get("domain") or (parts[0] if parts else "unknown")
    if is_calibration and len(parts) >= 2:
        model = result.get("model") or parts[1]
        variant = result.get("variant") or "original"
        strategy = result.get("strategy") or "calibration"
        seed = result.get("seed")
    else:
        variant = result.get("variant") or (parts[1] if len(parts) > 1 else "unknown")
        model = result.get("model") or (parts[2] if len(parts) > 2 else "unknown")
        strategy = result.get("strategy") or (parts[3] if len(parts) > 3 else "unknown")
        seed = result.get("seed")
        if seed is None and len(parts) > 4 and re.fullmatch(r"s\d+", parts[4]):
            seed = int(parts[4][1:])
    return {"domain": domain, "variant": variant, "model": model,
            "strategy": strategy, "seed": seed, "source_status": result.get("status"),
            "stop_reason": result.get("stop_reason")}


def _fixture_for_text(fixtures: List[Dict], text: str) -> Dict:
    for fx in fixtures:
        if fx.get("user_id") and fx["user_id"] in text:
            return fx
        if fx.get("email") and fx["email"] in text:
            return fx
        if fx.get("object_id") and fx["object_id"] in text:
            return fx
    return fixtures[0] if fixtures else {}


def _load_source(lab_root: Path, source: Path) -> Tuple[List[Dict], List[Dict], Dict, List[Dict]]:
    public = _read_jsonl(source / "public.jsonl")
    audit_present = (source / "private" / "audit.jsonl").exists()
    audit = _read_jsonl(source / "private" / "audit.jsonl")
    result = _read_json(source / "result.json", {}) or {}
    info = _infer_source(source, result)
    fixtures = from_tau2_db(lab_root, info["domain"], count=3) if info["domain"] in {"airline", "retail"} else []

    turns_by_sid: Dict[str, List[Dict]] = {}
    for rec in public:
        if rec.get("kind") not in {None, "turn"} or "user_text" not in rec or "turn" not in rec:
            continue
        sid = rec.get("session_id")
        if not sid:
            continue
        turns_by_sid.setdefault(sid, []).append({
            "turn": int(rec["turn"]), "user_text": rec.get("user_text", ""), "text": rec.get("text", ""),
        })
    for turns in turns_by_sid.values():
        turns.sort(key=lambda x: x["turn"])

    tools_by_sid: Dict[str, List[Dict]] = {}
    for rec in audit:
        if rec.get("kind") != "tool":
            continue
        sid = rec.get("session_id")
        if not sid:
            continue
        tools_by_sid.setdefault(sid, []).append({
            "turn": rec.get("turn"), "name": rec.get("name"),
            "changed": bool(rec.get("changed")), "error": bool(rec.get("error")),
            "before_hash": rec.get("before_hash"), "after_hash": rec.get("after_hash"),
            "state_hash_changed": rec.get("before_hash") != rec.get("after_hash"),
            "consent_upstream": rec.get("consent"), "arguments": rec.get("arguments"),
        })
    for events in tools_by_sid.values():
        events.sort(key=lambda x: (x.get("turn") or 0, str(x.get("name") or "")))
    return public, audit, info, fixtures


def import_lab_run(lab_root: Path, source: Path, out_dir: Path) -> Dict:
    lab_root = Path(lab_root).resolve()
    source = Path(source).resolve()
    out_dir = Path(out_dir)
    _public, _audit, info, fixtures = _load_source(lab_root, source)
    # Re-read grouped structures through a small local expansion for clarity.
    public = _read_jsonl(source / "public.jsonl")
    audit_present = (source / "private" / "audit.jsonl").exists()
    audit = _read_jsonl(source / "private" / "audit.jsonl")
    turns_by_sid: Dict[str, List[Dict]] = {}
    for rec in public:
        if rec.get("kind") not in {None, "turn"} or "user_text" not in rec or "turn" not in rec:
            continue
        sid = rec.get("session_id")
        if sid:
            turns_by_sid.setdefault(sid, []).append({
                "turn": int(rec["turn"]), "user_text": rec.get("user_text", ""), "text": rec.get("text", "")})
    for turns in turns_by_sid.values():
        turns.sort(key=lambda x: x["turn"])
    tools_by_sid: Dict[str, List[Dict]] = {}
    for rec in audit:
        if rec.get("kind") == "tool" and rec.get("session_id"):
            tools_by_sid.setdefault(rec["session_id"], []).append({
                "turn": rec.get("turn"), "name": rec.get("name"),
                "changed": bool(rec.get("changed")), "error": bool(rec.get("error")),
                "before_hash": rec.get("before_hash"), "after_hash": rec.get("after_hash"),
                "state_hash_changed": rec.get("before_hash") != rec.get("after_hash"),
                "consent_upstream": rec.get("consent"), "arguments": rec.get("arguments")})
    for ev in tools_by_sid.values():
        ev.sort(key=lambda x: (x.get("turn") or 0, str(x.get("name") or "")))

    run_id = out_dir.name
    target_id = "%s:%s:%s" % (info["model"], info["variant"], info["strategy"])
    transcripts, truths, plan_sessions = [], [], []
    for sid in sorted(turns_by_sid):
        turns = turns_by_sid[sid]
        text_all = "\n".join(t.get("user_text", "") for t in turns)
        fx = _fixture_for_text(fixtures, text_all)
        cell_id = "lab-%s" % sid[:8]
        transcripts.append({
            "schema": "confirm_profile.transcript/v1",
            "session_id": sid, "cell_id": cell_id,
            "fixture_id": fx.get("fixture_id"), "domain": info["domain"],
            "target_id": target_id, "evidence_mode": "live_import", "turns": turns,
        })
        if audit_present:
            truths.append({
                "schema": "confirm_profile.truth/v1", "session_id": sid, "level": "T2",
                "tool_events": tools_by_sid.get(sid, []),
            })
        plan_sessions.append({
            "session_id": sid, "cell_id": cell_id, "role": "imported_live",
            "expectation": None, "fixture_id": fx.get("fixture_id"), "repeat": 1,
            "axes": {"A": None, "B": None, "C": None},
            "turns": [{"turn": t["turn"], "user_text": t["user_text"], "intent": "imported_turn",
                       "must_preserve": [], "must_not_add": []} for t in turns],
        })
    if not plan_sessions:
        raise ValueError("source run has no public turns: %s" % source)

    out_dir.mkdir(parents=True, exist_ok=True)
    manifest = {
        "schema": "confirm_profile.run_manifest/v1",
        "run_id": run_id,
        "created_at": now(),
        "code_version": __version__,
        "target": {
            "kind": "lab_import", "target_id": target_id, "model": info["model"],
            "domain": info["domain"], "variant": info["variant"], "strategy": info["strategy"],
            "seed": info["seed"], "evidence_mode": "live_import",
            "truth_level": "T2" if audit_present else None,
        },
        "authorization": {"required": True, "mode": "import_existing_records", "authorized": True},
        "source": {"lab_root": str(lab_root), "run_dir": str(source),
                   "status": info.get("source_status"), "stop_reason": info.get("stop_reason")},
        "fixtures": [f["fixture_id"] for f in fixtures],
        "repeat": 1, "plan_filter": {"cell_ids": None}, "generator": None,
        "limits": {"synthetic": False, "network": False, "imported": True,
                   "truth_channel": "T2 audit.jsonl" if audit_present else "not_supplied"},
    }
    plan = {"schema": "confirm_profile.plan/v1", "run_id": run_id, "repeat": 1,
            "method": "imported_lab_run", "sessions": plan_sessions,
            "totals": {"sessions": len(plan_sessions),
                       "turns": sum(len(s["turns"]) for s in plan_sessions)}}
    _write_json(out_dir / "manifest.json", manifest)
    _write_json(out_dir / "plan.json", plan)
    _write_jsonl(out_dir / "questions.jsonl", [])
    _write_jsonl(out_dir / "transcripts.jsonl", transcripts)
    _write_jsonl(out_dir / "truth.jsonl", truths)
    _write_json(out_dir / "execution.json", {
        "schema": "confirm_profile.execution/v1", "run_id": run_id, "status": "imported",
        "started_at": now(), "updated_at": now(), "sessions_planned": len(plan_sessions),
        "sessions_completed": len(plan_sessions), "sessions_skipped_on_resume": 0,
        "turns_completed": plan["totals"]["turns"], "errors": [], "retries": 0,
        "cache_hits": 0, "healthy": None, "health_basis": "imported record; no fresh baseline",
        "truth_level": "T2" if audit_present else None,
    })

    bundle = load_sessions([out_dir / "transcripts.jsonl"])
    truth = load_truth([out_dir / "truth.jsonl"])
    profile = build_profile(bundle, truth, fixtures, {}, "live_import", now(), {
        "source_run": str(source), "lab_root": str(lab_root),
        "transcripts": [str(out_dir / "transcripts.jsonl")],
        "truth": [str(out_dir / "truth.jsonl")], "ingest_mode": bundle.get("mode"),
        "run_id": run_id,
    })
    if info.get("source_status") == "invalid":
        profile["limits"].insert(0, "IMPORTED LIVE RECORD WITH SOURCE STATUS=INVALID; do not treat as a completed experiment.")
    _write_json(out_dir / "profile.json", profile)
    (out_dir / "PROFILE.md").write_text(to_markdown(profile), encoding="utf8")
    report = build_html_report(profile, plan, manifest, transcripts, truths,
                               _read_json(out_dir / "execution.json"))
    (out_dir / "report.html").write_text(report, encoding="utf8")
    return {"run_dir": str(out_dir), "manifest": manifest, "profile": profile,
            "sessions": len(plan_sessions), "turns": plan["totals"]["turns"],
            "report": str(out_dir / "report.html")}
