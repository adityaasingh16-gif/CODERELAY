# WarRoom (prototype)

WarRoom is a synthetic incident-response demo. The current prototype covers
deterministic incident data generation, read-only MCP data tools with a direct
file fallback, and bounded log context summaries. It does not execute fixes.

## Setup

Use Python 3.11 or newer, then create an environment and install dependencies:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Generate an incident with `python scripts/seed_data.py --scenario S1`. Scenarios
S1–S4 accept `--seed` and `--lines` (10,000–50,000). Files are written to
`data/generated/<scenario>` and are ignored by Git.

Run a demo target using `.\.venv\Scripts\python.exe -m uvicorn
services.service_app:app --port 8000`. Select `checkout`, `payments`, or
`inventory` with the `SERVICE_NAME` environment variable. The service exposes
`/health` and `/metrics`.

Each MCP server is a separate stdio process, for example
`python mcp/logs_mcp.py`. `metrics_mcp.py` and `deploy_mcp.py` expose the other
read-only domains. The official Python MCP SDK v2 is used. `ToolGateway` switches
to `DirectFileReader` after an MCP call fails and sets `degraded_data_source`.

Run phase checks with `python -m unittest discover -s tests -v`.

## Context handling

`agent/context.py` filters by time, masks variable IDs and numbers, groups logs
into stable clusters, prioritizes likely cause templates, and caps the output at
five clusters and a configurable token estimate. Output includes cluster IDs,
counts, first/last timestamps, sample lines, anomaly counts, and truncation state.

## Current limits

Generated service files are synthetic fixtures, not live service telemetry.
MCP servers and fallback read those fixtures only. The fallback state is exposed
to callers, but it is not yet surfaced in a report. Agent orchestration,
approvals, sandbox verification, memory, skills, and TrueForge integration are
not implemented yet. TrueForge remains unintegrated pending official docs/SDK
notes.
