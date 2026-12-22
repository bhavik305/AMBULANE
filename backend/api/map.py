"""EVAS / AMBULANE — Rebuilt Map Tile Proxy & Live Diagnostics.

Endpoints:
- GET  /api/map/tiles/{z}/{x}/{y}.png  (also HEAD, OPTIONS)
- GET  /api/map/status                 (live cache + upstream diagnostics)
- GET  /api/map/probe                  (active upstream reachability check)
"""

from __future__ import annotations

import asyncio
from collections import OrderedDict
import io
import logging
import time
from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException, Path, Response, status
import httpx

from config import get_settings

logger = logging.getLogger("backend.api.map")

router = APIRouter(prefix="/api/map", tags=["map"])

_SETTINGS = get_settings()
_CACHE_DIR = _SETTINGS.tile_cache_dir
_CACHE_DIR.mkdir(parents=True, exist_ok=True)

_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_MAX_MEMORY_CACHE = 600
_MEMORY_CACHE: OrderedDict[str, bytes] = OrderedDict()

_NEGATIVE_CACHE_TTL_S = 30.0
_NEGATIVE_CACHE: Dict[str, float] = {}

_OSM_TILE_URL = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
_CARTO_TILE_URL = "https://{sub}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}.png"

_HTTP_CLIENT: Optional[httpx.AsyncClient] = None
_FALLBACK_TILE_BYTES: Optional[bytes] = None

# Live diagnostics state (updated on every real request)
_DIAG: Dict[str, Any] = {
    "last_tile_ok_ts": None,
    "last_tile_source": None,
    "last_tile_error": None,
    "last_tile_status": None,
    "osm_ok_count": 0,
    "carto_ok_count": 0,
    "cache_hit_count": 0,
    "error_count": 0,
}


def _get_http_client() -> httpx.AsyncClient:
    global _HTTP_CLIENT
    if _HTTP_CLIENT is None or _HTTP_CLIENT.is_closed:
        _HTTP_CLIENT = httpx.AsyncClient(
            timeout=httpx.Timeout(4.5, connect=2.5),
            follow_redirects=True,
            limits=httpx.Limits(max_connections=24, max_keepalive_connections=12),
        )
    return _HTTP_CLIENT


def _is_valid_png(data: bytes) -> bool:
    return len(data) >= 67 and data[:8] == _PNG_SIGNATURE


def _get_fallback_tile() -> bytes:
    """Clean 256x256 dark grid PNG returned with no-store when offline."""
    global _FALLBACK_TILE_BYTES
    if _FALLBACK_TILE_BYTES is not None:
        return _FALLBACK_TILE_BYTES
    try:
        from PIL import Image, ImageDraw

        img = Image.new("RGBA", (256, 256), (18, 18, 22, 255))
        draw = ImageDraw.Draw(img)
        draw.rectangle([0, 0, 255, 255], outline=(42, 42, 52, 255), width=1)
        draw.line([(0, 128), (255, 128)], fill=(28, 28, 36, 255), width=1)
        draw.line([(128, 0), (128, 255)], fill=(28, 28, 36, 255), width=1)
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        _FALLBACK_TILE_BYTES = buf.getvalue()
    except Exception:
        _FALLBACK_TILE_BYTES = (
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
            b"\x08\x06\x00\x00\x00\x1f\x15c4\x00\x00\x00\rIDATx\x9cc\x18\x18\x18"
            b"\x18\x00\x00\x00\x05\x00\x01\x15\x84\x8e\x12\x00\x00\x00\x00IEND\xaeB`\x82"
        )
    return _FALLBACK_TILE_BYTES


def _add_to_mem_cache(key: str, data: bytes) -> None:
    if key in _MEMORY_CACHE:
        _MEMORY_CACHE.move_to_end(key)
    _MEMORY_CACHE[key] = data
    if len(_MEMORY_CACHE) > _MAX_MEMORY_CACHE:
        _MEMORY_CACHE.popitem(last=False)


def _read_disk_tile(tile_path) -> Optional[bytes]:
    if not tile_path.exists():
        return None
    try:
        data = tile_path.read_bytes()
        if _is_valid_png(data):
            return data
    except OSError:
        pass
    return None


def _write_disk_tile(tile_path, data: bytes) -> None:
    try:
        tile_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = tile_path.with_suffix(".png.tmp")
        tmp.write_bytes(data)
        tmp.replace(tile_path)
    except OSError as exc:
        logger.warning("Tile disk cache write failed (%s): %s", tile_path.name, exc)


def _count_disk_tiles() -> tuple[int, int]:
    count, total = 0, 0
    try:
        if _CACHE_DIR.exists():
            for p in _CACHE_DIR.rglob("*.png"):
                count += 1
                total += p.stat().st_size
    except OSError:
        pass
    return count, total


def get_map_diagnostics() -> Dict[str, Any]:
    count, total = _count_disk_tiles()
    if _DIAG["last_tile_ok_ts"] is not None:
        server_state = "ONLINE"
    elif _DIAG["error_count"] > 0:
        server_state = "DEGRADED"
    else:
        server_state = "READY"
    return {
        "status": server_state,
        "provider": "OpenStreetMap + CartoDB Voyager Failover (Backend Proxy)",
        "api_key_required": False,
        "endpoint_template": "/api/map/tiles/{z}/{x}/{y}.png",
        "cached_tiles_count": count,
        "cache_size_bytes": total,
        "memory_cached_tiles": len(_MEMORY_CACHE),
        "negative_cache_entries": len(_NEGATIVE_CACHE),
        **_DIAG,
    }


async def _fetch_upstream_tile(z: int, x: int, y: int) -> tuple[Optional[bytes], str, int, Optional[str]]:
    """Fetch tile from OSM primary, falling back to CartoDB Voyager on 403/404/429/5xx/error."""
    client = _get_http_client()
    ua = get_settings().map_user_agent

    # 1. OpenStreetMap primary
    last_status = 0
    last_err: Optional[str] = None
    try:
        resp = await client.get(
            _OSM_TILE_URL.format(z=z, x=x, y=y),
            headers={
                "User-Agent": ua,
                "Referer": "https://www.openstreetmap.org/",
                "Accept": "image/png,image/*;q=0.8,*/*;q=0.5",
            },
        )
        last_status = resp.status_code
        ctype = (resp.headers.get("content-type") or "").lower()
        blocked = resp.headers.get("x-blocked")
        if resp.status_code == 200 and not blocked and "image/png" in ctype and _is_valid_png(resp.content):
            return resp.content, "upstream-osm", 200, None
        last_err = f"OSM status={resp.status_code} blocked={blocked} ctype={ctype}"
        logger.warning("OSM tile %d/%d/%d failed: %s", z, x, y, last_err)
    except Exception as exc:
        last_err = f"OSM exception: {exc}"
        logger.warning("OSM tile %d/%d/%d error: %s", z, x, y, exc)

    # 2. CartoDB Voyager fallback
    sub = ["a", "b", "c", "d"][(x + y) % 4]
    try:
        resp = await client.get(
            _CARTO_TILE_URL.format(sub=sub, z=z, x=x, y=y),
            headers={"User-Agent": ua, "Accept": "image/png,image/*;q=0.8,*/*;q=0.5"},
        )
        last_status = resp.status_code
        ctype = (resp.headers.get("content-type") or "").lower()
        if resp.status_code == 200 and "image/png" in ctype and _is_valid_png(resp.content):
            return resp.content, "upstream-cartodb", 200, None
        last_err = f"CartoDB status={resp.status_code} ctype={ctype}"
        logger.warning("CartoDB tile %d/%d/%d failed: %s", z, x, y, last_err)
    except Exception as exc:
        last_err = f"CartoDB exception: {exc}"
        logger.warning("CartoDB tile %d/%d/%d error: %s", z, x, y, exc)

    return None, "fallback-offline", last_status, last_err


@router.get("/tiles/{z}/{x}/{y}.png")
@router.head("/tiles/{z}/{x}/{y}.png", include_in_schema=False)
@router.options("/tiles/{z}/{x}/{y}.png", include_in_schema=False)
async def get_map_tile(
    z: int = Path(..., ge=0, le=19, description="Zoom level (0-19)"),
    x: int = Path(..., ge=0, description="Tile X coordinate"),
    y: int = Path(..., ge=0, description="Tile Y coordinate"),
) -> Response:
    """Fetch, validate, cache, and serve PNG map tiles for local and LAN clients."""
    max_coord = (1 << z) - 1
    if x > max_coord or y > max_coord:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Coordinate ({x}, {y}) out of range for zoom level {z}",
        )

    tile_key = f"{z}/{x}/{y}"
    tile_path = _CACHE_DIR / str(z) / str(x) / f"{y}.png"
    base_headers = {
        "Cache-Control": "public, max-age=86400",
        "Access-Control-Allow-Origin": "*",
        "Access-Control-Allow-Methods": "GET, HEAD, OPTIONS",
    }

    now = time.time()

    # 1. Memory LRU cache
    if tile_key in _MEMORY_CACHE:
        _MEMORY_CACHE.move_to_end(tile_key)
        _DIAG["last_tile_ok_ts"] = now
        _DIAG["last_tile_source"] = "mem-cache"
        _DIAG["last_tile_status"] = 200
        _DIAG["cache_hit_count"] += 1
        return Response(
            content=_MEMORY_CACHE[tile_key],
            media_type="image/png",
            headers={**base_headers, "X-Tile-Source": "mem-cache"},
        )

    # 2. Disk cache
    disk_data = await asyncio.to_thread(_read_disk_tile, tile_path)
    if disk_data is not None:
        _add_to_mem_cache(tile_key, disk_data)
        _DIAG["last_tile_ok_ts"] = now
        _DIAG["last_tile_source"] = "disk-cache"
        _DIAG["last_tile_status"] = 200
        _DIAG["cache_hit_count"] += 1
        return Response(
            content=disk_data,
            media_type="image/png",
            headers={**base_headers, "X-Tile-Source": "disk-cache"},
        )

    # 3. Negative cache guard — return HTTP 502 so Leaflet fires tileerror & triggers failover
    neg_ts = _NEGATIVE_CACHE.get(tile_key)
    if neg_ts is not None and (now - neg_ts) < _NEGATIVE_CACHE_TTL_S:
        return Response(
            content='{"detail":"Upstream map tile servers recently unreachable (negative cache)"}',
            status_code=status.HTTP_502_BAD_GATEWAY,
            media_type="application/json",
            headers={
                "Cache-Control": "no-store",
                "Access-Control-Allow-Origin": "*",
                "X-Tile-Source": "fallback-offline",
            },
        )

    # 4. Upstream fetch (OSM -> CartoDB)
    tile_data, tile_source, http_code, err = await _fetch_upstream_tile(z, x, y)
    if tile_data is not None:
        _NEGATIVE_CACHE.pop(tile_key, None)
        _add_to_mem_cache(tile_key, tile_data)
        await asyncio.to_thread(_write_disk_tile, tile_path, tile_data)
        _DIAG["last_tile_ok_ts"] = now
        _DIAG["last_tile_source"] = tile_source
        _DIAG["last_tile_status"] = 200
        _DIAG["last_tile_error"] = None
        if tile_source == "upstream-osm":
            _DIAG["osm_ok_count"] += 1
        else:
            _DIAG["carto_ok_count"] += 1
        return Response(
            content=tile_data,
            media_type="image/png",
            headers={**base_headers, "X-Tile-Source": tile_source},
        )

    # 5. Upstream failure — NEVER silently return a blank dark tile as HTTP 200!
    _NEGATIVE_CACHE[tile_key] = now
    _DIAG["error_count"] += 1
    _DIAG["last_tile_status"] = http_code or 502
    _DIAG["last_tile_error"] = err
    import json as _json
    return Response(
        content=_json.dumps({"detail": err or "Upstream map tile servers unreachable", "x_tile_source": "fallback-offline"}),
        status_code=status.HTTP_502_BAD_GATEWAY,
        media_type="application/json",
        headers={
            "Cache-Control": "no-store",
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Methods": "GET, HEAD, OPTIONS",
            "X-Tile-Source": "fallback-offline",
        },
    )


@router.get("/status")
async def map_proxy_status() -> Dict[str, Any]:
    """Return live map tile proxy diagnostics (no filesystem paths exposed)."""
    return await asyncio.to_thread(get_map_diagnostics)


@router.get("/probe")
async def probe_tile_upstream() -> Dict[str, Any]:
    """Actively test upstream OSM/CartoDB tile reachability and PNG integrity."""
    t0 = time.time()
    tile_data, source, http_code, err = await _fetch_upstream_tile(12, 2935, 1900)
    latency_ms = round((time.time() - t0) * 1000.0, 1)
    ok = tile_data is not None
    return {
        "ok": ok,
        "source": source,
        "http_status": http_code,
        "bytes": len(tile_data) if tile_data else 0,
        "valid_png": _is_valid_png(tile_data) if tile_data else False,
        "latency_ms": latency_ms,
        "error": err,
    }
