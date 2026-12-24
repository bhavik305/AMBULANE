# Graph Report - MINOR  (2026-12-24)

## Corpus Check
- 142 files · ~91,125 words
- Verdict: corpus is large enough that graph structure adds value.
- Unclassified: 69 file(s) not represented in the graph (top: .xml 19, .xcconfig 8, (none) 7)

## Summary
- 1946 nodes · 3528 edges · 122 communities (96 shown, 26 thin omitted)
- Extraction: 95% EXTRACTED · 5% INFERRED · 0% AMBIGUOUS · INFERRED: 187 edges (avg confidence: 0.89)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `6983a336`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- app_state.dart
- app.js
- GeneratedPluginRegistrant.swift
- test_camera_ml_junction.py
- lane_detection.py
- time
- WebSocketManager
- test_camera_ml_junction.py
- junction.py
- RouteEngine
- my_application.cc
- websocket_service.dart
- simulation_engine.dart
- vehicle_node.dart
- VehicleCameraManager
- route_engine.py
- dependencies
- leaflet.js
- test_final_audit_suite.py
- JunctionService
- test_evas_full_integration.py
- utils.cpp
- test_master_audit_suite.py
- colors.dart
- main.py
- camera.py
- win32_window.cpp
- EVAS / AMBULANE — Setup, Deployment & Hardware Integration Guide
- FlutterWindow
- main.py
- Tool Orchestration
- location_service.dart
- alert_sound_service.dart
- models.py
- train_lane_model.py
- main.dart
- operator_map_screen.dart
- Verification Chains (by Language)
- Context Management
- map.js
- m
- F
- web/manifest.json
- Win32Window
- test_camera_ml_junction.py
- json
- telemetry_card.dart
- alert_banner_widget.dart
- ambulance/manifest.json
- .MessageHandler
- The 20 Anti-Patterns
- lane_indicator_widget.dart
- p
- e
- Persona Protocol
- GRAVITAS Prompt Template
- analysis_options.yaml
- windows/flutter/generated_plugin_registrant.cc
- Jt
- _fit_lane_lines
- Agent: General
- run_https.py
- test_step4_validation.py
- StatelessWidget
- widget_test.dart
- i
- oi
- Point
- Size
- journey_service.py
- Agent: Verify
- The 7 Attack Vectors
- Model-Native Optimization Notes (Gemini tuned)
- FlutterActivity
- test_evas_rebuild.py
- Memory Protocol
- Agent: Plan
- Subagent Patterns
- GRAVITAS -- Engineering Reliability Runtime
- Gravitas -- Verification Reference
- verify.sh
- Gravitas -- Delegation Reference
- Gravitas -- Interruption Recovery Reference
- Gravitas -- Task Contract Reference
- 1. Physical Hardware Setup (Production Firmware)
- Agent: Explore
- ESP32 Junction Traffic Signal Hardware Controller
- AMBULANE: Lane-Aware Intelligent Emergency Vehicle Alert & Clearance System
- Gravitas -- Model Routing Reference
- Gravitas -- Adaptive Reasoning Reference
- Gravitas -- Reconnaissance Reference
- evas_app
- coordinator.md
- run-checks.sh
- SESSION_FAILURES.md
- LaunchImage.imageset/README.md
- settings_screen.dart
- emergency_alert.dart
- sys
- load_deterministic_scenario
- ambulance.js
- verify.py
- doctor.py
- EvasMapEngine
- _handle_telemetry
- EVAS / AMBULANE v2.0 — Clean Architecture & Authoritative Contract
- test_step7_camera.py
- road_service.py
- detect_project.py
- EVAS / AMBULANE — Engineering Audit Report
- list_demo_scenarios
- test_eta_triggered_priority_logic
- test_esp32_firmware_simulation.py
- test_criterion_12_esp32_command_validation_and_ack

## God Nodes (most connected - your core abstractions)
1. `AmbulanceState` - 56 edges
2. `VehicleState` - 47 edges
3. `get_ws_manager()` - 33 edges
4. `JunctionService` - 31 edges
5. `initEvents()` - 31 edges
6. `DefaultMatchingEngine` - 30 edges
7. `WebSocketManager` - 27 edges
8. `detect_lane()` - 25 edges
9. `get_device_service()` - 24 edges
10. `RouteEngine` - 23 edges

## Surprising Connections (you probably didn't know these)
- `Simulation Firmware Design (`esp32_benchtwin_sim.ino`)` --references--> `AmbulanceTelemetry`  [INFERRED]
  firmware/README.md → backend/models.py
- `Prioritized Defect Register` --references--> `LightAspects`  [INFERRED]
  AUDIT_REPORT.md → backend/models.py
- `Prioritized Defect Register` --references--> `sendTelemetry()`  [INFERRED]
  AUDIT_REPORT.md → frontend/ambulance/ambulance.js
- `Prioritized Defect Register` --references--> `MatchingEngine`  [INFERRED]
  AUDIT_REPORT.md → backend/matching_engine.py
- `train_and_export()` --uses--> `LaneFeatureNet`  [INFERRED]
  backend/ai/train_lane_model.py → backend/ai/model_def.py

## Import Cycles
- None detected.

## Communities (122 total, 26 thin omitted)

### Community 0 - "app_state.dart"
Cohesion: 0.03
Nodes (54): _activeAlert, _activeRoutePoints, ambulance, AppRole, backendUrl, connectBackend, connectionState, _currentRole (+46 more)

### Community 1 - "app.js"
Cohesion: 0.15
Nodes (46): attachMapToCurrentView(), calculateRoutePreview(), captureAndAnalyzeStillPhoto(), centerOnAmbulance(), centerOnMe(), connectBackend(), disconnectBackend(), fitRouteBounds() (+38 more)

### Community 2 - "GeneratedPluginRegistrant.swift"
Cohesion: 0.06
Nodes (17): audioplayers_darwin, Cocoa, device_info_plus, Flutter, FlutterMacOS, Foundation, AppDelegate, SceneDelegate (+9 more)

### Community 3 - "test_camera_ml_junction.py"
Cohesion: 0.10
Nodes (10): clean_singletons(), _create_sample_road_frame(), test_junction_websocket_and_telemetry_flow(), test_neural_lane_inference(), clean_manager(), test_vehicle_ws_and_alert_dispatch(), test_vehicle_ws_malformed_resilience(), client() (+2 more)

### Community 4 - "lane_detection.py"
Cohesion: 0.15
Nodes (13): detect_lane(), decode_frame(), extract_road_roi(), preprocess_frame(), test_criterion_3_ml_inference_on_real_image(), test_criterion_4_lane_unknown_on_occluded_image(), test_direct_process_frame_with_map_fusion(), _create_synthetic_road_frame() (+5 more)

### Community 5 - "time"
Cohesion: 0.15
Nodes (19): DefaultMatchingEngine, filter_by_distance(), MatchingConfig, AmbulanceState, VehicleState, test_criterion_7_normal_vehicle_matching(), test_criterion_8_stale_telemetry_protection(), test_ambulance_invalid_coordinates_handled_safely() (+11 more)

### Community 6 - "WebSocketManager"
Cohesion: 0.09
Nodes (3): test_websocket_manager_disconnect_race_preserves_new_connection(), test_staleness_and_manager(), WebSocketManager

### Community 7 - "test_camera_ml_junction.py"
Cohesion: 0.11
Nodes (8): _compute_grounded_confidence(), get_lane_model(), DeepLearningLaneModel, LaneDetectionModel, load_model(), LaneFeatureNet, test_ai_model_honesty_and_invalid_frame(), test_model_scaffold()

### Community 8 - "junction.py"
Cohesion: 0.15
Nodes (10): _allow_simulation(), get_all_junctions(), junction_websocket(), JunctionConfigUpdate, ManualPriorityTrigger, report_junction_hardware_state(), _require_junction_auth(), trigger_manual_priority() (+2 more)

### Community 9 - "RouteEngine"
Cohesion: 0.07
Nodes (12): calculate_route(), get_active_journey(), get_app_config(), get_road_route(), routing_status(), OSRMRouteEngine, RouteEngine, RoutingError (+4 more)

### Community 10 - "my_application.cc"
Cohesion: 0.08
Nodes (14): fl_register_plugins(), main(), first_frame_cb(), my_application_activate(), my_application_class_init(), my_application_dispose(), my_application_init(), my_application_local_command_line() (+6 more)

### Community 11 - "websocket_service.dart"
Cohesion: 0.06
Nodes (24): _activeVehicleId, _alertController, _channel, _clearController, connect, _currentBaseUrl, currentUrl, disconnect (+16 more)

### Community 12 - "simulation_engine.dart"
Cohesion: 0.06
Nodes (25): alertZoneMeters, _ambulance, baseLat, baseLng, calculateDistanceMeters, _degToRad, dispose, evaluateTargeting (+17 more)

### Community 13 - "vehicle_node.dart"
Cohesion: 0.13
Nodes (14): copyWith, fromJson, headingDeg, id, isEmergencyVehicle, isTargeted, label, lane (+6 more)

### Community 14 - "VehicleCameraManager"
Cohesion: 0.09
Nodes (4): VehicleCameraManager, test_camera_manager_lifecycle(), test_criterion_1_camera_still_image_interval(), test_criterion_2_camera_unavailable_handling()

### Community 15 - "route_engine.py"
Cohesion: 0.08
Nodes (11): Prioritized Defect Register, get_matching_engine(), _parse_lane(), create_default_matching_engine(), MatchingEngine, MatchResult, bearing_deg(), Corridor (+3 more)

### Community 16 - "dependencies"
Cohesion: 0.08
Nodes (25): dependencies, audioplayers, cupertino_icons, flutter, flutter_map, geolocator, google_fonts, http (+17 more)

### Community 17 - "leaflet.js"
Cohesion: 0.09
Nodes (4): a(), Ci(), l(), x()

### Community 18 - "test_final_audit_suite.py"
Cohesion: 0.06
Nodes (22): get_ambulance_config(), get_device(), list_devices(), register_device(), update_ambulance_config(), DeviceService, get_ambulance_admin_pin(), get_device_service() (+14 more)

### Community 19 - "JunctionService"
Cohesion: 0.10
Nodes (7): get_junction_auth_key(), JunctionService, test_criterion_13_conflicting_green_prevention(), test_criterion_14_physical_led_honest_hardware_status(), test_criterion_9_eta_threshold_triggering_and_deduplication(), test_junction_safety_no_fake_ack_and_interlock(), test_junction_canonical_fsm_interlock_and_auth()

### Community 20 - "test_evas_full_integration.py"
Cohesion: 0.08
Nodes (11): client(), test_app_config_returns_openstreetmap_and_osrm(), test_camera_status_and_lane_reporting(), test_device_role_registration(), test_frontend_dom_ids_and_no_google_maps(), test_frontend_static_assets_served(), test_journey_lifecycle_start_and_stop(), test_journey_route_calculation_endpoint() (+3 more)

### Community 21 - "utils.cpp"
Cohesion: 0.14
Nodes (4): wWinMain(), CreateAndAttachConsole(), GetCommandLineArguments(), Utf8FromUtf16()

### Community 22 - "test_master_audit_suite.py"
Cohesion: 0.22
Nodes (5): _make_road_jpeg(), test_ai_valid_dark_and_blank_frames(), test_ambulance_and_vehicle_ws_validation(), test_camera_upload_endpoint_validation(), test_junction_ws_rejects_bad_token()

### Community 23 - "colors.dart"
Cohesion: 0.10
Nodes (19): accent, accentMuted, AppColors, background, border, borderSubtle, emergency, emergencyBg (+11 more)

### Community 24 - "main.py"
Cohesion: 0.08
Nodes (14): _add_to_mem_cache(), _count_disk_tiles(), _fetch_upstream_tile(), _get_fallback_tile(), _get_http_client(), get_map_diagnostics(), get_map_tile(), _is_valid_png() (+6 more)

### Community 25 - "camera.py"
Cohesion: 0.06
Nodes (24): CameraAccessRequest, CameraConfigRequest, CameraSourceRequest, detect_image_format(), FrameResponse, get_camera_preview(), get_camera_telemetry(), LaneDetectionResult (+16 more)

### Community 26 - "win32_window.cpp"
Cohesion: 0.16
Nodes (6): EnableNonClientDpiScaling, Scale(), Win32Window::Win32Window(), WindowClassRegistrar, class_registered_, instance_

### Community 27 - "EVAS / AMBULANE — Setup, Deployment & Hardware Integration Guide"
Cohesion: 0.20
Nodes (9): 1. Windows Setup (Backend), 2. Localhost & LAN / Mobile Testing, 3. Flutter Setup (`frontend/`), 4. ESP32 Configuration & Flashing, 5. Hardware Integration Checklist (Pending Physical Bench Validation), 6. Troubleshooting, 7. System Architecture, EVAS / AMBULANE — Setup, Deployment & Hardware Integration Guide (+1 more)

### Community 28 - "FlutterWindow"
Cohesion: 0.12
Nodes (4): FlutterWindow, flutter_controller_, FlutterWindow::FlutterWindow(), project_

### Community 29 - "main.py"
Cohesion: 0.09
Nodes (9): list_demo_scenarios(), load_deterministic_scenario(), ambulance_ui_redirect(), app_ui_redirect(), disable_app_asset_cache(), lifespan(), map_test_ui_redirect(), root() (+1 more)

### Community 30 - "Tool Orchestration"
Cohesion: 0.06
Nodes (33): 1. Parallel by Default, 2. Tool Selection Hierarchy, 3. Never Retry Verbatim, 4. Confirm Before Destructive Actions, After implementation, After write, Always capture output, Always read before write (+25 more)

### Community 31 - "location_service.dart"
Cohesion: 0.12
Nodes (10): dispose, getCurrentLocation, _instance, _locationController, LocationService, onLocationChanged, _positionStream, requestPermission (+2 more)

### Community 32 - "alert_sound_service.dart"
Cohesion: 0.12
Nodes (12): AlertFeedbackService, dispose, _hasVibrator, init, _instance, _isActive, startAlert, stopAlert (+4 more)

### Community 33 - "models.py"
Cohesion: 0.14
Nodes (9): _handle_telemetry(), _serialize_state(), vehicle_websocket(), JunctionConfig, JunctionLights, JunctionState, LightAspects, SignalPriorityRequest (+1 more)

### Community 35 - "main.dart"
Cohesion: 0.18
Nodes (6): createState, _currentIndex, main, MainNavigationShell, _MainNavigationShellState, _screens

### Community 36 - "operator_map_screen.dart"
Cohesion: 0.17
Nodes (7): build, _buildAmbulanceMarker, _buildVehicleMarker, createState, _mapController, OperatorMapScreen, _OperatorMapScreenState

### Community 37 - "Verification Chains (by Language)"
Cohesion: 0.07
Nodes (27): Baseline (before implementation), C#, Edge Case Matrix, Evidence Format (cite verbatim), Evidence Requirements, Go, Issuing VERDICT: FAIL, Issuing VERDICT: PASS (+19 more)

### Community 38 - "Context Management"
Cohesion: 0.08
Nodes (25): Context Budgeting, Context Hygiene Rules, Context Management, Context Structure (by Task Size), Cross-session continuity, Don't pass:, Large task (full codebase, 200K–1M tokens), Long Session Management (+17 more)

### Community 39 - "map.js"
Cohesion: 0.22
Nodes (13): _ambulanceIcon(), attachToView(), centerAmbulance(), centerVehicle(), _destIcon(), fitRoute(), init(), invalidateSize() (+5 more)

### Community 40 - "m"
Cohesion: 0.24
Nodes (11): at(), d(), ht(), Li(), m(), v(), ve(), W() (+3 more)

### Community 41 - "F"
Cohesion: 0.24
Nodes (11): F(), G(), h(), j(), k(), ke(), me(), Oe() (+3 more)

### Community 42 - "web/manifest.json"
Cohesion: 0.18
Nodes (10): background_color, description, display, icons, name, orientation, prefer_related_applications, short_name (+2 more)

### Community 43 - "Win32Window"
Cohesion: 0.24
Nodes (4): Win32Window, child_content_, quit_on_close_, window_handle_

### Community 44 - "test_camera_ml_junction.py"
Cohesion: 0.17
Nodes (3): get_vehicle_tracker(), TemporalLaneTracker, test_temporal_lane_tracker()

### Community 45 - "json"
Cohesion: 0.45
Nodes (6): _fetch_status(), main(), _print(), test_ambulance(), test_malformed_global(), test_vehicles()

### Community 46 - "telemetry_card.dart"
Cohesion: 0.20
Nodes (6): accentColor, build, icon, title, unit, value

### Community 47 - "alert_banner_widget.dart"
Cohesion: 0.22
Nodes (5): alert, build, _buildMetric, onClearLaneLeft, onClearLaneRight

### Community 48 - "ambulance/manifest.json"
Cohesion: 0.20
Nodes (9): background_color, description, display, icons, name, orientation, short_name, start_url (+1 more)

### Community 50 - "The 20 Anti-Patterns"
Cohesion: 0.08
Nodes (23): 10. Preamble Padding, 11. Over-scoping, 12. Quiet Workarounds, 13. Scope Narrowing Without Disclosure, 14. Post-hoc Rationalization, 15. False Precision, 16. Context Window Gaslighting, 17. Tool Trust Abuse (+15 more)

### Community 51 - "lane_indicator_widget.dart"
Cohesion: 0.22
Nodes (6): ambulanceLane, build, _buildSegment, currentLane, isAmbulanceApproaching, onLaneSelected

### Community 52 - "p"
Cohesion: 0.22
Nodes (9): Ae(), be(), De(), ei(), Ie(), ii(), p(), pe() (+1 more)

### Community 53 - "e"
Cohesion: 0.22
Nodes (9): bi(), c(), e(), hi(), Pi(), q(), Qe(), Ti() (+1 more)

### Community 54 - "Persona Protocol"
Cohesion: 0.08
Nodes (23): After Tool Calls, Always open with:, Autonomous Operation Voice, Core Voice, Disagreement Protocol, Do, Don't, Examples (+15 more)

### Community 55 - "GRAVITAS Prompt Template"
Cohesion: 0.09
Nodes (21): Assembling the Full Prompt, Bug Fix, Example: Bug Fix Task, Explore Dispatch, Feature Addition, For a conditional subagent, For Long Sessions (after context compression), GRAVITAS Prompt Template (+13 more)

### Community 56 - "analysis_options.yaml"
Cohesion: 0.25
Nodes (7): analyzer, errors, exclude, deprecated_member_use, include, linter, rules

### Community 58 - "Jt"
Cohesion: 0.29
Nodes (7): Jt(), Le(), O(), Qt(), Re(), $t(), te()

### Community 59 - "_fit_lane_lines"
Cohesion: 0.25
Nodes (3): _filter_lane_colors(), _fit_lane_lines(), generate_lane_overlay()

### Community 60 - "Agent: General"
Cohesion: 0.10
Nodes (20): Agent: General, Always run the full chain for the language, Before Writing Any Code, Cite verbatim, Code Standards, Compare to baseline, Don't over-engineer, Execution Protocol (+12 more)

### Community 61 - "run_https.py"
Cohesion: 0.13
Nodes (5): _cert_matches_san(), detect_lan_ip(), ensure_self_signed_cert(), main(), serve_dual()

### Community 62 - "test_step4_validation.py"
Cohesion: 0.53
Nodes (4): AmbulanceTelemetry, test_ambulance_telemetry_coordinate_out_of_range(), test_ambulance_telemetry_invalid_speed_and_heading(), test_ambulance_telemetry_valid()

### Community 63 - "StatelessWidget"
Cohesion: 0.33
Nodes (5): LaneAwareEVASApp, DriverHudScreen, AlertBannerWidget, LaneIndicatorWidget, TelemetryCard

### Community 65 - "i"
Cohesion: 0.50
Nodes (5): i(), Mi(), ne(), e(), zi()

### Community 66 - "oi"
Cohesion: 0.67
Nodes (4): Je(), ni(), oi(), si()

### Community 67 - "Point"
Cohesion: 0.50
Nodes (3): Point, x, y

### Community 68 - "Size"
Cohesion: 0.50
Nodes (3): Size, height, width

### Community 69 - "journey_service.py"
Cohesion: 0.13
Nodes (11): _get_local_ip(), start_journey(), stop_journey(), dispatch_alerts_and_fleet(), get_journey_service(), JourneyService, ActiveJourney, StartJourneyRequest (+3 more)

### Community 70 - "Agent: Verify"
Cohesion: 0.10
Nodes (20): 1. Coverage check, 2. Test quality check, 3. Security spot-check (if auth/input/db code changed), Adversarial Test Review, Agent: Verify, Edge Case Matrix, Escalation, Full Verification Chain (+12 more)

### Community 71 - "The 7 Attack Vectors"
Cohesion: 0.10
Nodes (19): Adversarial Critique Protocol, Auth Middleware Order, Common Failure Patterns (Historical), Critique Output Format, Critique Thresholds, DB Migration Without Transaction, Import Style Breaks Tree Shaking, Test Assertion Mismatch (+11 more)

### Community 72 - "Model-Native Optimization Notes (Gemini tuned)"
Cohesion: 0.12
Nodes (16): 10. Integration with GRAVITAS Tiers, 11. Portability Notes (tuned on Gemini, re-validate elsewhere), 12. Anti-patterns for Gemini, 1. Adaptive Reasoning, 2. Outcome-First Prompting, 3. Few-Shot Examples — Gemini's Strongest Lever, 4. Markdown Structure Over XML, 5. Context Window — Large, But Use Wisely (+8 more)

### Community 75 - "test_evas_rebuild.py"
Cohesion: 0.11
Nodes (11): Route, _base_amb(), _make_road_jpeg(), _make_veh(), _offset_latlng(), test_camera_upload_validation_and_honest_ai_diagnostics(), test_deterministic_simulated_e2e_flow(), test_map_tile_proxy_upstream_failure_uses_no_store_fallback() (+3 more)

### Community 80 - "Memory Protocol"
Cohesion: 0.12
Nodes (16): Before saving, Cross-Session Continuity Pattern, Don't save, `feedback` — What the user has corrected, Layer 1 — Session Memory (in-session, ephemeral), Layer 2 — Project Memory (cross-session, persistent), Memory Index — GRAVITAS_MEMORY.md, Memory Lifecycle (+8 more)

### Community 81 - "Agent: Plan"
Cohesion: 0.12
Nodes (15): Agent: Plan, Calibrated Reasoning Phase, Complexity Heuristics, Plan Agent Rules, Plan Templates, Planning Process, Step 1 — Absorb Everything Explore Found, Step 2 — Extended Research (for Tier 1+) (+7 more)

### Community 82 - "Subagent Patterns"
Cohesion: 0.12
Nodes (15): Agent Communication Rules, Anti-Patterns, Core Decision: Spawn or Act Directly?, Dispatching an Agent, Example Dispatch: Explore, Example Dispatch: General, Example Dispatch: Verify, Pattern 1: Sequential Pipeline (+7 more)

### Community 83 - "GRAVITAS -- Engineering Reliability Runtime"
Cohesion: 0.14
Nodes (13): DECISION RECORDS, DEEP REFERENCES, DELEGATION, EFFORT PROFILES, Evidence, GRAVITAS -- Engineering Reliability Runtime, MODES, OUTPUT FORMAT (+5 more)

### Community 84 - "Gravitas -- Verification Reference"
Cohesion: 0.17
Nodes (11): Adversarial Edge Cases (strict/security work), Completion Gating, Evidence Requirements by Claim, Gravitas -- Verification Reference, Regression Baseline, Reproduction-First Debugging, Requirement-Evidence States, Scope-Appropriate Verification (+3 more)

### Community 85 - "verify.sh"
Cohesion: 0.58
Nodes (10): log_fail(), log_info(), log_pass(), log_warn(), verify.sh script, detect_language(), verify_go(), verify_python() (+2 more)

### Community 86 - "Gravitas -- Delegation Reference"
Cohesion: 0.20
Nodes (9): Budget Profiles and Delegation, Gravitas -- Delegation Reference, Impact Auditor, Investigator, Simple Task Rule, Spawn Decision Record, The Principle, Three Conditional Roles (+1 more)

### Community 87 - "Gravitas -- Interruption Recovery Reference"
Cohesion: 0.20
Nodes (9): Circuit Breaker, Evidence Ledger: .gravitas/sessions/<task-id>/evidence.jsonl, Failure Log: .gravitas/sessions/<task-id>/failures.jsonl, Gravitas -- Interruption Recovery Reference, Recovery Protocol, State File: .gravitas/sessions/<task-id>/state.json, The Problem, The Solution (+1 more)

### Community 88 - "Gravitas -- Task Contract Reference"
Cohesion: 0.20
Nodes (9): Acceptance Criteria, Action Lock, Allowed Write Scope, Gravitas -- Task Contract Reference, Interruption Recovery, Modes, Policy Dimensions, Schema (+1 more)

### Community 89 - "1. Physical Hardware Setup (Production Firmware)"
Cohesion: 0.20
Nodes (9): 1. Physical Hardware Setup (Production Firmware), 2. BenchTwin Simulation Setup, Board Selection & Flashing, Cause of BenchTwin Error, ESP32 Ambulance Telemetry Firmware & BenchTwin Simulation, Hardware Wiring, Required Arduino Libraries (Physical ESP32), Running in BenchTwin (+1 more)

### Community 90 - "Agent: Explore"
Cohesion: 0.22
Nodes (8): Agent: Explore, Exploration Depth by Tier, Explore Rules, MANDATORY: Full Codebase Map Phase, Phase 2 — Target Deep Dive (parallel batch), Phase 3 — Dependency and Impact Analysis (parallel batch), Phase 4 — Critical Analysis, What to Report

### Community 91 - "ESP32 Junction Traffic Signal Hardware Controller"
Cohesion: 0.22
Nodes (8): 1. Tabletop Hardware Pinout & Wiring, 2. Safety State Machine & Interlocks, 3. Communication Protocol, 4. Compilation & Flashing Instructions, ESP32 Junction Traffic Signal Hardware Controller, Hardware Safety Interlocks:, Priority Request (`Backend -> ESP32` over `/ws/junction/{junction_id}`):, Telemetry Packet (`ESP32 -> Backend`):

### Community 92 - "AMBULANE: Lane-Aware Intelligent Emergency Vehicle Alert & Clearance System"
Cohesion: 0.20
Nodes (9): 1. Install Dependencies, 2. Run Test Suites, 3. Launch Backend, AMBULANE: Lane-Aware Intelligent Emergency Vehicle Alert & Clearance System, Directory Structure, Hardware Configuration (Ambulance Unit), Phone testing (HTTPS), Quickstart (+1 more)

### Community 93 - "Gravitas -- Model Routing Reference"
Cohesion: 0.25
Nodes (7): Available Models in Antigravity (example snapshot, September 2026 -- verify), Conceptual Routing Policy, Gravitas -- Model Routing Reference, GravitasBench Will Measure This, Quota-Aware Routing, The Principle, When Native Antigravity Features Are Better

### Community 94 - "Gravitas -- Adaptive Reasoning Reference"
Cohesion: 0.25
Nodes (7): Gravitas -- Adaptive Reasoning Reference, Reasoning by Scenario, Reasoning Depth Formula, Red Flags for Over-Reasoning, Red Flags for Under-Reasoning, Selective CoT, The Core Principle

### Community 95 - "Gravitas -- Reconnaissance Reference"
Cohesion: 0.25
Nodes (7): Dependency-Directed Recon, Extended Recon (unfamiliar codebase or high fan-out), Gravitas -- Reconnaissance Reference, Recon Completeness Check, Recon Principle, Standard Recon (Tier 1 tasks), What Not to Do

### Community 101 - "settings_screen.dart"
Cohesion: 0.12
Nodes (14): build, build, _buildAmbulanceApproachCard, _buildSafeCard, build, _buildCard, _buildSwitchRow, createState (+6 more)

### Community 102 - "emergency_alert.dart"
Cohesion: 0.13
Nodes (14): ambulanceId, ambulanceLane, ambulanceLat, ambulanceLon, distanceMeters, EmergencyAlert, emergencyState, etaSeconds (+6 more)

### Community 103 - "sys"
Cohesion: 0.29
Nodes (6): _fetch_status(), main(), _print(), _fetch_status(), main(), _print()

### Community 105 - "ambulance.js"
Cohesion: 0.33
Nodes (10): connectWs(), fmt(), sendTelemetry(), setConn(), setGps(), show(), startGps(), stopGps() (+2 more)

### Community 106 - "verify.py"
Cohesion: 0.33
Nodes (3): main(), detect_language(), run_verification()

### Community 107 - "doctor.py"
Cohesion: 0.43
Nodes (3): imported_plugin_names(), main(), sha256()

### Community 109 - "_handle_telemetry"
Cohesion: 0.29
Nodes (3): ambulance_websocket(), _handle_telemetry(), _serialize_state()

### Community 110 - "EVAS / AMBULANE v2.0 — Clean Architecture & Authoritative Contract"
Cohesion: 0.33
Nodes (5): 1. Primary Frontend Architecture Decision, 2. Backend Module Layout, 3. Canonical Message Envelopes, 4. Windows Launchers, EVAS / AMBULANE v2.0 — Clean Architecture & Authoritative Contract

### Community 112 - "road_service.py"
Cohesion: 0.12
Nodes (5): RoadAttributes, RoadService, test_road_service_fusion_camera_only_when_map_missing(), test_road_service_fusion_map_and_camera(), test_road_service_fusion_unknown_when_visibility_insufficient()

### Community 113 - "detect_project.py"
Cohesion: 0.48
Nodes (4): count_source_files(), detect_language(), main(), suggest_budget()

## Knowledge Gaps
- **216 isolated node(s):** `AppColors`, `background`, `surface`, `surfaceElevated`, `accent` (+211 more)
  These have ≤1 connection - possible missing edges or undocumented components. (Counts symbols only; 1055 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **26 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `AppState` connect `settings_screen.dart` to `app_state.dart`, `main.dart`, `operator_map_screen.dart`, `StatelessWidget`?**
  _High betweenness centrality (0.023) - this node is a cross-community bridge._
- **Are the 12 inferred relationships involving `AmbulanceState` (e.g. with `_serialize_state()` and `trigger_manual_priority()`) actually correct?**
  _`AmbulanceState` has 12 INFERRED edges - model-reasoned connections that need verification._
- **What connects `AppColors`, `background`, `surface` to the rest of the system?**
  _216 weakly-connected nodes found - possible documentation gaps or missing edges._
- **Should `app_state.dart` be split into smaller, more focused modules?**
  _Cohesion score 0.029850746268656716 - nodes in this community are weakly interconnected._
- **Why does `AmbulanceState` connect `time` to `models.py`, `test_camera_ml_junction.py`, `journey_service.py`, `WebSocketManager`, `junction.py`, `test_evas_rebuild.py`, `_handle_telemetry`, `route_engine.py`, `test_final_audit_suite.py`, `JunctionService`, `test_eta_triggered_priority_logic`, `test_master_audit_suite.py`, `camera.py`, `main.py`, `test_step4_validation.py`?**
  _High betweenness centrality (0.022) - this node is a cross-community bridge._
- **Are the 6 inferred relationships involving `VehicleState` (e.g. with `upload_frame()` and `_serialize_state()`) actually correct?**
  _`VehicleState` has 6 INFERRED edges - model-reasoned connections that need verification._
- **Should `app.js` be split into smaller, more focused modules?**
  _Cohesion score 0.1488095238095238 - nodes in this community are weakly interconnected._