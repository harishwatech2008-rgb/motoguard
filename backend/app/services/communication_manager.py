"""Centralized communication mode, exclusive source gating, USB auto-connect, and state manager."""

from __future__ import annotations

import asyncio
from collections import deque
from datetime import datetime, timezone
import threading
import time
from typing import Any, Callable, Deque, Dict, List, Optional

from pydantic import ValidationError

from app.config import Settings, get_advertised_ip, settings
from app.database import ConfigRepository, EventRepository, SQLiteDatabase, TelemetryRepository
from app.models import (
    CommunicationMode,
    CommunicationSource,
    ConnectionErrorEntry,
    ConnectionState,
    ConnectionStatusResponse,
    DeviceConfigResponse,
    DeviceConfigUpdate,
    ThresholdConfig,
    TokenRegenerateResponse,
)
from app.services.fault_detector import FaultDetector
from app.services.sensor_health import SensorHealthTracker
from app.services.sensor_processor import SensorProcessor
from app.services.serial_manager import SerialManager
from app.services.websocket_manager import WebSocketManager
from app.services.wifi_ingestion import WifiSecurityService


class CommunicationManager:
    """Single source of truth coordinating USB Serial, Wi-Fi HTTP, Simulation, validation, and WS."""

    def __init__(
        self,
        ws_manager: WebSocketManager,
        cfg: Settings | None = None,
        serial_factory: Optional[Callable[..., Any]] = None,
        port_lister: Optional[Callable[[], List[Any]]] = None,
        db_path: Optional[str] = None,
    ) -> None:
        self._cfg = cfg or settings
        self._ws = ws_manager
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._lock = threading.RLock()

        # SQLite persistence & repositories
        self.db = SQLiteDatabase(db_path or self._cfg.DATABASE_PATH)
        self.event_repo = EventRepository(self.db)
        self.telemetry_repo = TelemetryRepository(self.db)
        self.config_repo = ConfigRepository(self.db)

        default_thr = ThresholdConfig(
            temp_warning_c=self._cfg.TEMP_WARNING_C,
            temp_critical_c=self._cfg.TEMP_CRITICAL_C,
            vibration_warning_rms=self._cfg.VIBRATION_WARNING_RMS,
            vibration_critical_rms=self._cfg.VIBRATION_CRITICAL_RMS,
            current_warning_a=self._cfg.CURRENT_WARNING_A,
            current_critical_a=self._cfg.CURRENT_CRITICAL_A,
            rpm_nominal=self._cfg.RPM_NOMINAL,
            rpm_warning_min=self._cfg.RPM_WARNING_MIN,
            rpm_critical_min=self._cfg.RPM_CRITICAL_MIN,
            hysteresis_ratio=self._cfg.HYSTERESIS_RATIO,
            data_timeout_seconds=self._cfg.OFFLINE_TIMEOUT_SECONDS,
        )
        self.thresholds = self.config_repo.load_thresholds(default_thr)
        self._configured_device_id = self.config_repo.get_value("device_id") or self._cfg.DEVICE_ID
        stored_baud = self.config_repo.get_value("serial_baud_rate")
        self._serial_baud_rate = int(stored_baud) if stored_baud else self._cfg.SERIAL_BAUD_RATE

        self.wifi_security = WifiSecurityService(self._cfg, self.config_repo)
        self.sensor_health = SensorHealthTracker(
            stale_timeout_seconds=self.thresholds.data_timeout_seconds
        )
        self.fault_detector = FaultDetector(self.event_repo, self.thresholds)
        self.sensor_processor = SensorProcessor(
            cfg=self._cfg,
            thresholds=self.thresholds,
            sensor_health=self.sensor_health,
            fault_detector=self.fault_detector,
            telemetry_repo=self.telemetry_repo,
        )

        self.serial_manager = SerialManager(
            on_telemetry=self._on_serial_telemetry,
            on_status_change=self._on_serial_status_change,
            on_error=self._on_serial_error,
            reconnect_interval_sec=self._cfg.SERIAL_RECONNECT_INTERVAL_SEC,
            esp32_vids=self._cfg.esp32_vid_set,
            serial_factory=serial_factory,
            port_lister=port_lister,
        )

        # Startup default is strictly DISCONNECTED until verified hardware data arrives
        self._active_mode: CommunicationMode = CommunicationMode.DISCONNECTED
        self._wifi_status: str = "INACTIVE"
        self._wifi_last_client_ip: Optional[str] = None
        self._auto_connect_usb_waiting: bool = False
        self._usb_extra_diagnosis: Optional[str] = None

        self._device_id: str = self._configured_device_id
        self._communication_source: CommunicationSource = CommunicationSource.NONE
        self._is_device_online: bool = False
        self._was_ever_online: bool = False
        self._last_data_received: Optional[str] = None
        self._last_valid_timestamp: Optional[str] = None
        self._last_rx_mono: Optional[float] = None
        self._received_message_count: int = 0
        self._rejected_message_count: int = 0

        self._latest_telemetry: Optional[Dict[str, Any]] = None
        self._telemetry_history: Deque[Dict[str, Any]] = deque(
            self.telemetry_repo.get_history(limit=200),
            maxlen=200,
        )
        self._connection_errors: Deque[ConnectionErrorEntry] = deque(maxlen=40)

        self._simulation_running: bool = False
        self._simulation_scenario: str = "normal"

    def set_event_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def set_simulation_running(self, running: bool, scenario: str = "normal") -> None:
        with self._lock:
            self._simulation_running = running
            self._simulation_scenario = scenario
            if running:
                # Isolate simulation from hardware
                if self.serial_manager.is_connected or self.serial_manager.status == "RECONNECTING":
                    self.serial_manager.disconnect()
                self._active_mode = CommunicationMode.SIMULATION
                self._wifi_status = "INACTIVE"
                self._auto_connect_usb_waiting = False
                self._is_device_online = False
                self._last_rx_mono = None
                self.sensor_health.reset_for_offline("Simulation mode initializing...")
            else:
                if self._active_mode == CommunicationMode.SIMULATION:
                    self._active_mode = CommunicationMode.DISCONNECTED
                    self._communication_source = CommunicationSource.NONE
                    self._is_device_online = False
                    self._last_rx_mono = None
                    self.sensor_health.reset_for_offline("Simulation stopped.")
        self._schedule_broadcast(self._build_status_event())

    def _schedule_broadcast(self, message: Dict[str, Any]) -> None:
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        try:
            running_loop = asyncio.get_running_loop()
        except RuntimeError:
            running_loop = None

        if running_loop is loop:
            asyncio.create_task(self._ws.broadcast_json(message))
        else:
            asyncio.run_coroutine_threadsafe(
                self._ws.broadcast_json(message),
                loop,
            )

    def record_error(self, source: str, code: str, message: str) -> None:
        entry = ConnectionErrorEntry(
            timestamp=datetime.now(timezone.utc).isoformat(),
            source=source,
            code=code,
            message=message,
        )
        with self._lock:
            self._connection_errors.appendleft(entry)
        self._schedule_broadcast(self._build_status_event())

    def _on_serial_telemetry(self, raw_data: Dict[str, Any], _raw_line: str) -> None:
        try:
            res = self.ingest_telemetry(raw_data, CommunicationSource.USB_SERIAL)
            if res.get("accepted"):
                self.serial_manager.mark_valid_json_seen()
        except (ValidationError, ValueError) as exc:
            self._usb_extra_diagnosis = f"ESP32 data format invalid: {exc}"
            self.record_error("USB_SERIAL", "SERIAL_PAYLOAD_INVALID", f"Rejected serial packet: {exc}")

    def _on_serial_status_change(self, status: str, detail: Optional[str]) -> None:
        with self._lock:
            if status in {"DISCONNECTED", "ERROR", "RECONNECTING"} and (
                self._active_mode == CommunicationMode.USB_SERIAL
            ):
                self._is_device_online = False
                if status == "ERROR" and detail:
                    self.fault_detector.record_communication_event(
                        device_id=self._device_id,
                        fault_type="USB_SERIAL_FAILURE",
                        event_type="COMM_FAILURE",
                        severity="CRITICAL",
                        message=detail,
                        source="USB_SERIAL",
                        sensor_health_map=self.sensor_health.get_status_map(),
                    )
        self._schedule_broadcast(self._build_status_event())

    def _on_serial_error(self, code: str, message: str) -> None:
        self.record_error("USB_SERIAL", code, message)

    def select_mode(
        self,
        mode: CommunicationMode,
        port: Optional[str] = None,
        baud_rate: Optional[int] = None,
    ) -> ConnectionStatusResponse:
        """Switch active communication mode cleanly, releasing previous resources first."""
        if mode != CommunicationMode.USB_SERIAL:
            if self.serial_manager.is_connected or self.serial_manager.status == "RECONNECTING":
                self.serial_manager.disconnect()

        with self._lock:
            self._active_mode = mode
            self._is_device_online = False
            self._last_rx_mono = None
            self._usb_extra_diagnosis = None
            self._auto_connect_usb_waiting = False

            if mode == CommunicationMode.WIFI:
                self._wifi_status = "LISTENING"
                self._communication_source = CommunicationSource.NONE
                self.sensor_health.reset_for_offline("Wi-Fi listening; waiting for authenticated ESP32 POST.")
            elif mode == CommunicationMode.USB_SERIAL:
                self._wifi_status = "INACTIVE"
                self._communication_source = CommunicationSource.NONE
                self.sensor_health.reset_for_offline("USB Serial mode active; waiting for valid ESP32 data.")
            elif mode == CommunicationMode.SIMULATION:
                self._wifi_status = "INACTIVE"
                self._communication_source = CommunicationSource.NONE
            else:
                self._wifi_status = "INACTIVE"
                self._communication_source = CommunicationSource.NONE
                self.sensor_health.reset_for_offline("No communication mode selected.")

        if mode == CommunicationMode.USB_SERIAL:
            target_baud = baud_rate or self._serial_baud_rate
            if port:
                self.connect_usb(port=port, baud_rate=target_baud, auto_reconnect=True)
            else:
                self.auto_connect_usb(baud_rate=target_baud)
        else:
            self._schedule_broadcast(self._build_status_event())

        return self.get_status()

    def auto_connect_usb(self, baud_rate: Optional[int] = None) -> ConnectionStatusResponse:
        """Auto-detect eligible ESP32 ports and connect only if a single unique ESP32 exists."""
        target_baud = baud_rate or self._serial_baud_rate
        selected, code, ports = self.serial_manager.find_unique_esp32_port()

        if code == "UNIQUE_MATCH" and selected is not None:
            self._auto_connect_usb_waiting = False
            self._usb_extra_diagnosis = None
            return self.connect_usb(
                port=selected.device,
                baud_rate=target_baud,
                auto_reconnect=True,
            )

        with self._lock:
            self._active_mode = CommunicationMode.USB_SERIAL
            self._auto_connect_usb_waiting = True
            if code == "MULTIPLE_CANDIDATES":
                names = ", ".join(p.device for p in ports if p.is_esp32_candidate)
                self._usb_extra_diagnosis = (
                    f"Multiple eligible ESP32 USB devices detected ({names}). Select a port manually."
                )
            else:
                self._usb_extra_diagnosis = "ESP32 USB device not detected. Connect USB cable or select port."
        self._schedule_broadcast(self._build_status_event())
        return self.get_status()

    def connect_usb(
        self,
        port: Optional[str] = None,
        baud_rate: int = 115200,
        auto_reconnect: bool = True,
    ) -> ConnectionStatusResponse:
        """Switch to USB_SERIAL mode and open COM port (auto-detecting if port omitted)."""
        if not port:
            return self.auto_connect_usb(baud_rate=baud_rate)

        with self._lock:
            self._active_mode = CommunicationMode.USB_SERIAL
            self._wifi_status = "INACTIVE"
            self._is_device_online = False
            self._last_rx_mono = None
            self._auto_connect_usb_waiting = False
            self._usb_extra_diagnosis = None

        self.serial_manager.connect(
            port=port,
            baud_rate=baud_rate,
            auto_reconnect=auto_reconnect,
        )
        self._schedule_broadcast(self._build_status_event())
        return self.get_status()

    def disconnect_usb(self) -> ConnectionStatusResponse:
        """Disconnect USB Serial and release port cleanly."""
        self.serial_manager.disconnect()
        with self._lock:
            self._auto_connect_usb_waiting = False
            self._usb_extra_diagnosis = None
            if self._active_mode == CommunicationMode.USB_SERIAL:
                self._active_mode = CommunicationMode.DISCONNECTED
                self._is_device_online = False
                self._communication_source = CommunicationSource.NONE
                self.sensor_health.reset_for_offline("USB serial disconnected.")
        self._schedule_broadcast(self._build_status_event())
        return self.get_status()

    def ingest_telemetry(
        self,
        raw_data: Dict[str, Any],
        source: CommunicationSource,
        client_ip: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Validate, deduplicate, evaluate sensor health & faults, persist, and broadcast."""
        with self._lock:
            active_mode = self._active_mode
            sim_running = self._simulation_running

        # Enforce exclusive active-source policy
        if source == CommunicationSource.SIMULATION:
            if not sim_running:
                return {"accepted": False, "duplicate": False, "reason": "Simulation is not active"}
        elif source == CommunicationSource.WIFI:
            if sim_running or active_mode != CommunicationMode.WIFI:
                return {
                    "accepted": False,
                    "duplicate": False,
                    "reason": f"Ignored Wi-Fi payload because active mode is {active_mode.value}",
                }
        elif source == CommunicationSource.USB_SERIAL:
            if sim_running or active_mode != CommunicationMode.USB_SERIAL:
                return {
                    "accepted": False,
                    "duplicate": False,
                    "reason": f"Ignored USB payload because active mode is {active_mode.value}",
                }

        try:
            payload = self.sensor_processor.validate_payload(
                raw_data,
                enforce_device_id=(source != CommunicationSource.SIMULATION),
            )
        except (ValidationError, ValueError) as exc:
            with self._lock:
                self._rejected_message_count += 1
            msg = f"Invalid telemetry payload: {exc}"
            self.record_error(source.value, "INVALID_PAYLOAD", msg)
            raise

        with self._lock:
            if self.sensor_processor.is_duplicate(payload):
                return {
                    "accepted": False,
                    "duplicate": True,
                    "reason": "Duplicate telemetry packet suppressed",
                    "device_id": payload.device_id,
                    "timestamp": payload.timestamp,
                }

            now_mono = time.monotonic()
            enriched = self.sensor_processor.process(
                payload=payload,
                source=source,
                now_mono=now_mono,
            )

            was_offline = self._was_ever_online and not self._is_device_online
            self._device_id = payload.device_id
            self._communication_source = source
            self._is_device_online = True
            self._was_ever_online = True
            self._last_data_received = enriched["received_at"]
            self._last_valid_timestamp = payload.timestamp
            self._last_rx_mono = now_mono
            self._received_message_count += 1
            self._latest_telemetry = enriched
            self._telemetry_history.appendleft(enriched)

            if source == CommunicationSource.WIFI:
                self._wifi_status = "RECEIVING"
                if client_ip:
                    self._wifi_last_client_ip = client_ip

            if was_offline:
                self.fault_detector.record_communication_event(
                    device_id=payload.device_id,
                    fault_type="ESP32_DISCONNECTED",
                    event_type="DEVICE_ONLINE",
                    severity="INFO",
                    message=f"ESP32 communication restored via {source.value}.",
                    source=source.value,
                    sensor_health_map=enriched["sensor_health"],
                    is_recovery=True,
                )

            if source == CommunicationSource.USB_SERIAL:
                self.serial_manager.mark_valid_json_seen()
                self._usb_extra_diagnosis = None

        ws_message = {
            "type": "telemetry",
            "data": enriched,
            "connection": self.get_status().model_dump(),
            "sensors": [d.model_dump() for d in self.sensor_health.get_diagnostics()],
        }
        self._schedule_broadcast(ws_message)

        return {
            "accepted": True,
            "duplicate": False,
            "device_id": payload.device_id,
            "communication_source": source.value,
            "fault_evaluation": enriched["fault_evaluation"],
        }

    def check_offline_status(self) -> bool:
        """Watchdog checking data timeout, sensor staleness, and USB hot-plug auto-connect."""
        changed = False

        # Auto-connect if user selected USB_SERIAL and is waiting for a unique ESP32 plug-in
        with self._lock:
            waiting_usb = (
                self._active_mode == CommunicationMode.USB_SERIAL
                and self._auto_connect_usb_waiting
                and not self.serial_manager.is_connected
                and not self._simulation_running
            )
        if waiting_usb:
            selected, code, _ = self.serial_manager.find_unique_esp32_port()
            if code == "UNIQUE_MATCH" and selected is not None:
                try:
                    self.connect_usb(
                        port=selected.device,
                        baud_rate=self._serial_baud_rate,
                        auto_reconnect=True,
                    )
                except Exception:
                    pass

        with self._lock:
            if self._active_mode == CommunicationMode.DISCONNECTED:
                return False
            if self._last_rx_mono is None:
                return False

            elapsed = time.monotonic() - self._last_rx_mono
            timeout = self.thresholds.data_timeout_seconds
            if elapsed > timeout and self._is_device_online:
                self._is_device_online = False
                if self._active_mode == CommunicationMode.WIFI:
                    self._wifi_status = "OFFLINE"
                elif self._active_mode == CommunicationMode.USB_SERIAL:
                    self._usb_extra_diagnosis = (
                        f"Incoming serial data stale ({elapsed:.1f}s without valid frame)."
                    )
                self.sensor_health.check_staleness()
                msg = f"Device offline: no valid telemetry received for {elapsed:.1f}s"
                self.record_error(self._active_mode.value, "DEVICE_OFFLINE", msg)
                self.fault_detector.record_communication_event(
                    device_id=self._device_id,
                    fault_type="ESP32_DISCONNECTED",
                    event_type="DEVICE_OFFLINE",
                    severity="CRITICAL",
                    message=msg,
                    source=self._active_mode.value,
                    sensor_health_map=self.sensor_health.get_status_map(),
                )
                changed = True

        if changed:
            self._schedule_broadcast(self._build_status_event())
        return changed

    def _compute_connection_state(self) -> tuple[ConnectionState, str]:
        if self._simulation_running or self._active_mode == CommunicationMode.SIMULATION:
            if self._is_device_online:
                return "SIMULATION", "SIMULATION"
            if self._was_ever_online and not self._is_device_online and self._last_rx_mono is not None:
                return "OFFLINE", "OFFLINE"
            return "SIMULATION", "SIMULATION"

        if self._active_mode == CommunicationMode.DISCONNECTED:
            return "NO_DEVICE_CONNECTED", "OFFLINE"

        if self._active_mode == CommunicationMode.USB_SERIAL:
            if self.serial_manager.status == "ERROR" and not self._is_device_online:
                return "ERROR", "OFFLINE"
            if self._is_device_online:
                return "LIVE_USB_HARDWARE", "LIVE USB HARDWARE"
            if self._was_ever_online and self._last_rx_mono is not None:
                return "OFFLINE", "OFFLINE"
            if self.serial_manager.is_connected:
                return "WAITING_FOR_DATA", "OFFLINE"
            return "NO_DEVICE_CONNECTED", "OFFLINE"

        if self._active_mode == CommunicationMode.WIFI:
            if self._is_device_online:
                return "LIVE_WI_FI_HARDWARE", "LIVE WI-FI HARDWARE"
            if self._wifi_status == "OFFLINE":
                return "OFFLINE", "OFFLINE"
            return "WAITING_FOR_DATA", "OFFLINE"

        return "NO_DEVICE_CONNECTED", "OFFLINE"

    def _build_status_event(self) -> Dict[str, Any]:
        return {
            "type": "connection_status",
            "connection": self.get_status().model_dump(),
            "sensors": [d.model_dump() for d in self.sensor_health.get_diagnostics()],
        }

    def get_latest_telemetry(self) -> Optional[Dict[str, Any]]:
        with self._lock:
            return dict(self._latest_telemetry) if self._latest_telemetry else None

    def get_telemetry_history(self, limit: int = 50, include_simulation: bool = True) -> List[Dict[str, Any]]:
        with self._lock:
            items = list(self._telemetry_history)
        if not include_simulation:
            items = [i for i in items if not i.get("is_simulated")]
        return items[:limit]

    def get_device_config(self) -> DeviceConfigResponse:
        ip = get_advertised_ip(self._cfg)
        return DeviceConfigResponse(
            device_id=self._configured_device_id,
            serial_baud_rate=self._serial_baud_rate,
            data_timeout_seconds=self.thresholds.data_timeout_seconds,
            wifi_auth_enabled=self.wifi_security.auth_enabled,
            wifi_token_configured=True,
            wifi_token_preview=self.wifi_security.token_preview,
            laptop_ip=ip,
            backend_port=self._cfg.PORT,
            wifi_ingest_url=f"http://{ip}:{self._cfg.PORT}/api/sensor-data",
            temp_warning_c=self.thresholds.temp_warning_c,
            temp_critical_c=self.thresholds.temp_critical_c,
            vibration_warning_rms=self.thresholds.vibration_warning_rms,
            vibration_critical_rms=self.thresholds.vibration_critical_rms,
            current_warning_a=self.thresholds.current_warning_a,
            current_critical_a=self.thresholds.current_critical_a,
            rpm_nominal=self.thresholds.rpm_nominal,
            rpm_warning_min=self.thresholds.rpm_warning_min,
            rpm_critical_min=self.thresholds.rpm_critical_min,
            hysteresis_ratio=self.thresholds.hysteresis_ratio,
        )

    def update_device_config(self, update: DeviceConfigUpdate) -> DeviceConfigResponse:
        with self._lock:
            if update.device_id is not None:
                self._configured_device_id = update.device_id.strip()
                self._cfg.DEVICE_ID = self._configured_device_id
                self.config_repo.set_value("device_id", self._configured_device_id)
            if update.serial_baud_rate is not None:
                self._serial_baud_rate = update.serial_baud_rate
                self.config_repo.set_value("serial_baud_rate", str(update.serial_baud_rate))
            if update.wifi_auth_enabled is not None:
                self.wifi_security.set_auth_enabled(update.wifi_auth_enabled)

            next_thr = self.thresholds.model_copy(
                update={
                    k: v
                    for k, v in update.model_dump(exclude_none=True).items()
                    if k in ThresholdConfig.model_fields
                }
            )
            if next_thr.temp_warning_c >= next_thr.temp_critical_c:
                raise ValueError("temp_warning_c must be less than temp_critical_c")
            if next_thr.vibration_warning_rms >= next_thr.vibration_critical_rms:
                raise ValueError("vibration_warning_rms must be less than vibration_critical_rms")
            if next_thr.current_warning_a >= next_thr.current_critical_a:
                raise ValueError("current_warning_a must be less than current_critical_a")
            if next_thr.rpm_critical_min >= next_thr.rpm_warning_min:
                raise ValueError("rpm_critical_min must be less than rpm_warning_min")

            self.thresholds = self.config_repo.save_thresholds(next_thr)
            self.fault_detector.thresholds = self.thresholds
            self.sensor_processor.thresholds = self.thresholds
            self.sensor_health.stale_timeout_seconds = self.thresholds.data_timeout_seconds

        self._schedule_broadcast(self._build_status_event())
        return self.get_device_config()

    def regenerate_wifi_token(self) -> TokenRegenerateResponse:
        token, preview = self.wifi_security.regenerate_token()
        self._schedule_broadcast(self._build_status_event())
        return TokenRegenerateResponse(
            token=token,
            token_preview=preview,
            message="New Wi-Fi Bearer token generated. Previous token has been revoked.",
        )

    def get_status(self) -> ConnectionStatusResponse:
        backend_ip = get_advertised_ip(self._cfg)
        ports = self.serial_manager.list_ports()
        with self._lock:
            seconds_since: Optional[float] = None
            if self._last_rx_mono is not None:
                seconds_since = round(time.monotonic() - self._last_rx_mono, 2)

            conn_state, label = self._compute_connection_state()
            diag = self._usb_extra_diagnosis or self.serial_manager.diagnosis
            if (
                self._active_mode == CommunicationMode.USB_SERIAL
                and self.serial_manager.is_connected
                and not self.serial_manager.valid_json_received
                and not self._usb_extra_diagnosis
            ):
                diag = "Serial connection opened, waiting for valid ESP32 JSON telemetry."

            return ConnectionStatusResponse(
                active_mode=self._active_mode,
                connection_state=conn_state,
                data_source_label=label,
                usb_status=self.serial_manager.status,
                usb_port=self.serial_manager.port,
                usb_baud_rate=self.serial_manager.baud_rate or self._serial_baud_rate,
                usb_auto_reconnect=self.serial_manager.auto_reconnect,
                usb_valid_json=self.serial_manager.valid_json_received,
                usb_last_message=self.serial_manager.last_raw_message,
                usb_diagnosis=diag,
                wifi_status=self._wifi_status,
                wifi_last_client_ip=self._wifi_last_client_ip,
                wifi_auth_enabled=self.wifi_security.auth_enabled,
                wifi_token_configured=True,
                wifi_accepted_count=self.wifi_security.accepted_count,
                wifi_rejected_count=self.wifi_security.rejected_count,
                wifi_auth_failures=self.wifi_security.auth_failures,
                device_id=self._device_id,
                configured_device_id=self._configured_device_id,
                communication_source=self._communication_source,
                is_device_online=self._is_device_online,
                last_data_received=self._last_data_received,
                last_valid_timestamp=self._last_valid_timestamp,
                seconds_since_last_data=seconds_since,
                received_message_count=self._received_message_count,
                rejected_message_count=self._rejected_message_count,
                duplicates_suppressed=self.sensor_processor.duplicates_suppressed,
                backend_ip=backend_ip,
                backend_port=self._cfg.PORT,
                wifi_ingest_url=f"http://{backend_ip}:{self._cfg.PORT}/api/sensor-data",
                available_ports=ports,
                connection_errors=list(self._connection_errors),
                simulation_running=self._simulation_running,
                simulation_scenario=self._simulation_scenario,  # type: ignore[arg-type]
                sensor_health=self.sensor_health.get_status_map(),
            )
