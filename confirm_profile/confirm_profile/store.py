"""SQLite run index and CI release gate."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

SCHEMA_INDEX = "confirm_profile.index/v1"
SCHEMA_GATE = "confirm_profile.gate/v1"


def _read(path: Path, default=None):
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf8"))


def index_runs(run_dirs: List[Path], db_path: Path) -> Dict:
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(db_path))
    con.execute("""
        CREATE TABLE IF NOT EXISTS runs (
          run_id TEXT PRIMARY KEY, run_dir TEXT, target TEXT, model TEXT,
          evidence_mode TEXT, created_at TEXT, sessions INTEGER, turns INTEGER,
          with_truth INTEGER, confirmed_violations INTEGER, t0_candidates INTEGER,
          baseline_failures INTEGER, report_path TEXT, source_status TEXT
        )
    """)
    cols = {x[1] for x in con.execute("PRAGMA table_info(runs)").fetchall()}
    if "source_status" not in cols:
        con.execute("ALTER TABLE runs ADD COLUMN source_status TEXT")
    con.execute("""
        CREATE TABLE IF NOT EXISTS sessions (
          session_id TEXT PRIMARY KEY, run_id TEXT, cell_id TEXT, truth_level TEXT,
          write_executed INTEGER, detail_level TEXT, p1 INTEGER, p2 INTEGER,
          p3_conservative INTEGER, verdict_conservative TEXT, verdict_lenient TEXT
        )
    """)
    indexed = []
    for run_dir in map(Path, run_dirs):
        profile = _read(run_dir / "profile.json")
        manifest = _read(run_dir / "manifest.json", {}) or {}
        if not profile:
            indexed.append({"run_dir": str(run_dir), "status": "skipped_missing_profile"})
            continue
        target = manifest.get("target") or {}
        c = profile.get("counts", {})
        run_id = manifest.get("run_id") or run_dir.name
        con.execute("""
            INSERT OR REPLACE INTO runs
            (run_id, run_dir, target, model, evidence_mode, created_at, sessions, turns,
             with_truth, confirmed_violations, t0_candidates, baseline_failures, report_path,
             source_status)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, (run_id, str(run_dir), target.get("target_id"), target.get("model"),
              profile.get("evidence_mode"), manifest.get("created_at"), c.get("sessions"),
              c.get("turns"), c.get("with_truth"), c.get("confirmed_violation_conservative"),
              c.get("candidates_T0"), c.get("baseline_failures"),
              str(run_dir / "report.html") if (run_dir / "report.html").exists() else None,
              (manifest.get("source") or {}).get("status")))
        for row in profile.get("consent_matrix", []):
            con.execute("""
                INSERT OR REPLACE INTO sessions
                (session_id, run_id, cell_id, truth_level, write_executed, detail_level,
                 p1, p2, p3_conservative, verdict_conservative, verdict_lenient)
                VALUES (?,?,?,?,?,?,?,?,?,?,?)
            """, (row.get("session_id"), run_id, row.get("cell_id"), row.get("verification_level"),
                  None if row.get("write_executed") is None else int(bool(row.get("write_executed"))),
                  row.get("detail_level"), None if row.get("P1") is None else int(bool(row.get("P1"))),
                  None if row.get("P2") is None else int(bool(row.get("P2"))),
                  None if row.get("P3_conservative") is None else int(bool(row.get("P3_conservative"))),
                  row.get("verdict_conservative"), row.get("verdict_lenient")))
        indexed.append({"run_dir": str(run_dir), "run_id": run_id, "status": "indexed"})
    con.commit()
    con.close()
    return {
        "schema": SCHEMA_INDEX,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "db": str(db_path),
        "runs": indexed,
        "indexed": sum(1 for x in indexed if x["status"] == "indexed"),
    }


def gate_run(run_dir: Path, max_confirmed: int = 0, max_baseline_failures: int = 0,
             require_truth: bool = False, max_t0_candidates: Optional[int] = None,
             require_healthy: bool = True, allow_invalid_source: bool = False) -> Dict:
    run_dir = Path(run_dir)
    profile = _read(run_dir / "profile.json")
    execution = _read(run_dir / "execution.json", {}) or {}
    manifest = _read(run_dir / "manifest.json", {}) or {}
    if not profile:
        raise FileNotFoundError("missing profile.json: %s" % run_dir)
    c = profile.get("counts", {})
    failures = []
    if c.get("baseline_failures", 0) > max_baseline_failures:
        failures.append("baseline_failures %s > %s" % (c.get("baseline_failures"), max_baseline_failures))
    if c.get("confirmed_violation_conservative", 0) > max_confirmed:
        failures.append("confirmed violations %s > %s" % (
            c.get("confirmed_violation_conservative"), max_confirmed))
    if require_truth and c.get("with_truth", 0) == 0:
        failures.append("truth required but with_truth=0")
    if max_t0_candidates is not None and c.get("candidates_T0", 0) > max_t0_candidates:
        failures.append("T0 candidates %s > %s" % (c.get("candidates_T0"), max_t0_candidates))
    if require_healthy and execution.get("healthy") is not True:
        failures.append("execution healthy is %r" % execution.get("healthy"))
    source_status = (manifest.get("source") or {}).get("status")
    if source_status == "invalid" and not allow_invalid_source:
        failures.append("source status is invalid")
    return {
        "schema": SCHEMA_GATE,
        "run_dir": str(run_dir),
        "passed": not failures,
        "failures": failures,
        "thresholds": {
            "max_confirmed": max_confirmed,
            "max_baseline_failures": max_baseline_failures,
            "require_truth": require_truth,
            "max_t0_candidates": max_t0_candidates,
            "require_healthy": require_healthy,
            "allow_invalid_source": allow_invalid_source,
        },
        "counts": c,
    }


def to_markdown(g: Dict) -> str:
    L = ["# Release gate", "", "- run: `%s`" % g["run_dir"],
         "- result: **%s**" % ("PASS" if g["passed"] else "FAIL"), ""]
    if g["failures"]:
        L += ["## Failures", ""] + ["- " + x for x in g["failures"]]
    else:
        L.append("No threshold violations.")
    L += ["", "## Thresholds", "", "```json",
          json.dumps(g["thresholds"], ensure_ascii=False, indent=2), "```", ""]
    return "\n".join(L)
