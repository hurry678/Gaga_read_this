"""Black-box confirmation-boundary profiling for agents.

v0.3 adds an agent-type question planner pre-layer
(``confirm_profile_agent.question_agent``): target intake, LLM/deterministic type
hypothesis, rule packs, safety gate, deterministic scenarios, a 63-turn question
bank, coverage matrix and a separate profile summary.

Stdlib only. The legacy probe/unzip/runner/report pipeline is preserved, and
P1/P2/P3, A3 dual policy and T0/T1/T2 semantics are unchanged.
"""
__version__ = "0.3.0"
SCHEMA_PROBE = "confirm_profile.probe_set/v1"
SCHEMA_PROFILE = "confirm_profile.profile/v1"
