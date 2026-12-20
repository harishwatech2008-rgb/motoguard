"""USB Serial port discovery, connect, disconnect, and status routes."""

from __future__ import annotations

from typing import Any, Dict
from fastapi import APIRouter, HTTPException, Request

from app.models import SerialConnectRequest, UsbConnectRequest

router = APIRouter()


@router.get("/api/serial/ports")
@router.get("/api/connection/ports")
async def list_serial_ports(request: Request) -> Dict[str, Any]:
    services = request.app.state.services
    ports = services.connection_manager.serial_manager.list_ports()
    return {"ports": [p.model_dump() for p in ports]}


@router.get("/api/serial/status")
async def get_serial_status(request: Request) -> Dict[str, Any]:
    status = request.app.state.services.connection_manager.get_status()
    return {
        "active_mode": status.active_mode.value,
        "usb_status": status.usb_status,
        "usb_port": status.usb_port,
        "usb_baud_rate": status.usb_baud_rate,
        "usb_auto_reconnect": status.usb_auto_reconnect,
        "usb_valid_json": status.usb_valid_json,
        "usb_last_message": status.usb_last_message,
        "usb_diagnosis": status.usb_diagnosis,
        "is_device_online": status.is_device_online,
        "last_data_received": status.last_data_received,
        "available_ports": [p.model_dump() for p in status.available_ports],
        "connection_errors": [e.model_dump() for e in status.connection_errors],
    }


@router.post("/api/serial/connect")
async def serial_connect(request: Request, body: SerialConnectRequest | None = None):
    services = request.app.state.services
    req = body or SerialConnectRequest()
    try:
        return services.connection_manager.connect_usb(
            port=req.port,
            baud_rate=req.baud_rate,
            auto_reconnect=req.auto_reconnect,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/connection/usb/connect")
async def usb_connect(request: Request, body: UsbConnectRequest):
    services = request.app.state.services
    try:
        return services.connection_manager.connect_usb(
            port=body.port,
            baud_rate=body.baud_rate,
            auto_reconnect=body.auto_reconnect,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/serial/disconnect")
@router.post("/api/connection/usb/disconnect")
async def serial_disconnect(request: Request):
    return request.app.state.services.connection_manager.disconnect_usb()
