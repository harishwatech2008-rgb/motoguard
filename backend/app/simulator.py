"""Separate simulation generator for testing without physical ESP32 hardware.

Simulated readings are strictly tagged and never mixed silently with real USB hardware data.
"""

from datetime import datetime, timezone
import math
import random
from typing import Optional

from .models import SimulationScenarioLiteral, TelemetryPacket


class MotorSimulator:
    """Generates realistic, deterministic-plus-noise telemetry for testing."""

    def __init__(self) -> None:
        self.enabled: bool = False
        self.scenario: SimulationScenarioLiteral = "normal"
        self.interval_sec: float = 1.0
        self._step: int = 0
        self._rng = random.Random(42)

    def configure(self, enabled: bool, scenario: SimulationScenarioLiteral) -> None:
        self.enabled = enabled
        self.scenario = scenario

    def next_packet(self) -> Optional[TelemetryPacket]:
        if not self.enabled:
            return None

        self._step += 1
        t = self._step * 0.35
        now_iso = datetime.now(timezone.utc).isoformat()

        if self.scenario == "normal":
            temp = 46.5 + 2.2 * math.sin(t) + self._rng.uniform(-0.4, 0.4)
            vib = 1.85 + 0.35 * math.cos(t * 1.4) + self._rng.uniform(-0.1, 0.1)
            curr = 7.4 + 0.55 * math.sin(t * 0.8) + self._rng.uniform(-0.15, 0.15)
            rpm = 1485 + 12 * math.sin(t * 0.5) + self._rng.uniform(-5, 5)
            return TelemetryPacket(
                device_id="MOTOR_001",
                temperature_c=round(temp, 2),
                vibration_rms=round(max(0.2, vib), 2),
                current_a=round(max(0.5, curr), 2),
                rpm=round(max(0.0, rpm)),
                motor_status="NORMAL",
                relay_status="ON",
                gsm_status="READY",
                timestamp=now_iso,
            )

        if self.scenario == "warning":
            temp = 68.5 + 2.5 * math.sin(t) + self._rng.uniform(-0.5, 0.5)
            vib = 5.1 + 0.45 * math.sin(t * 1.6) + self._rng.uniform(-0.15, 0.15)
            curr = 13.1 + 0.6 * math.cos(t) + self._rng.uniform(-0.2, 0.2)
            rpm = 1210 + 20 * math.sin(t) + self._rng.uniform(-10, 10)
            return TelemetryPacket(
                device_id="MOTOR_001",
                temperature_c=round(temp, 2),
                vibration_rms=round(vib, 2),
                current_a=round(curr, 2),
                rpm=round(max(0.0, rpm)),
                motor_status="WARNING",
                relay_status="ON",
                gsm_status="READY",
                timestamp=now_iso,
            )

        if self.scenario == "critical":
            temp = 86.0 + 3.0 * math.sin(t) + self._rng.uniform(-0.6, 0.8)
            vib = 8.4 + 0.8 * math.sin(t * 2.0) + self._rng.uniform(-0.2, 0.3)
            curr = 17.8 + 0.9 * math.cos(t * 1.2) + self._rng.uniform(-0.2, 0.3)
            rpm = 820 + 35 * math.sin(t) + self._rng.uniform(-15, 15)
            return TelemetryPacket(
                device_id="MOTOR_001",
                temperature_c=round(temp, 2),
                vibration_rms=round(vib, 2),
                current_a=round(curr, 2),
                rpm=round(max(0.0, rpm)),
                motor_status="CRITICAL",
                relay_status="OFF",  # Simulated local ESP32 relay trip
                gsm_status="ALERT_SENT",
                timestamp=now_iso,
            )

        # scenario == "missing_sensor"
        temp = 51.0 + 1.5 * math.sin(t) + self._rng.uniform(-0.3, 0.3)
        return TelemetryPacket(
            device_id="MOTOR_001",
            temperature_c=round(temp, 2),
            vibration_rms=None,
            current_a=None,
            rpm=1460,
            motor_status="WARNING",
            relay_status="ON",
            gsm_status="UNKNOWN",
            timestamp=now_iso,
        )
