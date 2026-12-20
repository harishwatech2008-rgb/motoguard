"""Pydantic schemas and shared telemetry contracts for MOTORGUARD."""

from datetime import datetime
from typing import List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator

MotorStatusLiteral = Literal["NORMAL", "WARNING", "CRITICAL"]
DashboardStatusLiteral = Literal["HEALTHY", "WARNING", "CRITICAL", "OFFLINE"]
DataSourceLiteral = Literal["HARDWARE_SERIAL", "SIMULATION", "NONE"]
FaultSeverityLiteral = Literal["INFO", "WARNING", "CRITICAL"]
SimulationScenarioLiteral = Literal["normal", "warning", "critical", "missing_sensor"]


class TelemetryPacket(BaseModel):
    """Exact shared JSON telemetry contract between ESP32 USB Serial, Backend, and Frontend."""

    model_config = ConfigDict(extra="forbid")

    device_id: str = Field(..., min_length=1, max_length=64)
    temperature_c: Optional[float] = Field(default=None)
    vibration_rms: Optional[float] = Field(default=None)
    current_a: Optional[float] = Field(default=None)
    rpm: Optional[float] = Field(default=0)
    motor_status: MotorStatusLiteral = Field(default="NORMAL")
    relay_status: str = Field(default="ON", min_length=1, max_length=32)
    gsm_status: str = Field(default="UNKNOWN", min_length=1, max_length=32)
    timestamp: str = Field(..., min_length=4, max_length=64)

    @field_validator("temperature_c", "vibration_rms", "current_a", "rpm")
    @classmethod
    def check_finite_numbers(cls, v: Optional[float]) -> Optional[float]:
        if v is None:
            return None
        if v != v or v in (float("inf"), float("-inf")):
            raise ValueError("Sensor value must be a finite number or null")
        return round(float(v), 3)

    @field_validator("timestamp")
    @classmethod
    def check_iso_timestamp(cls, v: str) -> str:
        # Validate ISO-8601 compatibility (handles trailing Z)
        normalized = v.replace("Z", "+00:00")
        datetime.fromisoformat(normalized)
        return v


class ThresholdConfig(BaseModel):
    """Configurable threshold-based fault detection rules."""

    temp_warning_c: float = Field(default=65.0, ge=20.0, le=150.0)
    temp_critical_c: float = Field(default=80.0, ge=25.0, le=200.0)
    vibration_warning_rms: float = Field(default=4.5, ge=0.1, le=50.0)
    vibration_critical_rms: float = Field(default=7.5, ge=0.2, le=100.0)
    current_warning_a: float = Field(default=12.0, ge=0.5, le=200.0)
    current_critical_a: float = Field(default=16.0, ge=1.0, le=250.0)
    rpm_nominal: float = Field(default=1500.0, ge=100.0, le=20000.0)
    rpm_warning_min: float = Field(default=1250.0, ge=0.0, le=20000.0)
    rpm_critical_min: float = Field(default=950.0, ge=0.0, le=20000.0)
    stale_timeout_sec: float = Field(default=5.0, ge=1.0, le=60.0)


class FaultDetail(BaseModel):
    """Single evaluated fault condition."""

    code: str
    label: str
    severity: FaultSeverityLiteral
    message: str
    active: bool
    value: Optional[float] = None
    threshold: Optional[float] = None


class EnrichedTelemetry(BaseModel):
    """Telemetry enriched with fault analysis, indicative score, and source labeling."""

    packet: TelemetryPacket
    data_source: DataSourceLiteral
    is_simulated: bool
    dashboard_status: DashboardStatusLiteral
    condition_score: int = Field(ge=0, le=100)
    score_disclaimer: str = (
        "Indicative threshold-based health score (0-100); not a validated ML failure probability."
    )
    active_faults: List[FaultDetail] = Field(default_factory=list)
    fault_matrix: List[FaultDetail] = Field(default_factory=list)
    latest_fault_alert: Optional[FaultDetail] = None
    esp32_connected: bool
    last_received_at: Optional[str] = None
    is_stale: bool = False


class SerialPortInfo(BaseModel):
    """Discovered serial COM port metadata."""

    device: str
    description: str
    hwid: str
    manufacturer: Optional[str] = None
    vid: Optional[int] = None
    pid: Optional[int] = None
    is_likely_esp32: bool = False


class SerialConnectRequest(BaseModel):
    """Request payload to open a USB serial port."""

    port: str = Field(..., min_length=1, max_length=128)
    baudrate: int = Field(default=115200, ge=1200, le=2000000)


class SerialErrorEntry(BaseModel):
    timestamp: str
    message: str
    raw_snippet: Optional[str] = None


class SerialStatusResponse(BaseModel):
    """Current USB serial reader state and diagnostics."""

    connected: bool
    port: Optional[str] = None
    baudrate: int = 115200
    status: Literal["DISCONNECTED", "CONNECTING", "CONNECTED", "ERROR"]
    last_received_at: Optional[str] = None
    valid_json_receiving: bool = False
    valid_packets_count: int = 0
    malformed_packets_count: int = 0
    last_raw_line: Optional[str] = None
    last_error: Optional[str] = None
    recent_errors: List[SerialErrorEntry] = Field(default_factory=list)
    is_stale: bool = False


class SimulationControlRequest(BaseModel):
    """Control payload for switching simulation mode and scenario."""

    enabled: bool
    scenario: SimulationScenarioLiteral = "normal"


class SimulationStatusResponse(BaseModel):
    """Current simulation mode status."""

    enabled: bool
    scenario: SimulationScenarioLiteral
    interval_sec: float = 1.0


class FaultEventRecord(BaseModel):
    """Persisted fault event history row."""

    id: int
    fault_type: str
    fault_code: str
    severity: FaultSeverityLiteral
    message: str
    device_id: str
    timestamp: str
    temperature_c: Optional[float] = None
    vibration_rms: Optional[float] = None
    current_a: Optional[float] = None
    rpm: Optional[float] = None
    relay_status: str
    data_source: DataSourceLiteral
    condition_score: int


class ConditionHistoryPoint(BaseModel):
    """Time-series snapshot for Motor Health Analysis."""

    timestamp: str
    condition_score: int
    dashboard_status: DashboardStatusLiteral
    temperature_c: Optional[float] = None
    vibration_rms: Optional[float] = None
    current_a: Optional[float] = None
    rpm: Optional[float] = None
    data_source: DataSourceLiteral
