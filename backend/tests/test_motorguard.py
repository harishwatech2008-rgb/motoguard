"""Comprehensive test suite for MOTORGUARD backend, USB serial manager, fault engine, WebSockets, and simulation."""

from collections import deque
from datetime import datetime, timezone
import json
from pathlib import Path
import queue
import sys
import time
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest
from serial import SerialException

# Ensure backend root is importable
BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.main import create_app  # noqa: E402


class FakeSerialPort:
    """In-memory mock pyserial.Serial supporting queued lines, disconnects, and close tracking."""

    def __init__(self, port: str, baudrate: int = 115200, timeout: float = 0.5, **_: object) -> None:
        self.port = port
        self.baudrate = baudrate
        self.timeout = timeout
        self.is_open = True
        self._lines: queue.Queue[object] = queue.Queue()
        self.closed_count = 0

    def push_line(self, line: str) -> None:
        self._lines.put(line.encode("utf-8"))

    def push_disconnect(self) -> None:
        self._lines.put(SerialException("Simulated USB cable unplugged"))

    def readline(self) -> bytes:
        if not self.is_open:
            raise SerialException("Port closed")
        try:
            item = self._lines.get(timeout=0.05)
        except queue.Empty:
            return b""
        if isinstance(item, Exception):
            raise item
        return item  # type: ignore[return-value]

    def close(self) -> None:
        self.is_open = False
        self.closed_count += 1


def make_fake_port_list():
    return [
        SimpleNamespace(
            device="COM1",
            description="Communications Port (COM1)",
            hwid="ACPI\\PNP0501\\1",
            manufacturer="Microsoft",
            vid=None,
            pid=None,
        ),
        SimpleNamespace(
            device="COM4",
            description="Silicon Labs CP210x USB to UART Bridge (COM4)",
            hwid="USB VID:PID=10C4:EA60",
            manufacturer="Silicon Labs",
            vid=0x10C4,
            pid=0xEA60,
        ),
    ]


@pytest.fixture()
def test_env(tmp_path: Path):
    created_ports: list[FakeSerialPort] = []

    def port_factory(**kwargs: object) -> FakeSerialPort:
        sp = FakeSerialPort(**kwargs)  # type: ignore[arg-type]
        created_ports.append(sp)
        return sp

    db_file = str(tmp_path / "test_motorguard.db")
    app = create_app(
        db_path=db_file,
        port_factory=port_factory,
        list_ports_fn=make_fake_port_list,
        stale_timeout_sec=1.5,
    )
    with TestClient(app) as client:
        yield client, created_ports, app


def test_backend_startup_and_serial_discovery(test_env):
    client, _, _ = test_env
    res = client.get("/api/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["app"] == "MOTORGUARD"

    ports_res = client.get("/api/serial/ports")
    assert ports_res.status_code == 200
    ports = ports_res.json()
    assert len(ports) == 2
    # Likely ESP32 CP210x port should be sorted first and flagged
    assert ports[0]["device"] == "COM4"
    assert ports[0]["is_likely_esp32"] is True
    assert ports[1]["device"] == "COM1"
    assert ports[1]["is_likely_esp32"] is False


def test_serial_connect_duplicate_guard_and_disconnect(test_env):
    client, created_ports, _ = test_env

    # Connect to COM4 at default 115200 baud
    r1 = client.post("/api/serial/connect", json={"port": "COM4", "baudrate": 115200})
    assert r1.status_code == 200
    assert r1.json()["connected"] is True
    assert r1.json()["port"] == "COM4"
    assert r1.json()["baudrate"] == 115200

    # Duplicate connection attempt must be prevented with 409
    r_dup = client.post("/api/serial/connect", json={"port": "COM4", "baudrate": 115200})
    assert r_dup.status_code == 409

    # Disconnect releases resource
    r_disc = client.post("/api/serial/disconnect")
    assert r_disc.status_code == 200
    assert r_disc.json()["connected"] is False
    assert created_ports[0].is_open is False


def test_valid_and_invalid_json_handling_and_null_sensors(test_env):
    client, created_ports, _ = test_env
    client.post("/api/serial/connect", json={"port": "COM4", "baudrate": 115200})
    fake_port = created_ports[0]

    # Push malformed JSON + schema-invalid JSON
    fake_port.push_line("{not valid json\n")
    fake_port.push_line(json.dumps({"device_id": "MOTOR_001"}) + "\n")

    # Push valid JSON with missing (null) sensors preserved
    valid_pkt = {
        "device_id": "MOTOR_001",
        "temperature_c": 48.2,
        "vibration_rms": None,
        "current_a": None,
        "rpm": 1490,
        "motor_status": "NORMAL",
        "relay_status": "ON",
        "gsm_status": "UNKNOWN",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    fake_port.push_line(json.dumps(valid_pkt) + "\n")

    # Wait briefly for background serial reader thread
    deadline = time.time() + 2.0
    status = {}
    while time.time() < deadline:
        status = client.get("/api/serial/status").json()
        if status["valid_packets_count"] >= 1:
            break
        time.sleep(0.05)

    assert status["malformed_packets_count"] == 2
    assert status["valid_packets_count"] == 1
    assert status["valid_json_receiving"] is True

    latest = client.get("/api/telemetry/latest").json()
    assert latest["data_source"] == "HARDWARE_SERIAL"
    assert latest["is_simulated"] is False
    assert latest["packet"]["temperature_c"] == 48.2
    assert latest["packet"]["vibration_rms"] is None
    assert latest["packet"]["current_a"] is None
    # Missing sensor fault should be detected
    codes = {f["code"] for f in latest["active_faults"]}
    assert "MISSING_SENSOR_DATA" in codes


def test_usb_disconnection_and_reconnection(test_env):
    client, created_ports, _ = test_env
    client.post("/api/serial/connect", json={"port": "COM4", "baudrate": 115200})
    first_port = created_ports[0]

    # Simulate physical USB unplug
    first_port.push_disconnect()

    deadline = time.time() + 2.0
    status = {}
    while time.time() < deadline:
        status = client.get("/api/serial/status").json()
        if not status["connected"] and status["status"] == "ERROR":
            break
        time.sleep(0.05)

    assert status["connected"] is False
    assert status["status"] == "ERROR"
    assert status["last_error"] is not None

    # Reconnect cleanly
    re_res = client.post("/api/serial/connect", json={"port": "COM4", "baudrate": 115200})
    assert re_res.status_code == 200
    assert re_res.json()["connected"] is True
    assert len(created_ports) == 2

    pkt = {
        "device_id": "MOTOR_001",
        "temperature_c": 45.0,
        "vibration_rms": 1.5,
        "current_a": 6.8,
        "rpm": 1480,
        "motor_status": "NORMAL",
        "relay_status": "ON",
        "gsm_status": "READY",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    created_ports[1].push_line(json.dumps(pkt) + "\n")

    deadline = time.time() + 2.0
    latest = {}
    while time.time() < deadline:
        latest = client.get("/api/telemetry/latest").json()
        if latest["dashboard_status"] == "HEALTHY":
            break
        time.sleep(0.05)

    assert latest["dashboard_status"] == "HEALTHY"
    assert latest["condition_score"] >= 90


def test_websocket_live_updates_and_fault_detection_persistence(test_env):
    client, created_ports, _ = test_env

    with client.websocket_connect("/ws/telemetry") as ws:
        initial = ws.receive_json()
        assert initial["type"] == "snapshot"
        assert initial["telemetry"]["dashboard_status"] == "OFFLINE"

        # Connect serial and stream a critical fault packet
        client.post("/api/serial/connect", json={"port": "COM4", "baudrate": 115200})
        _ = ws.receive_json()  # status/telemetry update on connect

        critical_pkt = {
            "device_id": "MOTOR_001",
            "temperature_c": 91.5,
            "vibration_rms": 8.9,
            "current_a": 18.4,
            "rpm": 780,
            "motor_status": "CRITICAL",
            "relay_status": "ON",
            "gsm_status": "READY",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        created_ports[0].push_line(json.dumps(critical_pkt) + "\n")

        msg = None
        for _ in range(5):
            candidate = ws.receive_json()
            if candidate["type"] == "telemetry" and candidate["telemetry"]["dashboard_status"] == "CRITICAL":
                msg = candidate
                break

        assert msg is not None
        active_codes = {f["code"] for f in msg["telemetry"]["active_faults"]}
        assert {
            "OVERTEMPERATURE",
            "EXCESSIVE_VIBRATION",
            "OVERCURRENT",
            "ABNORMAL_RPM_REDUCTION",
        }.issubset(active_codes)

    # Verify SQLite event history persisted all critical fault events
    events = client.get("/api/events").json()
    recorded_codes = {e["fault_code"] for e in events}
    assert "OVERTEMPERATURE" in recorded_codes
    assert "EXCESSIVE_VIBRATION" in recorded_codes
    assert "OVERCURRENT" in recorded_codes
    assert "ABNORMAL_RPM_REDUCTION" in recorded_codes


def test_simulation_mode_isolation_and_thresholds(test_env):
    client, _, _ = test_env

    # Enable simulation in critical scenario
    res = client.post("/api/simulation/control", json={"enabled": True, "scenario": "critical"})
    assert res.status_code == 200
    assert res.json()["enabled"] is True

    latest = client.get("/api/telemetry/latest").json()
    assert latest["data_source"] == "SIMULATION"
    assert latest["is_simulated"] is True
    assert latest["dashboard_status"] == "CRITICAL"

    # Update thresholds cleanly
    thr = client.get("/api/thresholds").json()
    thr["temp_warning_c"] = 60.0
    thr["temp_critical_c"] = 75.0
    upd = client.put("/api/thresholds", json=thr)
    assert upd.status_code == 200
    assert upd.json()["temp_critical_c"] == 75.0

    # Disable simulation returns cleanly to hardware/offline without leaking simulated data
    off = client.post("/api/simulation/control", json={"enabled": False, "scenario": "normal"})
    assert off.status_code == 200
    latest_after = client.get("/api/telemetry/latest").json()
    assert latest_after["is_simulated"] is False
    assert latest_after["data_source"] == "NONE"
    assert latest_after["dashboard_status"] == "OFFLINE"


def test_stale_data_marks_device_offline(test_env):
    client, created_ports, _ = test_env
    client.post("/api/serial/connect", json={"port": "COM4", "baudrate": 115200})
    pkt = {
        "device_id": "MOTOR_001",
        "temperature_c": 44.0,
        "vibration_rms": 1.2,
        "current_a": 6.5,
        "rpm": 1490,
        "motor_status": "NORMAL",
        "relay_status": "ON",
        "gsm_status": "READY",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    created_ports[0].push_line(json.dumps(pkt) + "\n")

    deadline = time.time() + 2.0
    while time.time() < deadline:
        if client.get("/api/telemetry/latest").json()["dashboard_status"] == "HEALTHY":
            break
        time.sleep(0.05)

    # Wait past stale_timeout_sec (1.5s in fixture) + watchdog tick (1.0s)
    time.sleep(2.7)
    stale_latest = client.get("/api/telemetry/latest").json()
    assert stale_latest["is_stale"] is True
    assert stale_latest["dashboard_status"] == "OFFLINE"
    codes = {f["code"] for f in stale_latest["active_faults"]}
    assert "ESP32_DISCONNECTED" in codes

