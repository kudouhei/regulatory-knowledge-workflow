"""Persist the small assurance graph in Neo4j; keep impact rules in ``graph.py``.

Neo4j is the canonical graph store in connected mode. Every analysis loads its
current nodes, relationships and scenarios; a restart never re-seeds over edits.
Only reviewed application data enters this adapter. It does not accept Cypher
from an LLM or from an HTTP request.
"""

import json
from datetime import datetime, timezone
from typing import Protocol

from .graph import Graph
from .models import Edge, Node, Scenario


class Neo4jSettings(Protocol):
    neo4j_uri: str
    neo4j_user: str
    neo4j_password: str
    neo4j_database: str
    workspace_id: str


# Labels and relationship types are fixed in code. User data is parameterized.
CONSTRAINTS = (
    "CREATE CONSTRAINT regtrace_workspace_id IF NOT EXISTS "
    "FOR (w:RegTraceWorkspace) REQUIRE w.id IS UNIQUE",
    "CREATE CONSTRAINT regtrace_node_id IF NOT EXISTS "
    "FOR (n:RegTraceNode) REQUIRE (n.workspace, n.id) IS UNIQUE",
    "CREATE CONSTRAINT regtrace_scenario_id IF NOT EXISTS "
    "FOR (s:RegTraceScenario) REQUIRE (s.workspace, s.id) IS UNIQUE",
)

LOAD_GRAPH = """
    MATCH (w:RegTraceWorkspace {id: $workspace})
    WHERE w.seeded_at IS NOT NULL
    CALL (w) {
        MATCH (n:RegTraceNode {workspace: w.id})
        RETURN collect({id: n.id, payload: n.payload}) AS nodes
    }
    CALL (w) {
        MATCH (a:RegTraceNode {workspace: w.id})
              -[r:DEPENDS_ON {workspace: w.id}]->
              (b:RegTraceNode {workspace: w.id})
        RETURN collect({id: r.id, source: a.id, target: b.id,
                        relation: r.relation, rationale: r.rationale,
                        verified: r.verified}) AS edges
    }
    CALL (w) {
        MATCH (s:RegTraceScenario {workspace: w.id})
        RETURN collect({id: s.id, payload: s.payload}) AS scenarios
    }
    RETURN nodes, edges, scenarios
"""


class Neo4jGraphRepository:
    def __init__(self, settings: Neo4jSettings):
        # Lazy import lets the explicit offline learning mode run independently.
        try:
            from neo4j import GraphDatabase
        except ImportError:
            raise RuntimeError(
                "Neo4j's Python driver is missing. Install the project dependencies."
            ) from None

        self.workspace_id = settings.workspace_id
        self.database = settings.neo4j_database
        try:
            self.driver = GraphDatabase.driver(
                settings.neo4j_uri,
                auth=(settings.neo4j_user, settings.neo4j_password),
                connection_timeout=5,
                connection_acquisition_timeout=5,
                max_transaction_retry_time=5,
            )
        except Exception as exc:
            raise RuntimeError(
                "Neo4j configuration is invalid. Check the NEO4J connection "
                f"settings ({type(exc).__name__})."
            ) from None

    def verify(self) -> None:
        try:
            self.driver.verify_connectivity()
            with self.driver.session(database=self.database) as session:
                session.run("RETURN 1 AS ready").consume()
        except Exception as exc:
            raise RuntimeError(
                "Neo4j is unavailable. Start the graph service and check the "
                f"NEO4J connection settings ({type(exc).__name__})."
            ) from None

    def bootstrap(
        self, nodes: list[Node], edges: list[Edge], scenarios: list[Scenario]
    ) -> dict:
        """Initialize an absent workspace, atomically, without replacing edits.

        The unique workspace node and a property update serialize initializers.
        Its completion marker is written in the same transaction as the graph.
        Other workspaces and an existing graph are never deleted or replaced.
        """
        Graph(nodes, edges, scenarios)  # Reject invalid seed data before writing.
        payload = {
            "workspace": self.workspace_id,
            "nodes": [
                {"id": node.id, "label": node.label, "kind": node.kind,
                 "payload": node.model_dump_json()}
                for node in nodes
            ],
            "edges": [edge.model_dump() for edge in edges],
            "scenarios": [
                {"id": scenario.id, "title": scenario.title,
                 "payload": scenario.model_dump_json()}
                for scenario in scenarios
            ],
            "seeded_at": datetime.now(timezone.utc).isoformat(),
        }
        try:
            with self.driver.session(database=self.database) as session:
                # Schema setup is separate from the atomic data transaction.
                for query in CONSTRAINTS:
                    session.run(query).consume()
                return session.execute_write(self._bootstrap, payload)
        except Exception as exc:
            raise RuntimeError(
                "Neo4j graph initialization failed. Check the service and database "
                f"permissions ({type(exc).__name__})."
            ) from None

    @staticmethod
    def _bootstrap(tx, payload: dict) -> dict:
        workspace = payload["workspace"]
        marker = tx.run(
            """
            MERGE (w:RegTraceWorkspace {id: $workspace})
            ON CREATE SET w.schema_version = 1
            SET w.bootstrap_lock = coalesce(w.bootstrap_lock, 0) + 1
            RETURN w.seeded_at AS seeded_at
            """,
            workspace=workspace,
        ).single(strict=True)
        if marker["seeded_at"] is not None:
            # Existing graph: report actual sizes, rather than incoming seed sizes.
            record = tx.run(LOAD_GRAPH, workspace=workspace).single(strict=True)
            return {
                "workspace": workspace,
                "initialized": False,
                "nodes": len(record["nodes"]),
                "edges": len(record["edges"]),
                "scenarios": len(record["scenarios"]),
            }

        tx.run(
            """
            UNWIND $nodes AS item
            CREATE (n:RegTraceNode {workspace: $workspace, id: item.id,
                                   label: item.label, kind: item.kind,
                                   payload: item.payload})
            """,
            workspace=workspace, nodes=payload["nodes"],
        ).consume()
        tx.run(
            """
            UNWIND $edges AS item
            MATCH (a:RegTraceNode {workspace: $workspace, id: item.source})
            MATCH (b:RegTraceNode {workspace: $workspace, id: item.target})
            CREATE (a)-[:DEPENDS_ON {workspace: $workspace, id: item.id,
                                    relation: item.relation,
                                    rationale: item.rationale,
                                    verified: item.verified}]->(b)
            """,
            workspace=workspace, edges=payload["edges"],
        ).consume()
        tx.run(
            """
            UNWIND $scenarios AS item
            CREATE (:RegTraceScenario {workspace: $workspace, id: item.id,
                                      title: item.title, payload: item.payload})
            """,
            workspace=workspace, scenarios=payload["scenarios"],
        ).consume()
        tx.run(
            """
            MATCH (w:RegTraceWorkspace {id: $workspace})
            SET w.seeded_at = $seeded_at
            """,
            workspace=workspace, seeded_at=payload["seeded_at"],
        ).consume()
        return {
            "workspace": workspace,
            "initialized": True,
            "nodes": len(payload["nodes"]),
            "edges": len(payload["edges"]),
            "scenarios": len(payload["scenarios"]),
        }

    def load(self) -> Graph:
        """Read current graph data in one query, then revalidate domain types.

        Node/scenario payload JSON is authoritative. Their label/kind/title
        properties are Browser display hints. Relationship properties themselves
        are authoritative, so changing ``r.verified`` takes effect on next load.
        """
        try:
            with self.driver.session(database=self.database) as session:
                record = session.execute_read(
                    lambda tx: tx.run(
                        LOAD_GRAPH, workspace=self.workspace_id
                    ).single()
                )
        except Exception as exc:
            raise RuntimeError(
                "Could not read the Neo4j graph. Check the service and connection "
                f"settings ({type(exc).__name__})."
            ) from None
        if record is None:
            raise RuntimeError(
                "This Neo4j workspace has not been initialized. "
                "Run python -m regtrace bootstrap first."
            )
        try:
            nodes = [Node.model_validate_json(item["payload"]) for item in record["nodes"]]
            scenarios = [
                Scenario.model_validate_json(item["payload"])
                for item in record["scenarios"]
            ]
            for item, node in zip(record["nodes"], nodes):
                if item["id"] != node.id:
                    raise ValueError("Node payload and database identifier disagree.")
            for item, scenario in zip(record["scenarios"], scenarios):
                if item["id"] != scenario.id:
                    raise ValueError("Scenario payload and database identifier disagree.")
            edges = [Edge.model_validate(dict(item)) for item in record["edges"]]
            return Graph(nodes, edges, scenarios)
        except (ValueError, TypeError, KeyError, json.JSONDecodeError):
            raise RuntimeError(
                "Neo4j contains an invalid RegTrace graph. Correct its typed "
                "nodes, scenarios or relationship mappings before analysing it."
            ) from None

    def close(self) -> None:
        self.driver.close()
