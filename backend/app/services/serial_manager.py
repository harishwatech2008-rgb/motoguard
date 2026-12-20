"""Cross-platform PySerial USB manager with ESP32 discovery, partial-frame buffering, and safe reconnection."""

from __future__ import annotations

import json
import threading
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

import serial
from serial import SerialException
import serial.tools.list_ports

from app.models import SerialPortInfo

DEFAULT_ESP32_VIDS: Set[int] = {0x10C4, 0x1A86, 0x0403, 0x303A, 0x2341}
ESP32_KEYWORDS = ("CP210", "CH340", "CH910", "ESP32", "ESPRESSIF", "FTDI", "USB-SERIAL", "UART")


class SerialManager:
    """Manages background USB Serial reading, partial JSON framing, and safe disconnection/reconnection."""

    def __init__(
        self,
        on_telemetry: Callable[[Dict[str, Any], str], None],
        on_status_change: Callable[[str, Optional[str]], None],
        on_error: Callable[[str, str], None],
        reconnect_interval_sec: float = 3.0,
        esp32_vids: Optional[Set[int]] = None,
        serial_factory: Optional[Callable[..., Any]] = None,
        port_lister: Optional[Callable[[], List[Any]]] = None,
    ) -> None:
        self._on_telemetry = on_telemetry
        self._on_status_change = on_status_change
        self._on_error = on_error
        self._reconnect_interval_sec = reconnect_interval_sec
        self._esp32_vids = esp32_vids or DEFAULT_ESP32_VIDS
        self._serial_factory = serial_factory or serial.Serial
        self._port_lister = port_lister or serial.tools.list_ports.comports

        self._lock = threading.RLock()
        self._serial: Optional[Any] = None
        self._port: Optional[str] = None
        self._baud_rate: int = 115200
        self._auto_reconnect: bool = True
        self._status: str = "DISCONNECTED"
        self._last_raw_message: Optional[str] = None
        self._valid_json_received: bool = False
        self._diagnosis: Optional[str] = "No USB serial connection active."

        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._rx_buffer: bytearray = bytearray()

    @property
    def status(self) -> str:
        with self._lock:
            return self._status

    @property
    def port(self) -> Optional[str]:
        with self._lock:
            return self._port

    @property
    def baud_rate(self) -> int:
        with self._lock:
            return self._baud_rate

    @property
    def auto_reconnect(self) -> bool:
        with self._lock:
            return self._auto_reconnect

    @property
    def valid_json_received(self) -> bool:
        with self._lock:
            return self._valid_json_received

    @property
    def last_raw_message(self) -> Optional[str]:
        with self._lock:
            return self._last_raw_message

    @property
    def diagnosis(self) -> Optional[str]:
        with self._lock:
            return self._diagnosis

    @property
    def is_connected(self) -> bool:
        with self._lock:
            return self._status in {"CONNECTED", "WAITING_FOR_DATA"} and self._serial is not None

    def list_ports(self) -> List[SerialPortInfo]:
        """Discover available COM / tty serial ports with USB VID, PID, serial number, and ESP32 eligibility."""
        ports = self._port_lister()
        result: List[SerialPortInfo] = []
        for p in ports:
            device = str(getattr(p, "device", "") or "")
            desc = str(getattr(p, "description", "Unknown") or "Unknown")
            hwid = str(getattr(p, "hwid", "") or "")
            mfg = getattr(p, "manufacturer", None)
            vid = getattr(p, "vid", None)
            pid = getattr(p, "pid", None)
            serial_num = getattr(p, "serial_number", None)

            vid_pid = (
                f"{vid:04X}:{pid:04X}"
                if isinstance(vid, int) and isinstance(pid, int)
                else None
            )

            blob = f"{desc} {hwid} {mfg or ''}".upper()
            is_candidate = False
            reason = None
            if isinstance(vid, int) and vid in self._esp32_vids:
                is_candidate = True
                reason = f"USB VID 0x{vid:04X} matches ESP32 USB-UART bridge"
            elif any(kw in blob for kw in ESP32_KEYWORDS):
                is_candidate = True
                reason = "Port description/HWID matches ESP32 USB-UART adapter"

            result.append(
                SerialPortInfo(
                    device=device,
                    description=desc,
                    hwid=hwid,
                    manufacturer=str(mfg) if mfg else None,
                    vid=vid if isinstance(vid, int) else None,
                    pid=pid if isinstance(pid, int) else None,
                    vid_pid=vid_pid,
                    serial_number=str(serial_num) if serial_num else None,
                    is_esp32_candidate=is_candidate,
                    match_reason=reason,
                )
            )
        result.sort(key=lambda item: (not item.is_esp32_candidate, item.device))
        return result

    def find_unique_esp32_port(self) -> Tuple[Optional[SerialPortInfo], str, List[SerialPortInfo]]:
        """Auto-detect eligible ESP32 USB ports.

        Returns (selected_port_or_none, status_code, all_ports).
        status_code in {'UNIQUE_MATCH', 'NO_ESP32_FOUND', 'MULTIPLE_CANDIDATES'}.
        """
        ports = self.list_ports()
        candidates = [p for p in ports if p.is_esp32_candidate]
        if len(candidates) == 1:
            return candidates[0], "UNIQUE_MATCH", ports
        if len(candidates) > 1:
            return None, "MULTIPLE_CANDIDATES", ports
        return None, "NO_ESP32_FOUND", ports

    def mark_valid_json_seen(self) -> None:
        with self._lock:
            self._valid_json_received = True
            if self._status == "WAITING_FOR_DATA":
                self._status = "CONNECTED"
            self._diagnosis = "Receiving valid ESP32 JSON telemetry over USB Serial."

    def connect(
        self,
        port: str,
        baud_rate: int = 115200,
        auto_reconnect: bool = True,
    ) -> None:
        """Open serial port and start non-blocking background reader thread."""
        self.disconnect()

        with self._lock:
            self._port = port
            self._baud_rate = baud_rate
            self._auto_reconnect = auto_reconnect
            self._valid_json_received = False
            self._rx_buffer.clear()
            self._stop_event.clear()

            try:
                self._serial = self._serial_factory(
                    port=port,
                    baudrate=baud_rate,
                    timeout=0.25,
                )
                self._status = "WAITING_FOR_DATA"
                self._diagnosis = (
                    f"Serial port {port} opened at {baud_rate} baud; waiting for valid ESP32 JSON."
                )
            except Exception as exc:
                self._serial = None
                self._status = "ERROR"
                err_text = str(exc)
                if "PermissionError" in repr(exc) or "Access is denied" in err_text or "busy" in err_text.lower():
                    code = "COM_PORT_OCCUPIED"
                    self._diagnosis = (
                        f"COM port {port} is occupied by another application (e.g., Arduino Serial Monitor)."
                    )
                else:
                    code = "SERIAL_OPEN_FAILED"
                    self._diagnosis = f"Failed to open serial port {port} at {baud_rate} baud: {exc}"
                self._on_status_change("ERROR", self._diagnosis)
                self._on_error(code, self._diagnosis)
                raise

            self._on_status_change("WAITING_FOR_DATA", self._diagnosis)
            self._thread = threading.Thread(
                target=self._read_loop,
                name=f"motorguard-serial-{port}",
                daemon=True,
            )
            self._thread.start()

    def disconnect(self) -> None:
        """Stop background reader and release serial port cleanly."""
        self._stop_event.set()
        thread_to_join: Optional[threading.Thread] = None

        with self._lock:
            if self._serial is not None:
                try:
                    self._serial.close()
                except Exception:
                    pass
                self._serial = None
            thread_to_join = self._thread
            self._thread = None
            prev_status = self._status
            self._status = "DISCONNECTED"
            self._valid_json_received = False
            self._rx_buffer.clear()
            self._diagnosis = "USB serial disconnected."

        if (
            thread_to_join is not None
            and thread_to_join.is_alive()
            and thread_to_join is not threading.current_thread()
        ):
            thread_to_join.join(timeout=2.0)

        if prev_status != "DISCONNECTED":
            self._on_status_change("DISCONNECTED", None)

    def _close_handle_only(self) -> None:
        with self._lock:
            if self._serial is not None:
                try:
                    self._serial.close()
                except Exception:
                    pass
                self._serial = None
            self._rx_buffer.clear()

    def _sleep_interruptible(self, seconds: float) -> bool:
        return self._stop_event.wait(timeout=seconds)

    def _process_chunk(self, chunk: bytes, port: str) -> None:
        """Append incoming bytes to buffer and extract complete newline-delimited frames."""
        if not chunk:
            return
        self._rx_buffer.extend(chunk)
        # Guard buffer size against runaway non-newline noise (max 64 KB)
        if len(self._rx_buffer) > 65536:
            self._rx_buffer = self._rx_buffer[-8192:]
            self._on_error("SERIAL_FRAME_OVERFLOW", f"Serial buffer overflow on {port}; truncated noise.")

        while b"\n" in self._rx_buffer:
            idx = self._rx_buffer.index(b"\n")
            raw_line = bytes(self._rx_buffer[:idx])
            del self._rx_buffer[: idx + 1]

            text = raw_line.decode("utf-8", errors="replace").strip()
            if not text:
                continue

            with self._lock:
                self._last_raw_message = text[:500]

            try:
                parsed = json.loads(text)
            except json.JSONDecodeError as exc:
                with self._lock:
                    self._diagnosis = f"Serial data format invalid on {port}: {exc}"
                self._on_error("SERIAL_INVALID_JSON", f"Invalid JSON on serial {port}: {exc}")
                continue

            if not isinstance(parsed, dict):
                with self._lock:
                    self._diagnosis = f"Serial payload on {port} must be a JSON object."
                self._on_error("SERIAL_INVALID_PAYLOAD", f"Serial payload on {port} must be a JSON object")
                continue

            self._on_telemetry(parsed, text)

    def _read_next_bytes(self, ser: Any) -> bytes:
        """Read available bytes without blocking excessively, supporting both real Serial and fake test streams."""
        in_waiting = getattr(ser, "in_waiting", 0)
        if isinstance(in_waiting, int) and in_waiting > 0 and hasattr(ser, "read"):
            data = ser.read(in_waiting)
            return bytes(data) if data else b""
        # Fallback to readline() so test FakeSerial objects and blocking streams work seamlessly
        line = ser.readline()
        if isinstance(line, str):
            return line.encode("utf-8")
        return bytes(line) if line else b""

    def _read_loop(self) -> None:
        while not self._stop_event.is_set():
            with self._lock:
                ser = self._serial
                port = self._port
                baud = self._baud_rate
                auto_reconnect = self._auto_reconnect

            if ser is None:
                if not auto_reconnect or not port:
                    break

                with self._lock:
                    self._status = "RECONNECTING"
                    self._valid_json_received = False
                    self._diagnosis = f"USB disconnected; attempting reconnect to {port}..."
                self._on_status_change("RECONNECTING", self._diagnosis)

                if self._sleep_interruptible(self._reconnect_interval_sec):
                    break

                try:
                    new_ser = self._serial_factory(
                        port=port,
                        baudrate=baud,
                        timeout=0.25,
                    )
                    with self._lock:
                        if self._stop_event.is_set():
                            new_ser.close()
                            break
                        self._serial = new_ser
                        self._status = "WAITING_FOR_DATA"
                        self._diagnosis = f"Reconnected to {port}; waiting for valid ESP32 JSON."
                    self._on_status_change("WAITING_FOR_DATA", self._diagnosis)
                except Exception as exc:
                    self._on_error("SERIAL_RECONNECT_FAILED", f"Serial reconnect failed on {port}: {exc}")
                continue

            try:
                chunk = self._read_next_bytes(ser)
            except (SerialException, OSError, ValueError) as exc:
                msg = f"USB serial disconnected ({port}): {exc}"
                self._close_handle_only()
                with self._lock:
                    self._status = "RECONNECTING" if auto_reconnect else "DISCONNECTED"
                    self._valid_json_received = False
                    self._diagnosis = msg
                self._on_error("USB_DISCONNECTED", msg)
                self._on_status_change(self._status, msg)
                if not auto_reconnect:
                    break
                continue

            if not chunk:
                # Tiny sleep prevents busy loop when in_waiting == 0 or non-blocking fake returns b""
                if self._sleep_interruptible(0.02):
                    break
                continue

            self._process_chunk(chunk, port or "UNKNOWN")
