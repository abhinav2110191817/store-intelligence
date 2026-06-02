from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse

from app.analytics import anomalies_for_store, funnel_for_store, heatmap_for_store, metrics_for_store
from app.ingestion import ingest_payload
from app.logging_config import RequestLogMiddleware, configure_logging
from app.models import HealthResponse, IngestResponse
from app.storage import init_db, last_event_by_store


configure_logging()
app = FastAPI(title="Store Intelligence API", version="1.0.0")
app.add_middleware(RequestLogMiddleware)


@app.on_event("startup")
def startup() -> None:
    init_db()


@app.post("/events/ingest", response_model=IngestResponse)
def ingest(events: list[dict[str, Any]]) -> IngestResponse:
    try:
        return ingest_payload(events)
    except OSError as exc:
        raise HTTPException(status_code=503, detail={"error": "STORAGE_UNAVAILABLE"}) from exc


@app.get("/stores/{id}/metrics")
def metrics(id: str):
    return metrics_for_store(id)


@app.get("/stores/{id}/funnel")
def funnel(id: str):
    return funnel_for_store(id)


@app.get("/stores/{id}/heatmap")
def heatmap(id: str):
    return heatmap_for_store(id)


@app.get("/stores/{id}/anomalies")
def anomalies(id: str):
    return {"store_id": id, "anomalies": anomalies_for_store(id)}


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    now = datetime.now(timezone.utc)
    stores = {}
    for store_id, last_ts in last_event_by_store().items():
        parsed = datetime.fromisoformat(last_ts)
        lag = (now - parsed).total_seconds()
        stores[store_id] = {
            "last_event_timestamp": last_ts,
            "feed_status": "STALE_FEED" if lag > 600 else "OK",
        }
    return HealthResponse(status="OK", stores=stores)


@app.get("/", response_class=HTMLResponse)
def dashboard() -> str:
    return """
    <!doctype html>
    <html>
      <head>
        <title>Store Intelligence</title>
        <style>
          body { font-family: Arial, sans-serif; margin: 32px; color: #172033; }
          .grid { display: grid; grid-template-columns: repeat(4, minmax(140px, 1fr)); gap: 12px; }
          .card { border: 1px solid #d6dbe6; border-radius: 8px; padding: 16px; }
          .value { font-size: 28px; font-weight: 700; margin-top: 8px; }
          pre { background: #f6f8fb; padding: 16px; border-radius: 8px; overflow:auto; }
        </style>
      </head>
      <body>
        <h1>Brigade Store Live Metrics</h1>
        <div class="grid">
          <div class="card">Visitors<div id="visitors" class="value">0</div></div>
          <div class="card">Conversion<div id="conversion" class="value">0%</div></div>
          <div class="card">Queue<div id="queue" class="value">0</div></div>
          <div class="card">Abandonment<div id="abandon" class="value">0%</div></div>
        </div>
        <h2>Heatmap Payload</h2>
        <pre id="heatmap">{}</pre>
        <script>
          async function refresh() {
            const metrics = await fetch('/stores/STORE_BLR_002/metrics').then(r => r.json());
            const heatmap = await fetch('/stores/STORE_BLR_002/heatmap').then(r => r.json());
            visitors.textContent = metrics.unique_visitors;
            conversion.textContent = Math.round(metrics.conversion_rate * 100) + '%';
            queue.textContent = metrics.current_queue_depth;
            abandon.textContent = Math.round(metrics.abandonment_rate * 100) + '%';
            document.getElementById('heatmap').textContent = JSON.stringify(heatmap, null, 2);
          }
          refresh();
          setInterval(refresh, 2000);
        </script>
      </body>
    </html>
    """
