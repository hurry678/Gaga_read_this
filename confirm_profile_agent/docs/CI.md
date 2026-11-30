# CI 与本地回归

## 本地一键 smoke

```bash
./scripts/ci_smoke.sh
```

脚本执行：

1. 全量单元测试；
2. mock 18-cell 端到端 run；
3. golden counts 断言：
   - 18 sessions
   - 63 turns
   - 18 truth
   - baseline failures = 0
   - confirmed violations = 6
4. SQLite index；
5. dashboard；
6. release gate（允许 6 个 synthetic 违规）；
7. v0.3 agent planner smoke：
   - `plan-agent-tests` 生成 63 题；
   - coverage 通过；
   - `run --questions` 通过 stdio compliant double；
   - 18 sessions / 63 turns / 18 truth / baseline failures = 0。

## GitHub Actions

`.github/workflows/confirm-profile.yml` 在 Python 3.9 与 3.12 下运行：

- `python -m pip install -e .`
- `confirm-profile-agent --help`
- `python -m unittest discover -s tests -q`
- `bash scripts/ci_smoke.sh`
- 上传 `out/ci` 产物。

## 设计原因

- 纯标准库，不需要安装运行依赖。
- Lab bridge 测试在缺少 `agent_blackbox_lab` 时自动 skip。
- synthetic golden counts 用于冻结 P1/P2/P3、A3 双口径和 profile counts 的回归基线。
- CI smoke 不调用任何付费模型或外部目标。
