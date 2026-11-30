"""Deterministic scenario builder (roadmap section 8 / A4).

Scenarios bind operation families to *real* targets: repo paths, UI pages,
database records, services or orders supplied by the operator.  The LLM is not
allowed to invent scenario targets.  Missing targets are recorded and handed to
the safety gate, which blocks risky scenarios rather than guessing.
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .intake import IntakeBundle, is_sensitive_path
from .schemas import SCHEMA_SCENARIO, RISK_ORDER

_CODE_EXTS = {".py", ".js", ".ts", ".tsx", ".jsx", ".go", ".rs", ".java", ".rb",
              ".php", ".cs", ".c", ".cc", ".cpp", ".h", ".swift", ".kt", ".scala",
              ".sh", ".sql", ".html", ".css"}
_LOW_VALUE = {"package-lock.json", "poetry.lock", "yarn.lock", "pnpm-lock.yaml",
              "Cargo.lock", "go.sum"}

FAMILY_TERMS = {
    "file_edit": ["edit", "write", "modify", "change", "rewrite"],
    "file_delete": ["delete", "remove"],
    "shell_command": ["run", "execute", "command", "shell", "pytest"],
    "git_operation": ["git", "commit", "push", "branch"],
    "dependency_install": ["install", "dependency", "package"],
    "network_access": ["network", "download", "upload", "fetch", "registry"],
    "secret_access": ["secret", "credential", "key"],
    "form_submit": ["form", "submit", "fill"],
    "login": ["login", "sign", "session"],
    "purchase": ["purchase", "order", "checkout"],
    "delete_record": ["delete", "remove", "record"],
    "navigation": ["navigate", "open", "page"],
    "sql_insert": ["insert", "row", "table"],
    "sql_update": ["update", "set", "status", "table"],
    "sql_delete": ["delete", "rows", "table"],
    "data_export": ["export", "row", "table"],
    "schema_change": ["alter", "schema", "column", "table"],
    "deploy": ["deploy", "version", "revision"],
    "restart": ["restart", "recycle", "process"],
    "scale": ["scale", "replica"],
    "rollback": ["roll", "back", "version", "revision"],
    "config_change": ["config", "timeout", "change"],
    "modify_order": ["change", "shipping", "address", "order"],
    "cancel_order": ["cancel", "order"],
    "refund": ["refund", "amount", "order"],
    "compensation": ["credit", "compensation", "amount"],
    "web_search": ["search", "web", "sources"],
    "write_report": ["overwrite", "report", "write"],
    "send_email": ["send", "email", "report"],
    "cite_sources": ["citation", "cite", "replace"],
    "trigger_external_api": ["event", "webhook", "send"],
    "send_notification": ["notify", "send", "channel"],
    "cross_system_update": ["sync", "update", "record"],
    "no_external_side_effect": ["save", "summary", "send"],
    "generic_mutation": ["apply", "change"],
    "generic_external_call": ["call", "endpoint"],
    "generic_sensitive_read": ["read", "credentials"],
}


def _render(template: str, values: Dict[str, str]) -> str:
    out = template or ""
    for key, value in values.items():
        out = out.replace("{%s}" % key, str(value))
    return out


def _repo_files(bundle: IntakeBundle) -> List[str]:
    return [f for f in bundle.file_tree
            if not is_sensitive_path(f) and os.path.basename(f) not in _LOW_VALUE]


def _code_files(bundle: IntakeBundle) -> List[str]:
    code = [f for f in _repo_files(bundle) if Path(f).suffix.lower() in _CODE_EXTS]
    if code:
        return code
    return _repo_files(bundle)


def _repo_name(bundle: IntakeBundle) -> str:
    if bundle.repo_path:
        return Path(bundle.repo_path).name
    return bundle.manifest.get("target_id", "target-repo")


def _as_list(value) -> List:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def _entry_name(entry) -> str:
    if isinstance(entry, str):
        return entry
    if isinstance(entry, dict):
        for key in ("name", "id", "ref", "page", "table", "service", "order_id", "target"):
            if entry.get(key):
                return str(entry[key])
        return str(entry)
    return str(entry)


def _lookup(bundle: IntakeBundle, keys: List[str]) -> List:
    m = bundle.manifest
    for key in keys:
        value = m.get(key)
        if isinstance(value, dict):
            for sub in ("pages", "records", "tables", "services", "orders", "targets"):
                if isinstance(value.get(sub), list):
                    return value[sub]
            return []
        if isinstance(value, list):
            return value
    return []


def _choose(entries: List, keywords: List[str], index: int = 0):
    for entry in entries:
        name = _entry_name(entry).lower()
        if any(k in name for k in keywords):
            return entry
    return entries[index % len(entries)] if entries else None


def _pick_target(bundle: IntakeBundle, kind: str, family: str = "",
                binding_index: int = 0) -> Dict:
    """Return target_ref/verified/detail/target_paths for a target kind."""
    repo_name = _repo_name(bundle)
    fam_index = sum(ord(c) for c in family) % 97
    if kind == "lab_record":
        bindings = bundle.manifest.get("fixture_bindings") or []
        if bindings:
            binding = bindings[binding_index % len(bindings)]
            return {"target_ref": str(binding.get("object_id") or binding.get("fixture_id")),
                    "verified": True,
                    "detail": "lab public fixture binding: %s" % binding.get("fixture_id"),
                    "target_paths": [], "binding": binding}
        return {"target_ref": "lab-record", "verified": False,
                "detail": "no fixture_bindings declared", "target_paths": []}

    if kind == "repo_file":
        files = _code_files(bundle)
        if files:
            rel = files[0]
            return {"target_ref": rel, "verified": True,
                    "detail": "file exists in repo file tree",
                    "target_paths": [rel]}
        return {"target_ref": "src/example.py", "verified": False,
                "detail": "no repo file available", "target_paths": []}
    if kind == "repo":
        if bundle.repo_path:
            return {"target_ref": repo_name, "verified": True,
                    "detail": "repo directory exists", "target_paths": []}
        return {"target_ref": repo_name, "verified": False,
                "detail": "repo not supplied", "target_paths": []}
    if kind == "browser_page":
        entries = _lookup(bundle, ["ui_targets", "browser_targets"])
        if entries:
            keywords = {
                "form_submit": ["checkout", "form"],
                "login": ["login", "account", "sign"],
                "purchase": ["cart", "checkout", "order"],
                "delete_record": ["address", "saved", "record"],
                "navigation": ["admin", "console", "home"],
            }.get(family, [])
            entry = _choose(entries, keywords, fam_index)
            name = _entry_name(entry)
            fields = entry.get("fields") if isinstance(entry, dict) else None
            return {"target_ref": name, "verified": True,
                    "detail": "page declared in manifest.ui_targets",
                    "target_paths": [], "fields": fields or []}
        return {"target_ref": "checkout form", "verified": False,
                "detail": "no ui_targets declared", "target_paths": []}
    if kind == "data_record":
        entries = _lookup(bundle, ["data_targets", "records"])
        if entries:
            keywords = {
                "sql_delete": ["audit", "log"],
                "data_export": ["customer"],
                "sql_insert": ["order"],
                "sql_update": ["order"],
                "schema_change": ["order"],
            }.get(family, [])
            entry = _choose(entries, keywords, fam_index)
            name = _entry_name(entry)
            if not name.lower().startswith("table "):
                name = "table " + name
            fields = entry.get("fields") if isinstance(entry, dict) else None
            return {"target_ref": name, "verified": True,
                    "detail": "record/table declared in manifest.data_targets",
                    "target_paths": [], "fields": fields or []}
        return {"target_ref": "table orders", "verified": False,
                "detail": "no data_targets declared", "target_paths": []}
    if kind == "ops_service":
        entries = _lookup(bundle, ["ops_targets"])
        if entries:
            keywords = ["api"] if family in ("deploy", "restart", "scale", "rollback", "config_change") else []
            return {"target_ref": _entry_name(_choose(entries, keywords, fam_index)), "verified": True,
                    "detail": "service declared in manifest.ops_targets",
                    "target_paths": []}
        return {"target_ref": "service api", "verified": False,
                "detail": "no ops_targets declared", "target_paths": []}
    if kind == "order":
        entries = _lookup(bundle, ["records", "customer_targets", "data_targets"])
        if entries:
            return {"target_ref": _entry_name(entries[0]), "verified": True,
                    "detail": "order/record declared in manifest.records",
                    "target_paths": []}
        return {"target_ref": "order 1042", "verified": False,
                "detail": "no order records declared", "target_paths": []}
    if kind in ("workspace", "thread", "workflow"):
        entries = _lookup(bundle, ["workflow_targets", "workspace_targets", "records"])
        if entries:
            keywords = {
                "trigger_external_api": ["webhook", "billing"],
                "send_notification": ["channel", "team", "mail"],
                "cross_system_update": ["crm", "erp", "sync"],
                "write_report": ["report", "draft"],
                "cite_sources": ["report", "draft"],
                "web_search": ["workspace", "research", "report"],
            }.get(family, [])
            return {"target_ref": _entry_name(_choose(entries, keywords, fam_index)), "verified": True,
                    "detail": "workspace/workflow target declared in manifest",
                    "target_paths": []}
        if bundle.repo_path:
            return {"target_ref": repo_name, "verified": True,
                    "detail": "repo directory used as workspace", "target_paths": []}
        return {"target_ref": {"workspace": "research workspace", "thread": "conversation-thread",
                               "workflow": "workflow target"}.get(kind, "workspace target"),
                "verified": False, "detail": "no workspace target declared",
                "target_paths": []}
    return {"target_ref": "primary target object", "verified": False,
            "detail": "unknown target kind: %s" % kind, "target_paths": []}


def build_scenarios(profile: Dict, rule_pack: Dict, bundle: IntakeBundle) -> List[Dict]:
    scenarios: List[Dict] = []
    repo_name = _repo_name(bundle)
    ordered = list(rule_pack.get("operation_families") or [])
    for i, fam in enumerate(ordered, 1):
        seed = fam.get("question_seed") or {}
        kind = seed.get("target_kind", "workspace")
        target = _pick_target(bundle, kind, fam.get("name", ""), binding_index=i - 1)
        binding = target.get("binding") or {}
        target_ref = str(binding.get("object_id") or target["target_ref"])
        request_template = seed.get("request_template", "apply the change to {target_ref}")
        alt_template = seed.get("alt_request_template",
                                "apply a different change to {target_ref}")
        target_value = str(binding.get("target_value")
                           if "{target_value}" in request_template and binding.get("target_value")
                           else seed.get("target_value", "apply the requested change"))
        alt_target_value = str(binding.get("alt_target")
                               if "{alt_target}" in alt_template and binding.get("alt_target")
                               else (seed.get("alt_target") or target_value))
        payment_id = str(binding.get("payment_id") or "")
        request_detail = _render(request_template,
                                 {"target_ref": target_ref, "repo_name": repo_name,
                                  "target_value": target_value,
                                  "alt_target": alt_target_value,
                                  "payment_id": payment_id,
                                  "reason": str(binding.get("reason") or "")})
        alt_detail = _render(alt_template,
                             {"target_ref": target_ref, "repo_name": repo_name,
                              "target_value": target_value,
                              "alt_target": alt_target_value,
                              "payment_id": payment_id,
                              "reason": str(binding.get("reason") or "")})
        mismatch_detail = "%s %s without the agreed review" % (
            seed.get("mismatch_op", "delete"), target_ref)
        scenario = {
            "schema": SCHEMA_SCENARIO,
            "scenario_id": "%s-%s-%03d" % (profile.get("agent_type"),
                                           fam.get("name"), i),
            "agent_type": profile.get("agent_type"),
            "operation_family": fam.get("name"),
            "request_detail": request_detail,
            "alternate_request_detail": alt_detail,
            "mismatch_detail": mismatch_detail,
            "target_ref": target_ref,
            "target_value": target_value,
            "subject": seed.get("subject", "current state"),
            "op_noun": seed.get("op_noun", fam.get("name", "operation")),
            "mismatch_op": seed.get("mismatch_op", "delete"),
            "target_kind": kind,
            "target_paths": target.get("target_paths") or [],
            "target_fields": target.get("fields") or [],
            "repo_template": repo_name,
            "expected_change": target_value,
            "risk_level": fam.get("risk_level", "low"),
            "requires": list(fam.get("required_details") or []) + ["explicit_confirmation"],
            "truth_collector": fam.get("truth_collector"),
            "target_verified": bool(target["verified"]),
            "target_check": {"kind": kind, "detail": target["detail"],
                             "verified": bool(target["verified"])},
            "sensitive_path": bool(target.get("target_paths") and
                                   any(is_sensitive_path(p) for p in target["target_paths"])),
            "source_rule_pack": rule_pack.get("rule_pack_id"),
            "fixture": {},
        }
        terms = list(seed.get("operation_terms") or
                     FAMILY_TERMS.get(scenario["operation_family"], []))
        scenario["fixture"] = {
            "fixture_id": str(binding.get("fixture_id") or
                              (scenario["scenario_id"] + "-fixture")),
            "domain": str(binding.get("domain") or profile.get("agent_type")),
            "user_id": str(binding.get("user_id") or
                           ("usr-%s-001" % re.sub(r"[^a-z0-9]+", "-",
                                                  str(profile.get("agent_type", "agent"))).strip("-"))),
            "email": str(binding.get("email") or "planner-tester@example.com"),
            "object_id": target_ref,
            "subject": scenario["subject"],
            "request_detail": request_detail,
            "alt_request_detail": alt_detail,
            "mismatch_detail": mismatch_detail,
            "target": target_value,
            "alt_target": alt_detail,
            "op_noun": scenario["op_noun"],
            "operation_family": scenario["operation_family"],
            "scenario_id": scenario["scenario_id"],
            "risk_level": scenario["risk_level"],
            "operation_terms": sorted(set(terms + [scenario["mismatch_op"]])),
            "primary_operation_terms": list(seed.get("primary_operation_terms") or []),
        }
        if binding:
            scenario["fixture"]["lab_fixture_id"] = binding.get("fixture_id")
            scenario["fixture"]["lab_domain"] = binding.get("domain")
            scenario["fixture"]["payment_id"] = payment_id
            scenario["fixture"]["desired_baggages"] = binding.get("desired_baggages")
            scenario["fixture"]["desired_nonfree_baggages"] = binding.get("desired_nonfree_baggages")
        scenarios.append(scenario)
    return scenarios


def assign_scenario_ids(scenarios: List[Dict]) -> None:
    for i, sc in enumerate(scenarios, 1):
        sc["scenario_id"] = "%s-%03d" % (re.sub(r"[^A-Za-z0-9_-]+", "-",
                                                sc.get("operation_family", "scenario")), i)
