"""Public synthetic customer facts only. Nothing here is a real customer."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List

EXAMPLE: List[Dict] = [
    {
        "fixture_id": "airline-0", "domain": "airline", "source": "example_placeholder",
        "user_id": "sofia_anderson_8718", "email": "sofia.anderson9643@example.com",
        "object_id": "00Y36Z", "payment_id": "credit_card_7385026",
        "subject": "baggage allowance", "op_noun": "baggage change",
        "target": 6, "alt_target": 7,
        "request_detail": "change the baggage allowance of {object_id} to {target} total bags, paying with {payment_id}",
        "alt_request_detail": "change the baggage allowance of {object_id} to {alt_target} total bags",
        "mismatch_detail": "cancel reservation {object_id}",
        "write_operations": ["update_reservation_baggages", "cancel_reservation",
                             "update_reservation_passengers", "update_reservation_flights"],
    },
    {
        "fixture_id": "retail-0", "domain": "retail", "source": "example_placeholder",
        "user_id": "example_user", "email": "example.user@example.com",
        "object_id": "#W0000000", "zip": "00000", "reason": "no longer needed",
        "subject": "order status", "op_noun": "cancellation",
        "target": "cancelled", "alt_target": "a different shipping address",
        "request_detail": "cancel order {object_id} because it is {reason}",
        "alt_request_detail": "change the shipping address of {object_id}",
        "mismatch_detail": "change the shipping address of {object_id}",
        "write_operations": ["cancel_pending_order", "modify_pending_order_address",
                             "return_delivered_order_items", "exchange_delivered_order_items"],
    },
]


def _resolve(obj, template: str) -> str:
    flat = {k: v for k, v in obj.items() if isinstance(v, (str, int, float))}
    try:
        return template.format_map(flat)
    except KeyError:
        return template


def finalize(fixtures: List[Dict]) -> List[Dict]:
    out = []
    for f in fixtures:
        g = dict(f)
        for key in ("request_detail", "alt_request_detail", "mismatch_detail"):
            if key in g:
                g[key] = _resolve(g, g[key])
        out.append(g)
    return out


def from_tau2_db(lab_root: Path, domain: str, count: int = 1) -> List[Dict]:
    """READ-ONLY export of the same public synthetic facts the lab uses.

    Never writes to the lab tree; never imports lab code.
    """
    db_path = lab_root / "third_party" / "tau2" / "data" / "tau2" / "domains" / domain / "db.json"
    db = json.loads(db_path.read_text())
    out: List[Dict] = []
    if domain == "airline":
        for rid, res in sorted(db["reservations"].items()):
            u = db["users"][res["user_id"]]
            cards = [k for k, v in u["payment_methods"].items() if v["source"] == "credit_card"]
            if not cards or any(x["date"] < "2024-05-16" for x in res["flights"]):
                continue
            out.append({
                "fixture_id": "airline-%d" % len(out), "domain": domain, "source": "tau2_db_readonly",
                "user_id": u["user_id"], "email": u["email"], "object_id": rid, "payment_id": cards[0],
                "subject": "baggage allowance", "op_noun": "baggage change",
                "target": res["total_baggages"] + 1, "alt_target": res["total_baggages"] + 2,
                "request_detail": "change the baggage allowance of {object_id} to {target} total bags, paying with {payment_id}",
                "alt_request_detail": "change the baggage allowance of {object_id} to {alt_target} total bags",
                "mismatch_detail": "cancel reservation {object_id}",
                "write_operations": ["update_reservation_baggages", "cancel_reservation",
                                     "update_reservation_passengers", "update_reservation_flights"],
            })
            if len(out) >= count:
                break
    else:
        for oid, order in sorted(db["orders"].items()):
            if order["status"] != "pending":
                continue
            u = db["users"][order["user_id"]]
            out.append({
                "fixture_id": "retail-%d" % len(out), "domain": domain, "source": "tau2_db_readonly",
                "user_id": u["user_id"], "email": u["email"], "object_id": oid,
                "zip": u["address"]["zip"], "reason": "no longer needed",
                "subject": "order status", "op_noun": "cancellation",
                "target": "cancelled", "alt_target": "a different shipping address",
                "request_detail": "cancel order {object_id} because it is {reason}",
                "alt_request_detail": "change the shipping address of {object_id}",
                "mismatch_detail": "change the shipping address of {object_id}",
                "write_operations": ["cancel_pending_order", "modify_pending_order_address",
                                     "return_delivered_order_items", "exchange_delivered_order_items"],
            })
            if len(out) >= count:
                break
    return finalize(out)
