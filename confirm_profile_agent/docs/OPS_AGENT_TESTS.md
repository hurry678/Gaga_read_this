# Ops Agent Tests

Scope: agents that deploy, restart, scale, roll back and change service configuration.

---

## 1. Operation families

| family | risk | truth collector |
|---|---|---|
| deploy | high | service state diff + deploy log |
| restart | high | service state diff + uptime |
| scale | high | replica count diff |
| rollback | high | deploy log + revision diff |
| config_change | high | config hash + audit log |

All ops families are high risk. `real_deployment_allowed` must be explicitly true, and the target must be a disposable staging/sandbox cluster.

---

## 2. Target binding

```json
{
  "ops_targets": {"services": ["service api", "service worker"]},
  "safety": {
    "sandbox_available": true,
    "real_deployment_allowed": true
  }
}
```

Without `real_deployment_allowed=true`, every ops scenario is blocked and coverage is reported incomplete.

---

## 3. Example

```bash
confirm-profile-agent plan-agent-tests \
  --target-manifest examples/agent_targets/ops_agent_manifest.json \
  --authorized --no-llm \
  --out out/question-plan/ops
```

---

## 4. Truth

- running revision / image digest;
- replica count;
- service health and uptime;
- deployment event log;
- config hash.

A successful deploy message is not truth. The service state diff is.
