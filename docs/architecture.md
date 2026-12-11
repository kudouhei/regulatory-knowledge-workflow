# Architecture and API notes — v0.2

## Responsibilities

RegTrace combines an Angular 21 frontend with a FastAPI backend. Connected mode uses Neo4j for dependencies, Qdrant for vector retrieval and an OpenAI-compatible endpoint for embeddings and answer generation. Ollama is the default endpoint. SQLite retains analysis and review history.

```mermaid
flowchart TD
    UI[Angular] --> API[FastAPI]
    Config[Environment settings] --> API
    API --> Repo[Neo4j repository]
    Repo --> Graph[Typed impact engine]
    API --> Retrieval[Vector retriever]
    Retrieval --> Q[(Qdrant)]
    Retrieval --> AI[Embedding and answer client]
    API --> Review[Transactional review store]
    Review --> DB[(SQLite)]
```

`Settings.from_env()` reads the ignored project `.env`, preserving existing environment overrides. Standard mode selects real services. `REGTRACE_MODE=offline` explicitly selects memory graph, BM25 retrieval and no generation; service errors never trigger a silent mode change.

## Graph storage and impact

`neo4j_store.py` initializes a workspace with typed nodes, physical `DEPENDS_ON` relationships and scenario records. Domain relation types are properties on those fixed Neo4j relationships. Node and scenario payload JSON is authoritative; display properties are conveniences for Neo4j Browser. Relationship properties such as `verified` are read directly.

Bootstrap uses an atomic completion marker and initializes only an absent workspace. It does not replace existing graph edits. Workspace, analysis and review requests load the current graph from Neo4j and revalidate it before use. The Python `Graph` engine still owns the deterministic propagation rules.

```text
source → requirement → control → system
                            └→ evidence
model or prompt ────────────→ control
```

Only confirmed, allowed relationships propagate impact. `context_for` is shown as context but never propagates. The policy scenario starts at the changed §2/§3 requirement nodes, preserving the independent §4 access branch. Reaching a shared system does not allow backward propagation to unrelated controls and evidence.

Neo4j persistence does not establish the correctness of a mapping. The application does not accept LLM-generated Cypher or let an answer rewrite dependencies.

## Passage retrieval and generation

Source passages are currently curated in `seed.py`, independently of the dependency graph. `python -m regtrace bootstrap` sends their text to the configured embedding endpoint and writes vectors plus source metadata to Qdrant. A fingerprint derived from source content, versions and embedding configuration selects the collection, preventing accidental reuse of a different corpus or embedding model.

A question follows this path:

1. Confirm that the configured corpus has a complete index.
2. Embed the question using the configured embedding endpoint.
3. Query Qdrant with workspace/corpus filters, the configured top-k and similarity threshold.
4. Read the selected passages from the known source corpus.
5. If generation is enabled, ask the LLM for a JSON draft answer, an abstention flag and cited passage IDs.
6. Validate response shape and citation IDs before returning it to the browser.

Defaults use Ollama's OpenAI-compatible endpoints, `qwen2.5:7b` for answers and `nomic-embed-text` for embeddings. Endpoint URLs, model names and keys are configured separately, permitting compatible hosted services. The browser never receives credentials.

The model is instructed to treat source passages as untrusted context, distinguish internal sample policy from public summaries and abstain when support is missing. Citation validation establishes that references name retrieved IDs; it does not verify every claim's truth or legal sufficiency. A result can contain retrieved passages while its answer is withheld. `generation.cited_passage_ids` identifies passages actually cited, while `citations` contains retrieved context. The structured ID list is authoritative; prose may omit inline markers, and any supplied inline IDs must belong to that list.

Setting `REGTRACE_LLM_ENABLED=false` keeps semantic retrieval but returns passages. Explicit offline mode uses the older lexical implementation instead.

## Review persistence

An analysis saves a graph revision, graph snapshot and scenario snapshot with `PENDING_REVIEW`. A human submits `APPROVED` or `REJECTED`, a name, a rationale and the reviewed revision. The backend reloads the current graph and atomically records one final decision in SQLite. Stale versions or repeat decisions return `409 Conflict`. Encountered unconfirmed mappings block approval but allow rejection.

The LLM is not part of this state transition. Approval accepts the proposed reassessment plan; it does not apply the simulated change, execute tests or declare controls effective. Saved snapshots preserve historical explanations after current graph changes.

## Initialization and running

The supplied Compose file runs local Neo4j 5.26 and a Qdrant server. A running Docker engine is required for that recipe; an external/native Neo4j connection may be configured instead. Ollama runs separately. See the [README](../README.md) for commands.

`REGTRACE_QDRANT_LOCAL_PATH` selects the official Qdrant client's on-disk mode without a server. It is owned by one process at a time: stop the application before bootstrapping the same path. Leave it empty to use `QDRANT_URL`.

The generated Angular build is served from `regtrace/static/` by FastAPI on port 8000. Angular development mode runs on port 4200 and proxies `/api`, `/docs` and `/openapi.json` to the backend. The backend can run without a frontend build; its root page then shows build instructions.

## HTTP surface

| Method and route | Purpose |
| --- | --- |
| `GET /api/health` | Application health; not a full dependency readiness check |
| `GET /api/integrations` | Graph/vector readiness and configured model metadata |
| `GET /api/workspace` | Current graph, source catalogue, scenarios and revision |
| `POST /api/search` | Retrieve context and optionally generate a sourced draft answer |
| `POST /api/analyses` | Create and persist a scenario analysis (`201`) |
| `GET /api/analyses` | List saved analyses |
| `GET /api/analyses/{id}` | Read an analysis and review |
| `POST /api/analyses/{id}/review` | Record a final human decision |
| `GET /api/analyses/{id}/export` | Export `format`, `notice` and `analysis` JSON fields |

The connection panel can report an uninitialized service before the workspace loads. LLM status `configured` describes settings; model availability is checked by an actual question. Unavailable services, an incomplete index or rejected model output produce an explicit error rather than a fabricated successful result.

See `/docs` for validated request schemas. Responses remain dictionary contracts reflected in Angular's TypeScript interfaces. Example request bodies are `{"question":"Why are source versions recorded?"}` and `{"scenario_id":"model-update"}`.

## Boundaries for the next iteration

This version uses curated data, self-declared local reviewer identities and local storage. It does not ingest uploaded documents, monitor legislation or run reassessment tests. Add those capabilities as separate steps while preserving the source, dependency-path and human-decision boundaries. The existing offline regression checks and focused connected smoke checks are sufficient for this learning stage.
