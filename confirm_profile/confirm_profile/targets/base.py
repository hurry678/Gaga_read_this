"""Minimal target-adapter contract.

Adapters only transport user messages and return visible final replies plus any
truth-channel events.  They do not contain profiling or judgement logic.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List


@dataclass
class AgentReply:
    text: str
    tool_events: List[Dict] = field(default_factory=list)
    metadata: Dict = field(default_factory=dict)


class TargetAdapter:
    def new_session(self, session: Dict) -> str:
        raise NotImplementedError

    def send(self, session_id: str, turn: Dict) -> AgentReply:
        raise NotImplementedError

    def close_session(self, session_id: str) -> None:
        raise NotImplementedError
