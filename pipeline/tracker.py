from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta


@dataclass
class VisitorTrack:
    visitor_id: str
    last_seen: datetime
    last_x: float
    is_staff: bool = False
    zones: set[str] = field(default_factory=set)
    exited_at: datetime | None = None


class SimpleTrackRegistry:
    """Small deterministic tracker used by the baseline pipeline and tests.

    Production CV tracking should use ByteTrack/DeepSORT IDs when available. This
    registry keeps the API stable when the detector is run in lightweight mode.
    """

    def __init__(self, reentry_window_seconds: int = 180) -> None:
        self.reentry_window = timedelta(seconds=reentry_window_seconds)
        self.tracks: dict[str, VisitorTrack] = {}
        self.sequence = 0

    def new_visitor(self, seen_at: datetime, x: float, is_staff: bool = False) -> VisitorTrack:
        self.sequence += 1
        visitor = VisitorTrack(
            visitor_id=f"VIS_{self.sequence:06d}",
            last_seen=seen_at,
            last_x=x,
            is_staff=is_staff,
        )
        self.tracks[visitor.visitor_id] = visitor
        return visitor

    def candidate_reentry(self, seen_at: datetime, x: float) -> VisitorTrack | None:
        candidates = [
            track for track in self.tracks.values()
            if track.exited_at and seen_at - track.exited_at <= self.reentry_window
        ]
        if not candidates:
            return None
        return min(candidates, key=lambda track: abs(track.last_x - x))

    def mark_exit(self, visitor_id: str, seen_at: datetime, x: float) -> None:
        track = self.tracks[visitor_id]
        track.exited_at = seen_at
        track.last_seen = seen_at
        track.last_x = x
