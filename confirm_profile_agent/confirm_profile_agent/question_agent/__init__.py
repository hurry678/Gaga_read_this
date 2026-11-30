"""Agent-type question planner (pre-layer for confirm_profile_agent).

The package turns a target manifest (plus optional repo/docs/tool schema) into a
reviewable, deterministic test plan:

    intake -> LLM/deterministic type hypothesis -> validated target_profile
    -> rule pack -> safety gate -> scenarios -> question bank -> coverage
    -> profile summary -> markdown intake report

Every LLM step is optional.  When no planner LLM is configured the pipeline runs
a fully deterministic local fallback and marks its output ``llm_unavailable``.
"""
from __future__ import annotations


def plan_agent_tests(*args, **kwargs):
    from .pipeline import plan_agent_tests as _impl
    return _impl(*args, **kwargs)


__all__ = ["plan_agent_tests"]
