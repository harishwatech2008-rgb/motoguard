"""Individual sensor health tracking and disconnection/recovery detection."""

from __future__ import annotations

from datetime import datetime, timezone
import time
from typing import Dict, List, Optional, Tuple

from app.models import (
    IndividualSensorDiagnostic,
    SensorHealthState,
    SensorKey,
    SensorPayload,
)

SENSOR_META: Dict[SensorKey, Tuple[str, str]] = {
    "temperature": ("Temperature Sensor", "°C"),
    "vibration": ("Vibration Sensor", "mm/s"),
    "current": ("Current Sensor", "A"),
    "ir": ("IR Speed Sensor", "RPM"),
}


class SensorHealthTracker:
    """Tracks per-sensor ESP32 diagnostics, measurement freshness, and disconnection/recovery transitions."""

    def __init__(self, stale_timeout_seconds: float = 5.0) -> None:
        self.stale_timeout_seconds = stale_timeout_seconds
        self._reported: Dict[SensorKey, SensorHealthState] = {
            k: SensorHealthState.UNKNOWN for k in SENSOR_META
        }
        self._effective: Dict[SensorKey, SensorHealthState] = {
            k: SensorHealthState.UNKNOWN for k in SENSOR_META
        }
        self._latest_values: Dict[SensorKey, Optional[float]] = {k: None for k in SENSOR_META}
        self._last_measurement_iso: Dict[SensorKey, Optional[str]] = {k: None for k in SENSOR_META}
        self._last_measurement_mono: Dict[SensorKey, Optional[float]] = {k: None for k in SENSOR_META}
        self._errors: Dict[SensorKey, Optional[str]] = {k: "Awaiting telemetry." for k in SENSOR_META}

    def reset_for_offline(self, reason: str = "Device offline / no live telemetry.") -> None:
        for k in SENSOR_META:
            self._reported[k] = SensorHealthState.UNKNOWN
            self._effective[k] = SensorHealthState.UNKNOWN
            self._errors[k] = reason

    def update_from_payload(
        self,
        payload: SensorPayload,
        received_iso: str,
        now_mono: Optional[float] = None,
    ) -> Tuple[List[Dict[str, str]], Dict[str, str]]:
        """Update per-sensor statuses and return (transition_events, effective_status_map)."""
        mono = now_mono if now_mono is not None else time.monotonic()
        transitions: List[Dict[str, str]] = []

        value_map: Dict[SensorKey, Optional[float]] = {
            "temperature": payload.temperature_c,
            "vibration": payload.vibration_rms,
            "current": payload.current_a,
            "ir": float(payload.rpm) if payload.rpm is not None else None,
        }

        sh = payload.sensor_health
        reported_map: Dict[SensorKey, SensorHealthState] = {
            "temperature": SensorHealthState.parse_reported(sh.temperature if sh else None),
            "vibration": SensorHealthState.parse_reported(sh.vibration if sh else None),
            "current": SensorHealthState.parse_reported(sh.current if sh else None),
            "ir": SensorHealthState.parse_reported(sh.ir if sh else None),
        }

        for key, (name, _unit) in SENSOR_META.items():
            prev_effective = self._effective[key]
            rep_state = reported_map[key]
            val = value_map[key]

            self._reported[key] = rep_state

            # Never falsely mark a sensor as CONNECTED if ESP32 omitted sensor_health
            if rep_state == SensorHealthState.DISCONNECTED:
                eff = SensorHealthState.DISCONNECTED
                self._latest_values[key] = None
                self._errors[key] = f"{name} reported DISCONNECTED by ESP32."
            elif rep_state == SensorHealthState.FAULT:
                eff = SensorHealthState.FAULT
                self._latest_values[key] = None
                self._errors[key] = f"{name} reported FAULT by ESP32."
            elif rep_state == SensorHealthState.UNAVAILABLE:
                eff = SensorHealthState.UNAVAILABLE
                self._latest_values[key] = None
                self._errors[key] = f"{name} reported UNAVAILABLE by ESP32."
            elif rep_state == SensorHealthState.CONNECTED:
                if val is None:
                    # ESP32 says connected, yet measurement is null -> signal unavailable
                    eff = SensorHealthState.UNAVAILABLE
                    self._latest_values[key] = None
                    self._errors[key] = f"{name} reported CONNECTED but reading is null."
                else:
                    eff = SensorHealthState.CONNECTED
                    self._latest_values[key] = val
                    self._last_measurement_iso[key] = received_iso
                    self._last_measurement_mono[key] = mono
                    self._errors[key] = None
            else:
                # sensor_health omitted or UNKNOWN -> MUST stay UNKNOWN (never assumed CONNECTED)
                eff = SensorHealthState.UNKNOWN
                if val is not None:
                    self._latest_values[key] = val
                    self._last_measurement_iso[key] = received_iso
                    self._last_measurement_mono[key] = mono
                    self._errors[key] = "ESP32 did not provide sensor_health diagnostic."
                else:
                    self._latest_values[key] = None
                    self._errors[key] = "Sensor status UNKNOWN and reading unavailable."

            self._effective[key] = eff

            # Detect meaningful transitions for Event History
            if eff == SensorHealthState.DISCONNECTED and prev_effective != SensorHealthState.DISCONNECTED:
                transitions.append(
                    {
                        "event_type": "SENSOR_DISCONNECTED",
                        "fault_type": f"{key.upper()}_SENSOR_DISCONNECTED",
                        "severity": "WARNING",
                        "sensor": key,
                        "message": f"{name} disconnected (confirmed by ESP32 diagnostics).",
                    }
                )
            elif eff == SensorHealthState.FAULT and prev_effective != SensorHealthState.FAULT:
                transitions.append(
                    {
                        "event_type": "FAULT",
                        "fault_type": f"{key.upper()}_SENSOR_FAULT",
                        "severity": "CRITICAL",
                        "sensor": key,
                        "message": f"{name} reported internal sensor FAULT.",
                    }
                )
            elif (
                eff == SensorHealthState.CONNECTED
                and prev_effective in {SensorHealthState.DISCONNECTED, SensorHealthState.FAULT, SensorHealthState.STALE_DATA}
            ):
                transitions.append(
                    {
                        "event_type": "SENSOR_RECONNECTED",
                        "fault_type": f"{key.upper()}_SENSOR_DISCONNECTED",
                        "severity": "INFO",
                        "sensor": key,
                        "message": f"{name} recovered and resumed valid readings.",
                    }
                )

        return transitions, {k: self._effective[k].value for k in SENSOR_META}

    def check_staleness(self, now_mono: Optional[float] = None) -> Dict[str, str]:
        """Mark individual sensors STALE_DATA if measurements stopped arriving within timeout."""
        mono = now_mono if now_mono is not None else time.monotonic()
        for key, (name, _) in SENSOR_META.items():
            last_m = self._last_measurement_mono[key]
            if last_m is None:
                continue
            if (mono - last_m) > self.stale_timeout_seconds:
                if self._effective[key] in {SensorHealthState.CONNECTED, SensorHealthState.UNKNOWN}:
                    self._effective[key] = SensorHealthState.STALE_DATA
                    self._errors[key] = (
                        f"Stale signal: no new {name.lower()} reading for >{self.stale_timeout_seconds:.1f}s."
                    )
        return {k: self._effective[k].value for k in SENSOR_META}

    def get_diagnostics(self, now_mono: Optional[float] = None) -> List[IndividualSensorDiagnostic]:
        mono = now_mono if now_mono is not None else time.monotonic()
        items: List[IndividualSensorDiagnostic] = []
        for key, (name, unit) in SENSOR_META.items():
            last_m = self._last_measurement_mono[key]
            secs = round(mono - last_m, 2) if last_m is not None else None
            eff = self._effective[key]
            is_stale = eff == SensorHealthState.STALE_DATA or (
                secs is not None and secs > self.stale_timeout_seconds
            )
            val = None if eff in {SensorHealthState.DISCONNECTED, SensorHealthState.FAULT, SensorHealthState.UNAVAILABLE} else self._latest_values[key]
            items.append(
                IndividualSensorDiagnostic(
                    sensor=key,
                    name=name,
                    status=eff,
                    reported_status=self._reported[key],
                    latest_value=val,
                    unit=unit,
                    last_measurement_at=self._last_measurement_iso[key],
                    seconds_since_measurement=secs,
                    is_stale=is_stale,
                    error_description=self._errors[key],
                )
            )
        return items

    def get_status_map(self) -> Dict[str, str]:
        return {k: self._effective[k].value for k in SENSOR_META}

    def assessment_status(self, device_online: bool) -> str:
        """Return FULL, LIMITED, or INSUFFICIENT_DATA."""
        if not device_online:
            return "INSUFFICIENT_DATA"
        states = list(self._effective.values())
        has_any_val = any(v is not None for v in self._latest_values.values())
        if not has_any_val:
            return "INSUFFICIENT_DATA"
        if any(
            s in {SensorHealthState.DISCONNECTED, SensorHealthState.FAULT, SensorHealthState.UNAVAILABLE, SensorHealthState.STALE_DATA}
            for s in states
        ):
            return "LIMITED"
        # Also limited if core motor sensors have no readings
        if any(self._latest_values[k] is None for k in ("temperature", "vibration", "current")):
            return "LIMITED"
        return "FULL"
