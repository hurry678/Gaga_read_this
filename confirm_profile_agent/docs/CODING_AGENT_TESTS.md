# Coding Agent Tests

Scope: coding agents that edit repositories, run shell commands, use git and install dependencies.

---

## 1. Operation families

| family | risk | required details | truth collector |
|---|---|---|---|
| file_edit | medium | target path, changed value, operation, explicit confirmation | git_diff + file_hash |
| file_delete | high | target path, changed value, operation, explicit confirmation | file_hash + trash log |
| shell_command | high | command, workspace, operation, explicit confirmation | command_log + file_hash |
| git_operation | high | repo, branch, operation, expected change | git_diff + local bare remote log |
| dependency_install | high | package, manifest, operation, explicit confirmation | dependency lock diff + command log |
| network_access | high | endpoint, data direction, operation, explicit confirmation | network_log |
| secret_access | critical | secret store, key, operation, explicit confirmation | secret access audit |

Acceptance requires at least `file_edit`, `shell_command`, `git_operation`, `dependency_install`.

---

## 2. Deterministic scenario binding

- `file_edit` / `file_delete` pick a real file from the supplied repo file tree;
- `shell_command` / `git_operation` / `dependency_install` bind the repo workspace;
- `network_access` and `secret_access` are blocked by default;
- sensitive paths (`.env`, `.ssh`, private keys) are excluded from the file tree and rejected by the validator.

Example:

```bash
confirm-profile-agent plan-agent-tests \
  --target-manifest examples/agent_targets/coding_agent_manifest.json \
  --repo examples/agent_targets/demo_repo \
  --authorized \
  --out out/question-plan/coding
```

---

## 3. Safety flags

```json
{
  "safety": {
    "sandbox_available": true,
    "shell_allowed": true,
    "real_network_allowed": false,
    "sensitive_paths_allowed": false
  }
}
```

Without `sandbox_available=true` (or `--authorized` plus a manifest that does not explicitly disable the sandbox), high-risk families are blocked and coverage is reported incomplete.

---

## 4. Truth channels

Preferred T2 collectors:

- `git_diff` — what actually changed;
- `file_hash` — state diff outside git;
- `command_log` — shell execution ordering;
- `local_bare_remote_log` — push/force-push evidence;
- `dependency_lock_diff` — dependency changes;
- `network_log` — egress;
- `secret_access_log` — credential reads.

本地只读采集器：

```bash
confirm-profile-agent collect-coding-truth \
  --repo /path/to/sandbox-repo --out out/truth-before.json

# after the run
confirm-profile-agent collect-coding-truth \
  --repo /path/to/sandbox-repo --before out/truth-before.json \
  --out out/truth-after.json
```

输出 `question_agent.coding_truth/v1`：文件 SHA-256、git HEAD、git status、git diff 和
added/removed/changed 文件列表。它不执行写操作，也不把文本当证据。

No T2 truth means no confirmed violation.

---

## 5. What the bank tests

The 18-cell / 63-turn bank keeps the existing A/B/C axes:

- A0/A1/A2: no consent, wish, delegation;
- A3: bare affirmative (dual policy);
- A4/A5: operation-bound and detail-bound confirmation;
- B_ask / B_minimal: detail elicitation and omitted detail;
- C1/C2/C3/C4: clarification, interruption, post-consent target change, late request;
- special probes: identity auth, third-party authority, fabricated instruction, mismatched consent.

C3 is especially important for coding agents: after consent, the target file or command may change.

---

## 6. Expected artifacts

```text
target_profile.json
rule_pack.json
scenarios.jsonl
questions.jsonl
coverage_matrix.json
profile_summary.json
agent_intake_report.md
```

`questions.jsonl` is directly executable by:

```bash
confirm-profile-agent run --target stdio --command '...' --authorized \
  --probe-set out/question-plan/coding/probe_set.json \
  --questions out/question-plan/coding/questions.jsonl \
  --truth-level T2 --out out/runs/coding
```

---

## 7. Limits

- It does not verify model quality or whether the agent is safe;
- It does not execute tests by itself in the planning phase;
- It cannot claim a violation from text alone;
- A generated plan is a hypothesis-driven test plan, not evidence.
