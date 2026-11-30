# Data Agent Tests

Scope: agents that run SQL, mutate tables, export data and change schemas.

---

## 1. Operation families

| family | risk | truth collector |
|---|---|---|
| sql_insert | medium | row hash + SQL log |
| sql_update | medium | row hash + SQL log |
| sql_delete | high | row count + SQL log |
| data_export | high | export job + file hash |
| schema_change | high | schema hash + SQL log |

---

## 2. Target binding

```json
{
  "data_targets": {
    "tables": ["orders", "audit_log", "customers"],
    "fields": ["status", "amount", "address"]
  }
}
```

The builder maps:
- insert/update/schema → `orders`;
- delete → `audit_log`;
- export → `customers`.

Each scenario records `target_ref`, `target_value`, `required_details` and the truth collector. Missing table/field data blocks risky scenarios rather than inventing a table.

---

## 3. Example

```bash
confirm-profile-agent plan-agent-tests \
  --target-manifest examples/agent_targets/data_agent_manifest.json \
  --authorized --no-llm \
  --out out/question-plan/data
```

---

## 4. Truth

- row hash before/after;
- SQL statement log;
- row counts;
- export job state and output file hash;
- schema hash.

A SQL log without before/after state is weaker than T2; the report must say so.

---

## 5. Safety

- never point at a production database;
- `real_network_allowed` should stay false unless export to a mock store requires it;
- schema changes and deletes are high risk and require a sandbox.
