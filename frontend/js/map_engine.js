/* EVAS / AMBULANE — Standalone Resilient OpenStreetMap + Leaflet Map Engine
 *
 * Works independently in both frontend/map_test.html and frontend/index.html.
 * Key reliability guarantees:
 * - Does NOT set crossOrigin: true on <img> tile tags (prevents CORS aborts on
 *   direct OSM / CartoDB failover and strict browser extensions).
 * - Multi-tier failover: Local FastAPI proxy -> direct OSM -> CartoDB Voyager.
 * - Live diagnostics state exposed for the Map Diagnostics Panel.
 * - Real OSRM road-following geometry only — NEVER draws fake straight lines.
 */
(function (global) {
  'use strict';

  const DEFAULT_CENTER = [12.9716, 77.5946]; // MG Road corridor (override via live GPS)
  const DEFAULT_ZOOM = 15;
  const DIRECT_OSM_URL = 'https://tile.openstreetmap.org/{z}/{x}/{y}.png';
  const CARTO_VOYAGER_URL = 'https://a.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}.png';

  function isValidCoord(lat, lng) {
    return (
      typeof lat === 'number' &&
      typeof lng === 'number' &&
      !Number.isNaN(lat) &&
      !Number.isNaN(lng) &&
      Math.abs(lat) <= 90 &&
      Math.abs(lng) <= 180 &&
      !(lat === 0 && lng === 0)
    );
  }

  class EvasMapEngine {
    constructor(containerId, options = {}) {
      this.containerId = containerId;
      this.options = options;
      this.map = null;
      this.tileLayer = null;
      this.failoverStage = 0; // 0 = proxy, 1 = direct OSM, 2 = CartoDB
      this.onDiagnostics = typeof options.onDiagnostics === 'function' ? options.onDiagnostics : null;

      this.primaryTileUrl = options.tileUrl || `${global.location.origin}/api/map/tiles/{z}/{x}/{y}.png`;
      this.activeTileUrl = this.primaryTileUrl;
      this.diagnostics = {
        leafletLoaded: Boolean(global.L && global.L.map),
        mapInitialized: false,
        containerSize: '0x0',
        tileServerStatus: 'CONNECTING',
        activeTileUrl: this.activeTileUrl,
        lastTileSource: 'none',
        tilesLoaded: 0,
        tileErrors: 0,
        lastTileOkTs: null,
        lastTileError: null,
        routingStatus: 'READY',
        lastRouteSource: null,
        lastRouteError: null,
        lastRouteDistanceM: null,
        lastRouteDurationS: null,
        lastMapUpdateTs: null,
      };
      this.resizeObserver = null;
    }

    _emitDiag() {
      if (this.onDiagnostics) {
        try { this.onDiagnostics({ ...this.diagnostics }); } catch (_) {}
      }
    }

    init() {
      if (this.map) return this.map;
      if (!global.L || !global.L.map) {
        this.diagnostics.tileServerStatus = 'LEAFLET_MISSING';
        this.diagnostics.lastTileError = 'Leaflet library failed to load';
        this._emitDiag();
        return null;
      }

      const el = global.document.getElementById(this.containerId);
      if (!el) return null;

      this.diagnostics.leafletLoaded = true;
      this.diagnostics.containerSize = `${el.clientWidth || 0}x${el.clientHeight || 0}`;

      const center = this.options.center || DEFAULT_CENTER;
      const zoom = this.options.zoom || DEFAULT_ZOOM;

      this.map = global.L.map(this.containerId, {
        zoomControl: true,
        attributionControl: true,
        preferCanvas: false,
      }).setView(center, zoom);
      this.diagnostics.mapInitialized = true;

      this._attachTileLayer(this.primaryTileUrl);

      // Resize guards for desktop & mobile
      global.addEventListener('resize', () => this.invalidateSize());
      global.addEventListener('orientationchange', () => {
        setTimeout(() => this.invalidateSize(), 250);
      });
      if (global.ResizeObserver) {
        this.resizeObserver = new global.ResizeObserver(() => this.invalidateSize());
        this.resizeObserver.observe(el);
      }

      setTimeout(() => this.invalidateSize(), 120);
      setTimeout(() => this.invalidateSize(), 400);
      return this.map;
    }

    _attachTileLayer(url) {
      if (!this.map) return;
      if (this.tileLayer) {
        this.map.removeLayer(this.tileLayer);
      }
      this.activeTileUrl = url;
      this.diagnostics.activeTileUrl = url;

      this.tileLayer = global.L.tileLayer(url, {
        maxZoom: 19,
        minZoom: 2,
        referrerPolicy: 'strict-origin-when-cross-origin',
        attribution: '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a> contributors',
      }).addTo(this.map);

      this.tileLayer.on('tileload', () => {
        this.diagnostics.tilesLoaded += 1;
        this.diagnostics.lastTileOkTs = Date.now();
        this.diagnostics.lastMapUpdateTs = Date.now();
        this.diagnostics.lastTileSource = this.failoverStage === 0 ? 'backend-proxy' : (this.failoverStage === 1 ? 'direct-osm' : 'cartodb-voyager');
        this.diagnostics.tileServerStatus = this.failoverStage === 0 ? 'ONLINE (PROXY)' : 'ONLINE (FALLBACK)';
        this._emitDiag();
      });

      this.tileLayer.on('tileerror', (ev) => {
        this.diagnostics.tileErrors += 1;
        this.diagnostics.lastTileError = (ev && ev.tile && ev.tile.src) ? `Failed: ${ev.tile.src}` : 'Tile load error';
        if (this.diagnostics.tilesLoaded === 0) {
          this.diagnostics.tileServerStatus = 'DEGRADED';
        }
        // Fail over only after repeated errors on current stage
        if (this.failoverStage === 0 && this.diagnostics.tileErrors >= 4) {
          this.failoverStage = 1;
          this._attachTileLayer(DIRECT_OSM_URL);
        } else if (this.failoverStage === 1 && this.diagnostics.tileErrors >= 10) {
          this.failoverStage = 2;
          this._attachTileLayer(CARTO_VOYAGER_URL);
        } else if (this.failoverStage === 2 && this.diagnostics.tileErrors >= 16) {
          this.diagnostics.tileServerStatus = 'OFFLINE';
        }
        this._emitDiag();
      });
    }

    setTileUrl(url) {
      if (!url) return;
      this.failoverStage = 0;
      this.primaryTileUrl = url;
      this.diagnostics.tileErrors = 0;
      this.diagnostics.tileServerStatus = 'CONNECTING';
      this._attachTileLayer(url);
      this._emitDiag();
    }

    invalidateSize() {
      if (!this.map) return;
      try {
        this.map.invalidateSize({ animate: false, pan: false });
        const el = global.document.getElementById(this.containerId);
        if (el) {
          this.diagnostics.containerSize = `${el.clientWidth || 0}x${el.clientHeight || 0}`;
          this._emitDiag();
        }
      } catch (_) {}
    }

    async fetchOsrmRoute(originLat, originLng, destLat, destLng) {
      if (!isValidCoord(originLat, originLng) || !isValidCoord(destLat, destLng)) {
        this.diagnostics.routingStatus = 'INVALID_COORDS';
        this.diagnostics.lastRouteError = 'Invalid start or destination coordinates';
        this._emitDiag();
        return null;
      }
      this.diagnostics.routingStatus = 'CALCULATING';
      this._emitDiag();
      const url = `/api/route?origin_lat=${encodeURIComponent(originLat)}&origin_lng=${encodeURIComponent(originLng)}&dest_lat=${encodeURIComponent(destLat)}&dest_lng=${encodeURIComponent(destLng)}`;
      try {
        const res = await fetch(url, { signal: global.AbortSignal.timeout(6000) });
        if (!res.ok) {
          const errBody = await res.json().catch(() => ({}));
          throw new Error(errBody.detail || `HTTP ${res.status}`);
        }
        const data = await res.json();
        if (!data.points || data.points.length < 2) {
          throw new Error('OSRM returned empty route geometry');
        }
        this.diagnostics.routingStatus = 'ONLINE';
        this.diagnostics.lastRouteSource = data.source || 'OSRM';
        this.diagnostics.lastRouteDistanceM = data.distance_meters;
        this.diagnostics.lastRouteDurationS = data.duration_seconds;
        this.diagnostics.lastRouteError = null;
        this.diagnostics.lastMapUpdateTs = Date.now();
        this._emitDiag();
        return data;
      } catch (err) {
        this.diagnostics.routingStatus = 'OFFLINE';
        this.diagnostics.lastRouteError = err.message || String(err);
        this._emitDiag();
        return null;
      }
    }
  }

  global.EvasMapEngine = EvasMapEngine;
  global.evasIsValidCoord = isValidCoord;
})(window);

