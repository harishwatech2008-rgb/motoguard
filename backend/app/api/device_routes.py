"""Device status, configuration, mode selection, token management, and simulation routes."""

from __future__ import annotations

from typing import Any, Dict
from fastapi import APIRouter, HTTPException, Request

from app.models import (
    CommunicationMode,
    DeviceConfigResponse,
    DeviceConfigUpdate,
    ModeSelectRequest,
    SimulationStartRequest,
    TokenRegenerateResponse,
)

router = APIRouter()


@router.get("/api/connection/status")
@router.get("/api/device/status")
async def get_device_status(request: Request):
    return request.app.state.services.connection_manager.get_status()


@router.post("/api/connection/mode")
@router.post("/api/device/mode")
async def set_device_mode(request: Request, body: ModeSelectRequest):
    services = request.app.state.services
    try:
        mode = CommunicationMode.parse(body.mode)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    # Ensure simulator stops cleanly if switching away from SIMULATION
    if mode != CommunicationMode.SIMULATION and services.simulator.is_running:
        await services.simulator.stop(clear_mode=False)

    try:
        if mode == CommunicationMode.SIMULATION:
            await services.simulator.start()
            return services.connection_manager.get_status()
        return services.connection_manager.select_mode(
            mode=mode,
            port=body.port,
            baud_rate=body.baud_rate,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/api/device/config", response_model=DeviceConfigResponse)
async def get_device_config(request: Request) -> DeviceConfigResponse:
    return request.app.state.services.connection_manager.get_device_config()


@router.put("/api/device/config", response_model=DeviceConfigResponse)
async def update_device_config(request: Request, body: DeviceConfigUpdate) -> DeviceConfigResponse:
    try:
        return request.app.state.services.connection_manager.update_device_config(body)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/api/device/token/regenerate", response_model=TokenRegenerateResponse)
async def regenerate_device_token(request: Request) -> TokenRegenerateResponse:
    return request.app.state.services.connection_manager.regenerate_wifi_token()


@router.get("/api/simulation/status")
async def get_simulation_status(request: Request) -> Dict[str, Any]:
    return request.app.state.services.simulator.status()


@router.post("/api/simulation/start")
async def start_simulation(
    request: Request,
    body: SimulationStartRequest | None = None,
) -> Dict[str, Any]:
    services = request.app.state.services
    req = body or SimulationStartRequest()
    return await services.simulator.start(
        device_id=req.device_id,
        interval_sec=req.interval_sec,
        scenario=req.scenario,
        inject_faults=req.inject_faults,
    )


@router.post("/api/simulation/stop")
async def stop_simulation(request: Request) -> Dict[str, Any]:
    return await request.app.state.services.simulator.stop()
