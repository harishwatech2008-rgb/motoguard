"""Communication mode, USB serial, Wi-Fi config, and simulation request/response models."""

from __future__ import annotations

from enum import Enum
from typing import Dict, List, Literal, Optional
from pydantic import BaseModel, Field


class CommunicationMode(str, Enum):
    """Active communication mode selected by the user."""

    USB_SERIAL = "USB_SERIAL"
    WIFI = "WIFI"
    SIMULATION = "SIMULATION"
    DISCONNECTED = "DISCONNECTED"

    @classmethod
    def parse(cls, value: str) -> "CommunicationMode":
        normalized = value.strip().upper().replace(" ", "_").replace("-", "_")
        aliases = {
            "USB": cls.USB_SERIAL,
            "USB_SERIAL": cls.USB_SERIAL,
            "SERIAL": cls.USB_SERIAL,
            "WIFI": cls.WIFI,
            "WI_FI": cls.WIFI,
            "SIMULATION": cls.SIMULATION,
            "SIM": cls.SIMULATION,
            "DISCONNECTED": cls.DISCONNECTED,
            "NONE": cls.DISCONNECTED,
            "OFF": cls.DISCONNECTED,
        }
        if normalized not in aliases:
            raise ValueError(
                f"Invalid communication mode '{value}'. "
                "Expected one of: USB_SERIAL, WIFI, SIMULATION, DISCONNECTED."
            )
        return aliases[normalized]


class CommunicationSource(str, Enum):
    """Origin of a telemetry reading."""

    USB_SERIAL = "USB_SERIAL"
    WIFI = "WIFI"
    SIMULATION = "SIMULATION"
    NONE = "NONE"


ConnectionState = Literal[
    "NO_DEVICE_CONNECTED",
    "WAITING_FOR_DATA",
    "LIVE_USB_HARDWARE",
    "LIVE_WI_FI_HARDWARE",
    "SIMULATION",
    "OFFLINE",
    "ERROR",
]

SimulationScenario = Literal[
    "normal",
    "warning",
    "critical",
    "sensor_disconnect",
    "device_offline",
    "comm_error",
]


class ModeSelectRequest(BaseModel):
    mode: str
    port: Optional[str] = None
    baud_rate: Optional[int] = Field(default=None, ge=1200, le=4000000)


class UsbConnectRequest(BaseModel):
    port: str = Field(..., min_length=1)
    baud_rate: int = Field(default=115200, ge=1200, le=4000000)
    auto_reconnect: bool = True


class SerialConnectRequest(BaseModel):
    """Section 21 compatible connect request (optional port triggers auto-detect)."""

    port: Optional[str] = None
    baud_rate: int = Field(default=115200, ge=1200, le=4000000)
    auto_reconnect: bool = True


class SimulationStartRequest(BaseModel):
    device_id: str = "MOTOR_SIM_001"
    interval_sec: float = Field(default=1.0, ge=0.1, le=60.0)
    scenario: SimulationScenario = "normal"
    inject_faults: bool = False


class SerialPortInfo(BaseModel):
    device: str
    description: str
    hwid: str
    manufacturer: Optional[str] = None
    vid: Optional[int] = None
    pid: Optional[int] = None
    vid_pid: Optional[str] = None
    serial_number: Optional[str] = None
    is_esp32_candidate: bool = False
    match_reason: Optional[str] = None


class ConnectionErrorEntry(BaseModel):
    timestamp: str
    source: str
    code: str = "GENERAL_ERROR"
    message: str


class ConnectionStatusResponse(BaseModel):
    active_mode: CommunicationMode
    connection_state: ConnectionState
    data_source_label: str

    usb_status: str
    usb_port: Optional[str] = None
    usb_baud_rate: int = 115200
    usb_auto_reconnect: bool = True
    usb_valid_json: bool = False
    usb_last_message: Optional[str] = None
    usb_diagnosis: Optional[str] = None

    wifi_status: str
    wifi_last_client_ip: Optional[str] = None
    wifi_auth_enabled: bool = True
    wifi_token_configured: bool = True
    wifi_accepted_count: int = 0
    wifi_rejected_count: int = 0
    wifi_auth_failures: int = 0

    device_id: str
    configured_device_id: str
    communication_source: CommunicationSource = CommunicationSource.NONE
    is_device_online: bool = False
    last_data_received: Optional[str] = None
    last_valid_timestamp: Optional[str] = None
    seconds_since_last_data: Optional[float] = None
    received_message_count: int = 0
    rejected_message_count: int = 0
    duplicates_suppressed: int = 0

    backend_ip: str
    backend_port: int
    wifi_ingest_url: str
    available_ports: List[SerialPortInfo] = Field(default_factory=list)
    connection_errors: List[ConnectionErrorEntry] = Field(default_factory=list)
    simulation_running: bool = False
    simulation_scenario: SimulationScenario = "normal"
    sensor_health: Dict[str, str] = Field(default_factory=dict)


class DeviceConfigResponse(BaseModel):
    device_id: str
    serial_baud_rate: int
    data_timeout_seconds: float
    wifi_auth_enabled: bool
    wifi_token_configured: bool
    wifi_token_preview: str
    laptop_ip: str
    backend_port: int
    wifi_ingest_url: str
    temp_warning_c: float
    temp_critical_c: float
    vibration_warning_rms: float
    vibration_critical_rms: float
    current_warning_a: float
    current_critical_a: float
    rpm_nominal: float
    rpm_warning_min: float
    rpm_critical_min: float
    hysteresis_ratio: float


class DeviceConfigUpdate(BaseModel):
    device_id: Optional[str] = Field(default=None, min_length=1, max_length=64)
    serial_baud_rate: Optional[int] = Field(default=None, ge=1200, le=4000000)
    data_timeout_seconds: Optional[float] = Field(default=None, ge=0.1, le=120.0)
    wifi_auth_enabled: Optional[bool] = None
    temp_warning_c: Optional[float] = Field(default=None, ge=20.0, le=200.0)
    temp_critical_c: Optional[float] = Field(default=None, ge=25.0, le=240.0)
    vibration_warning_rms: Optional[float] = Field(default=None, ge=0.1, le=80.0)
    vibration_critical_rms: Optional[float] = Field(default=None, ge=0.2, le=100.0)
    current_warning_a: Optional[float] = Field(default=None, ge=0.5, le=300.0)
    current_critical_a: Optional[float] = Field(default=None, ge=1.0, le=500.0)
    rpm_nominal: Optional[float] = Field(default=None, ge=100.0, le=20000.0)
    rpm_warning_min: Optional[float] = Field(default=None, ge=0.0, le=20000.0)
    rpm_critical_min: Optional[float] = Field(default=None, ge=0.0, le=20000.0)
    hysteresis_ratio: Optional[float] = Field(default=None, ge=0.0, le=0.25)


class TokenRegenerateResponse(BaseModel):
    token: str
    token_preview: str
    message: str
