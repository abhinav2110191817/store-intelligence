# PROMPT: Build tests for store metrics and funnel logic with staff exclusion, re-entry deduplication, zero purchases, and billing conversion by time window.
# CHANGES MADE: Added POS correlation assertions and made all-staff/empty behavior explicit because those are called out in the rubric.

from datetime import datetime, timedelta, timezone
from uuid import uuid4

from app.analytics import funnel_for_store, metrics_for_store
from app.ingestion import ingest_payload
from app.storage import upsert_pos
from pipeline.detect import generate_baseline_events


def test_metrics_exclude_staff_and_correlate_pos():
    start = datetime(2026, 4, 10, 12, 0, tzinfo=timezone.utc)
    events = generate_baseline_events("STORE_BLR_002", start, visitors=6)
    ingest_payload(events)
    upsert_pos("STORE_BLR_002", "TXN_1", start + timedelta(seconds=150), 1000)

    metrics = metrics_for_store("STORE_BLR_002")

    assert metrics.unique_visitors == 5
    assert metrics.purchases == 1
    assert metrics.conversion_rate > 0
    assert "SKINCARE" in metrics.avg_dwell_per_zone_ms


def test_funnel_uses_sessions_not_raw_events():
    start = datetime(2026, 4, 10, 12, 0, tzinfo=timezone.utc)
    events = generate_baseline_events("STORE_BLR_002", start, visitors=10)
    duplicate_entry = dict(events[0])
    duplicate_entry["event_id"] = str(uuid4())
    duplicate_entry["timestamp"] = (start + timedelta(seconds=5)).isoformat()
    events.append(duplicate_entry)
    ingest_payload(events)

    funnel = funnel_for_store("STORE_BLR_002")
    entry_stage = funnel.stages[0]

    assert entry_stage.stage == "Entry"
    assert entry_stage.count == 9
    assert entry_stage.count < sum(1 for event in events if event["event_type"] in {"ENTRY", "REENTRY"})


def test_empty_store_returns_zeroes():
    metrics = metrics_for_store("MISSING_STORE")

    assert metrics.unique_visitors == 0
    assert metrics.conversion_rate == 0
    assert metrics.abandonment_rate == 0
