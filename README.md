# RegTrace

**A small regulatory knowledge workflow with explainable change impact and human review.**

RegTrace is an open-source learning prototype for a fictional Luxembourg fund manager. Search a small source collection, simulate a change to an internal policy, model or prompt, inspect the exact dependency paths, and record a human decision on the resulting reassessment plan.

The first version keeps the logic visible: curated data, explicit relationships, deterministic traversal, local search and SQLite persistence. FastAPI provides the backend; an Angular application presents the workflow. No LLM account is required.

![RegTrace Angular workspace](docs/screenshots/workspace.jpg)

## What you can do

- Search source passages and inspect their provenance, version and citations.
- Explore a small graph connecting sources, requirements, controls, systems and evidence.
- Simulate a change and see **why each item is affected**, with a path back to the changed node.
- See which recorded items are unaffected by the known dependencies.
- Approve or reject a proposed reassessment plan with a reviewer name and rationale.
- Reopen the persisted review history and export an analysis as JSON.

## Run locally

Requires Python 3.11 or newer and Node.js 24 LTS with npm. The frontend uses Angular 21 and standalone TypeScript components.

```bash
git clone https://github.com/kudouhei/regulatory-knowledge-workflow.git
cd regulatory-knowledge-workflow
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[dev]'
npm --prefix frontend ci
npm --prefix frontend run build
python -m regtrace
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). Interactive API documentation is available at [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs).

Choose another port with `python -m regtrace --port 8001`. The default database is `.data/regtrace.sqlite3`; set `REGTRACE_DB_PATH` to use another local database file. Database files and local environment files are excluded from Git.

The Angular build writes generated browser assets to `regtrace/static/`, which FastAPI serves. Rebuild after changing frontend source. Generated assets are excluded from Git; `frontend/` contains the editable source and its dependency lockfile.

## Frontend development

Run the backend in one terminal with the Python environment activated:

```bash
python -m regtrace
```

Run the Angular development server in a second terminal:

```bash
npm --prefix frontend ci
npm --prefix frontend start
```

Open [http://localhost:4200](http://localhost:4200). The development server proxies `/api` requests to the backend at `127.0.0.1:8000`; edits to Angular source update the development view. Use the build-and-run steps above to test the combined application on port 8000.

## A five-minute walkthrough

1. Search for citation, human review or AI governance requirements. Read the returned source passages and distinguish internal policy from public context.
2. Select a simulated internal-policy, model or prompt change. The policy scenario changes only §2 and §3; its independent §4 access rule is unchanged.
3. Run the analysis. Follow a finding's path from the changed node to a requirement, control, system or evidence record.
4. Compare affected items with the unaffected list. An explanation is based on the recorded relationships, not an automatic legal interpretation.
5. Enter a reviewer name and rationale, then approve or reject the **reassessment plan**.
6. Reload the page, reopen the saved analysis and export its JSON record.

Approval records a decision on the plan. It does not update a real model or policy, run technical tests, refresh evidence or certify a system.

## How it works

```mermaid
flowchart LR
    S[Source] --> R[Requirement]
    R --> C[Control]
    M[Model or prompt] --> C
    C --> A[AI system]
    C --> E[Evidence]
    C --> I[Impact findings and paths]
    I --> H[Human review]
    H --> D[(SQLite history)]
```

The graph is a small, curated data structure. It does not need a graph database. The CSSF contextual edge is visible but never propagates impact. The source search uses local BM25-style ranking and returns extractive passages; it does not generate an LLM answer or claim that a citation proves legal sufficiency. Queries without enough source support produce an abstention.

Analyses capture the graph revision, graph snapshot and scenario they were created against, so historical explanations survive later example-data edits. Review checks the revision again, and the database prevents two final decisions on the same analysis. Unconfirmed mappings are excluded with warnings and block approval until resolved in a fresh analysis.

## Project map

| File | Responsibility |
| --- | --- |
| `regtrace/seed.py` | Example sources, graph and change scenarios |
| `regtrace/models.py` | Typed data contracts |
| `regtrace/graph.py` | Graph validation, revision and impact paths |
| `regtrace/retrieval.py` | Local source retrieval and abstention |
| `regtrace/store.py` | SQLite analyses and review records |
| `regtrace/api.py` | HTTP endpoints and application composition |
| `regtrace/__main__.py` | Local server entry point |
| `frontend/src/app/app.component.ts` | Angular application composition |
| `frontend/src/app/models.ts` | Typed frontend API contracts |
| `frontend/src/app/api.service.ts` | Angular HTTP service |
| `frontend/src/app/*.component.ts` | Workflow interface components and templates |
| `frontend/angular.json` | Frontend build and development configuration |
| `regtrace/static/` | Generated Angular assets served by FastAPI |
| `tests/` | Behavioral checks for the workflow |

Start with the [Chinese learning guide](docs/learning-guide.zh-CN.md), then read the [architecture and API notes](docs/architecture.md).

## Verify

```bash
python -m pytest
```

Backend tests run without building the frontend. GitHub Actions runs the test suite on Python 3.11, 3.12 and 3.13, and builds the Angular frontend in a separate Node.js 24 job.

## Data and scope

The example organisation, internal policies, controls and evidence records are synthetic. Public-source entries are short, authored contextual summaries with links, including the [CSSF/BCL AI thematic review](https://www.cssf.lu/en/2025/05/second-thematic-review-on-the-use-of-artificial-intelligence-in-the-luxembourg-financial-sector/). That review is context, not a binding rule catalogue. The fixture snapshot is **11 December 2026**; the application does not monitor live regulatory updates.

This is a local, single-user prototype. The reviewer name is self-declared and is not an authenticated identity. There is no enterprise authorization, independent approval enforcement, automated regulatory classification or production deployment configuration. Treat recorded dependency mappings as reviewed example assumptions; a deterministic path can still be incomplete or wrong if the mapping is incomplete or wrong.

## A deliberate extension path

1. Add and test a few more curated sources and dependencies.
2. Introduce LLM-assisted extraction or answers while preserving source spans, review and abstention.
3. Connect executable tests and versioned artifacts to reassessment actions.
4. Add authenticated identities, authorization and independent review policies.
5. Add external connectors and background jobs when real workflow requirements justify them.

The learning guide explains these stages. Keep the current end-to-end example working while extending one layer at a time.

## License

MIT. See [LICENSE](LICENSE). Linked third-party materials retain their own rights and terms.
