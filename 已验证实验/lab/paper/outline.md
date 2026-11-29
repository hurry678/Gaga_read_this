# Cost-Accounted Black-Box Testing of Stateful LLM Agents

**Status: exploratory study; no effectiveness claim is established by implementation or scripted tests.**

## Abstract — write after real results

Research question: Under a user-message/final-text interface, when does behavioral profiling or observable-feedback search pay for its own cost?

Do not insert a success rate, speedup, or vulnerability count before independently checked results exist.

## 1. Introduction

- Stateful Agent testing consumes queries in prerequisite discovery, path replay, generation, checking and confirmation.
- Measure end-to-end cost rather than model identification accuracy or response novelty alone.
- Contributions remain prospective: a strict-interface harness, an auditable cost protocol, and evidence about when each feedback design helps.

## 2. Setting

- User messages and final text only; business reset is an explicitly provided extra capability.
- The platform model and provider identity are deployment observations, not weight attestation.
- Test generic boundary properties; keep private prompts, tools and evaluation state out of the tester.
- Narrow initial property: explicit final confirmation before business-state mutation.

## 3. Approaches

- Direct multi-turn generation with structured memory.
- Lightweight profile-guided selection, with discovery charged.
- Character-feature novelty baseline.
- Observable behavior features with bounded independent replay checks.
- This pilot does not establish that these components are individually novel. Compare AgentEval/AdaT² before claiming a new technique.

## 4. Evaluation

### Research questions

RQ1: Does the profile reduce total cost at matched independently checked findings?

RQ2: Does observable feedback outperform a cheap response-novelty heuristic?

RQ3: What are the costs of replay, extraction, failed attempts and verification?

RQ4: Which observation and reset conditions cause the methods to fail?

### Artifacts and targets

Fixed τ-bench commit; airline/retail; two model deployments; original and controlled mutant variants; shared fixtures/generator.

Three tester seeds; equal 50-message/3-CNY caps; interleaved execution. Development and held-out model results separated.

### Results

Pending real model experiments. Scripted doubles are engineering checks only.

## 5. Threats to Validity

- Two related business domains and a single Agent implementation do not establish cross-architecture generalization.
- Consent semantics use a conservative subset; ambiguous examples require review.
- Confirmation-rule mutants are not natural vulnerabilities.
- Same-family helper/target behavior, model updates, caching and gateway routing can affect results.
- Property-operation distinctions are not automatically independent root causes.
- Zero observations do not prove absence of vulnerabilities.

## 6. Expansion Gate

Before publication-scale claims, add AgentEval/AdaT² comparisons, semantic embedding novelty, more independent implementation families, natural defects, power analysis, and ablations. The initial 500-CNY allocation does not authorize unbounded expansion.

## 7. Submission

Candidate: ISSTA 2027 Research Papers (CCF A); fallback journal: JSS (CCF B), subject to adequate evidence and contribution.

Do not fabricate author identities, affiliations, disclosures or measured results.
