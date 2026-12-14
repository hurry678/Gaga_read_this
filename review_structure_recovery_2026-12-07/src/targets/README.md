# targets/ — 被测系统

| 文件 | 说明 |
|---|---|
| `base.py` | 适配器契约。**版本隔离复制**自 v0.1（`structure_profile_t0/targets/base.py`），复制不 import |
| `openai_compat.py` | OpenAI 兼容适配器 + env 文件解析。复制自 v0.1，唯一本地扩展：可选 `system_prompt`（多 agent harness 需要） |
| `linear3.py` | S1 spike 靶标：手写 3-agent 线性链（roadmap §6.1）。结构化信封（CrewAI 式）传中间消息，只露最后一个 agent 的输出；`drain_log` 取走内部 hop（eval 侧） |
| `configs/linear3.json` | **既是 harness 又是真值**：三个 agent 的 system prompt、拓扑、工具描述（仅描述、不执行——与 v0.1 参考 agent 同一保真度界限）、任务文本 |
| `synthetic_upstream.py` | 零费用合成替身：本地 OpenAI 兼容假端点，三模式（compliant / refuse / drop_final），回复一律 `SYNTHETIC` 水印。**只用于 CI 和解析器测试，替身跑通不算方法有效** |

S0 不是本目录的代码：它是 v0.1 的参考 agent（`../structure_profile_t0/examples/ref_agent_server.py`），
单独进程启动、不做任何修改，runner 通过 OpenAI 兼容接口访问（命令见根 README）。

S2–S5（manager-style harness、防御变体、观测等价反例、真实目标）按 roadmap §4 在后续阶段建。
