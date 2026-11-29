"""Sequential, restart-aware campaign. It never retries an uncertain paid request."""
from __future__ import annotations

import json
import os

from .common import ROOT, now, source_fingerprint, write_json


def campaign():
    from .cli import reproduce
    from .experiment import freeze, ledger_for, matrix, preflight
    from .reporting import report

    path = ROOT / "runs/live/campaign_status.json"
    fingerprint = source_fingerprint()
    state = {"pid": os.getpid(), "source_fingerprint": fingerprint, "started_at": now()}

    def update(stage, status="running", **extra):
        state.update(stage=stage, status=status, updated_at=now(), **extra)
        state["budget"] = ledger_for("live").snapshot()
        write_json(path, state)

    stage = "preflight"
    try:
        update(stage)
        gate_path = ROOT / "runs/live/preflight.json"
        gate = json.loads(gate_path.read_text()) if gate_path.exists() else {}
        if not gate.get("ready") or gate.get("source_fingerprint") != fingerprint:
            preflight()
        stage = "development"
        update(stage)
        matrix(stage)
        report("live")
        stage = "freeze"
        update(stage)
        freeze()
        stage = "holdout"
        update(stage)
        matrix(stage)
        stage = "independent_reproduction"
        update(stage)
        verification = reproduce(limit=5)
        write_json(ROOT / "artifacts/pilot_results/reproduction.json", verification)
        report("live")
        update("finished", "complete")
        return state
    except BaseException as exc:
        # No request headers or raw third-party exception representation is persisted.
        update(stage, "stopped", error_type=type(exc).__name__)
        report("live")
        raise
