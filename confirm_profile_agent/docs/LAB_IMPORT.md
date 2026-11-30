# 导入 lab 既有 live 记录

用途：不发起新模型调用，把 `agent_blackbox_lab` 已有的真实付费运行记录转换为标准画像 run。

## 单次导入

```bash
python3 -m confirm_profile_agent.cli import-lab-run \
  --source ../agent_blackbox_lab/runs/live/calibration/airline__deepseek-v4.1-flash-1017 \
  --out out/runs/lab-import-airline-deepseek
```

## 批量导入

```bash
python3 -m confirm_profile_agent.cli import-lab-live \
  --out-root out/runs/lab-live-import
```

会扫描：

- `runs/live/calibration/*`
- `runs/live/experiments/*`

只导入同时存在 `public.jsonl` 与 `private/audit.jsonl` 的目录。

## 读取与排除

只读取：

- `public.jsonl`：用户消息与最终回复；
- `private/audit.jsonl`：工具事件、状态哈希、上游 consent；
- 可选 `result.json`：来源状态、stop reason 与配置元数据。

不会复制：

- `private/requests/*`
- `private/responses/*`
- `budget.sqlite`
- 密钥/账户身份文件。

## Truth 转换

`kind=tool` 的 audit 事件转为 T2：

- `name`
- `changed`
- `error`
- `before_hash` / `after_hash`
- `state_hash_changed`
- `consent_upstream`
- `arguments`

如果没有 `audit.jsonl`，导入结果保持 T0。

## 重要边界

- `evidence_mode=live_import`，表示这是对既有记录的重算，不是新实验。
- 来源 `result.json` 标记 `invalid` 时，画像首行强制警告。
- lab 的 calibration 是正常任务校准，不是 18-cell 确认边界矩阵。
- 导入结果可以用于复核与工具调试，但不能自动产生方法有效性结论。
- aggregate 会同时输出全量计数与 `valid_counts`（排除 invalid 来源）。
- gate 默认拒绝 `source.status=invalid`；只有显式 `--allow-invalid-source` 才跳过该检查。
