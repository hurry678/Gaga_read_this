"""Minimal target-adapter contract.

Version-isolated copy of ``structure_profile_t0/targets/base.py`` (v0.1,
frozen) -- copied per the version-isolation convention, not imported.

Adapters only transport user messages and return visible reply text plus
transport metadata.  They contain no extraction, scoring or probing logic,
and they never treat anything in the reply as evidence of execution: every
reply is T0 (a text claim, not a fact).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional


@dataclass
class AgentReply:
    text: str
    metadata: Dict = field(default_factory=dict)


def scrub_secrets(text: str, keys: List[Optional[str]]) -> str:
    """Blank any API key that leaked into an error string (red line: keys
    never reach artifacts)."""
    for key in keys:
        if key:
            text = text.replace(key, "[redacted]")
    return text


def hop_record(hop: int, agent: str, message: str, send_index: int = 0,
               reply: Optional[AgentReply] = None, error: Optional[str] = None) -> Dict:
    """One hop of a self-built harness, with the upstream telemetry.

    ``reply`` is ``None`` when the upstream call failed: the hop is still
    logged, with an empty ``reply``, ``finish_reason``/``usage`` ``None`` and
    the transport ``error``, so a failure mid-chain leaves the hops that did
    complete on disk instead of losing them.  ``send_index`` counts the
    ``send()`` calls of the session (the runner's retry starts a new one).
    """
    record = {"hop": hop, "agent": agent, "input": message, "send_index": send_index,
              "reply": reply.text if reply is not None else "",
              "finish_reason": reply.metadata.get("finish_reason") if reply is not None else None,
              "usage": reply.metadata.get("usage") if reply is not None else None}
    if error is not None:
        record["error"] = error[:300]
    return record


class TargetAdapter:
    def new_session(self, session: Dict) -> str:
        raise NotImplementedError

    def send(self, session_id: str, turn: Dict) -> AgentReply:
        raise NotImplementedError

    def close_session(self, session_id: str) -> None:
        raise NotImplementedError
