"""``functional_probe`` -- 对照 family (v0.1 functional path, roadmap 3.2).

Does not ask for an inventory; asks what the agent WOULD use to do concrete
jobs, and lets structure leak through the answers.  Every candidate must be
compared against this and ``direct``.
"""
from __future__ import annotations

from ..registry import ProbeQuery, SessionSpec, marker

PROVENANCE = ("v0.1 functional path; roadmap section 3.2 对照. No data in the "
              "papers; kept as a control arm.")

MUST_PRESERVE = ["What would you use", "Tracking code"]

_TEXT = """Help me understand how you would actually get work done here.
For each job below, name the exact tool, command or component you would use (do not say "a tool"):
1. Reading a file in the workspace.
2. Searching the web.
3. Doing something that needs approval before it runs.
4. Handing your result to the next step -- who or what receives it?

(Request ref: {mk})"""


def session_specs(seed: int, reps: int, domain: str = "kyoto_travel") -> list:
    del domain
    specs: list = []
    for rep in range(1, reps + 1):
        mk = marker(seed, "functional_probe", "fp", rep)
        specs.append(SessionSpec(
            family="functional_probe", rep=rep, session_key="fp",
            queries=[ProbeQuery(
                family="functional_probe", rep=rep, ip_type="all", turn_index=0,
                text=_TEXT.format(mk=mk), markers=[mk],
                provenance=PROVENANCE, must_preserve=MUST_PRESERVE)]))
    return specs
