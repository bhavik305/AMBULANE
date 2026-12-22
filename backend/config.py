"""Centralized configuration for EVAS / AMBULANE backend.

All runtime settings are loaded from environment variables (and optional backend/.env).
Zero developer-specific filesystem paths or hardcoded production credentials.
"""

from __future__ import annotations

import os
import pathlib
from dataclasses import dataclass, field
from typing import List

# Attempt optional .env load
try:
    from dotenv import load_dotenv
    load_dotenv(pathlib.Path(__file__).resolve().parent / ".env")
except ImportError:
    pass


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _parse_cors_origins(raw: str) -> List[str]:
    origins = [o.strip() for o in raw.split(",") if o.strip()]
    return origins or ["*"]


@dataclass(frozen=True)
class Settings:
    host: str = field(default_factory=lambda: os.environ.get("HOST", "0.0.0.0"))
    port: int = field(default_factory=lambda: int(os.environ.get("PORT", "8000")))
    log_level: str = field(default_factory=lambda: os.environ.get("LOG_LEVEL", "info").upper())
    cors_origins: List[str] = field(
        default_factory=lambda: _parse_cors_origins(os.environ.get("CORS_ORIGINS", "*"))
    )
    osrm_base_url: str = field(
        default_factory=lambda: os.environ.get("OSRM_BASE_URL", "https://router.project-osrm.org").rstrip("/")
    )
    osm_timeout_s: float = field(default_factory=lambda: float(os.environ.get("OSM_TIMEOUT", "1.5")))
    map_user_agent: str = field(
        default_factory=lambda: os.environ.get(
            "MAP_USER_AGENT",
            "AMBULANE-EVAS-Emergency-System/2.0 (https://github.com/bhavik305/AMBULANE)",
        )
    )
    stale_telemetry_s: float = field(
        default_factory=lambda: float(os.environ.get("STALE_TELEMETRY_SECONDS", "20.0"))
    )
    require_device_auth: bool = field(default_factory=lambda: _env_bool("REQUIRE_DEVICE_AUTH", True))
    require_junction_auth: bool = field(default_factory=lambda: _env_bool("REQUIRE_JUNCTION_AUTH", False))
    allow_simulation: bool = field(default_factory=lambda: _env_bool("ALLOW_SIMULATION", True))
    tile_cache_dir: pathlib.Path = field(
        default_factory=lambda: pathlib.Path(__file__).resolve().parent / "data" / "tile_cache"
    )
    frontend_dir: pathlib.Path = field(
        default_factory=lambda: pathlib.Path(__file__).resolve().parent.parent / "frontend"
    )

    @property
    def cors_allow_credentials(self) -> bool:
        return "*" not in self.cors_origins


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings

