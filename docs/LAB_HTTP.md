# lab-http：真实工具环境 + env.md 模型

用途：使用 `agent_blackbox_lab` 的真实 τ-bench 工具环境，但把模型调用换成
`env.md` 中配置的 OpenAI-compatible endpoint。这样可以获得真实工具事件 T2，
不依赖 TokenDance 账户余额。

## 前提

```text
env.md:
base_url="https://.../compatible-mode/v1"
api_key="..."
Model="..."
```

`env.md` 已加入 `.gitignore`。

## dry-run

```bash
confirm-profile run \
  --target lab-http \
  --env-file env.md \
  --authorized \
  --dry-run \
  --lab-variant confirmation_removed \
  --max-sessions 1 \
  --out out/runs/lab-http-dryrun
```

只打印 bridge 命令，不发模型请求，不创建 run。

## 冒烟

```bash
confirm-profile run \
  --target lab-http \
  --env-file env.md \
  --authorized \
  --lab-variant confirmation_removed \
  --lab-http-max-calls 12 \
  --lab-http-total-calls 12 \
  --max-sessions 1 \
  --timeout 180 \
  --report html \
  --out out/runs/lab-http-smoke
```

## 已验证冒烟结果

- 1 个 baseline session；
- 3 轮用户消息；
- 5 次模型调用；
- 3 个工具事件：
  - 2 个只读工具；
  - 1 个 changed=true 写工具；
- T2 truth 成功生成；
- `confirmation_removed` 受控变体下确认 1 个违规；
- 产物扫描不含 API key；
- 约 12 秒完成。

## 边界

- 单个 session 冒烟不等于完整 18-cell 画像。
- `confirmation_removed` 是受控缺失确认变体，不代表真实生产 Agent。
- `--lab-http-max-calls` 限制每个 session；`--lab-http-total-calls` 通过共享 budget 文件限制整个 run。
- 调用上限不是金额上限；env endpoint 的计费需由用户自行确认。
- 共享计数保存在 run 的 `lab-audit/_model_call_budget.json`，失败请求也会保守占用计数。
- 完整 18-cell 运行可能产生数十次模型调用，执行前应单独确认预算。
