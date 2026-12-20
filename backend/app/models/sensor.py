"""Sensor payload, individual sensor health, and fault event models."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
import math
from typing import Any, Dict, Literal, Optional, Union
from pydantic import BaseModel, ConfigDict, Field, field_validator


class SensorHealthState(str, Enum):
    """Supported diagnostic states for individual physical sensors."""

    CONNECTED = "CONNECTED"
    DISCONNECTED = "DISCONNECTED"
    FAULT = "FAULT"
    UNAVAILABLE = "UNAVAILABLE"
    UNKNOWN = "UNKNOWN"
    STALE_DATA = "STALE_DATA"

    @classmethod
    def parse_reported(cls, value: Optional[str]) -> "SensorHealthState":
        if value is None:
            return cls.UNKNOWN
        norm = value.strip().upper().replace(" ", "_")
        allowed = {
            "CONNECTED": cls.CONNECTED,
            "OK": cls.CONNECTED,
            "DISCONNECTED": cls.DISCONNECTED,
            "FAULT": cls.FAULT,
            "ERROR": cls.FAULT,
            "UNAVAILABLE": cls.UNAVAILABLE,
            "UNKNOWN": cls.UNKNOWN,
        }
        if norm not in allowed:
            raise ValueError(
                f"Invalid sensor health state '{value}'. "
                "Expected CONNECTED, DISCONNECTED, FAULT, UNAVAILABLE, or UNKNOWN."
            )
        return allowed[norm]


SensorKey = Literal["temperature", "vibration", "current", "ir"]
FaultCategory = Literal["MOTOR_FAULT", "SENSOR_FAULT", "COMMUNICATION_FAULT"]


class SensorHealthPayload(BaseModel):
    """Optional sensor_health diagnostic map transmitted by the ESP32."""

    model_config = ConfigDict(extra="ignore")

    temperature: Optional[str] = None
    vibration: Optional[str] = None
    current: Optional[str] = None
    ir: Optional[str] = None

    @field_validator("temperature", "vibration", "current", "ir")
    @classmethod
    def validate_state(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        return SensorHealthState.parse_reported(v).value


class SensorPayload(BaseModel):
    """Shared JSON payload transmitted by ESP32 over USB Serial and Wi-Fi HTTP."""

    model_config = ConfigDict(extra="ignore")

    device_id: str = Field(..., min_length=1, max_length=64)
    temperature_c: Optional[float] = None
    vibration_rms: Optional[float] = None
    current_a: Optional[float] = None
    rpm: Optional[Union[int, float]] = 0
    motor_status: str = "NORMAL"
    relay_status: str = "UNKNOWN"
    gsm_status: str = "UNKNOWN"
    timestamp: str
    sensor_health: Optional[SensorHealthPayload] = None

    @field_validator("device_id", "motor_status", "relay_status", "gsm_status")
    @classmethod
    def strip_non_empty(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Field must not be empty")
        return cleaned

    @field_validator("motor_status")
    @classmethod
    def validate_motor_status(cls, v: str) -> str:
        norm = v.strip().upper()
        allowed = {"NORMAL", "OK", "WARNING", "CRITICAL", "FAULT", "IDLE", "OFFLINE"}
        if norm not in allowed:
            raise ValueError(f"Invalid motor_status '{v}'")
        return norm

    @field_validator("relay_status")
    @classmethod
    def validate_relay_status(cls, v: str) -> str:
        norm = v.strip().upper()
        allowed = {"ON", "OFF", "TRIPPED", "UNKNOWN"}
        if norm not in allowed:
            raise ValueError(f"Invalid relay_status '{v}'")
        return norm

    @field_validator("temperature_c", "vibration_rms", "current_a", "rpm")
    @classmethod
    def reject_non_finite(cls, v: Optional[Union[int, float]]) -> Optional[float]:
        if v is None:
            return None
        num = float(v)
        if not math.isfinite(num):
            raise ValueError("Numeric measurement cannot be NaN or Infinity")
        return round(num, 3)

    @field_validator("timestamp")
    @classmethod
    def validate_iso8601_timestamp(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("timestamp must not be empty")
        candidate = cleaned[:-1] + "+00:00" if cleaned.endswith("Z") else cleaned
        try:
            datetime.fromisoformat(candidate)
        except ValueError as exc:
            raise ValueError(f"Invalid ISO-8601 timestamp '{v}'") from exc
        return cleaned


class IndividualSensorDiagnostic(BaseModel):
    """Per-sensor health card state maintained by backend."""

    sensor: SensorKey
    name: str
    status: SensorHealthState
    reported_status: SensorHealthState
    latest_value: Optional[float] = None
    unit: str
    last_measurement_at: Optional[str] = None
    seconds_since_measurement: Optional[float] = None
    is_stale: bool = False
    error_description: Optional[str] = None


class ThresholdConfig(BaseModel):
    """Configurable fault detection thresholds and hysteresis."""

    temp_warning_c: float = Field(default=70.0, ge=20.0, le=200.0)
    temp_critical_c: float = Field(default=85.0, ge=25.0, le=240.0)
    vibration_warning_rms: float = Field(default=4.5, ge=0.1, le=80.0)
    vibration_critical_rms: float = Field(default=7.5, ge=0.2, le=100.0)
    current_warning_a: float = Field(default=12.0, ge=0.5, le=300.0)
    current_critical_a: float = Field(default=18.0, ge=1.0, le=500.0)
    rpm_nominal: float = Field(default=1500.0, ge=100.0, le=20000.0)
    rpm_warning_min: float = Field(default=1250.0, ge=0.0, le=20000.0)
    rpm_critical_min: float = Field(default=950.0, ge=0.0, le=20000.0)
    hysteresis_ratio: float = Field(default=0.05, ge=0.0, le=0.25)
    data_timeout_seconds: float = Field(default=5.0, ge=0.1, le=120.0)


class FaultEvent(BaseModel):
    """Recorded fault or recovery event."""

    id: str
    device_id: str
    event_type: str  # FAULT | FAULT_RECOVERY | SENSOR_DISCONNECTED | SENSOR_RECONNECTED | COMM_FAILURE | DEVICE_OFFLINE | DEVICE_ONLINE
    category: FaultCategory
    fault_type: str
    severity: str  # INFO | WARNING | CRITICAL
    message: str
    communication_source: str
    sensor_snapshot: Dict[str, Any]
    sensor_health_state: Dict[str, str] = Field(default_factory=dict)
    relay_status: str = "UNKNOWN"
    timestamp: str
    recovery_timestamp: Optional[str] = None
    active: bool = True
