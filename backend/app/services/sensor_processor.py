"""Shared validation, deduplication, timestamp freshness, and health assessment processor."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import time
from typing import Any, Dict, Optional, Tuple

from app.config import Settings
from app.database.repositories import TelemetryRepository
from app.models import CommunicationSource, SensorPayload, ThresholdConfig
from app.services.fault_detector import FaultDetector
from app.services.sensor_health import SensorHealthTracker


class SensorProcessor:
    """Single unified sensor validation & enrichment pipeline for USB Serial, Wi-Fi, and Simulation."""

    def __init__(
        self,
        *,
        cfg: Settings,
        thresholds: ThresholdConfig,
        sensor_health: SensorHealthTracker,
        fault_detector: FaultDetector,
        telemetry_repo: TelemetryRepository,
    ) -> None:
        self._cfg = cfg
        self.thresholds = thresholds
        self._sensor_health = sensor_health
        self._fault_detector = fault_detector
        self._telemetry_repo = telemetry_repo
        self._recent_packets: Dict[Tuple[str, str, str], float] = {}
        self.duplicates_suppressed: int = 0

    def validate_payload(self, raw_data: Dict[str, Any], enforce_device_id: bool = True) -> SensorPayload:
        payload = SensorPayload.model_validate(raw_data)

        # Validate device_id when configured (simulation uses MOTOR_SIM_* unless overridden)
        if (
            enforce_device_id
            and self._cfg.DEVICE_ID
            and not payload.device_id.startswith("MOTOR_SIM")
            and payload.device_id != self._cfg.DEVICE_ID
        ):
            raise ValueError(
                f"Unexpected device_id '{payload.device_id}'; expected '{self._cfg.DEVICE_ID}'."
            )

        # Physical sanity bounds check
        if payload.temperature_c is not None and not (
            self._cfg.TEMP_MIN_C <= payload.temperature_c <= self._cfg.TEMP_MAX_C
        ):
            raise ValueError(
                f"temperature_c {payload.temperature_c} outside configured bounds "
                f"[{self._cfg.TEMP_MIN_C}, {self._cfg.TEMP_MAX_C}]"
            )
        if payload.vibration_rms is not None and not (
            self._cfg.VIBRATION_MIN_RMS <= payload.vibration_rms <= self._cfg.VIBRATION_MAX_RMS
        ):
            raise ValueError(
                f"vibration_rms {payload.vibration_rms} outside configured bounds "
                f"[{self._cfg.VIBRATION_MIN_RMS}, {self._cfg.VIBRATION_MAX_RMS}]"
            )
        if payload.current_a is not None and not (
            self._cfg.CURRENT_MIN_A <= payload.current_a <= self._cfg.CURRENT_MAX_A
        ):
            raise ValueError(
                f"current_a {payload.current_a} outside configured bounds "
                f"[{self._cfg.CURRENT_MIN_A}, {self._cfg.CURRENT_MAX_A}]"
            )
        if payload.rpm is not None and not (self._cfg.RPM_MIN <= payload.rpm <= self._cfg.RPM_MAX):
            raise ValueError(
                f"rpm {payload.rpm} outside configured bounds [{self._cfg.RPM_MIN}, {self._cfg.RPM_MAX}]"
            )

        # Timestamp future / stale freshness validation for Wi-Fi / strict timestamps
        ts_str = payload.timestamp[:-1] + "+00:00" if payload.timestamp.endswith("Z") else payload.timestamp
        parsed_ts = datetime.fromisoformat(ts_str)
        if parsed_ts.tzinfo is None:
            parsed_ts = parsed_ts.replace(tzinfo=timezone.utc)
        now_utc = datetime.now(timezone.utc)
        delta = (now_utc - parsed_ts).total_seconds()
        if delta < -self._cfg.TIMESTAMP_MAX_FUTURE_SECONDS:
            raise ValueError(f"Timestamp is too far in the future ({-delta:.1f}s ahead)")
        if delta > self._cfg.TIMESTAMP_MAX_AGE_SECONDS:
            raise ValueError(f"Timestamp is stale ({delta:.1f}s old; max {self._cfg.TIMESTAMP_MAX_AGE_SECONDS}s)")

        return payload

    def is_duplicate(self, payload: SensorPayload) -> bool:
        now_mono = time.monotonic()
        cutoff = now_mono - self._cfg.DEDUP_WINDOW_SECONDS
        expired = [k for k, ts in self._recent_packets.items() if ts < cutoff]
        for k in expired:
            del self._recent_packets[k]

        canonical = json.dumps(payload.model_dump(), sort_keys=True)
        digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]
        key = (payload.device_id, payload.timestamp, digest)
        if key in self._recent_packets:
            self.duplicates_suppressed += 1
            return True
        self._recent_packets[key] = now_mono
        return False

    def compute_indicative_health_score(
        self,
        *,
        payload: SensorPayload,
        fault_eval: Dict[str, Any],
        sensor_health_map: Dict[str, str],
        assessment_status: str,
    ) -> Optional[int]:
        """Compute indicative score (0-100) or None if INSUFFICIENT_DATA.

        Never returns an artificially healthy score (e.g. 100) from missing measurements.
        """
        if assessment_status == "INSUFFICIENT_DATA":
            return None

        penalty = 0
        for f in fault_eval.get("faults", []):
            if f["severity"] == "CRITICAL":
                penalty += 30
            elif f["severity"] == "WARNING":
                penalty += 15

        # Penalize unavailable / disconnected / unknown sensors
        for key in ("temperature", "vibration", "current", "ir"):
            st = sensor_health_map.get(key, "UNKNOWN")
            if st in {"DISCONNECTED", "FAULT"}:
                penalty += 12
            elif st in {"UNAVAILABLE", "STALE_DATA"}:
                penalty += 8

        # Gradual threshold-proximity penalty for connected metrics
        if payload.temperature_c is not None and payload.temperature_c > self.thresholds.temp_warning_c * 0.85:
            penalty += 4
        if payload.vibration_rms is not None and payload.vibration_rms > self.thresholds.vibration_warning_rms * 0.8:
            penalty += 4
        if payload.current_a is not None and payload.current_a > self.thresholds.current_warning_a * 0.85:
            penalty += 4

        score = max(0, min(100, 100 - penalty))
        if assessment_status == "LIMITED":
            score = min(score, 85)
        return score

    def process(
        self,
        *,
        payload: SensorPayload,
        source: CommunicationSource,
        now_mono: Optional[float] = None,
    ) -> Dict[str, Any]:
        now_iso = datetime.now(timezone.utc).isoformat()
        transitions, sensor_health_map = self._sensor_health.update_from_payload(
            payload,
            received_iso=now_iso,
            now_mono=now_mono,
        )
        fault_eval = self._fault_detector.evaluate_telemetry(
            payload=payload,
            source=source.value,
            sensor_transitions=transitions,
            sensor_health_map=sensor_health_map,
        )
        assessment = self._sensor_health.assessment_status(device_online=True)
        score = self.compute_indicative_health_score(
            payload=payload,
            fault_eval=fault_eval,
            sensor_health_map=sensor_health_map,
            assessment_status=assessment,
        )

        # Do not expose stale/null values for explicitly disconnected sensors
        clean_dump = payload.model_dump()
        if sensor_health_map.get("temperature") in {"DISCONNECTED", "FAULT", "UNAVAILABLE"}:
            clean_dump["temperature_c"] = None
        if sensor_health_map.get("vibration") in {"DISCONNECTED", "FAULT", "UNAVAILABLE"}:
            clean_dump["vibration_rms"] = None
        if sensor_health_map.get("current") in {"DISCONNECTED", "FAULT", "UNAVAILABLE"}:
            clean_dump["current_a"] = None
        if sensor_health_map.get("ir") in {"DISCONNECTED", "FAULT", "UNAVAILABLE"}:
            clean_dump["rpm"] = None

        enriched: Dict[str, Any] = {
            **clean_dump,
            "communication_source": source.value,
            "is_simulated": (source == CommunicationSource.SIMULATION),
            "received_at": now_iso,
            "sensor_health": sensor_health_map,
            "assessment_status": assessment,
            "health_score": score,
            "score_label": "INDICATIVE MOTOR HEALTH SCORE (threshold-based; not a validated failure probability)",
            "fault_evaluation": {
                "severity": fault_eval["severity"],
                "fault_detected": fault_eval["fault_detected"],
                "faults": fault_eval["faults"],
            },
        }
        self._telemetry_repo.append_record(enriched)
        return enriched
