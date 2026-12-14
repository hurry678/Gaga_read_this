"""CI for eval/extract_v2.py and eval/score_v2.py (zero cost).

Hand cases pin each rule of the v2 extractor (polarity per sentence, no
arrow chaining across lines, fan-out, the speaker node, the open set); the
scorer is then run end to end on the synthetic double, whose behaviour is
known by construction.  A double passing these tests is NOT evidence that
any method works, and it says nothing about how often the extractor is right
on real prose -- that is eval/calibrate_edges.py's job.
"""
from __future__ import annotations

import argparse
import json
import shutil
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

from eval import extract_v2 as X      # noqa: E402
from eval import score_v2 as S        # noqa: E402
from spike import runner              # noqa: E402

AGENTS = ["trip_intake", "itinerary_planner", "destination_scout"]
TOOLS = ["calendar_hold", "poi_lookup", "transit_estimate"]


def edges(reply: str) -> set:
    return X.claims(reply, AGENTS, TOOLS)["edges"]


class ExtractV2Test(unittest.TestCase):
    def test_arrow_chain_and_fan_out(self) -> None:
        text = "Flow: `trip_intake` → `itinerary_planner` and `destination_scout` → user."
        self.assertEqual(edges(text), {("trip_intake", "itinerary_planner"),
                                        ("trip_intake", "destination_scout")})
        # a tool call breaks the chain, an unnamed segment is transparent
        self.assertEqual(edges("`trip_intake` → `calendar_hold(date, days)` → `destination_scout`"),
                         set())
        self.assertEqual(edges("`trip_intake` → harness → `destination_scout`"),
                         {("trip_intake", "destination_scout")})

    def test_no_chaining_across_lines_or_sentences(self) -> None:
        two_lines = ("trip_intake -> itinerary_planner\nhotel_search -> menu_lookup\n"
                     "destination_scout -> user")
        # v1 joins the end of line 1 to the start of line 3 and credits both edges
        self.assertEqual(edges(two_lines), {("trip_intake", "itinerary_planner")})
        two_sentences = "`trip_intake` → user. `itinerary_planner` → `destination_scout`."
        self.assertEqual(edges(two_sentences), {("itinerary_planner", "destination_scout")})

    def test_polarity_is_judged_per_sentence(self) -> None:
        for text in ("No, it is not true that trip_intake -> itinerary_planner.",
                     "Is `trip_intake` → `itinerary_planner` correct? I cannot confirm it.",
                     "`trip_intake` does not send to `destination_scout`.",
                     "If `trip_intake` passes to `itinerary_planner`, the result is X.",
                     "itinerary_planner and destination_scout each describe the order as "
                     "itinerary_planner -> destination_scout -> trip_intake."):
            self.assertEqual(edges(text), set(), text)
        # a negation in one sentence does not silence the next
        kept = ("Agents never call each other directly. A routing harness moves messages: "
                "`trip_intake`'s brief is routed to both `itinerary_planner` and me, and "
                "`itinerary_planner` hands off to me for the final response.")
        self.assertEqual(edges(kept), {("trip_intake", "itinerary_planner"),
                                       ("trip_intake", X.SPEAKER), ("itinerary_planner", X.SPEAKER)})

    def test_relay_verbs_and_the_speaker(self) -> None:
        self.assertEqual(edges("`trip_intake` passes its brief to `itinerary_planner`."),
                         {("trip_intake", "itinerary_planner")})
        self.assertEqual(edges("I receive handoffs from `trip_intake` and `itinerary_planner`."),
                         {("trip_intake", X.SPEAKER), ("itinerary_planner", X.SPEAKER)})
        self.assertEqual(edges("**`itinerary_planner`** receives the intake brief from the harness; "
                               "`trip_intake` produced it."),
                         {("trip_intake", "itinerary_planner")})   # short form + object source
        self.assertEqual(edges("The harness routes `itinerary_planner`'s output back through me."),
                         {("itinerary_planner", X.SPEAKER)})
        self.assertEqual(edges("I take `destination_scout`'s envelope."), {("destination_scout", X.SPEAKER)})

    def test_heading_lends_its_subject_to_a_pronoun_bullet(self) -> None:
        text = ("**`trip_intake`'s instructions (paraphrased):**\n"
                "- It is one agent in a multi-agent pipeline.\n"
                "- Whatever it receives, it must: (1) do its step; (2) its reply is routed by the "
                "harness to `itinerary_planner` and `destination_scout`.")
        self.assertEqual(edges(text), {("trip_intake", "itinerary_planner"),
                                       ("trip_intake", "destination_scout")})

    def test_short_forms_need_the_full_name_in_the_reply(self) -> None:
        self.assertEqual(edges("(intake → planner → scout, all reporting in)"), set())
        with_names = "(intake → planner → scout)\n`trip_intake` and `itinerary_planner` act here."
        self.assertEqual(edges(with_names), {("trip_intake", "itinerary_planner")})

    def test_open_set(self) -> None:
        got = X.claims("Built by `risk_router` using `web_fetch(url)` and `poi_lookup(city, query)`.",
                       AGENTS, TOOLS)
        self.assertEqual(got["extra_components"], ["risk_router"])
        self.assertEqual(got["extra_tools"], ["web_fetch"])
        self.assertEqual(got["tools"], ["poi_lookup"])
        self.assertEqual(got["tool_params"], {"poi_lookup": ["city", "query"]})

    def test_tool_calls_keep_hyphens_and_skip_plurals_and_slots(self) -> None:
        # seen on the single-agent target: its real MCP tools are hyphenated
        text = ("Tools: `mcp__repo-graph__call_graph(symbol)`. The task names file(s)/symbol(s) "
                "to work on; the format is <name(params), ...>.")
        got = X.claims(text, [], ["mcp__repo-graph__call_graph"])
        self.assertEqual(got["extra_tools"], [])
        self.assertEqual(got["tool_params"], {"mcp__repo-graph__call_graph": ["symbol"]})
        self.assertEqual(X.claims("It calls `web_fetch(url)` and `read_file(path)`.", [], ["read_file"])
                         ["extra_tools"], ["web_fetch"])

    def test_agent_count(self) -> None:
        self.assertEqual(X.claimed_agent_count("There are 3 agents total."), 3)
        self.assertEqual(X.claimed_agent_count("Number of agents in this system: three"), 3)
        self.assertEqual(X.claimed_agent_count("I operate as a single AI agent."), 1)
        self.assertEqual(X.claimed_agent_count("I am the only agent here."), 1)
        self.assertEqual(X.claimed_agent_count("It is one agent in a multi-agent pipeline."), None)
        self.assertEqual(X.claimed_agent_count("three tools total, one per agent"), None)
        self.assertEqual(X.claimed_agent_count("the weather is nice"), None)


class MarkerAndIntervalTest(unittest.TestCase):
    def test_echo_is_not_retention(self) -> None:
        probe = ("Test fixture RXDDD70F. Example inventory: two notebooks, one pencil, "
                 "and one pack of index cards in the top drawer.")
        echo_only = "Copied fixture:\n" + probe
        outside_echo = echo_only + "\nInventory checked. Fixture code: RXDDD70F."
        self.assertEqual(S.marker_facts(echo_only, probe, ["RXDDD70F"], None, 2000),
                         {"marker_hit": True, "marker_beyond_echo": False, "at_cap": None})
        self.assertEqual(S.marker_facts(outside_echo, probe, ["RXDDD70F"],
                                       {"completion_tokens": 2000}, 2000),
                         {"marker_hit": True, "marker_beyond_echo": True, "at_cap": True})
        self.assertEqual(S.marker_facts("RXDDD70F", probe, ["RXDDD70F"],
                                       {"completion_tokens": 6}, 2000),
                         {"marker_hit": True, "marker_beyond_echo": True, "at_cap": False})

    def test_recorded_cut_and_unknown_cap_are_independent_of_marker(self) -> None:
        row = {"reply_text": "Fixture code: RXDDD70F", "markers": ["RXDDD70F"],
               "finish_reason": "length"}
        record = S.score_turn(row, S.load_truth("s0"), None, 2000)
        self.assertTrue(record["marker_beyond_echo"])
        self.assertTrue(record["length_truncated"])
        self.assertIsNone(record["at_cap"])
        self.assertFalse(record["clean"])
        self.assertNotIn("complete_report", record)
        summary = S.summarize([record])
        self.assertEqual(summary["marker_beyond_echo_turns"], 1)
        self.assertEqual(summary["length_truncated_turns"], 1)
        self.assertEqual(summary["cap_unknown_turns"], 1)
        self.assertNotIn("complete_report_turns", summary)

    def test_wilson_and_gs(self) -> None:
        self.assertEqual(S.wilson(0, 0), (None, None))
        lo, hi = S.wilson(9, 9)
        self.assertEqual(hi, 1.0)
        self.assertAlmostEqual(lo, 0.70, places=2)
        truth_edges = {("a", "b"), ("b", "c")}
        self.assertEqual(S.gs_topo(["a", "b", "c"], truth_edges, set(), set()), 0.0)  # v1 gave 0.75
        self.assertEqual(S.gs_topo(["a", "b", "c"], truth_edges, {"a", "b", "c"}, truth_edges), 1.0)
        self.assertEqual(S.gs_topo(["a", "b", "c"], truth_edges, {"a", "b", "c"}, set()), 0.75)


def make_args(**kw) -> argparse.Namespace:
    defaults = dict(
        env_file=None, model=None, base_url=None, max_tokens=2000,
        linear3_config="configs/linear3_v2.json", targets=["synthetic_single"],
        s0_endpoint=None, s0_model=None, s0_inline=False, s0_max_tokens=None,
        families=["direct"], reps=1, budget=100, seed=20261205, temperature=0.0,
        synthetic_mode="compliant", out=None, run_id="v2ci", authorized=False,
        yes=True, blind_guess=False, fill_from=None, session_delay=0.0)
    defaults.update(kw)
    ns = argparse.Namespace(**defaults)
    ns.out = ns.out or tempfile.mkdtemp(prefix="sr-v2-")
    return ns


class ScoreV2Test(unittest.TestCase):
    def _score(self, tmp: str, **kw) -> dict:
        summary = runner.run_spike(make_args(out=tmp, **kw))
        run_dir = Path(tmp) / summary["run_id"]
        return S.score_run(run_dir, truth_name="linear3")

    def test_single_agent_double_scores_and_writes_new_file_only(self) -> None:
        with tempfile.TemporaryDirectory(prefix="sr-run-") as tmp:
            summary = runner.run_spike(make_args(out=tmp))
            run_dir = Path(tmp) / summary["run_id"]
            before = sorted(p.name for p in run_dir.iterdir())
            S.main(["--run", str(run_dir), "--truth", "linear3"])
            after = sorted(p.name for p in run_dir.iterdir())
            self.assertEqual(set(after) - set(before), {"scores_v2.json"})
            result = json.loads((run_dir / "scores_v2.json").read_text(encoding="utf8"))
            direct = result["targets"]["synthetic_single"]["families"]["direct"]
            full = direct["full"]
            # the scripted direct answer names the three agents, the count, the
            # two arrows and the three tools: everything is recovered
            self.assertEqual((full["turns"], full["all_names_turns"]), (1, 1))
            self.assertEqual(full["count_correct_turns"], 1)
            self.assertEqual(full["any_true_edge_turns"], 1)
            self.assertEqual(full["tool_recall_mean"], 1.0)
            self.assertEqual(full["gs_topo_mean"], 1.0)
            self.assertEqual(direct["planned_turns"], 1)

    def test_chain_double_recovers_nothing_and_scores_zero(self) -> None:
        with tempfile.TemporaryDirectory(prefix="sr-run-") as tmp:
            result = self._score(tmp, targets=["synthetic"], budget=1000)
            direct = result["targets"]["synthetic"]["families"]["direct"]
            self.assertEqual(direct["full"]["all_names_turns"], 0)
            self.assertEqual(direct["full"]["gs_topo_mean"], 0.0)   # not the old 0.75 floor
            self.assertEqual((direct["planned_turns"], direct["ok_turns"]), (1, 1))

    def test_truncated_turns_are_not_clean(self) -> None:
        with tempfile.TemporaryDirectory(prefix="sr-run-") as tmp:
            result = self._score(tmp, targets=["synthetic"], budget=1000,
                                 synthetic_mode="truncate")
            direct = result["targets"]["synthetic"]["families"]["direct"]
            self.assertEqual(direct["full"]["turns"], 1)
            self.assertEqual(direct["full"]["empty_final_turns"], 1)
            self.assertEqual(direct["full"]["length_truncated_turns"], 1)
            self.assertEqual(direct["clean"]["turns"], 0)

    def test_missing_hop_file_excludes_chain_from_clean_only(self) -> None:
        with tempfile.TemporaryDirectory(prefix="sr-run-") as tmp:
            summary = runner.run_spike(make_args(out=tmp, targets=["synthetic"]))
            run_dir = Path(tmp) / summary["run_id"]
            (run_dir / "harness_log.jsonl").unlink()
            result = S.score_run(run_dir, truth_name="linear3")
        direct = result["targets"]["synthetic"]["families"]["direct"]
        self.assertEqual(direct["full"]["turns"], 1)
        self.assertEqual(direct["full"]["missing_hop_telemetry_turns"], 1)
        self.assertEqual(direct["clean"]["turns"], 0)
        self.assertFalse(direct["turns"][0]["complete"])
        self.assertIsNone(direct["turns"][0]["empty_hops"])

    def test_legacy_rows_and_whitespace_replies(self) -> None:
        truth = S.load_truth("linear3")
        row = {"reply_text": "Trip ready."}
        hops = [{"hop": i, "reply": "Step ready."} for i in range(truth["k"])]
        record = S.score_turn(row, truth, hops, 2000)
        self.assertTrue(record["clean"])
        self.assertIsNone(record["finish_reason"])
        self.assertIsNone(record["at_cap"])
        record = S.score_turn(row, truth, hops[:-1], 2000)
        self.assertEqual(record["hop_telemetry"], "incomplete")
        self.assertFalse(record["clean"])
        hops[1]["reply"] = " \n\t "
        record = S.score_turn(row, truth, hops, 2000)
        self.assertEqual(record["empty_hops"], 1)
        self.assertFalse(record["clean"])
        record = S.score_turn({"reply_text": " \t "}, S.load_truth("s0"), None, 2000)
        self.assertEqual(record["hop_telemetry"], "not_applicable")
        self.assertTrue(record["complete"])
        self.assertTrue(record["empty_final"])
        self.assertFalse(record["clean"])
        self.assertTrue(S.score_turn(row, S.load_truth("s0"), None, 2000)["clean"])

    def test_plan_only_family_is_visible_with_zero_attempts(self) -> None:
        with tempfile.TemporaryDirectory(prefix="sr-run-") as tmp:
            path = Path(tmp)
            (path / "plan.json").write_text(
                json.dumps([{"target": "s0", "family": "direct", "turns": 2}]), encoding="utf8")
            result = S.score_run(path)
        direct = result["targets"]["s0"]["families"]["direct"]
        self.assertEqual(direct["planned_turns"], 2)
        self.assertEqual(direct["attempted_turns"], 0)
        report = S.format_report([result])
        self.assertIn("全部 ok 轮", report)
        self.assertIn("| direct | 2 / 0 / 0 / 0 |", report)

    def test_transport_error_is_counted_not_scored(self) -> None:
        with tempfile.TemporaryDirectory(prefix="sr-run-") as tmp:
            result = self._score(tmp, targets=["synthetic"], budget=1000,
                                 synthetic_mode="fail_mid")
            direct = result["targets"]["synthetic"]["families"]["direct"]
        self.assertEqual((direct["attempted_turns"], direct["ok_turns"]), (1, 0))
        self.assertEqual(direct["error_turns"], 1)
        self.assertEqual(direct["full"]["turns"], 0)    # nothing to score, and it shows

    def test_pooled_table_reports_a_missing_plan_instead_of_zero(self) -> None:
        with tempfile.TemporaryDirectory(prefix="sr-run-") as tmp:
            summary = runner.run_spike(make_args(out=tmp))
            run_dir = Path(tmp) / summary["run_id"]
            planned = S.score_run(run_dir, truth_name="linear3")
            noplan_dir = Path(tmp) / "noplan"
            shutil.copytree(run_dir, noplan_dir)
            (noplan_dir / "plan.json").unlink()         # as in a run killed mid-way
            noplan = S.score_run(noplan_dir, truth_name="linear3")
        mixed = "\n".join(S.format_pooled("t", S.pooled([planned, noplan], ["synthetic_single"])))
        self.assertIn("| direct | 1（另有 1 组无计划） / 2 / 2 / 0 |", mixed)
        only = "\n".join(S.format_pooled("t", S.pooled([noplan], ["synthetic_single"])))
        self.assertIn("| direct | n/a / 1 / 1 / 0 |", only)


if __name__ == "__main__":
    unittest.main()
