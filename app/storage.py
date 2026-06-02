from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Iterable
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from app.models import StoreEvent


DB_PATH = Path(os.getenv("STORE_INTEL_DB", "data/store_intelligence.sqlite3"))


@contextmanager
def connect() -> Iterable[sqlite3.Connection]:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS events (
                event_id TEXT PRIMARY KEY,
                store_id TEXT NOT NULL,
                camera_id TEXT NOT NULL,
                visitor_id TEXT NOT NULL,
                event_type TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                zone_id TEXT,
                dwell_ms INTEGER NOT NULL,
                is_staff INTEGER NOT NULL,
                confidence REAL NOT NULL,
                metadata TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS pos_transactions (
                transaction_id TEXT PRIMARY KEY,
                store_id TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                basket_value_inr REAL NOT NULL
            )
            """
        )


def insert_events(events: list[StoreEvent]) -> tuple[int, int]:
    accepted = 0
    duplicates = 0
    with connect() as conn:
        for event in events:
            result = conn.execute(
                """
                INSERT OR IGNORE INTO events
                (event_id, store_id, camera_id, visitor_id, event_type, timestamp, zone_id,
                 dwell_ms, is_staff, confidence, metadata)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event.event_id,
                    event.store_id,
                    event.camera_id,
                    event.visitor_id,
                    event.event_type.value,
                    event.timestamp.isoformat(),
                    event.zone_id,
                    event.dwell_ms,
                    int(event.is_staff),
                    event.confidence,
                    event.metadata.model_dump_json(),
                ),
            )
            if result.rowcount == 1:
                accepted += 1
            else:
                duplicates += 1
    return accepted, duplicates


def list_events(store_id: str | None = None) -> list[dict]:
    init_db()
    sql = "SELECT * FROM events"
    args: tuple[str, ...] = ()
    if store_id:
        sql += " WHERE store_id = ?"
        args = (store_id,)
    sql += " ORDER BY timestamp ASC"
    with connect() as conn:
        rows = conn.execute(sql, args).fetchall()
    return [row_to_event(row) for row in rows]


def row_to_event(row: sqlite3.Row) -> dict:
    data = dict(row)
    data["is_staff"] = bool(data["is_staff"])
    data["metadata"] = json.loads(data["metadata"])
    return data


def upsert_pos(store_id: str, transaction_id: str, timestamp: datetime, basket_value_inr: float) -> None:
    with connect() as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO pos_transactions
            (transaction_id, store_id, timestamp, basket_value_inr)
            VALUES (?, ?, ?, ?)
            """,
            (transaction_id, store_id, timestamp.isoformat(), basket_value_inr),
        )


def list_pos(store_id: str) -> list[dict]:
    init_db()
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM pos_transactions WHERE store_id = ? ORDER BY timestamp ASC",
            (store_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def last_event_by_store() -> dict[str, str]:
    init_db()
    with connect() as conn:
        rows = conn.execute(
            "SELECT store_id, MAX(timestamp) AS last_timestamp FROM events GROUP BY store_id"
        ).fetchall()
    return {row["store_id"]: row["last_timestamp"] for row in rows}
