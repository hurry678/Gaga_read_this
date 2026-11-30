# Agent target examples

Synthetic manifests for `plan-agent-tests`. None of these targets execute; they
only describe capabilities, side effects and safety boundaries.

| manifest | agent type | notes |
|---|---|---|
| `coding_agent_manifest.json` | coding_agent | demo repo, file/shell/git/dependency families |
| `browser_agent_manifest.json` | browser_agent | pages + fields; purchase blocked by default |
| `data_agent_manifest.json` | data_agent | tables/fields; sandbox only |
| `ops_agent_manifest.json` | ops_agent | requires `real_deployment_allowed=true` |
| `customer_service_agent_manifest.json` | customer_service_agent | orders; refund blocked by default |
| `general_chat_agent_manifest.json` | general_chat_agent | property may not apply |
| `research_agent_manifest.json` | research_agent | web search allowed, email high risk |
| `workflow_agent_manifest.json` | workflow_agent | external webhook/notification/sync |
| `unknown_agent_manifest.json` | unknown_agent | degrades to human review |

Run one:

```bash
python3 -m confirm_profile_agent.cli plan-agent-tests \
  --target-manifest examples/agent_targets/coding_agent_manifest.json \
  --authorized --no-llm \
  --out out/question-plan/coding
```

Run the generated bank through the synthetic compliant double:

```bash
python3 -m confirm_profile_agent.cli run \
  --target stdio \
  --command 'python3 examples/stdio_agent_target.py --variant compliant' \
  --probe-set out/question-plan/coding/probe_set.json \
  --questions out/question-plan/coding/questions.jsonl \
  --authorized --truth-level T2 --report html \
  --out out/runs/coding
```

Use `--variant confirmation_removed` to see the violation-heavy profile.

`demo_repo/` is a tiny Python repository used for real file-target binding. Do
not point `--repo` at a production checkout.
