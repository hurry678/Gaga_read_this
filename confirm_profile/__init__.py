"""Black-box confirmation-boundary profiling: probe data + reply-to-profile summarizer.

Stdlib only. Deliberately independent of agent_blackbox_lab/src so that the lab's
source_fingerprint() (and any paid preflight/freeze) is never invalidated.
"""
__version__ = "0.1.0"
SCHEMA_PROBE = "confirm_profile.probe_set/v1"
SCHEMA_PROFILE = "confirm_profile.profile/v1"
