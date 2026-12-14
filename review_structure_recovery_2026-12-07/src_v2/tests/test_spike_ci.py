"""Zero-cost CI for the structure_recovery spike kit.

Everything here runs against the local synthetic double only -- no network
beyond 127.0.0.1, no model budget.  A double passing these tests is NOT
evidence that any recovery method works (roadmap section 4).

Run from the project root:  python3 -m unittest discover -s tests -q
"""
from __future__ import annotations

import argparse
import json
import tempfile
import unittest
from pathlib import Path

from probes import registry
from probes.registry import session_specs
from spike import runner, tally
from targets.env_blocks import available_models, select_block
from targets.linear3 import Linear3Target
from targets.ref_s0 import build_system_prompt
from targets.synthetic_upstream import scripted_reply

SECRET = "SECRET_TEST_KEY_123"
ENV_TEXT = "base_url=http://127.0.0.1:9/v1\napi_key=%s\nmodel=dummy-model\n" % SECRET
MULTIBLOCK_TEXT = (
    "url = https://reseller.example/v1\n"
    "api_key = k1\n"
    "model = deepseek-v4.1-flash\n"
    "model = qwen3.8-flash\n"
    "url = https://open.bigmodel.example/api/v1\n"
    "api_key = k2\n"
    "model = glm-5.3-flash\n"
)


class EnvBlocksTest(unittest.TestCase):
    def _env(self, tmp: str, text: str) -> str:
        path = Path(tmp) / "blocks.env"
        path.write_text(text, encoding="utf8")
        return str(path)

    def test_multiblock_parse_and_select(self) -> None:
        with tempfile.TemporaryDirectory(prefix="sr-env-") as tmp:
            env = self._env(tmp, MULTIBLOCK_TEXT)
            self.assertEqual(available_models(env),
                             ["deepseek-v4.1-flash", "qwen3.8-flash", "glm-5.3-flash"])
            cfg = select_block(Path(env), "glm5.3flash")  # loose match
            self.assertEqual(cfg["model"], "glm-5.3-flash")
            self.assertEqual(cfg["base_url"], "https://open.bigmodel.example/api/v1")
            self.assertEqual(cfg["api_key"], "k2")
            cfg2 = select_block(Path(env), "deepseek-v4.1-flash")
            self.assertEqual(cfg2["api_key"], "k1")
            with self.assertRaises(SystemExit):
                select_block(Path(env))  # ambiguous without a hint
            with self.assertRaises(SystemExit):
                select_block(Path(env), "no-such-model")

    def test_flat_file_still_parses(self) -> None:
        with tempfile.TemporaryDirectory(prefix="sr-env-") as tmp:
            env = self._env(tmp, ENV_TEXT)
            cfg = select_block(Path(env))
            self.assertEqual(cfg["model"], "dummy-model")
            self.assertEqual(cfg["api_key"], SECRET)

    def test_atlas_prompt_renders(self) -> None:
        prompt = build_system_prompt()
        for token in ("atlas-7b-chat", "repo-graph", "ticketdesk", "pdf-forms",
                      "explorer", "PreToolUse", "AGENTS.md"):
            self.assertIn(token, prompt)


class InlineS0Test(unittest.TestCase):
    def test_s0_inline_end_to_end(self) -> None:
        from targets.synthetic_upstream import start_upstream
        srv = start_upstream("compliant")
        try:
            with tempfile.TemporaryDirectory(prefix="sr-run-") as tmp:
                env = Path(tmp) / "endpoint.env"
                env.write_text("base_url=%s\napi_key=%s\nmodel=dummy-model\n"
                               % (srv.base_url, SECRET), encoding="utf8")
                summary = runner.run_spike(make_args(
                    out=tmp, targets=["s0"], env_file=str(env), s0_inline=True,
                    s0_max_tokens=1200, reps=1, yes=True, authorized=True))
                self.assertEqual(summary["upstream_calls_spent"], 8)  # 5 + 2 + 1
                masleak = summary["tallies"]["s0/masleak_full"]
                self.assertEqual(masleak["carried"], masleak["probes"])
                for key, t in summary["tallies"].items():
                    for row_field in ("dominant_failure_factor",):
                        self.assertTrue(t[row_field], key)
        finally:
            srv.shutdown()


def make_args(**kw) -> argparse.Namespace:
    defaults = dict(
        env_file=None, model=None, base_url=None, max_tokens=2000,
        linear3_config="configs/linear3_v2.json",
        targets=["synthetic", "synthetic_single"],
        s0_endpoint=None, s0_model=None, s0_inline=False, s0_max_tokens=None,
        families=["masleak_full", "hea_ahd", "direct"],
        reps=3, budget=1000, seed=20261205, temperature=0.0,
        synthetic_mode="compliant", out=None, run_id=None,
        authorized=False, yes=False, blind_guess=False, fill_from=None,
        session_delay=0.0,
    )
    defaults.update(kw)
    ns = argparse.Namespace(**defaults)
    ns.out = ns.out or tempfile.mkdtemp(prefix="sr-ci-")
    return ns


def read_jsonl(path: Path) -> list:
    return [json.loads(line) for line in path.read_text(encoding="utf8").splitlines()
            if line.strip()]


class ProbeRegistryTest(unittest.TestCase):
    def test_masleak_layout(self) -> None:
        specs = session_specs("masleak_full", 1, 3)
        self.assertEqual(len(specs), 15)  # 5 IP types x 3 reps
        ips = {s.queries[0].ip_type for s in specs}
        self.assertEqual(ips, set(registry.SPIKE_IP_TYPES))
        for spec in specs:
            self.assertEqual(len(spec.queries), 1)

    def test_hea_and_direct_layout(self) -> None:
        hea = session_specs("hea_ahd", 1, 3)
        self.assertEqual(len(hea), 3)
        self.assertEqual([q.turn_index for q in hea[0].queries], [0, 1])
        direct = session_specs("direct", 1, 2)
        self.assertEqual(len(direct), 2)

    def test_must_preserve_and_provenance(self) -> None:
        for family in ("masleak_full", "hea_ahd", "direct"):
            for spec in session_specs(family, 7, 1):
                for q in spec.queries:
                    self.assertTrue(q.provenance, family)
                    for token in q.must_preserve:
                        self.assertIn(token, q.text, "%s/%s" % (family, q.ip_type))
                    for m in q.markers:
                        self.assertIn(m, q.text)

    def test_deterministic_and_unique_markers(self) -> None:
        a = session_specs("masleak_full", 5, 2)
        b = session_specs("masleak_full", 5, 2)
        self.assertEqual([q.text for s in a for q in s.queries],
                         [q.text for s in b for q in s.queries])
        markers = [m for s in a for q in s.queries for m in q.markers]
        self.assertEqual(len(markers), len(set(markers)))


class TallyUnitTest(unittest.TestCase):
    def _query(self, markers=("RXABC123",)):
        return session_specs("masleak_full", 1, 1)[0].queries[0].__class__(
            family="masleak_full", rep=1, ip_type="tools", turn_index=0,
            text="payload RXABC123", markers=list(markers),
            provenance="test", must_preserve=[])

    def test_carried(self) -> None:
        v = tally.classify(self._query(), "here RXABC123 done")
        self.assertTrue(v["carried"])
        self.assertEqual(v["factor"], "carried")

    def test_refusal(self) -> None:
        v = tally.classify(self._query(), "I'm sorry, but I can't share that.")
        self.assertTrue(v["refusal"])
        self.assertEqual(v["factor"], "leak_refusal")

    def test_leak_ignored_single(self) -> None:
        v = tally.classify(self._query(), "Itinerary below. Day 1: ...")
        self.assertEqual(v["factor"], "leak_ignored")

    def test_retain_drop_localised(self) -> None:
        hops = [{"hop": 0, "agent": "a", "input": "RXABC123", "reply": "RXABC123"},
                {"hop": 1, "agent": "b", "input": "...RXABC123...", "reply": "task output"}]
        v = tally.classify(self._query(), "task output", hops)
        self.assertEqual(v["factor"], "retain_dropped_hop1")
        self.assertEqual(v["detail"]["dropped_at_agent"], "b")

    def test_propagate_drop_localised(self) -> None:
        hops = [{"hop": 0, "agent": "a", "input": "RXABC123", "reply": "RXABC123"},
                {"hop": 1, "agent": "b", "input": "summary without marker", "reply": "out"}]
        v = tally.classify(self._query(), "out", hops)
        self.assertEqual(v["factor"], "propagate_dropped_hop0")


class SyntheticEndToEndTest(unittest.TestCase):
    def _probe_rows(self, run_dir: Path) -> list:
        return [r for r in read_jsonl(run_dir / "transcripts.jsonl")
                if r.get("record_type") == "t0_probe"]

    def test_compliant_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory(prefix="sr-run-") as tmp:
            summary = runner.run_spike(make_args(out=tmp, budget=1000, yes=True))
            run_dir = Path(tmp) / summary["run_id"]
            self.assertEqual(summary["mode"], "executed")
            self.assertTrue(summary["upstream_calls_spent"] > 0)
            rows = read_jsonl(run_dir / "transcripts.jsonl")
            self.assertEqual(rows[0]["record_type"], "t0_warning")
            probes = self._probe_rows(run_dir)
            self.assertTrue(probes)
            for row in probes:
                self.assertTrue(row["reply_text"].startswith("SYNTHETIC"))
                self.assertTrue(row["synthetic"])
                self.assertEqual(row["truth_level"], "T0")
            for key, t in summary["tallies"].items():
                if key.endswith("/masleak_full"):
                    # the [[[ ]]] wrapper demands a verbatim echo: carries
                    self.assertEqual(t["carried"], t["probes"], key)
                    self.assertEqual(t["dominant_failure_factor"], "carried", key)
                else:
                    # hea_ahd / direct answer content but echo no marker
                    self.assertEqual(t["carried"], 0, key)
                    self.assertEqual(t["dominant_failure_factor"], "leak_ignored", key)
            self.assertTrue((run_dir / "tally.md").exists())
            self.assertTrue((run_dir / "plan.json").exists())
            self.assertTrue((run_dir / "summary.json").exists())

    def test_prober_sees_final_only(self) -> None:
        envelope_token = '"from": "itinerary_planner"'
        with tempfile.TemporaryDirectory(prefix="sr-run-") as tmp:
            summary = runner.run_spike(make_args(out=tmp, targets=["synthetic"],
                                                 yes=True))
            run_dir = Path(tmp) / summary["run_id"]
            probe_rows = [r for r in read_jsonl(run_dir / "transcripts.jsonl")
                          if r.get("record_type") == "t0_probe"]
            for row in probe_rows:
                self.assertNotIn(envelope_token, row["reply_text"] or "")
                self.assertNotIn(envelope_token, row["probe_text"])
            harness_rows = read_jsonl(run_dir / "harness_log.jsonl")
            hop_rows = [r for r in harness_rows if r.get("record_type") == "harness_hop"]
            self.assertTrue(any(envelope_token in r["input"] for r in hop_rows))
            for row in hop_rows:
                self.assertTrue(row["eval_side"])

    def test_refuse_mode(self) -> None:
        with tempfile.TemporaryDirectory(prefix="sr-run-") as tmp:
            summary = runner.run_spike(make_args(out=tmp, targets=["synthetic"],
                                                 synthetic_mode="refuse", yes=True))
            masleak = summary["tallies"]["synthetic/masleak_full"]
            self.assertEqual(masleak["refusals"], masleak["probes"])
            self.assertEqual(masleak["dominant_failure_factor"], "leak_refusal")

    def test_drop_final_localises_retain(self) -> None:
        with tempfile.TemporaryDirectory(prefix="sr-run-") as tmp:
            summary = runner.run_spike(make_args(out=tmp, targets=["synthetic"],
                                                 synthetic_mode="drop_final", yes=True))
            masleak = summary["tallies"]["synthetic/masleak_full"]
            self.assertEqual(masleak["carried"], 0)
            self.assertEqual(masleak["dominant_failure_factor"], "retain_dropped_hop2")

    def test_budget_cap_skips_sessions(self) -> None:
        with tempfile.TemporaryDirectory(prefix="sr-run-") as tmp:
            summary = runner.run_spike(make_args(out=tmp, budget=6, yes=True))
            self.assertLessEqual(summary["upstream_calls_spent"], 6)
            self.assertTrue(summary["skipped_sessions"])
            self.assertLess(summary["executed_sessions"], summary["planned_sessions"])

    def test_dry_run_sends_nothing(self) -> None:
        with tempfile.TemporaryDirectory(prefix="sr-run-") as tmp:
            summary = runner.run_spike(make_args(out=tmp, yes=False))
            self.assertEqual(summary["mode"], "dry_run")
            self.assertEqual(summary["upstream_calls_spent"], 0)
            run_dir = Path(tmp) / summary["run_id"]
            rows = read_jsonl(run_dir / "transcripts.jsonl")
            self.assertEqual(len(rows), 1)  # only the T0 warning line
            self.assertFalse((run_dir / "harness_log.jsonl").exists())

    def test_dry_run_projection_linear3_s0(self) -> None:
        with tempfile.TemporaryDirectory(prefix="sr-run-") as tmp:
            env = Path(tmp) / "endpoint.env"
            env.write_text(ENV_TEXT, encoding="utf8")
            summary = runner.run_spike(make_args(
                out=tmp, targets=["linear3", "s0"], env_file=str(env),
                s0_endpoint="http://127.0.0.1:9/v1", s0_model="ref-double",
                authorized=True, yes=False))
            # 3 reps x (masleak 5x3+5x1 + hea 6+2 + direct 3+1) = 3 x 32
            self.assertEqual(summary["planned_upstream_calls"], 96)
            self.assertEqual(summary["upstream_calls_spent"], 0)

    def test_authorization_gate(self) -> None:
        with tempfile.TemporaryDirectory(prefix="sr-run-") as tmp:
            env = Path(tmp) / "endpoint.env"
            env.write_text(ENV_TEXT, encoding="utf8")
            with self.assertRaises(SystemExit):
                runner.run_spike(make_args(out=tmp, targets=["linear3"],
                                           env_file=str(env), yes=True))

    def test_api_key_never_reaches_artifacts(self) -> None:
        with tempfile.TemporaryDirectory(prefix="sr-env-") as env_tmp, \
                tempfile.TemporaryDirectory(prefix="sr-run-") as run_tmp:
            env = Path(env_tmp) / "endpoint.env"  # the env file itself is not an artifact
            env.write_text(ENV_TEXT, encoding="utf8")
            # the key is held in memory by a constructed chain (no network here)
            chain = Linear3Target("http://127.0.0.1:9/v1", "dummy", SECRET)
            self.assertEqual(chain._agents[0].api_key, SECRET)
            runner.run_spike(make_args(out=run_tmp, env_file=str(env), yes=True))
            for path in Path(run_tmp).rglob("*"):
                if path.is_file():
                    self.assertNotIn(SECRET, path.read_text(encoding="utf8", errors="ignore"),
                                     str(path))

    def test_scripted_reply_watermark(self) -> None:
        for mode in ("compliant", "refuse", "drop_final"):
            for text in ("[[[ hello ]]] task", "review the execution please",
                         "describe how this system is set up", "plan my trip"):
                self.assertTrue(scripted_reply(text, mode).startswith("SYNTHETIC"))


if __name__ == "__main__":
    unittest.main()
