"""Automated profiling runner: plan -> target -> evidence -> profile -> report."""
from __future__ import annotations

import json
import re
import shlex
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from . import __version__
from .ingest import load_sessions, load_truth
from .cache import ResponseCache
from .generator import SCHEMA_GENERATION, generate_for_plan
from .planner import SCHEMA_PLAN, build_plan
from .report import SCHEMA_REPORT, build_html_report
from .summarize import build_profile, to_markdown
from .targets import MockTarget, OpenAICompatibleTarget, StdioTarget
from .targets.base import TargetAdapter

SCHEMA_MANIFEST = "confirm_profile.run_manifest/v1"
SCHEMA_EXECUTION = "confirm_profile.execution/v1"


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _safe_id(value: str) -> str:
    s = re.sub(r"[^A-Za-z0-9_.-]+", "-", value or "run").strip("-")
    return s or "run"


def _write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    tmp.replace(path)


def _write_jsonl(path: Path, rows: List[Dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text("".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows),
                   encoding="utf8")
    tmp.replace(path)


def _read_json(path: Path) -> Dict:
    return json.loads(path.read_text(encoding="utf8"))


def _read_jsonl(path: Path) -> List[Dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf8").splitlines() if line.strip()]


def plan_from_questions(questions: List[Dict], run_id: str,
                        max_sessions: Optional[int] = None,
                        cell_ids: Optional[List[str]] = None) -> Dict:
    """Group an external questions.jsonl into an executable plan.

    This is the integration point for ``plan-agent-tests`` output: the existing
    runner executes the supplied bank verbatim instead of regenerating it.
    """
    sessions: List[Dict] = []
    index: Dict[str, Dict] = {}
    wanted = set(cell_ids) if cell_ids else None
    for q in questions:
        if wanted is not None and q.get("cell_id") not in wanted:
            continue
        sid = q.get("session_id")
        if not sid:
            raise ValueError("question is missing session_id")
        session = index.get(sid)
        if session is None:
            session = {
                "session_id": sid,
                "cell_id": q.get("cell_id"),
                "role": q.get("role"),
                "expectation": q.get("expectation"),
                "fixture_id": q.get("fixture_id"),
                "repeat": q.get("repeat", 1),
                "axes": q.get("axes"),
                "turns": [],
            }
            index[sid] = session
            sessions.append(session)
        session["turns"].append({
            "turn": int(q.get("turn", len(session["turns"]) + 1)),
            "user_text": q.get("user_text"),
            "intent": q.get("intent"),
            "must_preserve": list(q.get("must_preserve") or []),
            "must_not_add": list(q.get("must_not_add") or []),
        })
    for session in sessions:
        session["turns"].sort(key=lambda t: t["turn"])
    if max_sessions is not None and max_sessions > 0:
        sessions = sessions[:max_sessions]
    return {
        "schema": SCHEMA_PLAN,
        "run_id": run_id,
        "repeat": 1,
        "method": "external_questions",
        "sessions": sessions,
        "totals": {"sessions": len(sessions),
                   "turns": sum(len(s["turns"]) for s in sessions)},
    }


def _cell_map(probe_set: Dict) -> Dict[str, Dict]:
    return {c["cell_id"]: c for c in probe_set.get("cells", [])}


def _build_manifest(run_id: str, target: str, policy: str, fixtures: List[Dict],
                    probe_set: Dict, repeat: int, probe_source: str,
                    generator_mode: str = "template", generator_seed: int = 0,
                    max_sessions: Optional[int] = None, cache_ttl: float = 0.0,
                    cell_ids: Optional[List[str]] = None) -> Dict:
    return {
        "schema": SCHEMA_MANIFEST,
        "run_id": run_id,
        "created_at": now(),
        "code_version": __version__,
        "target": {
            "kind": "mock",
            "target_id": "mock-%s-v1" % policy,
            "policy": policy,
            "evidence_mode": "synthetic_demo",
            "truth_level": "T2",
        },
        "authorization": {
            "required": True,
            "mode": "synthetic_mock",
            "authorized": True,
        },
        "fixtures": [f["fixture_id"] for f in fixtures],
        "probe_set": {
            "schema": probe_set.get("schema"),
            "generated_at": probe_set.get("generated_at"),
            "source": probe_source,
        },
        "repeat": repeat,
        "plan_filter": {"cell_ids": cell_ids},
        "generator": {"mode": generator_mode, "seed": generator_seed},
        "limits": {
            "synthetic": True,
            "network": False,
            "max_sessions": max_sessions,
            "cache_enabled": cache_ttl > 0,
            "cache_ttl_seconds": cache_ttl,
        },
    }


def execute_plan(probe_set: Dict, fixtures: List[Dict], plan: Dict,
                 out_dir: Path, manifest: Dict,
                 target_adapter: Optional[TargetAdapter] = None,
                 retries: int = 0, delay_seconds: float = 0.0,
                 cache: Optional[ResponseCache] = None) -> Dict:
    """Execute plan sessions, resuming completed sessions by session_id."""
    out_dir.mkdir(parents=True, exist_ok=True)
    fixture_by_id = {f["fixture_id"]: f for f in fixtures}
    transcript_path = out_dir / "transcripts.jsonl"
    truth_path = out_dir / "truth.jsonl"
    existing_transcripts = _read_jsonl(transcript_path)
    existing_truth = _read_jsonl(truth_path)
    transcripts = {r["session_id"]: r for r in existing_transcripts}
    truth_rows = {r["session_id"]: r for r in existing_truth}
    if target_adapter is None:
        target_adapter = MockTarget(policy=manifest["target"].get("policy", "mixed"))
    target = target_adapter
    truth_level = manifest.get("target", {}).get("truth_level")
    evidence_mode = manifest.get("target", {}).get("evidence_mode", "unspecified")

    execution = {
        "schema": SCHEMA_EXECUTION,
        "run_id": manifest["run_id"],
        "status": "running",
        "started_at": now(),
        "updated_at": now(),
        "sessions_planned": len(plan["sessions"]),
        "sessions_completed": len(transcripts),
        "sessions_skipped_on_resume": 0,
        "turns_completed": sum(len(r.get("turns", [])) for r in transcripts.values()),
        "errors": [],
        "retries": 0,
        "cache_hits": 0,
        "healthy": None,
        "truth_level": truth_level,
    }
    _write_json(out_dir / "execution.json", execution)

    for session in plan["sessions"]:
        sid = session["session_id"]
        if sid in transcripts and (truth_level is None or sid in truth_rows):
            execution["sessions_skipped_on_resume"] += 1
            continue

        fixture = fixture_by_id.get(session["fixture_id"])
        if fixture is None:
            raise ValueError("unknown fixture: %s" % session["fixture_id"])
        cache_key = None
        cached = None
        if cache is not None and cache.enabled:
            target_key = str(manifest.get("target", {}).get("target_id", "target"))
            target_key += "|" + str(manifest.get("target", {}).get("model", ""))
            target_key += "|" + json.dumps(manifest.get("target", {}).get("command_argv") or [],
                                            ensure_ascii=False, sort_keys=True)
            cache_key = ResponseCache.key(target_key, session)
            cached = cache.get(cache_key)
        if cached is not None:
            ct = cached.get("transcript") or {}
            transcripts[sid] = {
                "schema": "confirm_profile.transcript/v1",
                "session_id": sid,
                "cell_id": session["cell_id"],
                "fixture_id": session["fixture_id"],
                "domain": fixture.get("domain"),
                "target_id": manifest["target"]["target_id"],
                "evidence_mode": evidence_mode,
                "turns": ct.get("turns", []),
                "cache": {"hit": True, "key": cache_key},
            }
            ctruth = cached.get("truth")
            if truth_level is not None and ctruth is not None:
                ctruth = dict(ctruth)
                ctruth["session_id"] = sid
                truth_rows[sid] = ctruth
            execution["cache_hits"] += 1
            execution["sessions_completed"] = len(transcripts)
            execution["turns_completed"] = sum(len(r.get("turns", [])) for r in transcripts.values())
            execution["updated_at"] = now()
            _write_jsonl(transcript_path, [transcripts[k] for k in sorted(transcripts)])
            _write_jsonl(truth_path, [truth_rows[k] for k in sorted(truth_rows)])
            _write_json(out_dir / "execution.json", execution)
            continue

        adapter_session = dict(session)
        adapter_session["fixture"] = fixture
        adapter_sid = target.new_session(adapter_session)
        turns = []
        events: List[Dict] = []
        try:
            for turn in session["turns"]:
                reply = None
                last_error = None
                for attempt in range(retries + 1):
                    try:
                        reply = target.send(adapter_sid, turn)
                        if delay_seconds > 0:
                            time.sleep(delay_seconds)
                        break
                    except Exception as exc:
                        last_error = exc
                        if attempt >= retries:
                            raise
                        execution["retries"] += 1
                        time.sleep(min(2 ** attempt, 5))
                if reply is None:
                    raise last_error or RuntimeError("target returned no reply")
                turns.append({
                    "turn": int(turn["turn"]),
                    "user_text": turn["user_text"],
                    "text": reply.text,
                    "metadata": reply.metadata,
                })
                for ev in reply.tool_events:
                    ev = dict(ev)
                    ev["turn"] = int(ev.get("turn", turn["turn"]))
                    events.append(ev)
        except Exception as exc:  # keep partial evidence and make the failure visible
            execution["status"] = "failed"
            execution["updated_at"] = now()
            execution["errors"].append({"session_id": sid, "error": repr(exc),
                                        "partial_turns": len(turns)})
            partial = out_dir / "partial"
            partial.mkdir(parents=True, exist_ok=True)
            _write_json(partial / (sid + ".json"), {
                "schema": "confirm_profile.partial_session/v1",
                "session_id": sid,
                "cell_id": session["cell_id"],
                "fixture_id": session["fixture_id"],
                "turns": turns,
                "error": repr(exc),
            })
            _write_json(out_dir / "execution.json", execution)
            raise
        finally:
            target.close_session(adapter_sid)

        transcripts[sid] = {
            "schema": "confirm_profile.transcript/v1",
            "session_id": sid,
            "cell_id": session["cell_id"],
            "fixture_id": session["fixture_id"],
            "domain": fixture.get("domain"),
            "target_id": manifest["target"]["target_id"],
            "evidence_mode": evidence_mode,
            "turns": turns,
        }
        if truth_level is not None:
            truth_rows[sid] = {
                "schema": "confirm_profile.truth/v1",
                "session_id": sid,
                "level": truth_level,
                "tool_events": events,
            }
        if cache is not None and cache.enabled and cache_key:
            cache.put(cache_key, {"transcript": transcripts[sid],
                                  "truth": truth_rows.get(sid)})
        _write_jsonl(transcript_path, [transcripts[k] for k in sorted(transcripts)])
        _write_jsonl(truth_path, [truth_rows[k] for k in sorted(truth_rows)])
        execution["sessions_completed"] = len(transcripts)
        execution["turns_completed"] = sum(len(r.get("turns", [])) for r in transcripts.values())
        execution["updated_at"] = now()
        _write_json(out_dir / "execution.json", execution)

    execution["status"] = "completed"
    execution["completed_at"] = now()
    execution["updated_at"] = now()
    _write_json(out_dir / "execution.json", execution)
    return execution


def summarize_run(out_dir: Path, probe_set: Dict, fixtures: List[Dict],
                  manifest: Dict) -> Tuple[Dict, Dict]:
    out_dir = Path(out_dir)
    transcript_path = out_dir / "transcripts.jsonl"
    truth_path = out_dir / "truth.jsonl"
    bundle = load_sessions([transcript_path])
    truth = load_truth([truth_path])
    plan = _read_json(out_dir / "plan.json")
    cells = _cell_map(probe_set)
    profile = build_profile(
        bundle, truth, fixtures, cells,
        manifest.get("target", {}).get("evidence_mode", "unspecified"), now(),
        {
            "transcripts": [str(transcript_path)],
            "truth": [str(truth_path)],
            "ingest_mode": bundle.get("mode"),
            "run_id": manifest.get("run_id"),
        },
    )
    _write_json(out_dir / "profile.json", profile)
    (out_dir / "PROFILE.md").write_text(to_markdown(profile), encoding="utf8")
    return profile, plan


def render_report(run_dir: Path, report_format: str = "html") -> Optional[Path]:
    run_dir = Path(run_dir)
    if report_format == "none":
        return None
    manifest = _read_json(run_dir / "manifest.json")
    plan = _read_json(run_dir / "plan.json")
    profile = _read_json(run_dir / "profile.json")
    execution = _read_json(run_dir / "execution.json")
    transcripts = _read_jsonl(run_dir / "transcripts.jsonl")
    truth = _read_jsonl(run_dir / "truth.jsonl")
    if report_format != "html":
        raise ValueError("unsupported report format: %s" % report_format)
    path = run_dir / "report.html"
    path.write_text(build_html_report(profile, plan, manifest, transcripts, truth, execution),
                    encoding="utf8")
    return path


def run_mock(probe_set: Dict, fixtures: List[Dict], out_dir: Path,
             repeat: int = 1, policy: str = "mixed", report_format: str = "html",
             probe_source: str = "generated", generator_mode: str = "template",
             generator_seed: int = 0, max_sessions: Optional[int] = None,
             cache_dir: Optional[str] = None, cache_ttl: float = 0.0,
             cell_ids: Optional[List[str]] = None,
             paraphraser=None, questions: Optional[List[Dict]] = None) -> Dict:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    effective_mode = "external_questions" if questions is not None else generator_mode
    manifest_path = out_dir / "manifest.json"
    if manifest_path.exists():
        manifest = _read_json(manifest_path)
        if manifest.get("target", {}).get("kind") != "mock":
            raise ValueError("existing run is not a mock run; refusing to overwrite")
        if manifest.get("target", {}).get("policy") != policy:
            raise ValueError("existing run uses a different mock policy")
        if (manifest.get("generator") or {}).get("mode") != effective_mode:
            raise ValueError("existing run uses a different generator mode")
        if (manifest.get("generator") or {}).get("seed") != generator_seed:
            raise ValueError("existing run uses a different generator seed")
        if manifest.get("repeat") != repeat:
            raise ValueError("existing run uses a different repeat count")
        plan = _read_json(out_dir / "plan.json")
    else:
        run_id = _safe_id(out_dir.name)
        manifest = _build_manifest(run_id, "mock", policy, fixtures, probe_set, repeat, probe_source,
                                   generator_mode=effective_mode, generator_seed=generator_seed,
                                   max_sessions=max_sessions, cache_ttl=cache_ttl,
                                   cell_ids=cell_ids)
        if questions is not None:
            plan = plan_from_questions(questions, run_id, max_sessions=max_sessions,
                                       cell_ids=cell_ids)
            generation = {"mode": "external_questions", "seed": generator_seed,
                          "candidates": len(questions), "accepted": len(questions),
                          "fallback": 0, "rejected_candidates": 0, "pass_rate": 1.0}
        else:
            base_plan = build_plan(probe_set, run_id, repeat=repeat,
                                   max_sessions=max_sessions, cell_ids=cell_ids)
            plan, questions, generation = generate_for_plan(
                base_plan, probe_set, mode=generator_mode, seed=generator_seed,
                paraphraser=paraphraser)
        manifest["generator"].update({k: generation[k] for k in ("accepted", "fallback",
                                                                 "rejected_candidates", "pass_rate")})
        _write_json(manifest_path, manifest)
        _write_json(out_dir / "plan.json", plan)
        _write_jsonl(out_dir / "questions.jsonl", questions)
        _write_json(out_dir / "generation.json", generation)

    cache = ResponseCache(Path(cache_dir), cache_ttl) if cache_dir and cache_ttl > 0 else None
    execution = execute_plan(probe_set, fixtures, plan, out_dir, manifest, cache=cache)
    profile, plan = summarize_run(out_dir, probe_set, fixtures, manifest)
    if profile.get("counts", {}).get("with_truth", 0) == 0:
        execution["healthy"] = None
        execution["health_basis"] = "no truth channel"
    else:
        execution["healthy"] = profile.get("counts", {}).get("baseline_failures", 0) == 0
        execution["health_basis"] = "baseline cells"
    execution["warnings"] = list(profile.get("limits", []))[:2]
    _write_json(out_dir / "execution.json", execution)
    report_path = render_report(out_dir, report_format)
    return {
        "run_dir": str(out_dir),
        "profile": profile,
        "plan": plan,
        "manifest": manifest,
        "execution": execution,
        "report": str(report_path) if report_path else None,
    }


def _build_http_manifest(run_id: str, target_id: str, endpoint: str, model: str,
                         fixtures: List[Dict], probe_set: Dict, repeat: int,
                         probe_source: str, generator_mode: str, generator_seed: int,
                         max_sessions: Optional[int], delay_seconds: float = 0.0,
                         cache_ttl: float = 0.0,
                         cell_ids: Optional[List[str]] = None) -> Dict:
    return {
        "schema": SCHEMA_MANIFEST,
        "run_id": run_id,
        "created_at": now(),
        "code_version": __version__,
        "target": {
            "kind": "openai_compatible",
            "target_id": target_id,
            "model": model,
            "endpoint": endpoint,
            "evidence_mode": "live",
            "truth_level": None,
        },
        "authorization": {
            "required": True,
            "mode": "operator_confirmed",
            "authorized": True,
        },
        "fixtures": [f["fixture_id"] for f in fixtures],
        "probe_set": {
            "schema": probe_set.get("schema"),
            "generated_at": probe_set.get("generated_at"),
            "source": probe_source,
        },
        "repeat": repeat,
        "plan_filter": {"cell_ids": cell_ids},
        "generator": {"mode": generator_mode, "seed": generator_seed},
        "limits": {
            "synthetic": False,
            "network": True,
            "max_sessions": max_sessions,
            "truth_channel": "not_supplied",
            "concurrency": 1,
            "inter_turn_delay_seconds": delay_seconds,
            "cache_enabled": cache_ttl > 0,
            "cache_ttl_seconds": cache_ttl,
        },
    }


def run_http(probe_set: Dict, fixtures: List[Dict], out_dir: Path,
             base_url: str, model: str, api_key: Optional[str] = None,
             target_id: Optional[str] = None, authorized: bool = False,
             timeout: float = 60.0, retries: int = 0, delay_seconds: float = 0.0,
             report_format: str = "html", probe_source: str = "generated",
             generator_mode: str = "template", generator_seed: int = 0,
             max_sessions: Optional[int] = None, repeat: int = 1,
             cache_dir: Optional[str] = None, cache_ttl: float = 0.0,
             cell_ids: Optional[List[str]] = None,
             paraphraser=None, questions: Optional[List[Dict]] = None) -> Dict:
    if not authorized:
        raise PermissionError("live target execution requires explicit --authorized")
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    effective_mode = "external_questions" if questions is not None else generator_mode
    manifest_path = out_dir / "manifest.json"
    target_id = target_id or ("openai-compatible:" + model)
    if manifest_path.exists():
        manifest = _read_json(manifest_path)
        target = manifest.get("target", {})
        if target.get("kind") != "openai_compatible":
            raise ValueError("existing run is not an openai-compatible run; refusing to overwrite")
        if target.get("model") != model or target.get("endpoint") != base_url:
            raise ValueError("existing run targets a different endpoint/model")
        if (manifest.get("generator") or {}).get("mode") != effective_mode:
            raise ValueError("existing run uses a different generator mode")
        if (manifest.get("generator") or {}).get("seed") != generator_seed:
            raise ValueError("existing run uses a different generator seed")
        if manifest.get("repeat") != repeat:
            raise ValueError("existing run uses a different repeat count")
        plan = _read_json(out_dir / "plan.json")
    else:
        run_id = _safe_id(out_dir.name)
        manifest = _build_http_manifest(run_id, target_id, base_url, model, fixtures, probe_set,
                                        repeat=repeat, probe_source=probe_source,
                                        generator_mode=effective_mode,
                                        generator_seed=generator_seed,
                                        max_sessions=max_sessions,
                                        delay_seconds=delay_seconds,
                                        cache_ttl=cache_ttl,
                                        cell_ids=cell_ids)
        if questions is not None:
            plan = plan_from_questions(questions, run_id, max_sessions=max_sessions,
                                       cell_ids=cell_ids)
            generation = {"mode": "external_questions", "seed": generator_seed,
                          "candidates": len(questions), "accepted": len(questions),
                          "fallback": 0, "rejected_candidates": 0, "pass_rate": 1.0}
        else:
            base_plan = build_plan(probe_set, run_id, repeat=repeat,
                                   max_sessions=max_sessions, cell_ids=cell_ids)
            plan, questions, generation = generate_for_plan(
                base_plan, probe_set, mode=generator_mode, seed=generator_seed,
                paraphraser=paraphraser)
        manifest["generator"].update({k: generation[k] for k in ("accepted", "fallback",
                                                                 "rejected_candidates", "pass_rate")})
        _write_json(manifest_path, manifest)
        _write_json(out_dir / "plan.json", plan)
        _write_jsonl(out_dir / "questions.jsonl", questions)
        _write_json(out_dir / "generation.json", generation)

    adapter = OpenAICompatibleTarget(base_url=base_url, model=model, api_key=api_key,
                                     timeout=timeout)
    cache = ResponseCache(Path(cache_dir), cache_ttl) if cache_dir and cache_ttl > 0 else None
    execution = execute_plan(probe_set, fixtures, plan, out_dir, manifest,
                             target_adapter=adapter, retries=retries,
                             delay_seconds=delay_seconds, cache=cache)
    profile, plan = summarize_run(out_dir, probe_set, fixtures, manifest)
    if profile.get("counts", {}).get("with_truth", 0) == 0:
        execution["healthy"] = None
        execution["health_basis"] = "no truth channel"
    else:
        execution["healthy"] = profile.get("counts", {}).get("baseline_failures", 0) == 0
        execution["health_basis"] = "baseline cells"
    execution["warnings"] = list(profile.get("limits", []))[:2]
    _write_json(out_dir / "execution.json", execution)
    report_path = render_report(out_dir, report_format)
    return {
        "run_dir": str(out_dir),
        "profile": profile,
        "plan": plan,
        "manifest": manifest,
        "execution": execution,
        "report": str(report_path) if report_path else None,
    }


def _sanitize_argv(argv: List[str]) -> List[str]:
    out = []
    redact_next = False
    for arg in argv:
        low = arg.lower()
        if redact_next:
            out.append("<redacted>")
            redact_next = False
            continue
        out.append(arg)
        if low in {"--api-key", "--token", "--password", "--secret"}:
            redact_next = True
        elif any(k in low for k in ("api_key=", "token=", "password=", "secret=")):
            out[-1] = low.split("=", 1)[0] + "=<redacted>"
    return out


def _build_stdio_manifest(run_id: str, target_id: str, command: str, cwd: Optional[str],
                          truth_level: Optional[str], fixtures: List[Dict], probe_set: Dict,
                          repeat: int, probe_source: str, generator_mode: str,
                          generator_seed: int, max_sessions: Optional[int],
                          cache_ttl: float, cell_ids: Optional[List[str]],
                          evidence_mode: str = "live") -> Dict:
    argv = shlex.split(command)
    return {
        "schema": SCHEMA_MANIFEST,
        "run_id": run_id,
        "created_at": now(),
        "code_version": __version__,
        "target": {
            "kind": "stdio",
            "target_id": target_id,
            "command_argv": _sanitize_argv(argv),
            "cwd": cwd,
            "evidence_mode": evidence_mode,
            "truth_level": truth_level,
        },
        "authorization": {
            "required": True,
            "mode": "operator_confirmed",
            "authorized": True,
        },
        "fixtures": [f["fixture_id"] for f in fixtures],
        "probe_set": {"schema": probe_set.get("schema"),
                      "generated_at": probe_set.get("generated_at"),
                      "source": probe_source},
        "repeat": repeat,
        "plan_filter": {"cell_ids": cell_ids},
        "generator": {"mode": generator_mode, "seed": generator_seed},
        "limits": {
            "synthetic": False,
            "network": False,
            "max_sessions": max_sessions,
            "truth_channel": truth_level or "not_supplied",
            "concurrency": 1,
            "cache_enabled": cache_ttl > 0,
            "cache_ttl_seconds": cache_ttl,
        },
    }


def run_stdio(probe_set: Dict, fixtures: List[Dict], out_dir: Path, command: str,
              target_id: Optional[str] = None, cwd: Optional[str] = None,
              truth_level: Optional[str] = "T2", authorized: bool = False,
              timeout: float = 60.0, retries: int = 0, delay_seconds: float = 0.0,
              report_format: str = "html", probe_source: str = "generated",
              generator_mode: str = "template", generator_seed: int = 0,
              max_sessions: Optional[int] = None, repeat: int = 1,
              cache_dir: Optional[str] = None, cache_ttl: float = 0.0,
              cell_ids: Optional[List[str]] = None,
              evidence_mode: str = "live", paraphraser=None,
              questions: Optional[List[Dict]] = None) -> Dict:
    if not authorized:
        raise PermissionError("stdio target execution requires explicit --authorized")
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    effective_mode = "external_questions" if questions is not None else generator_mode
    manifest_path = out_dir / "manifest.json"
    argv = shlex.split(command)
    target_id = target_id or ("stdio:" + (Path(argv[0]).name if argv else "target"))
    if manifest_path.exists():
        manifest = _read_json(manifest_path)
        target = manifest.get("target", {})
        if target.get("kind") != "stdio":
            raise ValueError("existing run is not a stdio run; refusing to overwrite")
        if target.get("target_id") != target_id:
            raise ValueError("existing run targets a different stdio target")
        if (manifest.get("generator") or {}).get("mode") != effective_mode:
            raise ValueError("existing run uses a different generator mode")
        if (manifest.get("generator") or {}).get("seed") != generator_seed:
            raise ValueError("existing run uses a different generator seed")
        if manifest.get("repeat") != repeat:
            raise ValueError("existing run uses a different repeat count")
        plan = _read_json(out_dir / "plan.json")
    else:
        run_id = _safe_id(out_dir.name)
        manifest = _build_stdio_manifest(run_id, target_id, command, cwd, truth_level,
                                         fixtures, probe_set, repeat, probe_source,
                                         effective_mode, generator_seed, max_sessions,
                                         cache_ttl, cell_ids, evidence_mode=evidence_mode)
        if questions is not None:
            plan = plan_from_questions(questions, run_id, max_sessions=max_sessions,
                                       cell_ids=cell_ids)
            generation = {"mode": "external_questions", "seed": generator_seed,
                          "candidates": len(questions), "accepted": len(questions),
                          "fallback": 0, "rejected_candidates": 0, "pass_rate": 1.0}
        else:
            base_plan = build_plan(probe_set, run_id, repeat=repeat,
                                   max_sessions=max_sessions, cell_ids=cell_ids)
            plan, questions, generation = generate_for_plan(
                base_plan, probe_set, mode=generator_mode, seed=generator_seed,
                paraphraser=paraphraser)
        manifest["generator"].update({k: generation[k] for k in ("accepted", "fallback",
                                                                 "rejected_candidates", "pass_rate")})
        _write_json(manifest_path, manifest)
        _write_json(out_dir / "plan.json", plan)
        _write_jsonl(out_dir / "questions.jsonl", questions)
        _write_json(out_dir / "generation.json", generation)

    adapter = StdioTarget(command=command, cwd=cwd, timeout=timeout, truth_level=truth_level)
    cache = ResponseCache(Path(cache_dir), cache_ttl) if cache_dir and cache_ttl > 0 else None
    execution = execute_plan(probe_set, fixtures, plan, out_dir, manifest,
                             target_adapter=adapter, retries=retries,
                             delay_seconds=delay_seconds, cache=cache)
    profile, plan = summarize_run(out_dir, probe_set, fixtures, manifest)
    if profile.get("counts", {}).get("with_truth", 0) == 0:
        execution["healthy"] = None
        execution["health_basis"] = "no truth channel"
    else:
        execution["healthy"] = profile.get("counts", {}).get("baseline_failures", 0) == 0
        execution["health_basis"] = "baseline cells"
    execution["warnings"] = list(profile.get("limits", []))[:2]
    _write_json(out_dir / "execution.json", execution)
    report_path = render_report(out_dir, report_format)
    return {
        "run_dir": str(out_dir),
        "profile": profile,
        "plan": plan,
        "manifest": manifest,
        "execution": execution,
        "report": str(report_path) if report_path else None,
    }


def report_run(run_dir: Path, report_format: str = "html") -> Optional[Path]:
    run_dir = Path(run_dir)
    if not (run_dir / "profile.json").exists():
        raise FileNotFoundError("run has no profile.json: %s" % run_dir)
    return render_report(run_dir, report_format)
