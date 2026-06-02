# PROMPT: Add lightweight tests for YOLO detector helper functions without requiring model downloads or CCTV files.
# CHANGES MADE: Tested zone geometry, camera mapping, and event emission state transitions so CI remains fast and deterministic.

from datetime import datetime, timedelta, timezone
from pathlib import Path

from pipeline.detect_yolo import (
    CAMERA_PROFILES,
    camera_id_for_clip,
    center_from_xyxy,
    in_zone,
    normalize_center,
    update_track_events,
    Zone,
    TrackState,
)


def test_camera_id_for_clip_maps_challenge_names():
    assert camera_id_for_clip(Path("CAM 1.mp4"), 0) == "CAM_ENTRY_01"
    assert camera_id_for_clip(Path("CAM 3.mp4"), 2) == "CAM_FLOOR_01"
    assert camera_id_for_clip(Path("CAM 5.mp4"), 4) == "CAM_BILLING_01"


def test_zone_geometry_uses_normalized_coordinates():
    zone = Zone("BILLING", (0.5, 0.2, 0.9, 0.8))

    assert in_zone((0.6, 0.5), zone)
    assert not in_zone((0.2, 0.5), zone)
    assert center_from_xyxy([10, 20, 30, 60]) == (20, 40)
    assert normalize_center((960, 540), 1920, 1080) == (0.5, 0.5)


def test_update_track_events_emits_entry_zone_and_queue():
    now = datetime(2026, 4, 10, 12, 0, tzinfo=timezone.utc)
    state = TrackState(
        visitor_id="VIS_CAM_BILLING_01_000001",
        first_seen=now,
        last_seen=now,
        last_center=(0.1, 0.1),
    )

    events = update_track_events(
        state=state,
        store_id="STORE_BLR_002",
        camera_id="CAM_BILLING_01",
        timestamp=now,
        center_norm=(0.5, 0.5),
        confidence=0.8,
        active_billing_tracks=3,
        profile=CAMERA_PROFILES["CAM_BILLING_01"],
    )

    assert [event["event_type"] for event in events] == ["ENTRY", "ZONE_ENTER", "BILLING_QUEUE_JOIN"]
    assert events[-1]["metadata"]["queue_depth"] == 2


def test_update_track_events_emits_dwell_after_30_seconds():
    now = datetime(2026, 4, 10, 12, 0, tzinfo=timezone.utc)
    state = TrackState(
        visitor_id="VIS_CAM_FLOOR_01_000001",
        first_seen=now,
        last_seen=now,
        last_center=(0.2, 0.5),
        entry_emitted=True,
        zones_inside={"SKINCARE"},
        zone_entered_at={"SKINCARE": now},
    )

    events = update_track_events(
        state=state,
        store_id="STORE_BLR_002",
        camera_id="CAM_FLOOR_01",
        timestamp=now + timedelta(seconds=31),
        center_norm=(0.2, 0.5),
        confidence=0.75,
        active_billing_tracks=0,
        profile=CAMERA_PROFILES["CAM_FLOOR_01"],
    )

    assert len(events) == 1
    assert events[0]["event_type"] == "ZONE_DWELL"
    assert events[0]["dwell_ms"] == 31000


def test_update_track_events_emits_exit_on_entry_camera_crossing():
    now = datetime(2026, 4, 10, 12, 0, tzinfo=timezone.utc)
    state = TrackState(
        visitor_id="VIS_CAM_ENTRY_01_000001",
        first_seen=now,
        last_seen=now,
        last_center=(0.7, 0.5),
        entry_emitted=True,
    )

    events = update_track_events(
        state=state,
        store_id="STORE_BLR_002",
        camera_id="CAM_ENTRY_01",
        timestamp=now + timedelta(seconds=10),
        center_norm=(0.4, 0.5),
        confidence=0.8,
        active_billing_tracks=0,
        profile=CAMERA_PROFILES["CAM_ENTRY_01"],
    )

    assert [event["event_type"] for event in events] == ["EXIT"]
