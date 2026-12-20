"""Authenticated Wi-Fi HTTP sensor ingestion, telemetry history, and fault events routes."""

from __future__ import annotations

import json
from typing import Any, Dict, Optional
from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from app.models import CommunicationSource

router = APIRouter()


@router.post("/api/sensor-data")
async def ingest_wifi_sensor_data(request: Request) -> JSONResponse:
    services = request.app.state.services
    cm = services.connection_manager
    sec = cm.wifi_security
    client_ip: str = request.client.host if request.client else "unknown"

    # 1. Rate limit check
    if not sec.check_rate_limit(client_ip):
        cm.record_error("WIFI", "RATE_LIMIT_EXCEEDED", f"Rate limit exceeded from {client_ip}")
        return JSONResponse(status_code=429, content={"detail": "Rate limit exceeded; slow down requests."})

    # 2. Content-Type check
    ctype = request.headers.get("content-type", "")
    if "application/json" not in ctype.lower():
        sec.record_rejected()
        cm.record_error("WIFI", "INVALID_CONTENT_TYPE", f"Rejected non-JSON Content-Type '{ctype}' from {client_ip}")
        return JSONResponse(status_code=415, content={"detail": "Content-Type must be application/json."})

    # 3. Bearer token authentication check (never log the presented token!)
    ok_auth, auth_msg = sec.verify_bearer(request.headers.get("authorization"))
    if not ok_auth:
        cm.record_error("WIFI", "AUTH_FAILED", f"Unauthorized Wi-Fi telemetry attempt from {client_ip}: {auth_msg}")
        return JSONResponse(status_code=401, content={"detail": auth_msg})

    # 4. Request body size limit
    raw_bytes = await request.body()
    if len(raw_bytes) > services.cfg.MAX_REQUEST_BODY_BYTES:
        sec.record_rejected()
        cm.record_error("WIFI", "PAYLOAD_TOO_LARGE", f"Rejected oversized payload ({len(raw_bytes)} bytes)")
        return JSONResponse(status_code=413, content={"detail": "Request payload exceeds maximum allowed size."})

    if not raw_bytes:
        sec.record_rejected()
        return JSONResponse(status_code=400, content={"detail": "Request body is empty; expected JSON object."})

    try:
        parsed = json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        sec.record_rejected()
        cm.record_error("WIFI", "INVALID_JSON", f"Invalid JSON received over Wi-Fi: {exc}")
        return JSONResponse(status_code=400, content={"detail": "Invalid JSON payload", "error": str(exc)})

    if not isinstance(parsed, dict):
        sec.record_rejected()
        return JSONResponse(status_code=400, content={"detail": "JSON payload must be an object."})

    try:
        result = cm.ingest_telemetry(parsed, source=CommunicationSource.WIFI, client_ip=client_ip)
    except (ValidationError, ValueError) as exc:
        sec.record_rejected()
        detail = exc.errors() if isinstance(exc, ValidationError) else str(exc)
        return JSONResponse(status_code=422, content={"detail": detail})

    if result.get("duplicate"):
        return JSONResponse(status_code=200, content={"status": "duplicate", **result})

    if not result.get("accepted"):
        sec.record_rejected()
        return JSONResponse(status_code=200, content={"status": "ignored", **result})

    sec.record_accepted()
    return JSONResponse(status_code=200, content={"status": "ok", **result})


@router.get("/api/telemetry/latest")
@router.get("/api/sensor/latest")
async def get_latest_telemetry(request: Request) -> Dict[str, Any]:
    cm = request.app.state.services.connection_manager
    return {"telemetry": cm.get_latest_telemetry()}


@router.get("/api/telemetry/history")
async def get_telemetry_history(
    request: Request,
    limit: int = Query(default=50, ge=1, le=200),
    include_simulation: bool = Query(default=True),
) -> Dict[str, Any]:
    cm = request.app.state.services.connection_manager
    return {"history": cm.get_telemetry_history(limit=limit, include_simulation=include_simulation)}


@router.get("/api/faults")
@router.get("/api/events")
async def get_events(
    request: Request,
    limit: int = Query(default=100, ge=1, le=500),
    severity: Optional[str] = Query(default=None),
    category: Optional[str] = Query(default=None),
    event_type: Optional[str] = Query(default=None),
    source: Optional[str] = Query(default=None),
    search: Optional[str] = Query(default=None),
    start_date: Optional[str] = Query(default=None),
    end_date: Optional[str] = Query(default=None),
) -> Dict[str, Any]:
    fd = request.app.state.services.connection_manager.fault_detector
    items = fd.get_faults(
        limit=limit,
        severity=severity,
        category=category,
        event_type=event_type,
        source=source,
        search=search,
        start_date=start_date,
        end_date=end_date,
    )
    return {"faults": items, "events": items}


@router.get("/api/events/latest")
async def get_latest_events(
    request: Request,
    limit: int = Query(default=15, ge=1, le=100),
) -> Dict[str, Any]:
    fd = request.app.state.services.connection_manager.fault_detector
    items = fd.get_faults(limit=limit)
    return {"events": items}


@router.post("/api/faults/clear")
@router.post("/api/events/clear")
async def clear_events(request: Request) -> Dict[str, Any]:
    cleared = request.app.state.services.connection_manager.fault_detector.clear_faults()
    return {"cleared": cleared}
