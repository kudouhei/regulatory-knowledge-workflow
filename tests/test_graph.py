"""Domain invariants that matter when editing the seed graph while learning."""

import pytest

from regtrace.graph import Graph
from regtrace.models import Edge, Scenario
from regtrace.seed import load_seed


def seed_graph():
    nodes, edges, scenarios, _, _ = load_seed()
    return nodes, edges, scenarios


def test_official_context_link_does_not_assert_a_binding_requirement():
    nodes, edges, _ = seed_graph()
    context_change = Scenario(
        id="official-context-change",
        title="Contextual report changed",
        description="Context alone is not an approved legal or internal rule mapping.",
        changed_node_ids=["cssf-context"],
        from_version="old context",
        to_version="new context",
    )
    plan = Graph(nodes, edges, [context_change]).analyse(context_change.id)
    assert plan["findings"] == []
    assert "ctrl-review" in plan["unaffected_node_ids"]


def test_both_policy_paths_to_shared_system_remain_explainable():
    nodes, edges, scenarios = seed_graph()
    analysis = Graph(nodes, edges, scenarios).analyse("policy-update")
    system = next(
        finding for finding in analysis["findings"]
        if finding["node_id"] == "sys-copilot"
    )
    assert {tuple(path["node_ids"]) for path in system["paths"]} == {
        ("req-citation", "ctrl-citation", "sys-copilot"),
        ("req-review", "ctrl-review", "sys-copilot"),
    }


def test_dependency_cannot_point_to_a_missing_node():
    nodes, edges, scenarios = seed_graph()
    dangling = Edge(
        id="missing-endpoint",
        source="req-citation",
        target="nonexistent-control",
        relation="implemented_by",
        rationale="A mapping must resolve to real nodes before it can be traversed.",
    )
    with pytest.raises(ValueError, match="Unknown endpoint"):
        Graph(nodes, [*edges, dangling], scenarios)


def test_system_cannot_propagate_backward_into_unrelated_controls():
    nodes, edges, scenarios = seed_graph()
    backwards = Edge(
        id="backwards-control",
        source="sys-copilot",
        target="ctrl-access",
        relation="protects",
        rationale="A system is not the control that protects another control.",
    )
    with pytest.raises(ValueError, match="Illegal typed relation"):
        Graph(nodes, [*edges, backwards], scenarios)


def test_duplicate_ids_cannot_silently_replace_a_node():
    nodes, edges, scenarios = seed_graph()
    with pytest.raises(ValueError, match="unique"):
        Graph([*nodes, nodes[0]], edges, scenarios)


def test_graph_revision_is_independent_of_input_list_order():
    nodes, edges, scenarios = seed_graph()
    first = Graph(nodes, edges, scenarios)
    reordered = Graph(list(reversed(nodes)), list(reversed(edges)), list(reversed(scenarios)))
    assert first.revision == reordered.revision
