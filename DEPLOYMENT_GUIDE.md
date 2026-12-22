# EVAS / AMBULANE — Setup, Deployment & Hardware Integration Guide

## 1. Windows Setup (Backend)

```powershell
# From repository root
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r backend/requirements.txt

# Optional: install PyTorch if running auxiliary neural diagnostics
# pip install torch torchvision

# Copy environment template and configure secrets
Copy-Item backend\.env.example backend\.env
```

Start the backend server using the active Python environment:
```powershell
.\run_server.bat
# Or directly:
cd backend
python -m uvicorn main:app --host 0.0.0.0 --port 8000
```

> Do NOT pass `--reload` on Windows if you encounter `WinError 10013` (reloader subprocess bind conflict).

Run the multi-vehicle simulation runner in a second terminal:
```powershell
.\run_simulation.bat
```

## 2. Localhost & LAN / Mobile Testing

1. Connect your laptop and smartphone to the **same Wi-Fi network**.
2. Find the laptop IPv4 address (printed automatically by `run_server.bat`, or run `ipconfig`).
3. Open on laptop:
   - Driver HUD & Live Map: `http://localhost:8000/`
   - Ambulance GPS Transmitter: `http://localhost:8000/ambulance`
   - OpenAPI / Swagger Docs: `http://localhost:8000/docs`
   - Map Proxy Status: `http://localhost:8000/api/map/status`
4. Open on smartphone:
   - `http://<LAPTOP-LAN-IP>:8000/`

### HTTPS Requirement for Smartphone Camera & GPS
Modern browsers (Chrome Android, Safari iOS) block `navigator.mediaDevices.getUserMedia()` and `navigator.geolocation` on plain HTTP LAN URLs (`window.isSecureContext === false`).
- On `http://localhost:8000/` (desktop), both APIs are allowed.
- On a remote smartphone over Wi-Fi, serve behind HTTPS using a local TLS proxy such as:
  - **Caddy** / **mkcert** (trusted local CA on LAN), or
  - **ngrok / Cloudflare Tunnel** (`https://...` forwarding to `localhost:8000`).

## 3. Flutter Setup (`frontend/`)

> Note: Flutter SDK was not installed in the audit host environment.

```powershell
cd frontend
flutter pub get
flutter analyze
flutter test
flutter run
```

In Flutter **Settings**, enter your server WebSocket URL (e.g., `ws://<LAPTOP-LAN-IP>:8000`). Android cleartext traffic (`usesCleartextTraffic="true"`) and iOS `NSLocationWhenInUseUsageDescription` / `NSCameraUsageDescription` are configured in `AndroidManifest.xml` and `Info.plist`.

## 4. ESP32 Configuration & Flashing

Never commit real Wi-Fi passwords or production tokens! Create a local git-ignored `config.h` inside each sketch folder:

- **Ambulance (`firmware/esp32_ambulance/config.h`)**:
  ```cpp
  const char* WIFI_SSID     = "<YOUR_WIFI>";
  const char* WIFI_PASSWORD = "<YOUR_PASSWORD>";
  const char* BACKEND_HOST  = "<LAPTOP_LAN_IP>";
  const int   BACKEND_PORT  = 8000;
  const char* WS_PATH       = "/ws/ambulance";
  ```
  - NEO-6M UART2: `TX -> GPIO 16 (RX2)`, `RX -> GPIO 17 (TX2)`, `9600 baud 8N1`.
  - Emergency toggle switch: `GPIO 4` (`INPUT_PULLUP`, active-LOW, software-debounced).
  - Required libraries: `TinyGPSPlus`, `WebSocketsClient`, `ArduinoJson`.

- **Junction Controller (`firmware/esp32_junction/config.h`)**:
  ```cpp
  const char* WIFI_SSID          = "<YOUR_WIFI>";
  const char* WIFI_PASS          = "<YOUR_PASSWORD>";
  const char* BACKEND_HOST       = "<LAPTOP_LAN_IP>";
  const uint16_t BACKEND_PORT    = 8000;
  const char* JUNCTION_ID        = "JUNC_01";
  const char* EMERGENCY_APPROACH = "NORTH_SOUTH";
  const char* AUTH_TOKEN         = "<MATCH_BACKEND_JUNCTION_AUTH_KEY>";
  ```
  - Low-voltage tabletop LED pins: Approach A (`G=25, Y=26, R=27`), Approach B (`G=14, Y=12, R=13`), Status (`2`).

## 5. Hardware Integration Checklist (Pending Physical Bench Validation)

- [ ] Flash `esp32_ambulance.ino` with local `config.h`; verify NEO-6M gets `>= 3` satellites and valid UTC date/time lock outdoors.
- [ ] Confirm `WS /ws/ambulance` receives live coordinates and rejects invalid/stale fixes.
- [ ] Toggle GPIO 4 emergency switch; verify debounced `emergency: true/false` updates dashboard.
- [ ] Flash `esp32_junction.ino` with local `config.h` and `JUNCTION_AUTH_KEY` matching backend `.env`.
- [ ] Verify `WS /ws/junction/JUNC_01` authenticates and switches `hardware_mode` to `PHYSICAL_ESP32`.
- [ ] Test priority request transition: `B_GREEN -> B_YELLOW (3s) -> ALL_RED (1.5s) -> PRIORITY_HOLD`.
- [ ] Disconnect backend Wi-Fi for >15 s and verify ESP32 enters `FAILSAFE_CYCLE` (flashing yellow).
- [ ] Test smartphone rear-camera 5-second still capture over HTTPS and verify genuine road images in AI diagnostics.
- [ ] Test live OSRM road-following route calculation on internet-connected network.

## 6. Troubleshooting

| Symptom | Cause / Fix |
|---|---|
| Map blank on phone | Verify `/api/map/tiles/12/2935/1900.png` returns HTTP 200 PNG; check firewall rule for TCP 8000. |
| Camera shows `CAMERA UNAVAILABLE` on phone | Phone is on HTTP LAN (`isSecureContext=false`); use HTTPS proxy/tunnel. |
| GPS shows `GPS_UNAVAILABLE (HTTP)` on phone | Same insecure-context rule; use HTTPS or test GPS from `http://localhost:8000/`. |
| Routing returns HTTP `503` | OSRM upstream is unreachable/offline; backend honestly reports 503 instead of fabricating a route. |
| `POST /api/ambulance/config` returns `401` | Supply the `auth_token` issued by `POST /api/device/register`. |
| `WS /ws/junction/{id}` rejected | Pass `?token=<JUNCTION_AUTH_KEY>` matching `backend/.env` when `REQUIRE_JUNCTION_AUTH=true`. |

## 7. System Architecture

```mermaid
flowchart LR
    AMB["ESP32 Ambulance + NEO-6M GPS"] -->|"WS /ws/ambulance"| API["FastAPI Backend (backend/main.py)"]
    PHONE_AMB["Phone Ambulance UI (/ambulance)"] -->|"WS /ws/ambulance"| API
    VEH["Phone / Flutter Vehicle Clients"] -->|"WS /ws/vehicle/{id}"| API
    VEH -->|"POST /api/camera/frame/{id} (5s still JPEG)"| CAM["Camera API + OpenCV / PyTorch Diagnostics"]
    CAM --> ROAD["OSM RoadService (lanes/direction)"]
    CAM --> WSM["WebSocketManager (RLock)"]
    API --> WSM
    API --> MAP["Map Tile Proxy + LRU/Disk Cache"]
    MAP --> OSM["OpenStreetMap / CartoDB Failover"]
    API --> OSRM["OSRM Road Routing"]
    API --> MATCH["DefaultMatchingEngine (corridor/ahead/lane/stale)"]
    MATCH --> DISP["dispatch_service.py"]
    DISP -->|"emergency_alert / clear / fleet_update"| VEH
    DISP --> JUNC_SVC["JunctionService (interlock + ACK validation)"]
    JUNC_SVC <-->|"WS /ws/junction/{id} (auth token)"| ESP_JUNC["ESP32 Junction Controller (Safe FSM + Failsafe)"]
```

