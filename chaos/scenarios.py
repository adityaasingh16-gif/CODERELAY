"""Deterministic definitions for the synthetic WarRoom incident scenarios."""

SCENARIOS = {
    "S1": {"name": "bad_deploy", "service": "checkout", "metric": "error_rate", "threshold": 0.05, "value": 0.42, "severity_hint": "critical", "root": "wrong_db_url", "deploy": "v1.4.2"},
    "S2": {"name": "db_pool_exhaustion", "service": "payments", "metric": "db_pool_in_use", "threshold": 90, "value": 100, "severity_hint": "high", "root": "connection_pool_leak", "deploy": "v2.1.0"},
    "S3": {"name": "memory_leak", "service": "inventory", "metric": "memory", "threshold": 85, "value": 96, "severity_hint": "high", "root": "memory_leak", "deploy": "v3.0.1"},
    "S4": {"name": "misleading_symptom", "service": "checkout", "metric": "error_rate", "threshold": 0.05, "value": 0.31, "severity_hint": "critical", "root": "wrong_db_url", "deploy": "v1.4.2"},
}
