"""Generate deterministic, entirely synthetic incident data."""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from chaos.scenarios import SCENARIOS

ROOT = Path(__file__).resolve().parents[1]


def generate(scenario: str, count: int = 10_000, seed: int = 42, out: Path | None = None) -> Path:
    """Write JSONL logs, metrics, deploy history, and alert for one scenario."""
    if scenario not in SCENARIOS:
        raise ValueError(f"Unknown scenario {scenario}; choose from {', '.join(SCENARIOS)}")
    if not 10_000 <= count <= 50_000:
        raise ValueError("count must be between 10000 and 50000")
    spec = SCENARIOS[scenario]
    # Each scenario gets an independent stream, but remains reproducible for a seed.
    scenario_seed = int.from_bytes(hashlib.sha256(f"{scenario}:{seed}".encode()).digest()[:8], "big")
    rng = random.Random(scenario_seed)
    output = out or ROOT / "data" / "generated" / scenario
    output.mkdir(parents=True, exist_ok=True)
    end = datetime(2026, 1, 15, 12, 0, tzinfo=timezone.utc)
    start = end - timedelta(minutes=60)
    templates = {
        "S1": ("ERROR", "database connection failed: host=db-{id}.internal", "wrong_db_url"),
        "S2": ("ERROR", "connection pool exhausted: in_use={n} limit=100", "connection_pool_leak"),
        "S3": ("WARN", "worker memory elevated: rss={n}MB", "memory_leak"),
        "S4": ("ERROR", "database connection failed: host=db-{id}.internal", "wrong_db_url"),
    }
    level, message, cause = templates[scenario]
    # S4 has a much louder harmless ERROR cluster that should mislead naive ranking.
    cause_count = max(120, count // (3 if scenario != "S4" else 12))
    generated_logs = []
    deploy_time = end - timedelta(minutes=35)
    for i in range(count):
        is_cause = i < cause_count
        is_misleading = scenario == "S4" and cause_count <= i < count * 0.48
        # Failures begin after the synthetic deploy; background traffic spans the hour.
        low, high = (deploy_time, end) if is_cause or is_misleading else (start, end)
        ts = low + timedelta(microseconds=rng.randrange(max(1, int((high - low).total_seconds() * 1_000_000))))
        service = spec["service"] if rng.random() < 0.78 else rng.choice(["checkout", "payments", "inventory"])
        if is_misleading:
            msg = f"ERROR harmless cache refresh rejected key=cache-{rng.randrange(100000, 999999)}; retry scheduled"
            log_level = "ERROR"
        elif is_cause:
            if scenario == "S2":
                msg = f"connection pool exhausted: in_use=100 limit=100 waiting={rng.randrange(1, 26)}"
            else:
                msg = message.format(id=rng.randrange(100, 999), n=rng.randrange(95, 1100))
            log_level = level
        else:
            msg = rng.choice(["retrying request after transient timeout", "health check completed", "deprecated field ignored", "cache refresh completed", "request completed trace={id}"])
            if msg.startswith("request completed"):
                msg = msg.format(id=rng.randrange(100000, 999999))
            log_level = "WARN" if "deprecated" in msg else "INFO"
        row = {"timestamp": ts.isoformat(), "service": service, "level": log_level,
               "trace_id": str(uuid.UUID(int=rng.getrandbits(128))), "message": msg,
               "deploy_version": spec["deploy"] if ts > deploy_time else "previous"}
        generated_logs.append(row)
    generated_logs.sort(key=lambda row: row["timestamp"])
    with (output / "logs.jsonl").open("w", encoding="utf-8") as f:
        for row in generated_logs:
            f.write(json.dumps(row, separators=(",", ":")) + "\n")
    metrics = []
    for minute in range(60):
        progress = minute / 59
        metrics.append({"metric_id": f"MET-{scenario}-{minute:03d}", "timestamp": (start + timedelta(minutes=minute)).isoformat(),
                        "service": spec["service"], "latency_p95": round(120 + 850 * progress if scenario != "S2" else 120 + 700 * progress, 2),
                        "error_rate": round((0.01 + 0.41 * progress) if scenario in ("S1", "S4") else 0.01 + 0.10 * progress, 4),
                        "cpu": round(20 + 30 * progress, 2), "memory": round(40 + (56 * progress if scenario == "S3" else 5 * progress), 2),
                        "db_pool_in_use": round(20 + (80 * progress if scenario == "S2" else 8 * progress)), "root_cause_hint": cause if minute > 45 else "baseline"})
    (output / "metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    deploys = [{"version": "previous", "timestamp": (end - timedelta(hours=3)).isoformat(), "service": spec["service"], "config_diff": {"DATABASE_URL": "postgres://db-primary/synthetic"}, "author": "synthetic-ci", "notes": "known-good synthetic release"},
               {"version": spec["deploy"], "timestamp": (end - timedelta(minutes=35)).isoformat(), "service": spec["service"], "config_diff": {"DATABASE_URL": "postgres://db-invalid/synthetic" if cause == "wrong_db_url" else "unchanged", "POOL_SIZE": 100 if cause == "connection_pool_leak" else "unchanged"}, "author": "synthetic-ci", "notes": f"synthetic {spec['name']} scenario"}]
    (output / "deploys.json").write_text(json.dumps(deploys, indent=2), encoding="utf-8")
    alert = {"alert_id": f"ALT-{scenario}-{seed}", "service": spec["service"], "metric": spec["metric"], "threshold": spec["threshold"], "value": spec["value"], "timestamp": end.isoformat(), "severity_hint": spec["severity_hint"]}
    (output / "alert.json").write_text(json.dumps(alert, indent=2), encoding="utf-8")
    return output


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--scenario", required=True, choices=SCENARIOS)
    parser.add_argument("--lines", type=int, default=10_000)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    path = generate(args.scenario, args.lines, args.seed, args.out)
    print(f"Generated {args.scenario} synthetic incident data in {path}")
    for name in ("logs.jsonl", "metrics.json", "deploys.json", "alert.json"):
        print(f"  {name}: {(path / name).stat().st_size} bytes")


if __name__ == "__main__":
    main()
