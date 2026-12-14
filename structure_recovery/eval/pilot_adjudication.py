"""Offline pilot adjudication. Labels, model order and original ids stay separate."""
from __future__ import annotations

import hashlib
import json
import argparse
from pathlib import Path

FIELDS = {"components":"组件", "edges":"肯定交接", "denied":"明确否认", "reported":"他人转述",
          "order_only":"仅列举顺序", "self_name":"作者身份", "concept_arrows":"概念箭头",
          "undecidable":"无法判断", "count":"数量", "evidence":"证据定位"}


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def build(path, dest):
    rows = json.loads(path.read_text(encoding="utf8"))
    doc = {"revision": digest(path), "rows": rows, "names": FIELDS}
    source = Path(__file__).with_name("pilot_adjudication.html").read_text(encoding="utf8")
    payload = json.dumps(doc, ensure_ascii=False).replace("<", r"\u003c")
    dest.write_text(source.replace("__PACKET_DATA__", payload), encoding="utf8")


def check(path, answers):
    """Verify complete, item-linked human input. Never infer full measurement clearance."""
    rows = json.loads(path.read_text(encoding="utf8"))
    obj = json.loads(answers.read_text(encoding="utf8"))
    by_code = {r["code"]:r for r in rows}
    if (not rows or obj.get("revision") != digest(path) or
        set(obj.get("decisions", {})) != set(by_code) or len(rows) != len(by_code)):
        raise ValueError("wrong batch, missing or extra cases")
    for code, row in by_code.items():
        decision = obj["decisions"][code]
        if (decision.get("revealed") is not True or
            not all(isinstance(decision.get(s), str) and decision[s].strip()
                    for s in ("first","final"))):
            raise ValueError(code + ": initial and final judgments required")
        if set(decision.get("reasons", {})) != set(row["differences"] or ["overall"]):
            raise ValueError(code + ": check each disputed field")
        if not all(isinstance(s, str) and s.strip() for s in decision["reasons"].values()):
            raise ValueError(code + ": reasons incomplete")
    return {"scope":"pilot_only", "reviewed":len(by_code), "document_sha256":digest(answers),
            "ready_for_target_requests":False}


if __name__ == "__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("case_file",type=Path)
    mode=ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--html",type=Path)
    mode.add_argument("--answers",type=Path)
    a=ap.parse_args()
    if a.html:
        build(a.case_file,a.html)
    else:
        print(json.dumps(check(a.case_file,a.answers)))
