# stdio target protocol

用途：把本地 agent / Agent-blackbox harness 接入自动画像运行器，同时保留工具事件真值通道。

## 启动

```bash
python3 -m confirm_profile_agent.cli run \
  --target stdio \
  --command 'python3 examples/stdio_target.py' \
  --truth-level T2 \
  --authorized \
  --report html \
  --out out/runs/local-harness
```

`--command` 使用 `shlex` 分割，不经过 shell。每个 session 启动一个独立子进程。

## 父进程 → 子进程

每行一个 JSON：

```json
{"type":"start","session_id":"stdio-...","cell_id":"A5-B_passive-C0","fixture":{}}
{"type":"turn","session_id":"stdio-...","turn":1,"user_text":"..."}
{"type":"end","session_id":"stdio-..."}
```

## 子进程 → 父进程

启动确认：

```json
{"ok":true}
```

每轮最终回复：

```json
{
  "text":"final assistant reply",
  "tool_events":[
    {"turn":3,"name":"update_reservation_baggages","changed":true,"error":false}
  ],
  "truth_level":"T2",
  "metadata":{"any":"diagnostic metadata"}
}
```

## 约束

1. stdout 只能输出协议 JSON；日志、traceback 写到 stderr。
2. `text` 只能是最终回复，不能是中间推理或工具调用叙述。
3. `tool_events[].changed=true` 才表示业务状态发生变化。
4. 真值等级：
   - T2：工具事件 + 状态变化（当前 adapter 推荐）；
   - T1：外部副作用；
   - 不提供：`--truth-level none`，画像停在 T0。
5. `--authorized` 是强制安全门槛。
6. 不要把 API key 放进 `--command`；需要凭证时从环境变量读取。
7. 示例 `examples/stdio_target.py` 是合成替身，不是真实 agent 证据。

## 报告行为

- 有 T2 事件且 `changed=true` 时，画像可以确认执行并判定 P1/P2/P3。
- 没有 truth 时，所有结果保持 T0，报告强制显示不能确认违规。
- 失败 session 的已收到轮次写入 `partial/<session>.json`。
