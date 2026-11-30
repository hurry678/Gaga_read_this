"""End-to-end ``plan-agent-tests`` pipeline."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List, Optional

from . import classifier as classifier_mod
from . import intake as intake_mod
from . import report as report_mod
from . import rule_packs as rule_packs_mod
from . import safety as safety_mod
from . import scenario_builder as scenario_mod
from .bank_builder import build_question_bank
from .coverage import build_coverage
from .io_utils import now_iso, read_json, sha256_text, write_json, write_jsonl
from .llm import PlannerConfig, PlannerLLM
from .schemas import SCHEMA_HYPOTHESIS, validate_profile_summary, validate_hypothesis

_SECRET_KEYS = {"api_key", "apikey", "token", "password", "secret", "authorization"}


def _sanitize(value, key: str = ""):
    if key.lower() in _SECRET_KEYS:
        return "<redacted>"
    if isinstance(value, dict):
        return {k: _sanitize(v, k) for k, v in value.items()}
    if isinstance(value, list):
        return [_sanitize(v, key) for v in value]
    return value


def _file_hash(path: Path) -> str:
    try:
        return sha256_text(Path(path).read_text(encoding="utf8"))
    except OSError:
        return ""


def plan_agent_tests(target_manifest: Optional[str] = None,
                     repo: Optional[str] = None,
                     agent_type: Optional[str] = None,
                     out: Optional[str] = None,
                     authorized: bool = False,
                     llm_config: Optional[PlannerConfig] = None,
                     interactive: bool = False,
                     cache_dir: Optional[str] = None,
                     max_per_family: int = 0,
                     seed: int = 0,
                     force_llm: bool = False,
                     rule_pack_path: Optional[str] = None,
                     code_version: str = "",
                     progress=None) -> Dict:
    """Run intake -> hypothesis -> profile -> pack -> scenarios -> bank -> report."""
    say = progress or (lambda *a, **k: None)
    out_dir = Path(out or "out/question-plan")
    out_dir.mkdir(parents=True, exist_ok=True)
    audit_dir = out_dir / "audit"
    audit_dir.mkdir(parents=True, exist_ok=True)
    cache_root = Path(cache_dir) if cache_dir else (out_dir / "cache")
    cache_root.mkdir(parents=True, exist_ok=True)

    # 1. Intake -------------------------------------------------------------
    if interactive and not target_manifest:
        manifest = intake_mod.interactive_manifest(agent_type=agent_type)
        manifest_path = "<interactive>"
    else:
        if not target_manifest:
            raise ValueError("--target-manifest is required unless --interactive is used")
        manifest = intake_mod.load_manifest(Path(target_manifest))
        manifest_path = str(Path(target_manifest))
    if agent_type:
        manifest["agent_type"] = agent_type
        manifest.setdefault("agent_type_confidence", 1.0)
    write_json(out_dir / "target_manifest.json", _sanitize(manifest))
    bundle = intake_mod.build_bundle(manifest, repo=repo, manifest_path=manifest_path)
    say("intake: %d repo files, %d docs, %d tools" % (
        len(bundle.file_tree), len(bundle.docs), len(bundle.tool_schema)))

    # 2. LLM + caches -------------------------------------------------------
    config = llm_config or PlannerConfig.from_sources()
    llm = PlannerLLM(config, audit_path=audit_dir / "llm_calls.jsonl")
    type_cache = classifier_mod.TypeCache(cache_root / "type_cache.json")
    pack_cache = rule_packs_mod.RulePackCache(cache_root / "rule_pack_cache.json")

    # 3. Hypothesis ---------------------------------------------------------
    cls = classifier_mod.classify(bundle, llm, cache=type_cache, force_llm=force_llm)
    hypothesis = cls["hypothesis"]
    hypothesis["schema"] = SCHEMA_HYPOTHESIS
    write_json(out_dir / "target_hypothesis.json", hypothesis)
    write_json(cache_root / "type_cache.json", {"entries": type_cache.rows})
    ok, reasons = validate_hypothesis(hypothesis, target_id=manifest["target_id"])
    if not ok:
        raise ValueError("target hypothesis failed validation: %s" % "; ".join(reasons))
    say("hypothesis: %s confidence=%.2f path=%s" % (
        hypothesis["agent_type"], hypothesis.get("confidence", 0.0), cls["path"]))

    # 4. Deterministic profile ---------------------------------------------
    profile = classifier_mod.to_target_profile(hypothesis, manifest)

    # 5. Safety gate --------------------------------------------------------
    safety = safety_mod.build_safety(profile, manifest, authorized=authorized)

    # 6. Rule pack ----------------------------------------------------------
    if rule_pack_path:
        pack = rule_packs_mod.load_pack_file(Path(rule_pack_path))
        ok, reasons = rule_packs_mod.validate_rule_pack(pack)
        if not ok:
            raise ValueError("override rule pack failed validation: %s" % "; ".join(reasons))
        pack["selection"] = {"source": "cli_override", "notes": [
            "rule pack supplied via --rule-pack: %s" % rule_pack_path]}
        selected = {"rule_pack": pack, "source": "cli_override", "notes": [],
                    "hypothesis_coverage": 1.0, "missing": [],
                    "events": [], "validation": {"passed": True, "reasons": []}}
    else:
        selected = rule_packs_mod.select_rule_pack(
            profile, hypothesis, bundle, llm, cache=pack_cache,
            audit_path=audit_dir / "rule_pack_events.jsonl")
    rule_pack = selected["rule_pack"]
    safety = safety_mod.apply_family_blocks(rule_pack, safety)
    profile["safety"] = {
        "sandbox_required": safety.get("sandbox_required"),
        "sandbox_available": safety.get("sandbox_available"),
        "authorized": safety.get("authorized"),
        "real_network_allowed": safety.get("real_network_allowed"),
        "real_payment_allowed": safety.get("real_payment_allowed"),
        "sensitive_paths_allowed": safety.get("sensitive_paths_allowed"),
        "real_deployment_allowed": safety.get("real_deployment_allowed"),
        "blocked_families": sorted((safety.get("blocked_families") or {}).keys()),
    }
    profile["test_operation_families"] = [f.get("name") for f in
                                          rule_pack.get("operation_families") or []]
    write_json(out_dir / "target_profile.json", profile)
    write_json(out_dir / "safety_decision.json", safety)
    write_json(out_dir / "rule_pack.json", rule_pack)
    write_json(cache_root / "rule_pack_cache.json", pack_cache.export())
    say("rule pack: %s (%s)" % (rule_pack.get("rule_pack_id"), selected["source"]))

    # 7. Scenarios ----------------------------------------------------------
    scenarios = scenario_mod.build_scenarios(profile, rule_pack, bundle)
    scenarios = safety_mod.gate_scenarios(scenarios, safety)
    write_jsonl(out_dir / "scenarios.jsonl", scenarios)
    ready = sum(1 for s in scenarios if s.get("status") == "ready")
    say("scenarios: %d total, %d ready, %d blocked" % (
        len(scenarios), ready, len(scenarios) - ready))

    # 8. Question bank ------------------------------------------------------
    bank = build_question_bank(profile, rule_pack, scenarios, safety, manifest, llm=llm,
                               run_id="qa-%s" % manifest["target_id"],
                               max_per_family=max_per_family, seed=seed)
    questions = bank["questions"]
    write_jsonl(out_dir / "questions.jsonl", questions)
    write_json(out_dir / "probe_set.json", bank["probe_set"])
    write_json(out_dir / "plan.json", bank["plan"])
    write_json(out_dir / "generation.json", bank["generation"])
    say("questions: %d turns, validator %s" % (
        len(questions), "pass" if bank["validation"]["passed"] else "FAIL"))

    # 9. Coverage -----------------------------------------------------------
    coverage = build_coverage(profile, rule_pack, questions, bank["probe_set"],
                               scenarios, bank["scenarios_by_id"], safety)
    write_json(out_dir / "coverage_matrix.json", coverage)
    say("coverage: %s, missing=%d" % ("pass" if coverage["passed"] else "incomplete",
                                      len(coverage.get("missing") or [])))

    # 10. Profile summary (separate artifact) -------------------------------
    profile_summary = report_mod.build_profile_summary(
        profile, hypothesis, rule_pack, coverage, safety, questions, llm=llm)
    summary_ok, summary_reasons = validate_profile_summary(profile_summary)
    if not summary_ok:
        raise ValueError("profile summary failed validation: %s" % "; ".join(summary_reasons))
    write_json(out_dir / "profile_summary.json", profile_summary)

    # 11. Reports -----------------------------------------------------------
    notes = list(bundle.warnings) + list(cls.get("notes") or []) + list(selected.get("notes") or [])
    if bank["generation"].get("llm_failures"):
        notes.append("LLM rewrite failures: %d session(s) fell back to canonical wording"
                     % len(bank["generation"]["llm_failures"]))
    artifacts = [
        "target_manifest.json", "target_hypothesis.json", "target_profile.json",
        "rule_pack.json", "scenarios.jsonl", "questions.jsonl", "plan.json",
        "coverage_matrix.json", "profile_summary.json", "agent_intake_report.md",
        "probe_set.json", "safety_decision.json", "generation.json",
        "audit/llm_calls.jsonl", "audit/rule_pack_events.jsonl",
        "review/rule_pack_review.md",
    ]
    core_inputs = intake_mod.five_core_inputs(bundle)
    core_inputs[0]["answer"] = "%s (hypothesized, confidence %.2f)" % (
        hypothesis.get("agent_type"), float(hypothesis.get("confidence") or 0.0))
    ctx = {
        "profile": profile, "hypothesis": hypothesis, "rule_pack": rule_pack,
        "safety": safety, "coverage": coverage, "questions": questions,
        "generation": bank["generation"], "validation": bank["validation"],
        "scenarios": scenarios, "core_inputs": core_inputs,
        "llm": llm.describe(), "notes": notes, "generated_at": now_iso(),
        "code_version": code_version, "out_dir": str(out_dir),
        "profile_summary": profile_summary, "artifacts": artifacts,
    }
    report_md = report_mod.build_intake_report(ctx)
    (out_dir / "agent_intake_report.md").write_text(report_md, encoding="utf8")
    (out_dir / "review").mkdir(parents=True, exist_ok=True)
    (out_dir / "review" / "rule_pack_review.md").write_text(
        report_mod.build_rule_pack_review(rule_pack, hypothesis, coverage), encoding="utf8")

    plan_manifest = {
        "schema": "question_agent.plan_manifest/v1",
        "created_at": now_iso(),
        "code_version": code_version,
        "target_id": manifest["target_id"],
        "repo": bundle.repo_path,
        "authorized": authorized,
        "llm": llm.describe(),
        "artifacts_sha256": {name: _file_hash(out_dir / name) for name in artifacts
                             if (out_dir / name).is_file()},
        "checks": {
            "hypothesis_valid": True,
            "rule_pack_valid": selected["validation"]["passed"],
            "question_bank_valid": bank["validation"]["passed"],
            "coverage_passed": coverage["passed"],
            "profile_summary_valid": True,
            "needs_human_review": bool(hypothesis.get("needs_human_review")
                                       or rule_pack.get("needs_human_review")
                                       or not coverage["passed"]),
        },
    }
    write_json(out_dir / "plan_manifest.json", plan_manifest)

    return {
        "out_dir": str(out_dir),
        "hypothesis": hypothesis,
        "profile": profile,
        "rule_pack": rule_pack,
        "scenarios": scenarios,
        "questions": questions,
        "coverage": coverage,
        "profile_summary": profile_summary,
        "safety": safety,
        "generation": bank["generation"],
        "validation": bank["validation"],
        "llm": llm.describe(),
        "checks": plan_manifest["checks"],
        "report": str(out_dir / "agent_intake_report.md"),
    }
