# RegTrace

**A regulatory knowledge workflow with Neo4j, vector retrieval, sourced LLM answers and human review.**

RegTrace is an open-source learning prototype for a fictional Luxembourg fund manager. Version 0.2 keeps the original explainable impact workflow and adds real Neo4j, Qdrant and OpenAI-compatible model connections. The default model service is local Ollama.

![RegTrace Angular workspace](docs/screenshots/workspace.jpg)

## Current functions

- Ask questions using semantic passage retrieval and an LLM draft answer with source references.
- Inspect retrieved passages, their origin and version, and which passage IDs the answer actually cites.
- Inspect service status for Neo4j, Qdrant and the configured answer model.
- Explore explicit dependencies between sources, requirements, controls, systems and evidence.
- Simulate internal-policy, model or prompt changes and inspect the exact impact paths and next actions.
- Approve or reject a reassessment plan with a name and rationale; reopen history and export JSON.

The graph and review rules remain deterministic. An LLM does not modify dependencies or approve plans. Approval accepts a reassessment plan; it does not execute its actions or certify compliance.

## Run the connected version

Requires Python 3.11+, Node.js 24 LTS, a running Docker engine for the supplied database recipe, and a running Ollama service. The frontend uses Angular 21.

```bash
git clone https://github.com/kudouhei/regulatory-knowledge-workflow.git
cd regulatory-knowledge-workflow
cp .env.example .env
```

Edit `.env` and choose `NEO4J_PASSWORD`. Then start the databases and pull the two local models:

```bash
docker compose up -d
ollama pull qwen2.5:7b
ollama pull nomic-embed-text
```

After the services are available:

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[dev]'
npm --prefix frontend ci
npm --prefix frontend run build
python -m regtrace bootstrap
python -m regtrace serve
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). API documentation is at [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs); the supplied Neo4j Browser is at [http://127.0.0.1:7474](http://127.0.0.1:7474).

`bootstrap` initializes an absent Neo4j workspace and indexes the passage corpus. Repeating it does not overwrite an existing workspace. Changing source content or embedding configuration selects a new fingerprinted Qdrant collection. Initialization is explicit rather than performed on every startup.

`python -m regtrace` remains an alias for serving. Choose another port with `python -m regtrace serve --port 8001`. The Angular build writes ignored assets to `regtrace/static/`; rebuild after frontend changes.

### Configuration and alternatives

Settings are read from the ignored project `.env`; existing environment variables take precedence. `.env.example` lists the connection settings. API keys stay on the backend.

| Setting | Purpose |
| --- | --- |
| `NEO4J_URI`, `NEO4J_USER`, `NEO4J_PASSWORD`, `NEO4J_DATABASE` | Neo4j graph connection |
| `QDRANT_URL`, optional `QDRANT_API_KEY` | Qdrant server connection |
| `REGTRACE_LLM_BASE_URL`, `REGTRACE_LLM_MODEL`, optional `REGTRACE_LLM_API_KEY` | OpenAI-compatible answer endpoint |
| `REGTRACE_EMBEDDING_BASE_URL`, `REGTRACE_EMBEDDING_MODEL`, optional `REGTRACE_EMBEDDING_API_KEY` | OpenAI-compatible embeddings endpoint |
| `REGTRACE_LLM_ENABLED=false` | Keep vector retrieval and return passages without generating an answer |
| `REGTRACE_WORKSPACE_ID` | Separate example graph and indexed passage namespace |

You can use an existing native or external Neo4j instance by changing its connection settings. If a Qdrant server is unavailable, set `REGTRACE_QDRANT_LOCAL_PATH=.data/qdrant` to use the official client's persistent local mode. Only one process can own that local directory; stop the app before running `bootstrap`, then start it again. The Docker recipe remains an alternative to these native/local connections.

For the original lightweight learning baseline, explicitly select offline mode:

```bash
REGTRACE_MODE=offline python -m regtrace serve
```

Offline mode uses the curated in-memory graph, BM25-style passage retrieval and no LLM. A connected-service failure does **not** silently switch to this mode.

## Frontend development

Run `python -m regtrace serve` in one terminal and `npm --prefix frontend start` in another. Open [http://localhost:4200](http://localhost:4200); Angular proxies API requests to the backend on port 8000. Components and the typed `HttpClient` service live in `frontend/src/app/`.

## Follow one complete workflow

1. Check the connection panel, then ask a question about citations or human review.
2. Compare the draft answer with the retrieved passages. Retrieved context and actually cited passages are distinguished.
3. Select a simulated change. The policy scenario changes only §2 and §3, preserving the independent §4 access branch.
4. Inspect the affected controls, evidence and system, following each explanation path.
5. Record a named approval or rejection of the proposed plan.
6. Reload, reopen the saved analysis and export its JSON record.

An answer may be withheld even when passages were retrieved: semantic similarity alone does not establish support. Citation-ID validation checks response structure; it does not prove factual or legal correctness.

## How the parts fit

```mermaid
flowchart LR
    UI[Angular] --> API[FastAPI]
    API --> N[(Neo4j dependencies)]
    N --> G[Deterministic impact engine]
    API --> Q[(Qdrant passages)]
    Q --> L[LLM draft with references]
    G --> R[Human review]
    R --> S[(SQLite history)]
```

Neo4j is the canonical dependency store in connected mode. The backend reloads it for workspace views, analyses and reviews. Source passages remain a small curated fixture in `seed.py`; Qdrant stores their embeddings and metadata. Analyses retain graph/scenario snapshots and a revision, and reviews reject stale or duplicate final decisions.

## Read and verify

Start with the [Chinese learning guide](docs/learning-guide.zh-CN.md), then the [architecture and API notes](docs/architecture.md).

| File | Main responsibility |
| --- | --- |
| `regtrace/config.py` | Environment configuration and explicit offline mode |
| `regtrace/seed.py`, `models.py` | Example data and typed contracts |
| `regtrace/neo4j_store.py` | Initialize and read the canonical graph |
| `regtrace/graph.py` | Validate dependencies and explain impact paths |
| `regtrace/ai.py` | Embedding and answer-model HTTP boundary |
| `regtrace/vector_search.py` | Fingerprinted Qdrant indexing and retrieval |
| `regtrace/retrieval.py` | Offline retrieval baseline |
| `regtrace/store.py`, `api.py` | Review persistence and HTTP workflow |
| `frontend/src/app/` | Angular components, types and API service |

Run `python -m pytest` for the existing backend regression checks and `npm --prefix frontend run build` for frontend compilation. Backend tests explicitly use offline settings, so they do not require live databases or models. Connected behavior is checked separately by starting the configured services and following the workflow above.

## Data and scope

The organisation, internal policies, controls and evidence records are synthetic. Public-source entries are short authored summaries with links, including the [CSSF/BCL AI thematic review](https://www.cssf.lu/en/2025/05/second-thematic-review-on-the-use-of-artificial-intelligence-in-the-luxembourg-financial-sector/). That report provides context, not a binding rule catalogue. The fixture snapshot is **11 December 2026**.

There is no document-upload pipeline or live legislation monitoring yet. The local reviewer name is self-declared; authentication and enterprise authorization are future work. Technical evaluation runners and automatic evidence refresh are also outside this version. MIT license: see [LICENSE](LICENSE). Linked third-party materials retain their own rights and terms.
