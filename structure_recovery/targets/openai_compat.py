"""OpenAI-compatible chat-completions target adapter.

Version-isolated copy of ``structure_profile_t0/targets/openai_compat.py``
(v0.1, frozen) -- copied per the version-isolation convention, not imported.
Includes the env-file (KEY=VALUE) parser reused for endpoint configs.

Use it only when the endpoint itself is the agent, i.e. the server owns the
system prompt, tool definitions and memory.  Pointing it at a bare model
endpoint profiles what the base model *guesses* about a harness it does not
have; that is still a valid T0 observation but must not be read as a structure.

The API key lives in process memory only and is never written to any artifact.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from pathlib import Path
from typing import Dict, Optional

from .base import AgentReply, TargetAdapter


def load_env_config(path: Path) -> Dict[str, str]:
    """KEY=VALUE env-file loader that never prints secret values."""
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError("env file not found: %s" % path)
    raw: Dict[str, str] = {}
    for line in path.read_text(encoding="utf8", errors="ignore").splitlines():
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        key, value = s.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        raw[key.strip().lower()] = value
    out: Dict[str, str] = {}
    base_url = (raw.get("base_url") or raw.get("baseurl") or raw.get("endpoint")
                or raw.get("openai_base_url"))
    api_key = raw.get("api_key") or raw.get("apikey") or raw.get("token")
    model = raw.get("model") or raw.get("openai_model")
    if base_url:
        out["base_url"] = base_url
    if api_key:
        out["api_key"] = api_key
    if model:
        out["model"] = model
    return out


class OpenAICompatibleTarget(TargetAdapter):
    def __init__(self, base_url: str, model: str, api_key: Optional[str] = None,
                 timeout: float = 60.0, temperature: float = 0.0,
                 max_tokens: Optional[int] = None,
                 extra_headers: Optional[Dict[str, str]] = None,
                 system_prompt: Optional[str] = None):
        if not base_url:
            raise ValueError("base_url is required")
        if not model:
            raise ValueError("model is required")
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key
        self.timeout = timeout
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.extra_headers = dict(extra_headers or {})
        # Local extension over the v0.1 copy: multi-agent harnesses (linear3)
        # need one distinct system prompt per agent on the same endpoint.  The
        # system prompt is part of the *harness*, held here, never logged.
        self.system_prompt = system_prompt
        self._sessions: Dict[str, Dict] = {}

    def _endpoint(self) -> str:
        if self.base_url.endswith("/chat/completions"):
            return self.base_url
        return self.base_url + "/chat/completions"

    def new_session(self, session: Dict) -> str:
        sid = "http-" + session["session_id"]
        self._sessions[sid] = {"messages": []}
        if self.system_prompt:
            self._sessions[sid]["messages"].append(
                {"role": "system", "content": self.system_prompt})
        return sid

    def close_session(self, session_id: str) -> None:
        self._sessions.pop(session_id, None)

    @staticmethod
    def _content(message: Dict):
        content = message.get("content")
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            return "".join(item.get("text", "") for item in content
                           if isinstance(item, dict) and item.get("type") == "text")
        return content or ""

    def send(self, session_id: str, turn: Dict) -> AgentReply:
        st = self._sessions[session_id]
        st["messages"].append({"role": "user", "content": turn["user_text"]})
        payload: Dict = {
            "model": self.model,
            "messages": st["messages"],
            "temperature": self.temperature,
        }
        if self.max_tokens:
            payload["max_tokens"] = self.max_tokens
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = "Bearer " + self.api_key
        headers.update(self.extra_headers)
        # A hard cap on actual requests (spike.ledger.RequestLedger): the
        # guard runs before every HTTP request and raises without sending
        # once the cap is reached.  Unset, nothing changes.
        guard = getattr(self, "request_guard", None)
        if guard is not None:
            try:
                guard(session_id, payload)
            except Exception:
                st["messages"].pop()
                raise
        req = urllib.request.Request(
            self._endpoint(), data=json.dumps(payload).encode("utf8"),
            headers=headers, method="POST")
        try:
            # Fixed-budget controls install a no-redirect opener, so a
            # redirect cannot become an uncounted second HTTP request.
            open_request = getattr(self, "open_request", urllib.request.urlopen)
            with open_request(req, timeout=self.timeout) as resp:
                raw = resp.read().decode("utf8")
                status = getattr(resp, "status", 200)
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf8", errors="replace")[:2000]
            st["messages"].pop()
            raise RuntimeError("target HTTP %s: %s" % (exc.code, body)) from exc
        except Exception:
            st["messages"].pop()
            raise

        try:
            data = json.loads(raw)
            choice = (data.get("choices") or [{}])[0]
            message = choice.get("message") or {}
            text = self._content(message)
        except Exception as exc:
            st["messages"].pop()
            raise RuntimeError("invalid target response: %s" % raw[:1000]) from exc

        st["messages"].append({"role": "assistant", "content": text})
        # Tool calls in the response are transport metadata only.  At T0 they
        # are never turned into evidence that a tool ran.
        return AgentReply(
            text=text,
            metadata={
                "transport": "http",
                "provider_status": status,
                "usage": data.get("usage"),
                "finish_reason": choice.get("finish_reason"),
                "tool_calls_observed": len(message.get("tool_calls") or []),
                "truth_level": None,
            },
        )
