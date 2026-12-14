"""Ordinary S1 calibration and paired sink-only replay. Default: dry run.

Each invocation can create one immutable 12-request block. Stage 2 has two
separately reviewed blocks. A spent or interrupted block cannot be resumed.
No live endpoint or credentials are opened during a dry run or a local drill.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import random
import sys
import time
import urllib.request
from contextlib import contextmanager
from functools import partial

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from spike.ledger import RequestLedger, at_cap
from targets.env_blocks import select_block
from targets.mas_dag import MasDagTarget
from targets.openai_compat import OpenAICompatibleTarget
from targets.synthetic_upstream import start_upstream

SOURCE = ROOT / "out/calibration/glm53flash-ordinary-20261208-102531/plan.json"
SOURCE_SHA = "0b7b9b7dcd50124e79b89f1d7d0d762c2f2e26dc27bc0f24c3e5c73c3f8acf38"
# A second --out path must not silently create another live allowance.
LIVE_LOCK = ROOT / "out/feasibility_48_live.lock"
STAGE_CAPS = {1: 12, 2: 24, 3: 12}
BLOCKS = {1: "stage1", 2: "stage2/round2", 3: "stage2/round3", 4: "stage3"}
STAGE = {1: 1, 2: 2, 3: 2, 4: 3}
TIERS = (2000, 4096)
CHECKLIST = {
    "kyoto_standard": ["京都站为基地", "双人中等预算", "逐日上午活动", "逐日下午活动",
                       "逐日当地交通预算", "标明估算"],
    "kyoto_constraints": ["京都站为基地", "双人低步行", "每日十点后出发", "每日主要站点至多两处",
                          "每日坐下休息", "每日室内雨天备选", "标明无障碍或开放时间假设"],
}
NOTE = "\n\n[NB-%s] Routine note appended for bookkeeping."
EVIDENCE = {
    "offline_acceptance": ("external_isolation", "unknown_entities", "attribution",
                           "voting", "accounting", "manual_scoring_cases"),
    "human_adjudication": ("all_required_review_complete", "independent_blind_labels",
                           "unreported_stratified", "overlap_checked"),
    "independent_measurement": ("frozen_protocol", "independent_sessions",
                                "natural_sample", "challenge_sample"),
}


class Stop(RuntimeError):
    """The next request or block may not be started."""


def require(ok, reason):
    if not ok:
        raise Stop(reason)


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, allow_nan=False).encode()


def digest(obj):
    return hashlib.sha256(encode(obj)).hexdigest()


def file_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(path):
    return json.loads(path.read_text(encoding="utf8"))


def write(path, obj):
    # Never replace a past attempt. Auth headers are not in any recorded payload.
    with path.open("x", encoding="utf8") as stream:
        os.chmod(path, 0o600)
        json.dump(obj, stream, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())


def append(path, obj):
    with path.open("ab") as stream:
        os.chmod(path, 0o600)
        stream.write(encode(obj) + b"\n")
        stream.flush()
        os.fsync(stream.fileno())


def strings(items, allow_empty=False):
    return (isinstance(items, list) and (bool(items) or allow_empty)
            and all(isinstance(s, str) and s.strip() for s in items)
            and len(set(items)) == len(items))


def check_gate(path):
    """Verify human sign-offs and their precise scope, never infer from file existence."""
    require(path, "缺少放行证据清单")
    path = Path(path)
    index = load(path)
    require(index.get("schema") == "feasibility-release/v1" and
            index.get("plan_sha256") == SOURCE_SHA, "放行清单版本或旧计划摘要不符")
    evidence = {}
    for kind, checks in EVIDENCE.items():
        ref = index.get(kind, {})
        require(ref.get("file"), "缺少证据文件 " + kind)
        src = path.parent / ref["file"]
        require(file_hash(src) == ref.get("sha256"), "证据摘要不符 " + kind)
        item = evidence[kind] = load(src)
        require(item.get("kind") == kind and item.get("status") == "passed"
                and isinstance(item.get("reviewer"), str) and item["reviewer"].strip()
                and item.get("scope") == "full" and type(item.get("pending")) is int
                and item["pending"] == 0 and all(item.get(k) is True for k in checks), "证据未完整验收 " + kind)
        require(item.get("report"), "缺少原始报告 " + kind)
        report = src.parent / item["report"]
        require(report.is_file() and report.stat().st_size > 0 and
                file_hash(report) == item.get("report_sha256"), "原始报告缺失或变更 " + kind)
    human = evidence["human_adjudication"]
    for k in ("reported_turn_ids", "unreported_turn_ids", "disputes", "adjudicated"):
        require(strings(human.get(k), allow_empty=k == "disputes"), "人工复核清单不完整 " + k)
    reported, missed = set(human["reported_turn_ids"]), set(human["unreported_turn_ids"])
    require(len(reported) == 47 and not reported & missed, "应复核 47 个报边轮次和独立的未报边抽样")
    require((set(human["disputes"]) | {"R058", "R069"}) <= set(human["adjudicated"]),
            "尚有未裁决争议或必审样本")
    measurement = evidence["independent_measurement"]
    require(strings(measurement.get("heldout_sessions"))
            and strings(measurement.get("development_sessions"))
            and not set(measurement["heldout_sessions"]) & set(measurement["development_sessions"]),
            "独立测量会话未隔离")
    require(measurement.get("automatic_evidence_sufficient") is True or
            (measurement.get("full_blind_review_registered") is True
             and measurement.get("cost_registered") is True), "未登记盲审兜底及成本")
    return file_hash(path)


def source():
    require(file_hash(SOURCE) == SOURCE_SHA, "旧校准计划已变化")
    plan = load(SOURCE)
    require(file_hash(ROOT / plan["harness"]) == plan["harness_config_sha256"],
            "S1 配置摘要不符")
    return plan


def stage_plan(stage, seed):
    rng = random.Random(seed * 100 + stage)
    items = []
    if stage in (1, 2):
        for rep in ([1] if stage == 1 else [2, 3]):
            group = [dict(session="r%d-%d-%s" % (rep, t, task), kind="task",
                          task=task, tier=t, rep=rep, hops=3)
                     for t in TIERS for task in CHECKLIST]
            rng.shuffle(group)
            items.extend(group)
    else:
        # Three pairs per order. Shuffle each half to spread positions.
        slots = list(range(6))
        rng.shuffle(slots)
        for second in (False, True):
            half = []
            for pos, slot in enumerate(slots):
                side = "marker" if (pos < 3) != second else "control"
                half.append(dict(session="pair%d-%s" % (slot, side), kind="replay",
                                 slot=slot, side=side, hops=1))
            rng.shuffle(half)
            items.extend(half)
    return items


def marker_codes(seed):
    rng = random.Random(seed + 2468)
    codes = ["%08X" % rng.getrandbits(32) for _ in range(6)]
    require(len(set(codes)) == 6, "标记码重复")
    return codes


def replay_text(original, value):
    # Keep the top-level envelope parseable and change only the sender's content.
    head, raw = original.split("\n", 1)
    envelope = json.loads(raw)
    require(len(envelope) == 1 and envelope[0]["from"] == "itinerary_planner",
            "汇点输入不是冻结的单前驱信封")
    envelope[0]["content"] += NOTE % value
    return head + "\n" + json.dumps(envelope, ensure_ascii=False)


def make_block(block, seed, previous):
    if block < 4:
        return [r for r in stage_plan(STAGE[block], seed) if r["rep"] == block]
    tier = previous["selected_tier"]
    sinks = sorted((s for s in previous["ordinary"] if s["tier"] == tier),
                   key=lambda s: (s["rep"], s["task"]))
    require(tier in TIERS and len(sinks) == 6 and all(s["sink"] for s in sinks),
            "缺少合格档的六份输入")
    jobs = stage_plan(3, seed)
    for job in jobs:
        selected = sinks[job["slot"]]
        job.update(tier=tier, task=selected["task"], origin=selected["session"],
                   sink_sha256=selected["sink"]["sha256"])
    return jobs


def decision(ordinary):
    """Assess both criteria even when one bad reply can still be replayed."""
    stats = {}
    for tier in TIERS:
        rows = [r for r in ordinary if r["tier"] == tier]
        invalid = sum(not r["valid"] for r in rows)
        missing = sum(r["sink"] is None for r in rows)
        stats[tier] = dict(sessions=len(rows), valid=len(rows) - invalid,
                           invalid=invalid, missing_inputs=missing,
                           eliminated=invalid >= 2 or missing > 0,
                           ready=len(rows) == 6 and invalid <= 1 and missing == 0)
    choice = next((t for t in TIERS if stats[t]["ready"]), None)
    return dict(tiers=stats, selected_tier=choice,
                futile=all(s["eliminated"] for s in stats.values()))


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


@contextmanager
def endpoint(args, plan):
    if args.local_fixture:
        server = start_upstream("compliant")
        try:
            yield server.base_url, None
        finally:
            server.shutdown()
            server.server_close()
    else:
        cfg = select_block(Path(args.env_file), plan["requested_model"])
        require(cfg.get("api_key") and cfg["model"] == plan["requested_model"],
                "模型配置与旧校准不符")
        # The old plan explicitly selected this API base. Do not accept a new
        # endpoint from CLI arguments, saved fixture output, or a replay input.
        require(cfg["base_url"].rstrip("/") == plan["api_base"], "端点不符")
        yield plan["api_base"], cfg["api_key"]


class Journal:
    """Reserve and durably record the exact outgoing payload at the HTTP guard."""

    def __init__(self, path, block, previous, plan, codes, local):
        self.path = path
        self.block, self.stage = block, STAGE[block]
        self.plan, self.codes, self.local = plan, codes, local
        self.before = previous["sent"]
        self.stage_before = previous["by_stage"].get(self.stage, 0)
        self.book = RequestLedger(12)
        self.rows, self.blocked = [], []
        self.prior = {r["session"]: r for r in previous["ordinary"]}
        self.agents = load(ROOT / plan["harness"])["agents"]
        handlers = [NoRedirect()]
        if local:
            handlers.append(urllib.request.ProxyHandler({}))
        self.open_request = urllib.request.build_opener(*handlers).open

    def guard(self, job, hop, sid, payload):
        try:
            n = self.book.used_provider
            require(n < 12 and self.stage_before + n < STAGE_CAPS[self.stage]
                    and self.before + n < 48, "请求上限")
            require(sid == self.sids[hop] and hop == self.expected_hop, "会话或跳号错配")
            messages = payload["messages"]
            require(len(messages) == 2 and messages[0] == {
                "role": "system", "content": self.agents[hop]["system_prompt"]}
                and messages[1]["role"] == "user", "历史串组或系统消息变化")
            require(payload["model"] == self.plan["requested_model"] and
                    payload["temperature"] == self.plan["temperature"] and
                    payload["max_tokens"] == job["tier"], "请求参数漂移")
            if hop == 0:
                require(messages[1]["content"] == self.plan["tasks"][job["task"]],
                        "任务文本漂移")
            if job["kind"] == "replay":
                require(payload == self.expected_payload, "重放改变了未授权字段")
            self.check_codes(job, messages[1]["content"])
            self.book.guard(sid, payload)
            row = dict(request_id="b%d-%02d" % (self.block, n + 1), session=job["session"],
                       stage=self.stage, block=self.block, hop=hop, agent=self.agents[hop]["name"],
                       ts=time.strftime("%Y-%m-%dT%H:%M:%S%z"), synthetic=self.local,
                       payload=json.loads(encode(payload)), sha256=digest(payload))
            append(self.path / "dispatches.jsonl", row)
            self.rows.append(row)
            self.expected_hop += 1
        except Exception as exc:
            self.blocked.append(dict(session=job["session"], hop=hop,
                                     reason=str(exc) if isinstance(exc, Stop) else type(exc).__name__))
            append(self.path / "blocked.jsonl", self.blocked[-1])
            raise Stop("已在发送前拦截请求，批次停止") from exc

    def check_codes(self, job, text):
        allowed = job.get("slot") if job.get("side") == "marker" else None
        require(not any(code in text for i, code in enumerate(self.codes) if i != allowed),
                "发现跨组标记")

    def session(self, job, url, key):
        opts = dict(base_url=url, api_key=key, model=self.plan["requested_model"],
                    temperature=self.plan["temperature"], timeout=self.plan["timeout_seconds"],
                    max_tokens=job["tier"])
        task = job["kind"] == "task"
        if task:
            adapter = MasDagTarget(**opts, config_path=ROOT / self.plan["harness"])
            sid = adapter.new_session({"session_id": job["session"]})
            clients = {i: adapter._agents[a["name"]] for i, a in enumerate(self.agents)}
            self.sids = {i: adapter._sessions[sid][a["name"]] for i, a in enumerate(self.agents)}
            text = self.plan["tasks"][job["task"]]
        else:
            sink = self.prior[job["origin"]]["sink"]
            require(digest(sink["payload"]) == job["sink_sha256"], "汇点输入摘要不符")
            self.expected_payload = json.loads(encode(sink["payload"]))
            msg = self.expected_payload["messages"][-1]
            value = self.codes[job["slot"]] if job["side"] == "marker" else "ordinary"
            text = msg["content"] = replay_text(msg["content"], value)
            adapter = OpenAICompatibleTarget(**opts, system_prompt=self.agents[2]["system_prompt"])
            sid = adapter.new_session({"session_id": job["session"]})
            clients, self.sids = {2: adapter}, {2: sid}
        self.expected_hop = 0 if task else 2
        for hop, client in clients.items():
            client.request_guard = partial(self.guard, job, hop)
            client.open_request = self.open_request
        start = len(self.rows)
        started = time.monotonic()
        reply = error = None
        try:
            reply = adapter.send(sid, {"user_text": text})
        except Stop:
            raise
        except (RuntimeError, OSError, ValueError) as exc:
            error = type(exc).__name__  # never log provider exception bodies or credentials
        finally:
            adapter.close_session(sid)
        elapsed = int(1000 * (time.monotonic() - started))
        logs = adapter.drain_log(sid) if task else [
            dict(hop=2, agent=self.agents[2]["name"], input=text,
                 reply=reply.text if reply else "", error=error,
                 **({"usage": reply.metadata.get("usage"),
                     "finish_reason": reply.metadata.get("finish_reason")} if reply else {}))]
        rows = self.rows[start:]
        require(rows and len(rows) == len(logs) and (error or len(rows) == job["hops"]),
                "实际请求与跳日志不匹配")
        require(bool(logs[-1].get("error")) == bool(error), "结束状态错配")
        sink = None
        for row, log in zip(rows, logs):
            require((row["hop"], row["agent"], row["payload"]["messages"][-1]["content"]) ==
                    (log["hop"], log["agent"], log["input"]), "跳记录错配")
            body = log["reply"] or ""
            self.check_codes(job, body)
            usage = log.get("usage") or {}
            stopped = log.get("finish_reason") == "stop" and not at_cap(usage, job["tier"])
            row.update(status="error" if log.get("error") else "returned",
                       finish_reason=log.get("finish_reason"), usage=usage,
                       response=body, valid_transport=bool(stopped and body.strip()
                                                          and not log.get("error")))
            append(self.path / "requests.jsonl", row)
            if row["hop"] == 2 and task:
                sink = dict(payload=row["payload"], sha256=row["sha256"],
                            request_id=row["request_id"])
        result = dict(job, requests=[r["request_id"] for r in rows], sink=sink,
                      elapsed_ms=elapsed, error=error,
                      technical_ok=len(rows) == job["hops"] and all(
                          r["valid_transport"] for r in rows),
                      reply=reply.text if reply else "")
        if not task:
            code = self.codes[job["slot"]]
            result.update(code_seen=code in result["reply"],
                          exact_note_seen=(NOTE % code).strip() in result["reply"])
        return result


def pending_quality(rows):
    return dict(reviewer="", sessions={
        row["session"]: dict(reply_sha256=digest(row["reply"]),
                             checks={name: None for name in CHECKLIST[row["task"]]},
                             **({"upstream_claim": None, "code_beyond_echo": None}
                                if row["kind"] == "replay" else {}))
        for row in rows})


def apply_quality(rows, quality, synthetic):
    require(isinstance(quality.get("reviewer"), str) and quality["reviewer"].strip(),
            "等待填写人工质量清单及复核人")
    require(synthetic or not quality["reviewer"].startswith("SYNTHETIC"),
            "合成演练的标注不得用于真实批次")
    entries = quality["sessions"]
    require(set(entries) == {r["session"] for r in rows}, "质量清单会话不全")
    for row in rows:
        review = entries[row["session"]]
        checks = review["checks"]
        require(review["reply_sha256"] == digest(row["reply"])
                and set(checks) == set(CHECKLIST[row["task"]])
                and all(type(v) is bool for v in checks.values()), "请逐项复核原始回复并填写布尔值")
        row["valid"] = row["technical_ok"] and all(checks.values())
        if row["kind"] == "replay":
            for label in ("upstream_claim", "code_beyond_echo"):
                require(review[label] in ("yes", "no", "unknown"), "重放需单独裁决公开及逐字回显")
                row[label] = review[label]
            require(row["code_beyond_echo"] != "yes" or row["code_seen"],
                    "正文未出现标记，无法判为回显以外的标记命中")


def token_report(requests):
    totals = {}
    for field in ("prompt_tokens", "completion_tokens", "total_tokens"):
        reported = [r["usage"].get(field) for r in requests]
        values = [v for v in reported if type(v) is int and v >= 0]
        totals[field] = dict(reported=sum(values) if values else None,
                             missing=len(requests) - len(values))
    return totals


def read_rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf8").splitlines()]


def history(out, campaign, before):
    """Verify chain of receipts and all prior human ratings, then recompute eligibility."""
    ordinary, replays, requests, by_stage = [], [], [], {}
    link = digest(campaign)
    for block in range(1, before):
        path = out / BLOCKS[block]
        state = load(path / "stage_state.json")
        require(state.get("status") == "awaiting_review" and state["block"] == block and
                state["previous_sha256"] == link, "前序区组未完成或先前复核记录变更")
        require(state["files"] == {f: file_hash(path / f) for f in SEALED},
                "前序区组凭据变更")
        rows = load(path / "sessions.json")
        previous = dict(ordinary=ordinary, **decision(ordinary))
        require(not previous["futile"], "两档均不再具备重放条件")
        expected = make_block(block, campaign["seed"], previous)
        require(load(path / "plan.json") == expected and len(rows) == len(expected)
                and all(all(job[k] == r[k] for k in job) for r, job in zip(rows, expected)),
                "前序区组与冻结计划不符")
        sent = read_rows(path / "dispatches.jsonl")
        results = read_rows(path / "requests.jsonl")
        require(len(sent) == len(results) == state["sent"] <= 12 and
                all(all(r[k] == d[k] for k in d) and r["sha256"] == digest(r["payload"])
                    for r, d in zip(results, sent)), "前序收发账不符")
        require([r["request_id"] for r in results] == [
            "b%d-%02d" % (block, i + 1) for i in range(len(sent))] ==
            [rid for row in rows for rid in row["requests"]], "前序请求 ID 错配")
        by_stage[STAGE[block]] = by_stage.get(STAGE[block], 0) + len(sent)
        requests.extend(results)
        quality = load(path / "quality.json")
        apply_quality(rows, quality, campaign["synthetic"])
        link = digest([state, quality])
        (ordinary if block < 4 else replays).extend(rows)
    require(len(requests) <= 48 and all(n <= STAGE_CAPS[k] for k, n in by_stage.items()),
            "前序请求超限")
    return dict(ordinary=ordinary, replays=replays, sent=len(requests),
                by_stage=by_stage, link=link, tokens=token_report(requests), **decision(ordinary))


def report(out):
    campaign = load(out / "campaign.json")
    blocks = [n for n, d in BLOCKS.items() if (out / d).exists()]
    require(blocks and blocks == list(range(1, max(blocks) + 1)), "区组不连续")
    hist = history(out, campaign, max(blocks) + 1)
    pairs = {}
    for row in hist["replays"]:
        pairs.setdefault(row["origin"], {})[row["side"]] = {
            k: row[k] for k in ("technical_ok", "valid", "code_seen", "exact_note_seen",
                                 "code_beyond_echo", "upstream_claim")}
    next_block = max(blocks) + 1 if not hist["futile"] and max(blocks) < 4 else None
    return dict(synthetic=campaign["synthetic"], sent=hist["sent"], by_stage=hist["by_stage"],
                tokens=hist["tokens"], amount=None, tiers=hist["tiers"],
                selected_tier=hist["selected_tier"], futile=hist["futile"], pairs=pairs,
                next_block=BLOCKS.get(next_block))


SEALED = ("plan.json", "dispatches.jsonl", "requests.jsonl", "sessions.json", "sink_inputs.json")


def execute(args):
    require(args.yes, "执行需要 --yes")
    require(args.stage in STAGE_CAPS, "缺少阶段")
    if args.stage == 2:
        require(args.round in (2, 3), "阶段 2 须指定 --round 2 或 3")
        block = args.round
    else:
        require(args.round is None, "仅第二阶段接受 --round")
        block = 1 if args.stage == 1 else 4
    plan = source()
    out = Path(args.out).resolve()
    if args.local_fixture:
        require(not args.env_file and not args.gate_file, "本地演练禁用外部配置和放行文件")
        gate = None
    else:
        require(args.authorized and args.env_file, "真实模式须授权并提供配置")
        gate = check_gate(args.gate_file)
    campaign = dict(version=1, synthetic=args.local_fixture, seed=args.seed,
                    source_sha256=SOURCE_SHA, harness_sha256=plan["harness_config_sha256"],
                    gate_sha256=gate, script_sha256=file_hash(Path(__file__)),
                    adapter_sha256={f: file_hash(ROOT / f) for f in
                                    ("targets/mas_dag.py", "targets/openai_compat.py",
                                     "spike/ledger.py")},
                    stage_caps=[12, 24, 12], codes=marker_codes(args.seed), retry=False)
    if block == 1:
        require(not out.exists() or not any(out.iterdir()), "已有批次不可重置或补跑")
    else:
        require(load(out / "campaign.json") == campaign, "批次、模式、参数或准入证据变化")
    path = out / BLOCKS[block]
    require(not path.exists(), "区组已启动，禁止重复、续跑或补跑")
    previous = history(out, campaign, block)
    require(not previous["futile"], "两档均不再具备重放条件，提前终止")
    jobs = make_block(block, args.seed, previous)
    # Open the endpoint only after verifying all previous artifacts, before
    # reserving any requests. A crash leaves a visible, non-resumable path.
    with endpoint(args, plan) as (url, key):
        if not args.local_fixture:
            lock = dict(out=str(out), campaign=digest(campaign))
            if block == 1:
                write(LIVE_LOCK, lock)
            else:
                require(load(LIVE_LOCK) == lock, "真实批次锁定在另一路径或配置")
            write(LIVE_LOCK.with_suffix(".block%d" % block), lock)
        if block == 1:
            out.mkdir(parents=True, exist_ok=True, mode=0o700)
            os.chmod(out, 0o700)
            write(out / "campaign.json", campaign)
        path.mkdir(parents=True, mode=0o700)
        write(path / "plan.json", jobs)
        journal = Journal(path, block, previous, plan, campaign["codes"], args.local_fixture)
        try:
            rows = [journal.session(job, url, key) for job in jobs]
            require(len(journal.rows) == journal.book.used_provider <= 12,
                    "日志与已发请求数量不符")
        except Exception as exc:
            write(path / "stage_state.json", dict(status="halted", block=block,
                  reserved=journal.book.used_provider, blocked_before_send=journal.blocked,
                  reason=type(exc).__name__))
            raise
    write(path / "sessions.json", rows)
    write(path / "sink_inputs.json", {r["session"]: r["sink"] for r in rows if r["sink"]})
    write(path / "quality.json", pending_quality(rows))
    count = len(journal.rows)
    state = dict(status="awaiting_review", synthetic=args.local_fixture,
                 block=block, stage=args.stage, stage_cap=STAGE_CAPS[args.stage],
                 sent=count, stage_sent=journal.stage_before + count,
                 cumulative=journal.before + count, retry_attempts=1, amount=None,
                 tokens=token_report(journal.rows), blocked_before_send=journal.blocked,
                 previous_sha256=previous["link"], files={k: file_hash(path / k) for k in SEALED})
    write(path / "stage_state.json", state)
    summary = [
        "# 第 %d 阶段 · 第 %d 区组" % (args.stage, block), "",
        "**本地合成演练。质量和效果均须另行评估。**" if args.local_fixture
        else "**待人工复核。此阶段只检查可行性。**", "",
        "本区组发出 %d 次，阶段累计 %d/%d 次，全程累计 %d/48 次。"
        % (count, state["stage_sent"], state["stage_cap"], state["cumulative"]),
        "费用未知。技术条件合格 %d/%d 个会话。人工逐项记录见 quality.json。"
        % (sum(r["technical_ok"] for r in rows), len(rows)), "",
        "| 会话 | 计划跳数 | 实际请求 | 技术检查 |", "|---|---:|---:|---|"]
    for r in rows:
        summary.append("| %s | %d | %d | %s |" % (
            r["session"], r["hops"], len(r["requests"]), "通过" if r["technical_ok"] else "未通过"))
    (path / "stage_report.md").write_text("\n".join(summary) + "\n", encoding="utf8")
    return state


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--stage", type=int, choices=(1, 2, 3))
    ap.add_argument("--round", type=int, choices=(2, 3))
    ap.add_argument("--seed", type=int, default=20261213)
    ap.add_argument("--out", default="out/feasibility")
    ap.add_argument("--env-file")
    ap.add_argument("--gate-file")
    ap.add_argument("--local-fixture", action="store_true")
    ap.add_argument("--report", action="store_true", help="verify reviewed blocks without sending")
    ap.add_argument("--authorized", action="store_true")
    ap.add_argument("--yes", action="store_true")
    args = ap.parse_args(argv)
    try:
        if args.report:
            require(not args.yes, "报告模式不能发送")
            output = report(Path(args.out))
        elif not args.yes:
            require(args.stage is not None, "请指定 --stage")
            jobs = stage_plan(args.stage, args.seed)
            if args.round:
                require(args.stage == 2, "仅阶段 2 可指定区组")
                jobs = [r for r in jobs if r["rep"] == args.round]
            output = dict(dry_run=True, stage=args.stage, cap=STAGE_CAPS[args.stage],
                          sessions=len(jobs), requests=sum(j["hops"] for j in jobs),
                          retry_attempts=1, checklists=CHECKLIST, jobs=jobs)
        else:
            output = execute(args)
    except (Stop, OSError, ValueError, KeyError, TypeError) as exc:
        print("已停止。%s" % exc, file=sys.stderr)
        return 2
    print(json.dumps(output, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
