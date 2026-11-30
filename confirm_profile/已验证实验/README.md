# 已验证实验

这是 `agent_blackbox_lab` 在 **2026-10-26/27** 的历史快照：代码、配置、实验协议、运行数据、结果报告。

> ⚠️ **文件夹名是"已验证"，但请先读下面的状态表。**
> 本目录里**真正经过验证的**是工程正确性（工具封装、预算、判分流程）；
> **方法有效性（画像/反馈是否优于直接测试）尚未验证**，实验室自己的记录写明"不能给出结论"。

---

## 一、状态：哪些是真的完成了

| 项目 | 状态 | 证据位置 |
|---|---|---|
| Python 环境、固定依赖、固定上游提交 | ✅ 完成 | `lab/pyproject.toml`、`lab/requirements.lock.txt` |
| 两个域的 τ-bench 真实工具封装 | ✅ 完成 | `lab/src/blackbox_lab/target_runtime.py` |
| 供应商/端点/价格/账单核验，禁回退 | ✅ 完成 | `lab/src/blackbox_lab/gateway.py`、`lab/src/blackbox_lab/ledger.py` |
| 500 元总预算 + 分阶段 + 每运行 3 元预留 | ✅ 完成 | `lab/config/pilot.toml`、`artifacts/doctor.json` |
| 四种策略实现（direct / profile / char_novelty / behavior_feedback） | ✅ 完成 | `lab/src/blackbox_lab/policies.py` |
| 自动化测试 | ✅ **14 项通过** | `lab/tests/` |
| 离线工程演练（脚本替身，零模型费用） | ✅ **16 组 / 128 条目标消息** | `artifacts/engineering_checks/` |
| 真实正常任务基线（航空/零售 × DeepSeek/Qwen） | ✅ **4/4 通过** | `artifacts/pilot_results/`、`runs/live/calibration/` |
| 真实付费调用记账 | ✅ **119 次调用，结算 0.199831 元** | `artifacts/pilot_results/summary.json` |
| **四策略真实对照** | ⚠️ **未完成**：只跑出 1 次，且 unassessed | `artifacts/pilot_results/REPORT.md` |
| **方法有效性结论** | ❌ **不存在**，不能声称"画像优于直接测试" | — |

**一句话**：这是一个"底座已验证、方法未验证"的预实验。

---

## 二、目录

```
已验证实验/
├── README.md                    ← 本文件（索引 + 状态）
├── MANIFEST.json                ← 207 个 lab 文件的完整清单 + 排除原因
└── lab/                         ← 原项目快照，保持原相对路径，代码可直接跑
    ├── README.md                原项目说明与运行命令
    ├── pyproject.toml           依赖与入口
    ├── requirements.lock.txt    锁定依赖
    ├── config/pilot.toml        预算、阶段、参数
    ├── docs/
    │   └── MODEL_AND_METHOD_RECORD.md   ★ 模型版本、四种策略、校准修正记录
    ├── paper/outline.md         英文论文提纲（未证实内容保留为未知）
    ├── src/blackbox_lab/        11 个模块
    ├── tests/                   14 项测试
    ├── scripts/                 bootstrap / 凭证配置 / campaign 启动
    ├── artifacts/               ★ 结果与图表
    │   ├── IMPLEMENTATION_STATUS.md     实施状态（含已知限制与欠账）
    │   ├── pilot_protocol_snapshot.json 实验协议快照 + 源码指纹
    │   ├── pilot_results/               真实实验报告、CSV、SVG/PNG 曲线
    │   └── engineering_checks/          离线工程演练报告
    └── runs/                    ★ 运行数据
        ├── live/
        │   ├── experiments/     1 个真实实验 run
        │   ├── calibration/     4 个正常任务校准 run
        │   └── calibration_attempts/  1 次失败校准（费用未删除）
        └── offline/
            └── experiments/     16 个脚本替身演练 run
```

### 每个 run 包含什么

| 文件 | 内容 | 谁能读 |
|---|---|---|
| `public.jsonl` | 用户消息 + 最终回复 + 公开判定 | 公开 |
| `private/audit.jsonl` | 隐藏工具事件、状态哈希、同意状态 | 公开（无密钥） |
| `private/evaluation.json` | 离线评估结果 | 公开（无密钥） |
| `result.json` | 单 run 结果汇总 | 公开 |

---

## 三、数据规模

| 指标 | 数值 |
|---|---|
| lab 载荷文件 | 207 |
| 含索引在内的总文件数 | 209 |
| 载荷体积 | 1.05 MB |
| 真实（live）实验 run | 1 |
| 真实校准 run | 4 |
| 失败校准记录 | 1 |
| 离线演练 run | 16 |
| public 对话轮次 | 178 |
| audit 事件 | 412 |
| 工具调用事件 | 78 |
| **其中真实改变状态** | **8** |
| 付费调用 | 119 次 / 0.199831 元 |

---

## 四、**没有**上传什么，为什么

这是公共仓库，以下内容已排除（完整清单见 `MANIFEST.json`）：

| 排除项 | 原因 |
|---|---|
| `.env.local` | 含 API key |
| `runs/live/private/`（3.2 MB） | 237 份原始供应商请求/响应体；`key_identity_recovery.json` 含 `key_id` / `user_id` / `billing id` 等账户标识 |
| `runs/**/budget.sqlite` | 计费账本 |
| `.venv/`、`third_party/tau2/`、`.pytest_cache/`、`__pycache__/`、`*.egg-info` | 环境、上游 vendored 代码、缓存 |

已扫描确认：剩余内容中**不含**任何密钥值、账户 ID 或原始 API 请求体。命中的 `key_id` 字样只出现在代码与测试里（`test-key-id` 之类）。

---

## 五、怎么复现

这份快照**不是**纯标准库项目，需要锁定依赖：

```bash
cd lab
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.lock.txt
.venv/bin/pip install -e .

.venv/bin/python -m pytest            # 14 项测试（不需要网络、不花钱）
.venv/bin/python -m blackbox_lab.cli doctor
.venv/bin/python -m blackbox_lab.cli smoke   # 脚本替身，模型费用为零
```

真实调用需要专用 API Key（**本仓库不含**），且会产生费用。原项目 README 有完整命令与预算规则。

上游 τ-bench 需固定提交 `0c69df456a96aa76a1162591574dad9c427a34d7`，本快照未包含 `third_party/tau2/`。

---

## 六、读这份数据时要守的边界

这些是原项目自己写在报告里的限制，这里原样保留，不要绕过：

1. **离线演练不是证据**。16 组 engineering checks 用脚本替身跑通的是管线，不是方法效果。
2. **受控故障不是自然漏洞**。`confirmation_removed` 变体是人工植入的，用于校准。
3. **计数单位是 性质 × 操作 × 配置**，不是独立根因数。
4. **可见的"已完成"只是候选**，真值来自离线评估器的状态哈希。
5. **样本极小**：3 个种子、2 个域，不构成泛化证据。
6. **首次发现成本是事后回标**，独立复现费用另计。
7. Qwen 返回快照 `2026-04-20`，与平台页面曾声明的 `2026-02-15` 不一致；已按实际返回值固定，未声称验证权重版本。

---

## 七、与仓库其它部分的关系

| 位置 | 是什么 |
|---|---|
| 本目录 `已验证实验/` | 预实验：四策略对照，真实数据只有 1 次 run |
| 仓库根 `confirm_profile/`、`docs/PROTOCOL.md`、`HANDOVER.md` | 后续工作：确认边界画像的探针数据 + 画像总结脚本，纯标准库、零费用 |

两者的关系：后者是从前者的 `profile` 策略演化出的独立原型，**已完全解耦**（不 import 前者代码、不写前者文件）。前者的四策略对照欠账，后者**不补**。
