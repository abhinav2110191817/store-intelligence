# PROMPT: Write API smoke tests for the challenge acceptance gate: health, ingest, metrics, funnel, heatmap, and anomalies.
# CHANGES MADE: Covered the exact endpoint names from the problem statement and asserted JSON availability rather than brittle formatting.

from datetime import datetime, timezone

from fastapi.testclient import TestClient

from app.main import app
from pipeline.detect import generate_baseline_events


def test_acceptance_gate_endpoints():
    client = TestClient(app)
    events = generate_baseline_events("STORE_BLR_002", datetime(2026, 4, 10, tzinfo=timezone.utc), visitors=3)

    ingest = client.post("/events/ingest", json=events)
    assert ingest.status_code == 200
    assert ingest.json()["accepted"] == len(events)

    for path in [
        "/stores/STORE_BLR_002/metrics",
        "/stores/STORE_BLR_002/funnel",
        "/stores/STORE_BLR_002/heatmap",
        "/stores/STORE_BLR_002/anomalies",
        "/health",
    ]:
        response = client.get(path)
        assert response.status_code == 200
        assert response.json()
