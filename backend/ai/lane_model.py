"""Lane-Aware Intelligent Emergency Vehicle Alert System
STEP 8 — PyTorch Neural Network Model Management.

Loads LaneFeatureNet (PyTorch / TorchScript) if compatible weights are present.

IMPORTANT HONESTY NOTICE:
The bundled weights in ai/weights/ (lane_model.pt / lane_model_scripted.pt) were
trained on synthetic OpenCV-drawn road frames (train_lane_model.py), NOT on real-world
dashcam datasets (e.g. TuSimple / CULane). Accordingly, this module reports
`weights_origin="synthetic_opencv_training"` so downstream consumers never mistake
synthetic-weight predictions for production real-world CNN accuracy.
"""

from __future__ import annotations

import logging
import os
import time
from typing import Any, Dict, Optional

import cv2
import numpy as np

logger = logging.getLogger("backend.ai.lane_model")


class LaneDetectionModel:
    """Base interface for lane detection inference."""

    def __init__(self, model_path: Optional[str] = None) -> None:
        self.model_path = model_path
        self._loaded = False
        self.backend_type = "none"
        self._device = "cpu"
        self.weights_origin = "none"
        self.load_error: Optional[str] = None

    @property
    def is_loaded(self) -> bool:
        return self._loaded

    @property
    def device(self) -> str:
        return self._device

    def load(self) -> bool:
        raise NotImplementedError("Subclasses must implement load()")

    def detect(self, frame_bgr: np.ndarray) -> Dict[str, Any]:
        raise NotImplementedError("Subclasses must implement detect()")


class DeepLearningLaneModel(LaneDetectionModel):
    """PyTorch LaneFeatureNet loader and CPU/CUDA inference engine."""

    def __init__(self, model_path: Optional[str] = None) -> None:
        default_path = os.path.join(os.path.dirname(__file__), "weights", "lane_model.pt")
        super().__init__(model_path=model_path or default_path)
        self.model = None

    def load(self) -> bool:
        weights_dir = os.path.dirname(self.model_path) if self.model_path else os.path.join(os.path.dirname(__file__), "weights")
        script_path = os.path.join(weights_dir, "lane_model_scripted.pt")
        has_state_dict = bool(self.model_path and os.path.isfile(self.model_path))
        has_scripted = os.path.isfile(script_path)

        if not has_state_dict and not has_scripted:
            logger.info("No deep-learning lane weights found in '%s'. Classical CV fallback active.", weights_dir)
            self._loaded = False
            self.backend_type = "unloaded"
            self.weights_origin = "none"
            self.load_error = "No weight files found"
            return False

        try:
            import torch

            self._device = "cuda" if torch.cuda.is_available() else "cpu"
            logger.info("Initializing lane model on device: %s", self._device)

            if has_scripted:
                self.model = torch.jit.load(script_path, map_location=self._device)
                self.model.eval()
                self._loaded = True
                self.backend_type = "pytorch_torchscript"
                self.weights_origin = "synthetic_opencv_training"
                self.load_error = None
                logger.info("TorchScript lane model loaded from %s (origin=%s)", script_path, self.weights_origin)
                return True

            from ai.model_def import LaneFeatureNet

            net = LaneFeatureNet()
            try:
                state_dict = torch.load(self.model_path, map_location=self._device, weights_only=True)
            except TypeError:
                state_dict = torch.load(self.model_path, map_location=self._device)
            net.load_state_dict(state_dict)
            net.to(self._device)
            net.eval()
            self.model = net
            self._loaded = True
            self.backend_type = "pytorch_state_dict"
            self.weights_origin = "synthetic_opencv_training"
            self.load_error = None
            logger.info("LaneFeatureNet state_dict loaded from %s (origin=%s)", self.model_path, self.weights_origin)
            return True
        except Exception as exc:  # noqa: BLE001
            logger.warning("Failed to load PyTorch lane model: %s", exc)
            self._loaded = False
            self.backend_type = "load_error"
            self.weights_origin = "none"
            self.load_error = str(exc)
            return False

    def detect(self, frame_bgr: np.ndarray) -> Dict[str, Any]:
        """Execute forward neural inference on a BGR image frame."""
        if not self._loaded or self.model is None:
            return {
                "lane": None,
                "lane_confidence": 0.0,
                "lateral_offset_m": None,
                "latency_ms": 0.0,
                "model_type": "none",
                "backend_type": self.backend_type,
                "device": self._device,
                "weights_origin": self.weights_origin,
                "status": "model_not_loaded",
                "failure_reason": self.load_error or "Model not loaded",
            }

        try:
            import torch

            if frame_bgr is None or frame_bgr.size == 0 or frame_bgr.ndim != 3:
                return {
                    "lane": None,
                    "lane_confidence": 0.0,
                    "lateral_offset_m": None,
                    "latency_ms": 0.0,
                    "model_type": "pytorch_lane_net",
                    "backend_type": self.backend_type,
                    "device": self._device,
                    "weights_origin": self.weights_origin,
                    "status": "invalid_input",
                    "failure_reason": "Input frame must be a non-empty 3-channel BGR image",
                }

            t0 = time.time()
            # Keep BGR channel ordering to match train_lane_model.py training input
            resized = cv2.resize(frame_bgr, (320, 180), interpolation=cv2.INTER_LINEAR)
            tensor = (
                torch.tensor(resized, dtype=torch.float32, device=self._device)
                .permute(2, 0, 1)
                .unsqueeze(0)
                / 255.0
            )

            with torch.no_grad():
                lane_logits, offset_pred, conf_pred = self.model(tensor)

            latency_ms = round((time.time() - t0) * 1000.0, 2)

            probs = torch.softmax(lane_logits, dim=1).cpu().numpy()[0]
            class_idx = int(np.argmax(probs))
            class_map = {0: "LEFT", 1: "CENTER", 2: "RIGHT"}
            predicted_lane = class_map.get(class_idx, "UNKNOWN")

            raw_offset = float(offset_pred.cpu().item())
            lateral_offset_m = round(raw_offset * 1.75, 2)
            confidence = round(max(0.0, min(1.0, float(conf_pred.cpu().item() * probs[class_idx]))), 3)

            return {
                "lane": predicted_lane,
                "lane_confidence": confidence,
                "lateral_offset_m": lateral_offset_m,
                "latency_ms": latency_ms,
                "model_type": "pytorch_lane_net",
                "backend_type": self.backend_type,
                "device": self._device,
                "weights_origin": self.weights_origin,
                "status": "inference_ok",
                "failure_reason": None,
            }
        except Exception as exc:  # noqa: BLE001
            logger.error("PyTorch inference failed: %s", exc)
            return {
                "lane": None,
                "lane_confidence": 0.0,
                "lateral_offset_m": None,
                "latency_ms": 0.0,
                "model_type": "pytorch_lane_net",
                "backend_type": self.backend_type,
                "device": self._device,
                "weights_origin": self.weights_origin,
                "status": "inference_error",
                "failure_reason": str(exc),
            }


def load_model(model_path: Optional[str] = None) -> LaneDetectionModel:
    model = DeepLearningLaneModel(model_path=model_path)
    model.load()
    return model
