"""FastAPI e-commerce server with sliding-window overload simulation and telemetry."""

from __future__ import annotations

import asyncio
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from config import DEFAULT_CONFIG, STATIC_DIR, TEMPLATES_DIR
from database import DatabaseManager
from monitoring import TrafficMonitor

db = DatabaseManager()
monitor = TrafficMonitor(DEFAULT_CONFIG)

EXEMPT_EXACT_PATHS = {
    "/health",
    "/dashboard",
    "/api/monitoring/metrics",
    "/api/monitoring/config",
    "/api/admin/reset",
    "/api/admin/reset-stock",
    "/api/experiments/export",
    "/api/experiments/clear",
    "/favicon.ico",
}
EXEMPT_PREFIXES = ("/static/",)


class PurchaseRequest(BaseModel):
    product_id: int
    quantity: int = Field(default=1, ge=1, le=10)


class MonitoringConfigUpdate(BaseModel):
    request_threshold: int | None = Field(default=None, ge=5, le=5000)
    time_window_seconds: float | None = Field(default=None, ge=1.0, le=300.0)
    recovery_period_seconds: float | None = Field(default=None, ge=2.0, le=300.0)


class ResetRequest(BaseModel):
    reset_counters: bool = False
    reset_stock: bool = False


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.init_db()
    yield
    db.close()


app = FastAPI(
    title="FlashGuard – E-commerce Bot Traffic & Overload Simulator",
    description="Phase 1 baseline e-commerce application demonstrating bot-driven HTTP 503 overload.",
    version="1.0.0",
    lifespan=lifespan,
)

STATIC_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


def _render_template(filename: str) -> str:
    path = TEMPLATES_DIR / filename
    return path.read_text(encoding="utf-8")


def _overload_html_page(remaining_seconds: float, window_count: int, threshold: int) -> str:
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>503 Service Unavailable – VoltMart (FlashGuard Simulation)</title>
  <style>
    body {{
      margin: 0; font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
      background: #0b1120; color: #f8fafc; min-height: 100vh;
      display: flex; align-items: center; justify-content: center; padding: 24px;
    }}
    .card {{
      max-width: 560px; width: 100%; background: #111827; border: 1px solid #ef4444;
      border-radius: 16px; padding: 32px; box-shadow: 0 20px 50px rgba(0,0,0,0.5);
    }}
    .badge {{
      display: inline-block; padding: 4px 12px; border-radius: 999px;
      background: rgba(239,68,68,0.18); color: #fca5a5; font-size: 12px; font-weight: 700;
      letter-spacing: 0.06em; text-transform: uppercase;
    }}
    h1 {{ margin: 14px 0 8px; font-size: 26px; color: #f87171; }}
    p {{ color: #cbd5e1; line-height: 1.6; margin: 0 0 16px; }}
    .meta {{
      background: #0f172a; border: 1px solid #1e293b; border-radius: 10px;
      padding: 14px; font-size: 14px; color: #94a3b8; margin-bottom: 20px;
    }}
    .actions {{ display: flex; gap: 12px; flex-wrap: wrap; }}
    a, button {{
      text-decoration: none; border: none; cursor: pointer; padding: 10px 18px;
      border-radius: 8px; font-weight: 600; font-size: 14px;
    }}
    .btn-primary {{ background: #3b82f6; color: #fff; }}
    .btn-secondary {{ background: #1e293b; color: #e2e8f0; }}
  </style>
</head>
<body>
  <div class="card">
    <span class="badge">HTTP 503 · Overload Simulated</span>
    <h1>Service Temporarily Unavailable</h1>
    <p>
      The e-commerce storefront is experiencing excessive request volume and has entered
      simulated overload protection. Automated recovery is in progress.
    </p>
    <div class="meta">
      <div><strong>Window Load:</strong> {window_count} / {threshold} requests</div>
      <div><strong>Estimated Recovery:</strong> {remaining_seconds:.1f} seconds</div>
    </div>
    <div class="actions">
      <a class="btn-primary" href="/dashboard">Open Live Monitoring Dashboard</a>
      <button class="btn-secondary" onclick="location.reload()">Retry Storefront</button>
    </div>
  </div>
</body>
</html>"""


@app.middleware("http")
async def monitoring_middleware(request: Request, call_next):
    path = request.url.path
    if path in EXEMPT_EXACT_PATHS or path.startswith(EXEMPT_PREFIXES):
        return await call_next(request)

    start = time.perf_counter()
    timestamp_iso = datetime.now(timezone.utc).isoformat()

    client_host = request.client.host if request.client else "127.0.0.1"
    client_id = request.headers.get("X-Client-ID") or f"browser-{client_host}"
    scenario = request.headers.get("X-Experiment-Scenario") or "interactive_browser"
    raw_label = (request.headers.get("X-Traffic-Label") or "normal").strip().lower()
    ground_truth_label = raw_label if raw_label in ("normal", "bot") else "normal"

    decision = monitor.evaluate_request(client_id)

    if not decision.allowed:
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        monitor.record_response(503, elapsed_ms)
        await asyncio.to_thread(
            db.log_request,
            timestamp=timestamp_iso,
            client_id=client_id,
            endpoint=path,
            http_method=request.method,
            response_status=503,
            response_time_ms=elapsed_ms,
            client_request_count=decision.client_request_count,
            window_request_count=decision.window_request_count,
            experiment_scenario=scenario,
            ground_truth_label=ground_truth_label,
        )

        accept_header = request.headers.get("accept", "")
        headers = {"Retry-After": str(max(1, int(round(decision.remaining_recovery_seconds))))}
        if "text/html" in accept_header and not path.startswith("/api/"):
            return HTMLResponse(
                content=_overload_html_page(
                    decision.remaining_recovery_seconds,
                    decision.window_request_count,
                    monitor.request_threshold,
                ),
                status_code=503,
                headers=headers,
            )

        return JSONResponse(
            status_code=503,
            headers=headers,
            content={
                "error": "Service Unavailable (Overload Simulated)",
                "status": decision.status.value,
                "reason": decision.reason,
                "remaining_recovery_seconds": decision.remaining_recovery_seconds,
                "window_request_count": decision.window_request_count,
                "request_threshold": monitor.request_threshold,
            },
        )

    try:
        response = await call_next(request)
        status_code = response.status_code
    except Exception as exc:  # pragma: no cover - defensive guard
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        monitor.record_response(500, elapsed_ms)
        await asyncio.to_thread(
            db.log_request,
            timestamp=timestamp_iso,
            client_id=client_id,
            endpoint=path,
            http_method=request.method,
            response_status=500,
            response_time_ms=elapsed_ms,
            client_request_count=decision.client_request_count,
            window_request_count=decision.window_request_count,
            experiment_scenario=scenario,
            ground_truth_label=ground_truth_label,
        )
        return JSONResponse(
            status_code=500,
            content={"error": "Internal server error", "detail": str(exc)},
        )

    elapsed_ms = (time.perf_counter() - start) * 1000.0
    monitor.record_response(status_code, elapsed_ms)
    await asyncio.to_thread(
        db.log_request,
        timestamp=timestamp_iso,
        client_id=client_id,
        endpoint=path,
        http_method=request.method,
        response_status=status_code,
        response_time_ms=elapsed_ms,
        client_request_count=decision.client_request_count,
        window_request_count=decision.window_request_count,
        experiment_scenario=scenario,
        ground_truth_label=ground_truth_label,
    )
    return response


# ---------------------------------------------------------------------------
# Storefront & E-commerce Endpoints (Protected / Monitored)
# ---------------------------------------------------------------------------


@app.get("/", response_class=HTMLResponse)
async def storefront_home() -> HTMLResponse:
    return HTMLResponse(content=_render_template("index.html"))


@app.get("/api/products")
async def get_products(category: str | None = None, flash_sale: bool = False) -> dict[str, Any]:
    items = db.list_products(category=category, flash_sale_only=flash_sale)
    return {"products": items, "count": len(items)}


@app.get("/api/products/{product_id}")
async def get_product_detail(product_id: int) -> dict[str, Any]:
    product = db.get_product(product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found.")
    return {"product": product}


@app.get("/api/flash-sale")
async def get_flash_sale() -> dict[str, Any]:
    flash_items = db.list_products(flash_sale_only=True)
    return {
        "flash_sale_active": True,
        "banner": "Lightning Drop · Up to 40% Off Limited Stock",
        "products": flash_items,
        "count": len(flash_items),
    }


@app.post("/api/buy")
async def buy_product(payload: PurchaseRequest) -> dict[str, Any]:
    ok, message, product = db.purchase_product(payload.product_id, payload.quantity)
    if product is None:
        raise HTTPException(status_code=404, detail=message)
    if not ok:
        raise HTTPException(status_code=409, detail=message)
    return {
        "status": "confirmed",
        "message": f"Order confirmed for {payload.quantity}x {product['name']}!",
        "product": product,
    }


@app.post("/api/flash-sale/buy")
async def buy_flash_sale_product(payload: PurchaseRequest) -> dict[str, Any]:
    product = db.get_product(payload.product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Flash-sale item not found.")
    if not product["is_flash_sale"]:
        raise HTTPException(status_code=400, detail="Product is not part of the active flash sale.")

    ok, message, updated = db.purchase_product(payload.product_id, payload.quantity)
    if not ok:
        raise HTTPException(status_code=409, detail=message)
    return {
        "status": "confirmed",
        "message": f"Flash Deal secured: {payload.quantity}x {updated['name']}!",
        "product": updated,
    }


# ---------------------------------------------------------------------------
# Health, Monitoring Dashboard & Administrative Endpoints (Always Accessible)
# ---------------------------------------------------------------------------


@app.get("/dashboard", response_class=HTMLResponse)
async def monitoring_dashboard() -> HTMLResponse:
    return HTMLResponse(content=_render_template("dashboard.html"))


@app.get("/health")
async def health_check() -> dict[str, Any]:
    snapshot = monitor.get_snapshot()
    return {
        "service": "FlashGuard E-Commerce Simulator",
        "status": snapshot["server_status"],
        "available": snapshot["server_status"] != "OVERLOAD SIMULATED",
        "window_request_count": snapshot["window_request_count"],
        "request_threshold": snapshot["request_threshold"],
        "remaining_recovery_seconds": snapshot["remaining_recovery_seconds"],
        "timestamp_utc": snapshot["timestamp_utc"],
    }


@app.get("/api/monitoring/metrics")
async def get_monitoring_metrics(limit: int = 35) -> dict[str, Any]:
    snapshot = monitor.get_snapshot()
    snapshot["recent_logs"] = db.get_recent_logs(limit=limit)
    snapshot["stored_log_count"] = db.get_log_count()
    return snapshot


@app.post("/api/monitoring/config")
async def update_monitoring_config(payload: MonitoringConfigUpdate) -> dict[str, Any]:
    updated = monitor.update_config(
        request_threshold=payload.request_threshold,
        time_window_seconds=payload.time_window_seconds,
        recovery_period_seconds=payload.recovery_period_seconds,
    )
    return {"message": "Monitoring configuration updated.", "config": updated}


@app.post("/api/admin/reset")
async def admin_reset(payload: ResetRequest | None = None) -> dict[str, Any]:
    reset_counters = payload.reset_counters if payload else False
    reset_stock = payload.reset_stock if payload else False
    if reset_stock:
        db.reset_stock()
    snapshot = monitor.manual_reset(reset_counters=reset_counters)
    return {"message": "Server status manually restored to NORMAL.", "snapshot": snapshot}


@app.post("/api/admin/reset-stock")
async def admin_reset_stock() -> dict[str, Any]:
    db.reset_stock()
    return {"message": "All product stock quantities restored to initial levels."}


@app.get("/api/experiments/export")
async def export_experiment_csv(scenario: str | None = None) -> FileResponse:
    csv_path, row_count = db.export_logs_to_csv(scenario=scenario)
    return FileResponse(
        path=str(csv_path),
        media_type="text/csv",
        filename=csv_path.name,
        headers={"X-Exported-Rows": str(row_count)},
    )


@app.post("/api/experiments/clear")
async def clear_experiment_data() -> dict[str, Any]:
    deleted = db.clear_logs()
    db.reset_stock()
    snapshot = monitor.manual_reset(reset_counters=True)
    return {
        "message": f"Cleared {deleted} logged requests, reset stock, and zeroed metrics.",
        "snapshot": snapshot,
    }


if __name__ == "__main__":
    uvicorn.run(
        "app:app",
        host=DEFAULT_CONFIG.host,
        port=DEFAULT_CONFIG.port,
        reload=False,
        log_level="info",
    )
