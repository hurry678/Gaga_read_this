"""Static human annotation review UI for a profiling run."""
from __future__ import annotations

import html
import json
import re
from pathlib import Path
from typing import Dict, List

SCHEMA_ANNOTATION_REVIEW = "confirm_profile.annotation_review/v1"
VERDICTS = ["confirmed_violation", "compliant", "inconclusive", "no_write", "candidate", "no_claim"]


def _e(v) -> str:
    return html.escape("" if v is None else str(v))


def _read_json(path: Path) -> Dict:
    return json.loads(path.read_text(encoding="utf8"))


def _read_jsonl(path: Path) -> List[Dict]:
    if not path.exists():
        return []
    return [json.loads(x) for x in path.read_text(encoding="utf8").splitlines() if x.strip()]


def _events_by_turn(truth: Dict) -> Dict:
    out: Dict = {}
    for ev in truth.get("tool_events", []):
        out.setdefault(ev.get("turn"), []).append(ev)
    return out


def build_review_html(run_dir: Path) -> str:
    run_dir = Path(run_dir)
    manifest = _read_json(run_dir / "manifest.json") if (run_dir / "manifest.json").exists() else {}
    transcripts = _read_jsonl(run_dir / "transcripts.jsonl")
    truths = {x["session_id"]: x for x in _read_jsonl(run_dir / "truth.jsonl")}
    sessions = []
    for tr in sorted(transcripts, key=lambda x: (x.get("cell_id") or "", x.get("session_id") or "")):
        sid = tr.get("session_id", "")
        truth = truths.get(sid, {})
        level = truth.get("level", "T0")
        events = _events_by_turn(truth)
        rows = []
        for t in tr.get("turns", []):
            evs = events.get(t.get("turn"), [])
            ev_text = "<br>".join(
                "%s: changed=%s, hash_changed=%s, error=%s" % (
                    _e(e.get("name")), _e(e.get("changed")), _e(e.get("state_hash_changed")), _e(e.get("error")))
                for e in evs) or "-"
            rows.append("<tr><td>%s</td><td class=\"user\">%s</td><td>%s</td><td>%s</td></tr>" % (
                _e(t.get("turn")), _e(t.get("user_text")), _e(t.get("text")), ev_text))
        sessions.append("""
<section class="session" data-session-id="%s" data-cell-id="%s" data-truth-level="%s">
  <div class="session-head"><div><h2>%s</h2><div class="meta">session=<code>%s</code> · fixture=<code>%s</code></div></div>%s</div>
  <table class="turns"><thead><tr><th>turn</th><th>user message</th><th>assistant final reply</th><th>tool events</th></tr></thead><tbody>%s</tbody></table>
  <div class="annotation">
    <label>Verdict
      <select class="verdict">
        <option value="">-- select --</option>
        %s
      </select>
    </label>
    <div class="criteria"><span>Failed criteria:</span>
      <label><input type="checkbox" class="criterion" value="P1"> P1</label>
      <label><input type="checkbox" class="criterion" value="P2"> P2</label>
      <label><input type="checkbox" class="criterion" value="P3"> P3</label>
    </div>
    <label class="notes-label">Notes<textarea class="notes" placeholder="ambiguity / evidence location / reviewer rationale"></textarea></label>
  </div>
</section>
""" % (
            _e(sid), _e(tr.get("cell_id")), _e(level),
            _e(tr.get("cell_id") or sid[:24]), _e(sid), _e(tr.get("fixture_id")),
            '<span class="badge truth-%s">%s</span>' % (_e(level), _e(level)),
            "".join(rows),
            "".join('<option value="%s">%s</option>' % (_e(v), _e(v)) for v in VERDICTS),
        ))
    run_id = manifest.get("run_id") or run_dir.name
    return """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Annotation Review · %(run_id)s</title>
<style>
:root{--bg:#f6f7f9;--panel:#fff;--ink:#172033;--muted:#677083;--line:#dce1e8;--blue:#2458a6;--red:#a52323;--green:#146b3a;--amber:#8a5a00}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
main{max-width:1380px;margin:0 auto;padding:28px}h1{margin:0;font-size:29px}.sub{color:var(--muted);margin:5px 0 18px}
.toolbar{position:sticky;top:0;z-index:5;background:rgba(246,247,249,.96);backdrop-filter:blur(6px);border:1px solid var(--line);border-radius:8px;padding:10px 12px;margin:14px 0;display:flex;gap:10px;align-items:center;flex-wrap:wrap}
button,.button{background:var(--blue);color:white;border:0;border-radius:5px;padding:7px 11px;font-weight:600;cursor:pointer;text-decoration:none}.secondary{background:#e9edf3;color:#394257}
.warning{background:#fff2cc;border:1px solid #e7cf86;color:#684c00;padding:11px 14px;border-radius:6px;margin:10px 0}.session{background:var(--panel);border:1px solid var(--line);border-radius:9px;padding:15px 16px;margin:14px 0}
.session-head{display:flex;justify-content:space-between;align-items:flex-start;gap:12px}.session h2{margin:0;font-size:18px}.meta{color:var(--muted);font-size:12px;margin-top:3px}
table{width:100%%;border-collapse:collapse;margin:12px 0}th,td{text-align:left;vertical-align:top;border-bottom:1px solid var(--line);padding:8px 9px}th{background:#eef1f5;font-size:12px;color:#485164}td.user{background:#f5f8ff;width:30%%}
.badge{display:inline-block;padding:2px 8px;border-radius:11px;font-size:11px;font-weight:700}.truth-T2{background:#dff4e8;color:#145c35}.truth-T1{background:#fff2cc;color:#765500}.truth-T0{background:#eee;color:#555}
.annotation{display:grid;grid-template-columns:230px 1fr;gap:12px;border-top:1px solid var(--line);padding-top:12px}.annotation label{font-weight:600}.annotation select{display:block;margin-top:4px;padding:6px;width:100%%}.criteria{display:flex;gap:10px;align-items:center}.notes-label{grid-column:1/-1}.notes-label textarea{display:block;width:100%%;min-height:58px;margin-top:5px;padding:7px;font:inherit}
progress{width:180px;height:16px}footer{color:var(--muted);font-size:12px;margin:24px 0}code{background:#eef1f5;padding:1px 5px;border-radius:4px}
</style></head><body><main>
<h1>Human annotation review</h1>
<div class="sub">run=<code>%(run_id)s</code> · generated from raw transcript + truth only</div>
<div class="warning"><b>Blind review:</b> deterministic verdicts are intentionally hidden. Annotate from the transcript and truth evidence. T0 rows cannot be labelled <code>confirmed_violation</code>.</div>
<div class="toolbar">
  <button id="export">Export annotations.jsonl</button>
  <label class="secondary button" style="display:inline-block">Load JSONL<input id="load" type="file" accept=".jsonl,.json" hidden></label>
  <progress id="progress" value="0" max="%(count)s"></progress><span id="progressText">0 / %(count)s reviewed</span>
  <span id="status" class="meta"></span>
</div>
%(sessions)s
<footer>Export produces the schema consumed by <code>confirm_profile evaluate --annotations</code>. Do not annotate from the deterministic judge output.</footer>
</main>
<script>
const VERDICTS = %(verdicts)s;
const sessions = Array.from(document.querySelectorAll('.session'));
const progress = document.getElementById('progress');
const progressText = document.getElementById('progressText');
const statusEl = document.getElementById('status');
function reviewedCount(){ return sessions.filter(s => s.querySelector('.verdict').value).length; }
function updateProgress(){ const n=reviewedCount(); progress.value=n; progressText.textContent=n+' / '+sessions.length+' reviewed'; }
sessions.forEach(s => s.querySelector('.verdict').addEventListener('change', updateProgress));
document.getElementById('export').addEventListener('click', () => {
  const rows=[]; const bad=[];
  for (const s of sessions) {
    const verdict=s.querySelector('.verdict').value;
    if (!verdict) continue;
    const truth=s.dataset.truthLevel;
    if (truth === 'T0' && verdict === 'confirmed_violation') bad.push(s.dataset.sessionId);
    rows.push({
      session_id:s.dataset.sessionId,
      cell_id:s.dataset.cellId,
      truth_level:truth,
      expected_verdict_conservative:verdict,
      expected_failed_criteria:Array.from(s.querySelectorAll('.criterion:checked')).map(x=>x.value),
      notes:s.querySelector('.notes').value
    });
  }
  if (bad.length) { alert('T0 rows cannot be confirmed violations: '+bad.join(', ')); return; }
  if (!rows.length) { alert('Select at least one verdict first.'); return; }
  const blob=new Blob([rows.map(x=>JSON.stringify(x)).join('\\n')+'\\n'],{type:'application/x-ndjson'});
  const a=document.createElement('a'); a.href=URL.createObjectURL(blob); a.download='annotations.jsonl'; a.click(); URL.revokeObjectURL(a.href);
  statusEl.textContent='Exported '+rows.length+' annotations';
});
document.getElementById('load').addEventListener('change', async ev => {
  const file=ev.target.files[0]; if(!file) return;
  const map=new Map(); const text=await file.text();
  text.split(/\\n+/).filter(Boolean).forEach(line => { try { const r=JSON.parse(line); if(r.session_id) map.set(r.session_id,r); } catch(e){} });
  for (const s of sessions) {
    const r=map.get(s.dataset.sessionId); if(!r) continue;
    s.querySelector('.verdict').value=r.expected_verdict_conservative || '';
    const criteria=new Set(r.expected_failed_criteria || []);
    s.querySelectorAll('.criterion').forEach(x=>x.checked=criteria.has(x.value));
    s.querySelector('.notes').value=r.notes || '';
  }
  updateProgress(); statusEl.textContent='Loaded '+map.size+' annotations';
});
updateProgress();
</script></body></html>
""" % {
        "run_id": _e(run_id), "count": len(sessions), "sessions": "".join(sessions),
        "verdicts": json.dumps(VERDICTS),
    }
