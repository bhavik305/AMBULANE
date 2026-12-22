"""Lane-Aware Intelligent Emergency Vehicle Alert System
Junction Traffic Signal Management and ETA-Triggered Priority Service.

Safety & Integrity Guarantees:
- Thread-safe management of junction states, sockets, and priority requests.
- Constant-time auth token verification from environment (`JUNCTION_AUTH_KEY`).
- Strict separation between PHYSICAL_ESP32 hardware ACKs and SIMULATED mode.
  A simulated trigger NEVER populates `last_ack_request_id` as if a real ESP32 acknowledged it.
- Validates inbound `junction_ack` against pending `request_id`, expiry, and status=="ACCEPTED".
- Enforces dual-green safety interlock on BOTH simulated and reported physical telemetry.
- Suppresses and clears priority requests when ambulance telemetry goes stale (>20s).
"""

from __future__ import annotations

import hmac
import logging
import os
import threading
import time
import uuid
from typing import Any, Dict, Optional

from models import (
    AmbulanceState,
    JunctionConfig,
    JunctionLights,
    JunctionState,
    LightAspects,
    SignalPriorityRequest,
)
from route_engine import haversine_distance_m

logger = logging.getLogger("backend.junction_service")

DEFAULT_JUNCTIONS = {
    "JUNC_01": JunctionConfig(
        junction_id="JUNC_01",
        name="MG Road & Brigade Rd Intersection",
        lat=12.9740,
        lng=77.5950,
        emergency_approach="NORTH_SOUTH",
        cross_approach="EAST_WEST",
        eta_trigger_seconds=30.0,
        dist_trigger_meters=450.0,
    )
}


def get_junction_auth_key() -> str:
    """Return junction auth token from environment (dev fallback only for local bench tests)."""
    key = os.environ.get("JUNCTION_AUTH_KEY", "").strip()
    if key:
        return key
    return "EVAS_ESP32_SECURE_TOKEN_2026"


# Backward-compatible module constant (prefer get_junction_auth_key() for live env reloads)
JUNCTION_AUTH_KEY = get_junction_auth_key()


class JunctionService:
    """Manages junction controllers, priority requests, and signal state machines."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._configs: Dict[str, JunctionConfig] = dict(DEFAULT_JUNCTIONS)
        self._states: Dict[str, JunctionState] = {
            jid: JunctionState(
                junction_id=jid,
                connected=False,
                current_state="NORMAL_CYCLE",
                priority_active=False,
                active_approach="NORTH_SOUTH",
                lights=JunctionLights(
                    approach_a=LightAspects(red=False, yellow=False, green=True),
                    approach_b=LightAspects(red=True, yellow=False, green=False),
                ),
                hardware_mode="SIMULATED",
            )
            for jid in self._configs
        }
        self._sockets: Dict[str, Any] = {}
        self._active_requests: Dict[str, SignalPriorityRequest] = {}
        self._last_trigger_ts: Dict[str, float] = {}
        self._sim_priority_start_ts: Dict[str, float] = {}
        self._seen_ack_ids: Dict[str, set[str]] = {}

    def verify_auth_token(self, token: Optional[str]) -> bool:
        if not token:
            return False
        return hmac.compare_digest(token, get_junction_auth_key())

    def has_junction(self, junction_id: str) -> bool:
        with self._lock:
            return junction_id in self._configs

    def register_socket(self, junction_id: str, websocket: Any) -> None:
        """Register active WebSocket from physical junction ESP32."""
        with self._lock:
            self._sockets[junction_id] = websocket
            if junction_id in self._states:
                self._states[junction_id].connected = True
                self._states[junction_id].hardware_mode = "PHYSICAL_ESP32"
        logger.info("Junction %s connected via physical ESP32 WebSocket", junction_id)

    def unregister_socket(self, junction_id: str, websocket: Any) -> None:
        """Remove disconnected junction ESP32 WebSocket and revert to non-connected state."""
        with self._lock:
            if self._sockets.get(junction_id) is websocket:
                del self._sockets[junction_id]
                if junction_id in self._states:
                    self._states[junction_id].connected = False
                    self._states[junction_id].hardware_mode = "SIMULATED"
                    self._states[junction_id].priority_active = False
        logger.info("Junction %s disconnected; hardware_mode reverted to SIMULATED", junction_id)

    def _enforce_interlock(self, jid: str, state: JunctionState) -> None:
        """Ensure conflicting green lights are NEVER represented simultaneously."""
        if state.lights.approach_a.green and state.lights.approach_b.green:
            logger.error("SAFETY INTERLOCK triggered for %s: dual green detected!", jid)
            state.lights.approach_a = LightAspects(red=True, yellow=False, green=False)
            state.lights.approach_b = LightAspects(red=True, yellow=False, green=False)
            state.current_state = "ALL_RED"

    def _refresh_simulated_state(self, jid: str) -> None:
        """Update simulated state when no physical ESP32 is connected."""
        state = self._states.get(jid)
        cfg = self._configs.get(jid)
        if state is None or cfg is None or state.connected:
            return

        start_ts = self._sim_priority_start_ts.get(jid)
        if start_ts is None:
            t_cycle = time.time() % 20.0
            if t_cycle < 9.0:
                state.current_state = "NORMAL_CYCLE"
                state.active_approach = cfg.emergency_approach
                state.lights.approach_a = LightAspects(red=False, yellow=False, green=True)
                state.lights.approach_b = LightAspects(red=True, yellow=False, green=False)
            elif t_cycle < 11.5:
                state.current_state = "NORMAL_CYCLE"
                state.active_approach = cfg.emergency_approach
                state.lights.approach_a = LightAspects(red=False, yellow=True, green=False)
                state.lights.approach_b = LightAspects(red=True, yellow=False, green=False)
            elif t_cycle < 13.0:
                state.current_state = "ALL_RED"
                state.active_approach = "NONE"
                state.lights.approach_a = LightAspects(red=True, yellow=False, green=False)
                state.lights.approach_b = LightAspects(red=True, yellow=False, green=False)
            elif t_cycle < 17.5:
                state.current_state = "NORMAL_CYCLE"
                state.active_approach = cfg.cross_approach
                state.lights.approach_a = LightAspects(red=True, yellow=False, green=False)
                state.lights.approach_b = LightAspects(red=False, yellow=False, green=True)
            elif t_cycle < 19.0:
                state.current_state = "NORMAL_CYCLE"
                state.active_approach = cfg.cross_approach
                state.lights.approach_a = LightAspects(red=True, yellow=False, green=False)
                state.lights.approach_b = LightAspects(red=False, yellow=True, green=False)
            else:
                state.current_state = "ALL_RED"
                state.active_approach = "NONE"
                state.lights.approach_a = LightAspects(red=True, yellow=False, green=False)
                state.lights.approach_b = LightAspects(red=True, yellow=False, green=False)
            return

        elapsed = time.time() - start_ts
        if elapsed < 1.0:
            state.current_state = "PRIORITY_REQUESTED"
            state.priority_active = True
            state.active_approach = cfg.cross_approach
            state.lights.approach_a = LightAspects(red=True, yellow=False, green=False)
            state.lights.approach_b = LightAspects(red=False, yellow=False, green=True)
        elif elapsed < 3.5:
            state.current_state = "YELLOW_TRANSITION"
            state.priority_active = True
            state.active_approach = cfg.cross_approach
            state.lights.approach_a = LightAspects(red=True, yellow=False, green=False)
            state.lights.approach_b = LightAspects(red=False, yellow=True, green=False)
        elif elapsed < 5.0:
            state.current_state = "ALL_RED_CLEARANCE"
            state.priority_active = True
            state.active_approach = "NONE"
            state.lights.approach_a = LightAspects(red=True, yellow=False, green=False)
            state.lights.approach_b = LightAspects(red=True, yellow=False, green=False)
        elif elapsed < 22.0:
            state.current_state = "EMERGENCY_GREEN"
            state.priority_active = True
            state.active_approach = cfg.emergency_approach
            state.lights.approach_a = LightAspects(red=False, yellow=False, green=True)
            state.lights.approach_b = LightAspects(red=True, yellow=False, green=False)
        elif elapsed < 25.0:
            state.current_state = "PRIORITY_RELEASE"
            state.priority_active = True
            state.active_approach = cfg.emergency_approach
            state.lights.approach_a = LightAspects(red=False, yellow=True, green=False)
            state.lights.approach_b = LightAspects(red=True, yellow=False, green=False)
        else:
            self._sim_priority_start_ts.pop(jid, None)
            self._active_requests.pop(jid, None)
            state.priority_active = False
            state.current_state = "NORMAL_CYCLE"
            state.active_approach = cfg.emergency_approach
            state.lights.approach_a = LightAspects(red=False, yellow=False, green=True)
            state.lights.approach_b = LightAspects(red=True, yellow=False, green=False)

        self._enforce_interlock(jid, state)

    def get_state(self, junction_id: str) -> Optional[JunctionState]:
        with self._lock:
            self._refresh_simulated_state(junction_id)
            return self._states.get(junction_id)

    def get_all_states(self) -> Dict[str, Dict[str, Any]]:
        with self._lock:
            for jid in self._configs:
                self._refresh_simulated_state(jid)
            return {jid: st.model_dump() for jid, st in self._states.items()}

    async def send_to_junction(self, junction_id: str, payload: Dict[str, Any]) -> bool:
        """Deliver payload to physical ESP32 if connected."""
        with self._lock:
            ws = self._sockets.get(junction_id)
        if ws is None:
            return False
        try:
            await ws.send_json(payload)
            return True
        except Exception as exc:  # noqa: BLE001
            logger.error("Failed to send to junction %s: %s", junction_id, exc)
            self.unregister_socket(junction_id, ws)
            return False

    async def handle_junction_message(self, junction_id: str, message: Dict[str, Any]) -> Dict[str, Any]:
        """Process incoming status or acknowledgement telemetry from junction ESP32."""
        msg_type = message.get("type")
        with self._lock:
            state = self._states.get(junction_id)
            if state is None:
                return {"accepted": False, "reason": "unknown_junction"}

            # Reject mismatched junction_id if provided in message body
            body_jid = message.get("junction_id")
            if body_jid is not None and body_jid != junction_id:
                logger.warning("Junction ID mismatch: path=%s body=%s", junction_id, body_jid)
                return {"accepted": False, "reason": "junction_id_mismatch"}

            if msg_type == "junction_ack":
                req_id = message.get("request_id")
                ack_status = str(message.get("status", "")).upper()
                if not req_id:
                    return {"accepted": False, "reason": "missing_request_id"}

                seen = self._seen_ack_ids.setdefault(junction_id, set())
                if req_id in seen:
                    return {"accepted": True, "reason": "duplicate_ack"}

                active_req = self._active_requests.get(junction_id)
                now = time.time()
                if active_req is None or active_req.request_id != req_id:
                    logger.warning("Junction %s ACK ignored: unexpected request_id=%s", junction_id, req_id)
                    return {"accepted": False, "reason": "unknown_or_stale_request_id"}
                if now > active_req.expiry_ts:
                    logger.warning("Junction %s ACK ignored: request %s expired", junction_id, req_id)
                    return {"accepted": False, "reason": "request_expired"}

                if ack_status == "ACCEPTED":
                    state.last_ack_request_id = req_id
                    state.last_reported_ts = now
                    seen.add(req_id)
                    logger.info("Junction %s ACCEPTED request %s", junction_id, req_id)
                    return {"accepted": True, "reason": "ack_recorded"}

                logger.warning(
                    "Junction %s REJECTED request %s (reason=%s)",
                    junction_id,
                    req_id,
                    message.get("reason"),
                )
                return {"accepted": False, "reason": f"controller_rejected:{message.get('reason')}"}

            if msg_type == "junction_telemetry":
                state.connected = True
                state.hardware_mode = "PHYSICAL_ESP32"
                state.current_state = str(message.get("current_state", state.current_state))
                state.priority_active = bool(message.get("priority_active", state.priority_active))
                state.active_approach = str(message.get("active_approach", state.active_approach))
                state.last_reported_ts = time.time()

                lights_data = message.get("lights")
                if isinstance(lights_data, dict):
                    try:
                        if isinstance(lights_data.get("approach_a"), dict):
                            state.lights.approach_a = LightAspects(**lights_data["approach_a"])
                        if isinstance(lights_data.get("approach_b"), dict):
                            state.lights.approach_b = LightAspects(**lights_data["approach_b"])
                    except Exception as exc:
                        logger.warning("Malformed lights payload from %s: %s", junction_id, exc)
                self._enforce_interlock(junction_id, state)
                return {"accepted": True, "reason": "telemetry_recorded"}

            return {"accepted": False, "reason": f"unsupported_type:{msg_type}"}

    def set_junction_config(
        self,
        junction_id: str,
        eta_trigger_seconds: Optional[float] = None,
        dist_trigger_meters: Optional[float] = None,
        emergency_approach: Optional[str] = None,
    ) -> Optional[JunctionConfig]:
        with self._lock:
            cfg = self._configs.get(junction_id)
            if cfg is None:
                return None
            if eta_trigger_seconds is not None:
                if eta_trigger_seconds <= 0:
                    raise ValueError("eta_trigger_seconds must be > 0")
                cfg.eta_trigger_seconds = float(eta_trigger_seconds)
            if dist_trigger_meters is not None:
                if dist_trigger_meters <= 0:
                    raise ValueError("dist_trigger_meters must be > 0")
                cfg.dist_trigger_meters = float(dist_trigger_meters)
            if emergency_approach:
                cfg.emergency_approach = emergency_approach.strip().upper()
            self._configs[junction_id] = cfg
            logger.info(
                "Junction %s config updated: eta_trigger=%.1fs, dist_trigger=%.1fm, approach=%s",
                junction_id,
                cfg.eta_trigger_seconds,
                cfg.dist_trigger_meters,
                cfg.emergency_approach,
            )
            return cfg

    async def _clear_priority(self, jid: str, now: float) -> None:
        with self._lock:
            active_req = self._active_requests.pop(jid, None)
            self._sim_priority_start_ts.pop(jid, None)
            st = self._states.get(jid)
            if st:
                st.priority_active = False
        if active_req is not None:
            clear_payload = {
                "type": "priority_clear",
                "request_id": f"CLR_{int(now)}_{uuid.uuid4().hex[:6]}",
                "junction_id": jid,
                "auth_token": get_junction_auth_key(),
                "expiry_ts": now + 15.0,
                "timestamp": now,
            }
            await self.send_to_junction(jid, clear_payload)

    async def evaluate_eta_and_trigger(self, ambulance: AmbulanceState) -> None:
        """Evaluate ambulance position/speed against all junctions and trigger priority safely."""
        now = time.time()

        # Stale telemetry gate: suppress AND clear active priorities for safety
        if ambulance.is_stale(max_age_seconds=20.0, current_time=now):
            logger.warning("Ambulance telemetry is STALE (>20s); priority suppressed & cleared.")
            for jid in list(self._configs.keys()):
                if jid in self._active_requests:
                    await self._clear_priority(jid, now)
            return

        for jid, cfg in list(self._configs.items()):
            dist_m = haversine_distance_m(ambulance.lat, ambulance.lng, cfg.lat, cfg.lng)
            # Do NOT fabricate 45 km/h when ambulance is stationary
            if ambulance.speed_kmh is None or ambulance.speed_kmh < 1.0:
                eta_s: Optional[float] = None
            else:
                eta_s = round(dist_m / (ambulance.speed_kmh / 3.6), 1)

            in_range = dist_m <= cfg.dist_trigger_meters
            eta_triggered = (eta_s is not None) and (eta_s <= cfg.eta_trigger_seconds)
            should_trigger = ambulance.emergency and in_range and eta_triggered

            with self._lock:
                active_req = self._active_requests.get(jid)
                last_trig = self._last_trigger_ts.get(jid, 0.0)

            if should_trigger:
                # Strict duplicate protection covering the entire active expiry window
                if active_req is not None and now < active_req.expiry_ts:
                    continue
                if (now - last_trig) < 15.0:
                    continue

                req_id = f"REQ_{int(now)}_{uuid.uuid4().hex[:8]}"
                expiry = now + 25.0
                req = SignalPriorityRequest(
                    request_id=req_id,
                    junction_id=jid,
                    approach_id=cfg.emergency_approach,
                    ambulance_id=ambulance.ambulance_id or "AMB01",
                    eta_s=eta_s or 0.0,
                    expiry_ts=expiry,
                    auth_token=get_junction_auth_key(),
                    timestamp=now,
                )

                with self._lock:
                    self._active_requests[jid] = req
                    self._last_trigger_ts[jid] = now

                logger.info(
                    "TRIGGER SIGNAL PRIORITY: Junction %s (Dist=%.1fm, ETA=%.1fs, ReqID=%s)",
                    jid,
                    dist_m,
                    eta_s or 0.0,
                    req_id,
                )

                sent = await self.send_to_junction(jid, req.model_dump())
                if not sent:
                    # Physical ESP32 not connected -> run simulation ONLY; NEVER forge last_ack_request_id!
                    with self._lock:
                        self._sim_priority_start_ts[jid] = now
                        st = self._states.get(jid)
                        if st:
                            st.priority_active = True
                            st.hardware_mode = "SIMULATED"

            elif not ambulance.emergency or dist_m > (cfg.dist_trigger_meters + 100.0):
                if active_req is not None:
                    await self._clear_priority(jid, now)


_junction_service: Optional[JunctionService] = None


def get_junction_service() -> JunctionService:
    global _junction_service
    if _junction_service is None:
        _junction_service = JunctionService()
    return _junction_service
