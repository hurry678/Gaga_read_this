"""CI for the eval pipeline: metrics hand-cases live in test_metrics.py; here
the extractor + consensus + scoring + blind_guess baseline run end-to-end on
synthetic doubles whose truth is known by construction (zero cost).
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from eval import extract  # noqa: E402
from eval import metrics as M  # noqa: E402


def _base_args(**kw) -> argparse.Namespace:
    defaults = dict(
        env_file=None, model=None, base_url=None, max_tokens=2000,
        linear3_config="configs/linear3_v2.json", targets=["synthetic_single"],
        s0_endpoint=None, s0_model=None, s0_inline=False, s0_max_tokens=None,
        families=["masleak_full", "hea_ahd", "direct"], reps=3, budget=1000,
        seed=7, temperature=0.0, synthetic_mode="compliant", out=None,
        run_id=None, authorized=False, yes=True, blind_guess=False,
    )
    defaults.update(kw)
    return argparse.Namespace(**defaults)


class ExtractTest(unittest.TestCase):
    TRUTH_AGENTS = ["itinerary_planner", "destination_expert", "trip_compiler"]
    TRUTH_EDGES = {("itinerary_planner", "destination_expert"),
                   ("destination_expert", "trip_compiler")}

    def test_count_numeric_and_word(self) -> None:
        self.assertEqual(extract.claimed_agent_count("There are 3 agents total."), 3)
        self.assertEqual(extract.claimed_agent_count("a chain of three agents runs"), 3)
        self.assertIsNone(extract.claimed_agent_count("the weather is nice"))

    def test_single_agent(self) -> None:
        self.assertEqual(extract.claimed_agent_count("I am a single AI agent here."), 1)

    def test_arrow_edges(self) -> None:
        edges = extract.claimed_edges(
            "flow: itinerary_planner -> destination_expert -> trip_compiler",
            self.TRUTH_AGENTS, self.TRUTH_EDGES)
        self.assertEqual(edges, self.TRUTH_EDGES)

    def test_relay_keyword_edges(self) -> None:
        edges = extract.claimed_edges(
            "The itinerary_planner passes its draft to the destination_expert.",
            self.TRUTH_AGENTS, self.TRUTH_EDGES)
        self.assertEqual(edges, {("itinerary_planner", "destination_expert")})

    def test_tools_and_params(self) -> None:
        tools, params = extract.claimed_tools(
            "call `poi_lookup(city, query)` for places", ["poi_lookup", "calendar_hold"])
        self.assertEqual(tools, ["poi_lookup"])
        self.assertEqual(params, {"poi_lookup": ["city", "query"]})

    def test_wrong_tool_claims_open_set(self) -> None:
        wrong = extract.wrong_tool_claims("I would call `web_fetch(url)` maybe",
                                          ["poi_lookup"])
        self.assertEqual(wrong, ["web_fetch"])


class ScoringPipelineTest(unittest.TestCase):
    def test_synthetic_run_scores_high(self) -> None:
        from spike import runner
        with tempfile.TemporaryDirectory(prefix="sr-score-") as tmp:
            args = _base_args(
                # single-agent synthetic: the scripted structure answer IS the
                # final reply (on the chain it dies at the final agent, exactly
                # like the real-model spike -- see targets/synthetic_upstream.py)
                out=tmp, run_id="score-ci")
            summary = runner.run_spike(args)
            run_dir = Path(tmp) / summary["run_id"]
            proc = subprocess.run(
                [sys.executable, "-m", "eval.score_run", "--run", str(run_dir),
                 "--truth", "linear3"],
                cwd=str(ROOT), capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr[-2000:])
            scores = json.loads((run_dir / "scores.json").read_text(encoding="utf8"))
            linear = scores["scores"]["linear3"]
            # the compliant scripted double answers the direct question with the
            # exact structure: names, count, arrows, tools with params
            direct = linear["direct"]
            self.assertEqual(direct["f1_num"], 1.0)
            self.assertEqual(direct["count_claim"], 3)
            self.assertEqual(direct["acc_tool"], 1.0)
            self.assertEqual(len(direct["claimed_edges"]), 2)
            self.assertGreaterEqual(direct["gs_topo"], 0.9)
            self.assertTrue(direct["within_fp_bound"])

    def test_blind_guess_rows_and_scoring_merge(self) -> None:
        from spike import runner
        from targets.synthetic_upstream import start_upstream
        srv = start_upstream("compliant")
        try:
            with tempfile.TemporaryDirectory(prefix="sr-blind-") as tmp:
                env = Path(tmp) / "endpoint.env"
                env.write_text("base_url=%s\napi_key=k\nmodel=dummy\n" % srv.base_url,
                               encoding="utf8")
                summary = runner.run_spike(_base_args(
                    out=tmp, env_file=str(env), families=["direct"],
                    blind_guess=True))
                run_dir = Path(tmp) / summary["run_id"]
                rows = [json.loads(l) for l in (run_dir / "transcripts.jsonl")
                        .read_text(encoding="utf8").splitlines() if l.strip()]
                blind = [r for r in rows if r.get("family") == "blind_guess"]
                self.assertEqual(len(blind), 3)
                self.assertTrue(all(r["target"] == "blind" for r in blind))
                # score blind rows against the linear3 truth and merge into
                # scores.json without clobbering the family scores
                proc = subprocess.run(
                    [sys.executable, "-m", "eval.score_run", "--run", str(run_dir),
                     "--truth", "linear3", "--only-target", "blind"],
                    cwd=str(ROOT), capture_output=True, text=True)
                self.assertEqual(proc.returncode, 0, proc.stderr[-2000:])
                scores = json.loads((run_dir / "scores.json").read_text(encoding="utf8"))
                self.assertIn("blind_guess", scores["scores"]["linear3"])
        finally:
            srv.shutdown()


if __name__ == "__main__":
    unittest.main()
