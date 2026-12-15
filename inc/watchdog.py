"""Input-staleness watchdog: silence from the camera is a fault.

The engine can only judge frames it receives. If the laptop sleeps,
the phone leaves the WiFi, or the sender crashes, no new signals
arrive and a naive loop freezes on its last assessment. If that last
assessment was ALERT, a dead camera looks exactly like a safe driver.

This watchdog wraps the engine and alert manager. Every real input
resets a local receipt timer (local, because the sender's monotonic
timestamp belongs to another machine's clock). If input stops for
``stale_after_s`` after having started, or never starts within
``startup_grace_s``, it emits a synthetic UNKNOWN assessment through
the same alert path, refreshing every 3 seconds so hardware state
sinks (the UNO Q sketch) keep hearing the fault and their own
watchdog stays fed by a Python side that is alive and reporting.
If the Python side itself dies, the sketch watchdog still faults.
"""
from __future__ import annotations

import threading
import time
from typing import Callable

from .alerts import AlertManager
from .fusion import DrowsinessEngine, FrameSignals


class InputWatchdog:
    def __init__(
        self,
        engine: DrowsinessEngine,
        alerts: AlertManager,
        stale_after_s: float = 3.0,
        startup_grace_s: float = 15.0,
        refresh_s: float = 3.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.engine = engine
        self.alerts = alerts
        self.stale_after_s = stale_after_s
        self.startup_grace_s = startup_grace_s
        self.refresh_s = refresh_s
        self._clock = clock
        self._lock = threading.Lock()
        self._started_at = clock()
        self._last_input_at: float | None = None
        self._last_signal_ts: float | None = None
        self._last_fault_at: float | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def handle(self, signals: FrameSignals) -> None:
        """Feed one real input frame/signal into the engine."""
        with self._lock:
            self._last_input_at = self._clock()
            self._last_signal_ts = signals.timestamp
            self._last_fault_at = None
            self.alerts.handle(self.engine.update(signals))

    def check(self, now: float | None = None) -> bool:
        """Emit UNKNOWN if input is stale. Returns True if emitted.

        Split from the thread loop so tests can drive it with a fake
        clock instead of sleeping.
        """
        now = self._clock() if now is None else now
        with self._lock:
            if self._last_input_at is None:
                stale_for = now - self._started_at
                if stale_for < self.startup_grace_s:
                    return False
                synthetic_ts = stale_for
            else:
                stale_for = now - self._last_input_at
                if stale_for < self.stale_after_s:
                    return False
                # Keep assessment timestamps on the sender's timeline:
                # last real timestamp plus locally measured silence.
                synthetic_ts = (self._last_signal_ts or 0.0) + stale_for
            if (
                self._last_fault_at is not None
                and now - self._last_fault_at < self.refresh_s
            ):
                return False
            self._last_fault_at = now
            self.alerts.handle(self.engine.signal_lost(synthetic_ts))
            return True

    def start(self, interval_s: float = 0.5) -> None:
        def loop() -> None:
            while not self._stop.wait(interval_s):
                self.check()

        self._thread = threading.Thread(target=loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
