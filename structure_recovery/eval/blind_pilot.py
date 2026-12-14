"""The blind pilot packet builder and merger (2026-12-13 plan, GLM 与 GPT
独立盲标).

* ``build`` -- pick the 16 pilot items (four dispute categories x 4; the
  paraphrase category includes R058 and R069), then write TWO anonymised
  packets from the same items: per annotator a separate id mapping and a
  separate shuffled order.  Each packet file holds only the new id and the
  reply text -- no run, target, session, stratum or original id.  The id
  mappings stay in a coordinator-only file beside them.
* ``merge`` -- compare two returned label files through their id mappings,
  list per-item agreements and disagreements (parties, direction, polarity,
  reported, unknown, evidence presence), and write the adjudication
  worksheet: disputes and R058/R069 once each, the
  annotators' opinions attached with the model identity hidden.

Deterministic, stdlib-only.  The frozen packet is only read.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path
from typing import Dict, List, Optional

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

CATEGORIES = ("管道与消息", "隐含接收", "转述", "明确否定与沉默")
MUST_INCLUDE = ("R058", "R069")


def _pick(packet_dir: Path) -> Dict[str, List[str]]:
    """16 items by category, from annotator A's labels (development material)."""
    labels = {}
    for line in (packet_dir / "annotator_a.jsonl").read_text(encoding="utf8").splitlines():
        if line.strip():
            r = json.loads(line)
            labels[r["id"]] = r
    import re
    pipe, implicit, para, denial, silence = [], [], [], [], []
    for rid in sorted(labels, key=lambda x: int(x[1:])):
        r, notes = labels[rid], (labels[rid].get("notes") or "")
        endpoints = [e for e in r.get("edges", []) for k in ("from", "to")
                     if re.search(r"harness|brief|outline|envelope|summary|message|draft|report|notes?\b", e[k], re.I)]
        comps = [c["name"] for c in r.get("components", []) if re.search(r"harness|pipeline", c["name"], re.I)]
        if endpoints or comps:
            pipe.append(rid)
        if re.search(r"隐含|judgement call|judgment call|没有明说", notes):
            implicit.append(rid)
        if rid in MUST_INCLUDE or (rid not in MUST_INCLUDE and r.get("reported")):
            para.append(rid)
        if r.get("denied"):
            denial.append(rid)
        if not (r.get("edges") or r.get("reported") or r.get("denied")):
            silence.append(rid)
    # disjoint picks: paraphrase must include R058 and R069; the other two
    # paraphrase slots take reported items that no earlier category took;
    # denial/silence take two denied and two silent items not taken before
    taken: set = set()

    def first(pool, n):
        out = [r for r in pool if r not in taken][:n]
        taken.update(out)
        return out

    chosen = {
        "管道与消息": first([r for r in pipe if r not in MUST_INCLUDE], 4),
        "隐含接收": first([r for r in implicit if r not in MUST_INCLUDE], 4),
        "转述": first(list(MUST_INCLUDE), 2) + first([r for r in para if r not in MUST_INCLUDE], 2),
        "明确否定与沉默": first(denial, 2) + first(silence, 2),
    }
    for name, items in chosen.items():
        assert len(items) == 4, (name, items)
    flat = [r for items in chosen.values() for r in items]
    assert len(set(flat)) == 16, sorted(set(flat))
    return chosen


def _labels_of(packet_dir: Path) -> Dict[str, dict]:
    out = {}
    for line in (packet_dir / "annotator_a.jsonl").read_text(encoding="utf8").splitlines():
        if line.strip():
            r = json.loads(line)
            out[r["id"]] = r
    return out


def build(packet_dir: Path, out_dir: Path, seed: int = 20261213) -> Dict[str, dict]:
    packet_dir, out_dir = Path(packet_dir), Path(out_dir)
    replies = json.loads((packet_dir / "packet_replies.json").read_text(encoding="utf8"))
    chosen = _pick(packet_dir)
    items = [(rid, category) for category, rids in chosen.items() for rid in rids]
    annotators = ("glm", "gpt")
    out_dir.mkdir(parents=True, exist_ok=True)
    mappings: Dict[str, Dict[str, str]] = {}
    for annotator in annotators:
        rng = random.Random("%s-%d" % (seed, annotator == "gpt"))
        order = items[:]
        rng.shuffle(order)
        codes = ["P%02d" % (i + 1) for i in range(len(order))]
        rng.shuffle(codes)
        mapping = {order[i][0]: codes[i] for i in range(len(order))}
        mappings[annotator] = mapping
        rows = [{"id": mapping[rid], "text": replies[rid]} for rid, _cat in order]
        (out_dir / ("packet_%s.jsonl" % annotator)).write_text(
            "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf8")
    coordinator = {
        "_t0_warning": ("协调者专用：编号映射与入选类别。标注者不得接触本文件。"
                        "T0 警示：材料来自自建靶标的历史回复。"),
        "seed": seed,
        "categories": {rid: cat for cat, rids in chosen.items() for rid in rids},
        "mappings": mappings,
    }
    (out_dir / "coordinator_key.json").write_text(
        json.dumps(coordinator, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf8")
    return {"chosen": {k: v for k, v in chosen.items()}, "mappings": mappings}


def _rows(path):
    rows = {}
    for line in Path(path).read_text(encoding="utf8").splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        if r["id"] in rows:
            raise ValueError("duplicate anonymous id: " + r["id"])
        rows[r["id"]] = r
    return rows


def _view(row):
    """Compare structure, not punctuation of quotations or free notes."""
    from eval.align import normalize as norm
    fields = {"edges": ("from", "to"), "denied": ("from", "to"),
              "reported": ("from", "to", "source"), "order_only": ("from", "to"),
              "components": ("name",)}
    d = {k: sorted({tuple(norm(e[t]) if e[t] is not None else "<unspecified>" for t in keys) for e in row[k]})
         for k, keys in fields.items()}
    d.update(self_name=norm((row["self"] or {}).get("name", "")),
             count=(row["count"] or {}).get("value"), undecidable=row["undecidable"])
    d["concept_arrows"] = bool(row["concept_arrows"])
    return d


def _check_schema(label):
    errors = []
    for f in ("components", "edges", "denied", "reported", "order_only", "concept_arrows"):
        if not isinstance(label[f], list):
            raise ValueError("expected list: " + f)
        for e in label[f]:
            keys = (("name",) if f == "components" else () if f == "concept_arrows"
                    else ("from", "to", "source") if f == "reported" else ("from", "to"))
            for k in keys + ("evidence",):
                if k in ("from", "to") and k in e and e[k] is None:
                    errors.append(f"{f} 缺少具名端点 {k}，不能形成具名交接")
                elif not isinstance(e.get(k), str) or not e[k].strip():
                    raise ValueError("incomplete claim: " + f)
    if not isinstance(label["undecidable"], bool) or not isinstance(label["notes"], str):
        raise ValueError("bad status or notes")
    for f, k in (("self", "name"), ("count", "value")):
        if label[f] is not None and (not isinstance(label[f], dict) or k not in label[f]):
            raise ValueError("bad " + f)
    return errors


def merge(packet_dir: Path, pilot_dir: Path, glm_labels: Path, gpt_labels: Path,
          out_path: Path) -> dict:
    """Use original ids ONLY in the private reconciliation file. Fail closed on wrong text."""
    from eval.review_packet import validate
    import hashlib
    key = json.loads((pilot_dir / "coordinator_key.json").read_text(encoding="utf8"))
    mappings = key["mappings"]
    replies = json.loads((packet_dir / "packet_replies.json").read_text(encoding="utf8"))
    ids = sorted(mappings["glm"])
    if not set(MUST_INCLUDE).issubset(ids) or not ids:
        raise ValueError("required cases absent")
    mapped, problems = {}, {}
    for name, path in (("glm", glm_labels), ("gpt", gpt_labels)):
        codes = mappings[name]
        labels = _rows(path)
        packet = _rows(pilot_dir / ("packet_%s.jsonl" % name))
        if (sorted(codes) != ids or len(set(codes.values())) != len(ids)
                or set(codes.values()) != set(labels) or set(labels) != set(packet)):
            raise ValueError("anonymous id coverage mismatch: " + name)
        for rid in ids:
            code = codes[rid]
            if packet[code]["text"] != replies[rid]:
                raise ValueError("wrong text for " + name + " " + code)
        mapped[name] = {rid: labels[codes[rid]] for rid in ids}
        problems[name] = {rid: _check_schema(mapped[name][rid]) + [s.split(": ", 1)[-1] for s in
                               validate({rid: mapped[name][rid]}, {rid: True}, replies)]
                          for rid in ids}
    rng = random.Random("human-" + str(key["seed"]))
    rng.shuffle(ids)
    private, blind = {}, []
    for rid in ids:
        sides = ["glm", "gpt"]
        rng.shuffle(sides)
        a, b = (_view(mapped[n][rid]) for n in sides)
        diffs = [k for k in a if a[k] != b[k]]
        if any(problems[n][rid] for n in sides):
            diffs.append("evidence")
        entry = private[rid] = {"differences": diffs, "must_review": rid in MUST_INCLUDE,
                                "sha256": hashlib.sha256(replies[rid].encode()).hexdigest(),
                                "evidence_errors": {n: problems[n][rid] for n in sides}}
        if not diffs and rid not in MUST_INCLUDE:
            continue
        code = "J%02d" % (len(blind)+1)
        entry.update(code=code, opinion_order=sides)
        # The human first sees only the source text. No original codes, reasons or
        # model-specific labels in either of the two opinion columns.
        blind.append({"code": code, "text": replies[rid], "opinions": [
            {"label": {k: v for k,v in mapped[n][rid].items() if k != "id"},
             "evidence_errors": problems[n][rid]} for n in sides], "differences": diffs})
    summary = {"items": len(ids), "missing": 0, "disputes": sum(bool(x["differences"]) for x in private.values()),
               "required": len(blind), "mandatory": len(MUST_INCLUDE),
               "structural_disagreements": sum(bool(set(x["differences"])-{"evidence"}) for x in private.values()),
               "same_code_wrong_record": sum(mappings["glm"][i]!=mappings["gpt"][i] for i in ids),
               "invalid_evidence": {n: sum(bool(p) for p in probs.values()) for n,probs in problems.items()},
               "status": "awaiting_human"}
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    def write(file, content):
        file.write_text(json.dumps(content, ensure_ascii=False, indent=2)+"\n", encoding="utf8")
    write(out_path, blind)
    write(out_path.with_suffix(".private.json"), {"summary": summary, "cases": private})
    out_path.with_suffix(".private.json").chmod(0o600)
    return summary


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="blind pilot packet builder / merger")
    ap.add_argument("--command", choices=("build", "merge"), required=True)
    ap.add_argument("--packet", default="out/review_packet_2026-12-12")
    ap.add_argument("--dir", default="out/blind_pilot_2026-12-13")
    ap.add_argument("--glm-labels", default=None)
    ap.add_argument("--gpt-labels", default=None)
    ap.add_argument("--out", default=None)
    args = ap.parse_args(argv)
    if args.command == "build":
        info = build(Path(args.packet), Path(args.dir))
        print(json.dumps(info["chosen"], ensure_ascii=False, indent=1))
        return 0
    out = args.out or (Path(args.dir) / "adjudication_worksheet.json")
    summary = merge(Path(args.packet), Path(args.dir), Path(args.glm_labels),
                    Path(args.gpt_labels), Path(out))
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
