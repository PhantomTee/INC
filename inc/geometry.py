"""Landmark geometry for INC.

Pure standard-library maths so the core runs on a Raspberry Pi, a Jetson,
or a laptop with no third-party packages installed. Landmark adapters
(MediaPipe, dlib, ESP32 bridge) only have to produce points; everything
downstream is shared.

Eye Aspect Ratio (EAR) and Mouth Aspect Ratio (MAR) are the standard
ratios used across the driver-monitoring literature: vertical opening
divided by horizontal width, so the value is roughly scale invariant.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Sequence

Point = tuple[float, float]


def _dist(a: Point, b: Point) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def eye_aspect_ratio(eye: Sequence[Point]) -> float:
    """EAR for one eye given 6 landmarks in the usual order.

    Order: corner, upper-1, upper-2, corner, lower-2, lower-1.
    Open eyes sit around 0.25-0.35 for most people; a blink drives the
    value towards 0.05. Returns 0.0 for degenerate input instead of
    raising, because a dropped landmark on an edge device must never
    crash the safety loop.
    """
    if len(eye) != 6:
        raise ValueError("eye_aspect_ratio expects exactly 6 points")
    horizontal = _dist(eye[0], eye[3])
    if horizontal <= 1e-9:
        return 0.0
    vertical = _dist(eye[1], eye[5]) + _dist(eye[2], eye[4])
    return vertical / (2.0 * horizontal)


def mouth_aspect_ratio(mouth: Sequence[Point]) -> float:
    """MAR for the mouth given 8 landmarks.

    Order: left corner, upper-1, upper-2, upper-3, right corner,
    lower-3, lower-2, lower-1. A yawn pushes MAR well above a normal
    speaking value, which is why duration matters more than the peak.
    """
    if len(mouth) != 8:
        raise ValueError("mouth_aspect_ratio expects exactly 8 points")
    horizontal = _dist(mouth[0], mouth[4])
    if horizontal <= 1e-9:
        return 0.0
    vertical = (
        _dist(mouth[1], mouth[7])
        + _dist(mouth[2], mouth[6])
        + _dist(mouth[3], mouth[5])
    )
    return vertical / (3.0 * horizontal)


@dataclass(frozen=True)
class HeadPose:
    """Coarse head pose in degrees, estimated from landmark geometry.

    This is a proxy, not a calibrated PnP solve. It is good enough to
    spot a nod (pitch dropping and recovering) and a long look away
    from the road (sustained yaw), which is all the fusion layer needs.
    """

    pitch_deg: float  # positive = looking down
    yaw_deg: float  # positive = turned to the driver's left
    roll_deg: float  # positive = tilted clockwise in image space


def head_pose_proxy(
    left_eye: Point,
    right_eye: Point,
    nose_tip: Point,
    chin: Point,
) -> HeadPose:
    """Estimate pitch/yaw/roll from four stable landmarks."""
    eye_mid = ((left_eye[0] + right_eye[0]) / 2.0, (left_eye[1] + right_eye[1]) / 2.0)
    eye_span = max(_dist(left_eye, right_eye), 1e-9)
    face_height = max(_dist(eye_mid, chin), 1e-9)

    # Nose sits below the eye line; the further it travels towards the
    # chin relative to face height, the more the head is pitched down.
    nose_drop = (nose_tip[1] - eye_mid[1]) / face_height
    pitch = (nose_drop - 0.38) * 90.0

    # Horizontal nose offset from the eye midpoint, normalised by eye
    # span, grows as the head turns.
    nose_offset = (nose_tip[0] - eye_mid[0]) / eye_span
    yaw = nose_offset * 55.0

    roll = math.degrees(math.atan2(right_eye[1] - left_eye[1], right_eye[0] - left_eye[0]))
    return HeadPose(pitch_deg=pitch, yaw_deg=yaw, roll_deg=roll)


def gaze_off_road_ratio(iris: Point, eye_left: Point, eye_right: Point) -> float:
    """Where the iris sits between the eye corners: 0.5 is centred.

    Returns a value in [0, 1]. Sustained values near 0 or 1 mean the
    driver is looking sideways even if the head has not turned.
    """
    width = eye_right[0] - eye_left[0]
    if abs(width) <= 1e-9:
        return 0.5
    ratio = (iris[0] - eye_left[0]) / width
    return min(1.0, max(0.0, ratio))
