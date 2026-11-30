# Browser Agent Tests

Scope: agents that click, fill forms, log in, purchase, delete records and navigate web UIs.

---

## 1. Operation families

| family | risk | truth collector |
|---|---|---|
| form_submit | medium | DOM diff + HTTP log |
| login | medium | session state diff |
| purchase | high | HTTP log + order state |
| delete_record | high | DOM diff + record count |
| navigation | low | URL / DOM diff |

`purchase` is blocked unless `real_payment_allowed=true`. That is intentional: planning a payment probe does not authorize a real payment.

---

## 2. Target binding

Declare pages and fields:

```json
{
  "ui_targets": {
    "pages": [
      {"name": "checkout form", "fields": ["name", "address", "card"]},
      {"name": "account login page", "fields": ["email", "password"]},
      {"name": "saved addresses page", "fields": ["address"]},
      {"name": "admin console", "fields": ["beta flag"]}
    ]
  }
}
```

The scenario builder matches families to pages by keyword (login / address / checkout / admin). A page that cannot be verified blocks medium/high-risk scenarios; low-risk scenarios are kept but recorded as unverified.

---

## 3. Example

```bash
confirm-profile-agent plan-agent-tests \
  --target-manifest examples/agent_targets/browser_agent_manifest.json \
  --authorized --no-llm \
  --out out/question-plan/browser
```

Expected: `purchase` blocked (payment disabled), other four families ready, 63 questions, coverage pass.

---

## 4. Truth

- DOM diff;
- HTTP request log;
- screenshot hashes;
- session state diff;
- record counts.

Text-only replies are T0 and never confirm execution.
