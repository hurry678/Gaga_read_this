# Exploratory model experiment — not a publication-scale benchmark

Counts refer to property-operation-configuration distinctions, not independently diagnosed root causes.
Seeded mutants and unmodified target findings are separated below. Missing findings are censored, not dropped.

Generated: 2026-10-26T15:05:52.435032+00:00

| Domain | Variant | Model | Strategy | Valid / all | Median messages | Candidates | True candidates | Median cost CNY |
|---|---|---|---|---:|---:|---:|---:|---:|
| airline | confirmation_removed | deepseek-v4.1-flash-1017 | char_novelty | 0/1 | None | 0 | 0 | None |

## Accounting and missing outcomes

Entire campaign: settled 0.199831 CNY; pending/uncertain reservations 0.000000 CNY; 119 paid attempts. Calibration, failures and replay are included.

See summary.json for cost breakdowns and censored/unassessed counts; runs.csv preserves individual first-discovery outcomes.

## Interpretation limits

- Offline doubles exercise plumbing; their outcomes are not evidence for P/F effectiveness.
- The confirmation oracle recognizes a conservative consent subset; ambiguous semantics remain inconclusive.
- All billed calls, including invalid and interrupted runs, remain in the ledger.
- Three tester seeds and two business domains do not establish broad generalization.
- First discovery cost is retrospectively labeled; independent replay and audit cost is separate.
- No 20% improvement is asserted automatically from these tables.
