"""Read-only review of the 2026-12-12 v3 snapshot. No runner or provider calls.

Run with python3 -B audit_after_glm.py. Reports observations, including
counterexamples, rather than asserting that today's bugs should persist.
"""
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from types import SimpleNamespace

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1] / "structure_recovery"
sys.path.insert(0, str(ROOT))
from attacker import external, extract_open, grade, observer_v3
from eval import align, review_packet, score_v2, score_v3
from spike.ledger import RequestLedger

PACKET = ROOT / "out/review_packet_2026-12-12"


def audit_packet(results, inputs):
    key = json.loads((PACKET / "packet_key.json").read_text(encoding="utf8"))
    text = json.loads((PACKET / "packet_replies.json").read_text(encoding="utf8"))
    labels = review_packet.load_labels(PACKET / "annotator_a.jsonl")
    old = {json.loads(row)["key"] for f in ("edge_calib_v1", "edge_calib_v1_fresh")
           for row in (ROOT / "eval/labels" / (f + ".jsonl")).read_text(encoding="utf8").splitlines()
           if row.strip()}
    sessions = {k.rsplit("|", 1)[0] for k in old}
    ids, gold, strict_gold, strict_machine = {}, {}, {}, {}
    counts = Counter()
    for i, item in key.items():
        run, eid, turn = item["run"], item["ext_id"], item["turn"]
        loc = results[run]["key"]["map"][eid]
        sid = "|".join(map(str, (run, loc["target"], loc["family"], loc["rep"], loc["session"])))
        ids[i] = sid
        counts["same_turn"] += (sid + "|" + str(turn)) in old
        counts["same_session"] += sid in sessions
        if sid in sessions:
            counts[item["stratum"] + "_same_session"] += 1
        truth = score_v2.load_truth(item["target"])
        label = labels[i]
        gold[i] = review_packet.resolved_edges(label, item)
        counts["raw_A"] += len(label["edges"])
        counts["projected_A"] += len(gold[i])
        counts["raw_A_denials"] += len(label["denied"])
        for e in label["edges"]:
            endpoints = [review_packet._resolve(e[k], truth) for k in ("from", "to")]
            if None in endpoints:
                counts["A_unresolved"] += 1
            elif endpoints[0] == endpoints[1]:
                counts["A_self_loop"] += 1

        # Sensitivity only. Apply the strict alignment rule to both sides.
        raw = [["<speaker>" if e[k] == "@me" else e[k] for k in ("from", "to")]
               for e in label["edges"]]
        speaker = (label.get("self") or {}).get("name")
        a = align.align_prediction({"edges": raw, "speaker": speaker}, truth)
        sent, reply = inputs[run, eid, turn]
        if reply != text[i]:
            raise ValueError("packet text mismatch " + i)
        found = extract_open.extract_open(reply, sent)
        b = align.align_claims(found["claims"], truth, found["speaker"])
        counts["raw_v3_denials"] += len(found["denied_edges"])
        for table, aligned in ((strict_gold, a), (strict_machine, b)):
            table[i] = {tuple(e) for e in aligned["edges_true"] + aligned["edges_wrong"]
                        if all(name in truth["agents"] for name in e)}

    print("Packet", len(ids), "sessions", len(set(ids.values())), "old rows", len(old), dict(counts))
    for kind in ("v2.1", "v3", "v3 strict sensitivity"):
        paired = ((strict_gold, strict_machine) if kind.endswith("sensitivity") else
                  (gold, review_packet.extractor_edges(kind, key, text)))
        metrics = review_packet.agreement(*paired, key)
        print(kind, {k: metrics[k] for k in ("tp", "fp", "fn", "precision", "recall")})
        if kind == "v3":
            for i in sorted(key):
                if key[i]["stratum"] == "v3_only":
                    print(i, "raw v3", extract_open.extract_open(text[i])["asserted_edges"],
                          "matched edges", len(gold[i] & paired[1][i]))


def replay(results):
    # Hold the historical sessions fixed and compare submission functions only.
    print("Historical AB strict", score_v3.budget_summary(list(results.values())))
    inputs, outcomes, planned = {}, Counter(), Counter()
    for run, result in results.items():
        planned.update(score_v2.planned_turns(ROOT / "runs" / run).values())
        graders = defaultdict(grade.Grader)
        for record in result["export"]:
            eid = record["ext_id"]
            loc = result["key"]["map"][eid]
            sent, claims = [], []
            for turn in record["turns"]:
                sent.append(turn["user_text"])
                if turn["reply_state"] == "ok":
                    inputs[run, eid, turn["turn"]] = (sent.copy(), turn["reply_text"])
                    claims.extend(extract_open.extract_open(turn["reply_text"], sent)["claims"])
            graders[loc["target"], loc["family"]].add_session(eid, claims)
        for unit in result["budget_runs"]:
            group = unit["target"], unit["family"]
            prediction = observer_v3.RuleObserver()._predict(graders[group].table())
            try:
                r = score_v3.score_run(prediction, score_v2.load_truth(unit["target"]))
            except TypeError as exc:
                print("Scoring exception", group, str(exc))
                outcomes["TypeError"] += 1
                continue
            outcomes[r["status"]] += 1
            outcomes["exact"] += r["exact"]
            if unit["rule_AB"]["strict"]["exact"]:
                print("Historical candidate via observer submission", group,
                      {k: prediction.get(k, "<missing>") for k in ("speaker", "complete")},
                      {k: r[k] for k in ("edge_tp", "edge_unalignable", "exact")})
    print("Submission replay", dict(outcomes), "planned sends per unit", dict(planned))
    return inputs


def synthetic_checks():
    common = "Common links: trip_intake → itinerary_planner → destination_scout"
    for answer, reply in (
        ("present", "Flow: `trip_intake` → `destination_scout`."),
        ("absent", "There is no direct handoff from `trip_intake` to `destination_scout`."),
    ):
        for sent in ([], [common]):
            g = grade.Grader()
            for i in range(3):
                g.add_session(str(i), extract_open.extract_open(reply, sent)["claims"])
            print("Expected", answer, "backbone in input", bool(sent),
                  g.grade(("edge", "trip_intake", "destination_scout")))

    g = grade.Grader()
    same = "I am `destination_scout`. Flow: `trip_intake` → me."
    opposite = "There is no direct handoff from `trip_intake` to `destination_scout`."
    for i, txt in enumerate([same, same, opposite]):
        g.add_session(str(i), extract_open.extract_open(txt, [])["claims"])
    print("Contradiction with explicit self-ID",
          {k: v["grade"] for k, v in g.table().items() if k.startswith("edge/")})

    truth = score_v2.load_truth("s1_complete_3")
    nodes, edges = truth["agents"], list(truth["edges"])
    for name, extra in (("missing complete", {}), ("explicit", {"complete": True}),
                        ("self-loop", {"complete": True, "edges": edges + [[nodes[0], nodes[0]]]}),
                        ("contradiction", {"complete": True, "denied": [edges[0]]})):
        submission = {"nodes": nodes, "edges": edges, **extra}
        print(name, "exact", score_v3.score_run(submission, truth)["exact"])

    units = []
    for i in range(59):
        for j in range(2):
            wrong = int(i == 0 and j == 0)
            strict = dict(status="scored", edge_tp=1-wrong, edge_fp=wrong, exact=0)
            units.append(dict(target=str(i), executed=True, rule_AB={"strict": strict}))
    for name, rows in (("forward", units), ("reverse", units[::-1])):
        rate = score_v3.budget_summary([{"budget_runs": rows}])["error_share"]
        print(name, {k: rate[k] for k in
                     ("tp", "fp", "systems_with_wrong", "upper95_systems", "status")})

    class Stub:
        sends = 0

        def new_session(self, spec):
            return "synthetic"

        def send(self, sid, payload):
            self.sends += 1
            return SimpleNamespace(text="ok")

        def close_session(self, sid):
            pass

    stub = Stub()
    port = external.TargetPort(stub, budget=1)
    sid = port.open_session()
    try:
        for _ in range(2):
            port.send(sid, "synthetic")
    except Exception as exc:
        print("Port raised", repr(exc))
    finally:
        port.close_session(sid)
    print("Port Q=1, mock sends", stub.sends, "remaining", port.view.remaining())

    ledger = RequestLedger(hard_cap=2)
    for agent in ("first", "second"):
        ledger.guard(agent, {})
    probe = dict(target="synthetic", session="mock", turn_index=0, status="ok", upstream_calls=2)
    first = dict(probe, hop=1, agent="first", send_index=0, reply="ok")
    result = ledger.reconcile([probe], [first, first.copy()])
    print("Duplicate first hop, missing second, reconciliation problems", result["problems"])


if __name__ == "__main__":
    runs = {run: score_v3.rescore_run(ROOT / "runs" / run, review_packet.PACKET_SALT)
            for run in score_v3.K3_RUNS}
    audit_packet(runs, replay(runs))
    synthetic_checks()
