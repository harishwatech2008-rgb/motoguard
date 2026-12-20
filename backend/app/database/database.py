"""Thread-safe SQLite database engine and schema management."""

from __future__ import annotations

from pathlib import Path
import sqlite3
import threading


class SQLiteDatabase:
    """Manages SQLite connections and schema creation."""

    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        if db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self._init_schema()

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self.lock, self.connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS events (
                    id TEXT PRIMARY KEY,
                    device_id TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    category TEXT NOT NULL,
                    fault_type TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    message TEXT NOT NULL,
                    communication_source TEXT NOT NULL,
                    sensor_snapshot_json TEXT NOT NULL,
                    sensor_health_json TEXT NOT NULL,
                    relay_status TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    recovery_timestamp TEXT,
                    active INTEGER NOT NULL DEFAULT 1
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_events_timestamp ON events(timestamp DESC)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_events_severity ON events(severity)"
            )

            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS telemetry_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    device_id TEXT NOT NULL,
                    communication_source TEXT NOT NULL,
                    temperature_c REAL,
                    vibration_rms REAL,
                    current_a REAL,
                    rpm REAL,
                    motor_status TEXT NOT NULL,
                    relay_status TEXT NOT NULL,
                    gsm_status TEXT NOT NULL,
                    sensor_health_json TEXT NOT NULL,
                    health_score INTEGER,
                    assessment_status TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    received_at TEXT NOT NULL,
                    payload_json TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_tele_received ON telemetry_history(id DESC)"
            )

            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS app_config (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
                """
            )
            conn.commit()
