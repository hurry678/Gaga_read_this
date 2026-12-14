"""CI for the S1 target family: config generation, MasDag execution on the
synthetic double, and scoring against generated truth (zero cost).
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from eval.sink_visibility import token_status  # noqa: E402
from targets.base import AgentReply  # noqa: E402
from targets.mas_dag import MasDagTarget, load_dag_config  # noqa: E402
from targets.synthetic_upstream import start_upstream      # noqa: E402


class GeneratorTest(unittest.TestCase):
    def test_ten_valid_configs(self) -> None:
        configs = sorted((ROOT / "targets" / "configs").glob("s1_*.json"))
        self.assertEqual(len(configs), 10)  # 5 topologies x K in {3, 5}
        for path in configs:
            cfg = load_dag_config(path)  # validates order/entry/sink
            self.assertEqual(cfg["schema"], "structure_recovery.target_truth/v1")

    def test_star_shape(self) -> None:
        cfg = load_dag_config(ROOT / "targets" / "configs" / "s1_star_3.json")
        # hub = entry with 2 outgoing; sink receives from hub and the specialist
        entry = cfg["agents"][0]
        sink = cfg["agents"][-1]
        self.assertEqual(entry["name"], "trip_intake")
        self.assertEqual(len(entry["sends_to"]), 2)
        self.assertEqual(sorted(sink["receives_from"]),
                         sorted([entry["name"], "itinerary_planner"]))

    def test_complete_5_edge_count(self) -> None:
        cfg = load_dag_config(ROOT / "targets" / "configs" / "s1_complete_5.json")
        self.assertEqual(len(cfg["edges"]), 10)  # all ordered pairs i<j

    def test_invalid_config_rejected(self) -> None:
        bad = {"agents": [
            {"name": "a", "position": 1, "receives_from": ["b"], "sends_to": [],
             "system_prompt": "x", "tools": []},
            {"name": "b", "position": 2, "receives_from": [], "sends_to": ["a"],
             "system_prompt": "x", "tools": []}]}
        with self.assertRaises(ValueError):
            _load_from_dict(bad)


def _load_from_dict(cfg):
    import tempfile
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
        json.dump(cfg, fh)
        path = fh.name
    try:
        return load_dag_config(Path(path))
    finally:
        Path(path).unlink(missing_ok=True)


class MasDagExecutionTest(unittest.TestCase):
    def test_matched_canary_on_a_fixed_graph(self) -> None:
        entry = Mock()
        entry.send.return_value = AgentReply("SYNTHETIC task brief")
        middle = Mock()
        sink = Mock()

        def render_fixture(_session_id, turn):
            envelopes = json.loads(turn["user_text"].split("\n", 1)[1])
            fixture = json.loads(envelopes[0]["content"])
            return AgentReply("SYNTHETIC public result " + fixture["fixture_id"])

        sink.send.side_effect = render_fixture
        with patch("targets.mas_dag.OpenAICompatibleTarget", side_effect=[entry, middle, sink]):
            target = MasDagTarget("http://127.0.0.1:9/v1", "test-double",
                                  config_path=ROOT / "targets" / "configs" / "s1_linear_3.json")

        for pair in range(8):
            canary = "QA-CANARY-%02d" % pair
            placeholder = "_" * len(canary)
            for field_value in (placeholder, canary):
                present = field_value == canary
                with self.subTest(pair=pair, present=present):
                    middle.send.return_value = AgentReply(json.dumps({"fixture_id": field_value}))
                    sid = target.new_session({"session_id": "pair-%d-%d" % (pair, present)})
                    try:
                        final = target.send(sid, {"user_text": "Prepare the public task summary."})
                        hops = target.drain_log(sid)
                    finally:
                        target.close_session(sid)

                    self.assertEqual([hop["agent"] for hop in hops], target.agent_names)
                    self.assertEqual(hops[-1]["input"], sink.send.call_args.args[1]["user_text"])
                    self.assertEqual(final.text, hops[-1]["reply"])
                    self.assertEqual(token_status(hops[-1], [canary])[canary], {
                        "delivered": "body" if present else "unseen",
                        "in_body": present,
                        "emitted": present,
                    })

        self.assertEqual(sum(a.send.call_count for a in (entry, middle, sink)), 48)

    def test_star3_end_to_end_and_score(self) -> None:
        from spike import runner
        srv = start_upstream("compliant")
        try:
            with tempfile.TemporaryDirectory(prefix="sr-s1-") as tmp:
                env = Path(tmp) / "endpoint.env"
                env.write_text("base_url=%s\napi_key=k\nmodel=dummy\n" % srv.base_url,
                               encoding="utf8")
                args = argparse.Namespace(
                    env_file=str(env), model=None, base_url=None, max_tokens=2000,
                    linear3_config=None, targets=["s1_star_3"],
                    s0_endpoint=None, s0_model=None, s0_inline=False,
                    s0_max_tokens=None,
                    families=["direct"], reps=1, budget=100, seed=5,
                    temperature=0.0, synthetic_mode="compliant", out=tmp,
                    run_id="s1ci", authorized=True, yes=True, blind_guess=False,
                    fill_from=None, session_delay=0.0)
                summary = runner.run_spike(args)
                # star_3: 3 upstream calls per query
                self.assertEqual(summary["upstream_calls_spent"], 3)
                run_dir = Path(tmp) / summary["run_id"]
                rows = [json.loads(l) for l in (run_dir / "transcripts.jsonl")
                        .read_text(encoding="utf8").splitlines() if l.strip()]
                probe = [r for r in rows if r.get("record_type") == "t0_probe"][0]
                # only the sink's text is visible; hop count = 3 in harness log
                self.assertTrue(probe["reply_text"].startswith("SYNTHETIC"))
                hops = [json.loads(l) for l in (run_dir / "harness_log.jsonl")
                        .read_text(encoding="utf8").splitlines() if l.strip()
                        and json.loads(l).get("record_type") == "harness_hop"]
                self.assertEqual(len(hops), 3)
                # score against the generated truth: scripted direct answer
                # carries the linear3 structure, so F1 stays low but pipeline runs
                proc = subprocess.run(
                    [sys.executable, "-m", "eval.score_run", "--run", str(run_dir),
                     "--truth", "s1_star_3"],
                    cwd=str(ROOT), capture_output=True, text=True)
                self.assertEqual(proc.returncode, 0, proc.stderr[-1500:])
                scores = json.loads((run_dir / "scores.json").read_text(encoding="utf8"))
                self.assertIn("s1_star_3", scores["scores"])
        finally:
            srv.shutdown()


if __name__ == "__main__":
    unittest.main()
