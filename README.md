# Store Intelligence System

This repository is a GitHub-ready submission for the Purplle/Apex Retail Store Intelligence challenge. It intentionally does not include raw CCTV footage, ZIP archives, store spreadsheets, or private datasets.

## What It Builds

The system converts retail CCTV-derived events into live store intelligence:

- `POST /events/ingest` validates and stores up to 500 events per batch with idempotency by `event_id`.
- `GET /stores/{id}/metrics` returns unique visitors, conversion rate, dwell, queue depth, and abandonment.
- `GET /stores/{id}/funnel` computes session-based entry to purchase funnel counts.
- `GET /stores/{id}/heatmap` returns zone frequency and dwell normalized for a grid heatmap.
- `GET /stores/{id}/anomalies` returns queue spikes, low conversion, and dead-zone warnings.
- `GET /health` reports last event timestamps and stale feed status.
- `/` serves a small live web dashboard that refreshes every two seconds.

## Setup In 5 Commands

```bash
git clone <your-private-repo-url>
cd store-intelligence
docker compose up --build
python -m pipeline.detect --output data/sample/events.jsonl
python -m pipeline.replay --events data/sample/events.jsonl --api-url http://127.0.0.1:8000
```

Open `http://127.0.0.1:8000/` for the live dashboard and `http://127.0.0.1:8000/docs` for OpenAPI.

## Running Against Challenge Files

Keep the downloaded dataset outside the repository. Example local layout:

```text
~/challenge-data/
  CCTV Footage/
    CAM 1.mp4
    CAM 2.mp4
    CAM 3.mp4
    CAM 4.mp4
    CAM 5.mp4
  Brigade_Bangalore_10_April_26.csv
  Brigade Road - Store layout.xlsx
```

Generate challenge-shaped events:

```bash
python -m pipeline.detect --clips "~/challenge-data/CCTV Footage" --output data/sample/events.jsonl --store-id STORE_BLR_002
```

Run real CCTV processing with YOLO + ByteTrack:

```bash
pip install -r requirements-cv.txt
python -m pipeline.detect_yolo --clips "~/challenge-data/CCTV Footage" --output data/sample/events.jsonl --store-id STORE_BLR_002 --frame-stride 5
```

`pipeline.detect_yolo` uses Ultralytics tracking mode with `bytetrack.yaml`, detects COCO `person` class only, maps camera tracks to `visitor_id`, emits `ENTRY`, `EXIT`, `ZONE_ENTER`, `ZONE_DWELL`, and `BILLING_QUEUE_JOIN`, and keeps confidence values in every event. The zone rectangles are normalized camera-coordinate defaults in `pipeline/detect_yolo.py`; tune those for the real camera angles before final scoring.

Load POS data. The loader accepts the challenge's simple `transaction_id,timestamp,basket_value_inr` shape and the provided Brigade CSV shape using `order_date`, `order_time`, `invoice_number`, and `NMV/total_amount`.

```bash
python -m pipeline.load_pos --csv "~/challenge-data/Brigade_Bangalore_10_April_26.csv"
```

Replay events:

```bash
python -m pipeline.replay --events data/sample/events.jsonl --api-url http://127.0.0.1:8000 --delay 1
```

## Tests

```bash
pip install -r requirements.txt
pytest --cov=app --cov=pipeline --cov-report=term-missing
```

Each test file includes the required `PROMPT` and `CHANGES MADE` header.

## Detection Note

The included `pipeline.detect` is a transparent deterministic baseline so the API, dashboard, event schema, and replay path work on a clean machine without model downloads. `pipeline.detect_yolo` is the real-video path for YOLO + ByteTrack and should be used when you have the challenge CCTV clips available locally.

The YOLO path is intentionally optional in the main Docker image to keep the acceptance gate fast and reliable. Install `requirements-cv.txt` only on the machine where you process the clips.
