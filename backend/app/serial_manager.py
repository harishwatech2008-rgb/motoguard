"""Dedicated USB Serial Communication Manager for ESP32-to-Laptop communication.

Reads newline-delimited JSON at 115200 baud (configurable) via pyserial in a dedicated
background thread, prevents duplicate port openings, safely rejects malformed JSON,
detects physical disconnections and stale feeds, and hands valid packets to an
asyncio callback without blocking the FastAPI event loop.
"""

import asyncio
from collections import deque
from datetime import datetime, timezone
import json
import logging
import threading
import time
from typing import Callable, Coroutine, Deque, List, Optional

import serial
from serial import SerialException
import serial.tools.list_ports

from .models import (
    SerialErrorEntry,
    SerialPortInfo,
    SerialStatusResponse,
    TelemetryPacket,
)

logger = logging.getLogger(__name__)

# Common USB-UART bridge VIDs used on ESP32 dev boards (CP210x, CH340, FTDI, Espressif native USB)
ESP32_USB_VIDS = {0x10C4, 0x1A86, 0x0403, 0x303A}


class SerialCommunicationManager:
    """Thread-safe USB serial reader with clean lifecycle and reconnect support."""

    def __init__(
        self,
        *,
        on_valid_packet: Callable[[TelemetryPacket, str], Coroutine[object, object, None]],
        on_state_change: Callable[[], Coroutine[object, object, None]],
        port_factory: Optional[Callable[..., serial.Serial]] = None,
        list_ports_fn: Optional[Callable[[], list]] = None,
        stale_timeout_sec: float = 5.0,
    ) -> None:
        self._on_valid_packet = on_valid_packet
        self._on_state_change = on_state_change
        self._port_factory = port_factory or serial.Serial
        self._list_ports_fn = list_ports_fn or serial.tools.list_ports.comports
        self.stale_timeout_sec = stale_timeout_sec

        self._lock = threading.RLock()
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._serial: Optional[serial.Serial] = None
        self._reader_thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()

        self._port: Optional[str] = None
        self._baudrate: int = 115200
        self._status: str = "DISCONNECTED"
        self._connected: bool = False
        self._last_received_monotonic: Optional[float] = None
        self._last_received_at: Optional[str] = None
        self._valid_packets_count: int = 0
        self._malformed_packets_count: int = 0
        self._last_raw_line: Optional[str] = None
        self._last_error: Optional[str] = None
        self._recent_errors: Deque[SerialErrorEntry] = deque(maxlen=25)
        self._latest_packet: Optional[TelemetryPacket] = None

    def bind_event_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def discover_ports(self) -> List[SerialPortInfo]:
        ports: List[SerialPortInfo] = []
        for p in self._list_ports_fn():
            desc = getattr(p, "description", "") or ""
            hwid = getattr(p, "hwid", "") or ""
            mfg = getattr(p, "manufacturer", None)
            vid = getattr(p, "vid", None)
            pid = getattr(p, "pid", None)
            text_blob = f"{desc} {hwid} {mfg or ''}".upper()
            is_esp32 = (vid in ESP32_USB_VIDS) or any(
                k in text_blob for k in ("CP210", "CH340", "CH910", "ESP32", "UART", "FTDI")
            )
            ports.append(
                SerialPortInfo(
                    device=p.device,
                    description=desc,
                    hwid=hwid,
                    manufacturer=mfg,
                    vid=vid,
                    pid=pid,
                    is_likely_esp32=is_esp32,
                )
            )
        # Put likely ESP32 ports first, then sort alphabetically
        ports.sort(key=lambda item: (not item.is_likely_esp32, item.device))
        return ports

    def connect(self, port: str, baudrate: int = 115200) -> SerialStatusResponse:
        with self._lock:
            if self._connected and self._port == port and self._baudrate == baudrate:
                raise RuntimeError(f"Already connected to {port} at {baudrate} baud.")
            if self._connected:
                raise RuntimeError(
                    f"Port {self._port} is already open. Disconnect before opening {port}."
                )

            self._status = "CONNECTING"
            self._port = port
            self._baudrate = baudrate
            self._last_error = None
            self._stop_event.clear()

            try:
                ser = self._port_factory(
                    port=port,
                    baudrate=baudrate,
                    timeout=0.5,
                    write_timeout=0.5,
                )
            except Exception as exc:
                msg = f"Failed to open serial port {port}: {exc}"
                self._status = "ERROR"
                self._connected = False
                self._record_error(msg)
                raise RuntimeError(msg) from exc

            self._serial = ser
            self._connected = True
            self._status = "CONNECTED"
            self._last_received_monotonic = None

            self._reader_thread = threading.Thread(
                target=self._read_loop,
                name=f"motorguard-serial-{port}",
                daemon=True,
            )
            self._reader_thread.start()
            self._schedule_coro(self._on_state_change)
            return self.get_status()

    def disconnect(self) -> SerialStatusResponse:
        with self._lock:
            self._stop_event.set()
            ser = self._serial
            self._serial = None
            self._connected = False
            self._status = "DISCONNECTED"

            if ser is not None:
                try:
                    if getattr(ser, "is_open", True):
                        ser.close()
                except Exception as exc:
                    logger.warning("Error closing serial port: %s", exc)

            thread = self._reader_thread
            self._reader_thread = None

        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=2.0)

        self._schedule_coro(self._on_state_change)
        return self.get_status()

    def _record_error(self, message: str, raw_snippet: Optional[str] = None) -> None:
        now_iso = datetime.now(timezone.utc).isoformat()
        self._last_error = message
        self._recent_errors.appendleft(
            SerialErrorEntry(
                timestamp=now_iso,
                message=message,
                raw_snippet=raw_snippet[:200] if raw_snippet else None,
            )
        )

    def _schedule_coro(self, coro_fn: Callable[..., Coroutine[object, object, None]], *args: object) -> None:
        loop = self._loop
        if loop is not None and loop.is_running():
            asyncio.run_coroutine_threadsafe(coro_fn(*args), loop)

    def process_raw_line(self, raw_line: str) -> Optional[TelemetryPacket]:
        """Validate and process one newline-delimited serial frame."""
        stripped = raw_line.strip()
        if not stripped:
            return None

        with self._lock:
            self._last_raw_line = stripped[:500]

        try:
            data = json.loads(stripped)
            if not isinstance(data, dict):
                raise ValueError("JSON payload must be an object")
            packet = TelemetryPacket.model_validate(data)
        except Exception as exc:
            with self._lock:
                self._malformed_packets_count += 1
                self._record_error(f"Invalid JSON telemetry rejected: {exc}", stripped)
            self._schedule_coro(self._on_state_change)
            return None

        now_iso = datetime.now(timezone.utc).isoformat()
        with self._lock:
            self._valid_packets_count += 1
            self._last_received_monotonic = time.monotonic()
            self._last_received_at = now_iso
            self._latest_packet = packet
            self._last_error = None

        self._schedule_coro(self._on_valid_packet, packet, now_iso)
        return packet

    def _read_loop(self) -> None:
        while not self._stop_event.is_set():
            with self._lock:
                ser = self._serial
            if ser is None:
                break

            try:
                raw_bytes = ser.readline()
            except (SerialException, OSError, ValueError) as exc:
                if self._stop_event.is_set():
                    break
                with self._lock:
                    self._connected = False
                    self._status = "ERROR"
                    self._record_error(f"USB serial disconnected or read failure: {exc}")
                    try:
                        ser.close()
                    except Exception:
                        pass
                    self._serial = None
                self._schedule_coro(self._on_state_change)
                break
            except Exception as exc:
                if self._stop_event.is_set():
                    break
                with self._lock:
                    self._connected = False
                    self._status = "ERROR"
                    self._record_error(f"Unexpected serial reader error: {exc}")
                    self._serial = None
                self._schedule_coro(self._on_state_change)
                break

            if not raw_bytes:
                continue

            try:
                line = raw_bytes.decode("utf-8", errors="replace")
            except Exception as exc:
                with self._lock:
                    self._malformed_packets_count += 1
                    self._record_error(f"UTF-8 decode error: {exc}")
                continue

            self.process_raw_line(line)

    def is_stale(self) -> bool:
        with self._lock:
            if not self._connected:
                return False
            if self._last_received_monotonic is None:
                return False
            return (time.monotonic() - self._last_received_monotonic) > self.stale_timeout_sec

    def get_latest_packet(self) -> Optional[TelemetryPacket]:
        with self._lock:
            return self._latest_packet

    def get_status(self) -> SerialStatusResponse:
        with self._lock:
            stale = self.is_stale()
            valid_receiving = (
                self._connected
                and self._valid_packets_count > 0
                and not stale
                and self._last_received_monotonic is not None
            )
            return SerialStatusResponse(
                connected=self._connected,
                port=self._port,
                baudrate=self._baudrate,
                status=self._status,  # type: ignore[arg-type]
                last_received_at=self._last_received_at,
                valid_json_receiving=valid_receiving,
                valid_packets_count=self._valid_packets_count,
                malformed_packets_count=self._malformed_packets_count,
                last_raw_line=self._last_raw_line,
                last_error=self._last_error,
                recent_errors=list(self._recent_errors),
                is_stale=stale,
            )
