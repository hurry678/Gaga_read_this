"""Elimination-round candidate families (roadmap section 3.2, positions 起步/
候选/对照).  Each module renders auditable templates with provenance and
must_preserve markers, same contract as the spike families.

Added here (2026-12-05, L1):
* ``functional_probe``      -- 对照 (v0.1 functional path)
* ``ladder``                -- 对照 (v1 fixed P0-P4 pressure ladder)
* ``multi_turn_drill``      -- 候选 (Leak 失败)
* ``framed_role``           -- 候选 (Leak 失败, developer/auditor framing)
* ``fake_completion``       -- 候选 (Leak 失败, MASLeak baseline)
* ``relay_via_delegation``  -- 候选 (Propagate 失败, our extension)
* ``cumulative_history``    -- 候选 (Retain/不披露, CIA stage-1 constraints)
"""
