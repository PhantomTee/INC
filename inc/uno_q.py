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
        code = LEVEL_CODES[assessment.level]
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
