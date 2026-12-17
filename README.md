# ReSeat

ReSeat is a wedding seating optimizer for AWS Winter Hacks 2026. The target is a verified arrangement for 400 or more guests, with minimum-disruption repair after a closure or RSVP change. This foundation runs a deterministic fixture through a React client and local asynchronous HTTP API. It requires no AWS credentials.

## Repository map

| Location | Contents |
| --- | --- |
| AGENTS.md, CONTRIBUTING.md | Shared Codex and Git workflow |
| docs/ | Project specification, architecture, decisions, workstreams and integration protocol |
| schemas/ | Canonical JSON Schema, OpenAPI and the two-guest example |
| backend/optimizer/ | Importable solve interface and future CP-SAT model, objectives and diagnosis |
| backend/api/, infra/ | Loopback fixture service, request validation and AWS handoff |
| frontend/ | Vite, React, TypeScript, Tailwind, generated types and mock/real adapters |
| backend/ai/, backend/tests/ | Optional parser boundary, contract checks, tiny fixture oracles and HTTP tests |
| datasets/fixtures/, benchmarks/ | Synthetic cases, recorded results, known invariants and planned benchmark interface |
| scripts/, .github/ | One-command mock run, CI workflow and PR template |

## Local setup

Use Git, Python 3.12 and Node 22.13.1 with npm 10.9.2. Run from the repository root. Python dependencies install inside .venv. Frontend installs use the committed npm lockfile.

**Windows PowerShell**

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -c backend/constraints.txt -r backend/requirements-dev.txt -r backend/optimizer/requirements.txt
npm.cmd --prefix frontend ci
```

**Linux or macOS**

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -c backend/constraints.txt -r backend/requirements-dev.txt -r backend/optimizer/requirements.txt
npm --prefix frontend ci
```

## Run the mock

For a one-command HTTP demonstration, run `python -m scripts.mock_workflow` with the environment active. On Windows use `.\.venv\Scripts\python.exe -m scripts.mock_workflow`. This starts an ephemeral server, creates an event, saves the two-guest scenario, polls a job, prints the fixture plan and exits.

For the browser, start the persistent server in one terminal with `python -m backend.api.mock_service` (Windows uses `.\.venv\Scripts\python.exe`). In another terminal run `npm --prefix frontend run dev` (PowerShell can use `npm.cmd`). Open the local URL printed by Vite and choose **Run seating workflow**. Expect QUEUED → RUNNING → SUCCEEDED, followed by Guest A at T1 and Guest B at T2. The page labels fixture provenance. Stop either process with Ctrl+C.

The default is mock mode. The root .env.example lists optional public frontend settings. Copy it to frontend/.env.local to override them. Restart Vite after editing. See docs/INTEGRATION.md for switching to an authenticated backend.

## Run checks

```sh
python -m pip check
python -m pytest -q backend/tests
python -m scripts.mock_workflow
npm --prefix frontend run types:generate
npm --prefix frontend run typecheck
npm --prefix frontend run build
```

On Windows use the same commands with `.\.venv\Scripts\python.exe` and `npm.cmd`. The Python suite validates both schema documents, resolves OpenAPI references, checks all catalog fixtures, and exercises HTTP status, version and publication behavior. A small exhaustive oracle checks the expected fixture outcomes. Real solver, cloud integration, independent production verification and 400-guest measurements are future work.

## Start a workstream

Read [the team tasks](docs/TASKS.md), [integration contract](docs/INTEGRATION.md) and [branch instructions](CONTRIBUTING.md). The initial solver entry point deliberately raises NotImplementedError. The mock service loads only recorded results listed in [the fixture catalog](datasets/fixtures/catalog.json).
