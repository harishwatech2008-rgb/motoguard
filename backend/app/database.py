"""SQLite persistence layer for event history, thresholds, and condition history."""

import sqlite3
import threading
from pathlib import Path
from typing import Dict, List, Optional

from .models import (
    ConditionHistoryPoint,
    DataSourceLiteral,
    FaultEventRecord,
    FaultSeverityLiteral,
    ThresholdConfig,
)


class DatabaseManager:
    """Thread-safe SQLite manager for MOTORGUARD."""

    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS fault_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    fault_type TEXT NOT NULL,
                    fault_code TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    message TEXT NOT NULL,
                    device_id TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    temperature_c REAL,
                    vibration_rms REAL,
                    current_a REAL,
                    rpm REAL,
                    relay_status TEXT NOT NULL,
                    data_source TEXT NOT NULL,
                    condition_score INTEGER NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS thresholds (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    config_json TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS condition_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    condition_score INTEGER NOT NULL,
                    dashboard_status TEXT NOT NULL,
                    temperature_c REAL,
                    vibration_rms REAL,
                    current_a REAL,
                    rpm REAL,
                    data_source TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def load_thresholds(self) -> ThresholdConfig:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT config_json FROM thresholds WHERE id = 1").fetchone()
            if row is None:
                default_cfg = ThresholdConfig()
                conn.execute(
                    "INSERT INTO thresholds (id, config_json) VALUES (1, ?)",
                    (default_cfg.model_dump_json(),),
                )
                conn.commit()
                return default_cfg
            return ThresholdConfig.model_validate_json(row["config_json"])

    def save_thresholds(self, config: ThresholdConfig) -> ThresholdConfig:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO thresholds (id, config_json) VALUES (1, ?)
                ON CONFLICT(id) DO UPDATE SET config_json = excluded.config_json
                """,
                (config.model_dump_json(),),
            )
            conn.commit()
            return config

    def record_fault_event(
        self,
        *,
        fault_type: str,
        fault_code: str,
        severity: FaultSeverityLiteral,
        message: str,
        device_id: str,
        timestamp: str,
        temperature_c: Optional[float],
        vibration_rms: Optional[float],
        current_a: Optional[float],
        rpm: Optional[float],
        relay_status: str,
        data_source: DataSourceLiteral,
        condition_score: int,
    ) -> FaultEventRecord:
        with self._lock, self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO fault_events (
                    fault_type, fault_code, severity, message, device_id, timestamp,
                    temperature_c, vibration_rms, current_a, rpm, relay_status,
                    data_source, condition_score
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    fault_type,
                    fault_code,
                    severity,
                    message,
                    device_id,
                    timestamp,
                    temperature_c,
                    vibration_rms,
                    current_a,
                    rpm,
                    relay_status,
                    data_source,
                    condition_score,
                ),
            )
            conn.commit()
            event_id = int(cursor.lastrowid)
        return FaultEventRecord(
            id=event_id,
            fault_type=fault_type,
            fault_code=fault_code,
            severity=severity,
            message=message,
            device_id=device_id,
            timestamp=timestamp,
            temperature_c=temperature_c,
            vibration_rms=vibration_rms,
            current_a=current_a,
            rpm=rpm,
            relay_status=relay_status,
            data_source=data_source,
            condition_score=condition_score,
        )

    def get_fault_events(
        self,
        limit: int = 200,
        severity: Optional[str] = None,
        data_source: Optional[str] = None,
    ) -> List[FaultEventRecord]:
        query = "SELECT * FROM fault_events WHERE 1=1"
        params: List[object] = []
        if severity:
            query += " AND severity = ?"
            params.append(severity)
        if data_source:
            query += " AND data_source = ?"
            params.append(data_source)
        query += " ORDER BY id DESC LIMIT ?"
        params.append(limit)

        with self._lock, self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [FaultEventRecord(**dict(row)) for row in rows]

    def clear_fault_events(self) -> int:
        with self._lock, self._connect() as conn:
            cursor = conn.execute("DELETE FROM fault_events")
            conn.commit()
            return cursor.rowcount

    def get_fault_frequency(self) -> List[Dict[str, object]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT fault_code, fault_type, severity, COUNT(*) as count
                FROM fault_events
                GROUP BY fault_code, fault_type, severity
                ORDER BY count DESC
                """
            ).fetchall()
        return [dict(row) for row in rows]

    def record_condition_snapshot(self, point: ConditionHistoryPoint) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO condition_history (
                    timestamp, condition_score, dashboard_status,
                    temperature_c, vibration_rms, current_a, rpm, data_source
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    point.timestamp,
                    point.condition_score,
                    point.dashboard_status,
                    point.temperature_c,
                    point.vibration_rms,
                    point.current_a,
                    point.rpm,
                    point.data_source,
                ),
            )
            # Keep table bounded to last 5000 snapshots for lightweight hackathon storage
            conn.execute(
                """
                DELETE FROM condition_history
                WHERE id NOT IN (
                    SELECT id FROM condition_history ORDER BY id DESC LIMIT 5000
                )
                """
            )
            conn.commit()

    def get_condition_history(self, limit: int = 120) -> List[ConditionHistoryPoint]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT timestamp, condition_score, dashboard_status,
                       temperature_c, vibration_rms, current_a, rpm, data_source
                FROM condition_history
                ORDER BY id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [ConditionHistoryPoint(**dict(row)) for row in reversed(rows)]
