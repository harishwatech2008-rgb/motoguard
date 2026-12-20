"""Centralized deterministic fault detection engine with hysteresis, recovery tracking, and SQLite persistence."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set, Tuple
import uuid

from app.database.repositories import EventRepository
from app.models import FaultCategory, FaultEvent, SensorPayload, ThresholdConfig


class FaultDetector:
    """Evaluates motor, sensor, and communication faults with hysteresis and persistent recovery logs."""

    def __init__(self, event_repo: EventRepository, thresholds: ThresholdConfig) -> None:
        self._repo = event_repo
        self.thresholds = thresholds
        # Track currently active motor fault keys to enforce hysteresis and prevent duplicate spam
        # Map: fault_type -> severity ('WARNING' | 'CRITICAL')
        self._active_motor_faults: Dict[str, str] = {}
        self._active_comm_faults: Set[str] = set()

    def _hyst_margin(self, threshold: float) -> float:
        return abs(threshold) * self.thresholds.hysteresis_ratio

    def _eval_high_metric(
        self,
        *,
        fault_key: str,
        value: Optional[float],
        warn_lim: float,
        crit_lim: float,
        unit: str,
        label: str,
    ) -> Optional[Tuple[str, str]]:
        """Evaluate an upper-bounded metric with hysteresis; returns (severity, message) or None."""
        if value is None:
            return None

        prev_sev = self._active_motor_faults.get(fault_key)
        crit_clear = crit_lim - self._hyst_margin(crit_lim)
        warn_clear = warn_lim - self._hyst_margin(warn_lim)

        if value >= crit_lim:
            return ("CRITICAL", f"Critical {label}: {value:.2f} {unit} (limit {crit_lim:.2f} {unit})")
        if prev_sev == "CRITICAL" and value > crit_clear:
            return ("CRITICAL", f"Critical {label} (hysteresis hold): {value:.2f} {unit}")
        if value >= warn_lim:
            return ("WARNING", f"Elevated {label}: {value:.2f} {unit} (warning {warn_lim:.2f} {unit})")
        if prev_sev in {"WARNING", "CRITICAL"} and value > warn_clear:
            return ("WARNING", f"Elevated {label} (hysteresis hold): {value:.2f} {unit}")
        return None

    def _eval_low_rpm(self, rpm: Optional[float], relay_status: str) -> Optional[Tuple[str, str]]:
        """Evaluate abnormal RPM reduction when motor relay is ON."""
        if rpm is None or relay_status.upper() != "ON":
            return None

        prev_sev = self._active_motor_faults.get("ABNORMAL_RPM_REDUCTION")
        crit_min = self.thresholds.rpm_critical_min
        warn_min = self.thresholds.rpm_warning_min
        crit_clear = crit_min + self._hyst_margin(crit_min)
        warn_clear = warn_min + self._hyst_margin(warn_min)

        if rpm <= crit_min:
            return ("CRITICAL", f"Critical RPM drop: {rpm:.0f} RPM while relay ON (min {crit_min:.0f})")
        if prev_sev == "CRITICAL" and rpm < crit_clear:
            return ("CRITICAL", f"Critical RPM drop (hysteresis hold): {rpm:.0f} RPM")
        if rpm <= warn_min:
            return ("WARNING", f"Reduced RPM: {rpm:.0f} RPM while relay ON (warning min {warn_min:.0f})")
        if prev_sev in {"WARNING", "CRITICAL"} and rpm < warn_clear:
            return ("WARNING", f"Reduced RPM (hysteresis hold): {rpm:.0f} RPM")
        return None

    def evaluate_telemetry(
        self,
        *,
        payload: SensorPayload,
        source: str,
        sensor_transitions: List[Dict[str, str]],
        sensor_health_map: Dict[str, str],
    ) -> Dict[str, Any]:
        """Evaluate motor + sensor faults, persist transitions & recoveries, and return summary."""
        now_iso = datetime.now(timezone.utc).isoformat()
        snapshot = payload.model_dump()
        current_motor_faults: Dict[str, str] = {}
        active_list: List[Dict[str, Any]] = []
        new_events: List[Dict[str, Any]] = []

        checks: List[Tuple[str, Optional[Tuple[str, str]]]] = [
            (
                "OVERTEMPERATURE",
                self._eval_high_metric(
                    fault_key="OVERTEMPERATURE",
                    value=payload.temperature_c,
                    warn_lim=self.thresholds.temp_warning_c,
                    crit_lim=self.thresholds.temp_critical_c,
                    unit="°C",
                    label="motor temperature",
                ),
            ),
            (
                "EXCESSIVE_VIBRATION",
                self._eval_high_metric(
                    fault_key="EXCESSIVE_VIBRATION",
                    value=payload.vibration_rms,
                    warn_lim=self.thresholds.vibration_warning_rms,
                    crit_lim=self.thresholds.vibration_critical_rms,
                    unit="RMS",
                    label="vibration",
                ),
            ),
            (
                "OVERCURRENT",
                self._eval_high_metric(
                    fault_key="OVERCURRENT",
                    value=payload.current_a,
                    warn_lim=self.thresholds.current_warning_a,
                    crit_lim=self.thresholds.current_critical_a,
                    unit="A",
                    label="motor current",
                ),
            ),
            (
                "ABNORMAL_RPM_REDUCTION",
                self._eval_low_rpm(payload.rpm, payload.relay_status),
            ),
        ]

        if payload.motor_status.upper() not in {"NORMAL", "OK", "IDLE"}:
            sev = "WARNING" if payload.motor_status.upper() == "WARNING" else "CRITICAL"
            checks.append(
                (
                    "DEVICE_REPORTED_FAULT",
                    (sev, f"ESP32 reported motor_status={payload.motor_status}"),
                )
            )
        else:
            checks.append(("DEVICE_REPORTED_FAULT", None))

        if payload.relay_status.upper() in {"OFF", "TRIPPED"}:
            checks.append(
                (
                    "RELAY_TRIPPED",
                    ("CRITICAL", f"ESP32 protection relay is {payload.relay_status} (autonomous local action)"),
                )
            )
        else:
            checks.append(("RELAY_TRIPPED", None))

        for fault_type, result in checks:
            prev_sev = self._active_motor_faults.get(fault_type)
            if result is not None:
                sev, msg = result
                current_motor_faults[fault_type] = sev
                active_item = {
                    "id": str(uuid.uuid4()),
                    "device_id": payload.device_id,
                    "event_type": "FAULT",
                    "category": "MOTOR_FAULT",
                    "fault_type": fault_type,
                    "severity": sev,
                    "message": msg,
                    "communication_source": source,
                    "sensor_snapshot": snapshot,
                    "sensor_health_state": sensor_health_map,
                    "relay_status": payload.relay_status,
                    "timestamp": now_iso,
                    "active": True,
                }
                active_list.append(active_item)

                # Persist only on onset or severity escalation (prevents event spam)
                if prev_sev != sev:
                    ev = FaultEvent(**active_item)
                    self._repo.insert_event(ev)
                    new_events.append(ev.model_dump())
            elif prev_sev is not None:
                # Hysteresis cleared -> mark prior fault recovered and log recovery event
                self._repo.mark_recovered(fault_type, payload.device_id, now_iso)
                rec = FaultEvent(
                    id=str(uuid.uuid4()),
                    device_id=payload.device_id,
                    event_type="FAULT_RECOVERY",
                    category="MOTOR_FAULT",
                    fault_type=fault_type,
                    severity="INFO",
                    message=f"{fault_type} recovered within safe hysteresis band.",
                    communication_source=source,
                    sensor_snapshot=snapshot,
                    sensor_health_state=sensor_health_map,
                    relay_status=payload.relay_status,
                    timestamp=now_iso,
                    recovery_timestamp=now_iso,
                    active=False,
                )
                self._repo.insert_event(rec)
                new_events.append(rec.model_dump())

        self._active_motor_faults = current_motor_faults

        # Persist individual sensor disconnection / recovery transitions
        for tr in sensor_transitions:
            ev_type = tr["event_type"]
            ft = tr["fault_type"]
            if ev_type == "SENSOR_RECONNECTED":
                self._repo.mark_recovered(ft, payload.device_id, now_iso)
            ev = FaultEvent(
                id=str(uuid.uuid4()),
                device_id=payload.device_id,
                event_type=ev_type,
                category="SENSOR_FAULT",
                fault_type=ft,
                severity=tr["severity"],
                message=tr["message"],
                communication_source=source,
                sensor_snapshot=snapshot,
                sensor_health_state=sensor_health_map,
                relay_status=payload.relay_status,
                timestamp=now_iso,
                recovery_timestamp=now_iso if ev_type == "SENSOR_RECONNECTED" else None,
                active=(ev_type != "SENSOR_RECONNECTED"),
            )
            self._repo.insert_event(ev)
            new_events.append(ev.model_dump())
            if ev.active:
                active_list.append(ev.model_dump())

        overall_severity = "NORMAL"
        if any(item["severity"] == "CRITICAL" for item in active_list):
            overall_severity = "CRITICAL"
        elif active_list:
            overall_severity = "WARNING"

        return {
            "severity": overall_severity,
            "fault_detected": len(active_list) > 0,
            "faults": active_list,
            "new_events": new_events,
        }

    def record_communication_event(
        self,
        *,
        device_id: str,
        fault_type: str,
        event_type: str,
        severity: str,
        message: str,
        source: str,
        category: FaultCategory = "COMMUNICATION_FAULT",
        sensor_health_map: Optional[Dict[str, str]] = None,
        is_recovery: bool = False,
    ) -> Optional[Dict[str, Any]]:
        """Persist communication/offline transitions without duplicating active alerts."""
        now_iso = datetime.now(timezone.utc).isoformat()
        if is_recovery:
            if fault_type not in self._active_comm_faults:
                return None
            self._active_comm_faults.discard(fault_type)
            self._repo.mark_recovered(fault_type, device_id, now_iso)
            ev = FaultEvent(
                id=str(uuid.uuid4()),
                device_id=device_id,
                event_type=event_type,
                category=category,
                fault_type=fault_type,
                severity="INFO",
                message=message,
                communication_source=source,
                sensor_snapshot={},
                sensor_health_state=sensor_health_map or {},
                relay_status="UNKNOWN",
                timestamp=now_iso,
                recovery_timestamp=now_iso,
                active=False,
            )
            self._repo.insert_event(ev)
            return ev.model_dump()

        # Avoid duplicate identical active comm faults
        if fault_type in self._active_comm_faults and event_type in {"DEVICE_OFFLINE", "COMM_FAILURE"}:
            return None
        if event_type in {"DEVICE_OFFLINE", "COMM_FAILURE"}:
            self._active_comm_faults.add(fault_type)

        ev = FaultEvent(
            id=str(uuid.uuid4()),
            device_id=device_id,
            event_type=event_type,
            category=category,
            fault_type=fault_type,
            severity=severity,
            message=message,
            communication_source=source,
            sensor_snapshot={},
            sensor_health_state=sensor_health_map or {},
            relay_status="UNKNOWN",
            timestamp=now_iso,
            active=(severity in {"WARNING", "CRITICAL"}),
        )
        self._repo.insert_event(ev)
        return ev.model_dump()

    def get_faults(self, **kwargs: Any) -> List[Dict[str, Any]]:
        return self._repo.list_events(**kwargs)

    def clear_faults(self) -> int:
        self._active_motor_faults.clear()
        self._active_comm_faults.clear()
        return self._repo.clear_events()
