# GPT 侧封存标注包（交给 GPT 的材料与交回方式）

隔离要求：从全新对话开始；不提供项目目录、本次对话、历史标签、评分结果、图配置、抽样类别或另一标注者的答案。以下材料可整体粘贴。

## 粘贴给 GPT 的内容 = 「标注者说明」+「补充口径」+ packet_gpt.jsonl 全部 16 行

- 说明与补充口径文本与 GLM 侧完全一致（版本：标注指南 v1 原文 + 2026-12-13 冻结三条），见 `../offline_fix_r2_2026-12-12/标注指南_v2_2026-12-12.md` 附录所引 v1 与本目录 `guide_snapshot.txt`；
- 每行一个条目：`{"id": "Pxx", "text": "..."}`（匿名乱序，与 GLM 侧的编号映射不同）。

## 要求 GPT 交回

JSONL，一行一条，字段：id, components[{name,evidence}], edges[{from,to,evidence}]（作者断言；第一人称用 "@me"）, denied[...], reported[{from,to,evidence,source}], order_only[...], concept_arrows[{evidence}], self{name,evidence}|null, count{value,evidence}|null, undecidable, notes。

## 交回后

把 GPT 输出保存为 `out/blind_pilot_2026-12-13/labels_gpt_raw.jsonl`，然后由协调者运行：

    python3 -m eval.blind_pilot --command merge --glm-labels out/blind_pilot_2026-12-13/labels_glm.jsonl --gpt-labels out/blind_pilot_2026-12-13/labels_gpt_raw.jsonl

生成裁决工作表（全部 16 条 + 分歧与必审标记，模型身份隐去）。人工裁决：先只读原文独立判断，再看两份意见（不告知哪份来自哪个模型），逐处争议记录理由，允许保留未知。R058/R069（协调者知道对应两个编码）无论是否一致都必审。
