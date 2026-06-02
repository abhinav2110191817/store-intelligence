# CHOICES

## 1. Detection Model Choice

Options considered were YOLO with ByteTrack, RT-DETR with DeepSORT, MediaPipe-style person detection, and a deterministic baseline event generator. AI suggested YOLO plus ByteTrack as the best first implementation because it is common, fast, and well documented for retail person tracking. I agreed with that recommendation: YOLO handles person boxes, ByteTrack handles short-term identity, and a lightweight re-identification layer can later handle camera overlap and re-entry.

For this repository, I included both paths. `pipeline.detect` is the deterministic baseline generator used by tests and fast demos. `pipeline.detect_yolo` is the real CCTV detector: it uses Ultralytics tracking mode with `bytetrack.yaml`, person class filtering, per-camera zone rules, and confidence-preserving event emission. I kept YOLO dependencies in `requirements-cv.txt` instead of the base Docker image because the acceptance gate requires a system that runs immediately. A model download or GPU dependency should not make `docker compose up` fail before scoring begins.

## 2. Event Schema Rationale

The challenge provides a required schema, so the main decision was whether to store only cleaned behavioural events or also raw frame detections. AI suggested storing both to preserve auditability. I chose to store behavioural events in the core API because every required endpoint can be computed from that level: entries, exits, dwell, billing queue, abandonment, and re-entry. Raw detections are useful for debugging model quality but are not needed for the scoring harness.

The schema retains `confidence` even for low-quality observations. I intentionally do not suppress low-confidence events because the problem statement rewards confidence calibration. The `metadata` object is open-ended, which allows queue depth, SKU-zone labels, normalized detector centers, and session sequence to evolve without breaking the API. `visitor_id` is treated as a session token, not a person identity, which respects anonymisation while still supporting funnel logic.

## 3. API Architecture Choice

Options considered were FastAPI with SQLite, FastAPI with PostgreSQL, and a streaming architecture with Kafka plus analytical storage. AI suggested PostgreSQL as the most production-like default. I chose FastAPI plus SQLite for this take-home because it minimizes setup friction and still demonstrates the hard parts: schema validation, idempotent ingestion, session-based metrics, anomaly logic, health checks, structured logs, and test coverage.

The ingestion endpoint is batch-oriented with a 500-event limit because the problem statement requires that shape and because it gives natural backpressure. Invalid events return partial-success errors instead of crashing the batch. Metrics are computed on demand, which is simple and correct for the challenge scale. At 40 stores, the first bottleneck would be repeated analytical scans over the event table. The production upgrade would be a stream processor that maintains materialized aggregates by store and time window, with the REST API reading those aggregates.
