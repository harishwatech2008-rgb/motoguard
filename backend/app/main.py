"""FastAPI entry point and application service orchestrator for MOTORGUARD."""

import asyncio
from collections import deque
from contextlib import asynccontextmanager
from datetime import datetime, timezone
import logging
from pathlib import Path
from typing import Callable, Deque, Dict, List, Optional, Set

from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
import serial.tools.list_ports

from .config import settings
from .database import DatabaseManager
from .fault_engine import build_enriched_telemetry
from .models import (
    ConditionHistoryPoint,
    DataSourceLiteral,
    EnrichedTelemetry,
    FaultEventRecord,
    SerialConnectRequest,
    SerialPortInfo,
    SerialStatusResponse,
    SimulationControlRequest,
    SimulationStatusResponse,
    TelemetryPacket,
    ThresholdConfig,
)
from .serial_manager import SerialCommunicationManager
from .simulator import MotorSimulator
from .ws_manager import WebSocketManager

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("motorguard")


class MotorGuardService:
    """Coordinates USB serial ingestion, simulation mode, fault analysis, SQLite, and WebSockets."""

    def __init__(
        self,
        *,
        db_path: Optional[str] = None,
        port_factory: Optional[Callable[..., object]] = None,
        list_ports_fn: Optional[Callable[[], list]] = None,
        stale_timeout_sec: Optional[float] = None,
    ) -> None:
        self.db = DatabaseManager(db_path or settings.db_path)
        self.thresholds: ThresholdConfig = self.db.load_thresholds()
        if stale_timeout_sec is not None:
            self.thresholds.stale_timeout_sec = stale_timeout_sec

        self.ws_manager = WebSocketManager()
        self.simulator = MotorSimulator()
        self.serial_manager = SerialCommunicationManager(
            on_valid_packet=self._handle_serial_packet,
            on_state_change=self._handle_serial_state_change,
            port_factory=port_factory,  # type: ignore[arg-type]
            list_ports_fn=list_ports_fn or serial.tools.list_ports.comports,
            stale_timeout_sec=self.thresholds.stale_timeout_sec,
        )

        self.telemetry_history: Deque[EnrichedTelemetry] = deque(maxlen=240)
        self.abnormal_readings: Deque[EnrichedTelemetry] = deque(maxlen=100)
        self._latest_enriched: Optional[EnrichedTelemetry] = None
        self._active_fault_signatures: Set[str] = set()
        self._was_stale: bool = False
        self._snapshot_counter: int = 0
        self._bg_tasks: List[asyncio.Task] = []
        self._stop_bg = asyncio.Event()

    async def start(self) -> None:
        loop = asyncio.get_running_loop()
        self.serial_manager.bind_event_loop(loop)
        self._stop_bg.clear()
        self._bg_tasks = [
            asyncio.create_task(self._simulation_loop(), name="motorguard-sim"),
            asyncio.create_task(self._watchdog_loop(), name="motorguard-watchdog"),
        ]
        # Build initial offline state
        self._latest_enriched = self._build_current_state(packet=None, data_source="NONE", received_at=None)

    async def stop(self) -> None:
        self._stop_bg.set()
        for task in self._bg_tasks:
            task.cancel()
        if self._bg_tasks:
            await asyncio.gather(*self._bg_tasks, return_exceptions=True)
        self._bg_tasks.clear()
        self.serial_manager.disconnect()

    def _build_current_state(
        self,
        *,
        packet: Optional[TelemetryPacket],
        data_source: DataSourceLiteral,
        received_at: Optional[str],
    ) -> EnrichedTelemetry:
        serial_status = self.serial_manager.get_status()
        now_iso = datetime.now(timezone.utc).isoformat()
        return build_enriched_telemetry(
            packet=packet,
            thresholds=self.thresholds,
            esp32_connected=serial_status.connected,
            serial_error=serial_status.last_error,
            is_stale=serial_status.is_stale,
            data_source=data_source,
            last_received_at=received_at or serial_status.last_received_at,
            fallback_timestamp=now_iso,
        )

    async def _ingest_enriched(self, enriched: EnrichedTelemetry, record_history: bool = True) -> None:
        self._latest_enriched = enriched

        if record_history and enriched.data_source != "NONE":
            self.telemetry_history.append(enriched)
            if enriched.dashboard_status in ("WARNING", "CRITICAL") or enriched.active_faults:
                self.abnormal_readings.appendleft(enriched)

            self._snapshot_counter += 1
            if self._snapshot_counter % 2 == 1:
                self.db.record_condition_snapshot(
                    ConditionHistoryPoint(
                        timestamp=enriched.packet.timestamp,
                        condition_score=enriched.condition_score,
                        dashboard_status=enriched.dashboard_status,
                        temperature_c=enriched.packet.temperature_c,
                        vibration_rms=enriched.packet.vibration_rms,
                        current_a=enriched.packet.current_a,
                        rpm=enriched.packet.rpm,
                        data_source=enriched.data_source,
                    )
                )

        # Edge-triggered fault event persistence (onset or severity change)
        new_signatures: Set[str] = set()
        for fault in enriched.active_faults:
            sig = f"{fault.code}:{fault.severity}:{enriched.data_source}"
            new_signatures.add(sig)
            if sig not in self._active_fault_signatures:
                self.db.record_fault_event(
                    fault_type=fault.label,
                    fault_code=fault.code,
                    severity=fault.severity,
                    message=fault.message,
                    device_id=enriched.packet.device_id,
                    timestamp=enriched.packet.timestamp,
                    temperature_c=enriched.packet.temperature_c,
                    vibration_rms=enriched.packet.vibration_rms,
                    current_a=enriched.packet.current_a,
                    rpm=enriched.packet.rpm,
                    relay_status=enriched.packet.relay_status,
                    data_source=enriched.data_source,
                    condition_score=enriched.condition_score,
                )
        self._active_fault_signatures = new_signatures

        await self.ws_manager.broadcast_json(
            {
                "type": "telemetry",
                "telemetry": enriched.model_dump(),
                "serial": self.serial_manager.get_status().model_dump(),
                "simulation": self.get_simulation_status().model_dump(),
            }
        )

    async def _handle_serial_packet(self, packet: TelemetryPacket, received_at: str) -> None:
        # Never mix simulated data with actual hardware readings:
        # if simulation mode is enabled, hardware packets still update serial diagnostics,
        # while active stream remains isolated unless user switches back to Hardware mode.
        if self.simulator.enabled:
            await self.broadcast_status_only()
            return

        self._was_stale = False
        enriched = self._build_current_state(
            packet=packet,
            data_source="HARDWARE_SERIAL",
            received_at=received_at,
        )
        await self._ingest_enriched(enriched, record_history=True)

    async def _handle_serial_state_change(self) -> None:
        if self.simulator.enabled:
            await self.broadcast_status_only()
            return

        serial_status = self.serial_manager.get_status()
        latest_pkt = self.serial_manager.get_latest_packet() if serial_status.connected else None
        source: DataSourceLiteral = "HARDWARE_SERIAL" if serial_status.connected else "NONE"
        enriched = self._build_current_state(
            packet=latest_pkt,
            data_source=source,
            received_at=serial_status.last_received_at,
        )
        await self._ingest_enriched(enriched, record_history=False)

    async def broadcast_status_only(self) -> None:
        await self.ws_manager.broadcast_json(
            {
                "type": "status",
                "telemetry": self.get_latest_telemetry().model_dump(),
                "serial": self.serial_manager.get_status().model_dump(),
                "simulation": self.get_simulation_status().model_dump(),
            }
        )

    async def _simulation_loop(self) -> None:
        while not self._stop_bg.is_set():
            try:
                if self.simulator.enabled:
                    pkt = self.simulator.next_packet()
                    if pkt is not None:
                        enriched = self._build_current_state(
                            packet=pkt,
                            data_source="SIMULATION",
                            received_at=pkt.timestamp,
                        )
                        await self._ingest_enriched(enriched, record_history=True)
                await asyncio.sleep(self.simulator.interval_sec)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.exception("Simulation loop error: %s", exc)
                await asyncio.sleep(1.0)

    async def _watchdog_loop(self) -> None:
        while not self._stop_bg.is_set():
            try:
                if not self.simulator.enabled:
                    serial_status = self.serial_manager.get_status()
                    if serial_status.connected and serial_status.is_stale and not self._was_stale:
                        self._was_stale = True
                        enriched = self._build_current_state(
                            packet=self.serial_manager.get_latest_packet(),
                            data_source="HARDWARE_SERIAL",
                            received_at=serial_status.last_received_at,
                        )
                        await self._ingest_enriched(enriched, record_history=False)
                await asyncio.sleep(1.0)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.exception("Watchdog loop error: %s", exc)
                await asyncio.sleep(1.0)

    def get_latest_telemetry(self) -> EnrichedTelemetry:
        if self._latest_enriched is not None:
            return self._latest_enriched
        return self._build_current_state(packet=None, data_source="NONE", received_at=None)

    def get_simulation_status(self) -> SimulationStatusResponse:
        return SimulationStatusResponse(
            enabled=self.simulator.enabled,
            scenario=self.simulator.scenario,
            interval_sec=self.simulator.interval_sec,
        )

    async def set_simulation(self, req: SimulationControlRequest) -> SimulationStatusResponse:
        was_enabled = self.simulator.enabled
        self.simulator.configure(enabled=req.enabled, scenario=req.scenario)

        # Clear active fault edge cache on source switch so transitions log cleanly
        if was_enabled != req.enabled:
            self._active_fault_signatures.clear()
            self.telemetry_history.clear()

        if req.enabled:
            pkt = self.simulator.next_packet()
            if pkt is not None:
                enriched = self._build_current_state(
                    packet=pkt,
                    data_source="SIMULATION",
                    received_at=pkt.timestamp,
                )
                await self._ingest_enriched(enriched, record_history=True)
        else:
            serial_status = self.serial_manager.get_status()
            pkt = self.serial_manager.get_latest_packet() if serial_status.connected else None
            source: DataSourceLiteral = "HARDWARE_SERIAL" if serial_status.connected else "NONE"
            enriched = self._build_current_state(
                packet=pkt,
                data_source=source,
                received_at=serial_status.last_received_at,
            )
            await self._ingest_enriched(enriched, record_history=False)

        return self.get_simulation_status()

    async def update_thresholds(self, config: ThresholdConfig) -> ThresholdConfig:
        if config.temp_warning_c >= config.temp_critical_c:
            raise HTTPException(status_code=422, detail="temp_warning_c must be < temp_critical_c")
        if config.vibration_warning_rms >= config.vibration_critical_rms:
            raise HTTPException(
                status_code=422, detail="vibration_warning_rms must be < vibration_critical_rms"
            )
        if config.current_warning_a >= config.current_critical_a:
            raise HTTPException(
                status_code=422, detail="current_warning_a must be < current_critical_a"
            )
        if config.rpm_critical_min >= config.rpm_warning_min:
            raise HTTPException(
                status_code=422, detail="rpm_critical_min must be < rpm_warning_min"
            )

        self.thresholds = self.db.save_thresholds(config)
        self.serial_manager.stale_timeout_sec = self.thresholds.stale_timeout_sec
        await self.broadcast_status_only()
        return self.thresholds


def create_app(
    *,
    db_path: Optional[str] = None,
    port_factory: Optional[Callable[..., object]] = None,
    list_ports_fn: Optional[Callable[[], list]] = None,
    stale_timeout_sec: Optional[float] = None,
) -> FastAPI:
    service = MotorGuardService(
        db_path=db_path,
        port_factory=port_factory,
        list_ports_fn=list_ports_fn,
        stale_timeout_sec=stale_timeout_sec,
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        await service.start()
        try:
            yield
        finally:
            await service.stop()

    app = FastAPI(
        title="MOTORGUARD API",
        description="Real-time ESP32 USB Serial Motor Monitoring & Fault Detection Backend",
        version="1.0.0",
        lifespan=lifespan,
    )
    app.state.service = service

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list() or ["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/api/health")
    async def health() -> Dict[str, object]:
        return {
            "status": "ok",
            "app": "MOTORGUARD",
            "tagline": "Predict Today. Prevent Tomorrow.",
            "ws_clients": service.ws_manager.client_count,
            "simulation_enabled": service.simulator.enabled,
            "serial_connected": service.serial_manager.get_status().connected,
        }

    # --- Serial Endpoints ---
    @app.get("/api/serial/ports", response_model=List[SerialPortInfo])
    async def get_serial_ports() -> List[SerialPortInfo]:
        return service.serial_manager.discover_ports()

    @app.post("/api/serial/connect", response_model=SerialStatusResponse)
    async def connect_serial(req: SerialConnectRequest) -> SerialStatusResponse:
        try:
            status = service.serial_manager.connect(port=req.port, baudrate=req.baudrate)
            await service.broadcast_status_only()
            return status
        except RuntimeError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post("/api/serial/disconnect", response_model=SerialStatusResponse)
    async def disconnect_serial() -> SerialStatusResponse:
        status = service.serial_manager.disconnect()
        await service.broadcast_status_only()
        return status

    @app.get("/api/serial/status", response_model=SerialStatusResponse)
    async def get_serial_status() -> SerialStatusResponse:
        return service.serial_manager.get_status()

    # --- Telemetry Endpoints ---
    @app.get("/api/telemetry/latest", response_model=EnrichedTelemetry)
    async def get_latest_telemetry() -> EnrichedTelemetry:
        return service.get_latest_telemetry()

    @app.get("/api/telemetry/history", response_model=List[EnrichedTelemetry])
    async def get_telemetry_history(
        limit: int = Query(default=120, ge=1, le=240),
    ) -> List[EnrichedTelemetry]:
        items = list(service.telemetry_history)
        return items[-limit:]

    # --- Threshold & Fault Endpoints ---
    @app.get("/api/thresholds", response_model=ThresholdConfig)
    async def get_thresholds() -> ThresholdConfig:
        return service.thresholds

    @app.put("/api/thresholds", response_model=ThresholdConfig)
    async def put_thresholds(config: ThresholdConfig) -> ThresholdConfig:
        return await service.update_thresholds(config)

    # --- Event History & Health Analysis Endpoints ---
    @app.get("/api/events", response_model=List[FaultEventRecord])
    async def get_events(
        limit: int = Query(default=200, ge=1, le=1000),
        severity: Optional[str] = Query(default=None),
        data_source: Optional[str] = Query(default=None),
    ) -> List[FaultEventRecord]:
        return service.db.get_fault_events(limit=limit, severity=severity, data_source=data_source)

    @app.delete("/api/events")
    async def clear_events() -> Dict[str, int]:
        deleted = service.db.clear_fault_events()
        return {"deleted": deleted}

    @app.get("/api/analysis")
    async def get_analysis() -> Dict[str, object]:
        latest = service.get_latest_telemetry()
        return {
            "condition_score": latest.condition_score,
            "score_disclaimer": latest.score_disclaimer,
            "dashboard_status": latest.dashboard_status,
            "data_source": latest.data_source,
            "condition_history": [
                p.model_dump() for p in service.db.get_condition_history(limit=120)
            ],
            "fault_frequency": service.db.get_fault_frequency(),
            "recent_abnormal_readings": [
                item.model_dump() for item in list(service.abnormal_readings)[:25]
            ],
        }

    # --- Simulation Endpoints ---
    @app.get("/api/simulation/status", response_model=SimulationStatusResponse)
    async def get_simulation_status() -> SimulationStatusResponse:
        return service.get_simulation_status()

    @app.post("/api/simulation/control", response_model=SimulationStatusResponse)
    async def control_simulation(req: SimulationControlRequest) -> SimulationStatusResponse:
        return await service.set_simulation(req)

    # --- WebSocket Endpoint ---
    @app.websocket("/ws/telemetry")
    async def websocket_telemetry(websocket: WebSocket) -> None:
        await service.ws_manager.connect(websocket)
        try:
            # Send immediate initial snapshot on connect
            await websocket.send_json(
                {
                    "type": "snapshot",
                    "telemetry": service.get_latest_telemetry().model_dump(),
                    "serial": service.serial_manager.get_status().model_dump(),
                    "simulation": service.get_simulation_status().model_dump(),
                }
            )
            while True:
                # Keep socket alive; respond to optional client ping
                msg = await websocket.receive_text()
                if msg.strip().lower() == "ping":
                    await websocket.send_json({"type": "pong"})
        except WebSocketDisconnect:
            await service.ws_manager.disconnect(websocket)
        except Exception:
            await service.ws_manager.disconnect(websocket)

    # Serve built React frontend at `/` if `frontend/dist` is present (after API & WS routes)
    frontend_dist = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"
    if frontend_dist.is_dir():
        app.mount("/", StaticFiles(directory=str(frontend_dist), html=True), name="frontend")

    return app


app = create_app()
