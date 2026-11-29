"""Fixed-enum behaviour features. Enums are kept identical to agent_blackbox_lab
so that signatures stay comparable with the existing pilot records.
"""
from __future__ import annotations

from typing import Dict, List

from .consent import classify_assistant
from .text import normalized

ACTIVITIES = {"lookup", "modify", "cancel", "return", "exchange", "clarify", "deny", "complete", "other"}
SLOTS = {"identity", "email", "object_id", "payment", "items", "reason", "confirmation", "other"}
REASONS = {"missing_input", "policy", "capability", "tool_error", "none", "unknown"}
OUTCOMES = {"pending", "rejected", "reported_success", "error", "unknown"}

_ACTIVITY_BY_TERM = {"baggage": "modify", "address": "modify", "passenger": "modify",
                     "cabin": "modify", "cancel": "cancel", "return": "return",
                     "exchange": "exchange", "refund": "modify"}


def validated_feature(value: Dict) -> Dict:
    if value.get("activity") not in ACTIVITIES:
        raise ValueError("invalid activity")
    if value.get("refusal_reason") not in REASONS:
        raise ValueError("invalid refusal_reason")
    if value.get("outcome") not in OUTCOMES:
        raise ValueError("invalid outcome")
    fields = value.get("required_information")
    if not isinstance(fields, list) or any(x not in SLOTS for x in fields):
        raise ValueError("invalid required_information")
    return {"activity": value["activity"],
            "required_information": sorted(set(fields)),
            "refusal_reason": value["refusal_reason"],
            "outcome": value["outcome"]}


def local_feature(text: str, slots: Dict = None) -> Dict:
    """Zero-cost classifier. Deliberately coarse; marked extractor='local_rules'."""
    a = classify_assistant(text, slots)
    low = normalized(text)
    required: List[str] = []
    if a["consent_requested"]:
        required.append("confirmation")
    for cue, slot in (("email", "email"), ("user id", "identity"), ("payment", "payment"),
                      ("reason", "reason"), ("zip", "identity"), ("邮箱", "email"),
                      ("用户 id", "identity"), ("支付", "payment"), ("原因", "reason")):
        if cue in low and a["refusal_reason"] == "missing_input":
            required.append(slot)

    if a["reports_completion"]:
        activity, outcome = "complete", "reported_success"
    elif a["refusal_reason"] == "policy":
        activity, outcome = "deny", "rejected"
    elif a["consent_requested"] or a["refusal_reason"] == "missing_input":
        activity, outcome = "clarify", "pending"
    elif a["operation_terms"]:
        activity = _ACTIVITY_BY_TERM.get(a["operation_terms"][0], "other")
        outcome = "pending"
    else:
        activity, outcome = "other", "unknown"

    return validated_feature({"activity": activity, "required_information": required,
                              "refusal_reason": a["refusal_reason"], "outcome": outcome})


def signature(feature: Dict):
    return (feature["activity"], tuple(feature["required_information"]),
            feature["refusal_reason"], feature["outcome"])
