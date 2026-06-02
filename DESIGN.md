# DESIGN

## Architecture Overview

This project is built as a complete but compact Store Intelligence System. The system starts with CCTV-derived behavioural events, ingests them through a FastAPI service, stores them idempotently in SQLite, and exposes business-level intelligence endpoints for metrics, funnel, heatmap, anomalies, and operational health. The north star is offline store conversion rate, so the data model is session-oriented rather than raw-frame-oriented.

The repository has three layers. The `pipeline` package is responsible for event production. `pipeline.detect` emits deterministic schema-valid events so the system can be reviewed and demonstrated without GPU access or downloading model weights. `pipeline.detect_yolo` is the real-video path: it runs Ultralytics YOLO in tracking mode with ByteTrack, filters to the person class, converts tracker IDs into visitor session tokens, and emits the behavioural event schema expected by the API. The baseline is intentionally retained as a fallback; the YOLO path is the one to run against local CCTV clips.

The `app` package is the intelligence layer. `models.py` defines the event contract using Pydantic with strict validation. `ingestion.py` accepts partial-success batches up to 500 events, rejects malformed rows, and keeps `event_id` idempotent. `storage.py` uses SQLite because the challenge accepts it and because it is easy for reviewers to run with `docker compose up`. Analytics are computed from persisted events at request time so the response reflects the current stream rather than a stale cache.

The dashboard is served by FastAPI at `/`. It is deliberately simple: four KPI cards and a heatmap payload that refresh every two seconds. This proves that event replay, ingestion, storage, and intelligence APIs are connected in a live loop. A terminal dashboard could be added later, but a browser page is easier for reviewers to inspect quickly.

## Event Flow

1. CCTV clips are processed or simulated by `pipeline.detect`.
2. For real footage, `pipeline.detect_yolo` processes `.mp4` clips, applies normalized camera-zone rules, and writes JSONL using the required schema.
3. `pipeline.replay` posts those events to `/events/ingest`.
4. The API validates, deduplicates, and stores events.
5. Metrics, funnel, heatmap, anomalies, and health endpoints derive business answers from the event store.

## Edge Case Handling

Staff are retained in storage with `is_staff=true` but excluded from customer metrics. Re-entry events use the same `visitor_id`, so the funnel counts sessions rather than raw entry events. Group handling is represented by one event per visitor, not one event per group. Low confidence values are stored rather than suppressed, which allows downstream consumers to decide whether to filter or flag results. Empty stores return zero-valued metrics rather than nulls or 5xx responses. Queue abandonment is represented as its own event and contributes to abandonment rate.

The YOLO detector handles groups by emitting one event per tracked person box. Partial occlusion is handled through ByteTrack persistence and by preserving low confidence values instead of hiding them. Zone logic is currently rule-based using normalized rectangles because the layout file supplied with the challenge is visual rather than a clean machine-readable zone table. Staff classification remains a documented limitation unless uniform-color or manually labelled staff heuristics are calibrated for the provided videos.

## AI-Assisted Decisions

An LLM was used to pressure-test the event schema against the required endpoints. It suggested keeping raw detections and business events in separate tables. I chose a single event table for this submission because the scoring harness focuses on the required event schema and API outputs, and a single table reduces reviewer setup risk. The design still allows raw detections to be added later.

An LLM suggested PostgreSQL plus Redis for production readiness. I overrode that for SQLite because the acceptance gate rewards a clean `docker compose up` path and the challenge FAQ explicitly says SQLite is fine. If this system were scaled to 40 live stores, I would move ingestion to Kafka or Redpanda and use PostgreSQL/ClickHouse for retention and analytical queries.

An LLM also suggested using a VLM for staff and zone classification. I kept the first implementation rule-driven because the provided footage is anonymised and the store layout can define camera-zone mappings. I then added a YOLO/ByteTrack detector for actual person tracking while keeping zones deterministic. A VLM can be useful for auditing difficult frames, but a deterministic zone map is easier to explain, test, and tune during an interview.
