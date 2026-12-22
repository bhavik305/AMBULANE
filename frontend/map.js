/* EVAS — Main Map Adapter (frontend/map.js)
 *
 * Reuses the exact working EvasMapEngine (frontend/js/map_engine.js) used by
 * map_test.html and integrates it across Normal Vehicle Mode, Ambulance Mode,
 * and the Live Map tab without duplicating Leaflet or TileLayer setup.
 */
(function (global) {
  'use strict';

  const DEFAULT_CENTER = [12.9716, 77.5946];
  const DEFAULT_ZOOM = 15;

  function $(id) {
    return global.document.getElementById(id);
  }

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

  const EVASMap = {
    engine: null,
    map: null,
    isInitializing: false,
    onToast: null,

    markers: {
      ambulance: null,
      myVehicle: null,
      destination: null,
      junction: null,
      fleet: {},
    },
    corridorPolyline: null,
    lastData: {
      ambulance: null,
      myPosition: null,
      myVehicleId: 'VEH_01',
      vehicles: {},
      destination: null,
      junction: null,
      routePoints: [],
    },

    _renderDiag(d) {
      if (!d) return;
      const el = $('map');
      if ($('diagLeafletLoaded')) $('diagLeafletLoaded').textContent = d.leafletLoaded ? 'YES' : 'NO';
      if ($('diagMapInit')) $('diagMapInit').textContent = d.mapInitialized ? 'YES' : 'NO';
      if ($('diagContainerSize')) {
        $('diagContainerSize').textContent = d.containerSize || (el ? `${el.clientWidth || 0}x${el.clientHeight || 0}` : '0x0');
      }
      if ($('diagTileUrl')) $('diagTileUrl').textContent = d.activeTileUrl || '—';
      if ($('diagTileSource')) $('diagTileSource').textContent = d.lastTileSource || 'none';
      if ($('diagTileStatus')) {
        $('diagTileStatus').textContent = d.tileServerStatus || 'CONNECTING';
        $('diagTileStatus').style.color = (d.tileServerStatus || '').startsWith('ONLINE')
          ? '#4ADE80'
          : (d.tileServerStatus === 'OFFLINE' ? '#F87171' : '#FBBF24');
      }
      if ($('diagTileCounts')) $('diagTileCounts').textContent = `${d.tilesLoaded || 0} / ${d.tileErrors || 0}`;
      if ($('diagLastTile')) $('diagLastTile').textContent = d.lastTileOkTs ? new Date(d.lastTileOkTs).toLocaleTimeString() : '—';
      if ($('diagRouteStatus')) $('diagRouteStatus').textContent = d.routingStatus || 'READY';
      if ($('diagMapUpdate')) $('diagMapUpdate').textContent = d.lastMapUpdateTs ? new Date(d.lastMapUpdateTs).toLocaleTimeString() : '—';
      if ($('diagLastErr')) $('diagLastErr').textContent = d.lastRouteError || d.lastTileError || 'None';
      if ($('diagRouteInfo') && d.lastRouteDistanceM) {
        $('diagRouteInfo').textContent = `${(d.lastRouteDistanceM / 1000).toFixed(2)} km • ${Math.round((d.lastRouteDurationS || 0) / 60)} min (${d.lastRouteSource || 'OSRM'})`;
      }
    },

    init(options = {}) {
      if (typeof options.onToast === 'function') {
        this.onToast = options.onToast;
      }
      if (this.map || this.isInitializing) return this.map;

      if (!global.L || !global.L.map || !global.EvasMapEngine) {
        if ($('diagLeafletLoaded')) $('diagLeafletLoaded').textContent = global.L ? 'YES' : 'NO';
        setTimeout(() => this.init(options), 150);
        return null;
      }

      const mapElem = $('map');
      if (!mapElem) return null;

      this.isInitializing = true;
      try {
        const center = (options.center && isValidCoord(options.center[0], options.center[1]))
          ? options.center
          : DEFAULT_CENTER;
        const zoom = options.zoom || DEFAULT_ZOOM;
        const tileUrl = options.tileUrl || `${global.location.origin}/api/map/tiles/{z}/{x}/{y}.png`;

        this.engine = new global.EvasMapEngine('map', {
          center,
          zoom,
          tileUrl,
          onDiagnostics: (d) => this._renderDiag(d),
        });
        this.map = this.engine.init();
        this._renderDiag(this.engine.diagnostics);

        if (typeof global.fetch === 'function') {
          global.fetch('/api/map/status')
            .then(r => r.json())
            .then(ms => {
              if ($('diagProxyStatus')) {
                $('diagProxyStatus').textContent = `${ms.status || 'ONLINE'} (cached: ${ms.cached_tiles_count ?? 0})`;
              }
            })
            .catch(() => {
              if ($('diagProxyStatus')) $('diagProxyStatus').textContent = 'UNREACHABLE';
            });
        }
      } catch (err) {
        console.error('EVASMap init error:', err);
      } finally {
        this.isInitializing = false;
      }
      return this.map;
    },

    invalidateSize() {
      if (this.engine) {
        this.engine.invalidateSize();
      } else if (this.map) {
        this.map.invalidateSize({ animate: false, pan: false });
      }
    },

    setTileUrl(url) {
      if (this.engine && url) {
        this.engine.setTileUrl(url);
      }
    },

    attachToView(currentTab, operatingMode) {
      const mapWrapper = $('mapSharedWrapper');
      if (!mapWrapper) return;
      let targetSlot = null;
      if (currentTab === 'map') {
        targetSlot = $('tabMapSlot');
      } else if (currentTab === 'driver') {
        targetSlot = (operatingMode === 'AMBULANCE') ? $('ambulanceMapSlot') : $('vehicleMapSlot');
      }
      if (targetSlot && mapWrapper.parentElement !== targetSlot) {
        targetSlot.appendChild(mapWrapper);
      }
      if (this.map) {
        this.invalidateSize();
        setTimeout(() => this.invalidateSize(), 60);
        setTimeout(() => this.invalidateSize(), 250);
        setTimeout(() => this.invalidateSize(), 550);
      }
    },

    _ambulanceIcon() {
      return global.L.divIcon({
        className: 'custom-leaflet-marker',
        html: '<div style="display:flex;align-items:center;justify-content:center;width:44px;height:44px;background:#EF4444;border:3px solid #FFFFFF;border-radius:50%;box-shadow:0 0 16px rgba(239,68,68,0.8);font-size:22px;cursor:pointer;">🚑</div>',
        iconSize: [44, 44],
        iconAnchor: [22, 22],
      });
    },

    _vehicleIcon(isMine, label = '🚗') {
      const bg = isMine ? '#6366F1' : '#0284C7';
      const border = isMine ? '#A5B4FC' : '#FFFFFF';
      return global.L.divIcon({
        className: 'custom-leaflet-marker',
        html: `<div style="display:flex;align-items:center;justify-content:center;width:38px;height:38px;background:${bg};border:2.5px solid ${border};border-radius:50%;box-shadow:0 0 12px ${bg};font-size:18px;cursor:pointer;">${label}</div>`,
        iconSize: [38, 38],
        iconAnchor: [19, 19],
      });
    },

    _destIcon() {
      return global.L.divIcon({
        className: 'custom-leaflet-marker',
        html: '<div style="display:flex;align-items:center;justify-content:center;width:38px;height:38px;background:#10B981;border:2.5px solid #FFFFFF;border-radius:50%;box-shadow:0 0 14px rgba(16,185,129,0.8);font-size:18px;">🏥</div>',
        iconSize: [38, 38],
        iconAnchor: [19, 19],
      });
    },

    _junctionIcon(isPriority) {
      const bg = isPriority ? '#22C55E' : '#F59E0B';
      return global.L.divIcon({
        className: 'custom-leaflet-marker',
        html: `<div style="display:flex;align-items:center;justify-content:center;width:34px;height:34px;background:${bg};border:2px solid #18181B;border-radius:8px;box-shadow:0 0 12px ${bg};font-size:18px;">🚦</div>`,
        iconSize: [34, 34],
        iconAnchor: [17, 17],
      });
    },

    updateMarkers(payload = {}) {
      if (!this.map) return;
      this.lastData = { ...this.lastData, ...payload };
      const { ambulance, myPosition, myVehicleId = 'VEH_01', vehicles = {}, destination, junction } = this.lastData;

      if (ambulance && isValidCoord(ambulance.lat, ambulance.lng)) {
        const pos = [ambulance.lat, ambulance.lng];
        const tip = `<b>Ambulance ${ambulance.id || 'AMB01'}</b><br>Speed: ${Math.round(ambulance.speedKmh || 0)} km/h<br>Status: ${ambulance.emergency ? 'EMERGENCY' : 'STANDBY'}`;
        if (!this.markers.ambulance) {
          this.markers.ambulance = global.L.marker(pos, { icon: this._ambulanceIcon(), zIndexOffset: 1000 }).addTo(this.map);
          this.markers.ambulance.bindTooltip(tip);
        } else {
          this.markers.ambulance.setLatLng(pos);
          this.markers.ambulance.setTooltipContent(tip);
        }
      } else if (this.markers.ambulance) {
        this.map.removeLayer(this.markers.ambulance);
        this.markers.ambulance = null;
      }

      if (destination && isValidCoord(destination.lat, destination.lng)) {
        const pos = [destination.lat, destination.lng];
        const tip = `<b>Destination:</b> ${destination.label || 'Emergency Target'}`;
        if (!this.markers.destination) {
          this.markers.destination = global.L.marker(pos, { icon: this._destIcon(), zIndexOffset: 900 }).addTo(this.map);
          this.markers.destination.bindTooltip(tip);
        } else {
          this.markers.destination.setLatLng(pos);
          this.markers.destination.setTooltipContent(tip);
        }
      } else if (this.markers.destination) {
        this.map.removeLayer(this.markers.destination);
        this.markers.destination = null;
      }

      const myVeh = vehicles[myVehicleId] || myPosition;
      if (myVeh && isValidCoord(myVeh.lat, myVeh.lng)) {
        const pos = [myVeh.lat, myVeh.lng];
        const tip = `<b>My Vehicle (${myVehicleId})</b><br>Lane: ${myVeh.lane || 'UNKNOWN'}<br>Speed: ${Math.round(myVeh.speedKmh || 0)} km/h`;
        if (!this.markers.myVehicle) {
          this.markers.myVehicle = global.L.marker(pos, { icon: this._vehicleIcon(true, '🚗'), zIndexOffset: 950 }).addTo(this.map);
          this.markers.myVehicle.bindTooltip(tip);
        } else {
          this.markers.myVehicle.setLatLng(pos);
          this.markers.myVehicle.setTooltipContent(tip);
        }
      } else if (this.markers.myVehicle) {
        this.map.removeLayer(this.markers.myVehicle);
        this.markers.myVehicle = null;
      }

      const activeIds = new Set(Object.keys(vehicles));
      activeIds.forEach((vid) => {
        if (vid === myVehicleId) return;
        const v = vehicles[vid];
        if (!v || !isValidCoord(v.lat, v.lng)) return;
        const pos = [v.lat, v.lng];
        const tip = `<b>Vehicle ${vid}</b><br>Lane: ${v.lane || 'UNKNOWN'}<br>Speed: ${Math.round(v.speedKmh || 0)} km/h`;
        if (!this.markers.fleet[vid]) {
          this.markers.fleet[vid] = global.L.marker(pos, { icon: this._vehicleIcon(false, '🚘') }).addTo(this.map);
          this.markers.fleet[vid].bindTooltip(tip);
        } else {
          this.markers.fleet[vid].setLatLng(pos);
          this.markers.fleet[vid].setTooltipContent(tip);
        }
      });
      Object.keys(this.markers.fleet).forEach((vid) => {
        if (!activeIds.has(vid) || vid === myVehicleId) {
          this.map.removeLayer(this.markers.fleet[vid]);
          delete this.markers.fleet[vid];
        }
      });

      if (junction && isValidCoord(junction.lat, junction.lng)) {
        const pos = [junction.lat, junction.lng];
        const isPrio = Boolean(junction.priorityActive);
        const tip = `<b>Junction JUNC_01</b><br>Cycle: ${junction.currentState || 'NORMAL'}<br>Priority: ${isPrio ? 'GREEN CLEARANCE' : 'NORMAL CYCLE'}`;
        if (!this.markers.junction) {
          this.markers.junction = global.L.marker(pos, { icon: this._junctionIcon(isPrio) }).addTo(this.map);
          this.markers.junction.bindTooltip(tip);
        } else {
          this.markers.junction.setLatLng(pos);
          this.markers.junction.setIcon(this._junctionIcon(isPrio));
          this.markers.junction.setTooltipContent(tip);
        }
      }
    },

    updateRoute(points) {
      if (!this.map) return;
      this.lastData.routePoints = Array.isArray(points) ? points : [];
      if (this.lastData.routePoints.length >= 2) {
        const latLngs = this.lastData.routePoints.map(p => [p.lat, p.lng]);
        if (!this.corridorPolyline) {
          this.corridorPolyline = global.L.polyline(latLngs, {
            color: '#38BDF8',
            weight: 6,
            opacity: 0.85,
            lineJoin: 'round',
          }).addTo(this.map);
        } else {
          this.corridorPolyline.setLatLngs(latLngs);
        }
        if ($('legendCorridorItem')) $('legendCorridorItem').style.display = 'flex';
      } else {
        if (this.corridorPolyline) {
          this.map.removeLayer(this.corridorPolyline);
          this.corridorPolyline = null;
        }
        if ($('legendCorridorItem')) $('legendCorridorItem').style.display = 'none';
      }
    },

    centerAmbulance() {
      if (!this.map) return;
      const amb = this.lastData.ambulance;
      if (amb && isValidCoord(amb.lat, amb.lng)) {
        this.map.panTo([amb.lat, amb.lng]);
        if (this.onToast) this.onToast('Centered on Ambulance');
      } else if (this.onToast) {
        this.onToast('Waiting for live ambulance telemetry');
      }
    },

    centerVehicle() {
      if (!this.map) return;
      const vid = this.lastData.myVehicleId || 'VEH_01';
      const v = this.lastData.vehicles[vid] || this.lastData.myPosition;
      if (v && isValidCoord(v.lat, v.lng)) {
        this.map.panTo([v.lat, v.lng]);
        if (this.onToast) this.onToast(`Centered on ${vid}`);
      } else if (this.onToast) {
        this.onToast(`Waiting for vehicle ${vid} GPS position`);
      }
    },

    fitRoute() {
      if (!this.map) return;
      if (this.corridorPolyline) {
        try {
          this.map.fitBounds(this.corridorPolyline.getBounds(), { padding: [40, 40] });
          if (this.onToast) this.onToast('Fitted map to road route');
          return;
        } catch (_) {}
      }
      const pts = [];
      const amb = this.lastData.ambulance;
      if (amb && isValidCoord(amb.lat, amb.lng)) pts.push([amb.lat, amb.lng]);
      const vid = this.lastData.myVehicleId || 'VEH_01';
      const v = this.lastData.vehicles[vid] || this.lastData.myPosition;
      if (v && isValidCoord(v.lat, v.lng)) pts.push([v.lat, v.lng]);
      const dest = this.lastData.destination;
      if (dest && isValidCoord(dest.lat, dest.lng)) pts.push([dest.lat, dest.lng]);

      if (pts.length >= 2) {
        this.map.fitBounds(global.L.latLngBounds(pts), { padding: [50, 50] });
      } else if (pts.length === 1) {
        this.map.panTo(pts[0]);
      } else if (this.onToast) {
        this.onToast('No active route or markers to fit');
      }
    },
  };

  global.EVASMap = EVASMap;
})(window);
