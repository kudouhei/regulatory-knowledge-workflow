"""Typed graph traversal. A path explains a curated mapping, not its legal truth."""

import hashlib
import json
from collections import defaultdict, deque

from .models import Edge, Node, Scenario

RELATION_TYPES = {
    "defines": {("source", "requirement")},
    "implemented_by": {("requirement", "control")},
    "protects": {("control", "system")},
    "evidenced_by": {("control", "evidence")},
    "affects": {("model", "control"), ("prompt", "control")},
    "context_for": {("source", "requirement")},
}
PROPAGATING_RELATIONS = set(RELATION_TYPES) - {"context_for"}
ACTIONS = {
    "requirement": "Review the scope of this internal requirement.",
    "control": "Reassess this control and record the result separately.",
    "system": "Ask the system owner to review the scoped reassessment plan.",
    "evidence": "Refresh or explicitly reconfirm this supporting evidence after reassessment.",
}


class Graph:
    def __init__(self, nodes: list[Node], edges: list[Edge], scenarios: list[Scenario]):
        self.nodes = {node.id: node for node in nodes}
        self.edges = edges
        self.scenarios = {scenario.id: scenario for scenario in scenarios}
        if len(self.nodes) != len(nodes) or len({e.id for e in edges}) != len(edges):
            raise ValueError("Node and edge IDs must be unique.")
        if len(self.scenarios) != len(scenarios):
            raise ValueError("Scenario IDs must be unique.")
        self.outgoing: dict[str, list[Edge]] = defaultdict(list)
        for edge in edges:
            if edge.source not in self.nodes or edge.target not in self.nodes:
                raise ValueError(f"Unknown endpoint in {edge.id}")
            kinds = (self.nodes[edge.source].kind, self.nodes[edge.target].kind)
            if kinds not in RELATION_TYPES[edge.relation]:
                raise ValueError(f"Illegal typed relation in {edge.id}: {kinds}")
            self.outgoing[edge.source].append(edge)
        for scenario in scenarios:
            if not scenario.changed_node_ids or not set(scenario.changed_node_ids) <= self.nodes.keys():
                raise ValueError(f"Invalid starting nodes in scenario {scenario.id}")

    @property
    def revision(self) -> str:
        """Revisions include mappings, rationale, node data and scenario definitions."""
        payload = {
            "nodes": [n.model_dump() for n in sorted(self.nodes.values(), key=lambda n: n.id)],
            "edges": [e.model_dump() for e in sorted(self.edges, key=lambda e: e.id)],
            "scenarios": [s.model_dump() for s in sorted(self.scenarios.values(), key=lambda s: s.id)],
        }
        return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()[:16]

    def analyse(self, scenario_id: str) -> dict:
        scenario = self.scenarios[scenario_id]
        paths: dict[str, list[dict]] = defaultdict(list)
        warnings: set[str] = set()
        queue = deque(([start], []) for start in scenario.changed_node_ids)
        explored = 0
        while queue:
            node_ids, edge_ids = queue.popleft()
            explored += 1
            if explored > 1000:
                # Never silently truncate a plan and then allow approval.
                raise ValueError("Graph exceeds this prototype's 1,000-path limit; reduce the scenario scope.")
            for edge in self.outgoing[node_ids[-1]]:
                if edge.relation not in PROPAGATING_RELATIONS:
                    continue
                if not edge.verified:
                    warnings.add(f"Unconfirmed mapping {edge.id} was excluded. Resolve the mapping before accepting this plan.")
                    continue
                if edge.target in node_ids:
                    continue
                next_nodes, next_edges = node_ids + [edge.target], edge_ids + [edge.id]
                paths[edge.target].append({
                    "node_ids": next_nodes,
                    "edge_ids": next_edges,
                    "explanation": " ".join(self.edge_by_id(e).rationale for e in next_edges),
                })
                queue.append((next_nodes, next_edges))
        findings = []
        for node_id in sorted(paths, key=lambda n: (self.nodes[n].kind, n)):
            node = self.nodes[node_id]
            findings.append({
                "node_id": node_id, "kind": node.kind, "label": node.label,
                "reason": paths[node_id][0]["explanation"],
                "action": ACTIONS.get(node.kind, "Review this dependency."),
                "paths": paths[node_id],
            })
        impacted = set(paths) | set(scenario.changed_node_ids)
        return {
            "scenario_id": scenario.id, "title": scenario.title,
            "scenario": scenario.model_dump(),
            "graph_revision": self.revision,
            "graph_snapshot": {
                "nodes": [node.model_dump() for node in self.nodes.values()],
                "edges": [edge.model_dump() for edge in self.edges],
            },
            "changed_node_ids": scenario.changed_node_ids,
            "findings": findings,
            "unaffected_node_ids": sorted(set(self.nodes) - impacted),
            "warnings": sorted(warnings),
        }

    def edge_by_id(self, edge_id: str) -> Edge:
        return next(edge for edge in self.edges if edge.id == edge_id)
