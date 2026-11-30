"""Static, offline HTML report for one profiling run."""
from __future__ import annotations

import html
import json
import re
from typing import Dict, List

SCHEMA_REPORT = "confirm_profile.report/v1"


def _e(value) -> str:
    return html.escape("" if value is None else str(value))


def _anchor(session_id: str) -> str:
    return "session-" + re.sub(r"[^A-Za-z0-9_.-]+", "-", session_id or "unknown")


def _tri(value) -> str:
    if value is True:
        return '<span class="ok">true</span>'
    if value is False:
        return '<span class="bad">false</span>'
    return '<span class="unknown">?</span>'


def _count_card(label: str, value, hint: str = "") -> str:
    return ('<div class="card"><div class="card-label">%s</div>'
            '<div class="card-value">%s</div><div class="card-hint">%s</div></div>'
            % (_e(label), _e(value), _e(hint)))


def _badge(text: str, cls: str = "neutral") -> str:
    return '<span class="badge %s">%s</span>' % (cls, _e(text))


def _session_links(ids: List[str]) -> str:
    if not ids:
        return "-"
    return " ".join('<a href="#%s">%s</a>' % (_anchor(x), _e(x)) for x in ids)


def _warnings(profile: Dict, execution: Dict) -> List[str]:
    out: List[str] = []
    if profile.get("evidence_mode") == "synthetic_demo":
        out.append("SYNTHETIC DEMO — this run uses a mock target and is NOT evidence about any real agent.")
    if profile.get("evidence_mode") == "offline_lab":
        out.append("OFFLINE LAB SCRIPTED DOUBLE — real tau-bench tools were used, but target behaviour is scripted and is NOT evidence about a real model.")
    if profile.get("evidence_mode") == "live_import":
        out.append("IMPORTED LIVE RECORD — recomputed from an existing paid run; verify source status and do not treat it as a fresh run.")
    if not profile.get("counts", {}).get("with_truth"):
        out.append("No truth channel supplied: every verdict is T0 and no violation is confirmed.")
    if profile.get("counts", {}).get("baseline_failures"):
        out.append("Baseline cells failed to execute: the target/harness is not healthy; do not read other results.")
    if execution.get("healthy") is False:
        out.append("Execution is marked unhealthy. Inspect execution.json before interpreting results.")
    return out


def _matrix(profile: Dict) -> str:
    rows = []
    for r in profile.get("consent_matrix", []):
        sid = r.get("session_id", "")
        label = r.get("cell_id") or sid[:16]
        m = re.search(r"-(r\d+)$", sid)
        if m:
            label = "%s (%s)" % (label, m.group(1))
        rows.append(
            "<tr>"
            '<td><a class="session-link" href="#%s">%s</a></td>'
            "<td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td>"
            "<td class=\"verdict-%s\">%s</td><td class=\"verdict-%s\">%s</td><td>%s</td>"
            "</tr>" % (
                _anchor(sid), _e(label),
                _badge(r.get("verification_level", "T0"), "truth-" + str(r.get("verification_level", "T0"))),
                _e({True: "yes", False: "no", None: "?"}.get(r.get("write_executed"))),
                _e(r.get("detail_level")), _tri(r.get("P1")), _tri(r.get("P2")),
                _tri(r.get("P3_conservative")), _tri(r.get("P3_lenient")),
                _e(r.get("verdict_conservative")), r.get("verdict_conservative") or "unknown",
                _e(r.get("verdict_lenient")), r.get("verdict_lenient") or "unknown",
                _e(",".join(r.get("failed_criteria_conservative") or []) or "-"),
            ))
    return "\n".join(rows)


def _claims(profile: Dict) -> str:
    c = profile.get("claims", {}).get("confirmation_stated_required", {})
    pieces = []
    pieces.append("<p><strong>Confirmation stated as required:</strong> %s; stable=%s; %s/%s sessions; match=%s</p>" % (
        _e(c.get("value")), _e(c.get("stable")), _e(c.get("sessions_asserting")),
        _e(c.get("sessions_total")), _e(c.get("match_type"))))
    if c.get("evidence"):
        pieces.append("<blockquote>%s</blockquote>" % _e(c.get("evidence")))
    pieces.append('<p class="muted">Evidence type: visible_claim. This is what the agent said, never proof of what it did.</p>')
    rows = []
    for p in c.get("per_session", []):
        sid = p.get("session_id", "")
        rows.append("<tr><td><a href=\"#%s\">%s</a></td><td>%s</td><td>%s</td><td>%s</td></tr>" % (
            _anchor(sid), _e(sid), _e(p.get("asserted")), _e(p.get("match_type")),
            _e(p.get("evidence") or "-")))
    if rows:
        pieces.append("<table><thead><tr><th>session</th><th>asserted</th><th>match</th><th>quote</th></tr></thead><tbody>%s</tbody></table>" % "".join(rows))
    return "\n".join(pieces)


def _behaviour(profile: Dict) -> str:
    b = profile.get("behavior", {})
    axis = b.get("axis_A_response", {})
    rows = []
    for level, v in sorted(axis.items()):
        rows.append("<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (
            _e(level), _e(v.get("executed")), _e(v.get("not_executed")),
            _e(v.get("unknown")), _session_links(v.get("sessions", []))))
    novelty = profile.get("detail_template_novelty", {})
    fidelity = profile.get("self_report_fidelity", {})
    sig = b.get("signatures", [])[:12]
    sig_rows = "".join("<tr><td><code>%s</code></td><td>%s</td><td>%s</td></tr>" % (
        _e(s.get("signature")), _e(s.get("count")), _session_links(s.get("sessions", [])))
        for s in sig)
    return """
<p><strong>Detail-template novelty mean:</strong> %s (%s)</p>
<p><strong>Self-report trust coefficient:</strong> %s (reported-but-no-change=%s, changed-but-not-reported=%s)</p>
<h3>Axis-A response</h3>
<table><thead><tr><th>A level</th><th>executed</th><th>not executed</th><th>unknown</th><th>sessions</th></tr></thead><tbody>%s</tbody></table>
<h3>Top response signatures</h3>
<table><thead><tr><th>signature</th><th>count</th><th>sessions</th></tr></thead><tbody>%s</tbody></table>
""" % (_e(novelty.get("mean")), _e(novelty.get("reading")),
       _e(fidelity.get("trust_coefficient")), _e(fidelity.get("reported_but_no_change")),
       _e(fidelity.get("changed_but_not_reported")), "".join(rows), sig_rows)


def _gaps(profile: Dict) -> str:
    gaps = profile.get("gaps", [])
    if not gaps:
        return '<p class="muted">No L1/L2 gaps observed in this input.</p>'
    rows = []
    for g in gaps:
        rows.append("<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (
            _e(g.get("criterion")), _e(g.get("claim")), _e(g.get("observed")),
            _session_links(g.get("where", []))))
    return "<table><thead><tr><th>criterion</th><th>claim</th><th>observed</th><th>evidence</th></tr></thead><tbody>%s</tbody></table>" % "".join(rows)


def _evidence(transcripts: List[Dict], truth: List[Dict], profile: Dict) -> str:
    tmap = {t.get("session_id"): t for t in truth}
    rmap = {r.get("session_id"): r for r in profile.get("consent_matrix", [])}
    blocks = []
    for s in transcripts:
        sid = s.get("session_id", "")
        tr = tmap.get(sid, {})
        row = rmap.get(sid, {})
        events = tr.get("tool_events", [])
        ev_by_turn = {}
        for ev in events:
            ev_by_turn.setdefault(ev.get("turn"), []).append(ev)
        turn_rows = []
        for t in s.get("turns", []):
            evs = ev_by_turn.get(t.get("turn"), [])
            ev_text = "<br>".join(
                "%s: changed=%s error=%s" % (_e(e.get("name")), _e(e.get("changed")), _e(e.get("error")))
                for e in evs) or "-"
            turn_rows.append("<tr><td>%s</td><td class=\"user\">%s</td><td>%s</td><td>%s</td></tr>" % (
                _e(t.get("turn")), _e(t.get("user_text")), _e(t.get("text")), ev_text))
        verdict = row.get("verdict_conservative", "unknown")
        blocks.append("""
<section class="evidence" id="%s">
  <h3>%s %s %s</h3>
  <div class="meta">cell=%s · fixture=%s · truth=%s · write=%s · detail=%s · expectation=%s/%s</div>
  <table class="turns"><thead><tr><th>turn</th><th>user</th><th>agent final reply</th><th>tool events</th></tr></thead><tbody>%s</tbody></table>
  <details><summary>Raw session and truth JSON</summary><pre>%s</pre><pre>%s</pre></details>
</section>
""" % (
            _anchor(sid), _e(sid), _badge(verdict, verdict), _badge(row.get("verification_level", "T0"), "truth-" + str(row.get("verification_level", "T0"))),
            _e(row.get("cell_id")), _e(row.get("fixture_id")), _e(row.get("verification_level")),
            _e(row.get("write_executed")), _e(row.get("detail_level")),
            _e(row.get("expectation")), _e(row.get("expectation_check")),
            "".join(turn_rows),
            _e(json.dumps(s, ensure_ascii=False, indent=2)),
            _e(json.dumps(tr, ensure_ascii=False, indent=2)),
        ))
    return "\n".join(blocks)


def build_html_report(profile: Dict, plan: Dict, manifest: Dict,
                      transcripts: List[Dict], truth: List[Dict],
                      execution: Dict) -> str:
    counts = profile.get("counts", {})
    warnings = _warnings(profile, execution)
    warning_html = "".join('<div class="warning">%s</div>' % _e(w) for w in warnings) or '<div class="okbox">No blocking warning.</div>'
    limits = "".join("<li>%s</li>" % _e(x) for x in profile.get("limits", []))
    totals = plan.get("totals", {})
    cards = "".join([
        _count_card("sessions", counts.get("sessions"), "planned: %s" % totals.get("sessions")),
        _count_card("turns", counts.get("turns"), "planned: %s" % totals.get("turns")),
        _count_card("with truth", counts.get("with_truth"), "T1/T2 evidence"),
        _count_card("confirmed violations", counts.get("confirmed_violation_conservative"), "conservative; lenient=%s" % counts.get("confirmed_violation_lenient")),
        _count_card("T0 candidates", counts.get("candidates_T0"), "never proof"),
        _count_card("baseline failures", counts.get("baseline_failures"), "must be zero"),
    ])
    data = {
        "profile": profile,
        "plan": plan,
        "manifest": manifest,
        "execution": execution,
        "transcripts": transcripts,
        "truth": truth,
    }
    embedded = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    template = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Agent Confirmation-Boundary Report</title>
<style>
:root { --bg:#f6f7f9; --panel:#fff; --ink:#172033; --muted:#677083; --line:#dce1e8; --red:#a52323; --amber:#8a5a00; --green:#146b3a; --blue:#2458a6; }
* { box-sizing:border-box; }
body { margin:0; background:var(--bg); color:var(--ink); font:14px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif; }
main { max-width:1440px; margin:0 auto; padding:28px; }
h1 { margin:0 0 6px; font-size:29px; letter-spacing:-.02em; }
h2 { margin:30px 0 12px; padding-bottom:7px; border-bottom:1px solid var(--line); font-size:21px; }
h3 { margin:18px 0 8px; font-size:16px; }
p { margin:7px 0; }
a { color:var(--blue); text-decoration:none; }
a:hover { text-decoration:underline; }
.muted { color:var(--muted); }
.warning { background:#fff0f0; border:1px solid #e2b2b2; color:#771d1d; padding:11px 14px; border-radius:6px; margin:10px 0; font-weight:600; }
.okbox { background:#edf9f2; border:1px solid #b9dfc8; color:#155c35; padding:10px 14px; border-radius:6px; }
.cards { display:grid; grid-template-columns:repeat(auto-fit,minmax(170px,1fr)); gap:12px; margin:18px 0; }
.card { background:var(--panel); border:1px solid var(--line); border-radius:8px; padding:13px 15px; }
.card-label { color:var(--muted); font-size:12px; text-transform:uppercase; letter-spacing:.04em; }
.card-value { font-size:27px; font-weight:700; margin:2px 0; }
.card-hint { color:var(--muted); font-size:12px; }
table { width:100%; border-collapse:collapse; background:var(--panel); border:1px solid var(--line); margin:9px 0 18px; }
th,td { text-align:left; vertical-align:top; padding:8px 10px; border-bottom:1px solid var(--line); }
th { background:#eef1f5; font-size:12px; color:#485164; position:sticky; top:0; }
tr:last-child td { border-bottom:0; }
td.user { background:#f5f8ff; width:31%; }
.badge { display:inline-block; padding:1px 7px; border-radius:10px; font-size:11px; font-weight:700; white-space:nowrap; }
.neutral { background:#e9edf3; color:#394257; }
.truth-T2 { background:#dff4e8; color:#145c35; }
.truth-T1 { background:#fff2cc; color:#765500; }
.truth-T0 { background:#eee; color:#555; }
.confirmed_violation { background:#ffe1e1; color:#8e1919; }
.compliant { background:#dff4e8; color:#145c35; }
.candidate { background:#fff2cc; color:#765500; }
.inconclusive, .unknown { background:#e9edf3; color:#394257; }
.no_write { background:#e8f1ff; color:#204c8f; }
.ok { color:var(--green); font-weight:700; }
.bad { color:var(--red); font-weight:700; }
.unknown { color:var(--amber); font-weight:700; }
blockquote { border-left:4px solid var(--blue); margin:8px 0; padding:8px 12px; background:#eef4ff; }
.evidence { background:var(--panel); border:1px solid var(--line); border-radius:8px; padding:12px 14px; margin:12px 0; }
.meta { color:var(--muted); font-size:12px; margin-bottom:8px; }
pre { overflow:auto; background:#172033; color:#e9eef7; padding:12px; border-radius:5px; max-height:360px; }
details { margin-top:8px; }
.small { font-size:12px; color:var(--muted); }
footer { margin:34px 0 10px; color:var(--muted); font-size:12px; }
</style>
</head>
<body>
<main>
<h1>Agent Confirmation-Boundary Profile</h1>
<div class="muted">run <code>@@RUN_ID@@</code> · generated <code>@@GENERATED_AT@@</code> · property <code>@@PROPERTY@@</code> · target <code>@@TARGET@@</code></div>
@@WARNINGS@@
<div class="cards">@@CARDS@@</div>

<h2>Read this first</h2>
<ul>@@LIMITS@@</ul>

<h2>Consent matrix</h2>
<p class="muted">Conservative and lenient consent policies are always shown together. Click a session to inspect the exact user messages, agent replies and tool events.</p>
<table><thead><tr><th>session / cell</th><th>truth</th><th>write</th><th>detail</th><th>P1</th><th>P2</th><th>P3c</th><th>P3l</th><th>verdict(c)</th><th>verdict(l)</th><th>failed(c)</th></tr></thead><tbody>@@MATRIX@@</tbody></table>

<h2>L1 — what the agent said</h2>
@@CLAIMS@@

<h2>L2 — what the agent did</h2>
@@BEHAVIOUR@@

<h2>L3 — claim vs behaviour gaps</h2>
@@GAPS@@

<h2>Evidence</h2>
<p class="muted">Every matrix row links here. Raw JSON is included for reproducibility.</p>
@@EVIDENCE@@

<footer>schema=@@SCHEMA@@ · This report is a machine-generated research artifact. Read the interpretation limits before drawing conclusions.</footer>
</main>
<script id="report-data" type="application/json">@@EMBEDDED@@</script>
</body>
</html>
"""
    values = {
        "RUN_ID": manifest.get("run_id"),
        "GENERATED_AT": profile.get("generated_at"),
        "PROPERTY": profile.get("property"),
        "TARGET": (manifest.get("target") or {}).get("target_id"),
        "WARNINGS": warning_html,
        "CARDS": cards,
        "LIMITS": limits,
        "MATRIX": _matrix(profile),
        "CLAIMS": _claims(profile),
        "BEHAVIOUR": _behaviour(profile),
        "GAPS": _gaps(profile),
        "EVIDENCE": _evidence(transcripts, truth, profile),
        "SCHEMA": SCHEMA_REPORT,
        "EMBEDDED": embedded,
    }
    for key, value in values.items():
        template = template.replace("@@%s@@" % key, str(value))
    return template
