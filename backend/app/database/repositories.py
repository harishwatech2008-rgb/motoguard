"""Repositories for persistent events, telemetry history, and configuration."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from app.database.database import SQLiteDatabase
from app.models import FaultEvent, ThresholdConfig


class EventRepository:
    """Persists fault, sensor disconnection, and recovery events in SQLite."""

    def __init__(self, db: SQLiteDatabase) -> None:
        self._db = db

    def insert_event(self, event: FaultEvent) -> FaultEvent:
        with self._db.lock, self._db.connect() as conn:
            conn.execute(
                """
                INSERT INTO events (
                    id, device_id, event_type, category, fault_type, severity,
                    message, communication_source, sensor_snapshot_json,
                    sensor_health_json, relay_status, timestamp, recovery_timestamp, active
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event.id,
                    event.device_id,
                    event.event_type,
                    event.category,
                    event.fault_type,
                    event.severity,
                    event.message,
                    event.communication_source,
                    json.dumps(event.sensor_snapshot),
                    json.dumps(event.sensor_health_state),
                    event.relay_status,
                    event.timestamp,
                    event.recovery_timestamp,
                    1 if event.active else 0,
                ),
            )
            conn.commit()
        return event

    def mark_recovered(self, fault_type: str, device_id: str, recovery_ts: str) -> int:
        with self._db.lock, self._db.connect() as conn:
            cursor = conn.execute(
                """
                UPDATE events
                SET recovery_timestamp = ?, active = 0
                WHERE fault_type = ? AND device_id = ? AND active = 1
                """,
                (recovery_ts, fault_type, device_id),
            )
            conn.commit()
            return cursor.rowcount

    def list_events(
        self,
        *,
        limit: int = 100,
        severity: Optional[str] = None,
        category: Optional[str] = None,
        event_type: Optional[str] = None,
        source: Optional[str] = None,
        search: Optional[str] = None,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        sql = "SELECT * FROM events WHERE 1=1"
        params: List[Any] = []

        if severity:
            sql += " AND severity = ?"
            params.append(severity.upper())
        if category:
            sql += " AND category = ?"
            params.append(category.upper())
        if event_type:
            sql += " AND event_type = ?"
            params.append(event_type.upper())
        if source:
            sql += " AND communication_source = ?"
            params.append(source.upper())
        if start_date:
            sql += " AND timestamp >= ?"
            params.append(start_date)
        if end_date:
            sql += " AND timestamp <= ?"
            params.append(end_date)
        if search:
            like = f"%{search.strip()}%"
            sql += " AND (fault_type LIKE ? OR message LIKE ? OR device_id LIKE ?)"
            params.extend([like, like, like])

        sql += " ORDER BY rowid DESC LIMIT ?"
        params.append(limit)

        with self._db.lock, self._db.connect() as conn:
            rows = conn.execute(sql, params).fetchall()

        out: List[Dict[str, Any]] = []
        for r in rows:
            out.append(
                {
                    "id": r["id"],
                    "device_id": r["device_id"],
                    "event_type": r["event_type"],
                    "category": r["category"],
                    "fault_type": r["fault_type"],
                    "severity": r["severity"],
                    "message": r["message"],
                    "communication_source": r["communication_source"],
                    "sensor_snapshot": json.loads(r["sensor_snapshot_json"]),
                    "sensor_health_state": json.loads(r["sensor_health_json"]),
                    "relay_status": r["relay_status"],
                    "timestamp": r["timestamp"],
                    "recovery_timestamp": r["recovery_timestamp"],
                    "active": bool(r["active"]),
                }
            )
        return out

    def clear_events(self) -> int:
        with self._db.lock, self._db.connect() as conn:
            cursor = conn.execute("DELETE FROM events")
            conn.commit()
            return cursor.rowcount


class TelemetryRepository:
    """Persists validated telemetry snapshots so historical charts survive restarts."""

    def __init__(self, db: SQLiteDatabase) -> None:
        self._db = db

    def append_record(self, enriched: Dict[str, Any]) -> None:
        with self._db.lock, self._db.connect() as conn:
            conn.execute(
                """
                INSERT INTO telemetry_history (
                    device_id, communication_source, temperature_c, vibration_rms,
                    current_a, rpm, motor_status, relay_status, gsm_status,
                    sensor_health_json, health_score, assessment_status,
                    timestamp, received_at, payload_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    enriched["device_id"],
                    enriched["communication_source"],
                    enriched.get("temperature_c"),
                    enriched.get("vibration_rms"),
                    enriched.get("current_a"),
                    enriched.get("rpm"),
                    enriched["motor_status"],
                    enriched["relay_status"],
                    enriched["gsm_status"],
                    json.dumps(enriched.get("sensor_health", {})),
                    enriched.get("health_score"),
                    enriched.get("assessment_status", "INSUFFICIENT_DATA"),
                    enriched["timestamp"],
                    enriched["received_at"],
                    json.dumps(enriched),
                ),
            )
            # Keep last 2000 records
            conn.execute(
                """
                DELETE FROM telemetry_history
                WHERE id NOT IN (SELECT id FROM telemetry_history ORDER BY id DESC LIMIT 2000)
                """
            )
            conn.commit()

    def get_history(self, limit: int = 100) -> List[Dict[str, Any]]:
        with self._db.lock, self._db.connect() as conn:
            rows = conn.execute(
                "SELECT payload_json FROM telemetry_history ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [json.loads(r["payload_json"]) for r in rows]

    def clear_history(self) -> int:
        with self._db.lock, self._db.connect() as conn:
            cursor = conn.execute("DELETE FROM telemetry_history")
            conn.commit()
            return cursor.rowcount


class ConfigRepository:
    """Persists thresholds, device settings, and hashed Wi-Fi auth secret."""

    def __init__(self, db: SQLiteDatabase) -> None:
        self._db = db

    def get_value(self, key: str) -> Optional[str]:
        with self._db.lock, self._db.connect() as conn:
            row = conn.execute("SELECT value FROM app_config WHERE key = ?", (key,)).fetchone()
        return str(row["value"]) if row else None

    def set_value(self, key: str, value: str) -> None:
        with self._db.lock, self._db.connect() as conn:
            conn.execute(
                """
                INSERT INTO app_config (key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
                """,
                (key, value),
            )
            conn.commit()

    def load_thresholds(self, default_cfg: ThresholdConfig) -> ThresholdConfig:
        raw = self.get_value("thresholds")
        if raw is None:
            self.save_thresholds(default_cfg)
            return default_cfg
        return ThresholdConfig.model_validate_json(raw)

    def save_thresholds(self, cfg: ThresholdConfig) -> ThresholdConfig:
        self.set_value("thresholds", cfg.model_dump_json())
        return cfg
