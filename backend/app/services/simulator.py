"""Isolated Simulation Mode generator for hardware-free dashboard testing."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import math
import random
from typing import Any, Dict, Optional

from app.models import CommunicationSource, SimulationScenario


class TelemetrySimulator:
    """Generates scenario-driven telemetry ONLY when SIMULATION mode is explicitly active."""

    def __init__(self, communication_manager: Any) -> None:
        self._cm = communication_manager
        self._task: Optional[asyncio.Task[None]] = None
        self._running = False
        self._device_id = "MOTOR_SIM_001"
        self._interval_sec = 1.0
        self._scenario: SimulationScenario = "normal"
        self._inject_faults = False
        self._tick = 0
        self._rng = random.Random(101)

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def scenario(self) -> SimulationScenario:
        return self._scenario

    def status(self) -> Dict[str, Any]:
        return {
            "running": self._running,
            "device_id": self._device_id,
            "interval_sec": self._interval_sec,
            "scenario": self._scenario,
            "inject_faults": self._inject_faults,
            "ticks": self._tick,
        }

    async def start(
        self,
        device_id: str = "MOTOR_SIM_001",
        interval_sec: float = 1.0,
        scenario: SimulationScenario = "normal",
        inject_faults: bool = False,
    ) -> Dict[str, Any]:
        await self.stop(clear_mode=False)
        self._device_id = device_id
        self._interval_sec = interval_sec
        self._scenario = "critical" if (inject_faults and scenario == "normal") else scenario
        self._inject_faults = inject_faults
        self._tick = 0
        self._running = True
        self._cm.set_simulation_running(True, self._scenario)
        self._task = asyncio.create_task(self._run_loop(), name="motorguard-simulator")
        return self.status()

    async def stop(self, clear_mode: bool = True) -> Dict[str, Any]:
        self._running = False
        if self._task is not None and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._task = None
        if clear_mode:
            self._cm.set_simulation_running(False, self._scenario)
        return self.status()

    def build_sample(self) -> Optional[Dict[str, Any]]:
        self._tick += 1
        t = self._tick * 0.35
        now_iso = datetime.now(timezone.utc).isoformat()
        scenario = self._scenario

        if scenario == "device_offline":
            # Stop emitting so backend offline watchdog transitions device OFFLINE
            return None

        if scenario == "comm_error":
            self._cm.record_error(
                "SIMULATION",
                "SIM_COMM_ERROR",
                "Simulated communication framing timeout / checksum failure.",
            )
            return None

        if scenario == "warning":
            return {
                "device_id": self._device_id,
                "temperature_c": round(73.5 + 2.0 * math.sin(t) + self._rng.uniform(-0.4, 0.4), 2),
                "vibration_rms": round(5.2 + 0.35 * math.cos(t) + self._rng.uniform(-0.1, 0.1), 2),
                "current_a": round(13.4 + 0.5 * math.sin(t) + self._rng.uniform(-0.15, 0.15), 2),
                "rpm": round(1210 + 18 * math.sin(t)),
                "motor_status": "WARNING",
                "relay_status": "ON",
                "gsm_status": "READY",
                "sensor_health": {
                    "temperature": "CONNECTED",
                    "vibration": "CONNECTED",
                    "current": "CONNECTED",
                    "ir": "CONNECTED",
                },
                "timestamp": now_iso,
            }

        if scenario == "critical":
            fault_active = (not self._inject_faults) or (self._tick % 5 == 0)
            if fault_active:
                return {
                    "device_id": self._device_id,
                    "temperature_c": round(89.5 + 2.5 * math.sin(t), 2),
                    "vibration_rms": round(8.6 + 0.5 * math.cos(t), 2),
                    "current_a": round(19.4 + 0.6 * math.sin(t), 2),
                    "rpm": 0,
                    "motor_status": "CRITICAL",
                    "relay_status": "OFF",
                    "gsm_status": "ALERT_SENT",
                    "sensor_health": {
                        "temperature": "CONNECTED",
                        "vibration": "CONNECTED",
                        "current": "CONNECTED",
                        "ir": "CONNECTED",
                    },
                    "timestamp": now_iso,
                }

        if scenario == "sensor_disconnect":
            return {
                "device_id": self._device_id,
                "temperature_c": round(48.0 + 1.4 * math.sin(t), 2),
                "vibration_rms": None,
                "current_a": round(6.9 + 0.3 * math.cos(t), 2),
                "rpm": round(1475 + 10 * math.sin(t)),
                "motor_status": "NORMAL",
                "relay_status": "ON",
                "gsm_status": "READY",
                "sensor_health": {
                    "temperature": "CONNECTED",
                    "vibration": "DISCONNECTED",
                    "current": "CONNECTED",
                    "ir": "CONNECTED",
                },
                "timestamp": now_iso,
            }

        # Default normal scenario
        return {
            "device_id": self._device_id,
            "temperature_c": round(46.0 + 1.8 * math.sin(t) + self._rng.uniform(-0.3, 0.3), 2),
            "vibration_rms": round(1.8 + 0.25 * math.cos(t) + self._rng.uniform(-0.08, 0.08), 2),
            "current_a": round(7.2 + 0.4 * math.sin(t) + self._rng.uniform(-0.1, 0.1), 2),
            "rpm": round(1480 + 10 * math.sin(t)),
            "motor_status": "NORMAL",
            "relay_status": "ON",
            "gsm_status": "READY",
            "sensor_health": {
                "temperature": "CONNECTED",
                "vibration": "CONNECTED",
                "current": "CONNECTED",
                "ir": "CONNECTED",
            },
            "timestamp": now_iso,
        }

    async def _run_loop(self) -> None:
        while self._running:
            sample = self.build_sample()
            if sample is not None:
                self._cm.ingest_telemetry(sample, CommunicationSource.SIMULATION)
            await asyncio.sleep(self._interval_sec)
