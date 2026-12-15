"""Arduino UNO Q alert sink: Python (Linux) -> C++ sketch (STM32).

Uses the Arduino Bridge RPC from arduino.app_utils when running on the
board under App Lab. Anywhere else it degrades to a console note, so
the same code runs on a laptop for development.
"""
from __future__ import annotations

from .fusion import Assessment, Level

LEVEL_CODES = {
    Level.CALIBRATING: 0,
    Level.ALERT: 1,
    Level.DROWSY: 2,
    Level.CRITICAL: 3,
    Level.UNKNOWN: 4,
}


class UnoQAlertSink:
    def __init__(self) -> None:
        self._bridge = None
        try:
            from arduino.app_utils import Bridge  # type: ignore

            self._bridge = Bridge
        except Exception:
            self._bridge = None
        self._last_code: int | None = None
        self._last_sent_at: float | None = None

    @property
    def on_board(self) -> bool:
        return self._bridge is not None

    def heartbeat(self) -> None:
        if self._bridge is not None:
            try:
                self._bridge.notify("inc_heartbeat")
            except Exception:
                pass

    def send(self, assessment: Assessment) -> None:
        # Called for every assessment (state sink). Forward on a level
        # change, and at least every 3 seconds otherwise: each
        # inc_alert also refreshes the sketch watchdog, so a steady
        # ALERT must keep arriving or the MCU raises its fault pattern
        # 10 seconds after the first alert. Throttling keeps the
        # Bridge traffic at one small message per change or 3 s,
        # not one per camera frame.
        code = LEVEL_CODES[assessment.level]
        due = (
            code != self._last_code
            or self._last_sent_at is None
            or assessment.timestamp < self._last_sent_at
            or assessment.timestamp - self._last_sent_at >= 3.0
        )
        if not due:
            return
        self._last_sent_at = assessment.timestamp
        if self._bridge is None:
            if code != self._last_code:
                print(f"[UNO Q sink, off-board] level={assessment.level.value} "
                      f"risk={assessment.risk:.0f}")
            self._last_code = code
            return
        try:
            # notify, not call: alerting must never block the engine
            # waiting for the MCU.
            self._bridge.notify("inc_alert", code, int(round(assessment.risk)))
        except Exception:
            pass
        self._last_code = code
