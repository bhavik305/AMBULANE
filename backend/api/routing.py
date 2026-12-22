"""Dedicated OSRM Road Routing API & Diagnostics Router.

Endpoints:
- GET /api/route           (real road-following OSRM geometry; HTTP 503 when unavailable)
- GET /api/routing/status  (live routing diagnostics)
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Dict

from fastapi import APIRouter, HTTPException, Query, status

from config import get_settings
from route_engine import OSRMRouteEngine, RoutingError

logger = logging.getLogger("backend.api.routing")

router = APIRouter(tags=["routing"])

_ROUTING_DIAG: Dict[str, Any] = {
    "status": "READY",
    "base_url": get_settings().osrm_base_url,
    "last_route_ok_ts": None,
    "last_route_source": None,
    "last_route_latency_ms": None,
    "last_route_error": None,
    "ok_count": 0,
    "error_count": 0,
}


def get_routing_diagnostics() -> Dict[str, Any]:
    return dict(_ROUTING_DIAG)


@router.get("/api/route")
async def get_road_route(
    origin_lat: float = Query(..., ge=-90.0, le=90.0),
    origin_lng: float = Query(..., ge=-180.0, le=180.0),
    dest_lat: float = Query(..., ge=-90.0, le=90.0),
    dest_lng: float = Query(..., ge=-180.0, le=180.0),
) -> Dict[str, Any]:
    """Calculate a real road-following route using OSRM (never fabricates fake routes)."""
    cfg = get_settings()
    engine = OSRMRouteEngine(base_url=cfg.osrm_base_url, timeout_seconds=4.0)
    t0 = time.time()
    try:
        route = await asyncio.to_thread(engine.get_route, origin_lat, origin_lng, dest_lat, dest_lng)
        latency_ms = round((time.time() - t0) * 1000.0, 1)
        _ROUTING_DIAG.update(
            {
                "status": "ONLINE",
                "base_url": cfg.osrm_base_url,
                "last_route_ok_ts": time.time(),
                "last_route_source": "OSRM",
                "last_route_latency_ms": latency_ms,
                "last_route_error": None,
                "ok_count": _ROUTING_DIAG["ok_count"] + 1,
            }
        )
        return {
            "status": "ok",
            "source": "OSRM",
            "distance_meters": route.distance_m or 0.0,
            "duration_seconds": route.duration_s or 0.0,
            "latency_ms": latency_ms,
            "points": [{"lat": p.lat, "lng": p.lng} for p in route.points],
        }
    except RoutingError as exc:
        latency_ms = round((time.time() - t0) * 1000.0, 1)
        _ROUTING_DIAG.update(
            {
                "status": "OFFLINE",
                "base_url": cfg.osrm_base_url,
                "last_route_latency_ms": latency_ms,
                "last_route_error": str(exc),
                "error_count": _ROUTING_DIAG["error_count"] + 1,
            }
        )
        logger.warning("OSRM route request failed: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"OSRM road routing unavailable: {exc}",
        )


@router.get("/api/routing/status")
async def routing_status() -> Dict[str, Any]:
    return get_routing_diagnostics()

