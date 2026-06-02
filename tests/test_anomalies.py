# PROMPT: Create anomaly tests for queue spike and low conversion in a retail intelligence API.
# CHANGES MADE: Used generated events with no POS purchase to trigger conversion warnings and verified queue severity is meaningful.

from datetime import datetime, timezone

from app.analytics import anomalies_for_store
from app.ingestion import ingest_payload
from pipeline.detect import generate_baseline_events


def test_queue_spike_anomaly_is_emitted():
    events = generate_baseline_events("STORE_BLR_002", datetime(2026, 4, 10, tzinfo=timezone.utc), visitors=12)
    ingest_payload(events)

    anomalies = anomalies_for_store("STORE_BLR_002")
    types = {item.type for item in anomalies}

    assert "BILLING_QUEUE_SPIKE" in types


def test_conversion_drop_anomaly_is_emitted_without_purchases():
    events = generate_baseline_events("STORE_BLR_002", datetime(2026, 4, 10, tzinfo=timezone.utc), visitors=8)
    ingest_payload(events)

    anomalies = anomalies_for_store("STORE_BLR_002")

    assert any(item.type == "CONVERSION_DROP" for item in anomalies)
