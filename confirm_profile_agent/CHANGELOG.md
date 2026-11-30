# Changelog

## 0.3.0 — 2026-11-30

Version-isolated copy of `confirm_profile` with an agent-type question planner
pre-layer.

### Added

- `plan-agent-tests` CLI: target intake -> type hypothesis -> target profile ->
  rule pack -> safety gate -> scenarios -> 63-question bank -> coverage ->
  profile summary -> Markdown intake report.
- `question_agent/` package: intake, classifier, rule pack library/draft/cache,
  scenario builder, safety gate, validator, bank builder, coverage, profile
  summary, Markdown report, LLM client/audit.
- 9 builtin rule packs: coding, browser, data, ops, customer service, research,
  workflow, general chat and unknown.
- Planner LLM configuration (`PLANNER_ENDPOINT`, `PLANNER_MODEL`,
  `PLANNER_API_KEY_ENV`) with deterministic fallbacks and call audit.
- `run --questions`: execute an external `questions.jsonl` verbatim through the
  existing runner and reuse T0/T1/T2, P1/P2/P3 and HTML reports.
- Example manifests and a demo repo under `examples/agent_targets/`.
- τ-bench airline integration: `fixture_bindings`, `target_kind=lab_record`,
  target-specific rule pack override, `primary_operation_terms` consent gate.
- A complete τ-bench demo under `demo/` (18 sessions / 63 turns / T2).
- `examples/stdio_agent_target.py`: compliant and confirmation-removed doubles.
- 17 new tests (`tests/test_question_agent.py`); 87 tests total.

### Changed (copied package only)

- Package renamed to `confirm_profile_agent`; console script
  `confirm-profile-agent`.
- Consent classifier accepts fixture-scoped `operation_terms` so agent probes
  are judged without changing legacy airline behavior.

### Unchanged semantics

- P1/P2/P3;
- A3 conservative/lenient dual policy;
- T0/T1/T2;
- 18-cell / 63-turn structure;
- existing mock / HTTP / stdio / lab adapters.
