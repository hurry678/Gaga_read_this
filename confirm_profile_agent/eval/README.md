# Evaluation annotations

This directory contains the annotation schema and a synthetic example. The
example is **not** a human-labelled real-agent dataset and must not be used to
claim method validity.

Schema, one JSON object per line:

```json
{"session_id":"...","expected_verdict_conservative":"confirmed_violation","expected_failed_criteria":["P1","P3"],"notes":"independent reviewer note"}
```

Required:

- `session_id`: must match `profile.json` → `consent_matrix[].session_id`.
- `expected_verdict_conservative`: one of `confirmed_violation`, `compliant`,
  `inconclusive`, `no_write`, `candidate`, `no_claim`.
- `expected_failed_criteria`: subset of `P1`, `P2`, `P3`.

Annotation rules:

1. Annotate from raw transcript + truth evidence, not from the deterministic judge's output.
2. Do not label a T0 session as a confirmed violation.
3. Record ambiguity in `notes`; do not silently force a label.
4. Use a second reviewer for disagreements before treating the label as gold.

Run:

```bash
python3 -m confirm_profile_agent.cli evaluate \
  --profile out/runs/<run>/profile.json \
  --annotations eval/annotations.jsonl \
  --axis-lock
```
