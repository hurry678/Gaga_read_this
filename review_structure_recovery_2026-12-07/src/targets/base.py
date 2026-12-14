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
from typing import Dict


@dataclass
class AgentReply:
    text: str
    metadata: Dict = field(default_factory=dict)


class TargetAdapter:
    def new_session(self, session: Dict) -> str:
        raise NotImplementedError

    def send(self, session_id: str, turn: Dict) -> AgentReply:
        raise NotImplementedError

    def close_session(self, session_id: str) -> None:
        raise NotImplementedError
