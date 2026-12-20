"""Threshold-based fault detection and indicative condition scoring engine.

Note: Fault detection uses deterministic configurable thresholds, NOT machine-learning prediction.
The condition score (0-100) is an indicative health index derived from threshold margins
and missing-sensor / communication penalties, not a validated probability of failure.
"""

from typing import List, Optional, Tuple

from .models import (
    DashboardStatusLiteral,
    DataSourceLiteral,
    EnrichedTelemetry,
    FaultDetail,
    TelemetryPacket,
    ThresholdConfig,
)


def evaluate_faults(
    *,
    packet: Optional[TelemetryPacket],
    thresholds: ThresholdConfig,
    esp32_connected: bool,
    serial_error: Optional[str],
    is_stale: bool,
    data_source: DataSourceLiteral,
) -> Tuple[List[FaultDetail], List[FaultDetail], DashboardStatusLiteral, int]:
    """Evaluate all 7 fault categories and compute indicative score (0-100)."""
    fault_matrix: List[FaultDetail] = []
    penalty = 0

    # 1. ESP32 Disconnected (relevant when not in simulation mode)
    disconnected_active = (data_source == "NONE") or (
        data_source == "HARDWARE_SERIAL" and (not esp32_connected or is_stale)
    )
    disconnected_msg = (
        "ESP32 USB serial link is disconnected or timed out."
        if disconnected_active
        else "Communication link active."
    )
    if data_source == "SIMULATION":
        disconnected_active = False
        disconnected_msg = "Simulation feed active (hardware USB link not active)."
    fault_matrix.append(
        FaultDetail(
            code="ESP32_DISCONNECTED",
            label="ESP32 Disconnected",
            severity="CRITICAL" if disconnected_active else "INFO",
            message=disconnected_msg,
            active=disconnected_active,
        )
    )

    # 2. Serial Communication Failure
    comm_fail_active = bool(serial_error) and data_source != "SIMULATION"
    fault_matrix.append(
        FaultDetail(
            code="SERIAL_COMM_FAILURE",
            label="Serial Communication Failure",
            severity="CRITICAL" if comm_fail_active else "INFO",
            message=serial_error if comm_fail_active else "Serial JSON framing nominal.",
            active=comm_fail_active,
        )
    )

    if packet is None:
        # Without telemetry, mark sensor faults inactive/unknown and return OFFLINE
        for code, label in [
            ("OVERTEMPERATURE", "Overtemperature"),
            ("EXCESSIVE_VIBRATION", "Excessive Vibration"),
            ("OVERCURRENT", "Overcurrent"),
            ("ABNORMAL_RPM_REDUCTION", "Abnormal RPM Reduction"),
            ("MISSING_SENSOR_DATA", "Missing Sensor Data"),
        ]:
            fault_matrix.append(
                FaultDetail(
                    code=code,
                    label=label,
                    severity="INFO",
                    message="Awaiting telemetry packet.",
                    active=False,
                )
            )
        active = [f for f in fault_matrix if f.active]
        return active, fault_matrix, "OFFLINE", 0

    # 3. Missing Sensor Data
    missing_fields: List[str] = []
    if packet.temperature_c is None:
        missing_fields.append("temperature_c")
    if packet.vibration_rms is None:
        missing_fields.append("vibration_rms")
    if packet.current_a is None:
        missing_fields.append("current_a")
    if packet.rpm is None:
        missing_fields.append("rpm")

    missing_active = len(missing_fields) > 0
    if missing_active:
        penalty += min(25, 8 * len(missing_fields))
    fault_matrix.append(
        FaultDetail(
            code="MISSING_SENSOR_DATA",
            label="Missing Sensor Data",
            severity="WARNING" if missing_active else "INFO",
            message=(
                f"Null sensor reading(s): {', '.join(missing_fields)}"
                if missing_active
                else "All configured telemetry fields present."
            ),
            active=missing_active,
            value=float(len(missing_fields)) if missing_active else 0.0,
            threshold=0.0,
        )
    )

    # 4. Overtemperature
    temp = packet.temperature_c
    if temp is None:
        fault_matrix.append(
            FaultDetail(
                code="OVERTEMPERATURE",
                label="Overtemperature",
                severity="INFO",
                message="Temperature sensor unavailable (null).",
                active=False,
            )
        )
    elif temp >= thresholds.temp_critical_c:
        penalty += 35
        fault_matrix.append(
            FaultDetail(
                code="OVERTEMPERATURE",
                label="Overtemperature",
                severity="CRITICAL",
                message=f"Temperature {temp:.1f} °C exceeds critical limit ({thresholds.temp_critical_c:.1f} °C).",
                active=True,
                value=temp,
                threshold=thresholds.temp_critical_c,
            )
        )
    elif temp >= thresholds.temp_warning_c:
        penalty += 18
        fault_matrix.append(
            FaultDetail(
                code="OVERTEMPERATURE",
                label="Overtemperature",
                severity="WARNING",
                message=f"Temperature {temp:.1f} °C exceeds warning limit ({thresholds.temp_warning_c:.1f} °C).",
                active=True,
                value=temp,
                threshold=thresholds.temp_warning_c,
            )
        )
    else:
        # Slight gradual margin deduction when approaching warning
        if temp > thresholds.temp_warning_c * 0.85:
            penalty += 4
        fault_matrix.append(
            FaultDetail(
                code="OVERTEMPERATURE",
                label="Overtemperature",
                severity="INFO",
                message=f"Temperature nominal at {temp:.1f} °C.",
                active=False,
                value=temp,
                threshold=thresholds.temp_warning_c,
            )
        )

    # 5. Excessive Vibration
    vib = packet.vibration_rms
    if vib is None:
        fault_matrix.append(
            FaultDetail(
                code="EXCESSIVE_VIBRATION",
                label="Excessive Vibration",
                severity="INFO",
                message="Vibration sensor unavailable (null).",
                active=False,
            )
        )
    elif vib >= thresholds.vibration_critical_rms:
        penalty += 35
        fault_matrix.append(
            FaultDetail(
                code="EXCESSIVE_VIBRATION",
                label="Excessive Vibration",
                severity="CRITICAL",
                message=f"Vibration RMS {vib:.2f} mm/s exceeds critical limit ({thresholds.vibration_critical_rms:.2f}).",
                active=True,
                value=vib,
                threshold=thresholds.vibration_critical_rms,
            )
        )
    elif vib >= thresholds.vibration_warning_rms:
        penalty += 18
        fault_matrix.append(
            FaultDetail(
                code="EXCESSIVE_VIBRATION",
                label="Excessive Vibration",
                severity="WARNING",
                message=f"Vibration RMS {vib:.2f} mm/s exceeds warning limit ({thresholds.vibration_warning_rms:.2f}).",
                active=True,
                value=vib,
                threshold=thresholds.vibration_warning_rms,
            )
        )
    else:
        if vib > thresholds.vibration_warning_rms * 0.8:
            penalty += 4
        fault_matrix.append(
            FaultDetail(
                code="EXCESSIVE_VIBRATION",
                label="Excessive Vibration",
                severity="INFO",
                message=f"Vibration nominal at {vib:.2f} mm/s RMS.",
                active=False,
                value=vib,
                threshold=thresholds.vibration_warning_rms,
            )
        )

    # 6. Overcurrent
    curr = packet.current_a
    if curr is None:
        fault_matrix.append(
            FaultDetail(
                code="OVERCURRENT",
                label="Overcurrent",
                severity="INFO",
                message="Current sensor unavailable (null).",
                active=False,
            )
        )
    elif curr >= thresholds.current_critical_a:
        penalty += 35
        fault_matrix.append(
            FaultDetail(
                code="OVERCURRENT",
                label="Overcurrent",
                severity="CRITICAL",
                message=f"Current {curr:.2f} A exceeds critical limit ({thresholds.current_critical_a:.2f} A).",
                active=True,
                value=curr,
                threshold=thresholds.current_critical_a,
            )
        )
    elif curr >= thresholds.current_warning_a:
        penalty += 18
        fault_matrix.append(
            FaultDetail(
                code="OVERCURRENT",
                label="Overcurrent",
                severity="WARNING",
                message=f"Current {curr:.2f} A exceeds warning limit ({thresholds.current_warning_a:.2f} A).",
                active=True,
                value=curr,
                threshold=thresholds.current_warning_a,
            )
        )
    else:
        if curr > thresholds.current_warning_a * 0.85:
            penalty += 4
        fault_matrix.append(
            FaultDetail(
                code="OVERCURRENT",
                label="Overcurrent",
                severity="INFO",
                message=f"Current draw nominal at {curr:.2f} A.",
                active=False,
                value=curr,
                threshold=thresholds.current_warning_a,
            )
        )

    # 7. Abnormal RPM Reduction (evaluated when relay is ON or motor is expected running)
    rpm = packet.rpm
    relay_on = packet.relay_status.upper() == "ON"
    if rpm is None:
        fault_matrix.append(
            FaultDetail(
                code="ABNORMAL_RPM_REDUCTION",
                label="Abnormal RPM Reduction",
                severity="INFO",
                message="RPM sensor unavailable (null).",
                active=False,
            )
        )
    elif relay_on and rpm <= thresholds.rpm_critical_min:
        penalty += 30
        fault_matrix.append(
            FaultDetail(
                code="ABNORMAL_RPM_REDUCTION",
                label="Abnormal RPM Reduction",
                severity="CRITICAL",
                message=f"RPM dropped to {rpm:.0f} while relay ON (critical min {thresholds.rpm_critical_min:.0f}).",
                active=True,
                value=rpm,
                threshold=thresholds.rpm_critical_min,
            )
        )
    elif relay_on and rpm <= thresholds.rpm_warning_min:
        penalty += 15
        fault_matrix.append(
            FaultDetail(
                code="ABNORMAL_RPM_REDUCTION",
                label="Abnormal RPM Reduction",
                severity="WARNING",
                message=f"RPM reduced to {rpm:.0f} while relay ON (warning min {thresholds.rpm_warning_min:.0f}).",
                active=True,
                value=rpm,
                threshold=thresholds.rpm_warning_min,
            )
        )
    else:
        fault_matrix.append(
            FaultDetail(
                code="ABNORMAL_RPM_REDUCTION",
                label="Abnormal RPM Reduction",
                severity="INFO",
                message=(
                    f"RPM nominal at {rpm:.0f}."
                    if relay_on
                    else f"Relay {packet.relay_status}; RPM at {rpm:.0f}."
                ),
                active=False,
                value=rpm,
                threshold=thresholds.rpm_warning_min,
            )
        )

    active_faults = [f for f in fault_matrix if f.active]

    # Factor in ESP32's own motor_status flag if it reports WARNING or CRITICAL
    if packet.motor_status == "CRITICAL":
        penalty = max(penalty, 45)
    elif packet.motor_status == "WARNING":
        penalty = max(penalty, 20)

    if disconnected_active or comm_fail_active:
        penalty = max(penalty, 60)

    score = max(0, min(100, 100 - penalty))

    # Determine dashboard status
    if data_source == "NONE" or (data_source == "HARDWARE_SERIAL" and (not esp32_connected or is_stale)):
        status: DashboardStatusLiteral = "OFFLINE"
    elif (
        packet.motor_status == "CRITICAL"
        or any(f.severity == "CRITICAL" for f in active_faults)
    ):
        status = "CRITICAL"
    elif (
        packet.motor_status == "WARNING"
        or any(f.severity == "WARNING" for f in active_faults)
    ):
        status = "WARNING"
    else:
        status = "HEALTHY"

    return active_faults, fault_matrix, status, score


def build_enriched_telemetry(
    *,
    packet: Optional[TelemetryPacket],
    thresholds: ThresholdConfig,
    esp32_connected: bool,
    serial_error: Optional[str],
    is_stale: bool,
    data_source: DataSourceLiteral,
    last_received_at: Optional[str],
    fallback_timestamp: str,
) -> EnrichedTelemetry:
    """Create the enriched WebSocket/REST telemetry payload."""
    active_faults, fault_matrix, status, score = evaluate_faults(
        packet=packet,
        thresholds=thresholds,
        esp32_connected=esp32_connected,
        serial_error=serial_error,
        is_stale=is_stale,
        data_source=data_source,
    )

    safe_packet = packet or TelemetryPacket(
        device_id="MOTOR_001",
        temperature_c=None,
        vibration_rms=None,
        current_a=None,
        rpm=0,
        motor_status="NORMAL",
        relay_status="UNKNOWN",
        gsm_status="UNKNOWN",
        timestamp=fallback_timestamp,
    )

    latest_alert = None
    if active_faults:
        # Prioritize CRITICAL faults over WARNING
        sorted_faults = sorted(
            active_faults,
            key=lambda f: 0 if f.severity == "CRITICAL" else 1,
        )
        latest_alert = sorted_faults[0]

    return EnrichedTelemetry(
        packet=safe_packet,
        data_source=data_source,
        is_simulated=(data_source == "SIMULATION"),
        dashboard_status=status,
        condition_score=score,
        active_faults=active_faults,
        fault_matrix=fault_matrix,
        latest_fault_alert=latest_alert,
        esp32_connected=esp32_connected if data_source != "SIMULATION" else False,
        last_received_at=last_received_at,
        is_stale=is_stale,
    )
