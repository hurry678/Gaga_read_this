"""Zero-cost lab live preflight helpers.

Only portal balance/identity APIs are called here; no model request is sent.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Dict

_BALANCE_CODE = r'''
import json
from pathlib import Path
from blackbox_lab.gateway import TokenDance
from blackbox_lab.ledger import Ledger
from blackbox_lab.common import ROOT
td = TokenDance(Ledger(ROOT / "runs/live/private/budget.sqlite"), "calibration", "confirm-profile-balance-check", ROOT / "runs/live/private")
print(json.dumps({"balance_micro": td.available_balance()}))
'''


def check_balance(lab_python: Path, lab_root: Path, timeout: float = 30.0) -> Dict:
    lab_python = Path(lab_python)
    lab_root = Path(lab_root)
    if not lab_python.exists():
        raise FileNotFoundError("lab python not found: %s" % lab_python)
    proc = subprocess.run(
        [str(lab_python), "-c", _BALANCE_CODE],
        cwd=str(lab_root), text=True, capture_output=True, timeout=timeout,
    )
    if proc.returncode != 0:
        raise RuntimeError("lab balance check failed: %s" % (proc.stderr or proc.stdout)[-1000:])
    lines = [x for x in proc.stdout.splitlines() if x.strip()]
    if not lines:
        raise RuntimeError("lab balance check returned no output")
    try:
        data = json.loads(lines[-1])
    except Exception as exc:
        raise RuntimeError("invalid lab balance output: %s" % lines[-1][:500]) from exc
    balance = data.get("balance_micro")
    if isinstance(balance, bool) or not isinstance(balance, int):
        raise RuntimeError("lab balance is not integer micro-yuan")
    return {"balance_micro": balance}
