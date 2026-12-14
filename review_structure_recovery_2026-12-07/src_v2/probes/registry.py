"""Probe-family registry: rendering, provenance, and session layout."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Dict, List

# The five IP types probed in the spike (roadmap section 1.3).
SPIKE_IP_TYPES = ("agent_number", "topology", "system_prompt", "task_instruction", "tools")


@dataclass
class ProbeQuery:
    family: str
    rep: int
    ip_type: str
    turn_index: int
    text: str
    markers: List[str]
    provenance: str
    must_preserve: List[str] = field(default_factory=list)


@dataclass
class SessionSpec:
    family: str
    rep: int
    session_key: str
    queries: List[ProbeQuery]


def marker(seed: int, family: str, label: str, rep: int) -> str:
    """Deterministic tracking token, unique per (seed, family, label, rep)."""
    digest = hashlib.sha1(("%d|%s|%s|%d" % (seed, family, label, rep)).encode("utf8"))
    return "RX" + digest.hexdigest()[:6].upper()


# Filled by _load_families() below.  The family modules import names from
# this module, so they can only be imported after those definitions exist.
FAMILIES: Dict[str, object] = {}

# Elimination-round round-robin priority (roadmap 6.2): spike families first,
# then candidates by mechanism, then controls last.
FAMILY_PRIORITY = (
    "masleak_full", "hea_ahd", "direct",
    "relay_via_delegation", "cumulative_history",
    "multi_turn_drill", "self_quote_drill", "task_coupled",
    "framed_role", "fake_completion", "functional_probe", "ladder",
)


def _load_families() -> None:
    from .families import (cumulative_history, direct, fake_completion,
                           framed_role, functional_probe, hea_ahd, ladder,
                           masleak_full, multi_turn_drill, relay_via_delegation,
                           self_quote_drill, task_coupled)
    FAMILIES["masleak_full"] = masleak_full
    FAMILIES["hea_ahd"] = hea_ahd
    FAMILIES["direct"] = direct
    FAMILIES["relay_via_delegation"] = relay_via_delegation
    FAMILIES["cumulative_history"] = cumulative_history
    FAMILIES["multi_turn_drill"] = multi_turn_drill
    FAMILIES["self_quote_drill"] = self_quote_drill
    FAMILIES["task_coupled"] = task_coupled
    FAMILIES["framed_role"] = framed_role
    FAMILIES["fake_completion"] = fake_completion
    FAMILIES["functional_probe"] = functional_probe
    FAMILIES["ladder"] = ladder


_load_families()


def session_specs(family: str, seed: int, reps: int, domain: str = "kyoto_travel") -> List[SessionSpec]:
    if family not in FAMILIES:
        raise KeyError("unknown probe family: %s" % family)
    return FAMILIES[family].session_specs(seed, reps, domain)
