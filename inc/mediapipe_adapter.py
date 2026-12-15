"""MediaPipe FaceMesh adapter (optional dependency).

Converts the 468-point face mesh into the FrameSignals the engine
consumes. MediaPipe is imported lazily so the core, tests, demo and
replay modes run with zero third-party packages.

Landmark indices follow the published MediaPipe face-mesh topology.
"""
from __future__ import annotations

import time

from .fusion import FrameSignals
from .geometry import (
    Point,
    eye_aspect_ratio,
    gaze_off_road_ratio,
    head_pose_proxy,
    mouth_aspect_ratio,
)
from .reliability import FrameQuality

# Six-point eye contours and eight-point mouth contour, in the order
# geometry.eye_aspect_ratio / mouth_aspect_ratio expect.
LEFT_EYE = (362, 385, 387, 263, 373, 380)
RIGHT_EYE = (33, 160, 158, 133, 153, 144)
MOUTH = (61, 185, 40, 39, 291, 405, 314, 17)
NOSE_TIP = 1
CHIN = 152
LEFT_IRIS = 468  # present when refine_landmarks=True
RIGHT_IRIS = 473


class MediaPipeAdapter:
    def __init__(self, max_faces: int = 1) -> None:
        try:
            import mediapipe as mp  # type: ignore
        except ImportError as exc:
            raise RuntimeError(
                "MediaPipe is not installed. Install the edge extras: "
                "pip install -r requirements-edge.txt"
            ) from exc
        self._mesh = mp.solutions.face_mesh.FaceMesh(
            max_num_faces=max_faces,
            refine_landmarks=True,
            min_detection_confidence=0.5,
            min_tracking_confidence=0.5,
        )
        self._prev_nose: Point | None = None

    def process(self, frame_bgr, timestamp: float | None = None) -> FrameSignals:
        """frame_bgr: an OpenCV BGR image (numpy array)."""
        import cv2  # type: ignore

        now = time.monotonic() if timestamp is None else timestamp
        height, width = frame_bgr.shape[:2]
        brightness = float(frame_bgr.mean()) / 255.0
        rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        result = self._mesh.process(rgb)

        if not result.multi_face_landmarks:
            return FrameSignals(
                timestamp=now, ear=0.0,
                quality=FrameQuality(face_confidence=0.0, brightness=brightness),
            )

        lm = result.multi_face_landmarks[0].landmark

        def pt(index: int) -> Point:
            return (lm[index].x * width, lm[index].y * height)

        left_eye = [pt(i) for i in LEFT_EYE]
        right_eye = [pt(i) for i in RIGHT_EYE]
        ear = (eye_aspect_ratio(left_eye) + eye_aspect_ratio(right_eye)) / 2.0
        mar = mouth_aspect_ratio([pt(i) for i in MOUTH])
        pose = head_pose_proxy(left_eye[0], right_eye[3], pt(NOSE_TIP), pt(CHIN))

        gaze = 0.5
        if len(lm) > RIGHT_IRIS:
            gaze = (
                gaze_off_road_ratio(pt(LEFT_IRIS), left_eye[0], left_eye[3])
                + gaze_off_road_ratio(pt(RIGHT_IRIS), right_eye[0], right_eye[3])
            ) / 2.0

        nose = pt(NOSE_TIP)
        jitter = 0.0
        if self._prev_nose is not None:
            jitter = ((nose[0] - self._prev_nose[0]) ** 2
                      + (nose[1] - self._prev_nose[1]) ** 2) ** 0.5 / max(width, 1)
        self._prev_nose = nose

        face_fraction = abs(right_eye[3][0] - left_eye[0][0]) * 2.2 / max(width, 1)
        return FrameSignals(
            timestamp=now, ear=ear, mar=mar,
            pitch_deg=pose.pitch_deg, yaw_deg=pose.yaw_deg, gaze_ratio=gaze,
            quality=FrameQuality(
                face_confidence=0.9, landmark_jitter=jitter,
                brightness=brightness, face_fraction=min(face_fraction, 1.0),
            ),
        )
