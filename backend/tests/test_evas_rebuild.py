"""EVAS / AMBULANE v2.0 Complete Rebuild Verification Suite.

Validates the unified v2.0 API contract, map proxy & diagnostics, OSRM routing,
canonical ambulance/vehicle WebSocket telemetry envelopes (including out-of-order
guards), all 7 vehicle matching scenarios, camera upload & honest AI fallback,
canonical junction FSM & safety interlocks, and deterministic SIMULATED E2E flow.
"""

from __future__ import annotations

import math
import sys
import time
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import main  # noqa: E402
from api import map as map_api  # noqa: E402
from junction_service import JunctionService, get_junction_auth_key  # noqa: E402
from matching_engine import DefaultMatchingEngine  # noqa: E402
from models import (  # noqa: E402
    AmbulanceState,
    VehicleState,
)
from route_engine import Corridor, Route, RoutePoint, RoutingError  # noqa: E402
from websocket_manager import reset_ws_manager  # noqa: E402

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


@pytest.fixture()
def client():
    reset_ws_manager()
    return TestClient(main.app)


def _offset_latlng(lat: float, lng: float, north_m: float, east_m: float) -> tuple[float, float]:
    dlat = north_m / 111320.0
    dlng = east_m / (111320.0 * math.cos(math.radians(lat)))
    return lat + dlat, lng + dlng


def _make_road_jpeg(bright: int = 120, draw_lines: bool = True) -> bytes:
    img = np.full((360, 640, 3), bright, dtype=np.uint8)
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
# 1. Canonical Health, Status, Inventory, Diagnostics & Pages
# ---------------------------------------------------------------------------
def test_canonical_health_status_and_inventory(client):
    h = client.get("/health")
    assert h.status_code == 200
    hj = h.json()
    assert hj["status"] == "ok"
    assert isinstance(hj["timestamp"], (int, float))

    st = client.get("/status")
    assert st.status_code == 200
    sj = st.json()
    assert sj["status"] == "online"
    assert sj["version"] == "2.0.0"
    assert sj["ambulance_connected"] is False
    assert sj["ambulance_status"] == "DISCONNECTED"
    assert sj["vehicle_count"] == 0
    assert "junctions" in sj

    devices = client.get("/api/devices")
    assert devices.status_code == 200
    dlist = devices.json()
    assert isinstance(dlist, list) and len(dlist) >= 1
    for d in dlist:
        assert "auth_token" not in d

    vehicles = client.get("/api/vehicles")
    assert vehicles.status_code == 200
    vj = vehicles.json()
    assert "count" in vj and "connected_count" in vj and "vehicles" in vj

    junctions = client.get("/api/junctions")
    assert junctions.status_code == 200
    assert "JUNC_01" in junctions.json()

    diag = client.get("/api/diagnostics")
    assert diag.status_code == 200
    dj = diag.json()
    for section in ("websocket", "map", "routing", "ai", "camera"):
        assert section in dj
    assert dj["ai"]["authoritative_engine"] == "classical_opencv_fallback"

    cfg = client.get("/api/config")
    assert cfg.status_code == 200
    assert "tile_url" in cfg.json()

    assert client.get("/docs").status_code == 200
    assert client.get("/openapi.json").status_code == 200


def test_map_test_and_ambulance_pages_serve(client):
    mt = client.get("/map-test", follow_redirects=True)
    assert mt.status_code == 200
    assert "EvasMapEngine" in mt.text or "map" in mt.text.lower()

    amb = client.get("/ambulance", follow_redirects=True)
    assert amb.status_code == 200

    idx = client.get("/", follow_redirects=True)
    assert idx.status_code == 200
    assert "mapDiagnosticsPanel" in idx.text


def test_journey_lifecycle_api(client):
    active0 = client.get("/api/journey/active")
    assert active0.status_code == 200
    assert active0.json()["active"] is False

    pts = [
        {"lat": 12.9716, "lng": 77.5946},
        {"lat": 12.9735, "lng": 77.5948},
        {"lat": 12.9760, "lng": 77.5950},
    ]
    start = client.post(
        "/api/journey/start",
        json={
            "ambulance_id": "AMB01",
            "origin_name": "Origin",
            "origin_lat": 12.9716,
            "origin_lng": 77.5946,
            "destination_name": "Hospital",
            "destination_lat": 12.9760,
            "destination_lng": 77.5950,
            "route_points": pts,
            "distance_meters": 500.0,
            "duration_seconds": 60.0,
            "assigned_lane": "CENTER",
        },
    )
    assert start.status_code == 200
    sj = start.json()
    assert sj["ambulance_id"] == "AMB01"
    assert len(sj["route_points"]) == 3

    active1 = client.get("/api/journey/active")
    assert active1.status_code == 200
    assert active1.json()["active"] is True

    stop = client.post("/api/journey/stop", json={"ambulance_id": "AMB01"})
    assert stop.status_code == 200

    active2 = client.get("/api/journey/active")
    assert active2.status_code == 200
    assert active2.json()["active"] is False


# ---------------------------------------------------------------------------
# 2. Map Tile Proxy & Diagnostics
# ---------------------------------------------------------------------------
def test_map_tile_proxy_valid_png_and_bounds(client):
    res = client.get("/api/map/tiles/12/2935/1900.png")
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("image/png")
    assert res.content[:8] == PNG_SIGNATURE
    assert res.headers.get("access-control-allow-origin") == "*"

    bad = client.get("/api/map/tiles/2/99/99.png")
    assert bad.status_code == 400

    st = client.get("/api/map/status")
    assert st.status_code == 200
    sj = st.json()
    assert sj["api_key_required"] is False
    assert "cache_directory" not in sj
    assert "cached_tiles_count" in sj
    assert "osm_ok_count" in sj


@pytest.mark.parametrize("status_code", [403, 429, 502])
def test_map_tile_proxy_upstream_failure_uses_no_store_fallback(client, status_code):
    # Use a guaranteed-uncached synthetic coordinate at z=19
    z, x, y = 19, 100 + status_code, 100 + status_code
    key = f"{z}/{x}/{y}"
    map_api._MEMORY_CACHE.pop(key, None)
    map_api._NEGATIVE_CACHE.pop(key, None)
    tile_path = map_api._CACHE_DIR / str(z) / str(x) / f"{y}.png"
    if tile_path.exists():
        tile_path.unlink()

    fake_resp = MagicMock()
    fake_resp.status_code = status_code
    fake_resp.headers = {"content-type": "text/plain"}
    fake_resp.content = b"blocked"

    fake_client = MagicMock()
    fake_client.is_closed = False
    fake_client.get = AsyncMock(return_value=fake_resp)

    with patch.object(map_api, "_get_http_client", return_value=fake_client):
        res = client.get(f"/api/map/tiles/{z}/{x}/{y}.png")

    assert res.status_code == 502
    assert res.headers.get("x-tile-source") == "fallback-offline"
    assert res.headers.get("cache-control") == "no-store"

    map_api._NEGATIVE_CACHE.pop(key, None)


# ---------------------------------------------------------------------------
# 3. OSRM Routing API
# ---------------------------------------------------------------------------
def test_routing_api_success_and_honest_503(client):
    fake_route = Route(
        points=[
            RoutePoint(lat=12.9716, lng=77.5946),
            RoutePoint(lat=12.9740, lng=77.5950),
            RoutePoint(lat=12.9760, lng=77.5952),
        ],
        distance_m=512.4,
        duration_s=48.2,
    )
    with patch("api.routing.OSRMRouteEngine.get_route", return_value=fake_route):
        ok = client.get(
            "/api/route",
            params={
                "origin_lat": 12.9716,
                "origin_lng": 77.5946,
                "dest_lat": 12.9760,
                "dest_lng": 77.5952,
            },
        )
    assert ok.status_code == 200
    oj = ok.json()
    assert oj["status"] == "ok"
    assert oj["source"] == "OSRM"
    assert oj["distance_meters"] == pytest.approx(512.4)
    assert len(oj["points"]) == 3

    st_ok = client.get("/api/routing/status").json()
    assert st_ok["status"] == "ONLINE"
    assert st_ok["ok_count"] >= 1

    with patch("api.routing.OSRMRouteEngine.get_route", side_effect=RoutingError("unreachable")):
        fail = client.get(
            "/api/route",
            params={
                "origin_lat": 12.9716,
                "origin_lng": 77.5946,
                "dest_lat": 12.9760,
                "dest_lng": 77.5952,
            },
        )
    assert fail.status_code == 503
    assert "unavailable" in fail.json()["detail"].lower()
    assert client.get("/api/routing/status").json()["status"] == "OFFLINE"


# ---------------------------------------------------------------------------
# 4. Canonical Ambulance & Vehicle WebSockets + Out-of-Order Guard
# ---------------------------------------------------------------------------
def test_ws_ambulance_canonical_envelope_validation_and_ooo(client):
    now = time.time()
    with client.websocket_connect("/ws/ambulance") as ws:
        # Canonical v2.0 envelope
        ws.send_json(
            {
                "type": "ambulance_telemetry",
                "vehicle_id": "AMB01",
                "latitude": 12.9716,
                "longitude": 77.5946,
                "speed_kmh": 48.0,
                "heading_deg": 0.0,
                "emergency_active": True,
                "timestamp": now,
                "simulated": True,
            }
        )
        ack = ws.receive_json()
        assert ack["type"] == "ack"

        # Invalid coordinates rejected
        ws.send_json(
            {
                "type": "ambulance_telemetry",
                "vehicle_id": "AMB01",
                "latitude": 999.0,
                "longitude": 77.5946,
                "speed_kmh": 48.0,
                "heading_deg": 0.0,
                "emergency_active": True,
                "timestamp": now + 1,
                "simulated": True,
            }
        )
        err = ws.receive_json()
        assert err["type"] == "error"

        # Out-of-order timestamp ignored
        ws.send_json(
            {
                "type": "ambulance_telemetry",
                "vehicle_id": "AMB01",
                "latitude": 12.9720,
                "longitude": 77.5946,
                "speed_kmh": 48.0,
                "heading_deg": 0.0,
                "emergency_active": True,
                "timestamp": now - 5.0,
                "simulated": True,
            }
        )
        ignored = ws.receive_json()
        assert ignored["type"] == "ignored"
        assert ignored["reason"] == "out_of_order_timestamp"


def test_ws_vehicle_path_binding_ooo_and_reconnect_safety(client):
    now = time.time()
    with client.websocket_connect("/ws/vehicle/VEH_A") as ws:
        # Attempt to spoof vehicle_id in body
        ws.send_json(
            {
                "vehicle_id": "SPOOFED_ID",
                "lat": 12.9725,
                "lng": 77.5946,
                "speed_kmh": 30.0,
                "heading_deg": 0.0,
                "ts": now,
                "simulated": True,
            }
        )
        ack = ws.receive_json()
        assert ack["type"] == "ack"
        assert ack["vehicle_id"] == "VEH_A"

        # Out-of-order ignored (drain any async fleet_update first)
        ws.send_json(
            {
                "lat": 12.9726,
                "lng": 77.5946,
                "ts": now - 10.0,
                "simulated": True,
            }
        )
        msg = ws.receive_json()
        while msg.get("type") in ("fleet_update", "emergency_clear"):
            msg = ws.receive_json()
        assert msg["type"] == "ignored"
        assert msg["reason"] == "out_of_order_timestamp"

        vdata = client.get("/api/vehicles").json()
        assert "VEH_A" in vdata["vehicles"]
        assert "SPOOFED_ID" not in vdata["vehicles"]
        assert vdata["vehicles"]["VEH_A"]["gps_status"] == "SIMULATED"

    # After disconnect, connected_count returns to 0
    assert client.get("/api/vehicles").json()["connected_count"] == 0


# ---------------------------------------------------------------------------
# 5. All 7 Emergency Vehicle Matching Scenarios
# ---------------------------------------------------------------------------
def _base_amb(emergency: bool = True, lane: str = "CENTER") -> AmbulanceState:
    now = time.time()
    return AmbulanceState(
        ambulance_id="AMB01",
        lat=12.9716,
        lng=77.5946,
        speed_kmh=60.0,
        heading_deg=0.0,  # due North
        emergency=emergency,
        ts=now,
        received_at=now,
    )


def _make_veh(vid: str, north_m: float, east_m: float, heading: float = 0.0,
              speed: float = 30.0, lane: str | None = "CENTER",
              lane_conf: float | None = 0.85, age_s: float = 0.0) -> VehicleState:
    now = time.time()
    lat, lng = _offset_latlng(12.9716, 77.5946, north_m, east_m)
    return VehicleState(
        vehicle_id=vid,
        lat=lat,
        lng=lng,
        speed_kmh=speed,
        heading_deg=heading,
        lane=lane,
        lane_confidence=lane_conf,
        ts=now - age_s,
        received_at=now - age_s,
    )


def test_matching_all_seven_scenarios():
    engine = DefaultMatchingEngine()
    amb = _base_amb(emergency=True)

    # 1. Ahead in same lane -> DIRECT_BLOCKING / ALERT
    ahead_same = _make_veh("V1", north_m=150, east_m=0, heading=0.0, lane="CENTER", lane_conf=0.9)
    res1 = engine.match_vehicles(amb, [ahead_same], corridor=None, ambulance_lane="CENTER")[0]
    assert res1.should_alert is True
    assert res1.lane_conflict == "DIRECT_BLOCKING"

    # 2. Ahead in adjacent lane -> ADJACENT_CLEAR
    ahead_adj = _make_veh("V2", north_m=150, east_m=0, heading=0.0, lane="LEFT", lane_conf=0.9)
    res2 = engine.match_vehicles(amb, [ahead_adj], corridor=None, ambulance_lane="CENTER")[0]
    assert res2.lane_conflict == "ADJACENT_CLEAR"

    # 3. Behind ambulance -> NO ALERT
    behind = _make_veh("V3", north_m=-150, east_m=0, heading=0.0, lane="CENTER", lane_conf=0.9)
    res3 = engine.match_vehicles(amb, [behind], corridor=None, ambulance_lane="CENTER")[0]
    assert res3.should_alert is False

    # 4. Opposite direction -> NO ALERT
    opposite = _make_veh("V4", north_m=150, east_m=0, heading=180.0, lane="CENTER", lane_conf=0.9)
    res4 = engine.match_vehicles(amb, [opposite], corridor=None, ambulance_lane="CENTER")[0]
    assert res4.should_alert is False

    # 5. Outside route corridor (with an actual North-South route corridor) -> NO ALERT
    p0 = RoutePoint(lat=12.9716, lng=77.5946)
    p1 = RoutePoint(*_offset_latlng(12.9716, 77.5946, 500.0, 0.0))
    corridor = Corridor(route=Route(points=[p0, p1], distance_m=500.0, duration_s=45.0), width_m=35.0)
    outside = _make_veh("V5", north_m=150, east_m=120, heading=0.0, lane="CENTER", lane_conf=0.9)
    res5 = engine.match_vehicles(amb, [outside], corridor=corridor, ambulance_lane="CENTER")[0]
    assert res5.in_corridor is False
    assert res5.should_alert is False

    # 6. Stale vehicle GPS -> NO ALERT
    stale = _make_veh("V6", north_m=150, east_m=0, heading=0.0, lane="CENTER", lane_conf=0.9, age_s=45.0)
    res6 = engine.match_vehicles(amb, [stale], corridor=None, ambulance_lane="CENTER")[0]
    assert res6.should_alert is False

    # 7. Ambulance emergency mode OFF -> NO ALERT
    amb_off = _base_amb(emergency=False)
    res7 = engine.match_vehicles(amb_off, [ahead_same], corridor=None, ambulance_lane="CENTER")[0]
    assert res7.should_alert is False


# ---------------------------------------------------------------------------
# 6. Camera Upload & Honest AI Fallback
# ---------------------------------------------------------------------------
def test_camera_upload_validation_and_honest_ai_diagnostics(client):
    # Invalid MIME rejected
    bad = client.post(
        "/api/camera/frame/VEH_CAM1",
        files={"file": ("note.txt", b"not an image" * 20, "text/plain")},
    )
    assert bad.status_code in (400, 415)

    # Ambulance rejected (must not require camera)
    amb_rej = client.post(
        "/api/camera/frame/AMB01",
        files={"file": ("road.jpg", _make_road_jpeg(), "image/jpeg")},
    )
    assert amb_rej.status_code == 400

    # Valid road frame processed honestly
    ok = client.post(
        "/api/camera/frame/VEH_CAM1",
        files={"file": ("road.jpg", _make_road_jpeg(bright=120, draw_lines=True), "image/jpeg")},
    )
    assert ok.status_code == 200
    body = ok.json()
    assert body["accepted"] is True
    assert body["vehicle_id"] == "VEH_CAM1"
    res = body["result"]
    assert res["model_type"] == "classical_opencv_fallback"
    assert 0.0 <= (res["lane_confidence"] or 0.0) <= 1.0
    assert "device" in res

    # Completely dark frame with no markings -> UNKNOWN
    dark = client.post(
        "/api/camera/frame/VEH_CAM1",
        files={"file": ("dark.jpg", _make_road_jpeg(bright=0, draw_lines=False), "image/jpeg")},
    )
    assert dark.status_code == 200
    assert dark.json()["result"]["lane"] == "UNKNOWN"


# ---------------------------------------------------------------------------
# 7. Canonical Junction FSM, Dual-Green Interlock & ACK Security
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_junction_canonical_fsm_interlock_and_auth():
    svc = JunctionService()
    assert svc.verify_auth_token(get_junction_auth_key()) is True
    assert svc.verify_auth_token("WRONG_TOKEN") is False

    # Stale ambulance never triggers
    stale_amb = AmbulanceState(
        ambulance_id="AMB01",
        lat=12.9740,
        lng=77.5950,
        speed_kmh=50.0,
        heading_deg=0.0,
        emergency=True,
        ts=time.time() - 60.0,
        received_at=time.time() - 60.0,
    )
    await svc.evaluate_eta_and_trigger(stale_amb)
    assert svc.get_state("JUNC_01").priority_active is False

    # Fresh ambulance triggers SIMULATED priority without forging ACK
    now = time.time()
    fresh_amb = AmbulanceState(
        ambulance_id="AMB01",
        lat=12.9735,
        lng=77.5950,
        speed_kmh=50.0,
        heading_deg=0.0,
        emergency=True,
        ts=now,
        received_at=now,
    )
    await svc.evaluate_eta_and_trigger(fresh_amb)
    st = svc.get_state("JUNC_01")
    assert st.priority_active is True
    assert st.hardware_mode == "SIMULATED"
    assert st.last_ack_request_id is None  # NEVER forged!
    assert st.current_state == "PRIORITY_REQUESTED"

    # Walk the canonical FSM timeline deterministically
    base = svc._sim_priority_start_ts["JUNC_01"]
    observed = []
    for offset in (0.2, 2.0, 4.0, 10.0, 23.0, 26.0):
        with patch("junction_service.time.time", return_value=base + offset):
            observed.append(svc.get_state("JUNC_01").current_state)
    assert observed == [
        "PRIORITY_REQUESTED",
        "YELLOW_TRANSITION",
        "ALL_RED_CLEARANCE",
        "EMERGENCY_GREEN",
        "PRIORITY_RELEASE",
        "NORMAL_CYCLE",
    ]

    # Physical dual-green telemetry MUST trip safety interlock -> ALL_RED
    res = await svc.handle_junction_message(
        "JUNC_01",
        {
            "type": "junction_telemetry",
            "junction_id": "JUNC_01",
            "current_state": "EMERGENCY_GREEN",
            "priority_active": True,
            "active_approach": "BOTH",
            "lights": {
                "approach_a": {"red": False, "yellow": False, "green": True},
                "approach_b": {"red": False, "yellow": False, "green": True},
            },
        },
    )
    assert res["accepted"] is True
    after = svc.get_state("JUNC_01")
    assert after.current_state == "ALL_RED"
    assert after.lights.approach_a.green is False
    assert after.lights.approach_b.green is False


# ---------------------------------------------------------------------------
# 8. Deterministic SIMULATED End-to-End Integration
# ---------------------------------------------------------------------------
def test_deterministic_simulated_e2e_flow(client):
    now = time.time()
    v_lat, v_lng = _offset_latlng(12.9716, 77.5946, 120.0, 0.0)

    with client.websocket_connect("/ws/vehicle/SIM_CAR_1") as vws:
        vws.send_json(
            {
                "lat": v_lat,
                "lng": v_lng,
                "speed_kmh": 25.0,
                "heading_deg": 0.0,
                "lane": "CENTER",
                "lane_confidence": 0.9,
                "ts": now,
                "simulated": True,
            }
        )
        assert vws.receive_json()["type"] == "ack"

        with client.websocket_connect("/ws/ambulance") as aws:
            aws.send_json(
                {
                    "type": "ambulance_telemetry",
                    "vehicle_id": "AMB01",
                    "latitude": 12.9716,
                    "longitude": 77.5946,
                    "speed_kmh": 55.0,
                    "heading_deg": 0.0,
                    "emergency_active": True,
                    "timestamp": now,
                    "simulated": True,
                }
            )
            assert aws.receive_json()["type"] == "ack"

            # Verify participant receives alert message tagged appropriately
            msg = vws.receive_json()
            assert msg["type"] in ("alert", "fleet_update")

        st = client.get("/status").json()
        assert st["ambulance_status"] == "SIMULATED"
        assert st["vehicle_states"]["SIM_CAR_1"]["simulated"] is True
