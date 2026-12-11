"""User-visible regression cases for the source → impact → human review loop."""

from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

import regtrace.api as api_module
from regtrace.api import create_app
from regtrace.config import Settings
from regtrace.graph import Graph


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "regtrace.sqlite3"


@pytest.fixture
def client(db_path):
    with TestClient(create_app(db_path=db_path, settings=Settings.offline())) as api:
        yield api


def analyse(client, scenario="policy-update"):
    response = client.post("/api/analyses", json={"scenario_id": scenario})
    assert response.status_code == 201, response.text
    return response.json()


def review_body(analysis, **overrides):
    return {
        "decision": "APPROVED",
        "reviewer": "Demo reviewer",
        "rationale": "The stated scope and dependency paths have been checked.",
        "graph_revision": analysis["graph_revision"],
        **overrides,
    }


def test_workspace_identifies_sources_and_explicit_dependencies(client):
    response = client.get("/api/workspace")
    assert response.status_code == 200
    workspace = response.json()
    nodes = {node["id"]: node for node in workspace["nodes"]}
    assert workspace["revision"]
    assert {"policy-update", "model-update", "prompt-update"} <= {
        scenario["id"] for scenario in workspace["scenarios"]
    }
    assert nodes["policy-source"]["kind"] == "source"
    for edge in workspace["edges"]:
        assert edge["source"] in nodes
        assert edge["target"] in nodes
        assert edge["rationale"].strip()


def test_source_search_returns_traceable_passages(client):
    response = client.post(
        "/api/search", json={"question": "Why do answers need citations?"}
    )
    assert response.status_code == 200
    result = response.json()
    assert result["mode"] == "extractive"
    assert result["abstained"] is False
    assert result["answer"].strip()
    assert result["citations"]
    for citation in result["citations"]:
        assert citation["source_id"]
        assert citation["text"].strip()
        assert citation["section"]
        assert citation["version"]


def test_unrelated_question_abstains_instead_of_inventing_an_answer(client):
    response = client.post(
        "/api/search", json={"question": "quantum pineapple submarine"}
    )
    assert response.status_code == 200
    result = response.json()
    assert result["abstained"] is True
    assert result["citations"] == []


def test_policy_change_reaches_the_two_declared_controls_only(client):
    analysis = analyse(client)
    impacted = {finding["node_id"] for finding in analysis["findings"]}
    assert {"req-citation", "req-review"} == set(analysis["changed_node_ids"])
    assert {"ctrl-citation", "ctrl-review"} <= impacted
    assert {"sys-copilot", "ev-citation", "ev-review"} <= impacted
    assert "ctrl-access" not in impacted
    assert "ev-access" not in impacted
    assert "ev-access" in analysis["unaffected_node_ids"]
    assert analysis["status"] == "PENDING_REVIEW"
    assert analysis["review"] is None


@pytest.mark.parametrize("scenario", ["model-update", "prompt-update"])
def test_shared_system_does_not_make_unrelated_evidence_stale(client, scenario):
    analysis = analyse(client, scenario)
    impacted = {finding["node_id"] for finding in analysis["findings"]}
    assert {"ctrl-citation", "sys-copilot", "ev-citation"} <= impacted
    assert {"ctrl-access", "ev-access", "ctrl-review", "ev-review"}.isdisjoint(
        impacted
    )


def test_every_impact_path_is_backed_by_real_edges(client):
    workspace = client.get("/api/workspace").json()
    edges = {edge["id"]: edge for edge in workspace["edges"]}
    analysis = analyse(client)
    for finding in analysis["findings"]:
        assert finding["reason"].strip()
        assert finding["action"].strip()
        assert finding["paths"]
        for path in finding["paths"]:
            assert path["node_ids"][0] in analysis["changed_node_ids"]
            assert path["node_ids"][-1] == finding["node_id"]
            assert len(path["edge_ids"]) == len(path["node_ids"]) - 1
            assert path["explanation"].strip()
            for index, edge_id in enumerate(path["edge_ids"]):
                edge = edges[edge_id]
                assert edge["verified"] is True
                assert edge["source"] == path["node_ids"][index]
                assert edge["target"] == path["node_ids"][index + 1]


@pytest.mark.parametrize("decision", ["APPROVED", "REJECTED"])
def test_human_decision_is_saved_with_reviewer_and_reason(client, decision):
    analysis = analyse(client)
    body = review_body(analysis, decision=decision)
    response = client.post(f"/api/analyses/{analysis['id']}/review", json=body)
    assert response.status_code == 200, response.text
    reviewed = response.json()
    assert reviewed["status"] == decision
    assert reviewed["review"]["reviewer"] == body["reviewer"]
    assert reviewed["review"]["rationale"] == body["rationale"]
    assert reviewed["review"]["reviewed_at"]
    saved = client.get(f"/api/analyses/{analysis['id']}").json()
    assert saved == reviewed


def test_review_does_not_modify_the_underlying_graph(client):
    before = client.get("/api/workspace").json()
    analysis = analyse(client)
    response = client.post(
        f"/api/analyses/{analysis['id']}/review", json=review_body(analysis)
    )
    assert response.status_code == 200
    assert client.get("/api/workspace").json() == before


@pytest.mark.parametrize("field", ["reviewer", "rationale"])
def test_blank_review_identity_or_rationale_is_rejected(client, field):
    analysis = analyse(client)
    response = client.post(
        f"/api/analyses/{analysis['id']}/review",
        json=review_body(analysis, **{field: "   "}),
    )
    assert response.status_code == 422
    assert client.get(f"/api/analyses/{analysis['id']}").json()["status"] == (
        "PENDING_REVIEW"
    )


def test_review_of_wrong_revision_does_not_approve_plan(client):
    analysis = analyse(client)
    response = client.post(
        f"/api/analyses/{analysis['id']}/review",
        json=review_body(analysis, graph_revision="obsolete-revision"),
    )
    assert response.status_code == 409
    assert client.get(f"/api/analyses/{analysis['id']}").json()["review"] is None


def test_changed_graph_invalidates_an_earlier_analysis_even_with_its_original_revision(client):
    analysis = analyse(client)
    graph = client.app.state.graph
    original = graph.nodes["ctrl-citation"]
    graph.nodes["ctrl-citation"] = original.model_copy(
        update={"description": original.description + " New dependency interpretation."}
    )
    assert graph.revision != analysis["graph_revision"]
    response = client.post(
        f"/api/analyses/{analysis['id']}/review", json=review_body(analysis)
    )
    assert response.status_code == 409
    assert client.get(f"/api/analyses/{analysis['id']}").json()["review"] is None


def test_unconfirmed_mapping_is_visible_and_blocks_approval_but_can_be_rejected(client):
    original = client.app.state.graph
    edges = [
        edge.model_copy(update={"verified": False})
        if edge.source == "req-citation" and edge.target == "ctrl-citation"
        else edge
        for edge in original.edges
    ]
    client.app.state.graph = Graph(
        list(original.nodes.values()), edges, list(original.scenarios.values())
    )
    analysis = analyse(client)
    assert analysis["warnings"]
    assert "ctrl-citation" not in {
        finding["node_id"] for finding in analysis["findings"]
    }
    url = f"/api/analyses/{analysis['id']}/review"
    assert client.post(url, json=review_body(analysis)).status_code == 409
    rejected = client.post(
        url,
        json=review_body(
            analysis,
            decision="REJECTED",
            rationale="An unconfirmed citation mapping leaves the proposed plan incomplete.",
        ),
    )
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "REJECTED"


def test_final_decision_cannot_be_overwritten(client):
    analysis = analyse(client)
    url = f"/api/analyses/{analysis['id']}/review"
    first = client.post(url, json=review_body(analysis))
    second = client.post(url, json=review_body(analysis, decision="REJECTED"))
    assert first.status_code == 200
    assert second.status_code == 409
    assert client.get(f"/api/analyses/{analysis['id']}").json()["status"] == "APPROVED"


def test_simultaneous_reviewers_get_exactly_one_final_decision(client):
    analysis = analyse(client)
    url = f"/api/analyses/{analysis['id']}/review"
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(
            pool.map(
                lambda decision: client.post(
                    url, json=review_body(analysis, decision=decision)
                ),
                ["APPROVED", "REJECTED"],
            )
        )
    assert sorted(result.status_code for result in results) == [200, 409]
    winner = next(result.json() for result in results if result.status_code == 200)
    assert client.get(f"/api/analyses/{analysis['id']}").json() == winner


def test_analysis_and_review_survive_application_restart(db_path):
    with TestClient(create_app(db_path=db_path, settings=Settings.offline())) as first:
        analysis = analyse(first)
        response = first.post(
            f"/api/analyses/{analysis['id']}/review", json=review_body(analysis)
        )
        assert response.status_code == 200
        expected = response.json()
    with TestClient(create_app(db_path=db_path, settings=Settings.offline())) as second:
        assert second.get(f"/api/analyses/{analysis['id']}").json() == expected
        assert analysis["id"] in {
            item["id"] for item in second.get("/api/analyses").json()
        }


def test_export_preserves_the_analysis_and_review(client):
    analysis = analyse(client)
    reviewed = client.post(
        f"/api/analyses/{analysis['id']}/review", json=review_body(analysis)
    ).json()
    response = client.get(f"/api/analyses/{analysis['id']}/export")
    assert response.status_code == 200
    assert "attachment" in response.headers["content-disposition"]
    exported = response.json()
    assert exported["format"] == "regtrace-impact-plan-v1"
    assert exported["notice"].strip()
    assert exported["analysis"] == reviewed


def test_historical_graph_and_scenario_remain_the_original_review_context(client):
    original = analyse(client)
    original_nodes = {
        node["id"]: node for node in original["graph_snapshot"]["nodes"]
    }
    graph = client.app.state.graph
    graph.nodes["ctrl-citation"] = graph.nodes["ctrl-citation"].model_copy(
        update={"label": "New source validation control", "version": "2.0"}
    )
    graph.scenarios["policy-update"] = graph.scenarios["policy-update"].model_copy(
        update={"to_version": "policy 2.0 (proposed)"}
    )
    assert graph.revision != original["graph_revision"]

    current = analyse(client)
    current_nodes = {
        node["id"]: node for node in current["graph_snapshot"]["nodes"]
    }
    assert current_nodes["ctrl-citation"]["version"] == "2.0"
    assert current["scenario"]["to_version"] == "policy 2.0 (proposed)"

    saved = client.get(f"/api/analyses/{original['id']}").json()
    assert saved == original
    assert original_nodes["ctrl-citation"]["version"] != "2.0"
    exported = client.get(f"/api/analyses/{original['id']}/export").json()
    assert exported["analysis"] == original


def test_api_is_usable_before_the_angular_frontend_is_built(db_path, tmp_path, monkeypatch):
    missing_frontend = tmp_path / "frontend-not-built"
    assert not missing_frontend.exists()
    monkeypatch.setattr(api_module, "STATIC", missing_frontend)
    with TestClient(create_app(db_path=db_path, settings=Settings.offline())) as api:
        root = api.get("/")
        assert root.status_code == 503
        assert "npm --prefix frontend run build" in root.text
        assert api.get("/api/health").json() == {"status": "ok"}
        assert api.get("/api/workspace").status_code == 200
        assert api.post(
            "/api/search", json={"question": "Why do answers need citations?"}
        ).json()["citations"]
        assert analyse(api)["status"] == "PENDING_REVIEW"


def test_unknown_scenario_and_analysis_fail_cleanly(client):
    assert client.post(
        "/api/analyses", json={"scenario_id": "missing-scenario"}
    ).status_code == 404
    assert client.get("/api/analyses/missing").status_code == 404


def test_review_rejects_unexpected_fields_and_decisions(client):
    analysis = analyse(client)
    url = f"/api/analyses/{analysis['id']}/review"
    assert client.post(
        url, json=review_body(analysis, is_admin=True)
    ).status_code == 422
    assert client.post(
        url, json=review_body(analysis, decision="CERTIFIED_COMPLIANT")
    ).status_code == 422


@pytest.mark.parametrize("question", ["", "   "])
def test_empty_search_question_is_rejected(client, question):
    assert client.post(
        "/api/search", json={"question": question}
    ).status_code == 422


@pytest.mark.parametrize("origin", ["https://unrelated.example", "http://["])
def test_foreign_browser_origin_cannot_create_records(client, origin):
    response = client.post(
        "/api/analyses",
        json={"scenario_id": "policy-update"},
        headers={"Origin": origin},
    )
    assert response.status_code == 403
    assert client.get("/api/analyses").json() == []


def test_local_browser_origin_can_create_records(client):
    response = client.post(
        "/api/analyses",
        json={"scenario_id": "policy-update"},
        headers={"Origin": "http://testserver"},
    )
    assert response.status_code == 201


def test_foreign_host_is_not_treated_as_local_application(client):
    response = client.get("/api/workspace", headers={"Host": "unrelated.example"})
    assert response.status_code == 400
