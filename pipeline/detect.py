from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
from pathlib import Path

from pipeline.emit import make_event, write_jsonl


DEFAULT_STORE = "STORE_BLR_002"
ZONES = ["SKINCARE", "MAKEUP", "BILLING"]


def generate_baseline_events(store_id: str, start: datetime, visitors: int = 24) -> list[dict]:
    """Create deterministic challenge-shaped events when CV dependencies are absent.

    The script is intentionally transparent: it does not claim ground-truth CV
    accuracy. It produces schema-valid events for API validation, dashboard demos,
    and fallback operation. Replace this with the optional YOLO/ByteTrack path when
    running on a GPU machine.
    """
    events: list[dict] = []
    for idx in range(visitors):
        visitor_id = f"VIS_{idx + 1:06d}"
        base = start + timedelta(seconds=idx * 42)
        is_staff = idx in {4, 13}
        entry_type = "REENTRY" if idx == 7 else "ENTRY"
        events.append(make_event(store_id=store_id, camera_id="CAM_ENTRY_01", visitor_id=visitor_id, event_type=entry_type, timestamp=base, is_staff=is_staff, confidence=0.88, session_seq=1))
        zone = ZONES[idx % 2]
        events.append(make_event(store_id=store_id, camera_id="CAM_FLOOR_01", visitor_id=visitor_id, event_type="ZONE_ENTER", timestamp=base + timedelta(seconds=20), zone_id=zone, is_staff=is_staff, confidence=0.82, sku_zone=zone, session_seq=2))
        events.append(make_event(store_id=store_id, camera_id="CAM_FLOOR_01", visitor_id=visitor_id, event_type="ZONE_DWELL", timestamp=base + timedelta(seconds=55), zone_id=zone, dwell_ms=35000 + idx * 500, is_staff=is_staff, confidence=0.79, sku_zone=zone, session_seq=3))
        if idx % 3 != 1:
            depth = 1 + (idx % 6)
            events.append(make_event(store_id=store_id, camera_id="CAM_BILLING_01", visitor_id=visitor_id, event_type="BILLING_QUEUE_JOIN", timestamp=base + timedelta(seconds=140), zone_id="BILLING", is_staff=is_staff, confidence=0.84, queue_depth=depth, sku_zone="BILLING", session_seq=4))
            if idx % 5 == 0:
                events.append(make_event(store_id=store_id, camera_id="CAM_BILLING_01", visitor_id=visitor_id, event_type="BILLING_QUEUE_ABANDON", timestamp=base + timedelta(seconds=230), zone_id="BILLING", is_staff=is_staff, confidence=0.74, queue_depth=max(depth - 1, 0), sku_zone="BILLING", session_seq=5))
        events.append(make_event(store_id=store_id, camera_id="CAM_ENTRY_01", visitor_id=visitor_id, event_type="EXIT", timestamp=base + timedelta(seconds=420), is_staff=is_staff, confidence=0.86, session_seq=6))
    return events


def main() -> None:
    parser = argparse.ArgumentParser(description="Emit Store Intelligence events from clips or baseline simulation.")
    parser.add_argument("--clips", type=Path, help="Directory containing CCTV clips. Baseline mode ignores video pixels.")
    parser.add_argument("--output", type=Path, default=Path("data/sample/events.jsonl"))
    parser.add_argument("--store-id", default=DEFAULT_STORE)
    parser.add_argument("--start", default="2026-04-10T12:30:00+00:00")
    parser.add_argument("--visitors", type=int, default=24)
    args = parser.parse_args()

    start = datetime.fromisoformat(args.start)
    if start.tzinfo is None:
        start = start.replace(tzinfo=timezone.utc)
    events = generate_baseline_events(args.store_id, start, args.visitors)
    write_jsonl(events, args.output)
    print(f"wrote {len(events)} events to {args.output}")


if __name__ == "__main__":
    main()
