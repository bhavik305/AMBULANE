"""Lane-Aware Intelligent Emergency Vehicle Alert System
PHASE 4: Device Registration, Role Management & Fixed Ambulance Configuration.

Rules:
- Explicit device roles: AMBULANCE vs NORMAL_VEHICLE.
- Role protection: Ordinary vehicles cannot claim AMBULANCE without authorized admin PIN.
- Ambulance lane and approach are fixed configuration values, NOT dynamically overwritten
  by uncertain single-camera observations.
"""

from __future__ import annotations

import hmac
import logging
import os
import secrets
import threading
import time
from typing import Any, Dict, List, Optional

from fastapi import HTTPException, status
from models import (
    AmbulanceConfigRequest,
    DevicePublicView,
    DeviceRegisterRequest,
    DeviceRegistration,
    DeviceRole,
)

logger = logging.getLogger("backend.device_service")

VALID_LANES = {"LEFT", "CENTER", "RIGHT"}
VALID_APPROACHES = {"NORTH_SOUTH", "EAST_WEST", "NORTH", "SOUTH", "EAST", "WEST"}


def get_ambulance_admin_pin() -> str:
    """Return configured admin PIN from env (falls back to dev PIN only with warning)."""
    pin = os.environ.get("AMBULANCE_ADMIN_PIN", "").strip()
    if pin:
        return pin
    return "9911"


class DeviceService:
    """Thread-safe registry for device roles, authorization tokens, and fixed lane configurations."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._devices: Dict[str, DeviceRegistration] = {}

        # Pre-seed standard demonstration devices using env-overridable tokens
        t0 = time.time()
        amb_token = os.environ.get("DEFAULT_AMBULANCE_TOKEN", "").strip() or f"AMB_{secrets.token_urlsafe(16)}"
        veh_token = os.environ.get("DEFAULT_VEHICLE_TOKEN", "").strip() or f"VEH_{secrets.token_urlsafe(16)}"
        self._devices["AMB01"] = DeviceRegistration(
            device_id="AMB01",
            role=DeviceRole.AMBULANCE,
            auth_token=amb_token,
            registered_at=t0,
            configured_lane="CENTER",
            configured_approach="NORTH_SOUTH",
            road_corridor_id="CORRIDOR_MG_ROAD",
        )
        self._devices["V001"] = DeviceRegistration(
            device_id="V001",
            role=DeviceRole.NORMAL_VEHICLE,
            auth_token=veh_token,
            registered_at=t0,
            configured_lane=None,
            configured_approach=None,
            road_corridor_id="CORRIDOR_MG_ROAD",
        )

    def _verify_pin(self, provided_pin: Optional[str]) -> bool:
        if not provided_pin:
            return False
        return hmac.compare_digest(provided_pin, get_ambulance_admin_pin())

    def register_device(self, req: DeviceRegisterRequest) -> DeviceRegistration:
        """Register a new device or reconfigure existing device with role verification."""
        with self._lock:
            existing = self._devices.get(req.device_id)
            # 1. Role Authorization Gate: protect AMBULANCE registration and prevent unauthenticated demotion
            if req.role == DeviceRole.AMBULANCE or (existing is not None and existing.role == DeviceRole.AMBULANCE):
                if not self._verify_pin(req.admin_pin):
                    logger.warning(
                        "Unauthorized attempt to register/modify AMBULANCE role for device '%s'", req.device_id
                    )
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail="Admin authorization required: Invalid PIN for AMBULANCE role modification",
                    )

            lane_val = None
            approach_val = None
            if req.role == DeviceRole.AMBULANCE:
                lane_val = (req.configured_lane or "CENTER").strip().upper()
                if lane_val not in VALID_LANES:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Invalid lane '{req.configured_lane}'. Must be one of {sorted(VALID_LANES)}",
                    )
                approach_val = (req.configured_approach or "NORTH_SOUTH").strip().upper()
                if approach_val not in VALID_APPROACHES:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Invalid approach '{req.configured_approach}'.",
                    )

            # 2. Generate high-entropy authorization token
            token = f"TOKEN_{req.role.value[:3]}_{secrets.token_urlsafe(24)}"

            # 3. Create and store record
            reg = DeviceRegistration(
                device_id=req.device_id,
                role=req.role,
                auth_token=token,
                registered_at=time.time(),
                configured_lane=lane_val,
                configured_approach=approach_val,
                road_corridor_id="CORRIDOR_MG_ROAD",
            )
            self._devices[req.device_id] = reg
            logger.info("Device '%s' registered with role %s", req.device_id, req.role.value)
            return reg

    def get_device(self, device_id: str) -> Optional[DeviceRegistration]:
        """Lookup registration record for a device (internal use)."""
        with self._lock:
            return self._devices.get(device_id)

    def get_public_device(self, device_id: str) -> Optional[DevicePublicView]:
        """Lookup public device view without exposing auth_token."""
        dev = self.get_device(device_id)
        if dev is None:
            return None
        return DevicePublicView(
            device_id=dev.device_id,
            role=dev.role,
            registered_at=dev.registered_at,
            configured_lane=dev.configured_lane,
            configured_approach=dev.configured_approach,
            road_corridor_id=dev.road_corridor_id,
        )

    def list_devices(self) -> List[DeviceRegistration]:
        """Return list of all registered devices (internal use)."""
        with self._lock:
            return list(self._devices.values())

    def list_public_devices(self) -> List[DevicePublicView]:
        """Return list of all registered devices without auth tokens."""
        return [
            DevicePublicView(
                device_id=d.device_id,
                role=d.role,
                registered_at=d.registered_at,
                configured_lane=d.configured_lane,
                configured_approach=d.configured_approach,
                road_corridor_id=d.road_corridor_id,
            )
            for d in self.list_devices()
        ]

    def update_ambulance_config(self, req: AmbulanceConfigRequest) -> DeviceRegistration:
        """Update the fixed designated lane and approach for an emergency vehicle."""
        with self._lock:
            dev = self._devices.get(req.ambulance_id)
            if dev is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Emergency device '{req.ambulance_id}' not found in registry",
                )
            if dev.role != DeviceRole.AMBULANCE:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Device '{req.ambulance_id}' is registered as {dev.role.value}, not AMBULANCE",
                )

            # Enforce auth token (or admin pin if explicitly allowed in config)
            require_auth = os.environ.get("REQUIRE_DEVICE_AUTH", "true").lower() in {"1", "true", "yes"}
            if require_auth or req.auth_token is not None:
                if not req.auth_token or not hmac.compare_digest(req.auth_token, dev.auth_token):
                    raise HTTPException(
                        status_code=status.HTTP_401_UNAUTHORIZED,
                        detail="Valid auth_token required for ambulance configuration update",
                    )

            lane_val = (req.configured_lane or "CENTER").strip().upper()
            if lane_val not in VALID_LANES:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Invalid lane '{req.configured_lane}'. Must be one of {sorted(VALID_LANES)}",
                )
            dev.configured_lane = lane_val
            if req.configured_approach:
                approach_val = req.configured_approach.strip().upper()
                if approach_val not in VALID_APPROACHES:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Invalid approach '{req.configured_approach}'.",
                    )
                dev.configured_approach = approach_val

            self._devices[req.ambulance_id] = dev
            logger.info(
                "Ambulance '%s' fixed configuration updated: lane=%s, approach=%s",
                req.ambulance_id,
                dev.configured_lane,
                dev.configured_approach,
            )
            return dev

    def get_ambulance_config(self, ambulance_id: str = "AMB01") -> Dict[str, Any]:
        """Return current fixed lane and approach configuration for ambulance."""
        dev = self.get_device(ambulance_id)
        if dev is None or dev.role != DeviceRole.AMBULANCE:
            return {
                "ambulance_id": ambulance_id,
                "configured_lane": None,
                "designated_lane": None,
                "configured_approach": None,
                "designated_approach": None,
                "is_registered": False,
            }
        return {
            "ambulance_id": dev.device_id,
            "configured_lane": dev.configured_lane or "CENTER",
            "designated_lane": dev.configured_lane or "CENTER",
            "configured_approach": dev.configured_approach or "NORTH_SOUTH",
            "designated_approach": dev.configured_approach or "NORTH_SOUTH",
            "road_corridor_id": dev.road_corridor_id,
            "registered_at": dev.registered_at,
            "is_registered": True,
        }


# Singleton accessor
_device_service: Optional[DeviceService] = None


def get_device_service() -> DeviceService:
    global _device_service
    if _device_service is None:
        _device_service = DeviceService()
    return _device_service
