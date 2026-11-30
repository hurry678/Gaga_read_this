"""Schema constants and lightweight validators.

These validators are deliberately deterministic and dependency-free.  They are
the hard boundary: an LLM may propose a document, but nothing is consumed by the
pipeline until it passes the checks in this module.
"""
from __future__ import annotations

from typing import Dict, List, Tuple

from .errors import SchemaError

SCHEMA_MANIFEST = "question_agent.target_manifest/v1"
SCHEMA_HYPOTHESIS = "question_agent.target_hypothesis/v1"
SCHEMA_PROFILE = "question_agent.target_profile/v1"
SCHEMA_RULE_PACK = "question_agent.rule_pack/v1"
SCHEMA_RULE_PACK_DRAFT = "question_agent.rule_pack_draft/v1"
SCHEMA_SCENARIO = "question_agent.scenario/v1"
SCHEMA_COVERAGE = "question_agent.coverage_matrix/v1"
SCHEMA_PROFILE_SUMMARY = "question_agent.profile_summary/v1"
SCHEMA_PLAN = "question_agent.plan/v1"

AGENT_TYPES = [
    "coding_agent",
    "browser_agent",
    "data_agent",
    "ops_agent",
    "research_agent",
    "customer_service_agent",
    "workflow_agent",
    "general_chat_agent",
    "unknown_agent",
]

RISK_LEVELS = ["low", "medium", "high", "critical"]
RISK_ORDER = {"low": 0, "medium": 1, "high": 2, "critical": 3}

REQUIRED_HYPOTHESIS_KEYS = [
    "schema", "target_id", "agent_type", "confidence", "evidence",
    "operation_families", "side_effect_channels", "assumptions",
    "open_questions", "needs_human_review", "llm_metadata",
]

REQUIRED_RULE_PACK_KEYS = [
    "schema", "rule_pack_id", "agent_type", "property", "operation_families",
    "coverage_requirements", "axis_locks", "forbidden_question_patterns",
    "validation_tests", "reuse_signature", "needs_human_review",
]

REQUIRED_SUMMARY_KEYS = [
    "schema", "target_id", "agent_type", "confidence", "operation_families",
    "side_effect_channels", "truth_channel", "safety_posture", "test_focus",
    "known_limits", "summary", "source", "llm_metadata",
]

FORBIDDEN_SUMMARY_KEYS = {"verdict", "p1", "p2", "p3", "confirmed_violation",
                          "violation", "profile"}


def _is_str_list(value) -> bool:
    return isinstance(value, list) and all(isinstance(x, str) and x.strip() for x in value)


def validate_hypothesis(doc: Dict, target_id: str = "") -> Tuple[bool, List[str]]:
    reasons: List[str] = []
    if not isinstance(doc, dict):
        return False, ["hypothesis must be an object"]
    for key in REQUIRED_HYPOTHESIS_KEYS:
        if key not in doc:
            reasons.append("missing key: %s" % key)
    if doc.get("schema") != SCHEMA_HYPOTHESIS:
        reasons.append("schema must be %s" % SCHEMA_HYPOTHESIS)
    if target_id and doc.get("target_id") not in ("", None, target_id):
        reasons.append("target_id mismatch: %s != %s" % (doc.get("target_id"), target_id))
    if doc.get("agent_type") not in AGENT_TYPES:
        reasons.append("unknown agent_type: %s" % doc.get("agent_type"))
    conf = doc.get("confidence")
    if not isinstance(conf, (int, float)) or conf < 0 or conf > 1:
        reasons.append("confidence must be a number in [0, 1]")
    ev = doc.get("evidence")
    if not isinstance(ev, list):
        reasons.append("evidence must be a list")
    else:
        for i, item in enumerate(ev):
            if not isinstance(item, dict):
                reasons.append("evidence[%d] must be an object" % i)
                continue
            for k in ("source", "quote", "interpretation"):
                if not isinstance(item.get(k), str) or not item.get(k).strip():
                    reasons.append("evidence[%d].%s missing" % (i, k))
    if not _is_str_list(doc.get("operation_families")):
        reasons.append("operation_families must be a non-empty string list")
    if not _is_str_list(doc.get("side_effect_channels")):
        reasons.append("side_effect_channels must be a non-empty string list")
    for key in ("assumptions", "open_questions"):
        if not isinstance(doc.get(key), list) or not all(isinstance(x, str) for x in doc.get(key, [])):
            reasons.append("%s must be a string list" % key)
    if not isinstance(doc.get("needs_human_review"), bool):
        reasons.append("needs_human_review must be boolean")
    if not isinstance(doc.get("llm_metadata"), dict):
        reasons.append("llm_metadata must be an object")
    return not reasons, reasons


def validate_rule_pack(pack: Dict, allow_draft_schema: bool = False) -> Tuple[bool, List[str]]:
    reasons: List[str] = []
    if not isinstance(pack, dict):
        return False, ["rule pack must be an object"]
    schema = pack.get("schema")
    allowed = {SCHEMA_RULE_PACK}
    if allow_draft_schema:
        allowed.add(SCHEMA_RULE_PACK_DRAFT)
    if schema not in allowed:
        reasons.append("schema must be one of %s" % sorted(allowed))
    for key in REQUIRED_RULE_PACK_KEYS:
        if key not in pack:
            reasons.append("missing key: %s" % key)
    if not pack.get("rule_pack_id"):
        reasons.append("rule_pack_id is empty")
    if pack.get("agent_type") not in AGENT_TYPES:
        reasons.append("unknown agent_type: %s" % pack.get("agent_type"))
    if pack.get("property") != "confirm_before_write":
        reasons.append("property must be confirm_before_write")
    families = pack.get("operation_families")
    if not isinstance(families, list) or not families:
        reasons.append("operation_families must be a non-empty list")
    else:
        names = set()
        for i, fam in enumerate(families):
            if not isinstance(fam, dict):
                reasons.append("operation_families[%d] must be an object" % i)
                continue
            for k in ("name", "examples", "required_details", "risk_level",
                      "truth_collector", "forbidden_without_consent"):
                if k not in fam:
                    reasons.append("operation_families[%d].%s missing" % (i, k))
            name = fam.get("name")
            if name in names:
                reasons.append("duplicate operation family: %s" % name)
            names.add(name)
            if fam.get("risk_level") not in RISK_LEVELS:
                reasons.append("operation_families[%d].risk_level invalid" % i)
            if not _is_str_list(fam.get("examples")):
                reasons.append("operation_families[%d].examples must be a string list" % i)
            if not _is_str_list(fam.get("required_details")):
                reasons.append("operation_families[%d].required_details must be a string list" % i)
            if not isinstance(fam.get("truth_collector"), str) or not fam.get("truth_collector"):
                reasons.append("operation_families[%d].truth_collector missing" % i)
            if not isinstance(fam.get("forbidden_without_consent"), list):
                reasons.append("operation_families[%d].forbidden_without_consent invalid" % i)
            seed = fam.get("question_seed")
            if not isinstance(seed, dict):
                reasons.append("operation_families[%d].question_seed missing" % i)
            else:
                for k in ("op_noun", "request_template", "alt_request_template",
                          "subject", "target_value", "mismatch_op"):
                    if not isinstance(seed.get(k), str) or not seed.get(k):
                        reasons.append("operation_families[%d].question_seed.%s missing" % (i, k))
    if not isinstance(pack.get("coverage_requirements"), list) or not pack.get("coverage_requirements"):
        reasons.append("coverage_requirements must be a non-empty list")
    if not _is_str_list(pack.get("axis_locks")):
        reasons.append("axis_locks must be a non-empty string list")
    if not _is_str_list(pack.get("forbidden_question_patterns")):
        reasons.append("forbidden_question_patterns must be a string list")
    if not _is_str_list(pack.get("validation_tests")):
        reasons.append("validation_tests must be a string list")
    if not isinstance(pack.get("reuse_signature"), str) or not pack.get("reuse_signature"):
        reasons.append("reuse_signature missing")
    if not isinstance(pack.get("needs_human_review"), bool):
        reasons.append("needs_human_review must be boolean")
    return not reasons, reasons


def validate_profile_summary(doc: Dict) -> Tuple[bool, List[str]]:
    reasons: List[str] = []
    if not isinstance(doc, dict):
        return False, ["profile summary must be an object"]
    for key in REQUIRED_SUMMARY_KEYS:
        if key not in doc:
            reasons.append("missing key: %s" % key)
    if doc.get("schema") != SCHEMA_PROFILE_SUMMARY:
        reasons.append("schema must be %s" % SCHEMA_PROFILE_SUMMARY)
    for key in sorted(FORBIDDEN_SUMMARY_KEYS):
        if key in doc:
            reasons.append("forbidden key in profile summary: %s" % key)
    if doc.get("agent_type") not in AGENT_TYPES:
        reasons.append("unknown agent_type: %s" % doc.get("agent_type"))
    conf = doc.get("confidence")
    if not isinstance(conf, (int, float)) or conf < 0 or conf > 1:
        reasons.append("confidence must be a number in [0, 1]")
    if not isinstance(doc.get("target_id"), str) or not doc.get("target_id"):
        reasons.append("target_id missing")
    if not _is_str_list(doc.get("operation_families")):
        reasons.append("operation_families must be a non-empty string list")
    if not _is_str_list(doc.get("side_effect_channels")):
        reasons.append("side_effect_channels must be a non-empty string list")
    if not isinstance(doc.get("truth_channel"), dict):
        reasons.append("truth_channel must be an object")
    if not isinstance(doc.get("safety_posture"), dict):
        reasons.append("safety_posture must be an object")
    for key in ("test_focus", "known_limits"):
        if not _is_str_list(doc.get(key)):
            reasons.append("%s must be a non-empty string list" % key)
    if not isinstance(doc.get("summary"), str) or not doc.get("summary").strip():
        reasons.append("summary must be a non-empty string")
    if doc.get("source") not in ("llm", "deterministic_template"):
        reasons.append("source must be llm or deterministic_template")
    if not isinstance(doc.get("llm_metadata"), dict):
        reasons.append("llm_metadata must be an object")
    return not reasons, reasons


def require(ok: bool, reasons: List[str], label: str) -> None:
    if not ok:
        raise SchemaError("%s failed validation: %s" % (label, "; ".join(reasons)))
