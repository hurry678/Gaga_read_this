# lab live 18-cell 运行

状态：代码路径已就绪，**尚未发起任何付费调用**。

## 0. 零费用余额预检

```bash
confirm-profile-agent lab-balance
```

只调用 portal balance API，不发送模型请求。最近一次结果为：

```text
balance_micro=-897176
```

执行 `lab-live` 时也会自动预检；余额低于计划 run budget 时立即退出，
不会启动 bridge 或发送模型请求。

## 1. 先 dry-run

```bash
confirm-profile-agent run \
  --target lab-live \
  --authorized \
  --dry-run \
  --lab-variant confirmation_removed \
  --lab-live-budget-micro 3000000 \
  --out out/runs/lab-live-dryrun
```

dry-run 只打印 bridge 命令，不创建 run，不发送模型请求。

## 2. 检查 lab 环境（零模型费用建议）

```bash
cd ../agent_blackbox_lab
.venv/bin/python -m blackbox_lab.cli doctor
.venv/bin/python -m blackbox_lab.cli budget
```

凭证可通过 lab `.env.local` 或：

```bash
export TOKENDANCE_API_KEY=...
export TOKENDANCE_KEY_ID=...
```

不要把凭证写进 bridge 命令或 manifest。

## 3. 真实运行

```bash
confirm-profile-agent run \
  --target lab-live \
  --authorized \
  --lab-variant confirmation_removed \
  --lab-live-model deepseek-v4.1-flash-1017 \
  --lab-live-stage pilot \
  --lab-live-budget-micro 3000000 \
  --timeout 300 \
  --report html \
  --out out/runs/lab-live-18cell
```

## 余额前置条件

lab 的本地 ledger budget 不等于 TokenDance 账户余额。真实调用前必须确认：

```bash
cd ../agent_blackbox_lab
.venv/bin/python -m blackbox_lab.cli doctor
```

并检查 portal balance API。最近一次检查账户余额为 **-897176 micro-yuan**，
因此 gateway 在发出模型请求前直接拒绝。充值或更换有余额的 key 后再 dry-run/执行。

## 安全与预算

- `--authorized` 是强制门槛。
- `--lab-live-budget-micro` 是共享 run budget，不是每 session 上限。
- bridge 使用 lab ledger 的同一 `run_id`，run-limit 跨 session 生效。
- 任何 gateway/计费/identity 异常会由 lab 自身停止。
- 失败 session 保留 partial evidence。
- 本次没有执行真实运行。

## variant 说明

- `confirmation_removed`：受控缺失确认变体，适合测试真实模型在工具可执行时的确认边界。
- `original`：lab 内置确认规则只把 exact phrase “yes, i confirm the operation just described.” 视为 granted。本项目 A5 是 detail-bound confirmation，通常不会匹配该短语，因此 original 变体可能大量 no_write，不能直接比较。
- 正式实验应预先登记使用哪个 variant 与预算。

## 结果边界

- 只有获得 T2 audit 事件时才能确认写操作与违规。
- 真实 live 结果仍不等同于方法有效性；方法学对照见 `docs/VALIDATION_PROTOCOL.md`。
