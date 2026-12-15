"""Multi-signal drowsiness fusion.

No single cue is trustworthy on its own. A long blink, a yawn, a nod
and a look away from the road each happen in alert drivers; the
combination, sustained over time, is the signal. This engine fuses:

- eye closure duration and microsleeps (continuous closure)
- PERCLOS: percentage of time eyes are closed over a rolling minute,
  the classic fatigue measure from the research literature
- blink rate and mean blink duration
- yawn frequency (mouth aspect ratio held open)
- head nods (pitch drop-and-recover) and sustained head-down posture
- gaze / head turned away from the road (distraction, scored apart)

Output is a 0-100 risk score with hysteresis levels so alerts do not
flap on a single frame, plus human-readable reasons for every point
of risk. Unreliable frames (see reliability.py) freeze the judgement
instead of manufacturing an alarm.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from enum import Enum

from .calibration import DriverCalibration
from .reliability import FrameQuality, Reliability, assess_reliability


class Level(Enum):
    CALIBRATING = "calibrating"
    ALERT = "alert"
    DROWSY = "drowsy"
    CRITICAL = "critical"
    UNKNOWN = "unknown"  # signal lost: camera blocked, dark, no face


@dataclass(frozen=True)
class FrameSignals:
    timestamp: float  # seconds, monotonic
    ear: float
    mar: float = 0.0
    pitch_deg: float = 0.0
    yaw_deg: float = 0.0
    gaze_ratio: float = 0.5  # 0.5 centred, near 0/1 looking sideways
    quality: FrameQuality = field(default_factory=FrameQuality)


@dataclass(frozen=True)
class Assessment:
    timestamp: float
    level: Level
    risk: float  # 0..100
    reliable: bool
    reasons: tuple[str, ...]
    perclos: float  # 0..1 over the rolling window
    closure_seconds: float  # current continuous eye closure
    blink_rate_per_min: float
    yawns_last_5min: int
    nods_last_5min: int
    calibration_progress: float
    reliability: Reliability


@dataclass
class EngineConfig:
    perclos_window_s: float = 60.0
    microsleep_s: float = 1.5  # continuous closure that is never a blink
    critical_closure_s: float = 2.5
    yawn_mar: float = 0.55
    yawn_min_s: float = 1.2
    nod_pitch_deg: float = 18.0
    gaze_away_ratio: float = 0.22  # distance from centre that counts as away
    gaze_away_s: float = 2.0
    unknown_after_s: float = 3.0  # unreliable this long -> UNKNOWN level
    drowsy_at: float = 45.0
    critical_at: float = 75.0
    hysteresis: float = 8.0


class DrowsinessEngine:
    def __init__(self, config: EngineConfig | None = None) -> None:
        self.config = config or EngineConfig()
        self.calibration = DriverCalibration()
        self._closure_start: float | None = None
        self._blink_starts: deque[float] = deque()
        self._yawn_start: float | None = None
        self._yawn_counted = False
        self._yawns: deque[float] = deque()
        self._nod_armed = True
        self._nods: deque[float] = deque()
        self._gaze_away_start: float | None = None
        self._closed_samples: deque[tuple[float, bool]] = deque()
        self._unreliable_since: float | None = None
        self._level = Level.CALIBRATING
        self._risk = 0.0

    # -- helpers -----------------------------------------------------
    def _prune(self, dq: deque, now: float, window: float) -> None:
        while dq and now - dq[0] > window:
            dq.popleft()

    def _perclos(self, now: float) -> float:
        while self._closed_samples and now - self._closed_samples[0][0] > self.config.perclos_window_s:
            self._closed_samples.popleft()
        if len(self._closed_samples) < 10:
            return 0.0
        closed = sum(1 for _, c in self._closed_samples if c)
        return closed / len(self._closed_samples)

    def signal_lost(self, timestamp: float) -> Assessment:
        """Assessment for 'no input at all', emitted by the watchdog.

        Distinct from an unreliable frame: the camera stream itself
        has stopped (sender asleep, off WiFi, crashed), so there is
        nothing to judge. UNKNOWN, never a frozen last level.
        """
        self._level = Level.UNKNOWN
        if self._unreliable_since is None:
            self._unreliable_since = timestamp
        return Assessment(
            timestamp=timestamp, level=Level.UNKNOWN, risk=self._risk,
            reliable=False, reasons=("signal_lost:no_input",),
            perclos=self._perclos(timestamp), closure_seconds=0.0,
            blink_rate_per_min=float(len(self._blink_starts)),
            yawns_last_5min=len(self._yawns), nods_last_5min=len(self._nods),
            calibration_progress=self.calibration.progress,
            reliability=Reliability(score=0.0, usable=False,
                                    problems=("no_input",)),
        )

    # -- main entry --------------------------------------------------
    def update(self, s: FrameSignals) -> Assessment:
        cfg = self.config
        now = s.timestamp
        reliability = assess_reliability(s.quality)

        if not reliability.usable:
            if self._unreliable_since is None:
                self._unreliable_since = now
            lost_for = now - self._unreliable_since
            level = Level.UNKNOWN if lost_for >= cfg.unknown_after_s else self._level
            return Assessment(
                timestamp=now, level=level, risk=self._risk, reliable=False,
                reasons=("signal_unreliable:" + ",".join(reliability.problems),),
                perclos=self._perclos(now), closure_seconds=0.0,
                blink_rate_per_min=float(len(self._blink_starts)),
                yawns_last_5min=len(self._yawns), nods_last_5min=len(self._nods),
                calibration_progress=self.calibration.progress,
                reliability=reliability,
            )
        self._unreliable_since = None

        if not self.calibration.ready:
            self.calibration.observe(s.ear, reliable=True)
            if not self.calibration.ready:
                return Assessment(
                    timestamp=now, level=Level.CALIBRATING, risk=0.0, reliable=True,
                    reasons=("calibrating",), perclos=0.0, closure_seconds=0.0,
                    blink_rate_per_min=0.0, yawns_last_5min=0, nods_last_5min=0,
                    calibration_progress=self.calibration.progress,
                    reliability=reliability,
                )

        reasons: list[str] = []
        risk = 0.0
        eyes_closed = s.ear < self.calibration.closed_threshold
        self._closed_samples.append((now, eyes_closed))

        # Eye closure / microsleep / blink bookkeeping
        closure_s = 0.0
        if eyes_closed:
            if self._closure_start is None:
                self._closure_start = now
                self._blink_starts.append(now)
            closure_s = now - self._closure_start
        else:
            self._closure_start = None
        self._prune(self._blink_starts, now, 60.0)
        blink_rate = float(len(self._blink_starts))

        if closure_s >= cfg.critical_closure_s:
            risk += 85.0
            reasons.append(f"eyes_closed_{closure_s:.1f}s")
        elif closure_s >= cfg.microsleep_s:
            risk += 60.0
            reasons.append(f"microsleep_{closure_s:.1f}s")
        elif closure_s >= 0.8:
            risk += 30.0
            reasons.append(f"long_blink_{closure_s:.1f}s")

        perclos = self._perclos(now)
        if perclos >= 0.25:
            risk += 40.0
            reasons.append(f"perclos_{perclos:.0%}")
        elif perclos >= 0.15:
            risk += 25.0
            reasons.append(f"perclos_{perclos:.0%}")
        elif perclos >= 0.08:
            risk += 12.0
            reasons.append(f"perclos_{perclos:.0%}")

        if blink_rate >= 35:
            risk += 10.0
            reasons.append(f"blink_rate_{blink_rate:.0f}/min")

        # Yawns: MAR held open, counted once per yawn
        if s.mar >= cfg.yawn_mar:
            if self._yawn_start is None:
                self._yawn_start = now
                self._yawn_counted = False
            elif not self._yawn_counted and now - self._yawn_start >= cfg.yawn_min_s:
                self._yawns.append(now)
                self._yawn_counted = True
        else:
            self._yawn_start = None
        self._prune(self._yawns, now, 300.0)
        if len(self._yawns) >= 3:
            risk += 20.0
            reasons.append(f"yawns_{len(self._yawns)}_in_5min")
        elif len(self._yawns) >= 1:
            risk += 8.0
            reasons.append(f"yawn_x{len(self._yawns)}")

        # Head nods: pitch crosses down, then must recover to re-arm
        if s.pitch_deg >= cfg.nod_pitch_deg and self._nod_armed:
            self._nods.append(now)
            self._nod_armed = False
        elif s.pitch_deg < cfg.nod_pitch_deg * 0.4:
            self._nod_armed = True
        self._prune(self._nods, now, 300.0)
        if s.pitch_deg >= cfg.nod_pitch_deg:
            risk += 18.0
            reasons.append(f"head_down_{s.pitch_deg:.0f}deg")
        if len(self._nods) >= 3:
            risk += 20.0
            reasons.append(f"nods_{len(self._nods)}_in_5min")

        # Distraction: gaze or head away from road, sustained
        away = abs(s.gaze_ratio - 0.5) >= cfg.gaze_away_ratio or abs(s.yaw_deg) >= 30.0
        if away:
            if self._gaze_away_start is None:
                self._gaze_away_start = now
            elif now - self._gaze_away_start >= cfg.gaze_away_s:
                risk += 22.0
                reasons.append("eyes_off_road")
        else:
            self._gaze_away_start = None

        risk = min(100.0, risk)
        # Smooth upward fast, downward slow: danger registers at once,
        # recovery has to be earned over a few seconds.
        if risk > self._risk:
            self._risk = risk
        else:
            self._risk = max(risk, self._risk - 4.0)

        # Level with hysteresis so the alarm does not flap
        if self._risk >= cfg.critical_at:
            self._level = Level.CRITICAL
        elif self._level is Level.CRITICAL and self._risk >= cfg.critical_at - cfg.hysteresis:
            pass
        elif self._risk >= cfg.drowsy_at:
            self._level = Level.DROWSY
        elif self._level in (Level.DROWSY, Level.CRITICAL) and self._risk >= cfg.drowsy_at - cfg.hysteresis:
            self._level = Level.DROWSY
        else:
            self._level = Level.ALERT

        return Assessment(
            timestamp=now, level=self._level, risk=round(self._risk, 1), reliable=True,
            reasons=tuple(reasons), perclos=round(perclos, 3),
            closure_seconds=round(closure_s, 2), blink_rate_per_min=blink_rate,
            yawns_last_5min=len(self._yawns), nods_last_5min=len(self._nods),
            calibration_progress=1.0, reliability=reliability,
        )
