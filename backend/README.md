# MOTORGUARD FastAPI Backend

**Predict Today. Prevent Tomorrow.**

Industrial motor monitoring FastAPI backend supporting **USB Serial** and **authenticated Wi-Fi HTTP** telemetry from an ESP32 motor controller, individual sensor health tracking (`temperature`, `vibration`, `current`, `ir`), deterministic threshold fault detection with hysteresis and SQLite persistence, and a unified **`/ws/live`** WebSocket stream.

> **Safety Notice:** The ESP32 independently controls the physical protection relay and executes local emergency shutdowns. This backend and the React dashboard are strictly for monitoring and visualization and are never required for emergency motor protection.

---

## Modular Structure

```text
motorguard-backend/
├── .env.example
├── requirements.txt
├── pyproject.toml
├── app/
│   ├── main.py                      # FastAPI app, lifespan watchdog, CORS, /ws/live
│   ├── config.py                    # Settings, LAN IP detection, secure token generator
│   ├── models/
│   │   ├── sensor.py                # SensorPayload, SensorHealthPayload, FaultEvent, ThresholdConfig
│   │   └── device.py                # CommunicationMode, ConnectionStatusResponse, DeviceConfig
│   ├── services/
│   │   ├── serial_manager.py        # PySerial background reader, VID/PID discovery, partial-frame buffering
│   │   ├── wifi_ingestion.py        # Bearer token verification (SHA-256), regeneration, rate limiting
│   │   ├── sensor_health.py         # Individual sensor status & staleness tracking
│   │   ├── fault_detector.py        # Deterministic fault engine with hysteresis & recovery logs
│   │   ├── sensor_processor.py      # Shared validation, physical bounds, dedup, indicative health score
│   │   ├── communication_manager.py # Exclusive mode gating, USB auto-connect, offline watchdog
│   │   ├── simulator.py             # Isolated scenario simulator
│   │   └── websocket_manager.py     # Unified /ws/live connection manager
│   ├── database/
│   │   ├── database.py              # Thread-safe SQLite schema & connection helper
│   │   └── repositories.py          # EventRepository, TelemetryRepository, ConfigRepository
│   └── api/
│       ├── health_routes.py         # /health, /api/health, /api/sensors/health
│       ├── serial_routes.py         # /api/serial/*, /api/connection/ports, /api/connection/usb/*
│       ├── sensor_routes.py         # /api/sensor-data, /api/sensor/latest, /api/events/*, /api/faults/*
│       └── device_routes.py         # /api/device/*, /api/connection/*, /api/simulation/*
└── tests/
    └── test_motorguard_backend.py   # Automated integration & validation test suite
```

---

## Setup & Configuration

1. Copy `.env.example` to `.env`:
   ```powershell
   copy .env.example .env
   ```
2. Default configuration values:
   - `BACKEND_HOST=0.0.0.0`
   - `BACKEND_PORT=8000`
   - `DEVICE_ID=MOTOR_001`
   - `SERIAL_BAUDRATE=115200`
   - `DATA_TIMEOUT_SECONDS=5.0`
   - `WIFI_AUTH_ENABLED=true`
   - `CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173`
3. Start the server:
   ```powershell
   .\.venv\Scripts\uvicorn.exe app.main:app --host 0.0.0.0 --port 8000
   ```

---

## Shared ESP32 JSON Contract (USB Serial & Wi-Fi)

```json
{
  "device_id": "MOTOR_001",
  "temperature_c": null,
  "vibration_rms": null,
  "current_a": null,
  "rpm": 0,
  "motor_status": "NORMAL",
  "relay_status": "ON",
  "gsm_status": "UNKNOWN",
  "sensor_health": {
    "temperature": "CONNECTED",
    "vibration": "DISCONNECTED",
    "current": "CONNECTED",
    "ir": "CONNECTED"
  },
  "timestamp": "2026-12-06T12:00:00Z"
}
```

- Missing sensors must remain `null`.
- If `sensor_health` is omitted, sensors are marked `UNKNOWN` (never assumed `CONNECTED`).
- Invalid JSON, `NaN`, `Infinity`, out-of-bounds readings, stale/future timestamps, and unauthorized requests are rejected.

---

## Security Guide (Wi-Fi HTTP)

- Every `POST /api/sensor-data` request requires `Content-Type: application/json` and `Authorization: Bearer <DEVICE_AUTH_TOKEN>` (when `WIFI_AUTH_ENABLED=true`).
- Tokens are stored hashed (SHA-256) in SQLite and never exposed in `/api/device/status`, `/api/device/config`, or logs.
- Use `POST /api/device/token/regenerate` (or the **Settings** UI page) to mint a new token and revoke the previous one.
- Plain HTTP on local Wi-Fi is unencrypted—use only on a private trusted local network and never expose port `8000` via router port forwarding.

---

## API Reference

| Method | Endpoint | Purpose |
| :--- | :--- | :--- |
| `GET` | `/api/health` | Backend health & active mode |
| `GET` | `/api/serial/ports` | List COM/tty serial ports with VID/PID & ESP32 candidate detection |
| `POST` | `/api/serial/connect` | Open selected or uniquely auto-detected ESP32 COM port (`115200`) |
| `POST` | `/api/serial/disconnect` | Close serial port & release hardware lock |
| `GET` | `/api/serial/status` | Serial link status, valid JSON flag, diagnosis & last raw line |
| `POST` | `/api/sensor-data` | Authenticated Wi-Fi HTTP telemetry ingestion |
| `GET` | `/api/sensor/latest` | Latest validated enriched telemetry reading |
| `GET` | `/api/telemetry/history` | SQLite-backed telemetry history |
| `GET` | `/api/device/status` | Full device, USB, Wi-Fi, and diagnostic status |
| `GET` / `PUT` | `/api/device/config` | View or update thresholds, timeout, baud rate, device ID, Wi-Fi auth |
| `POST` | `/api/device/mode` | Switch mode (`DISCONNECTED`, `USB_SERIAL`, `WIFI`, `SIMULATION`) |
| `POST` | `/api/device/token/regenerate` | Regenerate & revoke Wi-Fi Bearer token |
| `GET` / `GET` / `POST` | `/api/events`, `/api/events/latest`, `/api/events/clear` | Search, filter, or clear SQLite event & recovery history |
| `GET` | `/api/sensors/health` | Individual sensor diagnostics (`CONNECTED`, `DISCONNECTED`, `FAULT`, `UNAVAILABLE`, `UNKNOWN`, `STALE_DATA`) |
| `POST` | `/api/simulation/start` & `/api/simulation/stop` | Start/stop isolated simulation scenarios |
| `WS` | `/ws/live` | Unified real-time telemetry, connection, fault, and sensor health stream |

---

## Testing

```powershell
.\.venv\Scripts\pytest.exe -v tests/test_motorguard_backend.py
```
