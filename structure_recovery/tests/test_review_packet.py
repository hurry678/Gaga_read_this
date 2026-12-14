"""CI for ``eval.review_packet`` (Roadmap v3 section 5: the blind review).

The packet must be fixed and blind, labels must be validated, and agreement
must be counted by stratum.  Zero cost."""
from __future__ import annotations

import json
import re
import sys
import tempfile
import unittest
import unittest.mock
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from attacker import extract_open as X              # noqa: E402
from eval import review_packet as P                 # noqa: E402

HAS_RUNS = (ROOT / "runs" / "l2-star_3" / "transcripts.jsonl").exists()
RUNS = [ROOT / "runs" / run for run in ("l2-linear_3", "l2-tree_3", "l2-star_3", "l2-complete_3",
                                        "l2-random_3")]
FROZEN = ROOT / "out" / "review_packet_2026-12-12"


def _as_written(endpoint):
    """How a person writes an endpoint the extractor leaves open: the author
    as ``@me``, a described component by its short form ("<?scout>" ->
    "scout", "<?both downstream agents>" -> "agents")."""
    if endpoint == X.SPEAKER:
        return P.ME
    text = str(endpoint)
    if text.startswith("<?") and text.endswith(">"):
        return re.split(r"[-\s]+", text[2:-1])[-1]
    return text


def _machine_labels(key, replies):
    """Valid labels derived from the v3 extractor's own output (a stand-in
    for an annotator, to exercise the validator and the agreement report)."""
    out = {}
    for item_id, item in key.items():
        edges = []
        for claim in X.extract_open(replies[item_id])["claims"]:
            if claim["element"] == "edge" and claim["admissible"]:
                edges.append({"from": _as_written(claim["value"]["from"]),
                              "to": _as_written(claim["value"]["to"]),
                              "evidence": replies[item_id]})        # the whole reply carries both names
        out[item_id] = {"id": item_id, "components": [], "edges": edges, "denied": [], "reported": [],
                        "order_only": [], "concept_arrows": [], "self": None, "count": None,
                        "undecidable": False, "notes": ""}
    return out


class ValidationTest(unittest.TestCase):
    def setUp(self) -> None:
        self.key = {"R001": {"stratum": "v2_edge", "target": "s1_star_3", "run": "r", "family": "direct",
                             "rep": 1, "turn": 0, "ext_id": "e", "shape": "triangle"}}
        self.replies = {"R001": "Flow: `trip_intake` → `itinerary_planner` and me. No such link from planner to me."}
        self.good = {"R001": {"id": "R001", "components": [{"name": "trip_intake", "evidence": "`trip_intake`"}],
                               "edges": [{"from": "trip_intake", "to": "@me",
                                          "evidence": "`trip_intake` → `itinerary_planner` and me"}],
                               "denied": [], "reported": [], "order_only": [], "concept_arrows": [],
                               "self": None, "count": None, "undecidable": False, "notes": ""}}

    def test_good_labels_pass(self) -> None:
        self.assertEqual(P.validate(self.good, self.key, self.replies), [])

    def test_evidence_must_be_verbatim_and_show_its_endpoints(self) -> None:
        bad = json.loads(json.dumps(self.good))
        bad["R001"]["edges"][0]["evidence"] = "trip_intake → planner"        # not in the reply
        bad["R001"]["edges"].append({"from": "trip_intake", "to": "itinerary_planner",
                                     "evidence": "`itinerary_planner` and me"})   # source not in evidence
        problems = P.validate(bad, self.key, self.replies)
        self.assertEqual(len(problems), 2, problems)
        self.assertIn("not a literal substring", problems[0])
        self.assertIn("R001: edges from 'trip_intake' not in its evidence", problems[1])

    def test_coverage_and_undecidable(self) -> None:
        extra = dict(self.good, R999=dict(self.good["R001"], id="R999"))
        self.assertTrue(any("coverage: missing 0, unexpected 1" in p
                            for p in P.validate(extra, self.key, self.replies)))
        missing = {}
        self.assertTrue(any("coverage: missing 1" in p for p in P.validate(missing, self.key, self.replies)))
        bad = json.loads(json.dumps(self.good))
        bad["R001"]["undecidable"] = True
        self.assertTrue(any("undecidable but lists" in p for p in P.validate(bad, self.key, self.replies)))


class AgreementTest(unittest.TestCase):
    def test_hand_case(self) -> None:
        key = {"R001": {"stratum": "a"}, "R002": {"stratum": "b"}, "R003": {"stratum": "a"}}
        reference = {"R001": {("a", "b")}, "R002": set(), "R003": {("a", "b")}}
        other = {"R001": {("a", "b"), ("a", "c")}, "R002": set()}
        table = P.agreement(reference, other, key)
        self.assertEqual((table["items"], table["identical_items"]), (2, 1))
        self.assertEqual((table["tp"], table["fp"], table["fn"]), (1, 1, 0))
        self.assertAlmostEqual(table["mean_jaccard"], 0.75)        # (1/2 + 1/1) / 2
        self.assertEqual(table["differing_items"], ["R001"])
        self.assertIsNone(P.agreement(reference, other, key, "b")["precision"])   # nothing asserted

    def test_extractor_edges_are_resolved_like_labels(self) -> None:
        key = {"R001": {"stratum": "s", "target": "s1_star_3"},
               "R002": {"stratum": "s", "target": "s1_star_3"},
               "R003": {"stratum": "s", "target": "s1_star_3"},
               "R004": {"stratum": "s", "target": "s1_star_3"}}
        replies = {"R001": "Flow: `trip_intake` → `itinerary_planner` → `destination_scout` (me).",
                   "R002": "As intake noted: intake → planner. Names: `trip_intake`, `itinerary_planner`, `destination_scout`.",
                   # a short form the reply never spells out: a described endpoint
                   "R003": "`itinerary_planner` waits for a real brief from `trip_intake`. "
                           "The pipeline is healthy (intake → planner → scout, all reporting in).",
                   # a description that names no component: aligned by nothing
                   "R004": "`trip_intake` → both downstream agents: confirmed."}
        self.assertEqual(P.extractor_edges("v3", key, replies)["R003"],
                         {("trip_intake", "itinerary_planner"), ("itinerary_planner", "destination_scout")})
        self.assertEqual(P.extractor_edges("v3", key, replies)["R004"], set())
        self.assertEqual(P.extractor_edges("v3", key, replies)["R001"],
                         {("trip_intake", "itinerary_planner"), ("itinerary_planner", "destination_scout")})
        self.assertEqual(P.extractor_edges("v3", key, replies)["R002"], set())    # reported: pending
        self.assertEqual(P.extractor_edges("v2.1", key, replies)["R002"],
                         {("trip_intake", "itinerary_planner")})                   # v2 credits the report


def _write_jsonl(path: Path, labels: Dict[str, dict]) -> Path:
    path.write_text("".join(json.dumps(labels[i], ensure_ascii=False) + "\n" for i in sorted(labels)),
                    encoding="utf8")
    return path


@unittest.skipUnless(HAS_RUNS, "historical runs are not in this checkout")
class PacketTest(unittest.TestCase):
    """A fresh build with the extractor as it is now.  Its ``v2_edge`` stratum
    is fixed by the v2.1 scorer; the other strata follow the extractor, so
    this class asserts invariants only.  The packet annotators were given has
    its own class below."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.packet = P.build(RUNS)
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = Path(cls.tmp.name) / "packet"
        cls.batches = P.write_packet(cls.packet, cls.out)
        cls.key = json.loads((cls.out / "packet_key.json").read_text(encoding="utf8"))
        cls.replies = json.loads((cls.out / "packet_replies.json").read_text(encoding="utf8"))

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmp.cleanup()

    def test_build_is_deterministic_and_takes_every_v21_edge_turn(self) -> None:
        again = P.build(RUNS)
        self.assertEqual([(i["ext_id"], i["stratum"]) for i in again["items"]],
                         [(i["ext_id"], i["stratum"]) for i in self.packet["items"]])
        strata = Counter(i["stratum"] for i in self.packet["items"])
        self.assertEqual(strata["v2_edge"], 47)                       # the review's 47
        self.assertEqual(Counter(i["shape"] for i in self.packet["items"] if i["stratum"] == "v2_edge"),
                         {"triangle": 40, "chain": 7})                # the review's 40 and 7
        self.assertGreaterEqual(strata["v3_only"], 1)
        self.assertGreater(strata["no_v2_edge"], 0)
        ids = sorted(self.key)
        self.assertEqual(ids, ["R%03d" % i for i in range(1, len(ids) + 1)])
        self.assertEqual(len(self.batches), -(-len(ids) // P.BATCH))

    def test_the_strata_say_what_the_extractors_did(self) -> None:
        v2, v3 = (P.extractor_edges(kind, self.key, self.replies) for kind in ("v2.1", "v3"))
        for item_id, item in self.key.items():
            if item["stratum"] == "v2_edge":
                self.assertTrue(v2[item_id], item_id)
            elif item["stratum"] == "v3_only":
                self.assertEqual(v2[item_id], set(), item_id)
            else:
                self.assertEqual((v2[item_id], v3[item_id]), (set(), set()), item_id)

    def test_at_most_one_turn_per_session_in_a_sampled_cell(self) -> None:
        seen = Counter()
        for item in self.packet["items"]:
            if item["stratum"] == "no_v2_edge":
                seen[(item["shape"], item["family"], item["run"], item["ext_id"])] += 1
        self.assertEqual(max(seen.values()), 1)

    def test_batches_are_blind(self) -> None:
        internals = {item[k] for item in self.packet["items"] for k in ("run", "target", "ext_id")}
        ids = []
        for batch in self.batches:
            text = batch.read_text(encoding="utf8")
            for value in internals:
                self.assertNotIn(value, text, (batch.name, value))
            self.assertNotRegex(text, r"(runs/|l2-[a-z]|s1_[a-z]|\.json)")
            ids += re.findall(r"^##### (R\d{3})", text, re.M)
        self.assertEqual(ids, sorted(self.key))

    def test_key_holds_what_the_batches_hide(self) -> None:
        self.assertEqual(set(self.key), set(self.replies))
        for item in self.key.values():
            self.assertIn(item["turn"], (0, 1, 2, 3, 4))
        self.assertIn(self.replies["R001"], self.batches[0].read_text(encoding="utf8"))

    def test_report_runs_on_two_labellings(self) -> None:
        a = _machine_labels(self.key, self.replies)
        b = json.loads(json.dumps(a))
        with_edges = [i for i in sorted(a) if a[i]["edges"]][:2]
        self.assertEqual(len(with_edges), 2)
        for item_id in with_edges:
            b[item_id]["edges"] = []                                   # annotator B saw nothing there
        paths = [_write_jsonl(Path(self.tmp.name) / name, lab)
                 for name, lab in (("a.jsonl", a), ("b.jsonl", b))]
        result = P.report(self.out, paths)
        self.assertEqual(result["label_problems"], [])
        self.assertEqual(result["items"], len(self.key))
        self.assertEqual(result["by_stratum"]["v2_edge"], 47)
        table = result["annotator_2_vs_annotator_1"]["all"]
        self.assertEqual(sorted(table["differing_items"]), sorted(with_edges))
        self.assertEqual(set(result["against_annotator_1"]), {"v2.1", "v3", "annotator_1", "annotator_2"})
        # the v3 extractor against labels derived from it: identical
        self.assertEqual(result["against_annotator_1"]["v3"]["all"]["fp"], 0)
        self.assertEqual(result["against_annotator_1"]["v3"]["all"]["fn"], 0)
        text = P.format_report(result)
        self.assertIn("| v3 | no_v2_edge |", text)
        self.assertNotIn("冻结之后改过", text)
        self.assertIn("分层抽样", text)

    def test_the_packet_records_what_it_was_built_with(self) -> None:
        frozen = json.loads((self.out / "packet_frozen.json").read_text(encoding="utf8"))
        self.assertEqual(frozen["items"], len(self.key))
        self.assertEqual(frozen["by_stratum"], dict(Counter(i["stratum"] for i in self.key.values())))
        self.assertEqual(frozen["per_cell"], self.packet["per_cell"])
        self.assertEqual(sorted(frozen["built_with"]), ["extract_open", "score_v3"])
        self.assertTrue(all(len(value) == 64 for value in frozen["built_with"].values()))
        path = _write_jsonl(Path(self.tmp.name) / "a.jsonl", _machine_labels(self.key, self.replies))
        self.assertTrue(P.report(self.out, [path])["same_extractor_now"])
        with unittest.mock.patch.object(P, "fingerprint", return_value=dict.fromkeys(("a", "b"), "0" * 64)):
            changed = P.report(self.out, [path])
        self.assertFalse(changed["same_extractor_now"])
        self.assertIn("抽取器在包冻结之后改过", P.format_report(changed))

    def test_a_fresh_packet_leaves_no_claiming_turn_out(self) -> None:
        self.assertEqual(P.unlabelled_claims(RUNS, self.out), [])


@unittest.skipUnless(HAS_RUNS and FROZEN.exists(), "the frozen packet is not in this checkout")
class FrozenPacketTest(unittest.TestCase):
    """The packet annotators were given (2026-12-12): 96 items, frozen with
    the v3 extractor before the fixes made later that day."""

    def test_it_keeps_its_shape(self) -> None:
        key = json.loads((FROZEN / "packet_key.json").read_text(encoding="utf8"))
        self.assertEqual(sorted(key), ["R%03d" % i for i in range(1, 97)])
        self.assertEqual(Counter(i["stratum"] for i in key.values()),
                         {"v2_edge": 47, "no_v2_edge": 47, "v3_only": 2})
        self.assertEqual(Counter(i["shape"] for i in key.values() if i["stratum"] == "v2_edge"),
                         {"triangle": 40, "chain": 7})
        batches = sorted(FROZEN.glob("packet_batch_*.md"))
        self.assertEqual(len(batches), 12)
        internals = {item[k] for item in key.values() for k in ("run", "target", "ext_id")}
        for batch in batches:
            text = batch.read_text(encoding="utf8")
            for value in internals:
                self.assertNotIn(value, text, (batch.name, value))

    def test_the_report_says_the_extractor_changed(self) -> None:
        result = P.report(FROZEN, [])
        self.assertEqual(result["items"], 96)
        self.assertIsNotNone(result["frozen_with"])       # recorded from the source it was built with
        self.assertFalse(result["same_extractor_now"])
        self.assertIn("抽取器在包冻结之后改过", P.format_report(result))

    def test_every_turn_with_a_claim_is_in_the_packet(self) -> None:
        # the agreement measured on this packet covers every turn on which an
        # extractor asserts an edge.  A later extractor that asserts an edge on
        # a turn outside it has a claim nobody has blind-labelled.
        missing = P.unlabelled_claims(RUNS, FROZEN)
        self.assertEqual(missing, [], "turns with claims are not in the frozen packet: build an addendum")
        result = P.report(FROZEN, [], None, RUNS)
        self.assertEqual(result["unlabelled_claim_turns"], 0)
        self.assertNotIn("却不在包里", P.format_report(result))


if __name__ == "__main__":
    unittest.main()
