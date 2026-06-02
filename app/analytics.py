from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone

from app.models import Anomaly, FunnelResponse, FunnelStage, HeatmapResponse, HeatmapZone, MetricResponse
from app.storage import list_events, list_pos


def _parse_ts(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _customer_events(store_id: str) -> list[dict]:
    return [event for event in list_events(store_id) if not event["is_staff"]]


def _sessions(events: list[dict]) -> dict[str, list[dict]]:
    sessions: dict[str, list[dict]] = defaultdict(list)
    for event in events:
        sessions[event["visitor_id"]].append(event)
    return sessions


def converted_visitors(store_id: str, events: list[dict] | None = None) -> set[str]:
    events = events if events is not None else _customer_events(store_id)
    billing_events = [
        event for event in events
        if event["zone_id"] == "BILLING" or event["event_type"] == "BILLING_QUEUE_JOIN"
    ]
    converted: set[str] = set()
    for txn in list_pos(store_id):
        txn_ts = _parse_ts(txn["timestamp"])
        window_start = txn_ts - timedelta(minutes=5)
        for event in billing_events:
            event_ts = _parse_ts(event["timestamp"])
            if window_start <= event_ts <= txn_ts:
                converted.add(event["visitor_id"])
    return converted


def metrics_for_store(store_id: str) -> MetricResponse:
    events = _customer_events(store_id)
    sessions = _sessions(events)
    converted = converted_visitors(store_id, events)

    dwell: dict[str, list[int]] = defaultdict(list)
    queue_depth = 0
    abandons = 0
    joins = 0
    for event in events:
        if event["event_type"] == "ZONE_DWELL" and event["zone_id"]:
            dwell[event["zone_id"]].append(event["dwell_ms"])
        if event["event_type"] == "BILLING_QUEUE_JOIN":
            joins += 1
            queue_depth = max(queue_depth, int(event["metadata"].get("queue_depth") or 0))
        if event["event_type"] == "BILLING_QUEUE_ABANDON":
            abandons += 1

    visitor_count = len(sessions)
    avg_dwell = {zone: round(sum(values) / len(values), 2) for zone, values in dwell.items()}
    return MetricResponse(
        store_id=store_id,
        unique_visitors=visitor_count,
        conversion_rate=round(len(converted) / visitor_count, 4) if visitor_count else 0.0,
        avg_dwell_per_zone_ms=avg_dwell,
        current_queue_depth=queue_depth,
        abandonment_rate=round(abandons / joins, 4) if joins else 0.0,
        purchases=len(list_pos(store_id)),
        data_confidence="LOW" if visitor_count < 20 else "OK",
    )


def funnel_for_store(store_id: str) -> FunnelResponse:
    events = _customer_events(store_id)
    sessions = _sessions(events)
    converted = converted_visitors(store_id, events)

    entries = {
        visitor for visitor, evs in sessions.items()
        if any(event["event_type"] in {"ENTRY", "REENTRY"} for event in evs)
    }
    zone_visits = {
        visitor for visitor, evs in sessions.items()
        if any(event["event_type"] in {"ZONE_ENTER", "ZONE_DWELL"} for event in evs)
    }
    billing = {
        visitor for visitor, evs in sessions.items()
        if any(event["event_type"] == "BILLING_QUEUE_JOIN" or event["zone_id"] == "BILLING" for event in evs)
    }
    counts = [
        ("Entry", len(entries)),
        ("Zone Visit", len(zone_visits & entries)),
        ("Billing Queue", len(billing & entries)),
        ("Purchase", len(converted & entries)),
    ]
    stages: list[FunnelStage] = []
    prev = counts[0][1]
    for index, (name, count) in enumerate(counts):
        drop = 0.0 if index == 0 or prev == 0 else round((prev - count) / prev, 4)
        stages.append(FunnelStage(stage=name, count=count, dropoff_pct=drop))
        prev = count
    return FunnelResponse(store_id=store_id, stages=stages)


def heatmap_for_store(store_id: str) -> HeatmapResponse:
    events = _customer_events(store_id)
    visits: dict[str, set[str]] = defaultdict(set)
    dwell: dict[str, list[int]] = defaultdict(list)
    for event in events:
        zone = event["zone_id"]
        if not zone:
            continue
        if event["event_type"] in {"ZONE_ENTER", "ZONE_DWELL"}:
            visits[zone].add(event["visitor_id"])
        if event["event_type"] == "ZONE_DWELL":
            dwell[zone].append(event["dwell_ms"])

    raw_scores = {
        zone: len(visitor_ids) * 0.6 + (sum(dwell.get(zone, [0])) / max(len(dwell.get(zone, [])), 1) / 30000) * 0.4
        for zone, visitor_ids in visits.items()
    }
    max_score = max(raw_scores.values(), default=1)
    zones = [
        HeatmapZone(
            zone_id=zone,
            visit_count=len(visits[zone]),
            avg_dwell_ms=round(sum(dwell.get(zone, [])) / max(len(dwell.get(zone, [])), 1), 2),
            normalized_score=round((score / max_score) * 100, 2),
        )
        for zone, score in sorted(raw_scores.items())
    ]
    return HeatmapResponse(
        store_id=store_id,
        data_confidence="LOW" if len(_sessions(events)) < 20 else "OK",
        zones=zones,
    )


def anomalies_for_store(store_id: str) -> list[Anomaly]:
    metrics = metrics_for_store(store_id)
    events = _customer_events(store_id)
    anomalies: list[Anomaly] = []
    if metrics.current_queue_depth >= 5:
        anomalies.append(
            Anomaly(
                type="BILLING_QUEUE_SPIKE",
                severity="CRITICAL" if metrics.current_queue_depth >= 8 else "WARN",
                message=f"Queue depth is {metrics.current_queue_depth}.",
                suggested_action="Open another billing counter or move a staff member to checkout.",
            )
        )
    if metrics.unique_visitors >= 5 and metrics.conversion_rate < 0.15:
        anomalies.append(
            Anomaly(
                type="CONVERSION_DROP",
                severity="WARN",
                message="Conversion rate is below the configured floor for active traffic.",
                suggested_action="Check staff availability and whether billing wait time is discouraging purchases.",
            )
        )
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=30)
    zones = {event["zone_id"] for event in events if event["zone_id"]}
    for zone in zones:
        recent = [
            event for event in events
            if event["zone_id"] == zone and _parse_ts(event["timestamp"]) >= cutoff
        ]
        if not recent:
            anomalies.append(
                Anomaly(
                    type="DEAD_ZONE",
                    severity="INFO",
                    message=f"No recent visits detected in {zone}.",
                    suggested_action="Verify camera coverage and consider staff-assisted discovery in this zone.",
                )
            )
    return anomalies
