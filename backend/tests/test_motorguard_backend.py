"""Comprehensive 23-case backend test suite for MOTORGUARD upgraded backend."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import queue
import time
from types import SimpleNamespace
from typing import Any, List

from fastapi.testclient import TestClient
import pytest
from serial import SerialException

from app.config import Settings
from app.main import AppContainer, create_app


def make_payload(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "device_id": "MOTOR_001",
        "temperature_c": 48.5,
        "vibration_rms": 1.8,
        "current_a": 6.4,
        "rpm": 1460,
        "motor_status": "NORMAL",
        "relay_status": "ON",
        "gsm_status": "READY",
        "sensor_health": {
            "temperature": "CONNECTED",
            "vibration": "CONNECTED",
            "current": "CONNECTED",
            "ir": "CONNECTED",
        },
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    base.update(overrides)
    return base


class FakeSerial:
    """Thread-safe fake pyserial.Serial supporting chunked/partial reads, multi-frame buffers, and errors."""

    def __init__(self, port: str, baudrate: int = 115200, timeout: float = 0.25) -> None:
        self.port = port
        self.baudrate = baudrate
        self.timeout = timeout
        self.closed = False
        self._queue: queue.Queue[Any] = queue.Queue()

    def push_chunk(self, chunk: str | bytes) -> None:
        if isinstance(chunk, str):
            chunk = chunk.encode("utf-8")
        self._queue.put(chunk)

    def push_line(self, line: str | bytes) -> None:
        if isinstance(line, str):
            line = (line.rstrip("\n") + "\n").encode("utf-8")
        self._queue.put(line)

    def push_error(self, exc: Exception) -> None:
        self._queue.put(exc)

    def readline(self) -> bytes:
        if self.closed:
            raise SerialException("Port closed")
        try:
            item = self._queue.get(timeout=0.04)
        except queue.Empty:
            return b""
        if isinstance(item, Exception):
            raise item
        return item

    def close(self) -> None:
        self.closed = True


def build_test_app(
    tmp_path: Path,
    cfg_overrides: dict[str, Any] | None = None,
    serial_factory=None,
    port_lister=None,
    db_name: str = "test_motorguard.db",
):
    db_file = str(tmp_path / db_name)
    defaults: dict[str, Any] = {
        "LAPTOP_IP": "192.168.1.50",
        "PORT": 8000,
        "DEVICE_ID": "MOTOR_001",
        "DEVICE_AUTH_TOKEN": "test-secret-token-1234567890",
        "WIFI_AUTH_ENABLED": True,
        "SERIAL_RECONNECT_INTERVAL_SEC": 0.1,
        "OFFLINE_TIMEOUT_SECONDS": 0.4,
        "DEDUP_WINDOW_SECONDS": 5.0,
        "DATABASE_PATH": db_file,
    }
    if cfg_overrides:
        defaults.update(cfg_overrides)
    cfg = Settings(**defaults)
    default_ports = [
        SimpleNamespace(
            device="COM3",
            description="Silicon Labs CP210x USB to UART Bridge (COM3)",
            hwid="USB VID:PID=10C4:EA60",
            manufacturer="Silicon Labs",
            vid=0x10C4,
            pid=0xEA60,
            serial_number="ESP32-001",
        ),
        SimpleNamespace(
            device="COM1",
            description="Communications Port (COM1)",
            hwid="ACPI\\PNP0501\\1",
            manufacturer="Microsoft",
            vid=None,
            pid=None,
            serial_number=None,
        ),
    ]
    container = AppContainer(
        cfg=cfg,
        serial_factory=serial_factory,
        port_lister=port_lister or (lambda: default_ports),
        db_path=db_file,
    )
    return create_app(container), container


# 1 & 2. FastAPI startup & Health endpoints
def test_startup_and_health_endpoints(tmp_path: Path):
    app, _ = build_test_app(tmp_path)
    with TestClient(app) as client:
        r_root = client.get("/")
        assert r_root.status_code == 200
        assert r_root.json()["service"] == "MOTORGUARD Backend"

        for ep in ("/health", "/api/health"):
            r = client.get(ep)
            assert r.status_code == 200
            body = r.json()
            assert body["status"] == "healthy"
            assert body["active_mode"] == "DISCONNECTED"
            assert body["is_device_online"] is False


# 3 & 4. USB port discovery + auto-connect unique ESP32 + multiple candidates + occupied port
def test_usb_port_discovery_and_auto_connect(tmp_path: Path):
    created_ports: List[FakeSerial] = []

    def factory(port: str, baudrate: int = 115200, timeout: float = 0.25) -> FakeSerial:
        fs = FakeSerial(port=port, baudrate=baudrate, timeout=timeout)
        created_ports.append(fs)
        return fs

    app, _ = build_test_app(tmp_path, serial_factory=factory)
    with TestClient(app) as client:
        ports = client.get("/api/serial/ports").json()["ports"]
        assert len(ports) == 2
        assert ports[0]["device"] == "COM3"
        assert ports[0]["vid_pid"] == "10C4:EA60"
        assert ports[0]["serial_number"] == "ESP32-001"
        assert ports[0]["is_esp32_candidate"] is True

        # Selecting USB_SERIAL without port auto-connects to unique ESP32 COM3,
        # but device MUST NOT be marked online until valid JSON arrives!
        mode_res = client.post("/api/device/mode", json={"mode": "USB_SERIAL"}).json()
        assert mode_res["active_mode"] == "USB_SERIAL"
        assert mode_res["usb_port"] == "COM3"
        assert mode_res["usb_status"] == "WAITING_FOR_DATA"
        assert mode_res["is_device_online"] is False
        assert mode_res["connection_state"] == "WAITING_FOR_DATA"


def test_multiple_esp32_candidates_and_occupied_port(tmp_path: Path):
    multi_ports = [
        SimpleNamespace(device="COM3", description="CP210x", hwid="VID_10C4", vid=0x10C4, pid=0xEA60),
        SimpleNamespace(device="COM7", description="CH340", hwid="VID_1A86", vid=0x1A86, pid=0x7523),
    ]

    def occupied_factory(port: str, baudrate: int = 115200, timeout: float = 0.25):
        raise PermissionError(f"Access is denied on {port}")

    app, _ = build_test_app(
        tmp_path,
        serial_factory=occupied_factory,
        port_lister=lambda: multi_ports,
    )
    with TestClient(app) as client:
        # Auto-mode must not guess when multiple ESP32 ports exist
        res = client.post("/api/device/mode", json={"mode": "USB_SERIAL"}).json()
        assert res["usb_port"] is None
        assert "Multiple eligible ESP32" in (res["usb_diagnosis"] or "")

        # Connecting occupied port returns 400 with clear diagnosis
        err_res = client.post("/api/serial/connect", json={"port": "COM3", "baud_rate": 115200})
        assert err_res.status_code == 400
        status = client.get("/api/serial/status").json()
        assert "occupied" in (status["usb_diagnosis"] or "").lower()


# 5, 6, 7. Valid JSON reception, invalid JSON rejection, partial & multi-message serial framing
def test_serial_partial_messages_multi_buffer_and_invalid_json(tmp_path: Path):
    created_ports: List[FakeSerial] = []

    def factory(port: str, baudrate: int = 115200, timeout: float = 0.25) -> FakeSerial:
        fs = FakeSerial(port=port, baudrate=baudrate, timeout=timeout)
        created_ports.append(fs)
        return fs

    app, _ = build_test_app(tmp_path, serial_factory=factory)
    with TestClient(app) as client:
        client.post("/api/serial/connect", json={"port": "COM3", "baud_rate": 115200, "auto_reconnect": False})
        fp = created_ports[0]

        # Push invalid JSON + NaN JSON + partial valid frame split across 2 chunks
        fp.push_line("{not-valid-json")
        fp.push_line('{"device_id":"MOTOR_001","temperature_c":NaN,"timestamp":"2026-12-06T12:00:00Z"}')

        p1 = json.dumps(make_payload(temperature_c=52.1))
        p2 = json.dumps(make_payload(temperature_c=53.4, timestamp=(datetime.now(timezone.utc) + timedelta(seconds=1)).isoformat()))
        half = len(p1) // 2
        fp.push_chunk(p1[:half])
        time.sleep(0.05)
        # Second chunk completes p1 AND contains all of p2 in same buffer!
        fp.push_chunk(p1[half:] + "\n" + p2 + "\n")

        deadline = time.time() + 2.0
        latest = None
        while time.time() < deadline:
            latest = client.get("/api/sensor/latest").json()["telemetry"]
            if latest and latest["temperature_c"] == 53.4:
                break
            time.sleep(0.05)

        assert latest is not None
        assert latest["temperature_c"] == 53.4
        assert latest["communication_source"] == "USB_SERIAL"
        status = client.get("/api/device/status").json()
        assert status["is_device_online"] is True
        assert status["usb_valid_json"] is True
        assert status["connection_state"] == "LIVE_USB_HARDWARE"
        assert any("Invalid JSON" in e["message"] for e in status["connection_errors"])


# 8 & 9. USB disconnection and safe reconnection
def test_usb_disconnection_and_reconnection(tmp_path: Path):
    created_ports: List[FakeSerial] = []
    fail_once = {"flag": False}

    def factory(port: str, baudrate: int = 115200, timeout: float = 0.25) -> FakeSerial:
        if fail_once["flag"]:
            fail_once["flag"] = False
            raise SerialException("Port temporarily unavailable")
        fs = FakeSerial(port=port, baudrate=baudrate, timeout=timeout)
        created_ports.append(fs)
        return fs

    app, _ = build_test_app(tmp_path, serial_factory=factory)
    with TestClient(app) as client:
        client.post("/api/serial/connect", json={"port": "COM3", "baud_rate": 115200, "auto_reconnect": True})
        created_ports[0].push_line(json.dumps(make_payload(temperature_c=49.0)))
        time.sleep(0.15)
        assert client.get("/api/device/status").json()["is_device_online"] is True

        # Simulate USB cable unplug
        fail_once["flag"] = True
        created_ports[0].push_error(SerialException("Device unplugged"))
        time.sleep(0.4)

        assert len(created_ports) >= 2
        created_ports[-1].push_line(json.dumps(make_payload(temperature_c=50.5)))
        time.sleep(0.15)

        status = client.get("/api/device/status").json()
        assert status["is_device_online"] is True
        assert status["usb_status"] == "CONNECTED"
        assert client.get("/api/sensor/latest").json()["telemetry"]["temperature_c"] == 50.5


# 10, 11, 12, 13, 14. Authenticated/unauthorized Wi-Fi, invalid payloads, duplicates, stale timestamps, no secret leak
def test_wifi_security_validation_duplicates_and_staleness(tmp_path: Path):
    app, _ = build_test_app(tmp_path)
    headers_ok = {"Authorization": "Bearer test-secret-token-1234567890"}
    headers_bad = {"Authorization": "Bearer wrong-token"}

    with TestClient(app) as client:
        client.post("/api/device/mode", json={"mode": "WIFI"})

        # Verify secret never exposed in config/status
        cfg = client.get("/api/device/config").json()
        assert "test-secret-token-1234567890" not in json.dumps(cfg)

        # 11. Unauthorized requests -> 401
        assert client.post("/api/sensor-data", json=make_payload()).status_code == 401
        assert client.post("/api/sensor-data", json=make_payload(), headers=headers_bad).status_code == 401

        # 12. Wrong Content-Type -> 415; wrong device_id -> 422; out-of-bounds temp -> 422
        assert client.post("/api/sensor-data", content=b"{}", headers={**headers_ok, "Content-Type": "text/plain"}).status_code == 415
        assert client.post("/api/sensor-data", json=make_payload(device_id="ROGUE_DEV"), headers=headers_ok).status_code == 422
        assert client.post("/api/sensor-data", json=make_payload(temperature_c=999.0), headers=headers_ok).status_code == 422

        # 14. Stale & future timestamp rejection -> 422
        old_ts = (datetime.now(timezone.utc) - timedelta(seconds=600)).isoformat()
        future_ts = (datetime.now(timezone.utc) + timedelta(seconds=120)).isoformat()
        assert client.post("/api/sensor-data", json=make_payload(timestamp=old_ts), headers=headers_ok).status_code == 422
        assert client.post("/api/sensor-data", json=make_payload(timestamp=future_ts), headers=headers_ok).status_code == 422

        # 10 & 13. Valid authenticated request + duplicate suppression
        pkt = make_payload(temperature_c=55.0)
        ok_res = client.post("/api/sensor-data", json=pkt, headers=headers_ok)
        assert ok_res.status_code == 200
        assert ok_res.json()["accepted"] is True

        dup_res = client.post("/api/sensor-data", json=pkt, headers=headers_ok)
        assert dup_res.status_code == 200
        assert dup_res.json()["duplicate"] is True

        # Token regeneration revokes old token
        regen = client.post("/api/device/token/regenerate").json()
        assert client.post("/api/sensor-data", json=make_payload(), headers=headers_ok).status_code == 401
        assert client.post("/api/sensor-data", json=make_payload(), headers={"Authorization": f"Bearer {regen['token']}"}).status_code == 200


# 15. Communication mode switching prevents crosstalk
def test_mode_switching_and_exclusive_source(tmp_path: Path):
    created_ports: List[FakeSerial] = []

    def factory(port: str, baudrate: int = 115200, timeout: float = 0.25) -> FakeSerial:
        fs = FakeSerial(port=port, baudrate=baudrate, timeout=timeout)
        created_ports.append(fs)
        return fs

    app, _ = build_test_app(tmp_path, serial_factory=factory)
    headers_ok = {"Authorization": "Bearer test-secret-token-1234567890"}

    with TestClient(app) as client:
        client.post("/api/serial/connect", json={"port": "COM3", "baud_rate": 115200, "auto_reconnect": False})
        assert created_ports[0].closed is False

        # Wi-Fi ignored while USB_SERIAL is active
        ig = client.post("/api/sensor-data", json=make_payload(), headers=headers_ok)
        assert ig.json()["status"] == "ignored"

        # Switch to WIFI releases USB port cleanly
        sw = client.post("/api/device/mode", json={"mode": "WIFI"}).json()
        assert sw["active_mode"] == "WIFI"
        assert created_ports[0].closed is True

        assert client.post("/api/sensor-data", json=make_payload(), headers=headers_ok).json()["accepted"] is True


# 16, 17, 18, 19, 20, 21. WS live, offline watchdog, sensor disconnect/reconnect/UNKNOWN, faults & hysteresis
def test_sensor_health_fault_hysteresis_offline_and_ws(tmp_path: Path):
    app, container = build_test_app(tmp_path, cfg_overrides={"OFFLINE_TIMEOUT_SECONDS": 0.2})
    headers_ok = {"Authorization": "Bearer test-secret-token-1234567890"}

    with TestClient(app) as client:
        client.post("/api/device/mode", json={"mode": "WIFI"})

        with client.websocket_connect("/ws/live") as ws:
            init = ws.receive_json()
            assert init["type"] == "init"
            assert init["connection"]["active_mode"] == "WIFI"

            # 20. Missing sensor_health -> UNKNOWN (never assumed CONNECTED)
            no_sh = make_payload()
            del no_sh["sensor_health"]
            client.post("/api/sensor-data", json=no_sh, headers=headers_ok)
            msg1 = ws.receive_json()
            assert msg1["type"] == "telemetry"
            assert msg1["data"]["sensor_health"]["temperature"] == "UNKNOWN"

            # 18. Vibration sensor DISCONNECTED -> N/A + LIMITED + SENSOR_DISCONNECTED event
            disc_pkt = make_payload(
                vibration_rms=None,
                sensor_health={
                    "temperature": "CONNECTED",
                    "vibration": "DISCONNECTED",
                    "current": "CONNECTED",
                    "ir": "CONNECTED",
                },
            )
            client.post("/api/sensor-data", json=disc_pkt, headers=headers_ok)
            msg2 = ws.receive_json()
            assert msg2["data"]["vibration_rms"] is None
            assert msg2["data"]["assessment_status"] == "LIMITED"
            assert msg2["data"]["sensor_health"]["vibration"] == "DISCONNECTED"

            # 19. Vibration sensor recovers -> SENSOR_RECONNECTED event
            rec_pkt = make_payload(vibration_rms=2.1)
            client.post("/api/sensor-data", json=rec_pkt, headers=headers_ok)
            msg3 = ws.receive_json()
            assert msg3["data"]["assessment_status"] == "FULL"
            assert msg3["data"]["sensor_health"]["vibration"] == "CONNECTED"

            # 21. Overtemperature + hysteresis + recovery
            hot = make_payload(temperature_c=90.0)
            client.post("/api/sensor-data", json=hot, headers=headers_ok)
            msg_hot = ws.receive_json()
            assert msg_hot["data"]["fault_evaluation"]["severity"] == "CRITICAL"

            cool = make_payload(temperature_c=45.0)
            client.post("/api/sensor-data", json=cool, headers=headers_ok)
            msg_cool = ws.receive_json()
            assert msg_cool["data"]["fault_evaluation"]["severity"] == "NORMAL"

            # 17. Offline watchdog triggers DEVICE_OFFLINE
            time.sleep(0.3)
            changed = container.connection_manager.check_offline_status()
            assert changed is True
            assert client.get("/api/device/status").json()["connection_state"] == "OFFLINE"

        events = client.get("/api/events?limit=50").json()["events"]
        event_types = {e["event_type"] for e in events}
        assert {"SENSOR_DISCONNECTED", "SENSOR_RECONNECTED", "FAULT", "FAULT_RECOVERY", "DEVICE_OFFLINE"}.issubset(event_types)


# 22 & 23. SQLite event persistence across backend restarts & graceful shutdown
def test_sqlite_persistence_across_restart_and_shutdown(tmp_path: Path):
    created_ports: List[FakeSerial] = []

    def factory(port: str, baudrate: int = 115200, timeout: float = 0.25) -> FakeSerial:
        fs = FakeSerial(port=port, baudrate=baudrate, timeout=timeout)
        created_ports.append(fs)
        return fs

    # Instance 1 writes events and connects serial
    app1, _ = build_test_app(tmp_path, serial_factory=factory, db_name="persist.db")
    with TestClient(app1) as client1:
        client1.post("/api/serial/connect", json={"port": "COM3", "baud_rate": 115200, "auto_reconnect": False})
        created_ports[0].push_line(json.dumps(make_payload(temperature_c=92.0)))
        time.sleep(0.2)
    # Exiting TestClient runs lifespan shutdown -> serial port must be released!
    assert created_ports[0].closed is True

    # Instance 2 opens same SQLite database and must still see persisted events & telemetry history
    app2, _ = build_test_app(tmp_path, db_name="persist.db")
    with TestClient(app2) as client2:
        events = client2.get("/api/events").json()["events"]
        assert any(e["fault_type"] == "OVERTEMPERATURE" for e in events)
        hist = client2.get("/api/telemetry/history").json()["history"]
        assert len(hist) >= 1
