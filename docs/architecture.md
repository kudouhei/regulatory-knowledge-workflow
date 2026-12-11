# Architecture and API notes

## Boundaries

RegTrace is a learning prototype with an Angular 21 frontend and a FastAPI backend. A curated in-memory graph supports impact analysis, and SQLite stores analysis and review history. A production frontend build is served by the same FastAPI process.

```mermaid
flowchart TD
    UI[Angular browser application] --> API[FastAPI]
    API --> Search[Local source retrieval]
    API --> Graph[Typed graph and path traversal]
    Seed[Curated example data] --> Search
    Seed --> Graph
    API --> Store[Transactional review store]
    Store --> DB[(SQLite)]
```

The browser renders results; it does not own the approval state. No external model, graph service or cloud account is required.

## Frontend structure and serving

The editable frontend lives in `frontend/`. Standalone Angular components render the search, graph, scenario and review interactions. The application composition is in `src/app/app.component.ts`; `src/app/models.ts` defines API types and `src/app/api.service.ts` contains the `HttpClient` service. Component templates present the server's data and send explicit user actions back through that service. Domain traversal and final review decisions remain on the backend.

Use Node.js 24 LTS. `npm --prefix frontend ci` installs the locked dependencies, and `npm --prefix frontend run build` writes browser assets to `regtrace/static/`. These generated files are ignored by Git. Run `python -m regtrace` to serve the combined application at `127.0.0.1:8000`.

For development, run the Python backend on port 8000 and `npm --prefix frontend start` on port 4200. Angular's development proxy forwards `/api` to `127.0.0.1:8000`. This keeps browser API calls on the frontend's origin without enabling cross-origin writes. The backend API can be tested independently of a frontend build.

## Domain model

Nodes describe sources, requirements, controls, systems, evidence, models and prompts. Edges explicitly name their source, target, type, rationale and verification state. The source collection distinguishes synthetic internal material from public contextual summaries.

The main dependency pattern is:

```text
source → requirement → control → system
                            └→ evidence
model or prompt ────────────→ control
```

Evidence is associated with its relevant control rather than invalidated wholesale through a shared system. Impact propagation follows allowed, confirmed edges and retains the path used for each finding. It must terminate in the presence of graph cycles. The graph revision identifies the graph content used by an analysis.

Source-to-requirement mappings are curated example assumptions. The `context_for` relation is visible but excluded from propagation. A public contextual source is not automatically a binding obligation. Neither path existence nor path absence establishes legal applicability.

The `policy-source` node defines three requirements. The `policy-update` scenario changes only §2 and §3, so its starting nodes are `req-citation` and `req-review`, not the whole source document. The independent §4 access branch is preserved. The model and prompt scenarios start at their dependency nodes and reach only the citation control, system and citation evidence.

## Search

Local BM25-style ranking retrieves source passages. Answers are extractive, source-linked results with an explicit abstention when support is insufficient. Search does not perform legal interpretation, infer graph relationships or execute instructions found in source text.

An LLM can later be added behind this boundary, retaining source references, uncertainty and version tracking. It should not be given authority to approve a plan or silently rewrite confirmed dependencies.

## Analysis and review

1. A scenario identifies a simulated change and its changed node IDs.
2. The impact engine traverses the graph and produces affected items, reasons, actions and exact paths.
3. The server persists a `PENDING_REVIEW` analysis with its graph revision, graph snapshot and scenario snapshot. Historical explanations can therefore use the recorded nodes and relationships after the seed changes.
4. A reviewer submits `APPROVED` or `REJECTED`, a name, a rationale and the graph revision.
5. The server checks freshness and atomically records one final decision.

Stale revisions and repeat final decisions produce `409 Conflict`. Encountered unconfirmed mappings are excluded with warnings; warnings block approval, but the reviewer may reject the plan. Unknown records and scenarios are missing resources; invalid request bodies are rejected by the API's data validation.

Review approval accepts the proposed reassessment plan. It does not apply the simulated change or mark real controls effective. Evidence nodes are example records; this version does not execute evaluation runners or regenerate artifacts.

## HTTP surface

| Method and route | Purpose |
| --- | --- |
| `GET /api/health` | Health check |
| `GET /api/workspace` | Sources, graph, scenarios and revision |
| `POST /api/search` | Retrieve source passages for a question |
| `POST /api/analyses` | Create and persist a scenario analysis |
| `GET /api/analyses` | List saved analyses |
| `GET /api/analyses/{id}` | Read an analysis and review |
| `POST /api/analyses/{id}/review` | Record a final human decision |
| `GET /api/analyses/{id}/export` | Export a JSON analysis record |

See `/docs` on the running application for routes and validated request schemas. Responses are currently dictionaries rather than separately declared response models; inspect a live example or the API implementation for their fields. Creating an analysis returns `201 Created`.

Example bodies:

```json
{"question": "How should citations be reviewed?"}
```

```json
{"scenario_id": "<scenario ID from /api/workspace>"}
```

```json
{
  "decision": "APPROVED",
  "reviewer": "Demo reviewer",
  "rationale": "Reviewed the affected controls and accepted the proposed checks.",
  "graph_revision": "<revision returned with the analysis>"
}
```

## Persistence

SQLite stores analysis snapshots and review records. `REGTRACE_DB_PATH` overrides the default `.data/regtrace.sqlite3`. Runtime data is not committed to the source repository. Use a separate database path for each independent demo or test environment.

JSON export wraps the saved analysis in an object with `format`, `notice` and `analysis` fields. The notice identifies it as a synthetic reassessment plan whose recommended actions have not been executed.

The local history is not a tamper-proof enterprise audit service: a person who controls the database file can alter it. The reviewer identity is self-declared. Authentication, authorization, independent approval and stronger audit guarantees are separate future capabilities.

## Verification priorities

The behavioral checks should cover selective impact scope, explainable paths, cycle handling, unverified mappings, retrieval support and abstention, review persistence, stale revisions and duplicate decisions. These test the workflow's promises rather than merely whether individual helpers can be called.

## Evolution

Keep the domain engine independent from HTTP and presentation. Add new source types or scenarios through validated data contracts. Introduce AI extraction as a proposal step before confirmed graph changes. Introduce test execution as a separate runner boundary. Add a graph database, distributed workers or additional services when measured scale or integration requirements warrant the cost.
