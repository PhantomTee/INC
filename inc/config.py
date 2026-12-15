"""Edge profiles: the same engine, tuned per device class."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class EdgeProfile:
    name: str
    target_fps: int
    frame_width: int
    frame_height: int
    notes: str


PROFILES: dict[str, EdgeProfile] = {
    "raspberry-pi": EdgeProfile(
        "raspberry-pi", 15, 640, 480,
        "Pi 4/5 + Pi Camera or USB webcam. MediaPipe FaceMesh on CPU; "
        "640x480 keeps inference inside the frame budget.",
    ),
    "jetson": EdgeProfile(
        "jetson", 30, 1280, 720,
        "Jetson Nano/Orin. Headroom for a TensorRT eye-state model "
        "alongside landmarks; see docs/EDGE_DEPLOYMENT.md.",
    ),
    "esp32-bridge": EdgeProfile(
        "esp32-bridge", 10, 320, 240,
        "ESP32-CAM streams MJPEG or landmark JSON; INC runs on a "
        "companion Pi/phone. The ESP32 alone cannot run FaceMesh.",
    ),
    "uno-q": EdgeProfile(
        "uno-q", 15, 640, 480,
        "Arduino UNO Q: Python engine on the Linux MPU, C++ alert "
        "sketch on the STM32 MCU, laptop/phone camera over WiFi. "
        "See docs/UNO_Q.md.",
    ),
    "desktop": EdgeProfile(
        "desktop", 30, 1280, 720,
        "Development and replay on a laptop webcam.",
    ),
}


def get_profile(name: str) -> EdgeProfile:
    try:
        return PROFILES[name]
    except KeyError:
        raise ValueError(
            f"unknown profile {name!r}; choose from {sorted(PROFILES)}"
        ) from None
