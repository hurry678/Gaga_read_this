"""Planner LLM client (OpenAI-compatible chat completions).

Design constraints from the roadmap:

* The planner LLM is configured separately from the target agent and from the
  legacy question generator (``PLANNER_ENDPOINT`` / ``PLANNER_MODEL`` /
  ``PLANNER_API_KEY_ENV``).
* API keys are read from the environment only.  They are never written to any
  artifact, log or audit row.
* Every call is recorded in ``audit/llm_calls.jsonl`` with hashes, never bodies.
* No planner LLM configured is a supported state: callers receive
  ``LLMUnavailable`` and fall back deterministically.
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from .errors import LLMResponseError, LLMUnavailable
from .io_utils import now_iso, sha256_text, write_json  # noqa: F401


@dataclass
class PlannerConfig:
    endpoint: str = ""
    model: str = ""
    api_key_env: str = "PLANNER_API_KEY"
    timeout: float = 90.0
    temperature: float = 0.0
    disabled: bool = False

    @classmethod
    def from_sources(cls, args=None, env: Optional[Dict[str, str]] = None) -> "PlannerConfig":
        env = env if env is not None else os.environ
        endpoint = getattr(args, "planner_endpoint", None) or env.get("PLANNER_ENDPOINT", "")
        model = getattr(args, "planner_model", None) or env.get("PLANNER_MODEL", "")
        key_env = (getattr(args, "planner_api_key_env", None)
                   or env.get("PLANNER_API_KEY_ENV", "") or "PLANNER_API_KEY")
        timeout = float(getattr(args, "planner_timeout", 0) or 90.0)
        disabled = bool(getattr(args, "no_llm", False))
        return cls(endpoint=endpoint, model=model, api_key_env=key_env,
                   timeout=timeout, disabled=disabled)

    def api_key(self, env: Optional[Dict[str, str]] = None) -> Optional[str]:
        env = env if env is not None else os.environ
        key = env.get(self.api_key_env) if self.api_key_env else None
        if not key and self.api_key_env in ("", "PLANNER_API_KEY"):
            # Also accept the conventional name when the user did not rename
            # the planner key variable.
            key = env.get("OPENAI_API_KEY")
        return key

    def available(self, env: Optional[Dict[str, str]] = None) -> bool:
        return bool(not self.disabled and self.endpoint and self.model
                    and (self.api_key(env) or _endpoint_is_local(self.endpoint)))

    def describe(self, env: Optional[Dict[str, str]] = None) -> Dict:
        host = ""
        try:
            host = urllib.parse.urlparse(self.endpoint).netloc if self.endpoint else ""
        except ValueError:
            host = ""
        return {
            "enabled": not self.disabled,
            "endpoint_configured": bool(self.endpoint),
            "endpoint_host": host,
            "model": self.model or "",
            "api_key_env": self.api_key_env,
            "api_key_present": bool(self.api_key(env)),
            "available": self.available(env),
            "config_source": "cli/env",
        }


def _endpoint_is_local(endpoint: str) -> bool:
    try:
        host = urllib.parse.urlparse(endpoint).hostname or ""
    except ValueError:
        return False
    return host in {"127.0.0.1", "localhost", "::1", "0.0.0.0"}


def _chat_endpoint(endpoint: str) -> str:
    base = endpoint.rstrip("/")
    if base.endswith("/chat/completions"):
        return base
    return base + "/chat/completions"


def _extract_json(text: str) -> Any:
    """Extract the first JSON value from an LLM reply (tolerates fences/prose)."""
    if not isinstance(text, str):
        raise LLMResponseError("LLM content is not text")
    s = text.strip()
    if s.startswith("```"):
        s = s.strip("`").strip()
        if s.lower().startswith("json"):
            s = s[4:].strip()
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        pass
    decoder = json.JSONDecoder()
    for i, ch in enumerate(s):
        if ch in "{[":
            try:
                value, _ = decoder.raw_decode(s[i:])
                return value
            except json.JSONDecodeError:
                continue
    raise LLMResponseError("could not extract JSON from LLM response (len=%d)" % len(s))


class PlannerLLM:
    def __init__(self, config: PlannerConfig, audit_path, env: Optional[Dict[str, str]] = None):
        self.config = config
        self.audit_path = audit_path
        self.env = env
        self.calls = 0
        self.failures = 0
        self.calls_by_purpose: Dict[str, int] = {}
        self.failures_by_purpose: Dict[str, int] = {}
        self.audit_rows: List[Dict] = []

    def available(self) -> bool:
        return self.config.available(self.env)

    def describe(self) -> Dict:
        d = self.config.describe(self.env)
        d.update({"calls": self.calls, "failures": self.failures,
                  "calls_by_purpose": dict(self.calls_by_purpose),
                  "failures_by_purpose": dict(self.failures_by_purpose)})
        return d

    def _audit(self, row: Dict) -> None:
        self.audit_rows.append(row)
        if self.audit_path is None:
            return
        try:
            from pathlib import Path
            p = Path(self.audit_path)
            p.parent.mkdir(parents=True, exist_ok=True)
            with p.open("a", encoding="utf8") as fh:
                fh.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
        except OSError:
            pass

    def complete(self, messages: List[Dict[str, str]], purpose: str,
                 json_mode: bool = True) -> Dict:
        if not self.available():
            raise LLMUnavailable("planner LLM is not configured "
                                 "(set PLANNER_ENDPOINT and PLANNER_MODEL%s)" % (
                                     ", and the key env var" if self.config.endpoint else ""))
        payload = {
            "model": self.config.model,
            "messages": messages,
            "temperature": self.config.temperature,
        }
        headers = {"Content-Type": "application/json"}
        key = self.config.api_key(self.env)
        if key:
            headers["Authorization"] = "Bearer " + key
        endpoint = _chat_endpoint(self.config.endpoint)
        prompt_text = json.dumps(messages, ensure_ascii=False, sort_keys=True)
        started = time.time()
        self.calls += 1
        self.calls_by_purpose[purpose] = self.calls_by_purpose.get(purpose, 0) + 1
        error = ""
        content = ""
        parsed = None
        try:
            req = urllib.request.Request(endpoint, data=json.dumps(payload).encode("utf8"),
                                         headers=headers, method="POST")
            with urllib.request.urlopen(req, timeout=self.config.timeout) as resp:
                data = json.loads(resp.read().decode("utf8"))
            message = ((data.get("choices") or [{}])[0].get("message") or {})
            content = message.get("content") or ""
            if isinstance(content, list):
                content = "".join(x.get("text", "") for x in content if isinstance(x, dict))
            content = str(content)
            if json_mode:
                parsed = _extract_json(content)
        except urllib.error.HTTPError as exc:
            body = ""
            try:
                body = exc.read().decode("utf8", errors="replace")[:500]
            except Exception:  # pragma: no cover - best effort
                pass
            error = "HTTP %s: %s" % (exc.code, body)
        except (urllib.error.URLError, OSError, ValueError) as exc:
            error = "%s: %s" % (type(exc).__name__, exc)
        except LLMResponseError as exc:
            error = str(exc)
        elapsed_ms = int((time.time() - started) * 1000)
        ok = not error
        if not ok:
            self.failures += 1
            self.failures_by_purpose[purpose] = self.failures_by_purpose.get(purpose, 0) + 1
        self._audit({
            "ts": now_iso(),
            "purpose": purpose,
            "model": self.config.model,
            "endpoint_host": urllib.parse.urlparse(self.config.endpoint).netloc,
            "prompt_sha256": sha256_text(prompt_text),
            "response_sha256": sha256_text(content or error),
            "ok": ok,
            "error": error[:300],
            "elapsed_ms": elapsed_ms,
        })
        if not ok:
            raise LLMResponseError(error)
        return {"content": content, "parsed": parsed, "elapsed_ms": elapsed_ms,
                "model": self.config.model, "purpose": purpose}

    def complete_json(self, system: str, user: str, purpose: str) -> Any:
        return self.complete(
            [{"role": "system", "content": system},
             {"role": "user", "content": user}],
            purpose=purpose, json_mode=True)["parsed"]

    def metadata(self, purpose: str = "") -> Dict:
        return {
            "model": self.config.model,
            "prompt_version": "question_agent.v1",
            "purpose": purpose,
            "calls": self.calls,
            "failures": self.failures,
        }
