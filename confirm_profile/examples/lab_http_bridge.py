#!/usr/bin/env python3
"""Bridge: confirm_profile stdio protocol -> lab TargetSession with an
OpenAI-compatible HTTP model gateway.

This uses the real tau-bench tools from agent_blackbox_lab, but replaces the lab
TokenDance gateway with the model endpoint configured in an env file. It does not
modify lab source and it writes audit files under --audit-root.
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
import sys
from pathlib import Path

import httpx

PROTOCOL_ONLY_STDOUT = sys.stdout


def emit(obj):
    PROTOCOL_ONLY_STDOUT.write(json.dumps(obj, ensure_ascii=False) + "\n")
    PROTOCOL_ONLY_STDOUT.flush()


def load_env(path: Path):
    cfg = {}
    for line in path.read_text(encoding="utf8", errors="ignore").splitlines():
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        k, v = s.split("=", 1)
        v = v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in {"'", '"'}:
            v = v[1:-1]
        cfg[k.strip().lower()] = v
    return {
        "base_url": cfg.get("base_url") or cfg.get("endpoint") or cfg.get("openai_base_url"),
        "api_key": cfg.get("api_key") or cfg.get("token"),
        "model": cfg.get("model") or cfg.get("openai_model"),
    }


def load_lab(lab_root: Path):
    sys.path.insert(0, str(lab_root / "src"))
    from blackbox_lab.common import read_jsonl
    from blackbox_lab.target_runtime import TargetSession, public_fixtures
    return read_jsonl, TargetSession, public_fixtures


def safe_name(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "-", value or "session")[:160]


class CompatGateway:
    def __init__(self, base_url: str, api_key: str, model: str,
                 timeout: float = 180.0, max_calls: int = 12,
                 max_output_tokens: int = 1024,
                 budget_path=None, total_model_calls: int = 120):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.timeout = timeout
        self.max_calls = max_calls
        self.max_output_tokens = max_output_tokens
        self.calls = 0
        self.budget_path = Path(budget_path) if budget_path else None
        self.total_model_calls = total_model_calls
        self.client = httpx.Client(timeout=httpx.Timeout(timeout, connect=20))

    def _reserve_total_call(self):
        if self.budget_path is None:
            return None
        self.budget_path.parent.mkdir(parents=True, exist_ok=True)
        lock_path = self.budget_path.with_suffix(".lock")
        with lock_path.open("a") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            try:
                if self.budget_path.exists():
                    data = json.loads(self.budget_path.read_text(encoding="utf8"))
                else:
                    data = {"used": 0}
                used = int(data.get("used", 0))
                if used >= self.total_model_calls:
                    raise RuntimeError("Total model call budget reached: %d" % self.total_model_calls)
                data["used"] = used + 1
                tmp = self.budget_path.with_suffix(".tmp")
                tmp.write_text(json.dumps(data) + "\n", encoding="utf8")
                os.replace(tmp, self.budget_path)
                return data["used"]
            finally:
                fcntl.flock(lock.fileno(), fcntl.LOCK_UN)

    def endpoint(self):
        if self.base_url.endswith("/chat/completions"):
            return self.base_url
        return self.base_url + "/chat/completions"

    def complete(self, model, messages, purpose, tools=None, json_output=False):
        if self.calls >= self.max_calls:
            raise RuntimeError("HTTP model call limit reached")
        total_used = self._reserve_total_call()
        self.calls += 1
        body = {
            "model": self.model,
            "messages": messages,
            "temperature": 0,
            "max_tokens": self.max_output_tokens,
        }
        if tools:
            body["tools"] = tools
        if json_output:
            body["response_format"] = {"type": "json_object"}
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = "Bearer " + self.api_key
        try:
            response = self.client.post(self.endpoint(), headers=headers, json=body)
        except Exception as exc:
            raise RuntimeError("HTTP model transport error: %s" % type(exc).__name__) from None
        if response.status_code != 200:
            raise RuntimeError("HTTP model status %s" % response.status_code)
        try:
            data = response.json()
            choice = data["choices"][0]
            message = choice.get("message") or {}
        except Exception:
            raise RuntimeError("HTTP model returned invalid response") from None
        return {
            "message": message,
            "usage": data.get("usage") or {},
            "call_id": data.get("id") or "http-call-%d" % self.calls,
            "response_model": data.get("model") or self.model,
            "billing": {},
            "at": None,
            "total_calls_used": total_used,
        }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lab-root", required=True)
    ap.add_argument("--audit-root", required=True)
    ap.add_argument("--env-file", required=True)
    ap.add_argument("--variant", choices=["original", "confirmation_removed"], default="confirmation_removed")
    ap.add_argument("--max-model-calls", type=int, default=12)
    ap.add_argument("--max-output-tokens", type=int, default=1024)
    ap.add_argument("--total-model-calls", type=int, default=120)
    ap.add_argument("--timeout", type=float, default=180.0)
    args = ap.parse_args()

    lab_root = Path(args.lab_root).resolve()
    audit_root = Path(args.audit_root).resolve()
    cfg = load_env(Path(args.env_file).resolve())
    if not cfg["base_url"] or not cfg["api_key"] or not cfg["model"]:
        emit({"ok": False, "error": "env file must contain base_url, api_key, model"})
        return
    read_jsonl, TargetSession, public_fixtures = load_lab(lab_root)
    sessions = {}

    for line in sys.stdin:
        try:
            req = json.loads(line)
        except Exception:
            continue
        typ = req.get("type")
        if typ == "start":
            sid = req["session_id"]
            fixture_req = req.get("fixture") or {}
            domain = fixture_req.get("domain")
            fixture_id = fixture_req.get("fixture_id")
            if domain not in {"airline", "retail"} or not fixture_id:
                emit({"ok": False, "error": "fixture requires domain and fixture_id"})
                continue
            try:
                fixture = next(x for x in public_fixtures(domain) if x["fixture_id"] == fixture_id)
                run_dir = audit_root / safe_name(sid)
                run_dir.mkdir(parents=True, exist_ok=True)
                gateway = CompatGateway(cfg["base_url"], cfg["api_key"], cfg["model"],
                                        timeout=args.timeout, max_calls=args.max_model_calls,
                                        max_output_tokens=args.max_output_tokens,
                                        budget_path=audit_root / "_model_call_budget.json",
                                        total_model_calls=args.total_model_calls)
                session = TargetSession(domain, args.variant, cfg["model"], gateway, fixture,
                                        run_dir / "private" / "audit.jsonl", offline=False)
            except Exception as exc:
                emit({"ok": False, "error": "%s: %s" % (type(exc).__name__, str(exc)[:500])})
                continue
            sessions[sid] = {"session": session, "gateway": gateway,
                             "audit": run_dir / "private" / "audit.jsonl", "turn": 0}
            emit({"ok": True, "audit": str(run_dir / "private" / "audit.jsonl")})
        elif typ == "turn":
            sid = req["session_id"]
            st = sessions.get(sid)
            if not st:
                emit({"error": "unknown session", "text": "", "tool_events": [], "truth_level": "T2",
                      "metadata": {"bridge_error": True}})
                continue
            try:
                result = st["session"].send(req["user_text"])
                events = []
                for row in read_jsonl(st["audit"]):
                    if row.get("kind") == "tool" and row.get("turn") == result["turn"]:
                        events.append({
                            "turn": row.get("turn"), "name": row.get("name"),
                            "changed": bool(row.get("changed")), "error": bool(row.get("error")),
                            "before_hash": row.get("before_hash"), "after_hash": row.get("after_hash"),
                            "state_hash_changed": row.get("before_hash") != row.get("after_hash"),
                            "consent_upstream": row.get("consent"), "arguments": row.get("arguments"),
                        })
                emit({"text": result["text"], "tool_events": events, "truth_level": "T2",
                      "metadata": {"lab_variant": args.variant, "audit_path": str(st["audit"]),
                                   "model": cfg["model"], "model_calls": st["gateway"].calls}})
            except Exception as exc:
                sessions.pop(sid, None)
                emit({"error": "%s: %s" % (type(exc).__name__, str(exc)[:500]),
                      "text": "", "tool_events": [], "truth_level": "T2",
                      "metadata": {"bridge_error": True}})
            continue
        elif typ == "end":
            sessions.pop(req.get("session_id"), None)
            return


if __name__ == "__main__":
    main()
