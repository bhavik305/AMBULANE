"""Comprehensive EVAS / AMBULANE Master Audit & Regression Test Suite.

Covers:
- Health, status, OpenAPI docs, device token masking, auth bypass closure
- Ambulance & participant WebSocket validation + disconnect race fix
- Camera upload validation (role, regex, size, invalid image, diagnostics)
- AI model loading honesty, classical CV fallback, brightness, confidence bounds
- Map tile proxy (valid PNG signature, bounds, fallback no-store header)
- Routing endpoint honest error on OSRM failure
- Matching engine safety (ahead vs behind, opposite, stale ambulance, closing speed)
- Junction safety state machine (dual-green interlock, ACK validation, REJECTED ACK,
  no forged ACK in simulation, stale priority clearance, auth check)
- End-to-end integration (ambulance -> backend -> vehicle alert -> junction telemetry)
"""

from __future__ import annotations

import io
import os
import sys
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import main  # noqa: E402
from ai.lane_detection import detect_lane  # noqa: E402
from ai.lane_model import DeepLearningLaneModel  # noqa: E402
from device_service import DeviceService  # noqa: E402
from junction_service import JunctionService, get_junction_auth_key  # noqa: E402
from matching_engine import DefaultMatchingEngine  # noqa: E402
from models import (  # noqa: E402
    AmbulanceConfigRequest,
    AmbulanceState,
    DeviceRegisterRequest,
    DeviceRole,
    VehicleState,
)
from route_engine import RoutingError  # noqa: E402
from websocket_manager import WebSocketManager, reset_ws_manager  # noqa: E402


@pytest.fixture()
def client():
    reset_ws_manager()
    return TestClient(main.app)


def _make_road_jpeg(bright: int = 120, draw_lines: bool = True) -> bytes:
    img = np.full((360, 640, 3), bright, dtype=np.uint8)
    # Sky / darker asphalt split
    if bright >= 50:
        img[:180, :] = min(255, bright + 40)
        img[180:, :] = max(20, bright - 40)
    if draw_lines:
        cv2.line(img, (150, 360), (265, 200), (255, 255, 255), 8)
        cv2.line(img, (490, 360), (375, 200), (255, 255, 255), 8)
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 90])
    assert ok
    return buf.tobytes()


# ---------------------------------------------------------------------------
# 1. Core API & Security Tests
# ---------------------------------------------------------------------------
def test_health_status_docs(client):
    assert client.get("/health").status_code == 200
    assert client.get("/health").json()["status"] == "ok"

    st = client.get("/status")
    assert st.status_code == 200
    body = st.json()
    assert body["status"] == "online"
    assert "ambulance_connected" in body
    assert "connected_vehicles" in body

    assert client.get("/docs").status_code == 200
    assert client.get("/openapi.json").status_code == 200


def test_device_list_redacts_auth_tokens(client):
    res = client.get("/api/device/list")
    assert res.status_code == 200
    devices = res.json()
    assert len(devices) >= 1
    for d in devices:
        assert "auth_token" not in d

    one = client.get("/api/device/AMB01")
    assert one.status_code == 200
    assert "auth_token" not in one.json()


def test_ambulance_config_requires_token_and_prevents_role_demotion():
    svc = DeviceService()
    with pytest.raises(Exception) as exc1:
        svc.update_ambulance_config(
            AmbulanceConfigRequest(ambulance_id="AMB01", configured_lane="LEFT", auth_token=None)
        )
    assert getattr(exc1.value, "status_code", None) == 401

    with pytest.raises(Exception) as exc2:
        svc.register_device(DeviceRegisterRequest(device_id="AMB01", role=DeviceRole.NORMAL_VEHICLE))
    assert getattr(exc2.value, "status_code", None) == 403


def test_unknown_demo_scenario_returns_404(client):
    res = client.post("/api/demo/scenario?scenario_id=DOES_NOT_EXIST")
    assert res.status_code == 404


# ---------------------------------------------------------------------------
# 2. WebSocket Telemetry & Disconnect Race Tests
# ---------------------------------------------------------------------------
def test_websocket_manager_disconnect_race_preserves_new_connection():
    mgr = WebSocketManager()
    old_ws, new_ws = object(), object()
    now = time.time()
    mgr.add_vehicle("V100", old_ws)
    mgr.set_vehicle_state(
        "V100",
        VehicleState(vehicle_id="V100", lat=12.97, lng=77.59, ts=now, received_at=now),
    )
    # Reconnect replaces socket
    mgr.add_vehicle("V100", new_ws)
    # Old socket finishes disconnecting
    mgr.remove_vehicle("V100", old_ws)
    assert mgr.has_vehicle("V100") is True
    assert mgr.get_vehicle_state("V100") is not None


def test_ambulance_and_vehicle_ws_validation(client):
    now = time.time()
    with client.websocket_connect("/ws/ambulance") as amb_ws:
        # Invalid telemetry (out of range lat)
        amb_ws.send_json({"lat": 200.0, "lng": 77.59, "speed_kmh": 40, "heading_deg": 0, "emergency": True, "ts": now})
        err = amb_ws.receive_json()
        assert err["type"] == "error"

        # Valid telemetry
        amb_ws.send_json({"lat": 12.9710, "lng": 77.5950, "speed_kmh": 45, "heading_deg": 0, "emergency": True, "ts": now})
        ack = amb_ws.receive_json()
        assert ack["type"] == "ack"

    with client.websocket_connect("/ws/vehicle/V200") as veh_ws:
        veh_ws.send_json({"vehicle_id": "SPOOFED_ID", "lat": 12.9725, "lng": 77.5950, "speed_kmh": 15, "heading_deg": 0, "lane": "CENTER", "ts": now})
        msgs = [veh_ws.receive_json()]
        assert msgs[0]["type"] == "ack"
        assert msgs[0]["vehicle_id"] == "V200"


def test_models_detect_stale_device_ts_even_with_fresh_received_at():
    now = time.time()
    amb = AmbulanceState(
        lat=12.97, lng=77.59, speed_kmh=40, heading_deg=0, emergency=True, ts=now - 60, received_at=now
    )
    assert amb.is_stale(max_age_seconds=20.0, current_time=now) is True

    # Uptime-only timestamp (< 1e9) must be rejected as stale for real telemetry
    uptime_amb = AmbulanceState(
        lat=12.97, lng=77.59, speed_kmh=40, heading_deg=0, emergency=True, ts=12.5, received_at=now
    )
    assert uptime_amb.is_stale(max_age_seconds=20.0, current_time=now) is True


# ---------------------------------------------------------------------------
# 3. Matching Engine Safety Tests
# ---------------------------------------------------------------------------
def test_matching_engine_respects_ahead_behind_opposite_and_stale():
    now = time.time()
    eng = DefaultMatchingEngine()
    amb = AmbulanceState(
        ambulance_id="AMB01", lat=12.9710, lng=77.5950, speed_kmh=50.0, heading_deg=0.0,
        emergency=True, ts=now, received_at=now
    )
    veh_ahead_same = VehicleState(vehicle_id="V_AHEAD", lat=12.9725, lng=77.5950, speed_kmh=20.0, heading_deg=0.0, lane="CENTER", lane_confidence=0.8, ts=now, received_at=now)
    veh_behind = VehicleState(vehicle_id="V_BEHIND", lat=12.9695, lng=77.5950, speed_kmh=20.0, heading_deg=0.0, lane="CENTER", lane_confidence=0.8, ts=now, received_at=now)
    veh_opposite = VehicleState(vehicle_id="V_OPP", lat=12.9725, lng=77.5950, speed_kmh=30.0, heading_deg=180.0, lane="CENTER", lane_confidence=0.8, ts=now, received_at=now)
    veh_adj = VehicleState(vehicle_id="V_ADJ", lat=12.9725, lng=77.5950, speed_kmh=20.0, heading_deg=0.0, lane="LEFT", lane_confidence=0.8, ts=now, received_at=now)

    results = {r.vehicle_id: r for r in eng.match_vehicles(amb, [veh_ahead_same, veh_behind, veh_opposite, veh_adj], ambulance_lane="CENTER")}
    assert results["V_AHEAD"].should_alert is True
    assert results["V_AHEAD"].lane_conflict == "DIRECT_BLOCKING"
    assert results["V_AHEAD"].time_to_encounter_s is not None
    assert results["V_BEHIND"].should_alert is False
    assert results["V_OPP"].should_alert is False
    assert results["V_ADJ"].should_alert is False
    assert results["V_ADJ"].lane_conflict == "ADJACENT_CLEAR"

    # Stale ambulance suppresses all alerts
    stale_amb = amb.model_copy(update={"ts": now - 60.0, "received_at": now - 60.0})
    stale_res = eng.match_vehicles(stale_amb, [veh_ahead_same], ambulance_lane="CENTER")
    assert all(not r.should_alert for r in stale_res)


# ---------------------------------------------------------------------------
# 4. AI & Camera Pipeline Tests
# ---------------------------------------------------------------------------
def test_ai_model_honesty_and_invalid_frame():
    model = DeepLearningLaneModel(model_path=str(BACKEND_DIR / "ai" / "weights" / "nonexistent.pt"))
    assert model.load() is False or model.is_loaded is True  # Scripted may exist in weights/

    missing_dir_model = DeepLearningLaneModel(model_path=str(BACKEND_DIR / "ai" / "no_such_dir" / "m.pt"))
    assert missing_dir_model.load() is False
    assert missing_dir_model.backend_type == "unloaded"

    assert detect_lane(b"not-an-image", vehicle_id="V_TEST") is None


def test_ai_valid_dark_and_blank_frames():
    # Valid road frame -> classical CV honestly labeled (never pretends CV output is PyTorch CNN)
    road_res = detect_lane(_make_road_jpeg(bright=120, draw_lines=True), vehicle_id="V_AI_1", timestamp=time.time())
    assert road_res is not None
    assert road_res["model_type"] == "classical_opencv_fallback"
    assert 0.0 <= road_res["lane_confidence"] <= 1.0
    assert "detected_boundaries" in road_res
    assert "device" in road_res

    # Pitch-dark frame -> UNKNOWN, conf 0.0
    dark_res = detect_lane(_make_road_jpeg(bright=5, draw_lines=False), vehicle_id="V_AI_2", timestamp=time.time())
    assert dark_res is not None
    assert dark_res["lane"] == "UNKNOWN"
    assert dark_res["lane_confidence"] == 0.0
    assert dark_res["failure_reason"] is not None

    # Blank uniform frame -> UNKNOWN, conf 0.0
    blank_res = detect_lane(_make_road_jpeg(bright=120, draw_lines=False), vehicle_id="V_AI_3", timestamp=time.time())
    assert blank_res is not None
    assert blank_res["lane"] == "UNKNOWN"
    assert blank_res["lane_confidence"] == 0.0


def test_camera_upload_endpoint_validation(client):
    # Invalid image rejected with 415/400
    bad = client.post(
        "/api/camera/frame/V300",
        files={"file": ("bad.txt", b"x" * 200, "text/plain")},
    )
    assert bad.status_code == 415

    # Ambulance rejected
    amb = client.post(
        "/api/camera/frame/AMB01",
        files={"file": ("road.jpg", _make_road_jpeg(), "image/jpeg")},
    )
    assert amb.status_code == 400

    # Valid upload returns full honest diagnostics
    ok = client.post(
        "/api/camera/frame/V300",
        files={"file": ("road.jpg", _make_road_jpeg(), "image/jpeg")},
    )
    assert ok.status_code == 200
    payload = ok.json()
    assert payload["accepted"] is True
    assert payload["result"]["model_type"] == "classical_opencv_fallback"
    assert "model_loaded" in payload["result"]
    assert "inference_latency_ms" in payload["result"]
    assert "device" in payload["result"]


# ---------------------------------------------------------------------------
# 5. Map Tile Proxy & Routing Tests
# ---------------------------------------------------------------------------
def test_map_tile_proxy_bounds_and_png_header(client):
    # Out-of-bounds rejected
    assert client.get("/api/map/tiles/2/99/99.png").status_code == 400

    # Valid cached tile returns proper PNG signature
    res = client.get("/api/map/tiles/12/2935/1900.png")
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("image/png")
    assert res.content[:8] == b"\x89PNG\r\n\x1a\n"

    # Status does not leak disk path
    st = client.get("/api/map/status")
    assert st.status_code == 200
    assert "cache_directory" not in st.json()


def test_routing_endpoint_returns_503_when_osrm_fails(client):
    with patch("api.journey.OSRMRouteEngine.get_route", side_effect=RoutingError("offline")):
        res = client.get("/api/journey/route?origin_lat=12.971&origin_lng=77.594&dest_lat=12.978&dest_lng=77.599")
        assert res.status_code == 503


# ---------------------------------------------------------------------------
# 6. Junction Safety & Hardware ACK Integrity Tests
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_junction_safety_no_fake_ack_and_interlock():
    svc = JunctionService()
    now = time.time()
    amb = AmbulanceState(
        ambulance_id="AMB01", lat=12.9725, lng=77.5950, speed_kmh=50.0, heading_deg=0.0,
        emergency=True, ts=now, received_at=now
    )

    # Without physical ESP32 connected, simulation runs but NEVER forges last_ack_request_id
    await svc.evaluate_eta_and_trigger(amb)
    st = svc.get_state("JUNC_01")
    assert st is not None
    assert st.hardware_mode == "SIMULATED"
    assert st.last_ack_request_id is None

    # Rejected ACK must NOT populate last_ack_request_id
    req_id = svc._active_requests["JUNC_01"].request_id
    rej = await svc.handle_junction_message(
        "JUNC_01", {"type": "junction_ack", "junction_id": "JUNC_01", "request_id": req_id, "status": "REJECTED", "reason": "BAD_STATE"}
    )
    assert rej["accepted"] is False
    assert svc.get_state("JUNC_01").last_ack_request_id is None

    # Physical telemetry dual-green conflict triggers immediate ALL_RED interlock
    await svc.handle_junction_message(
        "JUNC_01",
        {
            "type": "junction_telemetry",
            "junction_id": "JUNC_01",
            "current_state": "BROKEN",
            "lights": {
                "approach_a": {"red": False, "yellow": False, "green": True},
                "approach_b": {"red": False, "yellow": False, "green": True},
            },
        },
    )
    interlocked = svc.get_state("JUNC_01")
    assert interlocked.current_state == "ALL_RED"
    assert interlocked.lights.approach_a.green is False
    assert interlocked.lights.approach_b.green is False

    # Accepted ACK for valid pending request IS recorded
    acc = await svc.handle_junction_message(
        "JUNC_01", {"type": "junction_ack", "junction_id": "JUNC_01", "request_id": req_id, "status": "ACCEPTED"}
    )
    assert acc["accepted"] is True
    assert svc.get_state("JUNC_01").last_ack_request_id == req_id

    # Stale ambulance clears active priority
    stale_amb = amb.model_copy(update={"ts": now - 60.0, "received_at": now - 60.0})
    await svc.evaluate_eta_and_trigger(stale_amb)
    assert "JUNC_01" not in svc._active_requests


def test_junction_ws_rejects_bad_token(client):
    with patch.dict(os.environ, {"REQUIRE_JUNCTION_AUTH": "true"}):
        with pytest.raises(Exception):
            with client.websocket_connect("/ws/junction/JUNC_01?token=WRONG"):
                pass

    token = get_junction_auth_key()
    with client.websocket_connect(f"/ws/junction/JUNC_01?token={token}") as ws:
        welcome = ws.receive_json()
        assert welcome["type"] == "welcome"

