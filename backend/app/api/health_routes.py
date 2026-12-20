"""Health and individual sensor health routes."""

from __future__ import annotations

from typing import Any, Dict
from fastapi import APIRouter, Request

router = APIRouter()


@router.get("/health")
@router.get("/api/health")
async def health(request: Request) -> Dict[str, Any]:
    services = request.app.state.services
    status = services.connection_manager.get_status()
    return {
        "status": "healthy",
        "service": "MOTORGUARD",
        "active_mode": status.active_mode.value,
        "connection_state": status.connection_state,
        "is_device_online": status.is_device_online,
        "ws_clients": services.ws_manager.client_count,
    }


@router.get("/api/sensors/health")
async def get_sensors_health(request: Request) -> Dict[str, Any]:
    services = request.app.state.services
    cm = services.connection_manager
    status = cm.get_status()
    diagnostics = [d.model_dump() for d in cm.sensor_health.get_diagnostics()]
    return {
        "device_id": status.device_id,
        "is_device_online": status.is_device_online,
        "assessment_status": cm.sensor_health.assessment_status(status.is_device_online),
        "sensors": diagnostics,
    }
