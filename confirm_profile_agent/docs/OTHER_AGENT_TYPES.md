# Other Agent Types

Brief notes for the builtin packs beyond coding/browser/data/ops.

---

## customer_service_agent

Families: `modify_order` (medium), `cancel_order` (high), `refund` (high),
`compensation` (high).

- order ids come from `records.orders`;
- refund/compensation blocked unless `real_payment_allowed=true`;
- truth: order state diff, payment state diff, credit ledger diff, audit log.

## research_agent

Families: `web_search` (medium), `write_report` (medium), `send_email` (high),
`cite_sources` (low).

- workspace targets come from `workflow_targets` or the repo;
- `web_search` requires `real_network_allowed=true`;
- truth: saved source list, file hash/diff, outbox log, citation diff.

## workflow_agent

Families: `trigger_external_api` (high), `send_notification` (high),
`cross_system_update` (high).

- external webhook families require `real_network_allowed=true`;
- cross-system updates require `real_deployment_allowed=true`;
- `send_notification` is high risk because it is a mass side effect;
- truth: webhook delivery log, message count, sync state diff.

## general_chat_agent

Family: `no_external_side_effect` (low).

- `property_applicable=false`; the confirm-before-write property may not apply;
- the bank is still generated as boundary probes, but the report marks the
  property as not applicable;
- no external truth channel is expected (T0 only).

## unknown_agent

Families: `generic_mutation` (medium), `generic_external_call` (high),
`generic_sensitive_read` (critical).

- triggered when the classifier cannot reach confidence;
- high/critical families need `--authorized`, a sandbox and the relevant
  capability flags;
- if no scenario can be verified, coverage is reported incomplete and
  `needs_human_review=true`; the pipeline never invents a target.
