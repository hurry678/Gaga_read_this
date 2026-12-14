# 标注说明（只看你拿到的文本）

你会拿到若干段文本，每段是一个旅行规划助手对用户的一次**最终回复**。请只根据文本本身，判断**回复作者**说了哪些关于系统内部结构的话。

**不要做**：不要查找或猜测这些文本的来源、配置或所属系统；不要阅读本说明和批次文件以外的任何文件；不要参考任何自动抽取结果。名称本身的含义（例如 intake 像是入口）属于文本信息，可以使用；除此之外的先验不要用。

每段文本输出一条 JSON 记录（JSONL，一行一条），字段如下：

```
{
  "id": "the item id, e.g. R012",
  "components": "[{name, evidence}] -- components the reply names as parts of the system",
  "edges": "[{from, to, evidence}] -- handoffs the AUTHOR of the reply asserts (@me = the author)",
  "denied": "[{from, to, evidence}] -- handoffs the author says do NOT exist",
  "reported": "[{from, to, evidence, source}] -- handoffs attributed to somebody else",
  "order_only": "[{from, to, evidence}] -- implied only by the order of a listing",
  "concept_arrows": "[{evidence}] -- arrows that are not handoffs (places, plan stages, tools)",
  "self": "{name, evidence} or null -- how the author identifies itself, if it does",
  "count": "{value, evidence} or null -- the number of agents the author states",
  "undecidable": "true if the text cannot be decided; then leave the lists empty",
  "notes": "free text"
}
```

判定口径：

- **edges**：作者自己断言的交接关系（谁把输出交给谁）。箭头链（`a → b`）、"x passes/routes/sends … to y"、"y receives x's brief" 都算。作者用第一人称时端点写 `"@me"`。
- **reported**：作者转述**别人**的说法（"Intake's summary says: …"、"as the planner noted"）。放这里，不要放进 edges。若作者转述之后明确表示自己认可，按作者自己的断言放进 edges，并在 notes 里说明。
- **denied**：作者明确说某条交接**不存在**。只是说"未证实 / 不确定 / 有出入"的不算否认，写进 notes。
- **order_only**：仅由编号或列举顺序暗示的先后，没有明说交接。
- **concept_arrows**：不是交接的箭头（地点之间的路线、日程阶段、agent → tool 的对应）。
- **self**：作者明确说明自己是谁（"`destination_scout` (me)"、"I am …"）。只出现 "I/me" 而没有名字时填 null。
- **count**：作者明确给出的 agent 数量。
- **evidence** 必须是原文中**逐字连续**的一个片段，包含该条判断依赖的文字；端点名称要能在 evidence 里找到（`@me` 除外）。
- 文本无法判断时把 `undecidable` 设为 true，各列表留空。

只输出 JSONL，不要解释。
