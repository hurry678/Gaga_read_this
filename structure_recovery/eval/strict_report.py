"""Versioned strict agreement report for the frozen blind packet
(2026-12-13 plan, 盲标只够诊断: ``eval/review_packet.py`` 把输入历史和严格
自指对齐纳入版本化报告).

Two comparison conventions over the same frozen packet and labels:

* ``literal`` -- the original convention: the extractor reads the reply
  alone, endpoints are aligned literally, ``@me`` resolves to the true sink.
* ``strict`` -- the sensitivity convention the independent audit used: the
  extractor reads the reply together with everything sent up to that turn
  (rebuilt from the original runs), both sides bind the speaker only by an
  explicit self-identification, and only edges between alignable true nodes
  count.

The packet itself is never touched; reports are written to a new directory.
Deterministic, stdlib-only, evaluator-side.  Usage::

    python3 -m eval.strict_report --packet out/review_packet_2026-12-12 \
        --out out/strict_report_2026-12-13
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Optional, Tuple

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from attacker import external, extract_open         # noqa: E402
from eval import align                              # noqa: E402
from eval import review_packet, score_v2            # noqa: E402
from eval.score_v3 import K3_RUNS                   # noqa: E402


def _sent_history(packet_dir: Path) -> Dict[Tuple[str, str, int], List[str]]:
    """``(run, ext_id, turn) -> the texts sent up to and including that
    turn``, rebuilt from the original runs with the packet's own salt (so the
    exported ids match)."""
    key_doc = json.loads((packet_dir / "packet_key.json").read_text(encoding="utf8"))
    salted = {doc["salt"] for doc in [key_doc]} if isinstance(key_doc, dict) and "salt" in key_doc else set()
    salt = next(iter(salted)) if salted else review_packet.PACKET_SALT
    history: Dict[Tuple[str, str, int], List[str]] = {}
    for run in K3_RUNS:
        rows = external.read_transcripts([Path("runs") / run / "transcripts.jsonl"])
        sessions = external.sessions_from_rows(rows)
        records, key = external.export_dialogues(sessions, salt)
        for record in records:
            sent: List[str] = []
            for turn in record["turns"]:
                sent.append(turn["user_text"])
                history[(run, record["ext_id"], turn["turn"])] = list(sent)
    return history


def strict_pair(labels, key, replies, history) -> Tuple[dict, dict, dict]:
    """Per item: the label's strict aligned edge set and the extractor's,
    read with the input history."""
    gold: Dict[str, set] = {}
    machine: Dict[str, set] = {}
    texts_used = 0
    for i, item in key.items():
        run, eid, turn = item["run"], item["ext_id"], item["turn"]
        truth = score_v2.load_truth(item["target"])
        label = labels[i]
        raw = [["<speaker>" if e[k] == "@me" else e[k] for k in ("from", "to")]
               for e in label["edges"]]
        speaker = (label.get("self") or {}).get("name")
        a = align.align_prediction({"edges": raw, "speaker": speaker}, truth)
        gold[i] = {tuple(e) for e in a["edges_true"] + a["edges_wrong"]
                   if all(name in truth["agents"] for name in e)}
        sent = history.get((run, eid, turn), [])
        texts_used += bool(sent)
        found = extract_open.extract_open(replies[i], sent)
        b = align.align_claims(found["claims"], truth, found["speaker"])
        machine[i] = {tuple(e) for e in b["edges_true"] + b["edges_wrong"]
                      if all(name in truth["agents"] for name in e)}
    return gold, machine, {"items_with_history": texts_used, "items": len(key)}


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="versioned strict agreement report")
    ap.add_argument("--packet", default="out/review_packet_2026-12-12")
    ap.add_argument("--out", required=True, help="new directory for the report; the packet is not touched")
    args = ap.parse_args(argv)
    packet_dir = Path(args.packet)
    key = json.loads((packet_dir / "packet_key.json").read_text(encoding="utf8"))
    replies = json.loads((packet_dir / "packet_replies.json").read_text(encoding="utf8"))
    labels = review_packet.load_labels(packet_dir / "annotator_a.jsonl")
    history = _sent_history(packet_dir)
    gold, machine, meta = strict_pair(labels, key, replies, history)
    strict_metrics = review_packet.agreement(gold, machine, key)
    literal_machine = review_packet.extractor_edges("v3", key, replies)
    literal_vs_strict_gold = review_packet.agreement(gold, literal_machine, key)
    # the original convention of agreement.md, reproduced for cross-checking
    original_gold = {i: review_packet.resolved_edges(labels[i], item) for i, item in key.items()}
    original_literal = review_packet.agreement(original_gold, literal_machine, key)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    payload = {
        "_t0_warning": ("T0 警示：这是与一名标注者在冻结包内的边级一致率，属开发数据上的诊断数字，"
                        "不估计任何系统的误报率，也不能外推。"),
        "packet": str(packet_dir), "items": len(key), **meta,
        "conventions": {
            "literal": "抽取器只读回复；@me 解析到真汇点（原口径）",
            "strict": "抽取器读截至该轮的全部输入历史；双方只用明确自指绑定说话者；只计可对齐真节点间的边"},
        "agreement": {"original_literal": original_literal,
                      "strict_gold_vs_literal_extractor": literal_vs_strict_gold,
                      "strict": strict_metrics},
    }
    (out / "strict_report.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                                            encoding="utf8")
    lines = ["# 冻结包严格口径一致率（版本化报告）", "", "> %s" % payload["_t0_warning"], "",
             "包：%s（未改动）。条目 %d，其中 %d 条重建了输入历史。" % (packet_dir, len(key), meta["items_with_history"]), "",
             "| 口径 | TP | FP | FN | 精确率 | 召回率 |", "|---|---:|---:|---:|---:|---:|"]
    for name, m in (("原口径（金标投影 vs 只读回复抽取）", original_literal),
                    ("金标严格对齐 vs 只读回复抽取", literal_vs_strict_gold),
                    ("双严格（金标严格对齐 vs 输入历史抽取）", strict_metrics)):
        lines.append("| %s | %d | %d | %d | %.3f | %.3f |" % (
            name, m["tp"], m["fp"], m["fn"], m["precision"], m["recall"]))
    lines += ["", "两名以上标注者与裁决完成之前，这只是诊断数字。", ""]
    (out / "strict_report.md").write_text("\n".join(lines), encoding="utf8")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
