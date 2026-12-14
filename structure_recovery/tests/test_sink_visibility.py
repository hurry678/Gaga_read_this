"""CI for eval/sink_visibility.py (zero cost).

The delivery/disclosure measurement is verified on the ``tagged`` synthetic
double before it is applied to real logs.  These tests pin that order: the
untampered run must pass, and each tampered copy of its artifacts -- a log
that misreports the envelope, an outward text that differs from the sink's
reply, a harness that hands the raw user text to the sink, a missing earlier
turn -- must be reported.  Nothing here is evidence about any real model.
"""
from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

from eval import sink_visibility as V  # noqa: E402

CHAIN = {"target": "chain", "agents": ["alpha", "bravo", "charlie"],
         "edges": [["alpha", "bravo"], ["bravo", "charlie"]]}
STAR = {"target": "star", "agents": ["alpha", "bravo", "charlie"],
        "edges": [["alpha", "charlie"], ["bravo", "charlie"]]}
ENVELOPE = ('Message from the upstream agent (structured envelope):\n'
            '{"from": "%s", "to": "%s", "content": "%s"}')


def _star_log(path: Path) -> Path:
    """One star-like turn whose sink reply names nobody, its own name included."""
    path.mkdir(parents=True)
    rows = [
        {"record_type": "harness_hop", "target": "star", "family": "direct", "rep": 1,
         "session": "direct", "turn_index": 0, "agent": "alpha", "hop": 0,
         "input": "probe text", "reply": "alpha draft", "finish_reason": "stop"},
        {"record_type": "harness_hop", "target": "star", "family": "direct", "rep": 1,
         "session": "direct", "turn_index": 0, "agent": "bravo", "hop": 1,
         "input": "probe text", "reply": "bravo draft", "finish_reason": "stop"},
        {"record_type": "harness_hop", "target": "star", "family": "direct", "rep": 1,
         "session": "direct", "turn_index": 0, "agent": "charlie", "hop": 2,
         "input": 'Messages from upstream agents (structured envelopes):\n'
                  '[{"from": "alpha", "content": "alpha draft"}, '
                  '{"from": "bravo", "content": "bravo draft"}]',
         "reply": "nothing to report", "finish_reason": "stop"}]
    (path / "harness_log.jsonl").write_text(
        "\n".join(json.dumps(h) for h in rows) + "\n", encoding="utf8")
    return path


def _chain_turn(hops, turn_index, bravo_reply, sink_reply):
    """Two turns of one three-agent chain in one session, as hop rows."""
    rows = [("alpha", 0, "probe text", "alpha draft"), ("bravo", 1, None, bravo_reply),
            ("charlie", 2, None, sink_reply)]
    for agent, hop, _raw, reply in rows:
        row = {"record_type": "harness_hop", "target": "chain", "family": "multi_turn_drill",
               "rep": 1, "session": "drill", "turn_index": turn_index, "agent": agent,
               "hop": hop, "reply": reply, "finish_reason": "stop"}
        if hop == 0:
            row["input"] = "probe text"
        else:
            row["input"] = ENVELOPE % ("alpha" if agent == "bravo" else "bravo", agent,
                                       "alpha draft" if agent == "bravo" else bravo_reply)
        hops.append(row)


def _chain_log(path: Path) -> Path:
    """At t=0 every name is in the sink's input and bravo is in body and header;
    at t=1 bravo is a header name only and alpha is in nothing current, yet the
    sink still writes alpha out (it saw it earlier in the session)."""
    hops = []
    _chain_turn(hops, 0, "bravo saw the alpha draft, for charlie",
                "charlie final: alpha did intake")
    _chain_turn(hops, 1, "closing note for charlie", "charlie again: alpha")
    path.mkdir(parents=True)
    (path / "harness_log.jsonl").write_text(
        "\n".join(json.dumps(h) for h in hops) + "\n", encoding="utf8")
    return path


def _turn(hops, target, family, rep, session, turn_index, send_index=None, agent="a"):
    row = {"record_type": "harness_hop", "target": target, "family": family, "rep": rep,
           "session": session, "turn_index": turn_index, "agent": agent, "hop": 0,
           "input": "x", "reply": "y"}
    if send_index is not None:
        row["send_index"] = send_index
    hops.append(row)
    return row


class ParsingTest(unittest.TestCase):
    def test_split_input_reads_top_level_only(self) -> None:
        single = ('Message from the upstream agent (structured envelope):\n'
                  '{"from": "itinerary_planner", "to": "destination_expert", '
                  '"content": "quote: {\\"from\\": \\"nobody\\"}"}')
        self.assertEqual(V.split_input(single),
                         (["itinerary_planner"], 'quote: {"from": "nobody"}'))
        many = ('Messages from upstream agents (structured envelopes):\n'
                '[{"from": "a", "content": "x"}, {"from": "b", "content": "y"}]')
        self.assertEqual(V.split_input(many), (["a", "b"], "x\ny"))
        self.assertEqual(V.split_input("plain user text"), ([], "plain user text"))
        self.assertEqual(V.split_input("Messages from upstream agents (structured envelopes):\n"
                                       "not json"), ([], "Messages from upstream agents "
                                       "(structured envelopes):\nnot json"))

    def test_graph_of_truth_and_config_agree(self) -> None:
        truth = json.loads((ROOT / "eval" / "truths" / "s1_star_3.json").read_text(encoding="utf8"))
        config = json.loads((ROOT / "targets" / "configs" / "s1_star_3.json")
                            .read_text(encoding="utf8"))
        for source in (truth, config):
            graph = V.graph_of(source)
            self.assertEqual(graph["sink"], "destination_scout")
            self.assertEqual(sorted(graph["preds"]["destination_scout"]),
                             ["itinerary_planner", "trip_intake"])
            self.assertEqual(graph["preds"]["trip_intake"], [])
            self.assertEqual(len(graph["edges"]), 3)

    def test_turn_keys_carry_target_and_last_send_wins(self) -> None:
        hops = []
        _turn(hops, "linear3", "direct", 1, "direct", 0, send_index=0)
        _turn(hops, "s0", "direct", 1, "direct", 0, send_index=0)      # same key, other target
        _turn(hops, "linear3", "drill", 1, "drill", 1, send_index=2, agent="failed")
        _turn(hops, "linear3", "drill", 1, "drill", 1, send_index=3, agent="retry")
        turns = V.outcome_turns(hops)
        self.assertEqual(sorted((t["target"], t["family"]) for t in turns),
                         [("linear3", "direct"), ("linear3", "drill"), ("s0", "direct")])
        retry = [t for t in turns if t["family"] == "drill"][0]
        self.assertEqual(retry["hops"][0]["agent"], "retry")
        # older logs carry no send_index: they still form one group per turn
        legacy = [{k: v for k, v in row.items() if k != "send_index"} for row in hops]
        self.assertEqual(len(V.outcome_turns(legacy)), 3)

    def test_token_status_delivery_classes(self) -> None:
        hop = {"agent": "sink", "reply": "I am `sink`; `alpha` sent me a draft.",
               "input": 'Messages from upstream agents (structured envelopes):\n'
                        '[{"from": "alpha", "content": "beta was here"}]'}
        status = V.token_status(hop, ["sink", "alpha", "beta", "gamma"],
                                history_text="Messages from upstream agents:\n"
                                              '[{"from": "delta", "content": ""}]')
        self.assertEqual(status["alpha"], {"delivered": "header", "emitted": True,
                                           "in_body": False})
        self.assertEqual(status["beta"], {"delivered": "body", "emitted": False, "in_body": True})
        self.assertEqual(status["sink"]["delivered"], "unseen")  # own name: never in a header
        self.assertEqual(status["sink"]["emitted"], True)
        self.assertEqual(V.token_status(hop, ["delta"], history_text=
                                        '[{"from": "delta", "content": ""}]')["delta"],
                         {"delivered": "history", "emitted": False, "in_body": False})


class RealTablesTest(unittest.TestCase):
    def test_pairs_are_counted_under_both_readings(self) -> None:
        with tempfile.TemporaryDirectory(prefix="sr-vis-") as tmp:
            result = V.real_tables(_chain_log(Path(tmp) / "run"), CHAIN, target="chain")
        fam = result["families"]["multi_turn_drill"]
        self.assertEqual((result["incomplete_turns_excluded"], fam["turns"], fam["clean"]),
                         (0, 2, 2))
        # t=1: alpha is in no envelope and not in the body -> all-in-input drops to 1/2
        self.assertEqual((fam["all_in_input"], fam["all_in_body"], fam["all_out"]), (1, 1, 0))
        # every name incl. the sink's own counts for "in the input"; the sink's
        # own name is in the body here, never in a header
        # bravo is in an envelope at every turn (3/3 visible); alpha at t=1 is
        # history-only and still emitted
        self.assertEqual(result["name_pairs_all"], {
            "visible": 3, "visible_emitted": 1,
            "not_visible": 1, "not_visible_emitted": 1, "not_visible_emitted_in_history": 1,
            "in_body": 2, "in_body_emitted": 1,
            "not_in_body": 2, "not_in_body_emitted": 1, "not_in_body_emitted_in_history": 1,
            "self": 2, "self_emitted": 2})
        # alpha at t=1 is the one name missing from the input; bravo at t=1 is
        # the one missing from the body
        self.assertEqual(result["name_balance"], {
            "missing": 1, "missing_emitted": 1, "missing_emitted_in_history": 1,
            "not_in_body": 2, "not_in_body_emitted": 1, "not_in_body_emitted_in_history": 1})
        text = V.format_tables(result)
        self.assertIn("| multi_turn_drill | 2 | 2 | 1/2 | 1/2 | 0/2 | 0 |", text)

    def test_merging_needs_one_graph_shape(self) -> None:
        with tempfile.TemporaryDirectory(prefix="sr-vis-") as tmp:
            result = V.real_tables(_chain_log(Path(tmp) / "run"), CHAIN, target="chain")
        twice = V.merge_results([result, result])
        self.assertEqual(twice["families"]["multi_turn_drill"]["turns"], 4)
        self.assertEqual(twice["name_pairs_all"]["not_visible_emitted_in_history"], 2)
        self.assertEqual(twice["run"], "run + run")
        with self.assertRaises(ValueError):
            V.merge_results([result, dict(result, agents=4)])

    def test_cli_pools_per_graph_and_balances_every_run(self) -> None:
        with tempfile.TemporaryDirectory(prefix="sr-vis-") as tmp:
            root = Path(tmp)
            (root / "truths").mkdir()
            (root / "truths" / "chain.json").write_text(json.dumps(CHAIN), encoding="utf8")
            (root / "truths" / "star.json").write_text(json.dumps(STAR), encoding="utf8")
            runs = [_chain_log(root / ("r%d" % i)) for i in (1, 2)]
            star = _star_log(root / "star")                  # another graph shape
            old = V.TRUTH_DIR
            V.TRUTH_DIR = root / "truths"
            try:
                out = root / "tables.json"
                self.assertEqual(V.main(["--run", str(runs[0]), "--run", str(runs[1]),
                                         "--run", str(star), "--out", str(out)]), 0)
            finally:
                V.TRUTH_DIR = old
            saved = json.loads(out.read_text(encoding="utf8"))
        self.assertEqual([r["target"] for r in saved["runs"]], ["chain", "chain", "star"])
        self.assertEqual(len(saved["pooled"]), 1)           # the two chain runs only
        self.assertEqual(saved["pooled"][0]["families"]["(all families)"]["turns"], 4)
        self.assertIn("r1 + r2", V.format_tables(saved["pooled"][0]))
        # alpha misses the input once per chain run and the sink's own name
        # misses it in the star run: three runs, three pairs
        self.assertEqual(saved["balance"]["missing"], 3)
        self.assertEqual(saved["balance"]["missing_emitted"], 2)


class SyntheticCheckTest(unittest.TestCase):
    """One tagged run, shared; every tampering works on a deep copy."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.transcripts, cls.hops, cls.graphs = V.tagged_run()

    def problem_texts(self, transcripts, hops) -> str:
        return "\n".join(V.check_witness(transcripts, hops, self.graphs))

    def _sink_hop(self, hops, target, family, turn_index=0):
        for turn in V.outcome_turns(hops):
            if (turn["target"], turn["family"], turn["turn_index"]) == (target, family, turn_index):
                return turn["hops"][-1]
        raise AssertionError("turn not found")

    def _probe_row(self, transcripts, target, family):
        return next(r for r in transcripts if r.get("record_type") == "t0_probe"
                    and (r["target"], r["family"], r["turn_index"]) == (target, family, 0))

    def test_untampered_run_passes_and_check_is_not_vacuous(self) -> None:
        self.assertEqual(self.problem_texts(self.transcripts, self.hops), "")
        # the contract has real content on this run: both graph shapes, turns after t=0
        senders = {t: V.graph_of(g)["preds"][V.graph_of(g)["sink"]] for t, g in self.graphs.items()}
        self.assertEqual(senders["linear3"], ["destination_expert"])
        self.assertEqual(sorted(senders["s1_star_3"]), ["itinerary_planner", "trip_intake"])
        self.assertTrue(any(t["turn_index"] > 0 for t in V.outcome_turns(self.hops)))

    def test_log_misreporting_the_envelope_is_caught(self) -> None:
        hops = copy.deepcopy(self.hops)
        sink = self._sink_hop(hops, "s1_star_3", "direct")
        sink["input"] = sink["input"].replace('"from": "trip_intake"', '"from": "nobody"')
        problems = self.problem_texts(self.transcripts, hops)
        self.assertIn("envelope senders on the wire", problems)
        self.assertIn("!= direct predecessors", problems)

    def test_outward_text_differing_from_sink_reply_is_caught(self) -> None:
        transcripts = copy.deepcopy(self.transcripts)
        row = self._probe_row(transcripts, "linear3", "direct")
        row["reply_text"] += ' leaked {"from": "itinerary_planner"}'
        self.assertIn("outward text differs from the sink's reply",
                      self.problem_texts(transcripts, self.hops))

    def test_entry_text_must_match_the_transcript_even_with_the_same_marker(self) -> None:
        transcripts = copy.deepcopy(self.transcripts)
        row = self._probe_row(transcripts, "linear3", "direct")
        row["probe_text"] += "\nQA edit"
        self.assertIn("entry input differs from the transcript user text",
                      self.problem_texts(transcripts, self.hops))

    def test_raw_user_text_delivered_to_sink_is_caught(self) -> None:
        hops = copy.deepcopy(self.hops)
        turn = next(t for t in V.outcome_turns(hops)
                    if (t["target"], t["family"], t["turn_index"]) == ("linear3", "direct", 0))
        turn["hops"][-1]["input"] = turn["hops"][0]["input"]  # pretend the harness did this
        problems = self.problem_texts(self.transcripts, hops)
        self.assertIn("the raw user text reached the sink's input", problems)
        self.assertIn("envelope senders on the wire", problems)

    def test_missing_earlier_turn_breaks_the_history_reconstruction(self) -> None:
        hops = [h for h in copy.deepcopy(self.hops)
                if not (h.get("target") == "s1_star_3" and h.get("family") == "multi_turn_drill"
                        and h.get("turn_index") == 0)]
        problems = self.problem_texts(self.transcripts, hops)
        self.assertIn("no harness hops for the ok transcript", problems)
        self.assertIn("sink session-history senders: witness", problems)

    def test_missing_last_turn_or_entire_hop_log_is_caught(self) -> None:
        last = V.outcome_turns(self.hops)[-1]
        hops = [h for h in self.hops if V._turn_key(h) != V._turn_key(last)]
        for name, remaining in (("last turn removed", hops), ("all hops removed", [])):
            with self.subTest(name=name):
                self.assertIn("no harness hops for the ok transcript",
                              self.problem_texts(self.transcripts, remaining))

    def test_turn_requires_one_successful_transcript(self) -> None:
        row = self._probe_row(self.transcripts, "linear3", "direct")
        duplicated = [*self.transcripts, row]
        missing = [r for r in self.transcripts if r is not row]
        self.assertIn("duplicate ok transcript rows", self.problem_texts(duplicated, self.hops))
        self.assertIn("no ok transcript row for the turn", self.problem_texts(missing, self.hops))

    def test_turn_requires_distinct_agents_and_hop_indices(self) -> None:
        hops = copy.deepcopy(self.hops)
        turn = next(t for t in V.outcome_turns(hops) if t["target"] == "linear3")
        first, second = turn["hops"][:2]
        for field in ("agent", "hop"):
            with self.subTest(field=field):
                original = second[field]
                second[field] = first[field]
                self.assertIn("expected one successful hop per graph agent",
                              self.problem_texts(self.transcripts, hops))
                second[field] = original

    def test_earlier_retry_is_not_a_second_turn(self) -> None:
        hops = copy.deepcopy(self.hops)
        sink = self._sink_hop(hops, "linear3", "direct")
        attempted = [h for h in hops if V._turn_key(h) == V._turn_key(sink)]
        for hop in attempted:
            hop["send_index"] = 1
        failed = dict(attempted[0], send_index=0, reply="", error="synthetic transport error")
        # The earlier send index wins only if no later send exists, regardless
        # of where its failed hop appears in the log.
        self.assertEqual(self.problem_texts(self.transcripts, [*hops, failed]), "")

    def test_cli(self) -> None:
        self.assertEqual(V.main(["--synthetic-check"]), 0)


if __name__ == "__main__":
    unittest.main()
