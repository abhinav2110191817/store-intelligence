# PROMPT: Generate FastAPI ingestion tests for a retail event API that validates schema, supports partial success, and is idempotent by event_id.
# CHANGES MADE: Kept the tests focused on challenge edge cases, used the local deterministic event generator, and asserted duplicate behavior explicitly.

from datetime import datetime, timezone

from app.ingestion import ingest_payload
from pipeline.detect import generate_baseline_events


def test_ingest_is_idempotent():
    events = generate_baseline_events("STORE_BLR_002", datetime(2026, 4, 10, tzinfo=timezone.utc), visitors=2)
    first = ingest_payload(events)
    second = ingest_payload(events)

    assert first.accepted == len(events)
    assert first.duplicates == 0
    assert second.accepted == 0
    assert second.duplicates == len(events)


def test_ingest_partial_success_for_bad_event():
    events = generate_baseline_events("STORE_BLR_002", datetime(2026, 4, 10, tzinfo=timezone.utc), visitors=1)
    bad = dict(events[0])
    bad["confidence"] = 2.0

    response = ingest_payload([bad, events[1]])

    assert response.accepted == 1
    assert response.rejected == 1
    assert response.errors[0]["index"] == 0
