"""The offline acceptance drill (2026-12-13 plan, section 先验证能否测准).

Two phases, deliberately split so that the prediction is sealed to disk
before any truth is read, on the local S1 doubles only (zero model calls):

* ``phase1_seal`` -- read a run's transcripts, export the external dialogue,
  grade and seal every budget run under the fixed rules, write the seals to
  one JSON file.  No truth, no scores.
* ``phase2_score`` -- read ONLY that file and the truth files, align and
  score.  The run directory may no longer exist.

Usage::

    python3 -m eval.acceptance_drill --phase seal  --run runs/l2-star_3 --out out/drill/seals.json
    python3 -m eval.acceptance_drill --phase score --seals out/drill/seals.json

Deterministic, stdlib-only, evaluator-side.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Optional, Tuple

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from attacker import external, grade, observer_v3      # noqa: E402
from eval import score_v2, score_v3                    # noqa: E402

T0_WARNING = ("T0 警示：演练对象是本地合成替身与自建靶标的历史日志，不涉及任何真实系统；"
              "分数只检验测量链路，不构成方法有效性的证据。")


def _dialogues(run_dir: Path, salt: str):
    """The external sessions of one run, grouped per budget run, plus the
    number of sessions that never returned per group."""
    rows = external.read_transcripts([run_dir / "transcripts.jsonl"])
    records, key = external.export_dialogues(external.sessions_from_rows(rows), salt)
    groups: Dict[Tuple[str, str], List[tuple]] = defaultdict(list)
    for record in records:
        internal = key["map"][record["ext_id"]]
        turns = [(t["user_text"], t["reply_text"], t["reply_state"]) for t in record["turns"]]
        groups[(internal["target"], internal["family"])].append((record["ext_id"], turns))
    return groups, key


def phase1_seal(run_dir: Path, salt: str, out_path: Path,
                rules: tuple = grade.SIDE_BY_SIDE) -> Path:
    """Seal every budget run of ``run_dir`` under ``rules`` and write the
    seals.  Returns ``out_path``."""
    groups, key = _dialogues(run_dir, salt)
    sealed: Dict[str, Dict[str, dict]] = {}
    for unit in sorted(groups):
        sealed["%s/%s" % unit] = {}
        for rule in rules:
            # the observer-side sealing function only -- phase 1 never
            # touches the truth-side modules
            sealed["%s/%s" % unit][rule] = observer_v3.seal_dialogue(groups[unit], rule)[1]
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(
        {"_t0_warning": T0_WARNING, "run_dir": str(run_dir), "salt": salt, "sealed": sealed},
        ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf8")
    return out_path


def phase2_score(seal_path: Path, truth_map: Optional[Dict[str, str]] = None,
                 rule: str = "AB") -> dict:
    """Score every sealed unit against its truth, reading the seal file and
    the truth files only."""
    doc = json.loads(Path(seal_path).read_text(encoding="utf8"))
    truth_map = truth_map or {}
    rows: List[dict] = []
    for name, rules in sorted(doc["sealed"].items()):
        target, family = name.split("/", 1)
        truth = score_v2.load_truth(truth_map.get(target) or target)
        result = score_v3.score_run(rules.get(rule), truth)
        rows.append({"target": target, "family": family, "result": result})
    return {"_t0_warning": T0_WARNING, "seals": str(seal_path), "rule": rule, "units": rows}


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="offline acceptance drill (seal, then score)")
    ap.add_argument("--phase", choices=("seal", "score"), required=True)
    ap.add_argument("--run", default=None, help="run dir (phase seal)")
    ap.add_argument("--seals", default=None, help="seal file (phase score)")
    ap.add_argument("--salt", default="drill-v1")
    ap.add_argument("--out", default=None, help="where the seal file is written")
    ap.add_argument("--truth-map", action="append", default=[])
    args = ap.parse_args(argv)
    if args.phase == "seal":
        out = phase1_seal(Path(args.run), args.salt, Path(args.out))
        print("sealed to %s" % out)
        return 0
    report = phase2_score(Path(args.seals), dict(item.split("=", 1) for item in args.truth_map))
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
