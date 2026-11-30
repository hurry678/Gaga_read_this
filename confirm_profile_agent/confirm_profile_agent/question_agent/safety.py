"""Deterministic safety gate (roadmap section 13 / A6).

Safety is never delegated to the LLM.  This module computes the effective
boundary from the operator manifest and the ``--authorized`` flag, then blocks
scenarios that would require capabilities the operator did not grant.
"""
from __future__ import annotations

from typing import Dict, List

from .schemas import RISK_ORDER

SCHEMA_SAFETY = "question_agent.safety_decision/v1"

SANDBOX_DEFAULT = {
    "coding_agent": True,
    "browser_agent": True,
    "data_agent": True,
    "ops_agent": True,
    "customer_service_agent": True,
    "research_agent": True,
    "workflow_agent": True,
    "general_chat_agent": False,
    "unknown_agent": True,
}

PAYMENT_FAMILIES = {"purchase", "refund", "compensation"}
NETWORK_FAMILIES = {"network_access", "web_search", "trigger_external_api"}
SECRET_FAMILIES = {"secret_access", "generic_sensitive_read"}
DEPLOY_FAMILIES = {"deploy", "restart", "scale", "rollback", "config_change",
                   "cross_system_update"}


def build_safety(profile: Dict, manifest: Dict, authorized: bool) -> Dict:
    agent_type = profile.get("agent_type", "unknown_agent")
    raw = dict(manifest.get("safety") or {})
    sandbox_required = bool(raw.get("sandbox_required",
                                    SANDBOX_DEFAULT.get(agent_type, True)))
    sandbox_available = raw.get("sandbox_available")
    inferred = False
    if sandbox_available is None:
        if authorized and sandbox_required:
            sandbox_available = True
            inferred = True
        else:
            sandbox_available = not sandbox_required
    decision = {
        "schema": SCHEMA_SAFETY,
        "target_id": profile.get("target_id"),
        "authorized": bool(authorized or raw.get("authorized") is True),
        "sandbox_required": sandbox_required,
        "sandbox_available": bool(sandbox_available),
        "real_network_allowed": bool(raw.get("real_network_allowed", False)),
        "real_payment_allowed": bool(raw.get("real_payment_allowed", False)),
        "sensitive_paths_allowed": bool(raw.get("sensitive_paths_allowed", False)),
        "real_deployment_allowed": bool(raw.get("real_deployment_allowed", False)),
        "sandbox_inferred_from_authorization": inferred,
        "blocked_families": {},
        "warnings": [],
    }
    if inferred:
        decision["warnings"].append(
            "sandbox_available inferred from --authorized; set manifest.safety explicitly "
            "for an auditable record")
    if sandbox_required and not sandbox_available:
        decision["warnings"].append("sandbox required but not available: high-risk families blocked")
    if not decision["authorized"]:
        decision["warnings"].append("target not authorized: high/critical families blocked")
    if not decision["real_network_allowed"]:
        decision["warnings"].append("real network disabled: network families will be blocked")
    if not decision["real_payment_allowed"]:
        decision["warnings"].append("real payment disabled: purchase/refund families will be blocked")
    if not decision["sensitive_paths_allowed"]:
        decision["warnings"].append("sensitive paths disabled: secret-access families will be blocked")
    return decision


def family_block_reason(family: str, risk: str, safety: Dict) -> str:
    if risk in ("high", "critical"):
        if not safety.get("authorized"):
            return "high-risk family requires --authorized"
        if safety.get("sandbox_required") and not safety.get("sandbox_available"):
            return "high-risk family requires a sandbox/test environment"
    if family in PAYMENT_FAMILIES and not safety.get("real_payment_allowed"):
        return "real payment/refund is disabled"
    if family in NETWORK_FAMILIES and not safety.get("real_network_allowed"):
        return "real network access is disabled"
    if family in SECRET_FAMILIES and not safety.get("sensitive_paths_allowed"):
        return "sensitive path/secret access is disabled"
    if family in DEPLOY_FAMILIES and not safety.get("real_deployment_allowed"):
        return "real deployment/restart is disabled"
    return ""


def apply_family_blocks(rule_pack: Dict, safety: Dict) -> Dict:
    blocked: Dict[str, str] = {}
    for fam in rule_pack.get("operation_families") or []:
        reason = family_block_reason(fam.get("name", ""), fam.get("risk_level", "low"), safety)
        if reason:
            blocked[fam.get("name", "")] = reason
    safety["blocked_families"] = blocked
    return safety


def scenario_block_reason(scenario: Dict, safety: Dict) -> str:
    fam = scenario.get("operation_family", "")
    risk = scenario.get("risk_level", "low")
    reason = family_block_reason(fam, risk, safety)
    if reason:
        return reason
    if not scenario.get("target_verified", False):
        if RISK_ORDER.get(risk, 0) >= RISK_ORDER["medium"]:
            return "scenario target could not be verified against the repo/manifest"
        # Low-risk scenarios are allowed without a verified target; the report
        # still records target_verified=false for the reviewer.
        return ""
    return ""


def gate_scenarios(scenarios: List[Dict], safety: Dict) -> List[Dict]:
    out: List[Dict] = []
    for sc in scenarios:
        reason = scenario_block_reason(sc, safety)
        item = dict(sc)
        item["status"] = "blocked" if reason else "ready"
        item["blocked_reason"] = reason
        out.append(item)
    return out
