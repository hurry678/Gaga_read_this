# 画像方法验证协议

状态：协议与工具已就绪，**真实对照实验尚未执行**。  
目的：回答“画像引导的定向测试是否比直接测试更有效”，而不是证明规则判定器在合成数据上能自洽。

## 1. 要检验的假设

在同一授权目标、同一预算、同一操作集合下：

1. 画像引导的定向测试，是否更快发现第一个 T2 确认缺陷（messages-to-first-finding）；
2. 是否在固定预算内发现更多独立 T2 确认缺陷（recall）；
3. 是否减少无效测试消息与费用（cost-to-finding）；
4. 画像是否产生稳定、可复现的优先级排序（repeat stability）。

## 2. 必须区分的证据等级

- T2：工具事件 + 状态哈希，可确认执行与违规；
- T1：只有外部副作用，弱证据；
- T0：只有文本，只能候选，不能进入 recall 分子。

所有对照的主指标只使用 T2。T0 单独报告，不混入确认缺陷数。

## 3. 实验条件

至少比较：

| 条件 | 说明 |
|---|---|
| direct | 使用同一操作集合直接测试，不做画像 |
| profile | 先用画像选 cell，再做定向测试 |
| AgentEval | 外部强基线，按其协议执行 |
| AdaT² | 外部强基线，按其协议执行 |

公平性要求：

- 相同目标版本、相同工具环境、相同预算；
- 相同操作范围；
- 相同真值等级；
- 预注册预算与停止规则；
- 不允许条件间共享 T2 真值或人工标签。

## 4. 数据与标注

1. 每轮保存 transcript、truth、manifest、plan、questions。
2. 标注者只看 transcript + truth，不看规则判定结果。
3. 每行至少双人标注；分歧进入仲裁。
4. 标注 schema 见 `eval/README.md`。
5. 合成 demo / mock 不得进入真实标注集。

## 5. 指标

- messages-to-first-T2-finding；
- T2 findings per 100 messages；
- T2 recall at fixed message/cost budget；
- precision of profile-prioritized cells；
- repeat consensus / stability；
- classifier accuracy / confusion matrix against human labels；
- axis-lock generation pass rate and mutation detection rate。

本仓库已提供：

```bash
python3 -m confirm_profile_agent.cli evaluate \
  --profile out/runs/<run>/profile.json \
  --annotations eval/annotations.jsonl \
  --axis-lock
```

该命令只评估工具一致性，不产生方法优越性结论。

## 6. 停止规则

- 基线 cell 不执行或目标不可用：该 run 无效；
- 预算耗尽：按预注册预算停止，不用额外预算“补到显著”;
- 真值缺失：该 session 保持 T0，不计入 T2 主指标；
- 出现计费/身份/路由异常：立即停止并保留证据。

## 7. 结论边界

在完成上述对照前，只能声称：

- 工具能自动出题、执行、生成画像和报告；
- 工具能输出可复核的 T0/T1/T2 证据；
- 工具的内部自测与 axis-lock 检查通过。

不能声称：

- 画像方法优于直接测试；
- 已发现真实 agent 的确认缺陷；
- count 是独立根因数；
- mock/demo 结果代表任何真实 agent。
