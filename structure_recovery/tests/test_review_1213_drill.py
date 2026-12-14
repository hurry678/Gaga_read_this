"""The offline acceptance drill of the 2026-12-13 plan (section
先验证能否测准), on the local S1 double: a normal multi-turn run, a partial
mid-chain failure without retry, budget exhaustion with nothing sent after
the cap, and a seal-before-truth two-phase path whose scoring step works
with the run directory gone.  Zero model calls, zero network beyond the
in-process test servers."""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from eval import acceptance_drill                              # noqa: E402
from targets.synthetic_upstream import start_upstream          # noqa: E402


def _args(out, run_id=None, **extra):
    base = dict(env_file=None, model=None, base_url=None, max_tokens=2000,
                linear3_config=None, targets=["s1_star_3"], s0_endpoint=None,
                s0_model=None, s0_inline=False, s0_max_tokens=None,
                families=["multi_turn_drill"], reps=1, budget=100, seed=5,
                temperature=0.0, synthetic_mode="compliant", out=out, run_id=run_id,
                authorized=True, yes=True, blind_guess=False, fill_from=None,
                session_delay=0.0, retry_attempts=1)
    base.update(extra)
    return argparse.Namespace(**base)


class OfflineAcceptanceDrill(unittest.TestCase):
    """The plan's acceptance checks, end to end on the local S1 double."""

    def _run(self, tmp, **extra):
        from spike import runner
        srv = start_upstream(extra.pop("mode", "compliant"))
        try:
            args = _args(str(Path(tmp) / "runs"), env_file=None, **extra)
            args.targets = ["s1_star_3"]
            # the s1 target needs an env file: point it at the local double
            env = Path(tmp) / "endpoint.env"
            env.write_text("base_url=%s\napi_key=k\nmodel=dummy\n" % srv.base_url, encoding="utf8")
            args.env_file = str(env)
            summary = runner.run_spike(args)
            run_dir = Path(args.out) / summary["run_id"]
            return summary, run_dir
        finally:
            srv.shutdown()

    def test_normal_multi_turn_run_reconciles_and_seals_before_truth(self) -> None:
        with tempfile.TemporaryDirectory(prefix="sr-drill-") as tmp:
            summary, run_dir = self._run(tmp)
            recon = summary["reconciliation"]
            self.assertEqual(recon["problems"], [], recon["problems"])
            self.assertEqual(recon["external_sends"], 4)          # multi_turn_drill: 4 turns
            self.assertEqual(recon["provider_requests"], 12)      # 4 sends x 3 hops
            self.assertEqual(recon["planned_upstream"], 12)
            self.assertEqual(recon["within_cap"], True)
            seals = acceptance_drill.phase1_seal(run_dir, "drill-test",
                                                 Path(tmp) / "seals.json")
            doc = json.loads(seals.read_text(encoding="utf8"))
            unit = doc["sealed"]["s1_star_3/multi_turn_drill"]["AB"]
            self.assertEqual((unit["sessions"], unit["sessions_failed"]), (1, 0))
            self.assertEqual((unit["complete_basis"], unit["complete"]), ("declared", False))
            # phase 2 reads the seal file only: the run directory is removed first
            shutil.rmtree(run_dir)
            report = acceptance_drill.phase2_score(seals)
            self.assertEqual(len(report["units"]), 1)
            self.assertEqual(report["units"][0]["result"]["status"], "abstained",
                             "SYNTHETIC boilerplate submits nothing: an abstention")

    def test_partial_failure_without_retry_is_recorded_once(self) -> None:
        with tempfile.TemporaryDirectory(prefix="sr-drill-") as tmp:
            summary, run_dir = self._run(tmp, mode="fail_mid")
            recon = summary["reconciliation"]
            self.assertEqual(recon["send_attempts_incl_retries"], 1,
                             "retry_attempts=1: the failed session is not retried")
            # the star double answers hop 0, the envelope recipient returns
            # HTTP 500, the chain stops there: 2 provider requests, no retry;
            # the aborted session planned only its own executed turn (3)
            self.assertEqual(recon["outcomes"], {"ok": 1, "transport_error": 1})
            self.assertEqual((recon["planned_upstream"], recon["provider_requests"]), (3, 2))
            self.assertEqual(recon["problems"], [])
            self.assertEqual(summary["executed_sessions"], 1)
            seals = acceptance_drill.phase1_seal(run_dir, "drill-test",
                                                 Path(tmp) / "seals.json")
            unit = json.loads(seals.read_text(encoding="utf8"))["sealed"]["s1_star_3/multi_turn_drill"]["AB"]
            # from the outside the observer's request got no final reply: the
            # session never returned, so it cannot raise confidence
            self.assertEqual((unit["sessions"], unit["sessions_failed"]), (0, 1))
            self.assertEqual(unit["edges"], [])

    def test_budget_exhaustion_stops_and_reconciles_on_the_s1_double(self) -> None:
        # one s1 session plans 12 calls: a budget of 12 runs it exactly to the
        # cap, and the second session is skipped before anything is sent --
        # the conservative gate, not a mid-send stop (that is exercised on the
        # cheaper synthetic chain in test_review_1212_batch2)
        with tempfile.TemporaryDirectory(prefix="sr-drill-") as tmp:
            summary, _run_dir = self._run(tmp, budget=12, reps=2)
            self.assertEqual(summary["actual_provider_requests"], 12)
            self.assertEqual(summary["caps"], {"provider_requests": 12, "local_forwards": None})
            recon = summary["reconciliation"]
            self.assertEqual(recon["within_cap"], True)
            self.assertEqual(recon["problems"], [])
            self.assertEqual([s["reason"] for s in summary["skipped_sessions"]], ["budget"])


if __name__ == "__main__":
    unittest.main()
