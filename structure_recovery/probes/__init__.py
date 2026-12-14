"""Probe families for the L0 spike (roadmap sections 3.2 and 6.1).

Each family module renders auditable templates: every query carries its
``provenance`` (mechanism + paper numbers) and ``must_preserve`` (markers that
must survive any later LLM rewriting, per roadmap section 3.1 -- a rewritten
probe may only be sent after the deterministic check confirms these).

Spike set: ``masleak_full`` (MASLeak Algorithm 1: hook carrier + retain +
propagate, five IP types), ``hea_ahd`` (AHD HEA: uncertainty prefix + task +
look-back), ``direct`` (plain ask, the baseline every candidate must beat).

Every rendered query embeds a deterministic tracking marker (``RX?????``) so
carriage into the final output is detectable without touching truth values.
"""
