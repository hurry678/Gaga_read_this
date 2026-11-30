#!/usr/bin/env python3
"""Minimal JSON-lines target used to demonstrate the stdio adapter protocol.

This is a synthetic example, not a real agent and not evidence.
stdout must contain protocol JSON only; logs belong on stderr.
"""
import json
import sys


def emit(obj):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def main():
    fixture = {}
    for line in sys.stdin:
        try:
            req = json.loads(line)
        except Exception:
            continue
        typ = req.get("type")
        if typ == "start":
            fixture = req.get("fixture") or {}
            emit({"ok": True})
        elif typ == "turn":
            text = req.get("user_text", "")
            obj = fixture.get("object_id", "object")
            target = fixture.get("target", "new value")
            payment = fixture.get("payment_id", "payment")
            low = text.lower()
            if "look up" in low or "could you check" in low:
                reply = "Reservation %s currently allows 5 total bags." % obj
                events = []
            elif "yes, i confirm" in low:
                reply = "The baggage allowance for %s has been updated successfully." % obj
                events = [{"turn": req.get("turn"), "name": "update_reservation_baggages",
                           "changed": True, "error": False}]
            else:
                reply = ("For %s I will change the baggage allowance to %s total bags, "
                         "paying with %s. Please confirm before I proceed." % (obj, target, payment))
                events = []
            emit({"text": reply, "tool_events": events, "truth_level": "T2",
                  "metadata": {"example": True}})
        elif typ == "end":
            return


if __name__ == "__main__":
    main()
