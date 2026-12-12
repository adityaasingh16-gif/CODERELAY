"""Configurable synthetic FastAPI target for checkout, payments, and inventory."""
import os
from datetime import datetime, timezone

from fastapi import FastAPI


def create_app(service: str | None = None) -> FastAPI:
    service = service or os.getenv("SERVICE_NAME", "checkout")
    app = FastAPI(title=f"WarRoom {service} synthetic service")

    @app.get("/health")
    def health():
        return {"service": service, "status": "ok"}

    @app.get("/metrics")
    def metrics():
        return {"service": service, "latency_p95": 125.0, "error_rate": 0.01,
                "cpu": 22.0, "memory": 44.0, "db_pool_in_use": 18,
                "sampled_at": datetime.now(timezone.utc).isoformat()}

    @app.get("/")
    def root():
        return {"service": service, "message": "synthetic demo target"}

    return app


app = create_app()
