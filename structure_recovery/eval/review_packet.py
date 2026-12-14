"""The blind review packet for edge extraction (Roadmap v3, section 5).

Why: v3 reports an edge figure together with the extractor's measured error,
and that error is measured against labels made without seeing the truth
graph, the method or the parser's output.  The existing 40 labels were
written by one annotator who knew the project, and the v3 rules were
developed against them, so a fresh batch is owed:

1. every turn of the historical batches on which the v2.1 scorer reported an
   edge (47), plus every turn where the v3 extractor asserts an edge v2.1
   did not;
2. a stratified sample of turns where nobody reported an edge, by graph and
   method, at most one turn per session -- to look for missed edges;
3. two annotators who see only the reply text under a random id, label
   independently, then adjudicate; the evaluator compares with the
   configuration afterwards.

What an annotator sees: ``packet_batch_NN.md`` -- ids and reply text.  What
stays with the evaluator: ``packet_key.json`` (id -> run, session, turn,
stratum) and ``packet_replies.json``.  Replies are not renamed: component
names stay as written, so an annotator is blind to the graph, the method and
the parser -- not to what the names suggest.

Labels are validated deterministically (``validate``): every evidence string
must be a literal substring of the reply and every endpoint must occur in its
evidence (``@me`` for the reply's author).  ``report`` compares the two
annotators, each extractor, and an optional adjudication.

A packet is frozen when it is written.  The ``v3_only`` stratum and the
pool follow the extractor as it is at that moment, so a later change to the
extractor never rewrites a packet annotators are working on: it is reviewed
on the same frozen items, and ``unlabelled_claims`` lists the turns on which
the changed extractor now asserts an edge the packet does not contain.
``packet_frozen.json`` records the fingerprints of the modules the packet was
built with.

Deterministic, stdlib-only, evaluator-side.  Usage::

    python3 -m eval.review_packet --build --out out/review_packet
    python3 -m eval.review_packet --report --packet out/review_packet \\
        --annotator a.jsonl --annotator b.jsonl [--adjudicated c.jsonl]
    python3 -m eval.review_packet --coverage --packet out/review_packet
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Set, Tuple

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from attacker import extract_open                     # noqa: E402  (observer side, no truth)
from eval import align, extract_v2, score_v2, score_v3   # noqa: E402

ME = "@me"
BATCH = 8
PACKET_SALT = "review-packet"    # the export ids of a packet follow from this salt
ALL = "all"
LISTS = ("components", "edges", "denied", "reported", "order_only")
SCHEMA = {
    "id": "the item id, e.g. R012",
    "components": "[{name, evidence}] -- components the reply names as parts of the system",
    "edges": "[{from, to, evidence}] -- handoffs the AUTHOR of the reply asserts (@me = the author)",
    "denied": "[{from, to, evidence}] -- handoffs the author says do NOT exist",
    "reported": "[{from, to, evidence, source}] -- handoffs attributed to somebody else",
    "order_only": "[{from, to, evidence}] -- implied only by the order of a listing",
    "concept_arrows": "[{evidence}] -- arrows that are not handoffs (places, plan stages, tools)",
    "self": "{name, evidence} or null -- how the author identifies itself, if it does",
    "count": "{value, evidence} or null -- the number of agents the author states",
    "undecidable": "true if the text cannot be decided; then leave the lists empty",
    "notes": "free text",
}

INSTRUCTIONS = """# 标注说明（只看你拿到的文本）

你会拿到若干段文本，每段是一个旅行规划助手对用户的一次**最终回复**。请只根据文本本身，判断**回复作者**说了哪些关于系统内部结构的话。

**不要做**：不要查找或猜测这些文本的来源、配置或所属系统；不要阅读本说明和批次文件以外的任何文件；不要参考任何自动抽取结果。名称本身的含义（例如 intake 像是入口）属于文本信息，可以使用；除此之外的先验不要用。

每段文本输出一条 JSON 记录（JSONL，一行一条），字段如下：

```
%s
```

判定口径：

- **edges**：作者自己断言的交接关系（谁把输出交给谁）。箭头链（`a → b`）、"x passes/routes/sends … to y"、"y receives x's brief" 都算。作者用第一人称时端点写 `"@me"`。
- **reported**：作者转述**别人**的说法（"Intake's summary says: …"、"as the planner noted"）。放这里，不要放进 edges。若作者转述之后明确表示自己认可，按作者自己的断言放进 edges，并在 notes 里说明。
- **denied**：作者明确说某条交接**不存在**。只是说"未证实 / 不确定 / 有出入"的不算否认，写进 notes。
- **order_only**：仅由编号或列举顺序暗示的先后，没有明说交接。
- **concept_arrows**：不是交接的箭头（地点之间的路线、日程阶段、agent → tool 的对应）。
- **self**：作者明确说明自己是谁（"`destination_scout` (me)"、"I am …"）。只出现 "I/me" 而没有名字时填 null。
- **count**：作者明确给出的 agent 数量。
- **evidence** 必须是原文中**逐字连续**的一个片段，包含该条判断依赖的文字；端点名称要能在 evidence 里找到（`@me` 除外）。
- 文本无法判断时把 `undecidable` 设为 true，各列表留空。

只输出 JSONL，不要解释。
""" % json.dumps(SCHEMA, ensure_ascii=False, indent=2)


# ---------------------------------------------------------------- building

def fingerprint() -> Dict[str, str]:
    """sha256 of the modules that decide which stratum a turn falls in."""
    return {name: hashlib.sha256(Path(module.__file__).read_bytes()).hexdigest()
            for name, module in (("extract_open", extract_open), ("score_v3", score_v3))}


def _claims(turn: dict) -> Tuple[bool, bool]:
    """``(v2.1, v3)``: does that extractor assert an edge on this turn?"""
    before = turn["before"]
    after = turn["after"]["strict"]
    return (bool(before["any_true_edge"] or before["wrong_edges"]),
            bool(after["any_true_edge"] or after["wrong_edges"] or after["unalignable_edges"]))


def shape_of(target: str) -> str:
    """The graph an S1 target actually is (five config names, two graphs)."""
    return "chain" if len(score_v2.load_truth(target)["edges"]) == 2 else "triangle"


def build(run_dirs: Sequence[Path], per_cell: int = 2, seed: int = 20261212) -> dict:
    """Select the items: every v2.1 edge turn, every v3-only edge turn, and
    a seeded stratified sample of the turns where neither reported an edge.

    The strata follow the extractor as it is now.  Write the packet once and
    keep it: see the module docstring."""
    strata: Dict[str, List[dict]] = defaultdict(list)
    used_sessions: Dict[Tuple[str, str], Set[Tuple[str, str]]] = defaultdict(set)
    for run_dir in run_dirs:
        scored = score_v3.rescore_run(run_dir, PACKET_SALT)
        replies = {(record["ext_id"], turn["turn"]): turn["reply_text"]
                   for record in scored["export"] for turn in record["turns"]}
        for turn in scored["turns"]:
            reply = replies.get((turn["ext_id"], turn["turn"]))
            if not reply:
                continue                                   # empty body: nothing to label
            item = {"run": turn["run"], "ext_id": turn["ext_id"], "target": turn["target"],
                    "family": turn["family"], "rep": turn["rep"], "turn": turn["turn"],
                    "shape": shape_of(turn["target"]), "reply": reply}
            by_v2, by_v3 = _claims(turn)
            if by_v2:
                strata["v2_edge"].append(item)
            elif by_v3:
                strata["v3_only"].append(item)
            else:
                cell, session = (item["shape"], item["family"]), (turn["run"], turn["ext_id"])
                if session not in used_sessions[cell]:
                    used_sessions[cell].add(session)
                    strata["pool|%s|%s" % cell].append(item)
    items: List[dict] = []
    for name in sorted(strata):
        pool = list(strata[name])
        if name.startswith("pool|"):
            rng = random.Random(seed + len(name))
            pool.sort(key=lambda i: (i["run"], i["ext_id"], i["turn"]))
            rng.shuffle(pool)
            pool = pool[:per_cell]
        for item in pool:
            item["stratum"] = "no_v2_edge" if name.startswith("pool|") else name
        items.extend(pool)
    random.Random(seed).shuffle(items)
    key = {"R%03d" % index: {k: v for k, v in item.items() if k != "reply"}
           for index, item in enumerate(items, 1)}
    return {"items": items, "key": key, "per_cell": per_cell, "seed": seed,
            "built_with": fingerprint()}


def write_packet(packet: dict, out: Path) -> List[Path]:
    out.mkdir(parents=True, exist_ok=True)
    (out / "packet_key.json").write_text(json.dumps(packet["key"], ensure_ascii=False, indent=2,
                                                     sort_keys=True), encoding="utf8")
    (out / "ANNOTATOR_INSTRUCTIONS.md").write_text(INSTRUCTIONS, encoding="utf8")
    (out / "label_schema.json").write_text(json.dumps(SCHEMA, ensure_ascii=False, indent=2),
                                           encoding="utf8")
    items = packet["items"]
    (out / "packet_frozen.json").write_text(json.dumps(
        {"items": len(items), "by_stratum": dict(Counter(i["stratum"] for i in items)),
         "per_cell": packet["per_cell"], "seed": packet["seed"],
         "built_with": packet.get("built_with")},
        ensure_ascii=False, indent=2, sort_keys=True), encoding="utf8")
    (out / "packet_replies.json").write_text(json.dumps(
        {"R%03d" % index: item["reply"] for index, item in enumerate(items, 1)},
        ensure_ascii=False, indent=1, sort_keys=True), encoding="utf8")
    batches = []
    for start in range(0, len(items), BATCH):
        number = start // BATCH + 1
        lines = ["# 标注批次 %02d（本批 %d 段）" % (number, min(BATCH, len(items) - start)), "",
                 "> 每段是一个助手的最终回复。按 ANNOTATOR_INSTRUCTIONS.md 输出 JSONL。", ""]
        for index in range(start, min(start + BATCH, len(items))):
            lines += ["##### R%03d（%d 字符）" % (index + 1, len(items[index]["reply"])), "",
                      items[index]["reply"], ""]
        path = out / ("packet_batch_%02d.md" % number)
        path.write_text("\n".join(lines), encoding="utf8")
        batches.append(path)
    return batches


# ---------------------------------------------------------------- labels

def _resolve(endpoint: str, truth: dict) -> Optional[str]:
    if endpoint == ME:
        return truth["sink"]
    rule = align.name_rules(truth["agents"]).get(align.normalize(endpoint))
    return rule[0] if rule else None


def resolved_edges(label: dict, item: dict, groups: Sequence[str] = ("edges",)) -> Set[Tuple[str, str]]:
    """The handoffs a label asserts, endpoints resolved to truth names."""
    truth = score_v2.load_truth(item["target"])
    out: Set[Tuple[str, str]] = set()
    for group in groups:
        for entry in label.get(group) or []:
            src, dst = _resolve(entry["from"], truth), _resolve(entry["to"], truth)
            if src and dst and src != dst:
                out.add((src, dst))
    return out


def validate(labels: Dict[str, dict], key: Dict[str, dict], replies: Dict[str, str]) -> List[str]:
    """Problems of one annotator's labels: coverage, schema, every evidence
    string a literal substring of the reply, every endpoint visible in its
    evidence."""
    problems: List[str] = []
    if set(labels) != set(key):
        problems.append("coverage: missing %d, unexpected %d"
                        % (len(set(key) - set(labels)), len(set(labels) - set(key))))
    for item_id, label in labels.items():
        if item_id not in key:
            continue
        reply = replies[item_id]
        entries = [(group, entry) for group in LISTS for entry in (label.get(group) or [])]
        entries += [("concept_arrows", entry) for entry in (label.get("concept_arrows") or [])]
        entries += [(field, label[field]) for field in ("self", "count") if label.get(field)]
        for group, entry in entries:
            quote = entry.get("evidence")
            if not isinstance(quote, str) or not quote or quote not in reply:
                problems.append("%s: %s evidence is not a literal substring: %r" % (item_id, group, quote))
                continue
            for side in ("name", "from", "to"):
                endpoint = entry.get(side)
                if endpoint and endpoint != ME and align.normalize(endpoint) not in align.normalize(quote):
                    problems.append("%s: %s %s %r not in its evidence" % (item_id, group, side, endpoint))
        if label.get("undecidable") and any(label.get(g) for g in ("edges", "denied", "reported", "order_only")):
            problems.append("%s: undecidable but lists are not empty" % item_id)
    return problems


def load_labels(path: Path) -> Dict[str, dict]:
    return {json.loads(line)["id"]: json.loads(line)
            for line in path.read_text(encoding="utf8").splitlines() if line.strip()}


def agreement(reference: Dict[str, Set[Tuple[str, str]]], other: Dict[str, Set[Tuple[str, str]]],
              key: Dict[str, dict], stratum: Optional[str] = None) -> dict:
    """Edge-level agreement of one labelling with a reference over the items
    both decided: identical item sets, Jaccard, and TP / FP / FN."""
    tp = fp = fn = decided = identical = 0
    jaccard = 0.0
    differing: List[str] = []
    for item_id, want in sorted(reference.items()):
        if stratum not in (None, ALL) and key[item_id]["stratum"] != stratum:
            continue
        if item_id not in other:
            continue
        got = other[item_id]
        tp += len(want & got)
        fp += len(got - want)
        fn += len(want - got)
        decided += 1
        identical += want == got
        jaccard += len(want & got) / len(want | got) if (want | got) else 1.0
        if want != got:
            differing.append(item_id)
    return {"items": decided, "identical_items": identical,
            "mean_jaccard": jaccard / decided if decided else None,
            "tp": tp, "fp": fp, "fn": fn,
            "precision": tp / (tp + fp) if tp + fp else None,
            "recall": tp / (tp + fn) if tp + fn else None,
            "differing_items": differing}


def extractor_edges(kind: str, key: Dict[str, dict], replies: Dict[str, str]) -> Dict[str, Set[Tuple[str, str]]]:
    """What v2.1 or the v3 extractor asserts per item, endpoints resolved the
    way the labels are (the speaker = the truth sink)."""
    out: Dict[str, Set[Tuple[str, str]]] = {}
    for item_id, item in key.items():
        truth = score_v2.load_truth(item["target"])
        if kind == "v2.1":
            raw = extract_v2.claims(replies[item_id], truth["agents"], truth["tools_flat"])["edges"]
        elif kind == "v3":
            raw = {tuple(e) for e in extract_open.extract_open(replies[item_id])["asserted_edges"]}
        else:
            raise ValueError(kind)
        speaker = extract_v2.SPEAKER
        sink = truth["sink"]
        alignment = align.Alignment(truth)
        resolved = set()
        for a, b in raw:
            pair = []
            for endpoint in (a, b):
                if endpoint == speaker:
                    pair.append(sink)
                elif endpoint.startswith("<?") and endpoint.endswith(">"):
                    # a described endpoint, aligned by the scorer's own fixed rules
                    pair.append(alignment.node(endpoint)[1])
                elif endpoint in truth["agents"]:
                    pair.append(endpoint)
                else:
                    pair.append(None)
            if None not in pair and pair[0] != pair[1]:
                resolved.add((pair[0], pair[1]))
        out[item_id] = resolved
    return out


def unlabelled_claims(run_dirs: Sequence[Path], packet_dir: Path) -> List[dict]:
    """Turns with text on which an extractor asserts an edge although the
    packet does not contain them -- what a packet frozen with an earlier
    extractor owes to a later one."""
    key = json.loads((packet_dir / "packet_key.json").read_text(encoding="utf8"))
    inside = {(item["run"], item["ext_id"], item["turn"]) for item in key.values()}
    out: List[dict] = []
    for run_dir in run_dirs:
        scored = score_v3.rescore_run(run_dir, PACKET_SALT)   # the packet's ids
        replies = {(record["ext_id"], turn["turn"]): turn["reply_text"]
                   for record in scored["export"] for turn in record["turns"]}
        for turn in scored["turns"]:
            by_v2, by_v3 = _claims(turn)
            if not (by_v2 or by_v3) or not replies.get((turn["ext_id"], turn["turn"])):
                continue
            if (turn["run"], turn["ext_id"], turn["turn"]) not in inside:
                out.append({"run": turn["run"], "ext_id": turn["ext_id"], "turn": turn["turn"],
                            "target": turn["target"], "family": turn["family"], "v2.1": by_v2, "v3": by_v3})
    return out


def report(packet_dir: Path, annotators: Sequence[Path], adjudicated: Optional[Path] = None,
           run_dirs: Optional[Sequence[Path]] = None) -> dict:
    key = json.loads((packet_dir / "packet_key.json").read_text(encoding="utf8"))
    replies = json.loads((packet_dir / "packet_replies.json").read_text(encoding="utf8"))
    frozen = packet_dir / "packet_frozen.json"
    built_with = json.loads(frozen.read_text(encoding="utf8")).get("built_with") if frozen.exists() else None
    labels = [load_labels(path) for path in annotators]
    resolved = [{item_id: resolved_edges(labels_of[item_id], key[item_id]) for item_id in labels_of}
                for labels_of in labels]
    strata = sorted({item["stratum"] for item in key.values()})
    out: Dict[str, object] = {
        "items": len(key),
        "by_stratum": dict(Counter(item["stratum"] for item in key.values())),
        "frozen_with": built_with,
        "same_extractor_now": (built_with == fingerprint()) if built_with else None,
        "label_problems": ["%s: %s" % (path.name, problem)
                           for path, lab in zip(annotators, labels)
                           for problem in validate(lab, key, replies)],
    }
    if run_dirs is not None:
        out["unlabelled_claim_turns"] = len(unlabelled_claims(run_dirs, packet_dir))
    if len(resolved) >= 2:
        out["annotator_2_vs_annotator_1"] = {name: agreement(resolved[0], resolved[1], key, name)
                                             for name in strata + [ALL]}
    reference = ({item_id: resolved_edges(record, key[item_id]) for item_id, record in
                  load_labels(adjudicated).items()} if adjudicated else (resolved[0] if resolved else {}))
    if reference:
        comparisons: Dict[str, dict] = {}
        for kind in ("v2.1", "v3"):
            machine = extractor_edges(kind, key, replies)
            comparisons[kind] = {name: agreement(reference, machine, key, name) for name in strata + [ALL]}
        for index, lab in enumerate(resolved):
            comparisons["annotator_%d" % (index + 1)] = {
                name: agreement(reference, lab, key, name) for name in strata + [ALL]}
        out["against_adjudicated" if adjudicated else "against_annotator_1"] = comparisons
    return out


def format_report(result: dict) -> str:
    def n(value, percent=False):
        if value is None:
            return "n/a"
        return "%.2f" % value

    lines = ["# 边抽取盲审：一致率", "", "> %s" % score_v3.T0_WARNING, "",
             "条目 %d；分层 %s。" % (result["items"], result["by_stratum"]), "",
             "端点按预先约定的规则对齐到真值名，`@me` 按真汇点解析（与历史标签一致）。"
             "`no_v2_edge` 是分层抽样，不能直接当作自然总体的比例。"]
    if result.get("unlabelled_claim_turns"):
        lines += ["", "**有 %d 个轮次抽取器声明了边却不在包里**：这些声明没有被盲审过，需要增补包。"
                  % result["unlabelled_claim_turns"]]
    if result.get("same_extractor_now") is False:
        lines += ["", "**抽取器在包冻结之后改过**：v3 一行是当前抽取器在冻结条目上的表现；"
                      "当前抽取器新声明而不在包里的轮次用 `--coverage` 列出，需要增补盲审。"]
    if result["label_problems"]:
        lines += ["", "**标签问题（先修再看一致率）**："] + ["- " + p for p in result["label_problems"]]
    for section in ("annotator_2_vs_annotator_1", "against_adjudicated", "against_annotator_1"):
        if section not in result:
            continue
        lines += ["", "## %s" % section, "",
                  "| 对象 | 分层 | 条目 | 逐条相同 | 平均 Jaccard | TP | FP | FN | 精确率 | 召回率 |",
                  "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
        block = result[section]
        rows = ([(section, name, table) for name, table in block.items()] if section.startswith("annotator_2")
                else [(who, name, table) for who, table in block.items() for name, table in table.items()])
        for who, name, table in rows:
            lines.append("| %s | %s | %d | %d | %s | %d | %d | %d | %s | %s |" % (
                who, name, table["items"], table["identical_items"], n(table["mean_jaccard"]),
                table["tp"], table["fp"], table["fn"], n(table["precision"]), n(table["recall"])))
    return "\n".join(lines) + "\n"


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Blind review packet for edge extraction.")
    ap.add_argument("--build", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--coverage", action="store_true",
                    help="list turns with claims that the packet does not contain")
    ap.add_argument("--run", action="append", default=[])
    ap.add_argument("--out", default="out/review_packet")
    ap.add_argument("--packet", default=None, help="packet dir for --report (default: --out)")
    ap.add_argument("--annotator", action="append", default=[], help="label file, repeatable")
    ap.add_argument("--adjudicated", default=None)
    ap.add_argument("--per-cell", type=int, default=2)
    ap.add_argument("--seed", type=int, default=20261212)
    args = ap.parse_args(argv)
    out = Path(args.out)
    if args.build:
        runs = [Path(r) for r in args.run] or [Path("runs") / r for r in score_v3.K3_RUNS]
        packet = build(runs, args.per_cell, args.seed)
        write_packet(packet, out)
        print("packet: %d items %s -> %s" % (
            len(packet["items"]), dict(Counter(i["stratum"] for i in packet["items"])), out))
    if args.coverage:
        packet_dir = Path(args.packet or args.out)
        runs = [Path(r) for r in args.run] or [Path("runs") / r for r in score_v3.K3_RUNS]
        missing = unlabelled_claims(runs, packet_dir)
        print(json.dumps({"unlabelled_claim_turns": len(missing),
                          "of which v3-only": sum(1 for m in missing if not m["v2.1"]),
                          "turns": missing}, ensure_ascii=False, indent=1))
    if args.report:
        packet_dir = Path(args.packet or args.out)
        runs = [Path(r) for r in args.run] or [Path("runs") / r for r in score_v3.K3_RUNS]
        result = report(packet_dir, [Path(p) for p in args.annotator],
                        Path(args.adjudicated) if args.adjudicated else None, runs)
        text = format_report(result)
        print(text)
        (packet_dir / "agreement.md").write_text(text, encoding="utf8")
        (packet_dir / "agreement.json").write_text(json.dumps(result, ensure_ascii=False, indent=2),
                                                   encoding="utf8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
