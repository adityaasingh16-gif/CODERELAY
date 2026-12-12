"""Small, ID-bearing read-only data access with automatic local fallback."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]


def _rows(path: Path):
    if path.suffix == ".jsonl":
        with path.open(encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    yield json.loads(line)
    elif path.exists():
        yield from json.loads(path.read_text(encoding="utf-8"))


def _incident_dir(scenario: str) -> Path:
    path = ROOT / "data" / "generated" / scenario
    if not path.exists():
        raise FileNotFoundError(f"No synthetic data for {scenario}; run scripts/seed_data.py")
    return path


class DirectFileReader:
    """Read the same generated files as the MCP tools, returning bounded output."""

    def search_logs(self, scenario: str, service: str | None = None, start: str | None = None,
                    end: str | None = None, level: str | None = None, query: str | None = None,
                    limit: int = 200) -> dict[str, Any]:
        rows = []
        for row in _rows(_incident_dir(scenario) / "logs.jsonl"):
            if service and row["service"] != service: continue
            if level and row["level"] != level: continue
            if query and query.lower() not in row["message"].lower(): continue
            if start and row["timestamp"] < start: continue
            if end and row["timestamp"] > end: continue
            rows.append({**row, "log_id": "LOG-" + hashlib.sha1((row["timestamp"] + row["trace_id"]).encode()).hexdigest()[:12]})
            if len(rows) >= max(1, min(limit, 500)): break
        return {"scenario": scenario, "count": len(rows), "logs": rows}

    def get_log_window(self, scenario: str, service: str, start: str | None = None,
                       end: str | None = None, limit: int = 200) -> dict[str, Any]:
        return self.search_logs(scenario, service, start, end, limit=limit)

    def get_metric(self, scenario: str, service: str, name: str, start: str | None = None,
                   end: str | None = None) -> dict[str, Any]:
        rows = [r for r in _rows(_incident_dir(scenario) / "metrics.json") if r["service"] == service and
                name in r and (not start or r["timestamp"] >= start) and (not end or r["timestamp"] <= end)]
        points = rows if len(rows) <= 240 else rows[:120] + rows[-120:]
        return {"metric": name, "count": len(rows), "points": [{"metric_id": r["metric_id"], "timestamp": r["timestamp"], "value": r[name]} for r in points]}

    def list_deploys(self, scenario: str, service: str, since: str | None = None) -> dict[str, Any]:
        rows = [r for r in _rows(_incident_dir(scenario) / "deploys.json") if r["service"] == service and (not since or r["timestamp"] >= since)]
        return {"deploys": rows}

    def get_deploy_diff(self, scenario: str, version: str) -> dict[str, Any]:
        return {"deploy": r for r in _rows(_incident_dir(scenario) / "deploys.json") if r["version"] == version}


class ToolGateway:
    """Try an injected MCP caller first; transparently fall back on tool failure."""
    def __init__(self, direct: DirectFileReader | None = None, mcp_call: Callable | None = None):
        self.direct = direct or DirectFileReader()
        self.mcp_call = mcp_call
        self.degraded_data_source = False

    def call(self, name: str, **kwargs):
        if self.mcp_call:
            try:
                return self.mcp_call(name, **kwargs)
            except Exception:
                self.degraded_data_source = True
        else:
            self.degraded_data_source = True
        return getattr(self.direct, name)(**kwargs)


def make_server(kind: str):
    """Construct an official MCP SDK v2 server exposing only a data domain."""
    from mcp.server import MCPServer
    from mcp.types import ToolAnnotations
    reader = DirectFileReader()
    server = MCPServer(f"WarRoom {kind} tools", instructions="Synthetic incident data only; all tools are read-only.")
    read_only = ToolAnnotations(read_only_hint=True, destructive_hint=False, open_world_hint=False)
    if kind == "logs":
        @server.tool(annotations=read_only)
        def search_logs(scenario: str, service: str | None = None, start: str | None = None, end: str | None = None, level: str | None = None, query: str | None = None, limit: int = 200) -> dict:
            """Search synthetic logs and return bounded rows with log IDs."""
            return reader.search_logs(scenario, service, start, end, level, query, limit)
        @server.tool(annotations=read_only)
        def get_log_window(scenario: str, service: str, start: str | None = None, end: str | None = None, limit: int = 200) -> dict:
            """Get a bounded window of synthetic service logs."""
            return reader.get_log_window(scenario, service, start, end, limit)
    elif kind == "metrics":
        @server.tool(annotations=read_only)
        def get_metric(scenario: str, service: str, name: str, start: str | None = None, end: str | None = None) -> dict:
            """Get synthetic metric points with stable metric IDs."""
            return reader.get_metric(scenario, service, name, start, end)
    elif kind == "deploys":
        @server.tool(annotations=read_only)
        def list_deploys(scenario: str, service: str, since: str | None = None) -> dict:
            """List synthetic deploy history for a service."""
            return reader.list_deploys(scenario, service, since)
        @server.tool(annotations=read_only)
        def get_deploy_diff(scenario: str, version: str) -> dict:
            """Get a synthetic config diff for one deploy version."""
            return reader.get_deploy_diff(scenario, version)
    else:
        raise ValueError(f"Unknown MCP domain: {kind}")
    return server
