"""Canonical Health, Status, Inventory & Diagnostics API Router.

Provides the authoritative unified EVAS contract:
- GET /health
- GET /status
- GET /api/devices
- GET /api/vehicles
- GET /api/junctions
- GET /api/diagnostics
"""

from __future__ import annotations

import time
from typing import Any, Dict, List

from fastapi import APIRouter

from device_service import get_device_service
from journey_service import get_journey_service
from junction_service import get_junction_service
from websocket_manager import get_ws_manager

router = APIRouter(tags=["system"])


@router.get("/health")
async def health() -> Dict[str, Any]:
    """Liveness probe."""
    return {"status": "ok", "timestamp": time.time()}


@router.get("/status")
async def system_status() -> Dict[str, Any]:
    """Authoritative system state snapshot (no secrets or credentials exposed)."""
    ws = get_ws_manager()
    junc_svc = get_junction_service()
    j_svc = get_journey_service()
    now = time.time()

    amb = ws.ambulance_state
    amb_dump = None
    amb_status = "DISCONNECTED"
    if amb is not None:
        amb_dump = amb.model_dump()
        is_stale = amb.is_stale(max_age_seconds=20.0, current_time=now)
        amb_dump["is_stale"] = is_stale
        if amb.simulated:
            amb_status = "SIMULATED"
        elif is_stale:
            amb_status = "GPS_STALE"
        else:
            amb_status = "GPS_READY"
    elif ws.ambulance_connected:
        amb_status = "GPS_SEARCHING"

    connected_vehicles = sorted(ws.connected_vehicles())
    vehicle_states: Dict[str, Any] = {}
    for vid, st in ws.all_vehicle_states().items():
        d = st.model_dump()
        d["is_stale"] = st.is_stale(max_age_seconds=20.0, current_time=now)
        d["connected"] = vid in connected_vehicles
        vehicle_states[vid] = d

    active_journey = j_svc.get_active_journey()
    return {
        "status": "online",
        "version": "2.0.0",
        "ambulance_connected": ws.ambulance_connected,
        "ambulance_status": amb_status,
        "ambulance_state": amb_dump,
        "connected_vehicles": connected_vehicles,
        "vehicle_states": vehicle_states,
        "vehicle_count": len(connected_vehicles),
        "active_journey": active_journey.model_dump() if active_journey else None,
        "junctions": junc_svc.get_all_states(),
        "timestamp": now,
    }


@router.get("/api/devices")
async def list_canonical_devices() -> List[Dict[str, Any]]:
    """Canonical device registry endpoint (tokens redacted)."""
    return [d.model_dump() for d in get_device_service().list_public_devices()]


@router.get("/api/vehicles")
async def list_canonical_vehicles() -> Dict[str, Any]:
    """Canonical live participant vehicles snapshot with freshness & connection flags."""
    ws = get_ws_manager()
    connected = ws.connected_vehicles()
    now = time.time()
    out: Dict[str, Any] = {}
    for vid, st in ws.all_vehicle_states().items():
        d = st.model_dump()
        d["connected"] = vid in connected
        d["is_stale"] = st.is_stale(max_age_seconds=20.0, current_time=now)
        d["gps_status"] = (
            "SIMULATED"
            if st.simulated
            else ("GPS_STALE" if d["is_stale"] else "GPS_READY")
        )
        out[vid] = d
    return {
        "count": len(out),
        "connected_count": len(connected),
        "vehicles": out,
        "timestamp": now,
    }


@router.get("/api/junctions")
async def list_canonical_junctions() -> Dict[str, Any]:
    """Canonical junctions state endpoint."""
    return get_junction_service().get_all_states()


@router.get("/api/diagnostics")
async def system_diagnostics() -> Dict[str, Any]:
    """Consolidated real-time diagnostics for backend, map proxy, routing, AI & camera."""
    from api.map import get_map_diagnostics
    from api.routing import get_routing_diagnostics
    from ai.lane_detection import get_lane_model
    from camera_manager import get_camera_manager

    ws = get_ws_manager()
    ml = get_lane_model()
    cam = get_camera_manager()
    return {
        "timestamp": time.time(),
        "websocket": {
            "ambulance_connected": ws.ambulance_connected,
            "connected_vehicles": sorted(ws.connected_vehicles()),
        },
        "map": get_map_diagnostics(),
        "routing": get_routing_diagnostics(),
        "ai": {
            "model_loaded": ml.is_loaded,
            "backend_type": ml.backend_type,
            "device": ml.device,
            "weights_origin": ml.weights_origin,
            "load_error": ml.load_error,
            "authoritative_engine": "classical_opencv_fallback",
        },
        "camera": cam.get_status(),
    }

