/**
 * Lane-Aware EVAS — Interactive Web Application Engine
 * Implements Driver HUD, Camera AI Neural Lane HUD, Junction Traffic Signal Controller,
 * Live Map (Leaflet) & FastAPI WebSocket/REST Integration.
 */

(() => {
  'use strict';

  // --- Utility Selector ---
  const $ = (id) => document.getElementById(id);

  // --- Application State ---
  const state = {
    currentTab: 'driver',
    operatingMode: 'NORMAL_VEHICLE',
    myVehicleId: 'V002',
    myAmbulanceId: 'AMB01',
    assignedAmbulanceLane: 'CENTER',
    myLane: 2,
    speedKmh: null,
    headingDeg: 0,
    myPosition: null, // Acquired from browser GPS if enabled
    originLocation: null,
    destinationLocation: null,
    activeRoutePoints: [],
    activeJourney: null,
    useBackend: true,
    isSoundEnabled: true,
    isVibrationEnabled: true,
    activeAlert: null,
    wsConnected: false,
    ws: null,
    wsReconnectTimer: null,
    wsMsgCount: 0,
    simTimer: null,
    isPlayingSim: false,
    isDemoModeActive: false,
    tileUrl: `${window.location.origin}/api/map/tiles/{z}/{x}/{y}.png`,
    routingUrl: `${window.location.origin}/api/journey/route`,

    // Fleet state received from FastAPI backend (null/empty until valid telemetry arrives)
    ambulance: null,
    vehicles: {},
    junction: null,
    routeCorridor: null,

    // Camera AI State
    camera: {
      sourceType: 'physical_usb_camera_0',
      fps: 0,
      lane: null,
      confidence: null,
      offsetM: null,
      latencyMs: null,
      modelType: 'PyTorch TorchScript',
      lighting: 'NORMAL'
    }
  };

  // --- Sound Synthesizer (Web Audio API) ---
  let audioCtx = null;
  let sirenOsc = null;
  let sirenGain = null;
  let sirenModTimer = null;

  function initAudio() {
    if (!audioCtx) {
      const AudioContext = window.AudioContext || window.webkitAudioContext;
      if (AudioContext) {
        audioCtx = new AudioContext();
      }
    }
    if (audioCtx && audioCtx.state === 'suspended') {
      audioCtx.resume();
    }
  }

  function startSirenSound() {
    if (!state.isSoundEnabled) return;
    initAudio();
    if (!audioCtx || sirenOsc) return;

    try {
      sirenOsc = audioCtx.createOscillator();
      sirenGain = audioCtx.createGain();

      sirenOsc.type = 'sawtooth';
      sirenGain.gain.setValueAtTime(0.15, audioCtx.currentTime);

      sirenOsc.connect(sirenGain);
      sirenGain.connect(audioCtx.destination);
      sirenOsc.start();

      let freqHigh = false;
      sirenModTimer = setInterval(() => {
        if (!sirenOsc || !audioCtx) return;
        const now = audioCtx.currentTime;
        const targetFreq = freqHigh ? 800 : 1200;
        sirenOsc.frequency.linearRampToValueAtTime(targetFreq, now + 0.4);
        freqHigh = !freqHigh;
      }, 400);
    } catch (e) {
      console.warn('Audio playback not permitted yet:', e);
    }
  }

  function stopSirenSound() {
    if (sirenModTimer) {
      clearInterval(sirenModTimer);
      sirenModTimer = null;
    }
    if (sirenOsc) {
      try {
        sirenOsc.stop();
        sirenOsc.disconnect();
      } catch (e) {}
      sirenOsc = null;
      sirenGain = null;
    }
  }

  function triggerVibration() {
    if (state.isVibrationEnabled && navigator.vibrate) {
      navigator.vibrate([300, 100, 300, 100, 500]);
    }
  }

  // --- Toast Notice ---
  function showToast(msg) {
    const toast = $('toastNotice');
    if (!toast) return;
    toast.textContent = msg;
    toast.style.display = 'block';
    clearTimeout(showToast._t);
    showToast._t = setTimeout(() => {
      toast.style.display = 'none';
    }, 2800);
  }

  // --- Geographic Coordinate Validation ---
  function isValidCoordinate(lat, lng) {
    if (typeof lat !== 'number' || typeof lng !== 'number') return false;
    if (isNaN(lat) || isNaN(lng)) return false;
    if (lat < -90 || lat > 90 || lng < -180 || lng > 180) return false;
    // Reject exact 0,0 null-island default error
    if (lat === 0 && lng === 0) return false;
    return true;
  }

  // --- Browser Real GPS Geolocation (Participant Mobile Tracking) ---
  let geoWatchId = null;
  function startBrowserGeolocation() {
    const isSecure = window.isSecureContext !== false;

    if (!navigator.geolocation || !isSecure) {
      const reason = !isSecure
        ? 'Insecure HTTP LAN origin blocks browser GPS (use HTTPS or localhost)'
        : 'Geolocation not supported by this browser';
      console.warn('Geolocation notice:', reason);
      if ($('hudGpsStatus')) {
        $('hudGpsStatus').textContent = !isSecure ? 'GPS_UNAVAILABLE (HTTP)' : 'GPS_UNAVAILABLE';
        $('hudGpsStatus').style.color = '#eab308';
      }
      if ($('ambCurrentGpsLabel')) {
        $('ambCurrentGpsLabel').textContent = reason;
      }
      renderHUD();
      return;
    }
    if (geoWatchId !== null) return;
    if ($('hudGpsStatus')) {
      $('hudGpsStatus').textContent = 'GPS_SEARCHING';
      $('hudGpsStatus').style.color = '#38BDF8';
    }

    geoWatchId = navigator.geolocation.watchPosition(
      (pos) => {
        const lat = pos.coords.latitude;
        const lng = pos.coords.longitude;
        if (isValidCoordinate(lat, lng)) {
          state.myPosition = { lat, lng };
          if (pos.coords.speed !== null && !isNaN(pos.coords.speed)) {
            state.speedKmh = Math.round(pos.coords.speed * 3.6);
          }
          if (pos.coords.heading !== null && !isNaN(pos.coords.heading)) {
            state.headingDeg = Math.round(pos.coords.heading);
          }

          if ($('hudGpsStatus')) {
            $('hudGpsStatus').textContent = `LOCKED (${lat.toFixed(4)}, ${lng.toFixed(4)})`;
            $('hudGpsStatus').style.color = '#4ade80';
          }
          if ($('ambCurrentGpsLabel')) {
            $('ambCurrentGpsLabel').textContent = `${lat.toFixed(5)}, ${lng.toFixed(5)} (±${Math.round(pos.coords.accuracy || 5)}m)`;
          }

          if (state.operatingMode === 'AMBULANCE') {
            if (!state.ambulance) {
              state.ambulance = {
                id: state.myAmbulanceId || 'AMB01',
                lat: lat,
                lng: lng,
                speedKmh: state.speedKmh || 0,
                headingDeg: state.headingDeg || 0,
                lane: state.assignedAmbulanceLane || 'CENTER',
                emergency: Boolean(state.activeJourney && state.activeJourney.is_active)
              };
            } else {
              state.ambulance.lat = lat;
              state.ambulance.lng = lng;
              if (state.speedKmh !== null) state.ambulance.speedKmh = state.speedKmh;
              if (state.headingDeg !== null) state.ambulance.headingDeg = state.headingDeg;
            }
            if ($('ambSpeedVal')) $('ambSpeedVal').textContent = state.speedKmh !== null ? state.speedKmh : '0';
            if ($('ambHeadingVal')) $('ambHeadingVal').textContent = state.headingDeg !== null ? state.headingDeg : '0';
          } else {
            // Register or update ourselves in local vehicle registry
            if (!state.vehicles[state.myVehicleId]) {
              state.vehicles[state.myVehicleId] = {
                id: state.myVehicleId,
                lat: lat,
                lng: lng,
                speedKmh: state.speedKmh || 0,
                headingDeg: state.headingDeg || 0,
                lane: state.myLane
              };
            } else {
              state.vehicles[state.myVehicleId].lat = lat;
              state.vehicles[state.myVehicleId].lng = lng;
              if (state.speedKmh !== null) state.vehicles[state.myVehicleId].speedKmh = state.speedKmh;
              if (state.headingDeg !== null) state.vehicles[state.myVehicleId].headingDeg = state.headingDeg;
            }
          }
          renderHUD();
          updateMapMarkers();
          sendTelemetryToBackend();
        }
      },
      (err) => {
        const isSec = window.isSecureContext !== false;
        const msg = (err.code === 1 && !isSec)
          ? 'Insecure HTTP origin blocks GPS'
          : (err.message || 'GPS error');
        console.warn('Browser geolocation status:', msg);
        if ($('hudGpsStatus')) {
          $('hudGpsStatus').textContent = 'GPS_UNAVAILABLE';
          $('hudGpsStatus').style.color = '#f87171';
        }
        if ($('ambCurrentGpsLabel')) {
          $('ambCurrentGpsLabel').textContent = `GPS unavailable: ${msg}`;
        }
        renderHUD();
      },
      { enableHighAccuracy: true, maximumAge: 2000, timeout: 10000 }
    );
  }


  // --- Distance Math ---
  function haversineMeters(lat1, lon1, lat2, lon2) {
    const R = 6371000;
    const dLat = (lat2 - lat1) * Math.PI / 180;
    const dLon = (lon2 - lon1) * Math.PI / 180;
    const a = Math.sin(dLat / 2) * Math.sin(dLat / 2) +
              Math.cos(lat1 * Math.PI / 180) * Math.cos(lat2 * Math.PI / 180) *
              Math.sin(dLon / 2) * Math.sin(dLon / 2);
    return R * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
  }

  // --- Alert Calculation & Test Mode Fallback ---
  function recalculateAlert() {
    // In live mode with backend active, the backend matching engine is the sole source of truth.
    if (state.useBackend && state.wsConnected) return;

    // Only evaluate client-side alert if a test demonstration scenario is explicitly active
    if (!state.isDemoModeActive || !state.ambulance || !state.vehicles[state.myVehicleId]) {
      if (!state.activeAlert) {
        renderHUD();
        updateMapMarkers();
      }
      return;
    }

    const myVeh = state.vehicles[state.myVehicleId];
    const amb = state.ambulance;
    if (!isValidCoordinate(amb.lat, amb.lng) || !isValidCoordinate(myVeh.lat, myVeh.lng)) return;

    const dist = haversineMeters(amb.lat, amb.lng, myVeh.lat, myVeh.lng);
    const isAhead = myVeh.lat > amb.lat;
    const isSameLane = myVeh.lane === amb.lane;

    if (amb.emergency && isAhead && isSameLane && dist <= 600) {
      const relSpeed = Math.max(((amb.speedKmh || 60) - (myVeh.speedKmh || 40)) * 1000 / 3600, 5.0);
      const eta = Math.max(1, Math.round(dist / relSpeed));

      state.activeAlert = {
        toId: state.myVehicleId,
        ambulanceId: amb.id || 'AMB01',
        distance: Math.round(dist),
        eta: eta,
        ambulanceLane: amb.lane || 2,
        emergencyState: true,
        humanMessage: 'Emergency vehicle approaching in your lane. Safely clear the path.'
      };
      startSirenSound();
      triggerVibration();
    } else {
      state.activeAlert = null;
      stopSirenSound();
    }

    renderHUD();
    updateMapMarkers();
  }

  function stepSimulation() {
    // Only advance simulated positions when an explicit test fixture is running
    if (!state.isPlayingSim || !state.isDemoModeActive) return;
    if (!state.ambulance) return;

    state.ambulance.lat += 0.00012;
    if (state.ambulance.lat > 12.9800) {
      state.ambulance.lat = 12.9716;
    }

    Object.values(state.vehicles).forEach(v => {
      v.lat += 0.00004;
      if (v.lat > 12.9820) v.lat = 12.9720;
    });

    recalculateAlert();
  }

  function toggleSimulationPlayback() {
    state.isPlayingSim = !state.isPlayingSim;
    const icon = $('playIcon');
    const txt = $('playText');

    if (state.isPlayingSim) {
      if (icon) icon.textContent = '⏸';
      if (txt) txt.textContent = 'Pause';
      showToast('Demonstration Step Playing');
      if (!state.simTimer) {
        state.simTimer = setInterval(stepSimulation, 1000);
      }
    } else {
      if (icon) icon.textContent = '▶';
      if (txt) txt.textContent = 'Play';
      showToast('Demonstration Step Paused');
      if (state.simTimer) {
        clearInterval(state.simTimer);
        state.simTimer = null;
      }
    }
  }

  function resetSimulationScenario() {
    if (state.simTimer) {
      clearInterval(state.simTimer);
      state.simTimer = null;
    }
    state.isPlayingSim = false;
    state.isDemoModeActive = false;

    // Reset state to empty live mode
    state.ambulance = null;
    state.vehicles = {};
    state.routeCorridor = null;
    state.activeAlert = null;
    stopSirenSound();

    if ($('hudModeBadge')) {
      $('hudModeBadge').textContent = 'LIVE';
      $('hudModeBadge').style.background = 'rgba(34, 197, 94, 0.15)';
      $('hudModeBadge').style.color = '#4ade80';
      $('hudModeBadge').style.borderColor = 'rgba(34, 197, 94, 0.3)';
    }
    if ($('demoSimControls')) $('demoSimControls').style.display = 'none';
    if ($('demoScenarioDetails')) $('demoScenarioDetails').style.display = 'none';

    renderHUD();
    updateMapMarkers();
    showToast('Reset to Live Backend Mode');
    pollBackendStatus();
  }

  // --- Lane Switching Logic ---
  function setMyLane(laneNum) {
    if (laneNum < 1) laneNum = 1;
    if (laneNum > 3) laneNum = 3;

    state.myLane = laneNum;
    if (state.vehicles[state.myVehicleId]) {
      state.vehicles[state.myVehicleId].lane = laneNum;
    }

    // Visual lane selection updates
    [1, 2, 3].forEach(n => {
      const seg = $(`lane${n}Btn`);
      const icon = $(`carIconL${n}`);
      if (seg) seg.classList.toggle('active-vehicle', n === laneNum);
      if (icon) icon.style.display = (n === laneNum) ? 'block' : 'none';
    });

    // Check if lane cleared
    if (state.activeAlert && state.myLane !== state.activeAlert.ambulanceLane) {
      showToast(`Lane cleared! Shifted safely to Lane ${laneNum}`);
      state.activeAlert = null;
      stopSirenSound();
    } else {
      showToast(`Switched to Lane ${laneNum}`);
    }

    // Sync with WebSocket backend if connected
    if (state.useBackend && state.ws && state.ws.readyState === WebSocket.OPEN) {
      sendTelemetryToBackend();
    }

    renderHUD();
    updateMapMarkers();
  }

  // --- WebSocket Connection Management ---
  function getWsBaseUrl() {
    const inputVal = $('wsUrlInput') ? $('wsUrlInput').value.trim() : '';
    if (inputVal) return inputVal;

    // Check for configured global environment variable or window config
    if (window.__EVAS_API_BASE_URL__) {
      return window.__EVAS_API_BASE_URL__.replace(/^http/, 'ws');
    }

    const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const host = window.location.host || (window.location.hostname ? (window.location.hostname + (window.location.port ? ':' + window.location.port : '')) : 'localhost:8000');
    return `${proto}//${host}`;
  }

  function connectBackend() {
    const base = getWsBaseUrl();
    let url;
    if (state.operatingMode === 'AMBULANCE') {
      url = `${base}/ws/ambulance`;
    } else {
      url = `${base}/ws/vehicle/${state.myVehicleId}`;
    }

    showToast(`Connecting to ${url} ...`);
    $('wsStatusBadge').textContent = 'CONNECTING...';
    $('wsStatusBadge').style.color = 'var(--warning)';

    try {
      if (state.ws) {
        try { state.ws.close(); } catch (e) {}
        state.ws = null;
      }
      state.ws = new WebSocket(url);

      state.ws.onopen = () => {
        state.wsConnected = true;
        state.useBackend = true;
        $('backendToggle').checked = true;
        $('statusDot').style.backgroundColor = 'var(--safe)';
        $('statusDot').style.boxShadow = '0 0 8px var(--safe)';
        $('v2vStatusText').textContent = 'ONLINE';
        $('wsStatusBadge').textContent = 'CONNECTED';
        $('wsStatusBadge').style.color = 'var(--safe)';
        $('btnConnectWs').disabled = true;
        $('btnDisconnectWs').disabled = false;
        $('backendModeDesc').textContent = 'Live telemetry stream active';
        showToast('Connected to FastAPI Backend');

        // Immediately send vehicle state if coordinates are available
        sendTelemetryToBackend();
        pollBackendStatus();
      };

      state.ws.onmessage = (event) => {
        state.wsMsgCount++;
        $('wsMsgCount').textContent = state.wsMsgCount;
        try {
          const data = JSON.parse(event.data);
          handleBackendMessage(data);
        } catch (e) {
          console.error('Failed to parse backend message:', e);
        }
      };

      state.ws.onerror = (err) => {
        console.warn('WebSocket error:', err);
      };

      state.ws.onclose = () => {
        state.wsConnected = false;
        state.activeAlert = null;
        stopSirenSound();
        const dot = $('statusDot');
        if (dot) {
          dot.classList.remove('pulsing');
          dot.style.backgroundColor = '#F87171';
          dot.style.boxShadow = 'none';
        }
        if ($('v2vStatusText')) $('v2vStatusText').textContent = 'DISCONNECTED';
        if ($('wsStatusBadge')) {
          $('wsStatusBadge').textContent = 'DISCONNECTED';
          $('wsStatusBadge').style.color = '#F87171';
        }
        if ($('hudModeBadge')) {
          $('hudModeBadge').textContent = state.isDemoModeActive ? 'SIMULATED' : 'DISCONNECTED';
          $('hudModeBadge').style.color = state.isDemoModeActive ? '#EAB308' : '#F87171';
        }
        if ($('btnConnectWs')) $('btnConnectWs').disabled = false;
        if ($('btnDisconnectWs')) $('btnDisconnectWs').disabled = true;
        updateMapTelemetryBanner();
        renderHUD();

        if (state.useBackend) {
          clearTimeout(state.wsReconnectTimer);
          state.wsReconnectTimer = setTimeout(() => {
            if (state.useBackend) connectBackend();
          }, 3000);
        }
      };
    } catch (e) {
      console.error('Failed to create WebSocket:', e);
      showToast('WebSocket connection failed');
      updateMapTelemetryBanner();
    }
  }

  function disconnectBackend(userInitiated = false) {
    if (userInitiated) {
      state.useBackend = false;
      $('backendToggle').checked = false;
      $('backendModeDesc').textContent = 'Running standalone / disconnected';
    }
    clearTimeout(state.wsReconnectTimer);
    if (state.ws) {
      try { state.ws.close(); } catch (e) {}
      state.ws = null;
    }
    state.wsConnected = false;
    updateMapTelemetryBanner();
    showToast('Disconnected from Backend');
  }

  function sendTelemetryToBackend() {
    if (!state.ws || state.ws.readyState !== WebSocket.OPEN) return;

    let lat = null;
    let lng = null;
    if (state.myPosition && isValidCoordinate(state.myPosition.lat, state.myPosition.lng)) {
      lat = state.myPosition.lat;
      lng = state.myPosition.lng;
    } else if (state.operatingMode === 'AMBULANCE' && state.ambulance && isValidCoordinate(state.ambulance.lat, state.ambulance.lng)) {
      lat = state.ambulance.lat;
      lng = state.ambulance.lng;
    } else if (state.vehicles[state.myVehicleId] && isValidCoordinate(state.vehicles[state.myVehicleId].lat, state.vehicles[state.myVehicleId].lng)) {
      lat = state.vehicles[state.myVehicleId].lat;
      lng = state.vehicles[state.myVehicleId].lng;
    }

    // Do not transmit fabricated coordinates if position has not been acquired
    if (!isValidCoordinate(lat, lng)) {
      return;
    }

    let payload;
    if (state.operatingMode === 'AMBULANCE') {
      payload = {
        type: 'telemetry',
        ambulance_id: state.myAmbulanceId || 'AMB01',
        lat: lat,
        lng: lng,
        speed_kmh: (state.speedKmh !== null && state.speedKmh !== undefined) ? state.speedKmh : 0.0,
        heading_deg: state.headingDeg || 0.0,
        emergency: Boolean(state.activeJourney && state.activeJourney.is_active),
        lane: state.assignedAmbulanceLane || 'CENTER',
        ts: Date.now() / 1000.0
      };
    } else {
      payload = {
        type: 'telemetry',
        vehicle_id: state.myVehicleId,
        lat: lat,
        lng: lng,
        speed_kmh: (state.speedKmh !== null && state.speedKmh !== undefined) ? state.speedKmh : 0.0,
        heading_deg: state.headingDeg || 0.0,
        lane: (state.camera && state.camera.lane && state.camera.lane !== 'UNKNOWN') ? state.camera.lane : (state.myLane ? String(state.myLane) : null),
        lane_confidence: (state.camera && state.camera.confidence !== null && state.camera.confidence !== undefined) ? state.camera.confidence : null,
        ts: Date.now() / 1000.0
      };
    }

    try {
      state.ws.send(JSON.stringify(payload));
    } catch (e) {
      console.error('Failed to send telemetry:', e);
    }
  }

  function handleBackendMessage(data) {
    if (!data) return;

    // 1. Emergency Alert Target
    if (data.type === 'emergency_alert' || (data.to_id === state.myVehicleId && data.emergency_state === true)) {
      state.activeAlert = {
        toId: data.to_id,
        ambulanceId: data.ambulance_id || 'AMB01',
        distance: Math.round(data.distance || 0),
        eta: Math.round(data.eta || 0),
        ambulanceLane: data.ambulance_lane || 2,
        emergencyState: true,
        humanMessage: data.human_message || 'Emergency vehicle approaching in your lane.'
      };

      if (isValidCoordinate(data.ambulance_lat, data.ambulance_lon)) {
        if (!state.ambulance) {
          state.ambulance = {
            id: data.ambulance_id || 'AMB01',
            lat: data.ambulance_lat,
            lng: data.ambulance_lon,
            speedKmh: 60,
            headingDeg: 0,
            emergency: true,
            lane: data.ambulance_lane || 2
          };
        } else {
          state.ambulance.lat = data.ambulance_lat;
          state.ambulance.lng = data.ambulance_lon;
          state.ambulance.emergency = true;
          state.ambulance.lane = data.ambulance_lane || 2;
        }
      }

      startSirenSound();
      triggerVibration();
      renderHUD();
      updateMapMarkers();
      return;
    }

    // 2. Emergency Clearance
    if (data.type === 'emergency_clear' || (data.to_id === state.myVehicleId && data.emergency_state === false)) {
      state.activeAlert = null;
      stopSirenSound();
      renderHUD();
      updateMapMarkers();
      return;
    }

    // 3. Fleet & Junction Update
    if (data.type === 'fleet_update') {
      // Ambulance telemetry
      if (data.ambulance && isValidCoordinate(data.ambulance.lat, data.ambulance.lng)) {
        state.ambulance = {
          id: data.ambulance.id || 'AMB01',
          lat: data.ambulance.lat,
          lng: data.ambulance.lng,
          speedKmh: data.ambulance.speed_kmh ?? 0,
          headingDeg: data.ambulance.heading_deg ?? 0,
          lane: data.ambulance.lane || 2,
          emergency: data.ambulance.emergency ?? false,
          ts: data.ambulance.ts || null,
          receivedAt: data.ambulance.received_at || null,
          isStale: Boolean(data.ambulance.is_stale),
          simulated: Boolean(data.ambulance.simulated)
        };
      } else if (data.ambulance === null && !state.isDemoModeActive) {
        state.ambulance = null;
      }

      // Participating vehicles
      if (data.vehicles && typeof data.vehicles === 'object') {
        const freshVehicles = {};
        Object.entries(data.vehicles).forEach(([id, v]) => {
          if (v && isValidCoordinate(v.lat, v.lng)) {
            freshVehicles[id] = {
              id: id,
              lat: v.lat,
              lng: v.lng,
              speedKmh: v.speed_kmh || 0,
              headingDeg: v.heading_deg || 0,
              lane: v.lane !== undefined ? Number(v.lane) : 2
            };
          }
        });
        // Retain own phone GPS position if available
        if (state.myPosition && isValidCoordinate(state.myPosition.lat, state.myPosition.lng)) {
          freshVehicles[state.myVehicleId] = {
            id: state.myVehicleId,
            lat: state.myPosition.lat,
            lng: state.myPosition.lng,
            speedKmh: state.speedKmh || 0,
            headingDeg: state.headingDeg || 0,
            lane: state.myLane
          };
        }
        state.vehicles = freshVehicles;
      }

      // Junction signals
      if (data.junctions && data.junctions['JUNC_01']) {
        updateJunctionUI(data.junctions['JUNC_01']);
      }

      // Active Journey sync from backend
      if (data.active_journey !== undefined) {
        updateAmbulanceJourneyUI(data.active_journey);
      }

      // Route / Corridor geometry
      if (data.route && Array.isArray(data.route)) {
        state.routeCorridor = data.route;
      } else if (data.corridor && Array.isArray(data.corridor)) {
        state.routeCorridor = data.corridor;
      }

      renderHUD();
      updateMapMarkers();
      updateMapCorridor();
    }
  }

  // --- UI Rendering ---
  function renderHUD() {
    const hasAlert = !!state.activeAlert;
    const banner = $('alertBanner');
    const badge = $('navAlertBadge');
    const laneBadge = $('laneStatusBadge');
    const metrics = $('emergencyMetrics');
    const clearActions = $('clearActions');

    // 1. Alert Banner
    if (hasAlert) {
      banner.className = 'alert-banner emergency';
      $('alertTitle').textContent = 'Emergency Vehicle Approaching';
      $('alertSubtitle').textContent = state.activeAlert.humanMessage || 'Approaching behind in your lane';
      $('alertIcon').setAttribute('fill', '#EF4444');
      $('alertDistanceVal').textContent = `${state.activeAlert.distance} m`;
      $('alertEtaVal').textContent = `${state.activeAlert.eta} s`;
      $('alertAmbLaneVal').textContent = `L${state.activeAlert.ambulanceLane}`;

      metrics.style.display = 'grid';
      clearActions.style.display = 'flex';
      badge.classList.add('visible');
      laneBadge.className = 'lane-status-badge danger';
      laneBadge.textContent = 'SAME LANE';

      $('ambDistVal').textContent = state.activeAlert.distance;
      $('ambDistUnit').textContent = 'm';
      $('distIconBox').style.color = 'var(--emergency)';
    } else {
      const isAmbEmergency = state.ambulance && state.ambulance.emergency;
      const isAmbStale = state.ambulance && (state.ambulance.isStale || (state.ambulance.ts && (Date.now() / 1000 - state.ambulance.ts > 20)));
      const hasActiveJourney = state.activeJourney && state.activeJourney.is_active;

      if (!state.wsConnected && !state.isDemoModeActive) {
        banner.className = 'alert-banner';
        $('alertTitle').textContent = 'DISCONNECTED — Status Unknown';
        $('alertSubtitle').textContent = 'Backend WebSocket offline. Cannot verify emergency traffic clearance.';
        $('alertIcon').setAttribute('fill', '#F59E0B');
        laneBadge.className = 'lane-status-badge';
        laneBadge.textContent = 'UNKNOWN';
      } else if (isAmbStale) {
        banner.className = 'alert-banner';
        $('alertTitle').textContent = 'GPS_STALE — Alert Suppressed';
        $('alertSubtitle').textContent = 'Ambulance telemetry is older than 20s. Safety status cannot be confirmed.';
        $('alertIcon').setAttribute('fill', '#F59E0B');
        laneBadge.className = 'lane-status-badge';
        laneBadge.textContent = 'STALE';
      } else if (hasActiveJourney && isAmbEmergency) {
        banner.className = 'alert-banner safe';
        $('alertTitle').textContent = 'Path is Clear';
        $('alertSubtitle').textContent = 'Emergency vehicle active in adjacent corridor.';
        $('alertIcon').setAttribute('fill', '#22C55E');
        laneBadge.className = 'lane-status-badge safe';
        laneBadge.textContent = 'CLEAR';
      } else if (hasActiveJourney) {
        banner.className = 'alert-banner safe';
        $('alertTitle').textContent = 'Ambulance on Standby';
        $('alertSubtitle').textContent = 'Ambulance journey active in non-emergency standby.';
        $('alertIcon').setAttribute('fill', '#22C55E');
        laneBadge.className = 'lane-status-badge safe';
        laneBadge.textContent = 'STANDBY';
      } else {
        banner.className = 'alert-banner safe';
        $('alertTitle').textContent = 'No Active Emergency';
        $('alertSubtitle').textContent = state.isDemoModeActive
          ? 'SIMULATED mode active — no emergency corridor conflict.'
          : 'Connected to backend. No emergency vehicle route corridor currently active.';
        $('alertIcon').setAttribute('fill', '#22C55E');
        laneBadge.className = 'lane-status-badge safe';
        laneBadge.textContent = 'CLEAR';
      }

      metrics.style.display = 'none';
      clearActions.style.display = 'none';
      badge.classList.remove('visible');

      // Distance to ambulance
      const myVeh = state.vehicles[state.myVehicleId] || state.myPosition;
      if (state.ambulance && isValidCoordinate(state.ambulance.lat, state.ambulance.lng) && myVeh && isValidCoordinate(myVeh.lat, myVeh.lng)) {
        const d = Math.round(haversineMeters(state.ambulance.lat, state.ambulance.lng, myVeh.lat, myVeh.lng));
        $('ambDistVal').textContent = d;
        $('ambDistUnit').textContent = 'm';
        $('distIconBox').style.color = 'var(--accent-cyan)';
      } else {
        $('ambDistVal').textContent = '—';
        $('ambDistUnit').textContent = '';
        $('distIconBox').style.color = 'var(--text-muted)';
      }
    }

    // Vehicle Speed Display
    if ($('speedVal')) {
      $('speedVal').textContent = (state.speedKmh !== null && state.speedKmh !== undefined) ? state.speedKmh : '—';
    }

    // 2. Ambulance Lane Beacon on Road lanes
    const ambEmergency = state.ambulance && state.ambulance.emergency;
    const ambLane = state.ambulance ? (state.ambulance.lane || 2) : 0;
    [1, 2, 3].forEach(n => {
      const beacon = $(`beaconLane${n}`);
      if (beacon) {
        beacon.style.display = (ambEmergency && n === ambLane) ? 'block' : 'none';
      }
    });

    // 3. Upcoming Junction HUD card
    if (state.junction && isValidCoordinate(state.junction.lat, state.junction.lng)) {
      $('hudJunctionCard').style.display = 'block';
      $('hudJuncStatusBadge').textContent = state.junction.currentState || 'NORMAL_CYCLE';

      if (state.ambulance && isValidCoordinate(state.ambulance.lat, state.ambulance.lng)) {
        const distToJunc = Math.round(haversineMeters(state.ambulance.lat, state.ambulance.lng, state.junction.lat, state.junction.lng));
        const speedMs = Math.max(5.0, ((state.ambulance.speedKmh || 50) * 1000) / 3600);
        const etaToJunc = Math.max(0, Math.round(distToJunc / speedMs));
        $('hudJuncEta').textContent = `${etaToJunc} s`;
      } else {
        $('hudJuncEta').textContent = '—';
      }

      $('hudJuncPriority').textContent = state.junction.priorityActive
        ? 'PRIORITY HOLD'
        : (state.junction.currentState === 'PRIORITY_TRANSITION' ? 'TRANSITION' : 'IDLE');

      const aLights = (state.junction.lights && state.junction.lights.approach_a) || {};
      $('hudLampRed').className = `mini-lamp red ${aLights.red ? 'on' : ''}`;
      $('hudLampYellow').className = `mini-lamp yellow ${aLights.yellow ? 'on' : ''}`;
      $('hudLampGreen').className = `mini-lamp green ${aLights.green ? 'on' : ''}`;
    } else {
      $('hudJuncEta').textContent = '—';
      $('hudJuncPriority').textContent = 'IDLE';
    }

    // 4. Update HUD Status fields (Normal Vehicle)
    const myVeh = state.vehicles[state.myVehicleId] || state.myPosition;
    if ($('hudGpsCoords')) {
      if (myVeh && isValidCoordinate(myVeh.lat, myVeh.lng)) {
        $('hudGpsCoords').textContent = `${myVeh.lat.toFixed(5)}, ${myVeh.lng.toFixed(5)}`;
        $('hudGpsCoords').style.color = '#4ADE80';
      } else {
        $('hudGpsCoords').textContent = 'Waiting for GPS fix...';
        $('hudGpsCoords').style.color = 'var(--text-muted)';
      }
    }
    if ($('hudGpsStatus')) {
      if (myVeh && isValidCoordinate(myVeh.lat, myVeh.lng)) {
        $('hudGpsStatus').textContent = state.isDemoModeActive ? 'SIMULATED' : 'GPS_READY';
        $('hudGpsStatus').style.color = state.isDemoModeActive ? '#EAB308' : '#4ADE80';
      } else if (window.isSecureContext === false) {
        $('hudGpsStatus').textContent = 'GPS_UNAVAILABLE (HTTP)';
        $('hudGpsStatus').style.color = '#EAB308';
      } else {
        $('hudGpsStatus').textContent = 'GPS_SEARCHING';
        $('hudGpsStatus').style.color = 'var(--text-muted)';
      }
    }
    if ($('hudCamStatus')) {
      const cStatus = (typeof phoneCameraStatus !== 'undefined' && phoneCameraStatus)
        ? phoneCameraStatus
        : (state.cameraEnabled ? 'CAMERA READY' : 'CAMERA OFF');
      $('hudCamStatus').textContent = cStatus;
      if (cStatus === 'LANE DETECTED' || cStatus === 'CAMERA READY') {
        $('hudCamStatus').style.color = '#4ADE80';
      } else if (cStatus === 'CAPTURING STILL IMAGE' || cStatus === 'ANALYSING IMAGE' || cStatus === 'REQUESTING PERMISSION') {
        $('hudCamStatus').style.color = '#38BDF8';
      } else if (cStatus === 'CAMERA UNAVAILABLE' || cStatus === 'ANALYSIS FAILED') {
        $('hudCamStatus').style.color = '#F87171';
      } else {
        $('hudCamStatus').style.color = 'var(--text-muted)';
      }
    }
    if ($('hudConnStatus')) {
      $('hudConnStatus').textContent = state.wsConnected ? 'WEBSOCKET ONLINE' : 'DISCONNECTED';
      $('hudConnStatus').style.color = state.wsConnected ? '#4ADE80' : '#F87171';
    }
    if ($('hudLastUpdate')) {
      const ts = (state.ambulance && state.ambulance.ts) || (myVeh && myVeh.ts) || null;
      $('hudLastUpdate').textContent = ts ? new Date(ts * 1000).toLocaleTimeString() : '—';
    }

    // 5. Update Ambulance Console Status fields
    if ($('ambConnStatus')) {
      $('ambConnStatus').textContent = state.wsConnected ? 'CONNECTED' : 'DISCONNECTED';
      $('ambConnStatus').style.color = state.wsConnected ? '#4ADE80' : '#F87171';
    }
    if ($('ambLastUpdate')) {
      const ts = state.ambulance && state.ambulance.ts;
      $('ambLastUpdate').textContent = ts ? new Date(ts * 1000).toLocaleTimeString() : '—';
    }
    if ($('ambGpsCoords')) {
      if (state.ambulance && isValidCoordinate(state.ambulance.lat, state.ambulance.lng)) {
        const isStale = state.ambulance.ts && (Date.now() / 1000 - state.ambulance.ts > 20);
        $('ambGpsCoords').textContent = `${state.ambulance.lat.toFixed(5)}, ${state.ambulance.lng.toFixed(5)} ${isStale ? '[STALE >20s]' : ''}`;
        $('ambGpsCoords').style.color = isStale ? '#F59E0B' : '#38BDF8';
      } else {
        $('ambGpsCoords').textContent = 'Waiting for valid GPS signal...';
        $('ambGpsCoords').style.color = 'var(--text-muted)';
      }
    }
    if ($('ambCurrentLaneLabel')) {
      const lane = state.assignedAmbulanceLane || 'CENTER';
      const laneNum = lane === 'LEFT' ? 1 : (lane === 'CENTER' ? 2 : 3);
      $('ambCurrentLaneLabel').textContent = `${lane} (L${laneNum})`;
    }
  }

  // --- Junction Signal Controller UI ---
  function updateJunctionUI(jData) {
    if (!jData) return;
    if (!state.junction) {
      state.junction = {
        id: jData.junction_id || 'JUNC_01',
        lat: jData.lat || 12.9740,
        lng: jData.lng || 77.5950,
        currentState: 'NORMAL_CYCLE',
        priorityActive: false,
        hardwareMode: 'SIMULATED',
        lights: {
          approach_a: { red: false, yellow: false, green: true },
          approach_b: { red: true, yellow: false, green: false }
        }
      };
    }

    state.junction.currentState = jData.current_state || state.junction.currentState;
    state.junction.priorityActive = jData.priority_active ?? state.junction.priorityActive;
    state.junction.hardwareMode = jData.hardware_mode || state.junction.hardwareMode;
    state.junction.lights = jData.lights || state.junction.lights;
    if (jData.lat && jData.lng && isValidCoordinate(jData.lat, jData.lng)) {
      state.junction.lat = jData.lat;
      state.junction.lng = jData.lng;
    }

    // Hardware badge
    const hwBadge = $('esp32HwBadge');
    if (hwBadge) {
      if (state.junction.hardwareMode === 'PHYSICAL_ESP32') {
        hwBadge.className = 'badge-pill active';
        hwBadge.textContent = 'ESP32: CONNECTED';
      } else {
        hwBadge.className = 'badge-pill';
        hwBadge.textContent = 'AUTONOMOUS SIMULATION';
      }
    }

    // Sequence state pill
    if ($('juncStatePill')) $('juncStatePill').textContent = state.junction.currentState;
    if ($('juncStateDesc')) {
      if (state.junction.currentState === 'PRIORITY_HOLD') {
        $('juncStateDesc').textContent = 'EMERGENCY PREEMPTION ACTIVE • Approach A Green';
      } else if (state.junction.currentState === 'ALL_RED') {
        $('juncStateDesc').textContent = 'Safety clearance interval • Both approaches Red';
      } else if (state.junction.currentState === 'PRIORITY_TRANSITION') {
        $('juncStateDesc').textContent = 'Preempting Approach B • Yellow change interval';
      } else {
        $('juncStateDesc').textContent = 'Autonomous fixed-time cycle active';
      }
    }

    // Physical LED Signal Lamps (Approach A)
    const lA = (state.junction.lights && state.junction.lights.approach_a) || {};
    if ($('sigARed')) $('sigARed').className = `signal-lamp red ${lA.red ? 'on' : ''}`;
    if ($('sigAYellow')) $('sigAYellow').className = `signal-lamp yellow ${lA.yellow ? 'on' : ''}`;
    if ($('sigAGreen')) $('sigAGreen').className = `signal-lamp green ${lA.green ? 'on' : ''}`;
    if ($('labelAppA')) {
      $('labelAppA').textContent = lA.green ? 'GREEN (CLEARANCE)' : (lA.yellow ? 'AMBER / CAUTION' : 'RED / STOP');
      $('labelAppA').style.color = lA.green ? 'var(--safe)' : (lA.yellow ? 'var(--warning)' : 'var(--emergency)');
    }

    // Physical LED Signal Lamps (Approach B)
    const lB = (state.junction.lights && state.junction.lights.approach_b) || {};
    if ($('sigBRed')) $('sigBRed').className = `signal-lamp red ${lB.red ? 'on' : ''}`;
    if ($('sigBYellow')) $('sigBYellow').className = `signal-lamp yellow ${lB.yellow ? 'on' : ''}`;
    if ($('sigBGreen')) $('sigBGreen').className = `signal-lamp green ${lB.green ? 'on' : ''}`;
    if ($('labelAppB')) {
      $('labelAppB').textContent = lB.green ? 'GREEN (CROSS-TRAFFIC)' : (lB.yellow ? 'AMBER / CAUTION' : 'RED / STOP');
      $('labelAppB').style.color = lB.green ? 'var(--safe)' : (lB.yellow ? 'var(--warning)' : 'var(--emergency)');
    }

    // Distance and ETA (only calculated when both positions are valid)
    if (state.ambulance && isValidCoordinate(state.ambulance.lat, state.ambulance.lng) && isValidCoordinate(state.junction.lat, state.junction.lng)) {
      const distToJunc = Math.round(haversineMeters(state.ambulance.lat, state.ambulance.lng, state.junction.lat, state.junction.lng));
      const speedMs = Math.max(5.0, ((state.ambulance.speedKmh || 50) * 1000) / 3600);
      const etaToJunc = Math.max(0, Math.round(distToJunc / speedMs));
      if ($('juncDistVal')) $('juncDistVal').textContent = `${distToJunc} m`;
      if ($('juncEtaVal')) $('juncEtaVal').textContent = `${etaToJunc} s`;
    } else {
      if ($('juncDistVal')) $('juncDistVal').textContent = '— m';
      if ($('juncEtaVal')) $('juncEtaVal').textContent = '— s';
    }

    const pBadge = $('priorityStatusBadge');
    if (pBadge) {
      if (state.junction.priorityActive) {
        pBadge.className = 'badge-pill active';
        pBadge.textContent = 'PRIORITY_HOLD ACTIVE';
      } else if (state.junction.currentState === 'PRIORITY_TRANSITION') {
        pBadge.className = 'badge-pill active';
        pBadge.textContent = 'PRIORITY TRANSITION';
      } else {
        pBadge.className = 'badge-pill';
        pBadge.textContent = 'IDLE';
      }
    }

    // Sync Ambulance Junction Card
    if ($('ambJuncStatusBadge')) $('ambJuncStatusBadge').textContent = state.junction.currentState || 'NORMAL_CYCLE';
    const ambLamps = (state.junction.lights && state.junction.lights.approach_a) || {};
    if ($('ambLampRed')) $('ambLampRed').className = `mini-lamp red ${ambLamps.red ? 'on' : ''}`;
    if ($('ambLampYellow')) $('ambLampYellow').className = `mini-lamp yellow ${ambLamps.yellow ? 'on' : ''}`;
    if ($('ambLampGreen')) $('ambLampGreen').className = `mini-lamp green ${ambLamps.green ? 'on' : ''}`;

    if (state.ambulance && isValidCoordinate(state.ambulance.lat, state.ambulance.lng) && isValidCoordinate(state.junction.lat, state.junction.lng)) {
      const distToJunc = Math.round(haversineMeters(state.ambulance.lat, state.ambulance.lng, state.junction.lat, state.junction.lng));
      const speedMs = Math.max(5.0, ((state.ambulance.speedKmh || 50) * 1000) / 3600);
      const etaToJunc = Math.max(0, Math.round(distToJunc / speedMs));
      if ($('ambJuncEta')) $('ambJuncEta').textContent = `${etaToJunc} s`;
    } else {
      if ($('ambJuncEta')) $('ambJuncEta').textContent = '—';
    }

    if ($('ambJuncPriority')) {
      $('ambJuncPriority').textContent = state.junction.priorityActive
        ? 'PRIORITY HOLD'
        : (state.junction.currentState === 'PRIORITY_TRANSITION' ? 'TRANSITION' : 'IDLE');
    }
  }

  // --- Phone-Based Camera AI Ingestion (Strict 5s Still-Photo Capture) ---
  let phoneMediaStream = null;
  let phoneCaptureIntervalTimer = null;
  let isCapturingStill = false;
  let phoneCameraStatus = 'CAMERA OFF';

  function setPhoneCameraStatus(newStatus, detail) {
    phoneCameraStatus = newStatus;
    const isReady = (
      newStatus === 'CAMERA READY' ||
      newStatus === 'CAPTURING STILL IMAGE' ||
      newStatus === 'ANALYSING IMAGE' ||
      newStatus === 'LANE DETECTED'
    );
    state.cameraEnabled = isReady;

    if ($('hudCamStatus')) {
      $('hudCamStatus').textContent = newStatus;
      if (newStatus === 'LANE DETECTED' || newStatus === 'CAMERA READY') {
        $('hudCamStatus').style.color = '#4ADE80';
      } else if (newStatus === 'CAPTURING STILL IMAGE' || newStatus === 'ANALYSING IMAGE' || newStatus === 'REQUESTING PERMISSION') {
        $('hudCamStatus').style.color = '#38BDF8';
      } else if (newStatus === 'CAMERA UNAVAILABLE' || newStatus === 'ANALYSIS FAILED') {
        $('hudCamStatus').style.color = '#F87171';
      } else {
        $('hudCamStatus').style.color = 'var(--text-muted)';
      }
    }

    if ($('cameraAccessPill')) {
      $('cameraAccessPill').textContent = `ACCESS: ${newStatus}`;
      if (isReady) {
        $('cameraAccessPill').style.background = 'rgba(34, 197, 94, 0.2)';
        $('cameraAccessPill').style.color = '#4ade80';
        $('cameraAccessPill').style.borderColor = 'rgba(34, 197, 94, 0.4)';
      } else if (newStatus === 'CAMERA UNAVAILABLE' || newStatus === 'ANALYSIS FAILED') {
        $('cameraAccessPill').style.background = 'rgba(239, 68, 68, 0.2)';
        $('cameraAccessPill').style.color = '#f87171';
        $('cameraAccessPill').style.borderColor = 'rgba(239, 68, 68, 0.4)';
      } else {
        $('cameraAccessPill').style.background = 'rgba(239, 68, 68, 0.2)';
        $('cameraAccessPill').style.color = '#f87171';
        $('cameraAccessPill').style.borderColor = 'rgba(239, 68, 68, 0.4)';
      }
    }

    if ($('btnCameraTurnOn') && $('btnCameraTurnOff')) {
      if (isReady) {
        $('btnCameraTurnOn').classList.add('active');
        $('btnCameraTurnOff').classList.remove('active');
      } else {
        $('btnCameraTurnOff').classList.add('active');
        $('btnCameraTurnOn').classList.remove('active');
      }
    }

    if ($('cameraAccessStatusText')) {
      if (newStatus === 'CAMERA OFF') {
        $('cameraAccessStatusText').innerHTML = 'Camera access is <strong>CAMERA OFF</strong>. Phone rear camera hardware is released.';
      } else if (newStatus === 'REQUESTING PERMISSION') {
        $('cameraAccessStatusText').innerHTML = '<strong>REQUESTING PERMISSION:</strong> Please allow rear camera and location access in your browser.';
      } else if (newStatus === 'CAMERA UNAVAILABLE') {
        $('cameraAccessStatusText').innerHTML = `<span style="color: #f87171;"><strong>CAMERA UNAVAILABLE:</strong> ${detail || 'Camera hardware could not be opened.'}</span>`;
      } else if (newStatus === 'ANALYSIS FAILED') {
        $('cameraAccessStatusText').innerHTML = `<span style="color: #f87171;"><strong>ANALYSIS FAILED:</strong> ${detail || 'Backend image analysis failed.'}</span>`;
      } else {
        $('cameraAccessStatusText').innerHTML = `Smartphone rear camera captures <strong>1 still photo every 5s</strong>. Video recording/streaming is strictly disabled.`;
      }
    }

    if ($('cameraSourceBadge')) {
      $('cameraSourceBadge').textContent = isReady ? 'PHONE REAR CAMERA' : 'CAMERA OFF';
    }

    if ($('cameraFpsPill')) {
      $('cameraFpsPill').textContent = isReady ? 'STILL PHOTO (5s)' : 'OFF';
    }

    if ($('camCaptureStatus')) {
      $('camCaptureStatus').textContent = newStatus;
      if (isReady) {
        $('camCaptureStatus').style.color = 'var(--safe)';
      } else if (newStatus === 'CAMERA UNAVAILABLE' || newStatus === 'ANALYSIS FAILED') {
        $('camCaptureStatus').style.color = 'var(--danger)';
      } else {
        $('camCaptureStatus').style.color = 'var(--text-muted)';
      }
    }
  }

  async function startPhoneCamera() {
    if (state.operatingMode === 'AMBULANCE') {
      console.log('Ambulance mode does not require camera access.');
      return;
    }

    if (phoneMediaStream) {
      setPhoneCameraStatus('CAMERA READY');
      return;
    }

    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      const needsHttps = window.isSecureContext === false;
      const reason = needsHttps
        ? 'Smartphone camera requires HTTPS (or localhost). Current HTTP LAN origin is blocked by browser security.'
        : 'Browser getUserMedia API not supported';
      setPhoneCameraStatus('CAMERA UNAVAILABLE', reason);
      showToast(needsHttps ? 'Camera requires HTTPS on remote phones!' : 'Camera API not supported in this browser.');
      return;
    }

    setPhoneCameraStatus('REQUESTING PERMISSION');
    showToast('Requesting smartphone rear-camera permission...');

    try {
      const constraints = {
        video: {
          facingMode: { ideal: 'environment' },
          width: { ideal: 640 },
          height: { ideal: 480 }
        },
        audio: false
      };
      const stream = await navigator.mediaDevices.getUserMedia(constraints);
      phoneMediaStream = stream;

      const videoEl = $('phoneCameraVideo');
      if (videoEl) {
        videoEl.srcObject = stream;
        videoEl.play().catch(() => {});
      }

      setPhoneCameraStatus('CAMERA READY');
      showToast('Rear camera connected! Starting 5-second still capture...');

      // Notify backend that camera is active
      fetch('/api/camera/access', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ enabled: true, vehicle_id: state.myVehicleId, source: 'smartphone_rear_camera' })
      }).catch(() => {});

      // Take initial still photo capture after video stream settles
      setTimeout(() => {
        captureAndAnalyzeStillPhoto();
      }, 700);

      // Start strict 5-second capture interval
      if (phoneCaptureIntervalTimer) clearInterval(phoneCaptureIntervalTimer);
      phoneCaptureIntervalTimer = setInterval(() => {
        if (state.cameraEnabled && phoneMediaStream && state.operatingMode === 'NORMAL_VEHICLE') {
          captureAndAnalyzeStillPhoto();
        }
      }, 5000);

    } catch (err) {
      console.warn('Phone camera getUserMedia error:', err);
      if (err.name === 'NotAllowedError' || err.name === 'PermissionDeniedError') {
        setPhoneCameraStatus('CAMERA UNAVAILABLE', 'Permission denied by user. Allow camera in browser settings.');
        showToast('Camera permission denied.');
      } else if (err.name === 'NotFoundError' || err.name === 'DevicesNotFoundError') {
        setPhoneCameraStatus('CAMERA UNAVAILABLE', 'No rear camera found on device.');
        showToast('No camera hardware found.');
      } else {
        setPhoneCameraStatus('CAMERA UNAVAILABLE', err.message || 'Camera acquisition failed.');
        showToast('Camera error: ' + (err.message || err.name));
      }
    }
  }

  function stopPhoneCamera() {
    if (phoneCaptureIntervalTimer) {
      clearInterval(phoneCaptureIntervalTimer);
      phoneCaptureIntervalTimer = null;
    }

    if (phoneMediaStream) {
      phoneMediaStream.getTracks().forEach(track => {
        try { track.stop(); } catch (e) {}
      });
      phoneMediaStream = null;
    }

    const videoEl = $('phoneCameraVideo');
    if (videoEl) {
      videoEl.srcObject = null;
    }

    setPhoneCameraStatus('CAMERA OFF');

    // Notify backend
    fetch('/api/camera/access', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ enabled: false, vehicle_id: state.myVehicleId })
    }).catch(() => {});
  }

  async function captureAndAnalyzeStillPhoto() {
    if (isCapturingStill) {
      // Avoid overlapping requests
      return;
    }

    if (!phoneMediaStream) {
      return;
    }

    const videoEl = $('phoneCameraVideo');
    const canvas = $('phoneCameraCanvas') || document.createElement('canvas');

    if (!videoEl || videoEl.readyState < 2) {
      // Video not ready yet
      return;
    }

    isCapturingStill = true;
    setPhoneCameraStatus('CAPTURING STILL IMAGE');

    try {
      const w = videoEl.videoWidth || 640;
      const h = videoEl.videoHeight || 480;
      canvas.width = w;
      canvas.height = h;

      const ctx = canvas.getContext('2d');
      ctx.drawImage(videoEl, 0, 0, w, h);

      // Convert to JPEG blob
      const blob = await new Promise(resolve => canvas.toBlob(resolve, 'image/jpeg', 0.85));
      if (!blob) {
        throw new Error('Canvas blob conversion failed');
      }

      setPhoneCameraStatus('ANALYSING IMAGE');

      const formData = new FormData();
      formData.append('file', blob, 'still_frame.jpg');

      // Include GPS coordinates if available
      let queryParams = '';
      if (state.myPosition && isValidCoordinate(state.myPosition.lat, state.myPosition.lng)) {
        queryParams = `?lat=${state.myPosition.lat}&lng=${state.myPosition.lng}`;
        if (state.headingDeg !== null && state.headingDeg !== undefined && !isNaN(state.headingDeg)) {
          queryParams += `&heading_deg=${Math.max(0, Math.min(359.9, state.headingDeg))}`;
        }
        if (state.speedKmh !== null && state.speedKmh !== undefined && !isNaN(state.speedKmh)) {
          queryParams += `&speed_kmh=${Math.max(0, state.speedKmh)}`;
        }
      }

      const uploadUrl = `/api/camera/frame/${encodeURIComponent(state.myVehicleId)}${queryParams}`;
      const res = await fetch(uploadUrl, {
        method: 'POST',
        body: formData,
        signal: AbortSignal.timeout(10000)
      });

      if (!res.ok) {
        const errJson = await res.json().catch(() => ({}));
        throw new Error(errJson.detail || `HTTP ${res.status}`);
      }

      const data = await res.json();
      const resObj = data.result;

      if (resObj && resObj.lane) {
        setPhoneCameraStatus(resObj.lane !== 'UNKNOWN' ? 'LANE DETECTED' : 'CAMERA READY');

        // Update state
        state.camera.lane = resObj.lane;
        state.camera.confidence = resObj.lane_confidence;
        state.camera.totalLanes = resObj.total_lanes;
        state.camera.directionLanes = resObj.direction_lanes;
        state.camera.roadName = resObj.road_name;
        state.camera.dataSource = resObj.data_source;
        state.camera.latencyMs = resObj.processing_time_ms;

        // Update HUD & full honest AI diagnostics
        if ($('camLaneVal')) {
          const hasLane = resObj.lane !== 'UNKNOWN';
          $('camLaneVal').textContent = hasLane ? resObj.lane : `UNKNOWN (${resObj.failure_reason || 'Insufficient Visibility'})`;
          $('camLaneVal').style.color = hasLane ? (resObj.lane === 'CENTER' ? 'var(--safe)' : 'var(--warning)') : 'var(--text-muted)';
        }
        if ($('camConfVal')) {
          $('camConfVal').textContent = (resObj.lane_confidence !== null && resObj.lane_confidence !== undefined)
            ? `${Math.round(resObj.lane_confidence * 100)}%`
            : '—';
        }
        if ($('camOffsetVal')) {
          $('camOffsetVal').textContent = (resObj.lateral_offset_m !== null && resObj.lateral_offset_m !== undefined)
            ? `${resObj.lateral_offset_m.toFixed(2)} m`
            : '—';
        }
        if ($('camLightVal')) {
          $('camLightVal').textContent = resObj.lighting_condition || 'UNKNOWN';
        }
        if ($('camModelBadge')) {
          $('camModelBadge').textContent = resObj.model_type === 'pytorch_lane_net'
            ? `PyTorch CNN (${resObj.device || 'cpu'})`
            : `CV Fallback${resObj.model_loaded ? ' (PyTorch Aux Loaded)' : ''}`;
        }
        if ($('camTotalLanesVal')) {
          $('camTotalLanesVal').textContent = resObj.total_lanes ? `${resObj.total_lanes} (${resObj.direction_lanes ? resObj.direction_lanes + ' Fwd' : ''})` : 'Not in OSM';
        }
        if ($('camSourceVal')) {
          $('camSourceVal').textContent = resObj.data_source;
        }
        if ($('camRoadNameVal')) {
          $('camRoadNameVal').textContent = resObj.road_name || 'Unmapped road segment';
        }
        if ($('camLatencyVal')) {
          $('camLatencyVal').textContent = `${resObj.processing_time_ms || 0} ms`;
        }
        if ($('camLastCaptureTime')) {
          $('camLastCaptureTime').textContent = new Date().toLocaleTimeString();
        }

        // Preview overlay
        if (resObj.overlay_frame_b64) {
          const feed = $('cameraLiveFeed');
          if (feed) feed.src = 'data:image/jpeg;base64,' + resObj.overlay_frame_b64;
        }

        // Reflect vehicle lane on Driver HUD lane widget
        if (state.vehicles[state.myVehicleId]) {
          state.vehicles[state.myVehicleId].lane = resObj.lane;
          state.vehicles[state.myVehicleId].laneConfidence = resObj.lane_confidence;
        }
        let laneNum = 2;
        if (resObj.lane_index) {
          laneNum = Math.min(3, Math.max(1, resObj.lane_index));
        } else if (resObj.lane === 'LEFT') {
          laneNum = 1;
        } else if (resObj.lane === 'RIGHT') {
          laneNum = 3;
        }
        setMyLane(laneNum);

      } else {
        setPhoneCameraStatus('CAMERA READY');
      }

    } catch (err) {
      console.warn('Still photo capture/analysis error:', err);
      setPhoneCameraStatus('ANALYSIS FAILED', err.message);
    } finally {
      isCapturingStill = false;
    }
  }

  async function pollCameraTelemetry() {
    // Sync backend settings e.g. diagnostic retention
    try {
      const res = await fetch('/api/camera/status');
      if (!res.ok) return;
      const data = await res.json();
      if ($('retentionToggle') && data.diagnostic_retention !== undefined) {
        $('retentionToggle').checked = Boolean(data.diagnostic_retention);
      }
    } catch (e) {}
  }

  // ==========================================================================
  // MAP DELEGATION TO INDEPENDENT MODULE (frontend/map.js -> window.EVASMap)
  // ==========================================================================
  function attachMapToCurrentView() {
    if (window.EVASMap) {
      window.EVASMap.attachToView(state.currentTab, state.operatingMode);
    }
  }

  function initLeafletMap() {
    if (!window.EVASMap) return;
    window.EVASMap.init({
      tileUrl: `${window.location.origin}/api/map/tiles/{z}/{x}/{y}.png`,
      onToast: showToast,
    });
    updateMapMarkers();
    updateMapCorridor();
    attachMapToCurrentView();
  }

  function updateMapMarkers() {
    if (window.EVASMap) {
      const dest = state.destinationLocation || (
        state.activeJourney && isValidCoordinate(state.activeJourney.destination_lat, state.activeJourney.destination_lng)
          ? { lat: state.activeJourney.destination_lat, lng: state.activeJourney.destination_lng, label: state.activeJourney.destination_name }
          : null
      );
      window.EVASMap.updateMarkers({
        ambulance: state.ambulance,
        myPosition: state.myPosition,
        myVehicleId: state.myVehicleId,
        vehicles: state.vehicles,
        destination: dest,
        junction: state.junction,
      });
    }
    updateMapTelemetryBanner();
  }

  function updateMapCorridor() {
    if (!window.EVASMap) return;
    let pts = [];
    if (state.activeJourney && Array.isArray(state.activeJourney.route_points) && state.activeJourney.route_points.length >= 2) {
      pts = state.activeJourney.route_points;
    } else if (Array.isArray(state.activeRoutePoints) && state.activeRoutePoints.length >= 2) {
      pts = state.activeRoutePoints;
    }
    window.EVASMap.updateRoute(pts);
  }

  function updateMapTelemetryBanner() {
    const dot = $('mapStatusDot');
    const txt = $('mapStatusText');
    if (!dot || !txt) return;

    if (!state.wsConnected) {
      dot.className = 'status-indicator-dot waiting';
      txt.textContent = 'Disconnected from backend • Reconnecting...';
    } else if (state.isDemoModeActive) {
      dot.className = 'status-indicator-dot live';
      dot.style.background = '#eab308';
      txt.textContent = 'Demo Mode Active • Simulated Fleet Telemetry';
    } else if (state.ambulance && isValidCoordinate(state.ambulance.lat, state.ambulance.lng)) {
      dot.className = 'status-indicator-dot live';
      dot.style.background = '#22c55e';
      const ambId = state.ambulance.id || 'AMB01';
      const isEmg = state.ambulance.emergency ? 'EMERGENCY' : 'STANDBY';
      const isStale = state.ambulance.ts && (Date.now() / 1000 - state.ambulance.ts > 20);
      txt.textContent = `Live Telemetry Active • ${ambId} (${isEmg}) • ${Object.keys(state.vehicles).length} Connected Vehicles ${isStale ? '• [GPS STALE >20s]' : ''}`;
    } else {
      dot.className = 'status-indicator-dot waiting';
      const numVehicles = Object.keys(state.vehicles).length;
      txt.textContent = numVehicles > 0
        ? `Connected • ${numVehicles} vehicle(s) live • Waiting for ambulance journey...`
        : 'Waiting for live backend telemetry...';
    }
  }

  function centerOnAmbulance() {
    if (window.EVASMap) window.EVASMap.centerAmbulance();
  }

  function centerOnMe() {
    if (window.EVASMap) window.EVASMap.centerVehicle();
  }

  function fitRouteBounds() {
    if (window.EVASMap) window.EVASMap.fitRoute();
  }

  // ==========================================================================
  // LOCATION AUTOCOMPLETE & NOMINATIM SEARCH
  // ==========================================================================
  const LOCATION_PRESETS = [
    { name: "Victoria Hospital, Fort", lat: 12.9641, lng: 77.5756, sub: "Emergency Hospital • Fort / City Market" },
    { name: "Bowring & Lady Curzon Hospital, Shivaji Nagar", lat: 12.9833, lng: 77.6053, sub: "Government Hospital • Tasker Town" },
    { name: "Manipal Hospital, Old Airport Road", lat: 12.9587, lng: 77.6483, sub: "Multispeciality Hospital • HAL" },
    { name: "Fortis Hospital, Bannerghatta Road", lat: 12.8932, lng: 77.5976, sub: "Super Speciality Hospital • Bannerghatta" },
    { name: "St. John's Medical College Hospital", lat: 12.9309, lng: 77.6209, sub: "Tertiary Hospital • Koramangala" },
    { name: "Apollo Hospital, Jayanagar", lat: 12.9298, lng: 77.5833, sub: "Speciality Hospital • 4th Block Jayanagar" },
    { name: "MG Road Metro Station", lat: 12.9754, lng: 77.6068, sub: "Corridor Intersection • MG Road" },
    { name: "Brigade Road & Residency Road Junction", lat: 12.9716, lng: 77.6070, sub: "Junction JUNC_01 • Bangalore CBD" },
    { name: "Kempegowda Bus Station Majestic", lat: 12.9778, lng: 77.5727, sub: "Central Transit Station" },
    { name: "Indiranagar 100 Feet Road", lat: 12.9698, lng: 77.6416, sub: "Major Commercial Corridor" }
  ];

  function parseCoordinatesString(text) {
    if (!text) return null;
    const parts = text.split(/[\s,]+/);
    if (parts.length >= 2) {
      const lat = parseFloat(parts[0]);
      const lng = parseFloat(parts[1]);
      if (isValidCoordinate(lat, lng)) {
        return { lat, lng, name: `GPS: ${lat.toFixed(4)}, ${lng.toFixed(4)}` };
      }
    }
    return null;
  }

  function setupLocationAutocomplete(inputId, dropdownId, onSelect) {
    const input = $(inputId);
    const dropdown = $(dropdownId);
    if (!input || !dropdown) return;

    let debounceTimer = null;

    function renderSuggestions(list) {
      if (!list || list.length === 0) {
        dropdown.style.display = 'none';
        dropdown.innerHTML = '';
        return;
      }

      dropdown.innerHTML = list.map((item, idx) => `
        <div class="suggestion-item" data-idx="${idx}">
          <span class="suggestion-title">${item.name}</span>
          <span class="suggestion-sub">${item.sub || `${item.lat.toFixed(4)}, ${item.lng.toFixed(4)}`}</span>
        </div>
      `).join('');
      dropdown.style.display = 'block';

      dropdown.querySelectorAll('.suggestion-item').forEach(el => {
        el.addEventListener('mousedown', (e) => {
          e.preventDefault();
          const idx = parseInt(el.getAttribute('data-idx'), 10);
          const selected = list[idx];
          if (selected) {
            input.value = selected.name;
            dropdown.style.display = 'none';
            onSelect(selected);
          }
        });
      });
    }

    input.addEventListener('focus', () => {
      const q = input.value.trim().toLowerCase();
      if (!q) {
        renderSuggestions(LOCATION_PRESETS.slice(0, 5));
      }
    });

    input.addEventListener('input', () => {
      clearTimeout(debounceTimer);
      const q = input.value.trim();
      if (!q) {
        renderSuggestions(LOCATION_PRESETS.slice(0, 5));
        return;
      }

      const coords = parseCoordinatesString(q);
      if (coords) {
        renderSuggestions([coords]);
        return;
      }

      const filtered = LOCATION_PRESETS.filter(p =>
        p.name.toLowerCase().includes(q.toLowerCase()) ||
        (p.sub && p.sub.toLowerCase().includes(q.toLowerCase()))
      );

      renderSuggestions(filtered);

      if (q.length >= 3) {
        debounceTimer = setTimeout(async () => {
          try {
            const url = `https://nominatim.openstreetmap.org/search?format=json&q=${encodeURIComponent(q)}&countrycodes=in&limit=4`;
            const res = await fetch(url, { headers: { 'Accept': 'application/json' } });
            if (res.ok) {
              const data = await res.json();
              const osmItems = data.map(item => ({
                name: item.display_name.split(',').slice(0, 2).join(','),
                lat: parseFloat(item.lat),
                lng: parseFloat(item.lon),
                sub: item.display_name
              }));
              const combined = [...filtered, ...osmItems];
              renderSuggestions(combined.slice(0, 6));
            }
          } catch (e) {}
        }, 350);
      }
    });

    input.addEventListener('blur', () => {
      setTimeout(() => {
        dropdown.style.display = 'none';
      }, 200);
    });
  }

  // ==========================================================================
  // AMBULANCE OPERATIONAL WORKFLOW & ROUTING (PHASE 3A)
  // ==========================================================================
  async function calculateRoutePreview() {
    const originText = ($('ambStartInput') ? $('ambStartInput').value.trim() : '');
    const destText = ($('ambDestInput') ? $('ambDestInput').value.trim() : '');
    const notice = $('ambRouteStatusNotice');

    function showNotice(msg, type = 'info') {
      if (!notice) return;
      notice.style.display = 'block';
      notice.style.color = type === 'error' ? '#F87171' : type === 'success' ? '#4ADE80' : '#38BDF8';
      notice.style.backgroundColor = type === 'error' ? 'rgba(239, 68, 68, 0.15)' : type === 'success' ? 'rgba(34, 197, 94, 0.15)' : 'rgba(56, 189, 248, 0.15)';
      notice.style.border = `1px solid ${type === 'error' ? '#EF4444' : type === 'success' ? '#22C55E' : '#38BDF8'}`;
      notice.textContent = msg;
    }

    if (!originText || !destText) {
      showToast('Please provide both Start Location and Destination');
      showNotice('Please provide both Start Location and Destination', 'error');
      return;
    }

    // Resolve Origin Coordinates
    let startLat = state.originLocation ? state.originLocation.lat : null;
    let startLng = state.originLocation ? state.originLocation.lng : null;

    if (!isValidCoordinate(startLat, startLng)) {
      const parsed = parseCoordinatesString(originText);
      if (parsed) {
        startLat = parsed.lat;
        startLng = parsed.lng;
      } else if (state.myPosition && isValidCoordinate(state.myPosition.lat, state.myPosition.lng)) {
        startLat = state.myPosition.lat;
        startLng = state.myPosition.lng;
      } else {
        const found = LOCATION_PRESETS.find(p => p.name.toLowerCase().includes(originText.toLowerCase()));
        if (found) {
          startLat = found.lat;
          startLng = found.lng;
        }
      }
    }

    // Resolve Destination Coordinates
    let destLat = state.destinationLocation ? state.destinationLocation.lat : null;
    let destLng = state.destinationLocation ? state.destinationLocation.lng : null;

    if (!isValidCoordinate(destLat, destLng)) {
      const parsed = parseCoordinatesString(destText);
      if (parsed) {
        destLat = parsed.lat;
        destLng = parsed.lng;
      } else {
        const found = LOCATION_PRESETS.find(p => p.name.toLowerCase().includes(destText.toLowerCase()));
        if (found) {
          destLat = found.lat;
          destLng = found.lng;
        }
      }
    }

    if (!isValidCoordinate(startLat, startLng) || !isValidCoordinate(destLat, destLng)) {
      showToast('Resolving geographic coordinates...');
      showNotice('Resolving location coordinates via OpenStreetMap...', 'info');
      try {
        if (!isValidCoordinate(startLat, startLng)) {
          const res1 = await fetch(`https://nominatim.openstreetmap.org/search?format=json&q=${encodeURIComponent(originText)}&limit=1`);
          const data1 = await res1.json();
          if (data1 && data1.length > 0) {
            startLat = parseFloat(data1[0].lat);
            startLng = parseFloat(data1[0].lon);
          }
        }
        if (!isValidCoordinate(destLat, destLng)) {
          const res2 = await fetch(`https://nominatim.openstreetmap.org/search?format=json&q=${encodeURIComponent(destText)}&limit=1`);
          const data2 = await res2.json();
          if (data2 && data2.length > 0) {
            destLat = parseFloat(data2[0].lat);
            destLng = parseFloat(data2[0].lon);
          }
        }
      } catch (e) {}
    }

    if (!isValidCoordinate(startLat, startLng) || !isValidCoordinate(destLat, destLng)) {
      showToast('Could not resolve coordinates for start or destination.');
      showNotice('Could not resolve coordinates. Select from autocomplete or enter lat,lng (e.g. 12.9716, 77.5946)', 'error');
      return;
    }

    state.originLocation = { lat: startLat, lng: startLng, name: originText };
    state.destinationLocation = { lat: destLat, lng: destLng, name: destText };

    showToast('Calculating road-following route with OSRM...');
    showNotice('Calculating road route with OSRM...', 'info');

    let routeData = null;

    // Try backend /api/journey/route first (or custom external OSRM server if configured)
    const isExternalOsrm = state.routingUrl && !state.routingUrl.includes('/api/journey/route');
    if (isExternalOsrm) {
      try {
        const osrmUrl = `${state.routingUrl.replace(/\/$/, '')}/route/v1/driving/${startLng.toFixed(6)},${startLat.toFixed(6)};${destLng.toFixed(6)},${destLat.toFixed(6)}?overview=full&geometries=geojson`;
        const res = await fetch(osrmUrl, { signal: AbortSignal.timeout(4500) });
        if (res.ok) {
          const json = await res.json();
          if (json.code === 'Ok' && json.routes && json.routes[0]) {
            const r = json.routes[0];
            routeData = {
              points: r.geometry.coordinates.map(c => ({ lat: c[1], lng: c[0] })),
              distance_m: r.distance,
              duration_s: r.duration,
              source: 'OSRM'
            };
          }
        }
      } catch (e) {
        console.warn('Direct OSRM fetch failed, falling back to backend route endpoint:', e);
      }
    }

    if (!routeData) {
      try {
        const backendRouteUrl = `/api/journey/route?origin_lat=${startLat}&origin_lng=${startLng}&dest_lat=${destLat}&dest_lng=${destLng}`;
        const res = await fetch(backendRouteUrl, { signal: AbortSignal.timeout(5000) });
        if (res.ok) {
          const json = await res.json();
          if (json.points && json.points.length >= 2) {
            routeData = {
              points: json.points,
              distance_m: json.distance_meters,
              duration_s: json.duration_seconds,
              source: json.source || 'OSRM'
            };
          }
        }
      } catch (e) {
        console.warn('Backend route calculation failed:', e);
      }
    }

    if (!routeData || !routeData.points || routeData.points.length < 2) {
      showToast('Route calculation failed. Check network or server status.');
      showNotice('Routing unavailable. Check network or routing server.', 'error');
      return;
    }

    state.activeRoutePoints = routeData.points;
    const distKm = (routeData.distance_m / 1000).toFixed(1);
    const durationMin = Math.round(routeData.duration_s / 60);

    if ($('ambRouteDistVal')) $('ambRouteDistVal').textContent = `${distKm} km`;
    if ($('ambRouteEtaVal')) $('ambRouteEtaVal').textContent = `${durationMin} min`;
    if ($('btnStartJourney')) $('btnStartJourney').disabled = false;

    updateMapCorridor();
    updateMapMarkers();
    fitRouteBounds();

    showToast(`Route preview ready: ${distKm} km (~${durationMin} min)`);
    showNotice(`✓ Road route computed (${routeData.source}): ${distKm} km, ~${durationMin} min. Click "START JOURNEY" to dispatch clearance.`, 'success');
  }

  async function startEmergencyJourney() {
    const ambId = state.myAmbulanceId || 'AMB01';
    const origin = ($('ambStartInput') ? $('ambStartInput').value.trim() : '');
    const destination = ($('ambDestInput') ? $('ambDestInput').value.trim() : '');
    const notice = $('ambRouteStatusNotice');

    if (!origin || !destination) {
      showToast('Please enter both origin and destination');
      return;
    }

    if (!state.activeRoutePoints || state.activeRoutePoints.length < 2) {
      showToast('Please click "Calculate & Preview Route" first');
      return;
    }

    const startLat = state.activeRoutePoints[0].lat;
    const startLng = state.activeRoutePoints[0].lng;
    const destLat = state.activeRoutePoints[state.activeRoutePoints.length - 1].lat;
    const destLng = state.activeRoutePoints[state.activeRoutePoints.length - 1].lng;

    const distText = $('ambRouteDistVal')?.textContent || '0';
    const etaText = $('ambRouteEtaVal')?.textContent || '0';

    const payload = {
      ambulance_id: ambId,
      origin_name: origin,
      origin_lat: startLat,
      origin_lng: startLng,
      destination_name: destination,
      destination_lat: destLat,
      destination_lng: destLng,
      route_points: state.activeRoutePoints,
      distance_meters: parseFloat(distText) * 1000,
      duration_seconds: parseFloat(etaText) * 60,
      assigned_lane: state.assignedAmbulanceLane || 'CENTER',
      admin_pin: ($('regAdminPin') && $('regAdminPin').value) || undefined
    };

    showToast('Submitting Emergency Journey to Backend...');
    try {
      const res = await fetch('/api/journey/start', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
      const data = await res.json();
      if (res.ok) {
        showToast('🚨 Emergency Journey Activated!');
        if (notice) {
          notice.style.display = 'block';
          notice.style.color = '#4ADE80';
          notice.style.backgroundColor = 'rgba(34, 197, 94, 0.15)';
          notice.style.border = '1px solid #22C55E';
          notice.textContent = `🚨 ACTIVE EMERGENCY JOURNEY: ${origin} → ${destination} (Lane: ${state.assignedAmbulanceLane})`;
        }
        updateAmbulanceJourneyUI(data);
      } else {
        showToast(`Failed to start journey: ${data.detail || 'Error'}`);
      }
    } catch (e) {
      showToast('Network error starting journey: ' + e.message);
    }
  }

  async function stopEmergencyJourney() {
    const ambId = state.myAmbulanceId || 'AMB01';
    showToast('Stopping Emergency Journey...');
    try {
      const res = await fetch('/api/journey/stop', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ambulance_id: ambId, admin_pin: ($('regAdminPin') && $('regAdminPin').value) || undefined })
      });
      if (res.ok) {
        showToast('⏹ Emergency Journey Terminated.');
        const notice = $('ambRouteStatusNotice');
        if (notice) notice.style.display = 'none';
        state.activeRoutePoints = [];
        state.destinationLocation = null;
        updateAmbulanceJourneyUI(null);
      } else {
        showToast('Failed to stop journey');
      }
    } catch (e) {
      showToast('Network error stopping journey: ' + e.message);
    }
  }

  function updateAmbulanceJourneyUI(journey) {
    const badge = $('ambJourneyStatusBadge');
    const dot = $('ambStatusDot');
    const txt = $('ambStatusText');
    const btnStart = $('btnStartJourney');
    const btnStop = $('btnStopJourney');

    if (journey && journey.is_active) {
      state.activeJourney = journey;
      if (badge) badge.className = 'amb-status-badge active-journey';
      if (dot) dot.className = 'status-indicator-dot live';
      if (txt) txt.textContent = 'JOURNEY ACTIVE';
      if (btnStart) btnStart.disabled = true;
      if (btnStop) btnStop.disabled = false;
      if ($('ambRouteDistVal') && journey.distance_meters) {
        $('ambRouteDistVal').textContent = `${(journey.distance_meters / 1000).toFixed(1)} km`;
      }
      if ($('ambRouteEtaVal') && journey.duration_seconds) {
        $('ambRouteEtaVal').textContent = `${Math.round(journey.duration_seconds / 60)} min`;
      }
      if (Array.isArray(journey.route_points) && journey.route_points.length >= 2) {
        state.activeRoutePoints = journey.route_points;
      }
    } else {
      state.activeJourney = null;
      if (badge) badge.className = 'amb-status-badge';
      if (dot) dot.className = 'status-indicator-dot waiting';
      if (txt) txt.textContent = 'STANDBY';
      if (btnStart) btnStart.disabled = false;
      if (btnStop) btnStop.disabled = true;
    }
    updateMapCorridor();
    updateMapMarkers();
  }
  // ==========================================================================
  // OPERATING MODE SELECTOR (PHASE 3)
  // ==========================================================================
  async function switchOperatingMode(mode) {
    state.operatingMode = mode;

    if (state.currentTab !== 'driver') {
      switchTab('driver');
    }

    const btnVeh = $('btnModeVehicle');
    const btnAmb = $('btnModeAmbulance');
    const panelVeh = $('normalVehiclePanel');
    const panelAmb = $('ambulancePanel');

    if (mode === 'AMBULANCE') {
      stopPhoneCamera();

      if (btnAmb) btnAmb.classList.add('active');
      if (btnVeh) btnVeh.classList.remove('active');
      if (panelAmb) panelAmb.style.display = 'block';
      if (panelVeh) panelVeh.style.display = 'none';
      attachMapToCurrentView();

      state.myVehicleId = 'AMB01';
      state.myAmbulanceId = 'AMB01';
      showToast('Switched to AMBULANCE MODE (AMB01)');

      // Fetch existing ambulance config without hardcoded PIN
      try {
        const cfgRes = await fetch('/api/ambulance/config?ambulance_id=AMB01');
        if (cfgRes.ok) {
          const cfgData = await cfgRes.json();
          if (cfgData.configured_lane) {
            state.assignedAmbulanceLane = cfgData.configured_lane;
          }
        }
      } catch (e) {}

      // Check for active journey from backend
      try {
        const res = await fetch('/api/journey/active');
        if (res.ok) {
          const data = await res.json();
          if (data.active && data.journey) {
            updateAmbulanceJourneyUI(data.journey);
          }
        }
      } catch (e) {}
    } else {
      if (btnVeh) btnVeh.classList.add('active');
      if (btnAmb) btnAmb.classList.remove('active');
      if (panelVeh) panelVeh.style.display = 'block';
      if (panelAmb) panelAmb.style.display = 'none';
      attachMapToCurrentView();

      state.myVehicleId = 'V002';
      showToast('Switched to NORMAL VEHICLE MODE (V002)');

      // Register role on backend
      try {
        await fetch('/api/device/register', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            device_id: 'V002',
            role: 'NORMAL_VEHICLE'
          })
        });
      } catch (e) {}

      startBrowserGeolocation();
      startPhoneCamera();
    }

    attachMapToCurrentView();

    // Reconnect backend WebSocket for the selected role
    if (state.useBackend) {
      connectBackend();
    }

    syncDeviceAndAmbulanceHUD();
    renderHUD();
    updateMapMarkers();
  }

  // --- Navigation Tab Switching ---
  function switchTab(tabName) {
    state.currentTab = tabName;
    ['Driver', 'Camera', 'Junction', 'Map', 'Settings'].forEach(t => {
      const screen = $(`screen${t}`);
      const btn = $(`nav${t}Btn`);
      const isActive = t.toLowerCase() === tabName.toLowerCase();

      if (screen) screen.classList.toggle('active', isActive);
      if (btn) btn.classList.toggle('active', isActive);
    });

    attachMapToCurrentView();

    if (tabName === 'camera') {
      pollCameraTelemetry();
    }
  }

  // --- Event Listeners Initialization ---
  function initEvents() {
    // Navigation Tabs
    $('navDriverBtn').addEventListener('click', () => switchTab('driver'));
    $('navCameraBtn').addEventListener('click', () => switchTab('camera'));
    $('navJunctionBtn').addEventListener('click', () => switchTab('junction'));
    $('navMapBtn').addEventListener('click', () => switchTab('map'));
    $('navSettingsBtn').addEventListener('click', () => switchTab('settings'));

    // Sound Toggle Header
    $('soundToggleBtn').addEventListener('click', () => {
      initAudio();
      state.isSoundEnabled = !state.isSoundEnabled;
      $('soundToggle').checked = state.isSoundEnabled;
      $('soundIcon').style.color = state.isSoundEnabled ? 'var(--text-primary)' : 'var(--text-muted)';
      showToast(`Audio Siren: ${state.isSoundEnabled ? 'ENABLED' : 'MUTED'}`);
      if (!state.isSoundEnabled) stopSirenSound();
      else if (state.activeAlert) startSirenSound();
    });

    // Lane Selection Segment Buttons
    $('lane1Btn').addEventListener('click', () => setMyLane(1));
    $('lane2Btn').addEventListener('click', () => setMyLane(2));
    $('lane3Btn').addEventListener('click', () => setMyLane(3));

    // Clear Lane Action Buttons
    $('btnShiftLeft').addEventListener('click', () => setMyLane(state.myLane - 1));
    $('btnShiftRight').addEventListener('click', () => setMyLane(state.myLane + 1));

    // Emergency Toggle (Guarded)
    if ($('emergencyToggle')) {
      $('emergencyToggle').addEventListener('change', (e) => {
        if (state.ambulance) state.ambulance.emergency = e.target.checked;
        showToast(`Emergency Mode: ${e.target.checked ? 'ON' : 'OFF'}`);
        recalculateAlert();
      });
    }

    // Camera Access Power Buttons
    $('btnCameraTurnOn').addEventListener('click', async () => {
      showToast('Turning ON Phone Rear-Camera Access...');
      await startPhoneCamera();
      pollCameraTelemetry();
    });

    $('btnCameraTurnOff').addEventListener('click', async () => {
      showToast('Turning OFF Camera Access & Releasing Hardware...');
      stopPhoneCamera();
      const feed = $('cameraLiveFeed');
      if (feed) feed.src = '/api/camera/preview';
      pollCameraTelemetry();
    });

    // Manual Still Photo Capture Button
    if ($('btnManualCapture')) {
      $('btnManualCapture').addEventListener('click', async () => {
        if (phoneMediaStream) {
          showToast('Capturing still frame from phone camera...');
          await captureAndAnalyzeStillPhoto();
        } else {
          showToast('Triggering single still-image capture (POST /api/camera/capture)...');
          try {
            const res = await fetch('/api/camera/capture', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ vehicle_id: state.myVehicleId })
            });
            const data = await res.json();
            if (data.status === 'SUCCESS') {
              showToast(`📸 Photo Captured! Lane: ${data.lane} (${Math.round(data.confidence * 100)}%)`);
            } else {
              showToast(`Capture result: ${data.status} ${data.error ? '(' + data.error + ')' : ''}`);
            }
          } catch (err) {
            showToast('Manual capture request failed: ' + err.message);
          }
        }
        pollCameraTelemetry();
      });
    }

    // Diagnostic Image Retention Toggle
    if ($('retentionToggle')) {
      $('retentionToggle').addEventListener('change', async (e) => {
        const retain = e.target.checked;
        try {
          await fetch('/api/camera/config', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ diagnostic_retention: retain })
          });
          showToast(`Diagnostic Retention: ${retain ? 'ENABLED (Diagnostics saved to disk)' : 'DISABLED (Discarded after inference)'}`);
        } catch (err) {
          showToast('Failed to update retention: ' + err.message);
        }
      });
    }

    // Camera Source Buttons (null-guarded; smartphone camera is primary)
    const btnSourcePhone = $('btnSourcePhone');
    const btnSourceSim = $('btnSourceSim');
    if (btnSourcePhone) {
      btnSourcePhone.addEventListener('click', async () => {
        btnSourcePhone.classList.add('active');
        if (btnSourceSim) btnSourceSim.classList.remove('active');
        showToast('Selected Smartphone Rear Camera');
        startPhoneCamera();
      });
    }
    if (btnSourceSim) {
      btnSourceSim.addEventListener('click', async () => {
        btnSourceSim.classList.add('active');
        if (btnSourcePhone) btnSourcePhone.classList.remove('active');
        showToast('Switching to Prerecorded Video Test Mode (SIMULATED)...');
        await fetch('/api/camera/source', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ source: 'prerecorded', vehicle_id: state.myVehicleId })
        }).catch(() => {});
        pollCameraTelemetry();
      });
    }

    // Priority Test Buttons
    $('btnTestPriorityTrigger').addEventListener('click', async () => {
      showToast('Sending Priority Request to JUNC_01...');
      const res = await fetch('/api/junction/priority/JUNC_01', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ approach_id: 'NORTH_SOUTH', eta_s: 14.5 })
      });
      const data = await res.json();
      showToast(`Priority Initiated: ${data.status}`);
      // Add entry to log
      const log = $('transitionLogList');
      if (log) {
        const item = document.createElement('div');
        item.className = 'log-entry';
        item.textContent = `[${new Date().toLocaleTimeString()}] Priority sequence requested -> Yellow Change -> All-Red -> Green A`;
        log.prepend(item);
      }
    });

    $('btnTestPriorityClear').addEventListener('click', async () => {
      showToast('Clearing Priority...');
      await fetch('/api/junction/priority/JUNC_01', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ approach_id: 'CLEAR', eta_s: 0 })
      });
      showToast('Priority Cleared -> Safe cycle resuming');
    });

    // Operating Mode Switcher Controls (Phase 3)
    if ($('btnModeVehicle')) {
      $('btnModeVehicle').addEventListener('click', () => switchOperatingMode('NORMAL_VEHICLE'));
    }
    if ($('btnModeAmbulance')) {
      $('btnModeAmbulance').addEventListener('click', () => switchOperatingMode('AMBULANCE'));
    }

    // Ambulance Lane Assignment Controls (Phase 3A)
    function selectAmbulanceLane(lane) {
      state.assignedAmbulanceLane = lane;
      ['btnLaneLeft', 'btnLaneCenter', 'btnLaneRight'].forEach(id => {
        const btn = $(id);
        if (!btn) return;
        btn.classList.toggle('selected', btn.getAttribute('data-lane') === lane);
      });
      showToast(`Assigned Ambulance Lane: ${lane}`);
      fetch('/api/ambulance/config', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ designated_lane: lane, configured_lane: lane })
      }).catch(() => {});
    }

    if ($('btnLaneLeft')) $('btnLaneLeft').addEventListener('click', () => selectAmbulanceLane('LEFT'));
    if ($('btnLaneCenter')) $('btnLaneCenter').addEventListener('click', () => selectAmbulanceLane('CENTER'));
    if ($('btnLaneRight')) $('btnLaneRight').addEventListener('click', () => selectAmbulanceLane('RIGHT'));

    // Ambulance Start Location via Live GPS
    if ($('btnAmbUseGps')) {
      $('btnAmbUseGps').addEventListener('click', () => {
        if (state.myPosition && isValidCoordinate(state.myPosition.lat, state.myPosition.lng)) {
          if ($('ambStartInput')) {
            $('ambStartInput').value = `${state.myPosition.lat.toFixed(5)}, ${state.myPosition.lng.toFixed(5)}`;
          }
          showToast(`Using Current GPS as Start: ${state.myPosition.lat.toFixed(4)}, ${state.myPosition.lng.toFixed(4)}`);
        } else if (navigator.geolocation) {
          showToast('Acquiring current GPS position...');
          navigator.geolocation.getCurrentPosition(
            (pos) => {
              const lat = pos.coords.latitude;
              const lng = pos.coords.longitude;
              state.myPosition = { lat, lng };
              if ($('ambStartInput')) {
                $('ambStartInput').value = `${lat.toFixed(5)}, ${lng.toFixed(5)}`;
              }
              if ($('ambCurrentGpsLabel')) {
                $('ambCurrentGpsLabel').textContent = `${lat.toFixed(5)}, ${lng.toFixed(5)}`;
              }
              showToast(`GPS Position Acquired: ${lat.toFixed(4)}, ${lng.toFixed(4)}`);
            },
            (err) => {
              showToast(`GPS unavailable: ${err.message}. Enter address manually.`);
            },
            { enableHighAccuracy: true, timeout: 8000 }
          );
        } else {
          showToast('Geolocation is not supported in this browser. Enter address manually.');
        }
      });
    }

    // Ambulance Journey Actions
    if ($('btnCalcRoute')) $('btnCalcRoute').addEventListener('click', calculateRoutePreview);
    if ($('btnStartJourney')) $('btnStartJourney').addEventListener('click', startEmergencyJourney);
    if ($('btnStopJourney')) $('btnStopJourney').addEventListener('click', stopEmergencyJourney);

    // Map Controls
    if ($('btnCenterAmbulance')) $('btnCenterAmbulance').addEventListener('click', centerOnAmbulance);
    if ($('btnCenterMe')) $('btnCenterMe').addEventListener('click', centerOnMe);
    if ($('btnFitRoute')) $('btnFitRoute').addEventListener('click', fitRouteBounds);
    if ($('btnToggleSimPlay')) $('btnToggleSimPlay').addEventListener('click', toggleSimulationPlayback);
    if ($('btnResetScenario')) $('btnResetScenario').addEventListener('click', resetSimulationScenario);

    // Map & Routing Settings Handler (OpenStreetMap + OSRM)
    if ($('btnSaveMapSettings')) {
      $('btnSaveMapSettings').addEventListener('click', () => {
        const tInput = $('settingsTileUrlInput');
        const rInput = $('settingsRoutingUrlInput');
        if (tInput && tInput.value.trim()) state.tileUrl = tInput.value.trim();
        if (rInput && rInput.value.trim()) state.routingUrl = rInput.value.trim();
        localStorage.setItem('evas_tile_url', state.tileUrl);
        localStorage.setItem('evas_routing_url', state.routingUrl);
        if (window.EVASMap) window.EVASMap.setTileUrl(state.tileUrl);
        if ($('settingsMapNotice')) {
          $('settingsMapNotice').style.display = 'block';
          setTimeout(() => { $('settingsMapNotice').style.display = 'none'; }, 3000);
        }
        showToast('Map & Routing settings updated!');
      });
    }

    // Location Autocomplete Setup
    setupLocationAutocomplete('ambStartInput', 'ambStartSuggestions', (loc) => {
      state.originLocation = loc;
      updateMapMarkers();
    });
    setupLocationAutocomplete('ambDestInput', 'ambDestSuggestions', (loc) => {
      state.destinationLocation = loc;
      updateMapMarkers();
    });

    // Settings Controls
    $('backendToggle').addEventListener('change', (e) => {
      if (e.target.checked) {
        connectBackend();
      } else {
        disconnectBackend(true);
      }
    });

    $('btnConnectWs').addEventListener('click', connectBackend);
    $('btnDisconnectWs').addEventListener('click', () => disconnectBackend(true));

    $('vehicleSelect').addEventListener('change', (e) => {
      state.myVehicleId = e.target.value;
      showToast(`Active Vehicle Profile: ${state.myVehicleId}`);
      if (state.useBackend) {
        connectBackend(); // reconnect with new vehicle ID
      } else {
        recalculateAlert();
      }
    });

    $('soundToggle').addEventListener('change', (e) => {
      state.isSoundEnabled = e.target.checked;
      $('soundIcon').style.color = state.isSoundEnabled ? 'var(--text-primary)' : 'var(--text-muted)';
      if (!state.isSoundEnabled) stopSirenSound();
    });

    $('vibrationToggle').addEventListener('change', (e) => {
      state.isVibrationEnabled = e.target.checked;
    });

    // REST Diagnostic Status Button
    $('btnFetchStatus').addEventListener('click', async () => {
      const out = $('diagOutput');
      out.style.display = 'block';
      out.textContent = 'Polling GET /status ...';
      try {
        const res = await fetch('/status');
        const data = await res.json();
        out.textContent = `HTTP ${res.status}\n` + JSON.stringify(data, null, 2);
      } catch (e) {
        out.textContent = `Failed: ${e.message}`;
      }
    });

    // File Upload Camera Frame Test
    $('cameraFileInput').addEventListener('change', async (e) => {
      const file = e.target.files[0];
      if (!file) return;

      const out = $('diagOutput');
      out.style.display = 'block';
      out.textContent = `Uploading ${file.name} to /api/camera/frame/${state.myVehicleId} ...`;

      const formData = new FormData();
      formData.append('file', file);

      try {
        const res = await fetch(`/api/camera/frame/${state.myVehicleId}`, {
          method: 'POST',
          body: formData,
        });
        const data = await res.json();
        out.textContent = `HTTP ${res.status}\n` + JSON.stringify(data, null, 2);
        if (data.accepted && data.result && data.result.lane) {
          showToast(`Camera detected lane: ${data.result.lane}`);
        }
      } catch (err) {
        out.textContent = `Upload failed: ${err.message}`;
      }
    });

    // Device Registration & Role Handlers
    if ($('regDeviceRole')) {
      $('regDeviceRole').addEventListener('change', (e) => {
        if ($('adminPinGroup')) {
          $('adminPinGroup').style.display = e.target.value === 'AMBULANCE' ? 'block' : 'none';
        }
      });
    }

    if ($('btnRegisterDevice')) {
      $('btnRegisterDevice').addEventListener('click', async () => {
        const devId = $('regDeviceId') ? $('regDeviceId').value.trim() : state.myVehicleId;
        const role = $('regDeviceRole') ? $('regDeviceRole').value : 'NORMAL_VEHICLE';
        const pin = $('regAdminPin') ? $('regAdminPin').value.trim() : undefined;

        showToast(`Registering ${devId} as ${role}...`);
        try {
          const res = await fetch('/api/device/register', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ device_id: devId, role: role, admin_pin: pin || null })
          });
          const data = await res.json();
          if (res.ok) {
            showToast(`Registration Successful: ${data.device_id} is ${data.role}`);
            state.myVehicleId = devId;
            syncDeviceAndAmbulanceHUD();
          } else {
            showToast(`Registration Failed: ${data.detail || 'Access denied'}`);
          }
        } catch (err) {
          showToast('Registration error: ' + err.message);
        }
      });
    }

    // Ambulance Configuration Handler
    if ($('btnSaveAmbConfig')) {
      $('btnSaveAmbConfig').addEventListener('click', async () => {
        const lane = $('ambConfigLane') ? $('ambConfigLane').value : 'CENTER';
        const approach = $('ambConfigApproach') ? $('ambConfigApproach').value : 'NORTH_SOUTH';

        showToast(`Saving Ambulance Lane: ${lane}, Approach: ${approach}...`);
        try {
          const res = await fetch('/api/ambulance/config', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ designated_lane: lane, designated_approach: approach })
          });
          const data = await res.json();
          if (res.ok) {
            showToast(`Ambulance Config Saved: Lane ${data.designated_lane}`);
            syncDeviceAndAmbulanceHUD();
          } else {
            showToast(`Save failed: ${data.detail || 'Error'}`);
          }
        } catch (err) {
          showToast('Config error: ' + err.message);
        }
      });
    }

    // Deterministic Demonstration Scenario Handlers
    if ($('btnRunScenario')) {
      $('btnRunScenario').addEventListener('click', async () => {
        const scenarioId = $('demoScenarioSelect') ? $('demoScenarioSelect').value : 'DIRECT_BLOCKING';
        showToast(`Loading Test Scenario: ${scenarioId}...`);
        try {
          const res = await fetch(`/api/demo/scenario?scenario_id=${scenarioId}`, {
            method: 'POST'
          });
          const data = await res.json();
          if (res.ok) {
            state.isDemoModeActive = true;
            showToast(`Scenario Loaded: [TEST DATA / SIMULATED]`);
            if ($('demoScenarioDetails')) {
              $('demoScenarioDetails').style.display = 'block';
              $('demoScenarioDetails').innerHTML = `
                <div style="color: #facc15; font-weight: 700; margin-bottom: 4px;">⚠️ TEST DATA / SIMULATED FIXTURE ACTIVE</div>
                <div><strong>Scenario:</strong> ${data.scenario_name}</div>
                <div><strong>Description:</strong> ${data.description}</div>
                <div><strong>Expected Outcome:</strong> ${data.expected_outcome}</div>
              `;
            }

            if ($('demoSimControls')) {
              $('demoSimControls').style.display = 'flex';
            }

            // Mark HUD as Test Mode
            if ($('hudModeBadge')) {
              $('hudModeBadge').textContent = 'TEST DATA / SIMULATED';
              $('hudModeBadge').style.background = 'rgba(234, 179, 8, 0.2)';
              $('hudModeBadge').style.color = '#facc15';
              $('hudModeBadge').style.borderColor = 'rgba(234, 179, 8, 0.4)';
            }

            // Inject scenario fleet fixtures
            if (data.ambulance) {
              state.ambulance = {
                id: data.ambulance.id || 'AMB01',
                lat: data.ambulance.lat,
                lng: data.ambulance.lng,
                speedKmh: data.ambulance.speed_kmh || 75,
                headingDeg: data.ambulance.heading_deg || 0,
                lane: data.ambulance.lane || 2,
                emergency: true
              };
            }
            if (data.vehicles) {
              state.vehicles = Object.assign({}, data.vehicles);
            }
            if (data.junction) {
              updateJunctionUI(data.junction);
            }

            if (data.active_alert) {
              state.activeAlert = data.active_alert;
              startSirenSound();
              triggerVibration();
            } else {
              state.activeAlert = null;
              stopSirenSound();
            }
            renderHUD();
            updateMapMarkers();
          } else {
            showToast(`Failed to load scenario: ${data.detail || 'Error'}`);
          }
        } catch (err) {
          showToast('Scenario run error: ' + err.message);
        }
      });
    }

    if ($('btnResetScenarioLive')) {
      $('btnResetScenarioLive').addEventListener('click', () => {
        showToast('Restoring LIVE Hardware Mode...');
        resetSimulationScenario();
        syncDeviceAndAmbulanceHUD();
      });
    }
  }

  // --- Sync Device & Ambulance Config onto HUD ---
  async function syncDeviceAndAmbulanceHUD() {
    try {
      const ambRes = await fetch('/api/ambulance/config');
      if (ambRes.ok) {
        const ambData = await ambRes.json();
        const laneNum = ambData.designated_lane === 'LEFT' ? 1 : (ambData.designated_lane === 'CENTER' ? 2 : 3);
        if ($('hudAmbConfigLane')) $('hudAmbConfigLane').textContent = `${ambData.designated_lane} (L${laneNum})`;
        if ($('hudAmbConfigApproach')) $('hudAmbConfigApproach').textContent = ambData.designated_approach;
        if (state.ambulance) state.ambulance.lane = laneNum;
      }

      if ($('hudDeviceId')) $('hudDeviceId').textContent = state.myVehicleId;
      const isAmb = state.myVehicleId.startsWith('AMB');
      if ($('hudDeviceRole')) $('hudDeviceRole').textContent = isAmb ? 'AMBULANCE' : 'NORMAL_VEHICLE';
      if ($('hudRoleBadge')) {
        $('hudRoleBadge').textContent = isAmb ? 'EMERGENCY' : 'VEHICLE';
        $('hudRoleBadge').style.background = isAmb ? 'rgba(239, 68, 68, 0.2)' : 'rgba(99, 102, 241, 0.2)';
        $('hudRoleBadge').style.color = isAmb ? '#f87171' : '#a5b4fc';
        $('hudRoleBadge').style.borderColor = isAmb ? 'rgba(239, 68, 68, 0.4)' : 'rgba(99, 102, 241, 0.4)';
      }
    } catch (e) {}
  }

  // --- Background REST Status Poller ---
  async function pollBackendStatus() {
    try {
      const res = await fetch('/status');
      if (!res.ok) return;
      const data = await res.json();

      // Ambulance state from backend (preserve real timestamp and simulated flag)
      if (data.ambulance_state && isValidCoordinate(data.ambulance_state.lat, data.ambulance_state.lng)) {
        state.ambulance = {
          id: data.ambulance_state.ambulance_id || 'AMB01',
          lat: data.ambulance_state.lat,
          lng: data.ambulance_state.lng,
          speedKmh: data.ambulance_state.speed_kmh ?? 0,
          headingDeg: data.ambulance_state.heading_deg ?? 0,
          emergency: data.ambulance_state.emergency ?? false,
          lane: data.ambulance_state.lane || 2,
          ts: data.ambulance_state.ts || null,
          receivedAt: data.ambulance_state.received_at || null,
          simulated: Boolean(data.ambulance_state.simulated),
        };
      } else if (!data.ambulance_connected && (!state.activeAlert || state.activeAlert.emergencyState === false)) {
        if (!state.isDemoModeActive) {
          state.ambulance = null;
        }
      }

      // Vehicle states from backend (support both numeric and string lane labels)
      if (data.vehicle_states && !state.isDemoModeActive) {
        const parseLaneLabel = (lv) => {
          if (lv === null || lv === undefined) return null;
          const s = String(lv).trim().toUpperCase();
          if (s === '1' || s === 'LEFT') return 1;
          if (s === '2' || s === 'CENTER') return 2;
          if (s === '3' || s === 'RIGHT') return 3;
          return null;
        };
        const updated = {};
        for (const [vid, v] of Object.entries(data.vehicle_states)) {
          if (v && isValidCoordinate(v.lat, v.lng)) {
            updated[vid] = {
              id: vid,
              lat: v.lat,
              lng: v.lng,
              speedKmh: v.speed_kmh ?? 0,
              headingDeg: v.heading_deg ?? 0,
              lane: parseLaneLabel(v.lane),
              laneLabel: v.lane ? String(v.lane).toUpperCase() : 'UNKNOWN',
              ts: v.ts || null,
              simulated: Boolean(v.simulated),
            };
          }
        }
        if (state.myPosition && isValidCoordinate(state.myPosition.lat, state.myPosition.lng)) {
          updated[state.myVehicleId] = {
            id: state.myVehicleId,
            lat: state.myPosition.lat,
            lng: state.myPosition.lng,
            speedKmh: state.speedKmh || 0,
            headingDeg: state.headingDeg || 0,
            lane: state.myLane
          };
        }
        state.vehicles = updated;
      }

      renderHUD();
      updateMapMarkers();
    } catch (e) {
      // Offline / waiting for server
    }
  }

  // --- Background Periodic Poller ---
  function startPeriodicSync() {
    setInterval(() => {
      pollCameraTelemetry();
      pollBackendStatus();
      fetch('/api/junction/status')
        .then(r => r.json())
        .then(data => {
          if (data && data['JUNC_01']) {
            updateJunctionUI(data['JUNC_01']);
            renderHUD();
          }
        })
        .catch(() => {});
    }, 2000);
  }

  // --- Initial Boot ---
  window.addEventListener('DOMContentLoaded', () => {
    initEvents();
    initLeafletMap();
    renderHUD();
    syncDeviceAndAmbulanceHUD();
    startPeriodicSync();
    startBrowserGeolocation();
    if (state.operatingMode === 'NORMAL_VEHICLE') {
      startPhoneCamera();
    }

    // Synchronize map & routing configuration from backend (only update URL if changed)
    fetch('/api/config')
      .then(res => res.json())
      .then(cfg => {
        if (cfg && cfg.tile_url) {
          const resolvedUrl = cfg.tile_url.startsWith('http')
            ? cfg.tile_url
            : `${window.location.origin}${cfg.tile_url.startsWith('/') ? '' : '/'}${cfg.tile_url}`;
          if (resolvedUrl !== state.tileUrl) {
            state.tileUrl = resolvedUrl;
            if (window.EVASMap) window.EVASMap.setTileUrl(state.tileUrl);
          }
        }
      })
      .catch(() => {});

    // Auto-connect to backend WebSocket
    setTimeout(() => {
      connectBackend();
    }, 400);
  });
})();
