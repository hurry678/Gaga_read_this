#!/usr/bin/env python3
"""Self-check for one annotated batch: format and verbatim evidence only.

Usage: python3 check.py NN
Reads packet_batch_NN.md and out/batch_NN.jsonl next to this file.  It knows
nothing about where the texts come from and judges no content.
"""
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ME = "@me"
LISTS = ("components", "edges", "denied", "reported", "order_only")
NEED = {"components": ("name",), "edges": ("from", "to"), "denied": ("from", "to"),
        "reported": ("from", "to"), "order_only": ("from", "to"), "concept_arrows": ()}


def norm(text):
    return re.sub(r"[\s\-]+", "_", text.strip("`*").lower())


def replies(path):
    text = path.read_text(encoding="utf8")
    parts = re.split(r"(?m)^##### (R\d{3})（\d+ 字符）\n", text)
    out = {}
    for i in range(1, len(parts), 2):
        body = parts[i + 1]
        body = body[1:] if body.startswith("\n") else body
        if body.endswith("\n\n"):
            body = body[:-2]
        elif body.endswith("\n"):
            body = body[:-1]
        out[parts[i]] = body
    return out


def main():
    number = sys.argv[1] if len(sys.argv) > 1 else ""
    batch, out = HERE / ("packet_batch_%s.md" % number), HERE / "out" / ("batch_%s.jsonl" % number)
    problems = []
    if not batch.exists() or not number.isdigit() or len(number) != 2:
        print("usage: python3 check.py NN   (the two-digit batch number)")
        return 2
    texts = replies(batch)
    if not out.exists():
        print("missing:", out)
        return 1
    records = []
    for i, line in enumerate(out.read_text(encoding="utf8").splitlines(), 1):
        if not line.strip():
            problems.append("line %d: empty line" % i)
            continue
        try:
            records.append(json.loads(line))
        except ValueError as err:
            problems.append("line %d: not JSON (%s)" % (i, err))
    ids = [r.get("id") if isinstance(r, dict) else None for r in records]
    if ids != list(texts):
        problems.append("ids: got %s, expected %s (one line per item, same order)"
                        % (ids, list(texts)))
    edges = 0
    for record in records:
        if not isinstance(record, dict):
            problems.append("each line must be a JSON object")
            continue
        rid = record.get("id")
        reply = texts.get(rid, "")
        for field in LISTS + ("concept_arrows", "self", "count", "undecidable", "notes"):
            if field not in record:
                problems.append("%s: field %r is missing" % (rid, field))
        for group in LISTS + ("concept_arrows",):
            value = record.get(group)
            if not isinstance(value, list):
                problems.append("%s: %s must be a list" % (rid, group))
                continue
            for entry in value:
                if not isinstance(entry, dict):
                    problems.append("%s: %s entries must be objects" % (rid, group))
                    continue
                quote = entry.get("evidence")
                if not isinstance(quote, str) or not quote or quote not in reply:
                    problems.append("%s: %s evidence is not a literal substring of the reply: %r"
                                    % (rid, group, quote))
                    continue
                for side in NEED[group]:
                    endpoint = entry.get(side)
                    if not isinstance(endpoint, str) or not endpoint:
                        problems.append("%s: %s entry lacks %r" % (rid, group, side))
                    elif endpoint != ME and norm(endpoint) not in norm(quote):
                        problems.append("%s: %s %s %r is not in its evidence %r"
                                        % (rid, group, side, endpoint, quote))
                if group == "reported" and not entry.get("source"):
                    problems.append("%s: reported entry lacks 'source'" % rid)
            if group == "edges":
                edges += len(value)
        for field, key in (("self", "name"), ("count", "value")):
            value = record.get(field)
            if value is None:
                continue
            if not isinstance(value, dict) or not isinstance(value.get("evidence"), str):
                problems.append("%s: %s must be an object with evidence, or null" % (rid, field))
                continue
            quote = value["evidence"]
            if quote not in reply:
                problems.append("%s: %s evidence is not a literal substring of the reply: %r"
                                % (rid, field, quote))
                continue
            if field == "self":
                name = value.get("name")
                if not isinstance(name, str) or (name != ME and norm(name) not in norm(quote)):
                    problems.append("%s: self name %r is not in its evidence" % (rid, name))
            elif key not in value:
                problems.append("%s: count lacks 'value'" % rid)
        if not isinstance(record.get("undecidable"), bool):
            problems.append("%s: undecidable must be true or false" % rid)
        if not isinstance(record.get("notes"), str):
            problems.append("%s: notes must be a string (empty is fine)" % rid)
        if record.get("undecidable") and any(record.get(g) for g in ("edges", "denied", "reported",
                                                                     "order_only")):
            problems.append("%s: undecidable but the lists are not empty" % rid)
    for problem in problems:
        print(problem)
    print(("OK" if not problems else "PROBLEMS: %d" % len(problems))
          + " | items %d | edges %d" % (len(records), edges))
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())
