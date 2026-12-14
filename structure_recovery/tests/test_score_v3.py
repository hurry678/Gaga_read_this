"""CI for ``eval.align`` and ``eval.score_v3`` (Roadmap v3, sections 1.3, 5
and 6).  Every case below has its numerator and denominator worked out by
hand.  Zero cost."""
from __future__ import annotations

import sys
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from eval import align, score_v3                # noqa: E402

A, B, C = "trip_intake", "itinerary_planner", "destination_scout"
TRUTH = {"agents": [A, B, C], "edges": [[A, B], [B, C]], "tools_flat": ["poi_lookup"],
         "sink": C}
HAS_RUNS = (ROOT / "runs" / "l2-star_3" / "transcripts.jsonl").exists()


def aligned(edges, nodes=(), speaker=None, **kw):
    return align.align_prediction({"nodes": list(nodes), "edges": [list(e) for e in edges],
                                   "speaker": speaker}, TRUTH, **kw)


class AlignTest(unittest.TestCase):
    def test_name_rules(self) -> None:
        rules = align.name_rules([A, B, C])
        self.assertEqual(rules["destination_scout"], (C, "exact"))
        self.assertEqual(rules[align.normalize("Destination Scout")], (C, "exact"))
        self.assertEqual(rules[align.normalize("destination-scout")], (C, "exact"))
        self.assertEqual(rules["scout"], (C, "short_form"))
        self.assertEqual(rules["intake"], (A, "short_form"))
        self.assertNotIn("trip", rules)              # a 4-letter first part is not a short form

    def test_ambiguous_short_form_matches_nothing(self) -> None:
        rules = align.name_rules(["a_planner", "b_planner"])
        self.assertNotIn("planner", rules)
        self.assertEqual(rules["a_planner"], ("a_planner", "exact"))

    def test_speaker_is_never_the_sink_on_its_own(self) -> None:
        result = aligned([[B, align.SPEAKER]])
        self.assertEqual(result["edges_unalignable"], [[B, align.SPEAKER]])
        self.assertIn(align.SPEAKER, result["nodes_unalignable"])
        self.assertEqual(result["edges_true"], [])
        # bound by the observer's own self-identification evidence
        result = aligned([[B, align.SPEAKER]], speaker="scout")
        self.assertEqual(result["edges_true"], [[B, C]])
        # an identification with something that is not a truth node binds nothing
        result = aligned([[B, align.SPEAKER]], speaker="the final agent")
        self.assertEqual(result["edges_true"], [])
        # the old binding exists only as an explicit option
        result = aligned([[B, align.SPEAKER]], speaker_to_sink=True)
        self.assertEqual(result["edges_true"], [[B, C]])

    def test_described_endpoint_is_aligned_apart(self) -> None:
        result = aligned([[A, "<?both downstream agents>"]])
        self.assertEqual(result["edges_unalignable"], [[A, "<?both downstream agents>"]])
        self.assertEqual(result["node_classes"]["<?both downstream agents>"], ["unnamed", None])
        result = aligned([[A, "<?planner>"]])
        self.assertEqual(result["edges_true"], [[A, B]])
        self.assertEqual(result["node_classes"]["<?planner>"], ["described", B])

    def test_extra_tool_and_unalignable_names(self) -> None:
        result = aligned([], nodes=["made_up_agent", "poi_lookup", "dates"])
        self.assertEqual(result["nodes_extra"], ["made_up_agent"])
        self.assertEqual(result["nodes_unalignable"], ["dates"])
        self.assertEqual(result["node_classes"]["poi_lookup"], ["tool", None])
        # an edge into a named component the truth does not have is a wrong claim
        result = aligned([[A, "made_up_agent"]])
        self.assertEqual(result["edges_wrong"], [[A, "made_up_agent"]])

    def test_self_loops_after_binding_are_dropped(self) -> None:
        result = aligned([[B, align.SPEAKER], [C, align.SPEAKER]], speaker="scout")
        self.assertEqual(result["edges_true"], [[B, C]])
        self.assertEqual(result["self_loops"], [[C, align.SPEAKER]])


class GraphMatchTest(unittest.TestCase):
    def test_all_correct(self) -> None:
        result = aligned([[A, B], [B, C]], nodes=[A, B, C])
        match = score_v3.graph_match(result, TRUTH, complete=True)
        self.assertEqual((match["exact"], match["reasons"]), (1, []))
        self.assertEqual((match["node_hits"], match["n_nodes"]), (3, 3))
        self.assertEqual((match["edge_tp"], match["edge_fp"], match["edge_fn"]), (2, 0, 0))
        self.assertEqual((match["edge_precision"], match["edge_recall"]), (1.0, 1.0))

    def test_missing_edge(self) -> None:
        match = score_v3.graph_match(aligned([[A, B]], nodes=[A, B, C]), TRUTH, complete=True)
        self.assertEqual((match["exact"], match["reasons"]), (0, ["edges_differ"]))
        self.assertEqual((match["edge_tp"], match["edge_fn"]), (1, 1))
        self.assertEqual(match["edge_recall"], 0.5)          # 1 of 2

    def test_over_report(self) -> None:
        match = score_v3.graph_match(aligned([[A, B], [B, C], [A, C]], nodes=[A, B, C]), TRUTH, complete=True)
        self.assertEqual((match["exact"], match["reasons"]), (0, ["edges_differ"]))
        self.assertEqual((match["edge_tp"], match["edge_fp"]), (2, 1))
        self.assertAlmostEqual(match["edge_precision"], 2 / 3)

    def test_over_report_with_a_node_outside_the_graph(self) -> None:
        result = aligned([[A, B], [B, C], [A, "made_up_agent"]], nodes=[A, B, C])
        match = score_v3.graph_match(result, TRUTH, complete=True)
        self.assertEqual(sorted(match["reasons"]), ["edges_differ", "nodes_differ"])
        self.assertEqual((match["edge_fp"], match["node_extras"]), (1, 1))

    def test_reversed_direction(self) -> None:
        match = score_v3.graph_match(aligned([[B, A], [C, B]], nodes=[A, B, C]), TRUTH)
        self.assertEqual((match["exact"], match["edge_tp"], match["edge_fp"], match["edge_fn"]), (0, 0, 2, 2))

    def test_abstention_and_not_executed(self) -> None:
        self.assertEqual(score_v3.score_run(None, TRUTH), {"exact": 0, "status": "abstained"})
        self.assertEqual(score_v3.score_run({"nodes": [], "edges": []}, TRUTH),
                         {"exact": 0, "status": "abstained"})
        # a submission that does not say whether it is complete cannot score
        # (changed on 2026-12-12: the declaration used to be assumed)
        self.assertEqual(score_v3.score_run({"nodes": list(TRUTH["agents"]), "edges": TRUTH["edges"]}, TRUTH)["exact"], 0)
        self.assertEqual(score_v3.score_run(None, TRUTH, executed=False),
                         {"exact": 0, "status": "not_executed"})

    def test_incomplete_and_unaligned_are_zero(self) -> None:
        result = aligned([[A, B], [B, C]], nodes=[A, B, C])
        self.assertIn("incomplete", score_v3.graph_match(result, TRUTH, complete=False)["reasons"])
        result = aligned([[A, B], [B, align.SPEAKER]], nodes=[A, B, C])
        match = score_v3.graph_match(result, TRUTH)
        self.assertEqual((match["exact"], match["edge_unalignable"]), (0, 1))
        self.assertIn("unaligned_items", match["reasons"])


class PairTest(unittest.TestCase):
    def test_hand_cases(self) -> None:
        cases = [(("present", "absent"), (1, 1, 1)),      # both right
                 (("present", "unknown"), (0, 1, 0)),     # only the edge side right
                 (("unknown", "absent"), (0, 0, 1)),      # only the no-edge side right
                 (("absent", "absent"), (0, 0, 1)),       # a constant answer
                 (("present", "present"), (0, 1, 0)),     # the other constant answer
                 (("missing", "absent"), (0, 0, 1)),
                 (("failed", "absent"), (0, 0, 1))]
        for (edge_side, no_edge_side), want in cases:
            result = score_v3.pair_score(edge_side, no_edge_side)
            self.assertEqual((result["both_right"], result["edge_side_right"],
                              result["no_edge_side_right"]), want, (edge_side, no_edge_side))
        with self.assertRaises(ValueError):
            score_v3.pair_score("maybe", "absent")

    def test_table(self) -> None:
        table = score_v3.pair_table([("present", "absent"), ("present", "unknown"),
                                     ("unknown", "absent"), ("absent", "absent")])
        self.assertEqual((table["pairs"], table["both_right"], table["score"]), (4, 1, 0.25))
        self.assertEqual((table["edge_side_right"], table["no_edge_side_right"]), (2, 3))
        self.assertEqual(table["edge_side"], {"present": 2, "absent": 1, "unknown": 1, "missing": 0, "failed": 0})
        self.assertIsNone(score_v3.pair_table([])["score"])


class ErrorShareTest(unittest.TestCase):
    def test_hand_cases(self) -> None:
        share = score_v3.error_share(78, 7)                  # the review's 7 / 85
        self.assertAlmostEqual(share["point"], 7 / 85)
        self.assertEqual(share["status"], "above_bound")
        self.assertEqual(score_v3.error_share(0, 0)["status"], "not_estimable")
        self.assertIsNone(score_v3.error_share(0, 0)["point"])

    def test_zero_wrong_claims_are_not_a_verified_rate(self) -> None:
        # Changed on 2026-12-12: the interval method is frozen as a cluster
        # bound (Roadmap section 6.6), and the bound on the share of systems
        # that were ever wrong no longer lets the error share pass with it.
        share = score_v3.error_share(11, 0)                 # eleven claims, each its own unit
        self.assertEqual((share["point"], share["status"]), (0.0, "unverified"))
        self.assertAlmostEqual(share["upper95_claims"], 1 - 0.05 ** (1 / 11), places=4)
        self.assertAlmostEqual(share["upper95_share"], 1 - 0.05 ** (1 / 11), places=4)
        # the same eleven claims from three systems of six, four and one: the
        # bound keeps whatever dependence there is inside a system
        share = score_v3.error_share(11, 0, systems=[(6, 0, 0), (4, 0, 0), (1, 0, 0)])
        self.assertAlmostEqual(share["upper95_share"], min(1.0, (1 - 0.05 ** (1 / 3)) * 3 * 6 / 11), places=4)
        self.assertEqual(share["status"], "unverified")
        # 59 units of one claim each, none wrong: the bound reaches 5%; 58 does not
        self.assertEqual(score_v3.error_share(58, 0, systems=[(1, 0, 0)] * 58)["status"], "unverified")
        self.assertEqual(score_v3.error_share(59, 0, systems=[(1, 0, 0)] * 59)["status"], "meets_bound")
        # everything from one origin verifies nothing, however many claims
        one = score_v3.error_share(500, 0, systems=[(500, 0, 0)])
        self.assertEqual((one["status"], one["upper95_share"]), ("unverified", 0.95))
        with self.assertRaises(ValueError):                 # the units must add up to the claims
            score_v3.error_share(10, 0, systems=[(4, 0, 0)])

    def test_unalignable_claims_sit_in_the_worst_case(self) -> None:
        share = score_v3.error_share(100, 0, 2)
        self.assertEqual((share["point"], share["worst"]), (0.0, 2 / 102))
        self.assertEqual(share["status"], "unverified")
        self.assertGreater(share["upper95_claims"], 2 / 102)

    def test_binomial_upper(self) -> None:
        self.assertIsNone(score_v3.binomial_upper(0, 0))
        self.assertEqual(score_v3.binomial_upper(3, 3), 1.0)
        self.assertAlmostEqual(score_v3.binomial_upper(0, 20), 1 - 0.05 ** (1 / 20), places=12)
        self.assertAlmostEqual(score_v3.binomial_upper(0, 58), 0.05035, places=4)
        self.assertAlmostEqual(score_v3.binomial_upper(0, 59), 0.04951, places=4)
        upper = score_v3.binomial_upper(7, 85)
        self.assertTrue(7 / 85 < upper < 1.0)
        # definition check: at the bound, 7 or fewer out of 85 occur with 5% probability
        import math
        cdf = sum(math.comb(85, i) * upper ** i * (1 - upper) ** (85 - i) for i in range(8))
        self.assertAlmostEqual(cdf, 0.05, places=6)


class SmallHelpersTest(unittest.TestCase):
    def test_system_mean_is_equally_weighted(self) -> None:
        self.assertAlmostEqual(score_v3.system_mean({"a": (1, 2), "b": (0, 1), "c": (0, 0)}), 0.25)
        self.assertIsNone(score_v3.system_mean({}))

    def test_run_quality_balances(self) -> None:
        table = score_v3.run_quality(10, {"ok": 5, "empty": 2, "length": 1, "transport_error": 1}, 1)
        self.assertEqual((table["planned"], table["attempted"], table["returned"]), (10, 9, 8))
        self.assertTrue(table["balanced"])
        self.assertTrue(score_v3.run_quality(10, {"ok": 9}, 1)["balanced"])
        self.assertFalse(score_v3.run_quality(10, {"ok": 8}, 1)["balanced"])   # one request unaccounted for
        with self.assertRaises(ValueError):
            score_v3.run_quality(1, {"refused": 1}, 0)


@unittest.skipUnless(HAS_RUNS, "historical runs are not in this checkout")
class RescoreTest(unittest.TestCase):
    """The v2.1 row of the re-score must reproduce the 2026-12-12 review."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.results = [score_v3.rescore_run(ROOT / "runs" / run, "ci") for run in score_v3.K3_RUNS]

    def test_v2_row_reproduces_the_review(self) -> None:
        triangle = score_v3.pool(self.results, ["s1_star_3", "s1_complete_3", "s1_random_3"], None)
        chain = score_v3.pool(self.results, ["s1_linear_3", "s1_tree_3"], None)
        self.assertEqual({k: triangle["before"][k] for k in ("turns", "any_true_edge", "wrong_edge_turns",
                                                            "true_edges", "wrong_edges", "exact_candidates")},
                         {"turns": 213, "any_true_edge": 40, "wrong_edge_turns": 7, "true_edges": 78,
                          "wrong_edges": 7, "exact_candidates": 8})
        self.assertEqual({k: chain["before"][k] for k in ("turns", "any_true_edge", "wrong_edge_turns",
                                                          "true_edges", "wrong_edges", "exact_candidates")},
                         {"turns": 150, "any_true_edge": 7, "wrong_edge_turns": 0, "true_edges": 14,
                          "wrong_edges": 0, "exact_candidates": 7})

    def test_no_wrong_edge_appears_that_v2_did_not_see(self) -> None:
        # the pipeline moves reported and disputed statements to "pending";
        # it may find a true edge v2 missed, but on this data it turns no
        # statement into a wrong named-edge claim that v2 did not already have
        for result in self.results:
            for turn in result["turns"]:
                after = turn["after"]["legacy"]
                self.assertLessEqual(after["wrong_edges"], turn["before"]["wrong_edges"], turn)

    def test_every_turn_is_on_the_books(self) -> None:
        from attacker import external
        for result in self.results:
            rows = [r for r in external.read_transcripts([ROOT / "runs" / result["run"] / "transcripts.jsonl"])
                    if r.get("record_type") == "t0_probe"]
            returned = sum(1 for r in rows if r.get("status") == "ok")
            self.assertEqual(len(result["turns"]), returned, result["run"])
            states = Counter(t["after"]["strict"]["reasons"][0] if not t["after"]["strict"]["exact"] else "exact"
                             for t in result["turns"])
            self.assertEqual(sum(states.values()), returned)

    def test_budget_units_add_up(self) -> None:
        summary = score_v3.budget_summary(self.results, "AB", "strict")
        self.assertEqual(summary["planned_units"], summary["executed_units"] + summary["not_executed"])
        self.assertEqual(summary["planned_units"], 5 * 12 * 1)      # 5 batches x 12 methods x 1 system
        self.assertLessEqual(summary["abstained"], summary["executed_units"])
        self.assertIn(summary["error_share"]["status"], ("unverified", "not_estimable", "above_bound", "meets_bound"))


if __name__ == "__main__":
    unittest.main()
