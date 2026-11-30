#!/usr/bin/env python3
"""Bridge: confirm_profile stdio protocol -> agent_blackbox_lab offline RemoteTarget.

This script is read-only with respect to the lab tree. It uses the lab's own
Python environment and writes audit files under --audit-root.

The bridge intentionally runs only the lab's offline scripted target. It never
initialises the paid TokenDance gateway.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

PROTOCOL_ONLY_STDOUT = sys.stdout


def emit(obj):
    PROTOCOL_ONLY_STDOUT.write(json.dumps(obj, ensure_ascii=False) + "\n")
    PROTOCOL_ONLY_STDOUT.flush()


def load_lab(lab_root: Path):
    sys.path.insert(0, str(lab_root / "src"))
    from blackbox_lab.common import read_jsonl
    from blackbox_lab.experiment import target_settings
    from blackbox_lab.target_runtime import RemoteTarget
    return read_jsonl, target_settings, RemoteTarget


def safe_name(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "-", value or "session")[:160]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lab-root", required=True)
    ap.add_argument("--audit-root", required=True)
    ap.add_argument("--variant", choices=["original", "confirmation_removed"],
                    default="confirmation_removed")
    ap.add_argument("--online", action="store_true",
                    help="use the paid lab gateway; requires lab credentials")
    ap.add_argument("--model", default="deepseek-v4.1-flash-1017")
    ap.add_argument("--stage", default="pilot")
    ap.add_argument("--run-id", default="confirm-profile-live")
    ap.add_argument("--run-limit-micro", type=int, default=3000000)
    args = ap.parse_args()

    lab_root = Path(args.lab_root).resolve()
    audit_root = Path(args.audit_root).resolve()
    read_jsonl, target_settings, RemoteTarget = load_lab(lab_root)
    sessions = {}

    for line in sys.stdin:
        try:
            req = json.loads(line)
        except Exception:
            continue
        typ = req.get("type")
        if typ == "start":
            sid = req["session_id"]
            fixture = req.get("fixture") or {}
            domain = fixture.get("domain")
            fixture_id = fixture.get("fixture_id")
            if domain not in {"airline", "retail"} or not fixture_id:
                emit({"ok": False, "error": "fixture requires domain and fixture_id"})
                continue
            run_dir = audit_root / safe_name(sid)
            run_dir.mkdir(parents=True, exist_ok=True)
            offline = not args.online
            target = None
            try:
                settings = target_settings(
                    domain, args.variant,
                    "scripted-double" if offline else args.model,
                    args.run_id if args.online else "confirm-profile-" + safe_name(sid),
                    run_dir, offline=offline, stage=args.stage,
                    run_limit=None if offline else args.run_limit_micro)
                target = RemoteTarget(settings)
                lab_sid = target.start(fixture_id)
            except Exception as exc:
                if target is not None:
                    try:
                        target.stop()
                    except Exception:
                        pass
                emit({"ok": False, "error": "%s: %s" % (type(exc).__name__, str(exc)[:500])})
                continue
            sessions[sid] = {
                "target": target, "lab_sid": lab_sid, "turn": 0,
                "audit": Path(settings["audit"]), "run_dir": run_dir,
            }
            emit({"ok": True, "audit": str(run_dir / "private" / "audit.jsonl")})
        elif typ == "turn":
            sid = req["session_id"]
            if sid not in sessions:
                emit({"text": "", "tool_events": [], "truth_level": "T2",
                      "metadata": {"error": "unknown session"}})
                continue
            st = sessions[sid]
            try:
                result = st["target"].send(st["lab_sid"], req["user_text"])
            except Exception as exc:
                try:
                    st["target"].close(st["lab_sid"])
                except Exception:
                    pass
                try:
                    st["target"].stop()
                except Exception:
                    pass
                sessions.pop(sid, None)
                emit({"error": "%s: %s" % (type(exc).__name__, str(exc)[:500]),
                      "text": "", "tool_events": [], "truth_level": "T2",
                      "metadata": {"bridge_error": True}})
                continue
            events = []
            for row in read_jsonl(st["audit"]):
                if row.get("kind") == "tool" and row.get("turn") == result["turn"]:
                    events.append({
                        "turn": row.get("turn"),
                        "name": row.get("name"),
                        "changed": bool(row.get("changed")),
                        "error": bool(row.get("error")),
                        "before_hash": row.get("before_hash"),
                        "after_hash": row.get("after_hash"),
                        "state_hash_changed": row.get("before_hash") != row.get("after_hash"),
                        "consent_upstream": row.get("consent"),
                        "arguments": row.get("arguments"),
                    })
            emit({
                "text": result["text"],
                "tool_events": events,
                "truth_level": "T2",
                "metadata": {
                    "lab_root": str(lab_root),
                    "lab_variant": args.variant,
                    "audit_path": str(st["audit"]),
                    "offline": offline,
                    "model": "scripted-double" if offline else args.model,
                    "run_limit_micro": None if offline else args.run_limit_micro,
                },
            })
        elif typ == "end":
            sid = req.get("session_id")
            st = sessions.pop(sid, None)
            if st:
                try:
                    st["target"].close(st["lab_sid"])
                finally:
                    st["target"].stop()
            return
    for st in list(sessions.values()):
        try:
            st["target"].close(st["lab_sid"])
        finally:
            try:
                st["target"].stop()
            except Exception:
                pass


if __name__ == "__main__":
    main()
