# EVAS / AMBULANE v2.0 — Clean Architecture & Authoritative Contract

## 1. Primary Frontend Architecture Decision
- **Primary Dashboard**: Browser Web UI ([frontend/index.html](frontend/index.html), [frontend/js/map_engine.js](frontend/js/map_engine.js), [frontend/app.js](frontend/app.js), [frontend/app.css](frontend/app.css)), served directly by FastAPI at `/` and `/app`. Works immediately on Windows/macOS/Linux laptops and mobile browsers with zero extra SDK setup.
- **Standalone Map Diagnostics**: [frontend/map_test.html](frontend/map_test.html) served at `/map-test`.
- **Standalone Ambulance GPS Client**: [frontend/ambulance/index.html](frontend/ambulance/index.html) served at `/ambulance`.
- **Secondary Mobile Client (Flutter)**: [frontend/lib/](frontend/lib/) aligned to the same backend WebSocket and tile proxy contract (`flutter` SDK is not installed on the current build host).

## 2. Backend Module Layout
```
backend/
  main.py                  # FastAPI assembly, CORS, no-cache app asset middleware
  config.py                # Centralized env-driven Settings (no hardcoded paths)
  models.py                # Pydantic schemas & canonical telemetry normalization
  websocket_manager.py     # RLock-protected WS registry & disconnect-race protection
  device_service.py        # Role registration, constant-time PIN/token verification
  journey_service.py       # Active emergency journey & corridor state
  junction_service.py      # Safe junction FSM, interlock, ACK & stale suppression
  matching_engine.py       # Route corridor, ahead, heading, lane & freshness matching
  dispatch_service.py      # Targeted alert/clear/fleet broadcast dispatcher
  route_engine.py          # Haversine/bearing/corridor math + OSRM HTTP client
  road_service.py          # OSM Overpass lane attributes + camera fusion
  camera_manager.py        # Still-image interval capture & diagnostic metadata
  api/
    health.py              # /health, /status, /api/devices, /api/vehicles, /api/junctions, /api/diagnostics
    map.py                 # /api/map/tiles/{z}/{x}/{y}.png, /api/map/status, /api/map/probe
    routing.py             # /api/route, /api/routing/status
    ambulance.py           # WS /ws/ambulance (canonical + legacy aliases + out-of-order guard)
    vehicle.py             # WS /ws/vehicle/{vehicle_id} (bound to path ID)
    camera.py              # POST /api/camera/frame/{vehicle_id} + diagnostics
    junction.py            # WS /ws/junction/{junction_id} + REST status/config/report
    journey.py             # /api/journey/{active,start,stop,route} + /api/config
    device.py              # /api/device/* + /api/ambulance/config
    demo.py                # /api/demo/{scenarios,scenario}
  ai/
    lane_model.py          # PyTorch loader (explicitly reports synthetic_opencv_training)
    lane_detection.py      # Grounded OpenCV fallback + auxiliary ML diagnostics
    lane_tracker.py        # Temporal stabilization & lighting classification
    preprocessing.py       # Decode + road ROI
  tests/
    test_evas_rebuild.py   # End-to-end v2 rebuild verification suite
```

## 3. Canonical Message Envelopes
- **Ambulance Telemetry (`WS /ws/ambulance`)** — accepts both canonical and legacy aliases:
  ```json
  {
    "type": "ambulance_telemetry",
    "vehicle_id": "AMB01",
    "latitude": 12.9716,
    "longitude": 77.5946,
    "speed_kmh": 45.0,
    "heading_deg": 0.0,
    "emergency_active": true,
    "timestamp": 1797658000.0
  }
  ```
- **Junction Safe State Machine**:
  `NORMAL_CYCLE` → `PRIORITY_REQUESTED` → `YELLOW_TRANSITION` → `ALL_RED_CLEARANCE` → `EMERGENCY_GREEN` → `PRIORITY_RELEASE` → `NORMAL_CYCLE`
  - Conflicting greens are blocked by both backend interlock and ESP32 firmware interlock.
  - Physical disconnect >15 s on ESP32 triggers `FAILSAFE_CYCLE` (flashing yellow).
  - Simulated mode never forges `last_ack_request_id`.

## 4. Windows Launchers
- `START_BACKEND.bat` — starts FastAPI/Uvicorn using `.venv` or active `python`.
- `START_SIMULATION.bat` — runs deterministic `SIMULATED`-tagged traffic feeder.
- `RUN_TESTS.bat` — runs full rebuild pytest suite + JS syntax verification.

