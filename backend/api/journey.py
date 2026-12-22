"""Lane-Aware Intelligent Emergency Vehicle Alert System
PHASES 3 & 4: Journey REST Router & System Configuration.
"""

from __future__ import annotations

import logging
import os
import socket
from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException, Query, status
from journey_service import get_journey_service
from route_engine import OSRMRouteEngine, RoutingError, RoutePoint
from models import (
    ActiveJourney,
    StartJourneyRequest,
    StopJourneyRequest,
)

logger = logging.getLogger("backend.api.journey")

router = APIRouter(tags=["journey"])


def _get_local_ip() -> str:
    """Determine best-effort LAN IPv4 address for local network access."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(0.5)
        # Does not actually transmit packets: queries OS route table
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


@router.post("/api/journey/start", response_model=ActiveJourney)
async def start_journey(req: StartJourneyRequest) -> ActiveJourney:
    """Start an emergency ambulance journey with origin, destination, and road route."""
    service = get_journey_service()
    journey = service.start_journey(req)

    # Dispatch fleet update immediately so all connected clients see the route
    try:
        from dispatch_service import dispatch_alerts_and_fleet
        await dispatch_alerts_and_fleet(corridor=service.get_active_corridor())
    except Exception as exc:
        logger.warning("Error dispatching fleet after journey start: %s", exc)

    return journey


@router.post("/api/journey/stop")
async def stop_journey(req: StopJourneyRequest) -> Dict[str, Any]:
    """Terminate the active emergency journey and clear corridor alerts."""
    service = get_journey_service()
    result = service.stop_journey(req)

    # Dispatch fleet update to clear road corridor on all client maps
    try:
        from dispatch_service import dispatch_alerts_and_fleet
        await dispatch_alerts_and_fleet(corridor=None)
    except Exception as exc:
        logger.warning("Error dispatching fleet after journey stop: %s", exc)

    return result


@router.get("/api/journey/active")
async def get_active_journey() -> Dict[str, Any]:
    """Return the current active journey or indicate none is running."""
    service = get_journey_service()
    journey = service.get_active_journey()
    if journey is None:
        return {"active": False, "journey": None}
    return {"active": True, "journey": journey.model_dump()}


@router.get("/api/journey/route")
async def calculate_route(
    origin_lat: float = Query(..., ge=-90.0, le=90.0),
    origin_lng: float = Query(..., ge=-180.0, le=180.0),
    dest_lat: float = Query(..., ge=-90.0, le=90.0),
    dest_lng: float = Query(..., ge=-180.0, le=180.0),
) -> Dict[str, Any]:
    """Calculate road-following driving route between origin and destination using OSRM."""
    import asyncio

    osrm_url = os.environ.get("OSRM_BASE_URL", "https://router.project-osrm.org")
    engine = OSRMRouteEngine(base_url=osrm_url, timeout_seconds=3.5)
    try:
        route = await asyncio.to_thread(engine.get_route, origin_lat, origin_lng, dest_lat, dest_lng)
        points = [{"lat": pt.lat, "lng": pt.lng} for pt in route.points]
        return {
            "status": "ok",
            "source": "OSRM",
            "distance_meters": route.distance_m or 0.0,
            "duration_seconds": route.duration_s or 0.0,
            "points": points,
        }
    except RoutingError as exc:
        logger.warning("OSRM online routing failed: %s", exc)
        # Honest error response — do NOT fabricate road-following routes!
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Road routing service unavailable: {exc}",
        )


@router.get("/api/config")
async def get_app_config() -> Dict[str, Any]:
    """Return runtime frontend configuration including OpenStreetMap tile provider and LAN host.

    Secrets like admin PINs are NOT exposed here.
    """
    lan_ip = _get_local_ip()

    return {
        "map_provider": "openstreetmap",
        "tile_url": "/api/map/tiles/{z}/{x}/{y}.png",
        "upstream_tile_url": "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
        "api_key_required": False,
        "attribution": "© OpenStreetMap contributors",
        "routing_service": "osrm",
        "lan_ip": lan_ip,
        "default_ws_url": f"ws://{lan_ip}:8000",
    }
