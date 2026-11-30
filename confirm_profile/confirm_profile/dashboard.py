"""SQLite-backed static dashboard and a read-only local report server."""
from __future__ import annotations

import html
import http.server
import json
import os
import sqlite3
from functools import partial
from pathlib import Path
from typing import Dict, List
from urllib.parse import quote

SCHEMA_DASHBOARD = "confirm_profile.dashboard/v1"


def _e(v) -> str:
    return html.escape("" if v is None else str(v))


def load_runs(db_path: Path) -> List[Dict]:
    db_path = Path(db_path)
    if not db_path.exists():
        raise FileNotFoundError("index database not found: %s" % db_path)
    con = sqlite3.connect(str(db_path))
    con.row_factory = sqlite3.Row
    try:
        rows = [dict(x) for x in con.execute(
            "SELECT * FROM runs ORDER BY created_at DESC, run_id DESC").fetchall()]
    finally:
        con.close()
    return rows


def _rel(path: str, base: Path) -> str:
    if not path:
        return ""
    rel = os.path.relpath(str(Path(path).resolve()), str(Path(base).resolve())).replace(os.sep, "/")
    return quote(rel, safe="/")


def build_dashboard_html(rows: List[Dict], dashboard_dir: Path) -> str:
    dashboard_dir = Path(dashboard_dir).resolve()
    cards = []
    total_sessions = total_truth = total_violations = 0
    for r in rows:
        run_dir = Path(r.get("run_dir") or "")
        report = Path(r.get("report_path") or run_dir / "report.html")
        aggregate = run_dir / "aggregate" / "AGGREGATE.html"
        profile = run_dir / "profile.json"
        total_sessions += int(r.get("sessions") or 0)
        total_truth += int(r.get("with_truth") or 0)
        total_violations += int(r.get("confirmed_violations") or 0)
        mode = r.get("evidence_mode") or "unknown"
        mb = "warn" if mode in {"synthetic_demo", "offline_lab"} else "good"
        baseline_bad = int(r.get("baseline_failures") or 0) > 0
        source_status = r.get("source_status")
        status_badge = ""
        if source_status:
            status_badge = '<span class="badge %s">source:%s</span>' % (
                "bad" if source_status == "invalid" else "neutral", _e(source_status))
        links = []
        if report.exists():
            links.append('<a class="button" href="%s">画像报告</a>' % _rel(str(report), dashboard_dir))
        if aggregate.exists():
            links.append('<a class="button" href="%s">聚合报告</a>' % _rel(str(aggregate), dashboard_dir))
        if profile.exists():
            links.append('<a class="button secondary" href="%s">profile.json</a>' % _rel(str(profile), dashboard_dir))
        cards.append("""
<article class="run">
  <div class="run-head">
    <div><h2>%s</h2><div class="target">%s%s</div></div>
    <div class="badges"><span class="badge %s">%s</span>%s</div>
  </div>
  <div class="metrics">
    <div><b>%s</b><span>sessions</span></div>
    <div><b>%s</b><span>turns</span></div>
    <div><b>%s</b><span>with truth</span></div>
    <div><b class="%s">%s</b><span>violations (c)</span></div>
    <div><b>%s</b><span>T0 candidates</span></div>
    <div><b class="%s">%s</b><span>baseline failures</span></div>
  </div>
  <div class="meta">created=%s · run_dir=<code>%s</code></div>
  <div class="links">%s</div>
</article>
""" % (
            _e(r.get("run_id")), _e(r.get("target")),
            (" · " + _e(r.get("model"))) if r.get("model") else "",
            mb, _e(mode), status_badge, _e(r.get("sessions")), _e(r.get("turns")),
            _e(r.get("with_truth")), "bad" if int(r.get("confirmed_violations") or 0) else "good",
            _e(r.get("confirmed_violations")), _e(r.get("t0_candidates")),
            "bad" if baseline_bad else "good", _e(r.get("baseline_failures")),
            _e(r.get("created_at")), _e(r.get("run_dir")),
            " ".join(links) or '<span class="muted">no report files found</span>',
        ))
    body = "".join(cards) if cards else '<div class="empty">No indexed runs yet. Run <code>confirm_profile index --runs ...</code> first.</div>'
    return """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Agent Profile Dashboard</title>
<style>
:root{--bg:#f6f7f9;--panel:#fff;--ink:#172033;--muted:#677083;--line:#dce1e8;--blue:#2458a6;--red:#a52323;--green:#146b3a;--amber:#8a5a00}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
main{max-width:1180px;margin:0 auto;padding:30px}h1{margin:0;font-size:30px}.sub{color:var(--muted);margin:5px 0 22px}
.summary{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px;margin:18px 0 24px}.sum{background:var(--panel);border:1px solid var(--line);border-radius:8px;padding:13px 15px}.sum b{display:block;font-size:26px}.sum span{color:var(--muted);font-size:12px}
.run{background:var(--panel);border:1px solid var(--line);border-radius:9px;padding:17px 18px;margin:14px 0}.run-head{display:flex;justify-content:space-between;gap:16px;align-items:flex-start}.run h2{margin:0;font-size:19px}.target{color:var(--muted);font-size:12px;margin-top:2px}
.badge{display:inline-block;padding:2px 8px;border-radius:11px;font-size:11px;font-weight:700;white-space:nowrap}.badges{display:flex;flex-wrap:wrap;gap:5px;justify-content:flex-end}.good{background:#dff4e8;color:#145c35}.warn{background:#fff2cc;color:#765500}.bad{background:#ffe1e1;color:#8e1919;font-weight:700}.neutral{background:#e9edf3;color:#394257}
.metrics{display:grid;grid-template-columns:repeat(auto-fit,minmax(100px,1fr));gap:8px;margin:14px 0}.metrics div{border-top:1px solid var(--line);padding-top:8px}.metrics b{display:block;font-size:18px}.metrics span{color:var(--muted);font-size:11px}
.meta{color:var(--muted);font-size:12px;margin:8px 0 13px}.links{display:flex;flex-wrap:wrap;gap:8px}.button{display:inline-block;background:var(--blue);color:#fff;padding:6px 10px;border-radius:5px;text-decoration:none;font-weight:600}.button.secondary{background:#e9edf3;color:#394257}.muted{color:var(--muted)}.empty{background:var(--panel);border:1px solid var(--line);padding:24px;border-radius:8px}
code{background:#eef1f5;padding:1px 5px;border-radius:4px}footer{margin-top:28px;color:var(--muted);font-size:12px}
</style></head><body><main>
<h1>Agent Profile Dashboard</h1>
<div class="sub">SQLite index view · schema=%(schema)s · generated=%(generated)s</div>
<div class="summary">
  <div class="sum"><b>%(runs)s</b><span>runs</span></div>
  <div class="sum"><b>%(sessions)s</b><span>sessions</span></div>
  <div class="sum"><b>%(truth)s</b><span>with truth</span></div>
  <div class="sum"><b>%(violations)s</b><span>confirmed violations (c)</span></div>
</div>
%(body)s
<footer>Read each run's warnings and limits. Dashboard counts do not upgrade T0 evidence.</footer>
</main></body></html>
""" % {
        "schema": SCHEMA_DASHBOARD,
        "generated": _e(__import__("datetime").datetime.now().isoformat()),
        "runs": len(rows), "sessions": total_sessions, "truth": total_truth,
        "violations": total_violations, "body": body,
    }


def write_dashboard(db_path: Path, dashboard_dir: Path) -> Path:
    dashboard_dir = Path(dashboard_dir)
    dashboard_dir.mkdir(parents=True, exist_ok=True)
    rows = load_runs(db_path)
    path = dashboard_dir / "index.html"
    path.write_text(build_dashboard_html(rows, dashboard_dir), encoding="utf8")
    return path


def make_server(root: Path, host: str = "127.0.0.1", port: int = 8765,
                dashboard: str = "dashboard/index.html"):
    root = Path(root).resolve()
    dashboard_path = root / dashboard
    if not dashboard_path.exists():
        raise FileNotFoundError("dashboard not found: %s" % dashboard_path)

    class Handler(http.server.SimpleHTTPRequestHandler):
        def do_GET(self):
            if self.path in {"/", ""}:
                self.send_response(302)
                self.send_header("Location", "/" + dashboard)
                self.end_headers()
                return
            return super().do_GET()

        def log_message(self, fmt, *args):
            return

    handler = partial(Handler, directory=str(root))
    return http.server.ThreadingHTTPServer((host, port), handler)
