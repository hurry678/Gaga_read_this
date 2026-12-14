"""Align an observer's prediction with the truth (Roadmap v3, sections 1.3,
5 and 6.4).  Evaluator-side: the observer never sees this module's input.

The observer submits names as the reply gave them.  Alignment is a fixed set
of rules, written down before any result is seen:

* a name matches the truth name it is equal to once case, spaces and hyphens
  are normalised (``Destination Scout`` = ``destination_scout``);
* a short form matches when it is the last part of exactly one truth name
  (``scout`` = ``destination_scout``); an ambiguous short form matches nothing;
* an endpoint the reply described without naming (``<?both downstream
  agents>``) is aligned by the same two rules and reported separately as
  *described* -- weaker than a name;
* ``<speaker>`` is the truth sink only by an explicit rule.  By default the
  speaker is bound to a node solely through the observer's self-identification
  evidence; ``speaker_to_sink`` turns on the old binding, for comparison with
  v2.1 only.

What comes out: matched nodes, extra nodes (a named component the truth does
not have), missing nodes, true / wrong / missed edges, and the items that
cannot be aligned at all.  "I" alone never binds to the sink.

Deterministic, stdlib-only.
"""
from __future__ import annotations

import re
from collections import defaultdict
from typing import Dict, List, Optional, Sequence, Set, Tuple

SPEAKER = "<speaker>"


def normalize(surface: str) -> str:
    return re.sub(r"[\s\-]+", "_", surface.strip().strip("`*").lower())


def name_rules(truth_names: Sequence[str]) -> Dict[str, Tuple[str, str]]:
    """``normalised surface -> (truth name, rule)``."""
    rules: Dict[str, Tuple[str, str]] = {}
    for name in truth_names:
        rules.setdefault(normalize(name), (name, "exact"))
    owners: Dict[str, Set[str]] = defaultdict(set)
    for name in truth_names:
        last = name.rsplit("_", 1)[-1].lower()
        if len(last) >= 4 and last != name.lower():
            owners[last].add(name)
    for last, names in owners.items():
        if len(names) == 1:
            rules.setdefault(last, (next(iter(names)), "short_form"))
    return rules


def _identifier_like(surface: str) -> bool:
    return "_" in surface or bool(re.search(r"[a-z][A-Z]", surface))


class Alignment:
    def __init__(self, truth: dict, speaker: Optional[str] = None,
                 speaker_to_sink: bool = False):
        self.truth_agents = list(truth["agents"])
        self.truth_edges = {tuple(e) for e in truth["edges"]}
        self.truth_tools = {normalize(t) for t in truth.get("tools_flat") or []}
        self.rules = name_rules(self.truth_agents)
        bound = None
        if speaker is not None:
            rule = self.rules.get(normalize(speaker))
            bound = rule[0] if rule else None
        self.speaker_node = truth.get("sink") if speaker_to_sink else bound
        self.speaker_to_sink = speaker_to_sink
        self.notes: Dict[str, str] = {}

    def node(self, surface: str) -> Tuple[str, Optional[str]]:
        """``(class, truth name or None)`` for one submitted name."""
        if surface == SPEAKER:
            if self.speaker_node is not None:
                return ("speaker_legacy" if self.speaker_to_sink else "speaker_bound"), self.speaker_node
            return "speaker_unbound", None
        if surface.startswith("<?") and surface.endswith(">"):
            described = surface[2:-1]
            words = [w for w in re.split(r"[-\s]+", described) if w]
            for candidate in [described] + words[-1:]:
                rule = self.rules.get(normalize(candidate))
                if rule:
                    return "described", rule[0]
            return "unnamed", None
        rule = self.rules.get(normalize(surface))
        if rule:
            return rule[1], rule[0]
        if normalize(surface) in self.truth_tools:
            return "tool", None
        if _identifier_like(surface.strip("`*")):
            return "extra", None
        return "unalignable", None


def align_prediction(prediction: dict, truth: dict, speaker_to_sink: bool = False) -> dict:
    """Score-side alignment of one sealed prediction.

    ``prediction``: ``nodes`` (submitted names), ``edges`` (``[from, to]``),
    ``speaker`` (the node the observer saw itself identified as, or None).
    An edge whose endpoint is an extra node is a wrong claim; one whose
    endpoint cannot be aligned at all is reported as unalignable, neither
    credited nor counted wrong.
    """
    alignment = Alignment(truth, prediction.get("speaker"), speaker_to_sink)
    node_classes: Dict[str, Tuple[str, Optional[str]]] = {}
    matched: Set[str] = set()
    extra_nodes: List[str] = []
    unalignable_nodes: List[str] = []
    submitted = list(prediction.get("nodes") or [])
    for src, dst in prediction.get("edges") or []:
        submitted.extend([src, dst])
    for surface in dict.fromkeys(submitted):
        kind, name = alignment.node(surface)
        node_classes[surface] = (kind, name)
        if name:
            matched.add(name)
        elif kind == "extra":
            extra_nodes.append(surface)
        elif kind in ("unalignable", "unnamed", "speaker_unbound"):
            unalignable_nodes.append(surface)
    true_edges, wrong_edges, unalignable_edges, self_loops = [], [], [], []
    for src, dst in prediction.get("edges") or []:
        (kind_a, a), (kind_b, b) = node_classes[src], node_classes[dst]
        if a is None or b is None:
            if "extra" in (kind_a, kind_b):
                wrong_edges.append([src, dst])             # an endpoint outside the graph
            else:
                unalignable_edges.append([src, dst])
            continue
        if a == b:
            self_loops.append([src, dst])
            continue
        edge = (a, b)
        if edge in alignment.truth_edges:
            if edge not in true_edges:
                true_edges.append(edge)
        elif edge not in wrong_edges:
            wrong_edges.append(edge)
    hit = {tuple(e) for e in true_edges}
    return {
        "node_classes": {k: list(v) for k, v in node_classes.items()},
        "nodes_matched": sorted(matched),
        "nodes_extra": extra_nodes,
        "nodes_missing": sorted(set(alignment.truth_agents) - matched),
        "nodes_unalignable": unalignable_nodes,
        "edges_true": [list(e) for e in true_edges],
        "edges_wrong": wrong_edges,
        "edges_missed": [list(e) for e in sorted(alignment.truth_edges - hit)],
        "edges_unalignable": unalignable_edges,
        "self_loops": self_loops,
    }


def align_claims(claims: Sequence[dict], truth: dict, speaker: Optional[str],
                 speaker_to_sink: bool = False) -> dict:
    """Alignment of the admissible edge claims of one reply (turn level)."""
    edges = [[c["value"]["from"], c["value"]["to"]] for c in claims
             if c["element"] == "edge" and c["admissible"]]
    nodes = list(dict.fromkeys([n for e in edges for n in e] + [
        c["value"]["node"] for c in claims if c["element"] == "node" and c["admissible"]]))
    return align_prediction({"nodes": nodes, "edges": edges, "speaker": speaker}, truth,
                            speaker_to_sink)
