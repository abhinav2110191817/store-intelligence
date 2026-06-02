from __future__ import annotations

from typing import Any

from pydantic import ValidationError

from app.models import IngestResponse, StoreEvent
from app.storage import insert_events


MAX_BATCH = 500


def ingest_payload(payload: list[dict[str, Any]]) -> IngestResponse:
    if len(payload) > MAX_BATCH:
        return IngestResponse(
            accepted=0,
            duplicates=0,
            rejected=len(payload),
            errors=[{"index": None, "message": "batch size exceeds 500 events"}],
        )

    valid: list[StoreEvent] = []
    errors: list[dict[str, Any]] = []
    seen_in_batch: set[str] = set()

    for index, raw in enumerate(payload):
        try:
            event = StoreEvent.model_validate(raw)
            if event.event_id in seen_in_batch:
                errors.append({"index": index, "event_id": event.event_id, "message": "duplicate in request"})
                continue
            seen_in_batch.add(event.event_id)
            valid.append(event)
        except ValidationError as exc:
            errors.append({"index": index, "message": exc.errors()})

    accepted, duplicates = insert_events(valid)
    return IngestResponse(
        accepted=accepted,
        duplicates=duplicates,
        rejected=len(errors),
        errors=errors,
    )
