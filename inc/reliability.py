"""Signal-reliability gating.

A detector that alarms when the camera is covered, the cabin is dark,
or landmarks are jittering teaches the driver to ignore it. INC scores
how trustworthy each frame is and abstains from drowsiness judgement
when the signal is poor, surfacing a separate "camera blocked / low
light" state instead of a false drowsiness alarm.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class FrameQuality:
    face_confidence: float = 1.0  # detector confidence, 0..1
    landmark_jitter: float = 0.0  # normalised frame-to-frame movement
    brightness: float = 0.5  # mean frame brightness, 0..1
    face_fraction: float = 0.2  # face width as a fraction of frame width


@dataclass(frozen=True)
class Reliability:
    score: float  # 0..1
    usable: bool
    problems: tuple[str, ...]


def assess_reliability(q: FrameQuality, min_score: float = 0.45) -> Reliability:
    problems: list[str] = []
    score = 1.0

    if q.face_confidence < 0.5:
        problems.append("face_not_found")
        score -= 0.6
    elif q.face_confidence < 0.75:
        problems.append("face_low_confidence")
        score -= 0.25

    if q.landmark_jitter > 0.08:
        problems.append("landmark_jitter_high")
        score -= 0.35
    elif q.landmark_jitter > 0.04:
        score -= 0.15

    if q.brightness < 0.08:
        problems.append("too_dark")
        score -= 0.45
    elif q.brightness < 0.16:
        problems.append("low_light")
        score -= 0.2
    elif q.brightness > 0.95:
        problems.append("overexposed")
        score -= 0.3

    if q.face_fraction < 0.06:
        problems.append("face_too_small")
        score -= 0.3
    elif q.face_fraction > 0.85:
        problems.append("face_too_close")
        score -= 0.2

    score = min(1.0, max(0.0, score))
    return Reliability(score=score, usable=score >= min_score, problems=tuple(problems))
