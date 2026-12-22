/*
 * ======================================================================================
 * Lane-Aware Intelligent Emergency Vehicle Alert & Adaptive Traffic Signal Clearance System
 *
 * MODULE: Junction ESP32 Traffic-Signal Hardware Controller (SAFETY-HARDENED)
 * FILE:   firmware/esp32_junction/esp32_junction.ino
 *
 * Safety Enhancements:
 * - Wrap-safe millis() timing for priority expiry & failsafe detection.
 * - Active failsafe transition (STATE_FAILSAFE_CYCLE: flashing yellow) on >15s comm loss.
 * - Safe current-state-aware transition on priority_clear and expiry (never jumps B_YELLOW -> A_YELLOW).
 * - Verifies junction_id, approach_id, and constant-time auth_token on commands.
 * - Ring-buffer deduplication for last 8 request_ids; rejects empty request_ids.
 * - Actuates LEDs (setLights) BEFORE sendTelemetry so reported GPIO states match current state.
 * - Length-bounded JSON parsing for WebSocket text frames.
 * - Periodic Wi-Fi reconnect & heartbeat ping tracking.
 *
 * Credentials: NEVER commit live Wi-Fi passwords or production tokens!
 * ======================================================================================
 */

#include <WiFi.h>
#include <WebSocketsClient.h>
#include <ArduinoJson.h>

// -----------------------------------------------------------------------------
// Pin Configuration (Tabletop Low-Voltage LED Model)
// -----------------------------------------------------------------------------
#define PIN_LED_A_GREEN   25
#define PIN_LED_A_YELLOW  26
#define PIN_LED_A_RED     27

#define PIN_LED_B_GREEN   14
#define PIN_LED_B_YELLOW  12
#define PIN_LED_B_RED     13

#define PIN_LED_STATUS    2

// -----------------------------------------------------------------------------
// Network & Authentication Configuration (override in local config.h — do NOT commit secrets)
// -----------------------------------------------------------------------------
#if __has_include("config.h")
  #include "config.h"
#else
  const char* WIFI_SSID         = "YOUR_WIFI_SSID";
  const char* WIFI_PASS         = "YOUR_WIFI_PASSWORD";
  const char* BACKEND_HOST      = "192.168.1.100";
  const uint16_t BACKEND_PORT   = 8000;
  const char* JUNCTION_ID       = "JUNC_01";
  const char* EMERGENCY_APPROACH = "NORTH_SOUTH";
  const char* AUTH_TOKEN        = "REPLACE_WITH_BACKEND_JUNCTION_AUTH_KEY";
#endif

// Safety & timing constants
const unsigned long GREEN_A_MS              = 10000;
const unsigned long GREEN_B_MS              = 7000;
const unsigned long YELLOW_CLEARANCE_MS     = 3000;
const unsigned long ALL_RED_CLEARANCE_MS    = 1500;
const unsigned long PRIORITY_MAX_WINDOW_MS  = 25000;
const unsigned long COMM_FAILSAFE_TIMEOUT_MS = 15000;
const unsigned long TELEMETRY_INTERVAL_MS   = 2000;
const unsigned long WIFI_RETRY_INTERVAL_MS  = 10000;

// -----------------------------------------------------------------------------
// State Machine
// -----------------------------------------------------------------------------
enum SignalState {
  STATE_A_GREEN,
  STATE_A_YELLOW,
  STATE_ALL_RED_TO_B,
  STATE_B_GREEN,
  STATE_B_YELLOW,
  STATE_ALL_RED_TO_A,
  STATE_PRIORITY_HOLD,
  STATE_FAILSAFE_CYCLE
};

SignalState currentState = STATE_ALL_RED_TO_A;
unsigned long stateEnteredAtMs = 0;

bool wsConnected = false;
bool priorityActive = false;
unsigned long priorityExpiresAtMs = 0;
unsigned long lastHeartbeatReceivedMs = 0;
unsigned long lastTelemetrySentMs = 0;
unsigned long lastWifiRetryMs = 0;

// Ring buffer for replay/duplicate protection
#define REQ_HISTORY_SIZE 8
char seenRequestIds[REQ_HISTORY_SIZE][48];
int seenRequestIdx = 0;
char currentRequestId[48] = "";

WebSocketsClient webSocket;

// Constant-time string comparison for auth tokens
bool tokenEquals(const char* a, const char* b) {
  if (!a || !b) return false;
  size_t lenA = strlen(a);
  size_t lenB = strlen(b);
  if (lenA != lenB || lenA == 0) return false;
  unsigned char diff = 0;
  for (size_t i = 0; i < lenA; i++) {
    diff |= (unsigned char)(a[i] ^ b[i]);
  }
  return diff == 0;
}

bool wasRequestSeen(const char* reqId) {
  if (!reqId || strlen(reqId) == 0) return false;
  for (int i = 0; i < REQ_HISTORY_SIZE; i++) {
    if (strcmp(seenRequestIds[i], reqId) == 0) return true;
  }
  return false;
}

void recordRequestId(const char* reqId) {
  strncpy(seenRequestIds[seenRequestIdx], reqId, 47);
  seenRequestIds[seenRequestIdx][47] = '\0';
  seenRequestIdx = (seenRequestIdx + 1) % REQ_HISTORY_SIZE;
}

// -----------------------------------------------------------------------------
// Hardware Interlock & LED Actuation
// -----------------------------------------------------------------------------
void setLights(bool a_red, bool a_yel, bool a_grn, bool b_red, bool b_yel, bool b_grn) {
  // CRITICAL FAIL-SAFE INTERLOCK: forbid dual green OR green+yellow cross conflicts
  if ((a_grn && (b_grn || b_yel)) || (b_grn && (a_grn || a_yel))) {
    a_grn = false;
    a_yel = false;
    b_grn = false;
    b_yel = false;
    a_red = true;
    b_red = true;
  }

  digitalWrite(PIN_LED_A_RED,    a_red ? HIGH : LOW);
  digitalWrite(PIN_LED_A_YELLOW, a_yel ? HIGH : LOW);
  digitalWrite(PIN_LED_A_GREEN,  a_grn ? HIGH : LOW);

  digitalWrite(PIN_LED_B_RED,    b_red ? HIGH : LOW);
  digitalWrite(PIN_LED_B_YELLOW, b_yel ? HIGH : LOW);
  digitalWrite(PIN_LED_B_GREEN,  b_grn ? HIGH : LOW);
}

void applyStateLights(SignalState st, unsigned long now) {
  switch (st) {
    case STATE_A_GREEN:
    case STATE_PRIORITY_HOLD:
      setLights(false, false, true, true, false, false);
      break;
    case STATE_A_YELLOW:
      setLights(false, true, false, true, false, false);
      break;
    case STATE_ALL_RED_TO_B:
    case STATE_ALL_RED_TO_A:
      setLights(true, false, false, true, false, false);
      break;
    case STATE_B_GREEN:
      setLights(true, false, false, false, false, true);
      break;
    case STATE_B_YELLOW:
      setLights(true, false, false, false, true, false);
      break;
    case STATE_FAILSAFE_CYCLE:
      if ((now / 500) % 2 == 0) {
        setLights(false, true, false, false, true, false);
      } else {
        setLights(false, false, false, false, false, false);
      }
      break;
  }
}

const char* getStateName(SignalState st) {
  switch (st) {
    case STATE_A_GREEN:        return "A_GREEN";
    case STATE_A_YELLOW:       return "A_YELLOW";
    case STATE_ALL_RED_TO_B:   return "ALL_RED";
    case STATE_B_GREEN:        return "B_GREEN";
    case STATE_B_YELLOW:       return "B_YELLOW";
    case STATE_ALL_RED_TO_A:   return "ALL_RED";
    case STATE_PRIORITY_HOLD:  return "PRIORITY_HOLD";
    case STATE_FAILSAFE_CYCLE: return "FAILSAFE_CYCLE";
    default:                   return "UNKNOWN";
  }
}

const char* getActiveApproach(SignalState st) {
  switch (st) {
    case STATE_A_GREEN:
    case STATE_A_YELLOW:
    case STATE_PRIORITY_HOLD:
      return "NORTH_SOUTH";
    case STATE_B_GREEN:
    case STATE_B_YELLOW:
      return "EAST_WEST";
    default:
      return "NONE";
  }
}

void sendTelemetry() {
  if (!wsConnected) return;

  StaticJsonDocument<384> doc;
  doc["type"] = "junction_telemetry";
  doc["junction_id"] = JUNCTION_ID;
  doc["current_state"] = getStateName(currentState);
  doc["priority_active"] = priorityActive;
  doc["active_approach"] = getActiveApproach(currentState);

  JsonObject lights = doc.createNestedObject("lights");
  JsonObject appA = lights.createNestedObject("approach_a");
  appA["red"]    = (digitalRead(PIN_LED_A_RED) == HIGH);
  appA["yellow"] = (digitalRead(PIN_LED_A_YELLOW) == HIGH);
  appA["green"]  = (digitalRead(PIN_LED_A_GREEN) == HIGH);

  JsonObject appB = lights.createNestedObject("approach_b");
  appB["red"]    = (digitalRead(PIN_LED_B_RED) == HIGH);
  appB["yellow"] = (digitalRead(PIN_LED_B_YELLOW) == HIGH);
  appB["green"]  = (digitalRead(PIN_LED_B_GREEN) == HIGH);

  doc["uptime_s"] = millis() / 1000;

  String output;
  serializeJson(doc, output);
  webSocket.sendTXT(output);
  lastTelemetrySentMs = millis();
}

void sendAcknowledgement(const char* reqId, bool accepted, const char* reason) {
  if (!wsConnected) return;
  StaticJsonDocument<256> doc;
  doc["type"] = "junction_ack";
  doc["junction_id"] = JUNCTION_ID;
  doc["request_id"] = reqId;
  doc["status"] = accepted ? "ACCEPTED" : "REJECTED";
  doc["reason"] = reason;
  doc["current_state"] = getStateName(currentState);

  String output;
  serializeJson(doc, output);
  webSocket.sendTXT(output);
}

void transitionTo(SignalState nextState, unsigned long now) {
  currentState = nextState;
  stateEnteredAtMs = now;
  applyStateLights(currentState, now);  // Update GPIOs BEFORE reporting telemetry
  sendTelemetry();
}

// Safely end priority without cutting short any active yellow/all-red clearance
void endPrioritySafely(unsigned long now) {
  priorityActive = false;
  if (currentState == STATE_PRIORITY_HOLD || currentState == STATE_A_GREEN) {
    transitionTo(STATE_A_YELLOW, now);
  }
  // If in STATE_B_YELLOW / STATE_ALL_RED_TO_A / STATE_ALL_RED_TO_B, let clearance finish cleanly
}

void handleIncomingMessage(const char* payload, size_t length) {
  StaticJsonDocument<512> doc;
  DeserializationError err = deserializeJson(doc, payload, length);
  if (err) {
    Serial.println("[ESP32] JSON parse failure");
    return;
  }

  const char* type = doc["type"] | "";
  const char* targetJid = doc["junction_id"] | "";
  unsigned long now = millis();

  if (strlen(targetJid) > 0 && strcmp(targetJid, JUNCTION_ID) != 0) {
    Serial.println("[ESP32] Ignored message for different junction_id");
    return;
  }

  if (strcmp(type, "priority_request") == 0) {
    const char* reqId = doc["request_id"] | "";
    const char* token = doc["auth_token"] | "";
    const char* approach = doc["approach_id"] | "";
    float eta_s = doc["eta_s"] | 0.0f;

    if (strlen(reqId) == 0) {
      sendAcknowledgement("", false, "EMPTY_REQUEST_ID");
      return;
    }
    if (!tokenEquals(token, AUTH_TOKEN)) {
      Serial.println("[ESP32] Unauthorized priority request rejected");
      sendAcknowledgement(reqId, false, "INVALID_AUTH_TOKEN");
      return;
    }
    if (strlen(approach) > 0 && strcmp(approach, EMERGENCY_APPROACH) != 0) {
      sendAcknowledgement(reqId, false, "UNSUPPORTED_APPROACH");
      return;
    }
    if (wasRequestSeen(reqId)) {
      sendAcknowledgement(reqId, false, "DUPLICATE_REQUEST_ID");
      return;
    }

    strncpy(currentRequestId, reqId, sizeof(currentRequestId) - 1);
    currentRequestId[sizeof(currentRequestId) - 1] = '\0';
    recordRequestId(reqId);
    priorityActive = true;
    priorityExpiresAtMs = now + PRIORITY_MAX_WINDOW_MS;

    Serial.printf("[ESP32] Priority ACCEPTED: Req=%s, ETA=%.1fs\n", reqId, eta_s);
    sendAcknowledgement(reqId, true, "PRIORITY_SEQUENCE_INITIATED");

    if (currentState == STATE_B_GREEN) {
      transitionTo(STATE_B_YELLOW, now);
    } else if (currentState == STATE_A_GREEN || currentState == STATE_FAILSAFE_CYCLE) {
      transitionTo(currentState == STATE_A_GREEN ? STATE_PRIORITY_HOLD : STATE_ALL_RED_TO_A, now);
    }

  } else if (strcmp(type, "priority_clear") == 0) {
    const char* token = doc["auth_token"] | "";
    const char* reqId = doc["request_id"] | "";
    if (!tokenEquals(token, AUTH_TOKEN)) {
      sendAcknowledgement(reqId, false, "INVALID_AUTH_TOKEN");
      return;
    }
    Serial.println("[ESP32] Priority clear command received");
    endPrioritySafely(now);
    sendAcknowledgement(reqId, true, "PRIORITY_CLEARED");
  }
}

void webSocketEvent(WStype_t type, uint8_t* payload, size_t length) {
  unsigned long now = millis();
  switch (type) {
    case WStype_DISCONNECTED:
      wsConnected = false;
      Serial.println("[ESP32] WebSocket Disconnected");
      digitalWrite(PIN_LED_STATUS, LOW);
      break;
    case WStype_CONNECTED:
      wsConnected = true;
      lastHeartbeatReceivedMs = now;
      Serial.println("[ESP32] WebSocket Connected to Backend!");
      digitalWrite(PIN_LED_STATUS, HIGH);
      if (currentState == STATE_FAILSAFE_CYCLE) {
        transitionTo(STATE_ALL_RED_TO_A, now);
      } else {
        sendTelemetry();
      }
      break;
    case WStype_TEXT:
      lastHeartbeatReceivedMs = now;
      handleIncomingMessage((const char*)payload, length);
      break;
    default:
      break;
  }
}

void updateStateMachine() {
  unsigned long now = millis();
  unsigned long elapsed = now - stateEnteredAtMs;

  // Communication-loss failsafe (only when Wi-Fi mode is configured)
  bool wifiConfigured = (strlen(WIFI_SSID) > 0 && strcmp(WIFI_SSID, "YOUR_WIFI_SSID") != 0);
  if (wifiConfigured && !wsConnected && (long)(now - lastHeartbeatReceivedMs) > (long)COMM_FAILSAFE_TIMEOUT_MS) {
    if (currentState != STATE_FAILSAFE_CYCLE) {
      Serial.println("[ESP32] Comm loss >15s -> entering FAILSAFE_CYCLE (flashing yellow)");
      priorityActive = false;
      currentState = STATE_FAILSAFE_CYCLE;
      stateEnteredAtMs = now;
    }
  }

  // Wrap-safe priority expiry check
  if (priorityActive && (long)(now - priorityExpiresAtMs) >= 0) {
    Serial.println("[ESP32] Priority window expired; safe return to normal cycle");
    endPrioritySafely(now);
  }

  applyStateLights(currentState, now);

  switch (currentState) {
    case STATE_A_GREEN:
      if (priorityActive) {
        transitionTo(STATE_PRIORITY_HOLD, now);
      } else if (elapsed > GREEN_A_MS) {
        transitionTo(STATE_A_YELLOW, now);
      }
      break;

    case STATE_A_YELLOW:
      if (elapsed > YELLOW_CLEARANCE_MS) {
        transitionTo(STATE_ALL_RED_TO_B, now);
      }
      break;

    case STATE_ALL_RED_TO_B:
      if (elapsed > ALL_RED_CLEARANCE_MS) {
        transitionTo(priorityActive ? STATE_ALL_RED_TO_A : STATE_B_GREEN, now);
      }
      break;

    case STATE_B_GREEN:
      if (priorityActive || elapsed > GREEN_B_MS) {
        transitionTo(STATE_B_YELLOW, now);
      }
      break;

    case STATE_B_YELLOW:
      if (elapsed > YELLOW_CLEARANCE_MS) {
        transitionTo(STATE_ALL_RED_TO_A, now);
      }
      break;

    case STATE_ALL_RED_TO_A:
      if (elapsed > ALL_RED_CLEARANCE_MS) {
        transitionTo(priorityActive ? STATE_PRIORITY_HOLD : STATE_A_GREEN, now);
      }
      break;

    case STATE_PRIORITY_HOLD:
      if (!priorityActive) {
        transitionTo(STATE_A_YELLOW, now);
      }
      break;

    case STATE_FAILSAFE_CYCLE:
      // Flashing yellow handled by applyStateLights(); await WS reconnect
      break;
  }
}

void setup() {
  Serial.begin(115200);
  delay(500);
  Serial.println("\n[ESP32] Initializing Safety-Hardened Junction Controller...");

  pinMode(PIN_LED_A_GREEN,  OUTPUT);
  pinMode(PIN_LED_A_YELLOW, OUTPUT);
  pinMode(PIN_LED_A_RED,    OUTPUT);
  pinMode(PIN_LED_B_GREEN,  OUTPUT);
  pinMode(PIN_LED_B_YELLOW, OUTPUT);
  pinMode(PIN_LED_B_RED,    OUTPUT);
  pinMode(PIN_LED_STATUS,   OUTPUT);

  // Boot safely into All-Red clearance
  setLights(true, false, false, true, false, false);
  currentState = STATE_ALL_RED_TO_A;
  stateEnteredAtMs = millis();
  lastHeartbeatReceivedMs = millis();
  delay(800);

  if (strlen(WIFI_SSID) > 0 && strcmp(WIFI_SSID, "YOUR_WIFI_SSID") != 0) {
    Serial.printf("[ESP32] Connecting to Wi-Fi '%s'...\n", WIFI_SSID);
    WiFi.begin(WIFI_SSID, WIFI_PASS);

    char wsPath[64];
    snprintf(wsPath, sizeof(wsPath), "/ws/junction/%s?token=%s", JUNCTION_ID, AUTH_TOKEN);
    webSocket.begin(BACKEND_HOST, BACKEND_PORT, wsPath);
    webSocket.onEvent(webSocketEvent);
    webSocket.setReconnectInterval(3000);
    webSocket.enableHeartbeat(10000, 3000, 2);
  } else {
    Serial.println("[ESP32] Standalone Model Mode (configure Wi-Fi in config.h for backend sync)");
  }
}

void loop() {
  unsigned long now = millis();
  bool wifiConfigured = (strlen(WIFI_SSID) > 0 && strcmp(WIFI_SSID, "YOUR_WIFI_SSID") != 0);

  if (wifiConfigured) {
    if (WiFi.status() != WL_CONNECTED && (now - lastWifiRetryMs) > WIFI_RETRY_INTERVAL_MS) {
      lastWifiRetryMs = now;
      Serial.println("[ESP32] Wi-Fi disconnected — reconnecting...");
      WiFi.reconnect();
    }
    webSocket.loop();
  }

  updateStateMachine();

  if (wsConnected && (now - lastTelemetrySentMs) > TELEMETRY_INTERVAL_MS) {
    sendTelemetry();
  }
}
