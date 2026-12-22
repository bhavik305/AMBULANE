"""Lane-Aware Intelligent Emergency Vehicle Alert System
STEP 8 — Honest Computer Vision + PyTorch Diagnostic Lane Detection Engine.

Engine Honesty Policy:
----------------------
- Primary geometry & lane estimation uses Classical Computer Vision
  (unmasked road brightness check -> HLS/HSV color thresholding -> Canny edges ->
   Hough line segments -> slope-filtered linear fit -> evidence-grounded confidence).
- If compatible PyTorch weights are loaded, the PyTorch model is ALSO executed
  on the unmasked frame and its output is reported separately in `ml_diagnostics`
  along with `weights_origin` ("synthetic_opencv_training").
- We NEVER discard ML output while labeling CV output as "pytorch_lane_net".
- When insufficient visual evidence exists (blank, pitch-dark, washed-out glare,
  or no consistent lane boundaries), returns lane="UNKNOWN" with confidence=0.0.
"""

from __future__ import annotations

import base64
import logging
import time
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np

from ai.lane_model import LaneDetectionModel, load_model
from ai.lane_tracker import TemporalLaneTracker
from ai.preprocessing import extract_road_roi, preprocess_frame

logger = logging.getLogger("backend.ai.lane_detection")

_lane_model: Optional[LaneDetectionModel] = None
_trackers: Dict[str, TemporalLaneTracker] = {}


def get_lane_model() -> LaneDetectionModel:
    global _lane_model
    if _lane_model is None:
        _lane_model = load_model()
    return _lane_model


def get_vehicle_tracker(vehicle_id: str) -> TemporalLaneTracker:
    if vehicle_id not in _trackers:
        _trackers[vehicle_id] = TemporalLaneTracker()
    return _trackers[vehicle_id]


def _filter_lane_colors(bgr: np.ndarray) -> np.ndarray:
    """Isolate white and yellow lane markings using HLS and HSV thresholds."""
    hls = cv2.cvtColor(bgr, cv2.COLOR_BGR2HLS)
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)

    # White lane marks: high lightness, moderate/low saturation to reject colored glare
    white_mask = cv2.inRange(hls, np.array([0, 185, 0]), np.array([255, 255, 80]))
    # Yellow lane marks: hue ~15-35, clear saturation & brightness
    yellow_mask = cv2.inRange(hsv, np.array([15, 65, 100]), np.array([35, 255, 255]))

    return cv2.bitwise_or(white_mask, yellow_mask)


def _fit_lane_lines(
    lines: np.ndarray, height: int, width: int
) -> Tuple[Optional[Tuple[int, int, int, int]], Optional[Tuple[int, int, int, int]], int, int]:
    """Separate Hough lines into left and right lane boundaries based on slope.

    Returns (left_line, right_line, left_segment_count, right_segment_count).
    """
    left_points: List[Tuple[int, int]] = []
    right_points: List[Tuple[int, int]] = []
    left_segs = 0
    right_segs = 0

    y_min = int(height * 0.60)
    y_max = height

    for line in lines:
        for x1, y1, x2, y2 in line:
            if x2 == x1:
                continue
            slope = (y2 - y1) / float(x2 - x1)
            if abs(slope) < 0.35 or abs(slope) > 2.5:
                continue

            if slope < 0 and x1 < width * 0.55 and x2 < width * 0.55:
                left_points.extend([(x1, y1), (x2, y2)])
                left_segs += 1
            elif slope > 0 and x1 > width * 0.45 and x2 > width * 0.45:
                right_points.extend([(x1, y1), (x2, y2)])
                right_segs += 1

    def _fit_side(pts_list: List[Tuple[int, int]]) -> Optional[Tuple[int, int, int, int]]:
        if len(pts_list) < 2:
            return None
        pts = np.array(pts_list)
        vx, vy, x0, y0 = cv2.fitLine(pts, cv2.DIST_L2, 0, 0.01, 0.01).flatten()
        if abs(vy) <= 1e-4:
            return None
        x_bottom = int(x0 + (y_max - y0) * (vx / vy))
        x_top = int(x0 + (y_min - y0) * (vx / vy))
        # Reject absurdly out-of-frame extrapolations
        if x_bottom < -width or x_bottom > 2 * width:
            return None
        return (x_bottom, y_max, x_top, y_min)

    left_line = _fit_side(left_points)
    right_line = _fit_side(right_points)

    # Sanity check: reject crossed boundaries near bottom of frame
    if left_line and right_line and left_line[0] >= right_line[0]:
        if left_segs >= right_segs:
            right_line = None
        else:
            left_line = None

    return left_line, right_line, left_segs, right_segs


def _compute_grounded_confidence(
    left_line: Optional[Tuple[int, int, int, int]],
    right_line: Optional[Tuple[int, int, int, int]],
    left_segs: int,
    right_segs: int,
    frame_width: int,
    mean_brightness: float,
) -> float:
    """Compute confidence grounded in actual detection evidence, bounded in [0.0, 1.0]."""
    if not left_line and not right_line:
        return 0.0

    # Base evidence from number of boundaries detected
    base = 0.55 if (left_line and right_line) else 0.35

    # Segment support bonus (up to +0.25)
    total_segs = left_segs + right_segs
    seg_bonus = min(0.25, total_segs * 0.04)

    # Width plausibility bonus when both lines present (expected ~0.25w .. 0.85w)
    width_bonus = 0.0
    if left_line and right_line:
        width_ratio = (right_line[0] - left_line[0]) / float(max(1, frame_width))
        if 0.25 <= width_ratio <= 0.85:
            width_bonus = 0.15
        elif width_ratio < 0.15 or width_ratio > 1.15:
            base -= 0.15

    # Lighting quality penalty for low-light or glare
    light_penalty = 0.0
    if mean_brightness < 40.0:
        light_penalty = 0.20
    elif mean_brightness > 225.0:
        light_penalty = 0.20

    conf = base + seg_bonus + width_bonus - light_penalty
    return round(max(0.0, min(0.95, conf)), 2)


def generate_lane_overlay(
    image: np.ndarray,
    left_line: Optional[Tuple[int, int, int, int]],
    right_line: Optional[Tuple[int, int, int, int]],
    lane_label: Optional[str],
    confidence: float,
    model_type: str = "classical_opencv_fallback",
) -> np.ndarray:
    """Create visual HUD overlay highlighting detected boundaries and true source."""
    overlay = image.copy()
    h, w = image.shape[:2]

    if left_line and right_line:
        poly_pts = np.array(
            [
                [left_line[0], left_line[1]],
                [left_line[2], left_line[3]],
                [right_line[2], right_line[3]],
                [right_line[0], right_line[1]],
            ],
            dtype=np.int32,
        )
        corridor_mask = np.zeros_like(image)
        cv2.fillPoly(corridor_mask, [poly_pts], (0, 180, 0))
        overlay = cv2.addWeighted(overlay, 1.0, corridor_mask, 0.35, 0)

    if left_line:
        cv2.line(overlay, (left_line[0], left_line[1]), (left_line[2], left_line[3]), (0, 255, 255), 4)
    if right_line:
        cv2.line(overlay, (right_line[0], right_line[1]), (right_line[2], right_line[3]), (255, 200, 0), 4)

    cv2.circle(overlay, (w // 2, h - 25), 8, (0, 0, 255), -1)

    hud_text = f"LANE: {lane_label or 'UNKNOWN'} ({confidence * 100:.0f}%)"
    model_tag = (
        "ML: PyTorch CNN" if model_type == "pytorch_lane_net" else "CV: OpenCV Fallback (Hough/Canny)"
    )
    cv2.rectangle(overlay, (10, 10), (390, 60), (0, 0, 0), -1)
    color = (0, 255, 0) if lane_label == "CENTER" else ((0, 165, 255) if lane_label else (0, 0, 255))
    cv2.putText(overlay, hud_text, (20, 34), cv2.FONT_HERSHEY_SIMPLEX, 0.65, color, 2)
    cv2.putText(overlay, model_tag, (20, 52), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (200, 200, 200), 1)

    return overlay


def detect_lane(
    frame_bytes: bytes,
    vehicle_id: str,
    timestamp: Optional[float] = None,
) -> Optional[Dict[str, Any]]:
    """Run lane detection on an incoming camera frame with honest diagnostics."""
    t0 = time.time()
    ts = timestamp or t0

    bgr, preprocessed = preprocess_frame(frame_bytes, target_size=(640, 360))
    if bgr is None or preprocessed is None:
        logger.warning("Frame preprocessing failed for vehicle %s", vehicle_id)
        return None

    h, w = preprocessed.shape[:2]
    bgr_resized = cv2.resize(bgr, (w, h), interpolation=cv2.INTER_AREA)

    # Measure brightness on the UNMASKED lower road region (avoids ~74% zeroed-mask deflation!)
    lower_road_gray = cv2.cvtColor(bgr_resized[int(h * 0.55):, :], cv2.COLOR_BGR2GRAY)
    mean_brightness = float(np.mean(lower_road_gray))

    # Classical CV extraction
    color_mask = _filter_lane_colors(preprocessed)
    blurred = cv2.GaussianBlur(color_mask, (5, 5), 0)
    edges = cv2.Canny(blurred, 50, 150)
    roi_edges = extract_road_roi(edges)
    lines = cv2.HoughLinesP(roi_edges, rho=1, theta=np.pi / 180, threshold=25, minLineLength=30, maxLineGap=20)

    left_line: Optional[Tuple[int, int, int, int]] = None
    right_line: Optional[Tuple[int, int, int, int]] = None
    left_segs = 0
    right_segs = 0
    if lines is not None and len(lines) > 0:
        left_line, right_line, left_segs, right_segs = _fit_lane_lines(lines, h, w)

    detected_count = (1 if left_line else 0) + (1 if right_line else 0)

    # Grounded check for insufficient evidence
    failure_reason: Optional[str] = None
    if mean_brightness < 12.0:
        failure_reason = f"Insufficient lighting (brightness={mean_brightness:.1f})"
    elif mean_brightness > 245.0 and detected_count == 0:
        failure_reason = f"Severe glare/overexposure (brightness={mean_brightness:.1f})"
    elif detected_count == 0:
        failure_reason = "No consistent lane markings detected in road ROI"

    if failure_reason is not None and (detected_count == 0 or mean_brightness < 12.0):
        raw_lane: Optional[str] = None
        raw_confidence = 0.0
        raw_offset_m: Optional[float] = None
    else:
        veh_center_x = w / 2.0
        lane_width_px = w * 0.45
        if left_line and right_line:
            lane_center_x = (left_line[0] + right_line[0]) / 2.0
        elif left_line:
            lane_center_x = left_line[0] + (lane_width_px / 2.0)
        else:
            lane_center_x = right_line[0] - (lane_width_px / 2.0)  # type: ignore[index]

        offset_px = veh_center_x - lane_center_x
        norm_offset = offset_px / (lane_width_px / 2.0)
        meters_per_pixel = 3.5 / lane_width_px
        raw_offset_m = round(offset_px * meters_per_pixel, 2)

        if abs(norm_offset) <= 0.25:
            raw_lane = "CENTER"
        elif norm_offset < -0.25:
            raw_lane = "LEFT"
        else:
            raw_lane = "RIGHT"

        raw_confidence = _compute_grounded_confidence(
            left_line, right_line, left_segs, right_segs, w, mean_brightness
        )

    # Inspect PyTorch model status & run diagnostic forward pass if loaded
    # NOTE: Bundled weights are trained on synthetic OpenCV frames, so classical CV
    # remains authoritative for lane output and is honestly labeled as CV fallback.
    ml_model = get_lane_model()
    ml_diagnostics: Optional[Dict[str, Any]] = None
    model_type = "classical_opencv_fallback"
    data_source = "CLASSICAL_CV_FALLBACK" if raw_lane is not None else "UNKNOWN"

    if ml_model.is_loaded and failure_reason is None:
        ml_res = ml_model.detect(bgr_resized)
        ml_diagnostics = {
            "status": ml_res.get("status"),
            "lane": ml_res.get("lane"),
            "lane_confidence": ml_res.get("lane_confidence"),
            "lateral_offset_m": ml_res.get("lateral_offset_m"),
            "latency_ms": ml_res.get("latency_ms"),
            "device": ml_res.get("device"),
            "backend_type": ml_res.get("backend_type"),
            "weights_origin": ml_res.get("weights_origin"),
            "authoritative": False,
        }

    # Temporal stabilization
    tracker = get_vehicle_tracker(vehicle_id)
    tracked_state = tracker.update(
        raw_lane=raw_lane,
        raw_offset_m=raw_offset_m,
        raw_conf=raw_confidence,
        timestamp=ts,
        scene_brightness=mean_brightness,
    )

    latency_ms = round((time.time() - t0) * 1000.0, 2)

    overlay_img = generate_lane_overlay(
        bgr_resized,
        left_line=left_line,
        right_line=right_line,
        lane_label=tracked_state["lane"],
        confidence=tracked_state["lane_confidence"],
        model_type=model_type,
    )
    _, buf = cv2.imencode(".jpg", overlay_img, [cv2.IMWRITE_JPEG_QUALITY, 80])
    overlay_b64 = base64.b64encode(buf.tobytes()).decode("ascii")

    return {
        "vehicle_id": vehicle_id,
        "lane": tracked_state["lane"] or "UNKNOWN",
        "lane_confidence": tracked_state["lane_confidence"],
        "lateral_offset_m": tracked_state["lateral_offset_m"],
        "detected_lanes_count": detected_count,
        "detected_boundaries": {
            "left_line": list(left_line) if left_line else None,
            "right_line": list(right_line) if right_line else None,
            "left_segments": left_segs,
            "right_segments": right_segs,
        },
        "model_loaded": ml_model.is_loaded,
        "model_type": model_type,
        "device": ml_model.device if ml_model.is_loaded else "cpu",
        "data_source": data_source,
        "failure_reason": failure_reason,
        "ml_diagnostics": ml_diagnostics,
        "latency_ms": latency_ms,
        "lighting_condition": tracked_state["lighting_condition"],
        "path_geometry": tracked_state.get("path_geometry", []),
        "overlay_frame_b64": overlay_b64,
        "timestamp": ts,
    }
