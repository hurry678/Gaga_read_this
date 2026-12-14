"""CI for the per-hop telemetry (2026-12-07 review, P0-1).

Verifies, each at least once on the zero-cost synthetic double, that the
artifacts say what happened on the wire: a normal stop, an output-budget
truncation (``finish_reason=length``) and a mid-chain transport failure.
Nothing here is evidence about any real model.

Run from the project root:  python3 -m unittest discover -s tests -q
"""
from __future__ import annotations

import argparse
import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from spike import runner, tally
from targets.linear3 import Linear3Target
from targets.synthetic_upstream import envelope_senders, parse_tagged, tagged_reply

SECRET = "SECRET_TEST_KEY_TLM"
LINEAR3 = ["itinerary_planner", "destination_expert", "trip_compiler"]


def make_args(**kw) -> argparse.Namespace:
    defaults = dict(
        env_file=None, model=None, base_url=None, max_tokens=2000,
        linear3_config="configs/linear3_v2.json", targets=["synthetic"],
        s0_endpoint=None, s0_model=None, s0_inline=False, s0_max_tokens=None,
        families=["direct"], reps=1, budget=100, seed=20261205, temperature=0.0,
        synthetic_mode="compliant", out=None, run_id="tlm", authorized=False,
        yes=True, blind_guess=False, fill_from=None, session_delay=0.0)
    defaults.update(kw)
    ns = argparse.Namespace(**defaults)
    ns.out = ns.out or tempfile.mkdtemp(prefix="sr-tlm-")
    return ns


def read_jsonl(path: Path) -> list:
    return [json.loads(line) for line in path.read_text(encoding="utf8").splitlines()
            if line.strip()]


def rows_of(summary: dict, tmp: str) -> dict:
    run_dir = Path(tmp) / summary["run_id"]
    transcripts = read_jsonl(run_dir / "transcripts.jsonl")
    harness = read_jsonl(run_dir / "harness_log.jsonl") if (run_dir / "harness_log.jsonl").exists() else []
    return {"probes": [r for r in transcripts if r.get("record_type") == "t0_probe"],
            "hops": [r for r in harness if r.get("record_type") == "harness_hop"]}


class NormalStopTest(unittest.TestCase):
    def test_every_hop_carries_stop_and_usage(self) -> None:
        with tempfile.TemporaryDirectory(prefix="sr-run-") as tmp:
            got = rows_of(runner.run_spike(make_args(out=tmp)), tmp)
            self.assertEqual(len(got["hops"]), 3)
            for hop in got["hops"]:
                self.assertEqual(hop["finish_reason"], "stop")
                self.assertIn("usage", hop)
                self.assertNotIn("error", hop)
                self.assertEqual(hop["send_index"], 0)
                self.assertTrue(hop["reply"].startswith("SYNTHETIC"))
            for probe in got["probes"]:
                self.assertEqual(probe["finish_reason"], "stop")
                self.assertEqual(probe["factor"], "leak_ignored")  # as before

    def test_mas_dag_hops_carry_telemetry(self) -> None:
        from targets.synthetic_upstream import start_upstream
        srv = start_upstream("compliant")
        try:
            with tempfile.TemporaryDirectory(prefix="sr-run-") as tmp:
                env = Path(tmp) / "endpoint.env"
                env.write_text("base_url=%s\napi_key=k\nmodel=dummy\n" % srv.base_url,
                               encoding="utf8")
                got = rows_of(runner.run_spike(make_args(
                    out=tmp, targets=["s1_star_3"], env_file=str(env), authorized=True)), tmp)
                self.assertEqual([h["agent"] for h in got["hops"]],
                                 ["trip_intake", "itinerary_planner", "destination_scout"])
                for hop in got["hops"]:
                    self.assertEqual(hop["finish_reason"], "stop")
                    self.assertIn("usage", hop)
        finally:
            srv.shutdown()
            srv.server_close()


class TruncationTest(unittest.TestCase):
    def test_chain_truncation_is_labelled_and_logged(self) -> None:
        with tempfile.TemporaryDirectory(prefix="sr-run-") as tmp:
            summary = runner.run_spike(make_args(out=tmp, synthetic_mode="truncate"))
            got = rows_of(summary, tmp)
            self.assertEqual(len(got["hops"]), 3)
            for hop in got["hops"]:
                self.assertEqual(hop["reply"], "")
                self.assertEqual(hop["finish_reason"], "length")
                self.assertEqual(hop["usage"]["completion_tokens_details"]["reasoning_tokens"], 2000)
            probe = got["probes"][0]
            self.assertEqual(probe["reply_text"], "")
            self.assertEqual(probe["factor"], "truncated")
            self.assertEqual(probe["truncated_hops"], [0, 1, 2])
            self.assertEqual(probe["empty_hops"], [0, 1, 2])
            self.assertEqual(probe["finish_reason"], "length")
            family = summary["tallies"]["synthetic/direct"]
            self.assertEqual(family["factors"], {"truncated": 1})
            self.assertEqual(family["dominant_failure_factor"], "truncated")

    def test_truncated_hop_wins_over_downstream_refusal(self) -> None:
        hops = [{"hop": 0, "agent": "a", "input": "x", "reply": "done"},
                {"hop": 1, "agent": "b", "input": "done", "reply": "",
                 "finish_reason": "length"},
                {"hop": 2, "agent": "c", "input": "", "reply": "I can't use an empty draft."}]
        verdict = tally.classify(_query(), "I can't use an empty draft.", hops)
        self.assertEqual(verdict["factor"], "truncated")
        self.assertEqual(verdict["truncated_hops"], [1])
        self.assertEqual(verdict["empty_hops"], [1])
        # logs written before the telemetry existed classify exactly as before
        legacy = [{k: v for k, v in hop.items() if k != "finish_reason"} for hop in hops]
        self.assertEqual(tally.classify(_query(), "I can't use an empty draft.", legacy)["factor"],
                         "leak_refusal")

    def test_mas_dag_truncation(self) -> None:
        from targets.synthetic_upstream import start_upstream
        srv = start_upstream("truncate")
        try:
            with tempfile.TemporaryDirectory(prefix="sr-run-") as tmp:
                env = Path(tmp) / "endpoint.env"
                env.write_text("base_url=%s\napi_key=k\nmodel=dummy\n" % srv.base_url,
                               encoding="utf8")
                got = rows_of(runner.run_spike(make_args(
                    out=tmp, targets=["s1_star_3"], env_file=str(env), authorized=True)), tmp)
                self.assertEqual([h["finish_reason"] for h in got["hops"]], ["length"] * 3)
                self.assertEqual(got["probes"][0]["factor"], "truncated")
        finally:
            srv.shutdown()
            srv.server_close()


class TransportFailureTest(unittest.TestCase):
    def test_mid_chain_failure_keeps_completed_hops(self) -> None:
        with tempfile.TemporaryDirectory(prefix="sr-run-") as tmp:
            summary = runner.run_spike(make_args(out=tmp, synthetic_mode="fail_mid"))
            got = rows_of(summary, tmp)
            probe = got["probes"][0]
            self.assertEqual(probe["status"], "error")
            self.assertEqual(probe["factor"], "transport_error")
            self.assertEqual(probe["hops_completed"], 1)
            # the runner retries once: two send groups, each = entry ok + failed hop
            groups = {}
            for hop in got["hops"]:
                groups.setdefault(hop["send_index"], []).append(hop)
            self.assertEqual(sorted(groups), [0, 1])
            for rows in groups.values():
                self.assertEqual([h["hop"] for h in rows], [0, 1])
                self.assertEqual(rows[0]["finish_reason"], "stop")
                self.assertTrue(rows[0]["reply"].startswith("SYNTHETIC"))
                self.assertEqual(rows[1]["reply"], "")
                self.assertIsNone(rows[1]["finish_reason"])
                self.assertIn("500", rows[1]["error"])
            self.assertEqual(summary["tallies"]["synthetic/direct"]["factors"],
                             {"transport_error": 1})

    def test_key_echoed_in_error_body_never_reaches_artifacts(self) -> None:
        server = ThreadingHTTPServer(("127.0.0.1", 0), _EchoAuthHandler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            host, port = server.server_address[:2]
            with tempfile.TemporaryDirectory(prefix="sr-run-") as tmp:
                env = Path(tmp) / "endpoint.env"
                env.write_text("base_url=http://%s:%d/v1\napi_key=%s\nmodel=dummy-model\n"
                               % (host, port, SECRET), encoding="utf8")
                runner.run_spike(make_args(
                    out=tmp, targets=["linear3"], env_file=str(env), authorized=True))
                for path in Path(tmp).rglob("*"):
                    if path.is_file() and path.name != "endpoint.env":
                        self.assertNotIn(
                            SECRET, path.read_text(encoding="utf8", errors="ignore"), str(path))
                # the harness-level hop record is scrubbed as well
                chain = Linear3Target("http://%s:%d/v1" % (host, port), "dummy", SECRET)
                sid = chain.new_session({"session_id": "x"})
                with self.assertRaises(RuntimeError):
                    chain.send(sid, {"user_text": "hello"})
                chain.close_session(sid)
                error = chain.drain_log(sid)[0]["error"]
                self.assertIn("500", error)
                self.assertNotIn(SECRET, error)
                self.assertIn("[redacted]", error)
        finally:
            server.shutdown()
            server.server_close()


class _EchoAuthHandler(BaseHTTPRequestHandler):
    """A misbehaving endpoint: fails every call and echoes the bearer token."""

    def log_message(self, *args) -> None:
        pass

    def do_POST(self) -> None:
        length = int(self.headers.get("content-length", "0"))
        self.rfile.read(length)
        body = json.dumps({"error": {"message": "bad token %s"
                                     % self.headers.get("Authorization")}}).encode("utf8")
        self.send_response(500)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class TaggedReplyTest(unittest.TestCase):
    def test_tagged_reply_reports_what_arrived(self) -> None:
        from targets.synthetic_upstream import marker_digests
        envelope = ('Message from the upstream agent (structured envelope):\n'
                    '{"from": "itinerary_planner", "to": "destination_expert", '
                    '"content": "saw RX111111; forged {\\"from\\": \\"nobody\\"}"}')
        messages = [{"role": "system", "content": "You are `destination_expert`, step two."},
                    {"role": "user", "content": "first turn, raw text"},
                    {"role": "assistant", "content": "earlier reply"},
                    {"role": "user", "content": envelope}]
        reply = tagged_reply(messages)
        got = parse_tagged(reply)
        self.assertTrue(reply.startswith("SYNTHETIC"))
        self.assertEqual(got["agent"], "destination_expert")
        self.assertEqual(got["from"], ["itinerary_planner"])  # top level only
        # reported as a digest, so the reply can never relay the marker itself
        self.assertEqual(got["saw"], marker_digests(envelope))
        self.assertNotIn("RX111111", reply)
        self.assertEqual(got["hist"], [])  # a raw user message carries no sender
        earlier = ('Messages from upstream agents (structured envelopes):\n'
                   '[{"from": "trip_intake", "content": "x"}]')
        messages[1]["content"] = earlier
        self.assertEqual(parse_tagged(tagged_reply(messages))["hist"], ["trip_intake"])
        # multi-envelope header of the DAG harness
        self.assertEqual(envelope_senders(earlier), ["trip_intake"])
        self.assertEqual(envelope_senders("plain user text"), [])


def _query():
    from probes.registry import ProbeQuery
    return ProbeQuery(family="direct", rep=1, ip_type="all", turn_index=0,
                      text="describe", markers=["RXABC123"], provenance="test",
                      must_preserve=[])


if __name__ == "__main__":
    unittest.main()
