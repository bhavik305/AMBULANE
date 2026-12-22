"""
Real-time emergency alert and fleet dispatch service.
Integrates matching_engine with WebSocketManager to deliver targeted alerts.
"""

from __future__ import annotations

import logging
import time
from typing import Any, Optional

from matching_engine import MatchingEngine, create_default_matching_engine
from websocket_manager import get_ws_manager

logger = logging.getLogger("backend.dispatch_service")

_matching_engine: Optional[MatchingEngine] = None


def get_matching_engine() -> MatchingEngine:
    global _matching_engine
    if _matching_engine is None:
        _matching_engine = create_default_matching_engine()
    return _matching_engine


def _parse_lane(lane_val: Any) -> Optional[int]:
    """Normalize lane value to 1 (left), 2 (center), 3 (right), or None if unknown."""
    if lane_val is None:
        return None
    s = str(lane_val).strip().upper()
    if s in ("1", "LEFT"):
        return 1
    if s in ("2", "CENTER"):
        return 2
    if s in ("3", "RIGHT"):
        return 3
    return None


async def dispatch_alerts_and_fleet(corridor=None) -> None:
    """Evaluate current ambulance & vehicles state and push alerts / fleet updates."""
    ws_mgr = get_ws_manager()
    amb = ws_mgr.ambulance_state
    now = time.time()

    active_journey_data = None
    try:
        from journey_service import get_journey_service
        j_svc = get_journey_service()
        active_j = j_svc.get_active_journey()
        if active_j:
            active_journey_data = active_j.model_dump()
        if corridor is None:
            corridor = j_svc.get_active_corridor()
    except Exception as exc:
        logger.debug("Journey service lookup error: %s", exc)

    vehicles = list(ws_mgr.all_vehicle_states().values())

    from junction_service import get_junction_service
    junc_svc = get_junction_service()
    if amb is not None:
        await junc_svc.evaluate_eta_and_trigger(amb)
    junctions_data = junc_svc.get_all_states()

    amb_lane_label = "CENTER"
    amb_lane_num = 2
    amb_payload = None
    amb_stale = True

    if amb is not None:
        amb_stale = amb.is_stale(max_age_seconds=20.0)
        try:
            from device_service import get_device_service
            amb_cfg = get_device_service().get_ambulance_config(amb.ambulance_id or "AMB01")
            if amb_cfg.get("configured_lane"):
                amb_lane_label = str(amb_cfg["configured_lane"]).upper()
        except Exception as exc:
            logger.debug("Device service lookup error: %s", exc)
        amb_lane_num = 1 if amb_lane_label == "LEFT" else (3 if amb_lane_label == "RIGHT" else 2)
        amb_payload = {
            "id": amb.ambulance_id or "AMB01",
            "lat": amb.lat,
            "lng": amb.lng,
            "speed_kmh": amb.speed_kmh,
            "heading_deg": amb.heading_deg,
            "emergency": amb.emergency,
            "ts": amb.ts,
            "received_at": amb.received_at,
            "is_stale": amb_stale,
            "simulated": amb.simulated,
            "lane": amb_lane_num,
            "lane_label": amb_lane_label,
        }

    # 1. Broadcast fleet update
    fleet_payload = {
        "type": "fleet_update",
        "timestamp": now,
        "ambulance_connected": ws_mgr.ambulance_connected,
        "ambulance": amb_payload,
        "active_journey": active_journey_data,
        "vehicles": {
            v.vehicle_id: {
                "id": v.vehicle_id,
                "lat": v.lat,
                "lng": v.lng,
                "speed_kmh": v.speed_kmh,
                "heading_deg": v.heading_deg,
                "ts": v.ts,
                "received_at": v.received_at,
                "is_stale": v.is_stale(max_age_seconds=20.0),
                "simulated": v.simulated,
                "lane": _parse_lane(v.lane),
                "lane_label": str(v.lane).upper() if v.lane else "UNKNOWN",
                "lane_confidence": v.lane_confidence,
            }
            for v in vehicles
        },
        "junctions": junctions_data,
    }
    await ws_mgr.broadcast(fleet_payload)

    if not vehicles:
        return

    # If ambulance is missing or stale, send safety clear to all vehicles
    if amb is None or amb_stale:
        reason = "No active ambulance telemetry" if amb is None else "Ambulance telemetry is stale (>20s) — alert suppressed"
        for v in vehicles:
            await ws_mgr.send_to_vehicle(
                v.vehicle_id,
                {
                    "type": "emergency_clear",
                    "to_id": v.vehicle_id,
                    "emergency_state": False,
                    "message": reason,
                    "ambulance_lane": None,
                    "ambulance_lane_label": None,
                    "vehicle_lane": str(v.lane).upper() if v.lane else "UNKNOWN",
                    "lane_conflict": "NONE",
                    "distance": None,
                    "timestamp": now,
                },
            )
        return

    # 2. Evaluate matches via matching engine
    engine = get_matching_engine()
    matches = engine.match_vehicles(amb, vehicles, corridor=corridor, ambulance_lane=amb_lane_label)

    for match in matches:
        v_state = ws_mgr.get_vehicle_state(match.vehicle_id)
        if v_state is None:
            continue

        if amb.emergency and match.should_alert:
            eta = match.time_to_encounter_s
            if match.lane_conflict == "DIRECT_BLOCKING":
                msg_code = "AMBULANCE_APPROACHING_DIRECT_LANE_CONFLICT"
                human_msg = (
                    f"CRITICAL: Emergency vehicle approaching in your lane ({match.ambulance_lane})! "
                    "Safely clear the lane."
                )
            else:
                msg_code = "AMBULANCE_APPROACHING_LANE_UNKNOWN"
                human_msg = (
                    f"CAUTION: Emergency vehicle approaching in corridor at {match.distance_m:.0f}m. "
                    "Lane unconfirmed - stay alert."
                )

            alert_payload = {
                "type": "emergency_alert",
                "to_id": match.vehicle_id,
                "ambulance_id": amb.ambulance_id or "AMB01",
                "ambulance_lat": amb.lat,
                "ambulance_lng": amb.lng,
                "ambulance_lon": amb.lng,  # backward compatibility
                "distance": match.distance_m,
                "eta": int(eta) if eta is not None else None,
                "emergency_state": True,
                "simulated": amb.simulated or v_state.simulated,
                "message_code": msg_code,
                "human_message": human_msg,
                "ambulance_lane": amb_lane_num,
                "ambulance_lane_label": match.ambulance_lane,
                "vehicle_lane": match.vehicle_lane,
                "lane_conflict": match.lane_conflict,
                "relevance_score": match.relevance_score,
                "relevance_reason": match.relevance_reason,
                "timestamp": now,
            }
            await ws_mgr.send_to_vehicle(match.vehicle_id, alert_payload)
            logger.info(
                "Alert dispatched to vehicle %s (dist=%.1fm, conflict=%s)",
                match.vehicle_id,
                match.distance_m,
                match.lane_conflict,
            )
        else:
            clear_payload = {
                "type": "emergency_clear",
                "to_id": match.vehicle_id,
                "emergency_state": False,
                "message": match.relevance_reason or "Path is clear. Normal driving.",
                "ambulance_lane": amb_lane_num,
                "ambulance_lane_label": match.ambulance_lane,
                "vehicle_lane": match.vehicle_lane,
                "lane_conflict": match.lane_conflict,
                "distance": match.distance_m,
                "timestamp": now,
            }
            await ws_mgr.send_to_vehicle(match.vehicle_id, clear_payload)
