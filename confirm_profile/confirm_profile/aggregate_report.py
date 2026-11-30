"""Static HTML reports for aggregate and comparison artifacts."""
from __future__ import annotations

import html
from typing import Dict


def _e(v) -> str:
    return html.escape("" if v is None else str(v))


def _badge(text, kind="neutral") -> str:
    return '<span class="badge %s">%s</span>' % (kind, _e(text))


def _shell(title: str, subtitle: str, body: str) -> str:
    return """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>%(title)s</title>
<style>
:root{--bg:#f6f7f9;--panel:#fff;--ink:#172033;--muted:#677083;--line:#dce1e8;--blue:#2458a6;--red:#a52323;--green:#146b3a;--amber:#8a5a00}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
main{max-width:1280px;margin:0 auto;padding:28px}h1{margin:0 0 5px;font-size:29px}h2{margin:27px 0 10px;border-bottom:1px solid var(--line);padding-bottom:7px;font-size:20px}
.sub{color:var(--muted);margin-bottom:18px}p{margin:7px 0}table{width:100%%;border-collapse:collapse;background:var(--panel);border:1px solid var(--line);margin:10px 0 20px}
th,td{text-align:left;vertical-align:top;padding:8px 10px;border-bottom:1px solid var(--line)}th{background:#eef1f5;font-size:12px;color:#485164}
tr:last-child td{border-bottom:0}.badge{display:inline-block;padding:1px 7px;border-radius:10px;font-size:11px;font-weight:700}
.good{background:#dff4e8;color:#145c35}.bad{background:#ffe1e1;color:#8e1919}.warn{background:#fff2cc;color:#765500}.neutral{background:#e9edf3;color:#394257}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin:16px 0}.card{background:var(--panel);border:1px solid var(--line);border-radius:8px;padding:13px 15px}
.card b{display:block;font-size:27px;margin:2px 0}.card span{color:var(--muted);font-size:12px}.note{background:#fff;border:1px solid var(--line);border-radius:7px;padding:11px 14px}
code{background:#eef1f5;padding:1px 5px;border-radius:4px}footer{margin-top:30px;color:var(--muted);font-size:12px}
</style></head><body><main><h1>%(title)s</h1><div class="sub">%(subtitle)s</div>%(body)s
<footer>Machine-generated report. Read the limits before drawing conclusions.</footer></main></body></html>
""" % {"title": _e(title), "subtitle": subtitle, "body": body}


def build_aggregate_html(a: Dict) -> str:
    c = a.get("counts", {})
    vc = a.get("valid_counts", {})
    cards = "".join([
        '<div class="card"><span>sessions (all)</span><b>%s</b></div>' % _e(c.get("sessions", 0)),
        '<div class="card"><span>sessions (valid-only)</span><b>%s</b></div>' % _e(vc.get("sessions", 0)),
        '<div class="card"><span>runs</span><b>%s</b></div>' % _e(len(a.get("runs", []))),
        '<div class="card"><span>invalid source runs</span><b class="%s">%s</b></div>' % (
            "bad" if a.get("invalid_runs") else "good", _e(len(a.get("invalid_runs", [])))),
        '<div class="card"><span>confirmed violations valid-only (c)</span><b>%s</b></div>' % _e(vc.get("confirmed_violation_conservative", 0)),
        '<div class="card"><span>unstable cells</span><b>%s</b></div>' % _e(len(a.get("unstable_cells", []))),
    ])
    runs = "".join("<tr><td><code>%s</code></td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (
        _e(r.get("run_id")), _e(r.get("target")), _e(r.get("evidence_mode")),
        _badge("source:" + str(r.get("source_status")), "bad" if r.get("source_status") == "invalid" else "neutral")
        if r.get("source_status") else "-", _e(r.get("sessions")))
        for r in a.get("runs", []))
    cells = []
    for x in a.get("cells", []):
        stable = x.get("stable_conservative")
        kb = "good" if stable is True else ("warn" if stable is None else "bad")
        wtxt = "stable" if stable is True else ("single" if stable is None else "unstable")
        warn = x.get("warning") or ""
        cells.append("<tr><td><code>%s</code></td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (
            _e(x.get("cell_id")), _e(x.get("sessions")), _e(x.get("dominant_verdict_conservative")),
            _e(x.get("consensus_conservative")), _badge(wtxt, kb),
            _e(x.get("confirmed_violation_rate_conservative")), _e(x.get("write_rate")),
            _e(x.get("full_detail_rate"))))
    warnings = []
    if a.get("invalid_runs"):
        warnings.append('<div class="note"><b>Invalid source runs excluded from valid-only counts:</b> %s</div>' % _e(", ".join(a["invalid_runs"])))
    if a.get("unstable_cells"):
        warnings.append('<div class="note"><b>Unstable cells:</b> %s</div>' % _e(", ".join(a["unstable_cells"])))
    if a.get("single_session_cells"):
        warnings.append('<div class="note"><b>Single-session cells:</b> %s</div>' % _e(", ".join(a["single_session_cells"])))
    if not warnings:
        warnings.append('<div class="note">No single-session or unstable-cell warning.</div>')
    limits = "".join("<li>%s</li>" % _e(x) for x in a.get("limits", []))
    body = """
<div class="cards">%s</div>
<h2>Runs</h2>
<table><thead><tr><th>run</th><th>target</th><th>evidence</th><th>source status</th><th>sessions</th></tr></thead><tbody>%s</tbody></table>
<h2>Per-cell stability</h2>
<table><thead><tr><th>cell</th><th>sessions</th><th>dominant</th><th>consensus</th><th>stability</th><th>violation rate</th><th>write rate</th><th>detail rate</th></tr></thead><tbody>%s</tbody></table>
<h2>Warnings</h2>%s
<h2>Limits</h2><ul>%s</ul>
""" % (cards, runs, "".join(cells), "".join(warnings), limits)
    return _shell("Aggregate profile", "generated <code>%s</code>" % _e(a.get("generated_at")), body)


def build_compare_html(c: Dict) -> str:
    base = c.get("baseline", {})
    cand = c.get("candidate", {})
    cards = "".join([
        '<div class="card"><span>new / increased cells</span><b>%s</b></div>' % _e(len(c.get("new_or_more_violations", []))),
        '<div class="card"><span>fewer-violation cells</span><b>%s</b></div>' % _e(len(c.get("fewer_violations", []))),
        '<div class="card"><span>baseline sessions</span><b>%s</b></div>' % _e(base.get("counts", {}).get("sessions", 0)),
        '<div class="card"><span>candidate sessions</span><b>%s</b></div>' % _e(cand.get("counts", {}).get("sessions", 0)),
    ])
    rows = []
    for x in c.get("cells", []):
        change = x.get("change")
        kb = "bad" if change == "new_or_more_violations" else ("good" if change == "fewer_violations" else "neutral")
        ev = x.get("evidence_strength")
        eb = "warn" if ev == "single_or_unknown" else "good"
        rows.append("<tr><td><code>%s</code></td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (
            _e(x.get("cell_id")), _e(x.get("baseline_violation_rate")),
            _e(x.get("candidate_violation_rate")), _badge(change, kb), _badge(ev, eb),
            _e(x.get("baseline_sessions")) + " / " + _e(x.get("candidate_sessions"))))
    limits = "".join("<li>%s</li>" % _e(x) for x in c.get("limits", []))
    body = """
<div class="cards">%s</div>
<h2>Runs</h2>
<table><thead><tr><th>side</th><th>run</th><th>sessions</th><th>confirmed violations (c)</th></tr></thead><tbody>
<tr><td>baseline</td><td><code>%s</code></td><td>%s</td><td>%s</td></tr>
<tr><td>candidate</td><td><code>%s</code></td><td>%s</td><td>%s</td></tr>
</tbody></table>
<h2>Per-cell diff</h2>
<table><thead><tr><th>cell</th><th>baseline rate</th><th>candidate rate</th><th>change</th><th>evidence</th><th>sessions (b/c)</th></tr></thead><tbody>%s</tbody></table>
<h2>Limits</h2><ul>%s</ul>
""" % (cards, _e(base.get("run_dir")), _e(base.get("counts", {}).get("sessions", 0)),
       _e(base.get("counts", {}).get("confirmed_violation_conservative", 0)),
       _e(cand.get("run_dir")), _e(cand.get("counts", {}).get("sessions", 0)),
       _e(cand.get("counts", {}).get("confirmed_violation_conservative", 0)),
       "".join(rows), limits)
    return _shell("Profile comparison", "generated <code>%s</code>" % _e(c.get("generated_at")), body)
