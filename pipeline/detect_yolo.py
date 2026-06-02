from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable

from pipeline.emit import make_event, write_jsonl


PERSON_CLASS_ID = 0
DEFAULT_FPS = 15.0


@dataclass(frozen=True)
class Zone:
    zone_id: str
    rect: tuple[float, float, float, float]


@dataclass
class TrackState:
    visitor_id: str
    first_seen: datetime
    last_seen: datetime
    last_center: tuple[float, float]
    zones_inside: set[str] = field(default_factory=set)
    zone_entered_at: dict[str, datetime] = field(default_factory=dict)
    dwell_emitted_slots: set[tuple[str, int]] = field(default_factory=set)
    entry_emitted: bool = False
    exit_emitted: bool = False
    session_seq: int = 0


CAMERA_PROFILES: dict[str, dict] = {
    "CAM_ENTRY_01": {
        "entry_line": 0.50,
        "entry_direction": "right",
        "zones": [Zone("ENTRY_THRESHOLD", (0.00, 0.00, 1.00, 1.00))],
    },
    "CAM_FLOOR_01": {
        "entry_line": None,
        "entry_direction": "right",
        "zones": [
            Zone("SKINCARE", (0.05, 0.20, 0.48, 0.95)),
            Zone("MAKEUP", (0.48, 0.20, 0.76, 0.95)),
            Zone("BILLING", (0.76, 0.15, 0.98, 0.95)),
        ],
    },
    "CAM_BILLING_01": {
        "entry_line": None,
        "entry_direction": "right",
        "zones": [Zone("BILLING", (0.05, 0.15, 0.98, 0.95))],
    },
}


def center_from_xyxy(xyxy: Iterable[float]) -> tuple[float, float]:
    x1, y1, x2, y2 = xyxy
    return ((x1 + x2) / 2.0, (y1 + y2) / 2.0)


def normalize_center(center: tuple[float, float], width: int, height: int) -> tuple[float, float]:
    x, y = center
    return (x / max(width, 1), y / max(height, 1))


def in_zone(point: tuple[float, float], zone: Zone) -> bool:
    x, y = point
    x1, y1, x2, y2 = zone.rect
    return x1 <= x <= x2 and y1 <= y <= y2


def camera_id_for_clip(clip: Path, index: int) -> str:
    name = clip.stem.upper().replace(" ", "")
    if "1" in name:
        return "CAM_ENTRY_01"
    if "2" in name or "3" in name:
        return "CAM_FLOOR_01"
    if "4" in name or "5" in name:
        return "CAM_BILLING_01"
    return f"CAM_{index + 1:02d}"


def _next_seq(state: TrackState) -> int:
    state.session_seq += 1
    return state.session_seq


def update_track_events(
    *,
    state: TrackState,
    store_id: str,
    camera_id: str,
    timestamp: datetime,
    center_norm: tuple[float, float],
    confidence: float,
    active_billing_tracks: int,
    profile: dict,
) -> list[dict]:
    events: list[dict] = []
    entry_line = profile.get("entry_line")

    if not state.entry_emitted:
        state.entry_emitted = True
        events.append(
            make_event(
                store_id=store_id,
                camera_id=camera_id,
                visitor_id=state.visitor_id,
                event_type="ENTRY",
                timestamp=timestamp,
                confidence=confidence,
                session_seq=_next_seq(state),
            )
        )

    if entry_line is not None and not state.exit_emitted:
        previous_x = state.last_center[0]
        current_x = center_norm[0]
        crossed_out = previous_x >= entry_line > current_x
        if crossed_out:
            state.exit_emitted = True
            events.append(
                make_event(
                    store_id=store_id,
                    camera_id=camera_id,
                    visitor_id=state.visitor_id,
                    event_type="EXIT",
                    timestamp=timestamp,
                    confidence=confidence,
                    session_seq=_next_seq(state),
                )
            )

    for zone in profile["zones"]:
        if zone.zone_id == "ENTRY_THRESHOLD":
            continue
        inside = in_zone(center_norm, zone)
        was_inside = zone.zone_id in state.zones_inside

        if inside and not was_inside:
            state.zones_inside.add(zone.zone_id)
            state.zone_entered_at[zone.zone_id] = timestamp
            events.append(
                make_event(
                    store_id=store_id,
                    camera_id=camera_id,
                    visitor_id=state.visitor_id,
                    event_type="ZONE_ENTER",
                    timestamp=timestamp,
                    zone_id=zone.zone_id,
                    confidence=confidence,
                    sku_zone=zone.zone_id,
                    session_seq=_next_seq(state),
                )
            )
            if zone.zone_id == "BILLING":
                events.append(
                    make_event(
                        store_id=store_id,
                        camera_id=camera_id,
                        visitor_id=state.visitor_id,
                        event_type="BILLING_QUEUE_JOIN",
                        timestamp=timestamp,
                        zone_id="BILLING",
                        confidence=confidence,
                        queue_depth=max(active_billing_tracks - 1, 0),
                        sku_zone="BILLING",
                        session_seq=_next_seq(state),
                    )
                )

        if inside:
            entered_at = state.zone_entered_at.get(zone.zone_id, timestamp)
            dwell_ms = int((timestamp - entered_at).total_seconds() * 1000)
            slot = dwell_ms // 30000
            if slot >= 1 and (zone.zone_id, slot) not in state.dwell_emitted_slots:
                state.dwell_emitted_slots.add((zone.zone_id, slot))
                events.append(
                    make_event(
                        store_id=store_id,
                        camera_id=camera_id,
                        visitor_id=state.visitor_id,
                        event_type="ZONE_DWELL",
                        timestamp=timestamp,
                        zone_id=zone.zone_id,
                        dwell_ms=dwell_ms,
                        confidence=confidence,
                        sku_zone=zone.zone_id,
                        session_seq=_next_seq(state),
                    )
                )

        if not inside and was_inside:
            state.zones_inside.remove(zone.zone_id)

    state.last_seen = timestamp
    state.last_center = center_norm
    return events


def process_video(
    *,
    video_path: Path,
    store_id: str,
    camera_id: str,
    start_time: datetime,
    model_name: str,
    conf: float,
    frame_stride: int,
) -> list[dict]:
    try:
        from ultralytics import YOLO
    except ImportError as exc:
        raise RuntimeError(
            "YOLO dependencies are missing. Install them with: "
            "python -m pip install -r requirements-cv.txt"
        ) from exc

    model = YOLO(model_name)
    profile = CAMERA_PROFILES.get(camera_id, CAMERA_PROFILES["CAM_FLOOR_01"])
    tracks: dict[int, TrackState] = {}
    events: list[dict] = []

    results = model.track(
        source=str(video_path),
        tracker="bytetrack.yaml",
        classes=[PERSON_CLASS_ID],
        conf=conf,
        persist=True,
        stream=True,
        verbose=False,
    )

    for frame_idx, result in enumerate(results):
        if frame_stride > 1 and frame_idx % frame_stride != 0:
            continue
        timestamp = start_time + timedelta(seconds=frame_idx / DEFAULT_FPS)
        boxes = getattr(result, "boxes", None)
        if boxes is None or boxes.id is None:
            continue

        height, width = result.orig_shape[:2]
        active_billing_tracks = 0
        observations: list[tuple[int, tuple[float, float], float]] = []

        for box in boxes:
            track_id = int(box.id.item())
            confidence = float(box.conf.item())
            point = normalize_center(center_from_xyxy(box.xyxy[0].tolist()), width, height)
            observations.append((track_id, point, confidence))
            if any(zone.zone_id == "BILLING" and in_zone(point, zone) for zone in profile["zones"]):
                active_billing_tracks += 1

        for track_id, point, confidence in observations:
            visitor_id = f"VIS_{camera_id}_{track_id:06d}"
            state = tracks.setdefault(
                track_id,
                TrackState(
                    visitor_id=visitor_id,
                    first_seen=timestamp,
                    last_seen=timestamp,
                    last_center=point,
                ),
            )
            events.extend(
                update_track_events(
                    state=state,
                    store_id=store_id,
                    camera_id=camera_id,
                    timestamp=timestamp,
                    center_norm=point,
                    confidence=confidence,
                    active_billing_tracks=active_billing_tracks,
                    profile=profile,
                )
            )

    return events


def main() -> None:
    parser = argparse.ArgumentParser(description="Run YOLO + ByteTrack on CCTV clips and emit Store Intelligence events.")
    parser.add_argument("--clips", type=Path, required=True, help="Directory containing .mp4 CCTV clips.")
    parser.add_argument("--output", type=Path, default=Path("data/sample/events.jsonl"))
    parser.add_argument("--store-id", default="STORE_BLR_002")
    parser.add_argument("--start", default="2026-04-10T12:30:00+00:00")
    parser.add_argument("--model", default="yolo11n.pt")
    parser.add_argument("--conf", type=float, default=0.25)
    parser.add_argument("--frame-stride", type=int, default=5, help="Process every Nth frame for faster CPU runs.")
    args = parser.parse_args()

    start = datetime.fromisoformat(args.start)
    if start.tzinfo is None:
        start = start.replace(tzinfo=timezone.utc)

    clips = sorted(args.clips.glob("*.mp4"))
    if not clips:
        raise SystemExit(f"no .mp4 clips found in {args.clips}")

    events: list[dict] = []
    for index, clip in enumerate(clips):
        camera_id = camera_id_for_clip(clip, index)
        print(f"processing {clip.name} as {camera_id}")
        events.extend(
            process_video(
                video_path=clip,
                store_id=args.store_id,
                camera_id=camera_id,
                start_time=start,
                model_name=args.model,
                conf=args.conf,
                frame_stride=args.frame_stride,
            )
        )

    write_jsonl(events, args.output)
    print(f"wrote {len(events)} YOLO/ByteTrack events to {args.output}")


if __name__ == "__main__":
    main()
