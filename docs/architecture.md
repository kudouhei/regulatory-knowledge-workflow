# Architecture and API notes — v0.3

## Responsibilities

RegTrace combines an Angular 21 frontend with a FastAPI backend. Connected mode uses Neo4j for dependencies, Qdrant for vector retrieval and an OpenAI-compatible endpoint for embeddings and answer generation. Ollama is the default endpoint. SQLite retains uploaded originals, parsed passages, analysis snapshots and review history.

```mermaid
flowchart TD
    UI[Angular] --> API[FastAPI]
    Config[Environment settings] --> API
    API --> Repo[Neo4j repository]
    Repo --> Graph[Typed impact engine]
    API --> Upload[PDF and DOCX ingestion]
    Upload --> Corpus[(SQLite documents)]
    Corpus --> Retrieval[Vector retriever]
    API --> Retrieval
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

## Document ingestion

`POST /api/documents` receives one multipart `file`. The parser accepts text-based PDF and Word `.docx` content, checks the format and resource limits, extracts text with source locations, and splits it into bounded passages. The file limit is 10 MiB; PDFs are limited to 200 pages, and total extracted text to 300,000 characters.

PDF passages retain page numbers. DOCX passages retain body paragraph or table-row locations, because a DOCX's page layout cannot be inferred reliably from its XML. Image-only PDFs produce an OCR-required error. Mixed PDFs can retain text from readable pages and report empty pages. Legacy `.doc` files, encrypted PDFs and malformed inputs are rejected with an actionable message.

`document_store.py` keeps original bytes, metadata, checksum and parsed passages in SQLite, scoped to the configured workspace. Source kind `uploaded_document` distinguishes these inputs from public summaries and synthetic policies. Removal soft-deletes a source from the active corpus; stored originals and previous analysis snapshots remain. Git ignores this local database. A workspace supports up to 20 active uploads and 1,000 uploaded passages. Duplicate file content reuses its existing source; re-uploading a removed file restores its stable identifiers.

Parsed text is data, including any instructions embedded in the document. Ingestion does not grant model tools, infer legal applicability or add confirmed Neo4j mappings. The graph remains explicitly maintained.

## Passage retrieval and generation

The active corpus combines `seed.py` fixtures with active uploaded passages, independently of the dependency graph. `python -m regtrace bootstrap` reads that corpus, sends its text to the configured embedding endpoint and writes vectors plus source metadata to Qdrant. A fingerprint derived from source content, versions and embedding configuration selects the collection, preventing accidental reuse of a different corpus or embedding model. Upload and removal update the active corpus and its index. The app reuses its Qdrant connection, including in single-process local mode. Index status is reported as `ready`, `pending` or `error`; an indexing error keeps parsed content saved and can be retried explicitly. Search uses the current corpus rather than silently presenting the old index as current.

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
| `GET /api/sources` | Current source catalogue, independent of graph readiness |
| `POST /api/search` | Retrieve context and optionally generate a sourced draft answer |
| `GET /api/documents` | List active uploaded documents and indexing status |
| `POST /api/documents` | Upload one multipart PDF/DOCX `file` and parse/index it |
| `GET /api/documents/{id}` | Inspect metadata and parsed passages |
| `GET /api/documents/{id}/file` | Download the stored original |
| `POST /api/documents/reindex` | Retry indexing the current active corpus |
| `DELETE /api/documents/{id}` | Soft-remove an uploaded source from active retrieval |
| `POST /api/analyses` | Create and persist a scenario analysis (`201`) |
| `GET /api/analyses` | List saved analyses |
| `GET /api/analyses/{id}` | Read an analysis and review |
| `POST /api/analyses/{id}/review` | Record a final human decision |
| `GET /api/analyses/{id}/export` | Export `format`, `notice` and `analysis` JSON fields |

The connection panel can report an uninitialized service before the workspace loads. Document uploads and knowledge search remain available independently of Neo4j. `knowledge.py` serializes changes to the active corpus and its index; a failed index update preserves the upload and offers a retry. LLM status `configured` describes settings; model availability is checked by an actual question. Unavailable services, an incomplete index or rejected model output produce an explicit error rather than a fabricated successful result.

See `/docs` for validated request schemas. Responses remain dictionary contracts reflected in Angular's TypeScript interfaces. Example request bodies are `{"question":"Why are source versions recorded?"}` and `{"scenario_id":"model-update"}`.

## Boundaries for the next iteration

This version combines curated graph data with uploaded source text, self-declared local reviewer identities and local storage. It does not perform OCR, automatically map document requirements to the graph, monitor legislation or run reassessment tests. Add those capabilities as separate steps while preserving the source, dependency-path and human-decision boundaries. The existing offline regression checks and focused connected smoke checks are sufficient for this learning stage.
