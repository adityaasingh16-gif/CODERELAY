"""Context engineering: template clustering and bounded evidence summaries."""
from __future__ import annotations
import hashlib
import json
import re
from collections import defaultdict
from typing import Any
from pydantic import BaseModel

_MASKS = [(re.compile(r"\b[0-9a-f]{8}-[0-9a-f-]{27,}\b", re.I), "<UUID>"),
          (re.compile(r"\b[0-9a-f]{12,}\b", re.I), "<ID>"),
          (re.compile(r"\b\d+(?:\.\d+)?\b"), "<N>")]

class LogCluster(BaseModel):
    cluster_id: str
    template: str
    count: int
    first_seen: str
    last_seen: str
    sample_line: str
    levels: list[str]

class ContextSummary(BaseModel):
    clusters: list[LogCluster]
    total_lines: int
    filtered_lines: int
    anomaly_stats: dict[str, int]
    input_tokens_estimate: int
    output_tokens_estimate: int
    truncated: bool

def template_for(message: str) -> str:
    for pattern, replacement in _MASKS:
        message = pattern.sub(replacement, message)
    return message

def estimate_tokens(value: Any) -> int:
    return max(1, (len(json.dumps(value, ensure_ascii=False, default=str)) + 3) // 4)

def summarize_logs(rows: list[dict], *, start: str | None = None, end: str | None = None,
                   top_k: int = 5, input_budget: int = 1500, output_budget: int = 400) -> ContextSummary:
    """Summarize an arbitrary log volume into bounded evidence clusters."""
    filtered = [r for r in rows if (not start or r["timestamp"] >= start) and (not end or r["timestamp"] <= end)]
    groups = defaultdict(list)
    for row in filtered:
        groups[template_for(row["message"])].append(row)
    clusters = []
    for template, items in groups.items():
        items.sort(key=lambda x: x["timestamp"])
        clusters.append(LogCluster(cluster_id="CL-" + hashlib.sha1(template.encode()).hexdigest()[:10], template=template,
            count=len(items), first_seen=items[0]["timestamp"], last_seen=items[-1]["timestamp"],
            sample_line=items[0]["message"], levels=sorted({x["level"] for x in items})))
    def rank(c):
        s = c.template.lower()
        priority = 2 if any(x in s for x in ("database connection failed", "pool exhausted", "memory elevated")) else 1 if any(x in s for x in ("error", "failed", "exhausted")) else 0
        return priority, c.count
    clusters.sort(key=rank, reverse=True)
    kept = clusters[:max(1, top_k)]
    input_est = estimate_tokens([c.model_dump() for c in kept])
    truncated = input_est > input_budget or len(kept) < len(clusters)
    while kept and estimate_tokens([c.model_dump() for c in kept]) > min(input_budget, output_budget):
        kept.pop(); truncated = True
    output_est = estimate_tokens([c.model_dump() for c in kept])
    return ContextSummary(clusters=kept, total_lines=len(rows), filtered_lines=len(filtered),
        anomaly_stats={"error_lines": sum(r["level"] == "ERROR" for r in filtered), "templates": len(groups)},
        input_tokens_estimate=input_est, output_tokens_estimate=output_est, truncated=truncated)
