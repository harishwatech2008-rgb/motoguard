# MOTORGUARD

**Predict Today. Prevent Tomorrow.**

A real-time industrial motor monitoring and deterministic fault detection platform receiving live telemetry from an ESP32 over a physical **USB Serial** cable (115200 baud) — without Wi-Fi, MQTT, or internet dependency for ESP32-to-laptop communication.

---

## Architecture

```text
Sensors → ESP32 → USB Serial (115200 baud, NDJSON) → Python FastAPI + PySerial → WebSocket / REST → React Dashboard (Web or Electron Desktop App)
```

### Key Design & Safety Principles
- **Strict USB Serial Link**: The ESP32 communicates solely over USB Serial. The Python backend owns COM port management (`pyserial`) in a non-blocking background reader thread with single-reader port locking.
- **Autonomous Local Protection**: The ESP32 executes relay trip protection locally on the microcontroller. Browser closure or USB disconnection never disables hardware protection, and the dashboard does not expose remote motor start or emergency stop controls.
- **Honest Data Integrity**: Missing sensors remain `null` in JSON and display as `N/A` / `NULL` in the UI (chart lines break cleanly across null points without inventing values).
- **Transparent Analytics**:
  - Fault detection uses **configurable deterministic thresholds** (not ML prediction).
  - The 0–100 Motor Condition Score is explicitly labeled as an **indicative health index**, not a validated probability of failure.
- **Isolated Simulation Mode**: Synthetic test scenarios (`normal`, `warning`, `critical`, `missing_sensor`) are clearly labeled `SIMULATION MODE` and never silently mixed with physical hardware telemetry.

---

## Project Structure

```text
motorguard/
├── README.md
├── .env.example
├── package.json                      # Electron desktop app & build scripts
├── start-motorguard.bat              # Windows quick-start launcher
├── electron/                         # Electron main process & app icon
├── firmware/
│   └── esp32_motorguard/
│       └── esp32_motorguard.ino      # Reference ESP32 Arduino sketch (USB Serial + local relay logic)
├── backend/
│   ├── requirements.txt
│   ├── app/
│   │   ├── main.py                   # FastAPI app, REST endpoints, WebSocket /ws/telemetry
│   │   ├── config.py                 # Pydantic settings (baudrate, stale timeout, DB path)
│   │   ├── models.py                 # Shared JSON packet schema & API models
│   │   ├── serial_manager.py         # Thread-safe pyserial manager & stale/disconnect detection
│   │   ├── fault_engine.py           # 7-condition threshold fault evaluator & indicative score
│   │   ├── simulator.py              # Standalone simulation generator
│   │   ├── database.py               # SQLite persistence (fault events, thresholds, condition history)
│   │   └── ws_manager.py             # WebSocket broadcast manager
│   └── tests/
│       └── test_motorguard.py        # Pytest suite covering serial, JSON, WS, faults & simulation
└── frontend/
    ├── package.json
    ├── vite.config.ts                # Proxies /api and /ws to FastAPI (127.0.0.1:8000)
    └── src/
        ├── App.tsx
        ├── hooks/useTelemetrySocket.ts
        ├── services/api.ts
        ├── components/
        └── pages/
            ├── MainDashboard.tsx
            ├── LiveMonitoring.tsx
            ├── FaultDetection.tsx
            ├── MotorHealthAnalysis.tsx
            ├── EventHistory.tsx
            └── DeviceConnection.tsx
```

---

## Shared ESP32 USB Serial JSON Format

Each line sent over USB Serial at `115200` baud must be a newline-delimited JSON object matching:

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
  "timestamp": "2026-12-05T00:00:00Z"
}
```

- Supported `motor_status` values: `"NORMAL"`, `"WARNING"`, `"CRITICAL"`.
- Unavailable sensors must be sent as `null`.
- Malformed JSON lines or schema violations are safely rejected, counted, and logged in the Serial Communication Error Log.

---

## Setup Instructions

### 1. Backend Setup (Python 3.12+)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
```

Start the FastAPI backend:

```powershell
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

### 2. Frontend Setup (Node.js 18+)

```powershell
cd frontend
npm install
npm run dev
```

Open the dashboard at: `http://127.0.0.1:5173`

### 3. Electron Desktop App (Optional)

Run the desktop wrapper in development mode (with backend & frontend running):

```powershell
npm install
npm run desktop:dev
```

Build the standalone Windows installer (`release/MOTORGUARD-Setup-<version>.exe`):

```powershell
npm run desktop:build
```

---

## USB Serial Connection Instructions

1. Flash `firmware/esp32_motorguard/esp32_motorguard.ino` to your ESP32 (or ensure your firmware outputs the newline-delimited JSON format above at `115200` baud).
2. Close Arduino Serial Monitor / PlatformIO Monitor so the COM port is not locked by another process.
3. Connect the ESP32 to your laptop via a data-capable USB cable.
4. Open **Device Connection** in MOTORGUARD.
5. Click **Scan COM Ports** to detect Windows COM ports (CP210x / CH340 / FTDI / Espressif ports are highlighted as likely ESP32 devices).
6. Select the ESP32 port (default baud rate `115200`) and click **CONNECT**.
7. Verify **Valid JSON** transitions to `RECEIVING` and live sensor values populate the **Main Dashboard** and **Live Monitoring** charts.

### REST & WebSocket Endpoints

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/api/serial/ports` | Discover available COM ports |
| `POST` | `/api/serial/connect` | Open selected COM port (`{ "port": "COM4", "baudrate": 115200 }`) |
| `POST` | `/api/serial/disconnect` | Close active COM port and release serial resources |
| `GET` | `/api/serial/status` | Serial connection status, valid/bad frame counts, errors |
| `GET` | `/api/telemetry/latest` | Latest enriched telemetry & fault evaluation |
| `GET` | `/api/telemetry/history` | Buffered live chart history |
| `GET` / `PUT` | `/api/thresholds` | Read or update configurable fault thresholds |
| `GET` / `DELETE` | `/api/events` | Query or clear SQLite fault event history |
| `GET` | `/api/analysis` | Condition history, abnormal readings, and fault frequency |
| `GET` / `POST` | `/api/simulation/status` / `control` | Inspect or toggle isolated Simulation Mode |
| `WS` | `/ws/telemetry` | Real-time telemetry & status stream |

---

## Testing Instructions

### Automated Backend Integration Tests

```powershell
cd backend
.\.venv\Scripts\pytest.exe -v tests/test_motorguard.py
```

Covers:
- Backend startup & serial port discovery
- COM port connection, duplicate connection guard (`409`), and resource release on disconnect
- Valid JSON ingestion & missing `null` sensor preservation
- Invalid/malformed JSON rejection & error logging
- Physical USB disconnection & clean reconnection
- Stale data detection marking device `OFFLINE`
- Real-time WebSocket snapshot & live fault broadcasts
- Threshold-based fault detection & SQLite event history persistence
- Simulation mode isolation from physical hardware data

### Frontend Production Build Check

```powershell
cd frontend
npm run build
```

### Manual Hardware-Free Smoke Test (Simulation Mode)
1. Start backend (`uvicorn app.main:app --host 127.0.0.1 --port 8000`) and frontend (`npm run dev`).
2. Click **Simulation Mode** in the top bar (or navigate to **Device Connection** → **Simulation Mode**).
3. Switch across **Normal Operation**, **Warning Condition**, **Critical Fault + Trip**, and **Missing Sensor (null)** to verify live charts, indicative condition gauge, fault matrix, and SQLite event history recording.
