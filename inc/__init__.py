"""INC: edge driver-drowsiness detection.

Adaptive per-driver calibration, signal-reliability gating, and
multi-signal fusion (eye closure, PERCLOS, yawns, nods, gaze) in a
pure standard-library core that runs on Raspberry Pi and Jetson class
hardware. Camera frames never leave the device.
"""
from .calibration import DriverCalibration
from .fusion import Assessment, DrowsinessEngine, EngineConfig, FrameSignals, Level
from .geometry import eye_aspect_ratio, head_pose_proxy, mouth_aspect_ratio
from .reliability import FrameQuality, assess_reliability

__version__ = "0.1.0"
__all__ = [
    "Assessment", "DriverCalibration", "DrowsinessEngine", "EngineConfig",
    "FrameQuality", "FrameSignals", "Level", "assess_reliability",
    "eye_aspect_ratio", "head_pose_proxy", "mouth_aspect_ratio",
]
