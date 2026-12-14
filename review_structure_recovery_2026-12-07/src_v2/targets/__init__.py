"""Target adapters for structure_recovery (roadmap section 2 skeleton).

``base`` and ``openai_compat`` are version-isolated copies of the v0.1
adapters (``structure_profile_t0/targets/``), per the version-isolation
convention: copied, never imported across projects.  They only transport
messages; every reply is T0 text and never counts as evidence of execution.
"""
