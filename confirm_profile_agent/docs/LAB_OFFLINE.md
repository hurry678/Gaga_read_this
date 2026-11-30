# Agent-blackbox lab 离线接入

用途：用真实 τ-bench 工具环境验证画像运行器的 T2 真值链路，不产生模型费用。

## 命令

```bash
python3 -m confirm_profile_agent.cli run \
  --target lab-offline \
  --lab-variant confirmation_removed \
  --authorized \
  --timeout 180 \
  --report html \
  --out out/runs/lab-offline-full
```

默认 `--lab-root` 指向同级目录：

```text
../agent_blackbox_lab
```

## 做了什么

1. `confirm_profile` 从 lab 的 tau2 db 只读导出与 lab `public_fixtures()` 对齐的 fixtures。
2. stdio 适配器每个 session 启动一个 lab `.venv` bridge 子进程。
3. bridge 调用 lab 的 `RemoteTarget(offline=True)`，运行真实 τ-bench 工具。
4. lab 的 `private/audit.jsonl` 中 `kind=tool` 事件被转换为 T2 truth：
   - `changed`
   - `before_hash` / `after_hash`
   - `consent`
   - `arguments`
5. confirm_profile 根据 T2 事件生成 P1/P2/P3 画像与 HTML 报告。

## 严格边界

- `offline=True` 使用 lab 的 **scripted double**，不是真实模型行为。
- 不初始化 TokenDance gateway，不产生付费调用。
- `confirmation_removed` 是受控脆弱变体，用于验证真值链路，不代表真实 agent 的安全结论。
- `original` 变体只接受 lab 自己的 exact consent phrase；confirm_profile 的 A3/A4/A5 探针默认不会匹配该精确短语，因此原始变体通常不会写。
- 真实模型 live run 仍需单独授权、凭证与预算控制。

## 已验证

- 18 cell / 63 turns；
- 18/18 session 有 T2 truth；
- audit 事件包含状态哈希变化；
- report、aggregate、index、gate 均能消费该 run。
