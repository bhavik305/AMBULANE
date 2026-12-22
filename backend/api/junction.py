"""Lane-Aware Intelligent Emergency Vehicle Alert System
Junction Controller WebSocket & REST API Router.
"""

from __future__ import annotations

import json
import logging
import os
import time
from typing import Any, Dict, Optional

from fastapi import APIRouter, Header, HTTPException, Query, WebSocket, WebSocketDisconnect, status
from pydantic import BaseModel, Field

from junction_service import get_junction_service

logger = logging.getLogger("backend.api.junction")

router = APIRouter(tags=["junction"])


def _require_junction_auth() -> bool:
    return os.environ.get("REQUIRE_JUNCTION_AUTH", "false").lower() in {"1", "true", "yes"}


def _allow_simulation() -> bool:
    return os.environ.get("ALLOW_SIMULATION", "true").lower() in {"1", "true", "yes"}


@router.websocket("/ws/junction/{junction_id}")
async def junction_websocket(
    websocket: WebSocket,
    junction_id: str,
    token: Optional[str] = Query(default=None),
):
    """WebSocket endpoint for Junction ESP32 hardware controllers."""
    svc = get_junction_service()

    if not svc.has_junction(junction_id):
        await websocket.close(code=1008, reason="Unknown junction_id")
        return

    # Verify auth token when REQUIRE_JUNCTION_AUTH is enabled or token is provided
    header_token = websocket.headers.get("x-junction-token")
    supplied = token or header_token
    if _require_junction_auth() or supplied is not None:
        if not svc.verify_auth_token(supplied):
            logger.warning("Rejected unauthorized junction WS connection for %s", junction_id)
            await websocket.close(code=1008, reason="Unauthorized")
            return

    await websocket.accept()
    svc.register_socket(junction_id, websocket)

    await websocket.send_json({
        "type": "welcome",
        "junction_id": junction_id,
        "message": "Connected to Lane-Aware Traffic Signal Controller Service",
        "timestamp": time.time(),
    })

    try:
        while True:
            raw = await websocket.receive_text()
            try:
                data = json.loads(raw)
            except json.JSONDecodeError:
                await websocket.send_json({"type": "error", "message": "Invalid JSON"})
                continue
            if not isinstance(data, dict):
                await websocket.send_json({"type": "error", "message": "Message must be a JSON object"})
                continue
            result = await svc.handle_junction_message(junction_id, data)
            if data.get("type") == "junction_ack":
                await websocket.send_json({"type": "ack_receipt", **result})
    except WebSocketDisconnect:
        logger.info("Junction ESP32 %s disconnected", junction_id)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Junction ESP32 %s error: %s", junction_id, exc)
    finally:
        svc.unregister_socket(junction_id, websocket)


@router.get("/api/junction/status")
async def get_all_junctions():
    """Retrieve all junction states, active priorities, and light aspects."""
    svc = get_junction_service()
    return svc.get_all_states()


class ManualPriorityTrigger(BaseModel):
    approach_id: str = "NORTH_SOUTH"
    eta_s: float = Field(default=15.0, gt=0.0, le=300.0)


@router.post("/api/junction/priority/{junction_id}")
async def trigger_manual_priority(junction_id: str, req: ManualPriorityTrigger):
    """Manually issue simulated priority request for bench demonstration (only when ALLOW_SIMULATION=true)."""
    if not _allow_simulation():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Manual simulated priority triggers are disabled in production mode",
        )

    from models import AmbulanceState
    svc = get_junction_service()
    cfg = svc._configs.get(junction_id)
    if not cfg:
        raise HTTPException(status_code=404, detail=f"Unknown junction {junction_id}")

    valid_approaches = (cfg.emergency_approach, cfg.cross_approach, "CLEAR")
    if req.approach_id not in valid_approaches:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid approach_id '{req.approach_id}'. Must be one of {valid_approaches}",
        )

    if req.approach_id == "CLEAR":
        await svc._clear_priority(junction_id, time.time())
        return {
            "status": "priority_cleared",
            "simulated": True,
            "junction_id": junction_id,
            "state": svc.get_state(junction_id),
        }

    sim_amb = AmbulanceState(
        lat=cfg.lat - 0.002,
        lng=cfg.lng,
        speed_kmh=50.0,
        heading_deg=0.0,
        emergency=True,
        ts=time.time(),
        received_at=time.time(),
        ambulance_id="AMB_MANUAL_SIM",
        simulated=True,
    )
    await svc.evaluate_eta_and_trigger(sim_amb)
    return {
        "status": "priority_triggered",
        "simulated": True,
        "junction_id": junction_id,
        "state": svc.get_state(junction_id),
    }


@router.post("/api/junction/report/{junction_id}")
async def report_junction_hardware_state(
    junction_id: str,
    payload: Dict[str, Any],
    x_junction_token: Optional[str] = Header(default=None),
):
    """REST reporting endpoint for junction ESP32 controllers."""
    svc = get_junction_service()
    if not svc.has_junction(junction_id):
        raise HTTPException(status_code=404, detail=f"Unknown junction {junction_id}")

    supplied = x_junction_token or payload.get("auth_token")
    if _require_junction_auth() or supplied is not None:
        if not svc.verify_auth_token(supplied):
            raise HTTPException(status_code=401, detail="Invalid junction authentication token")

    result = await svc.handle_junction_message(junction_id, payload)
    if not result.get("accepted"):
        raise HTTPException(status_code=400, detail=result.get("reason", "rejected"))
    return {"status": "acknowledged", "junction_id": junction_id, **result}


class JunctionConfigUpdate(BaseModel):
    eta_trigger_seconds: Optional[float] = Field(default=None, gt=0.0, le=300.0)
    dist_trigger_meters: Optional[float] = Field(default=None, gt=0.0, le=5000.0)
    emergency_approach: Optional[str] = None


@router.post("/api/junction/config/{junction_id}")
async def update_junction_config(junction_id: str, req: JunctionConfigUpdate):
    """Update configurable priority trigger thresholds."""
    svc = get_junction_service()
    try:
        updated = svc.set_junction_config(
            junction_id,
            eta_trigger_seconds=req.eta_trigger_seconds,
            dist_trigger_meters=req.dist_trigger_meters,
            emergency_approach=req.emergency_approach,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if not updated:
        raise HTTPException(status_code=404, detail=f"Unknown junction {junction_id}")
    return {"status": "ok", "config": updated.model_dump()}
