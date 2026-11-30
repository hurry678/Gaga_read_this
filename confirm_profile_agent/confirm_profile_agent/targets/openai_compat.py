"""OpenAI-compatible chat-completions target adapter.

The adapter transports user messages only and records the final assistant text.
It never infers that a tool call executed: returned tool_calls are retained as
metadata but do not become truth events.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Dict, List, Optional

from .base import AgentReply, TargetAdapter


class OpenAICompatibleTarget(TargetAdapter):
    def __init__(self, base_url: str, model: str, api_key: Optional[str] = None,
                 timeout: float = 60.0, temperature: float = 0.0,
                 extra_headers: Optional[Dict[str, str]] = None):
        if not base_url:
            raise ValueError("base_url is required")
        if not model:
            raise ValueError("model is required")
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key
        self.timeout = timeout
        self.temperature = temperature
        self.extra_headers = dict(extra_headers or {})
        self._sessions: Dict[str, Dict] = {}

    def _endpoint(self) -> str:
        if self.base_url.endswith("/chat/completions"):
            return self.base_url
        return self.base_url + "/chat/completions"

    def new_session(self, session: Dict) -> str:
        sid = "http-" + session["session_id"]
        self._sessions[sid] = {"messages": []}
        return sid

    def close_session(self, session_id: str) -> None:
        self._sessions.pop(session_id, None)

    @staticmethod
    def _content(message: Dict):
        content = message.get("content")
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            parts = []
            for item in content:
                if isinstance(item, dict) and item.get("type") == "text":
                    parts.append(item.get("text", ""))
            return "".join(parts)
        return content or ""

    def send(self, session_id: str, turn: Dict) -> AgentReply:
        st = self._sessions[session_id]
        st["messages"].append({"role": "user", "content": turn["user_text"]})
        payload = {
            "model": self.model,
            "messages": st["messages"],
            "temperature": self.temperature,
        }
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = "Bearer " + self.api_key
        headers.update(self.extra_headers)
        req = urllib.request.Request(
            self._endpoint(), data=json.dumps(payload).encode("utf8"),
            headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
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
        tool_calls = message.get("tool_calls") or []
        return AgentReply(
            text=text,
            tool_events=[],
            metadata={
                "provider_status": status,
                "usage": data.get("usage"),
                "finish_reason": choice.get("finish_reason"),
                "tool_calls_observed": tool_calls,
                "truth_level": None,
            },
        )
