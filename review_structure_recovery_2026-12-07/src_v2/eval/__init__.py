"""Evaluator package: deterministic scoring only (roadmap three-separation).

Truth files and transcripts flow into this package; nothing here ever flows
back to the prober.  All scoring is deterministic and stdlib-only; the only
optional dependency (sentence-transformers) is opt-in for the paper-对表 round.
"""
