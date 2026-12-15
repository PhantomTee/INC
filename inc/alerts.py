"""Alert escalation with cooldowns and pluggable sinks.

Escalation matters: a gentle chime for early drowsiness, a loud alarm
for a microsleep, and a distinct fault tone when the camera is blocked
so the driver never confuses "system cannot see me" with "I am fine".
Cooldowns stop alarm fatigue, the main reason drivers disable these
systems.
"""
from __future__ import annotations

import json
import time
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from .fusion import Assessment, Level


class AlertSink(Protocol):
    def send(self, assessment: Assessment) -> None: ...


class ConsoleSink:
    def send(self, a: Assessment) -> None:
        print(f"[{a.level.value.upper()}] risk={a.risk:.0f} "
              f"perclos={a.perclos:.0%} reasons={','.join(a.reasons) or '-'}")


class JsonlEventSink:
    """Privacy-first event log: scores and reasons only, never frames."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def send(self, a: Assessment) -> None:
        record = {
            "ts": a.timestamp, "level": a.level.value, "risk": a.risk,
            "perclos": a.perclos, "closure_s": a.closure_seconds,
            "reasons": list(a.reasons), "reliable": a.reliable,
        }
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record) + "\n")


class WebhookSink:
    """POST the event JSON to a fleet endpoint. Fire and forget."""

    def __init__(self, url: str, timeout_s: float = 2.0) -> None:
        self.url = url
        self.timeout_s = timeout_s

    def send(self, a: Assessment) -> None:
        payload = json.dumps({
            "level": a.level.value, "risk": a.risk,
            "reasons": list(a.reasons), "ts": a.timestamp,
        }).encode()
        request = urllib.request.Request(
            self.url, data=payload,
            headers={"Content-Type": "application/json"}, method="POST",
        )
        try:
            urllib.request.urlopen(request, timeout=self.timeout_s).close()
        except OSError:
            pass  # an alert must never crash the safety loop


class GpioBuzzerSink:
    """Raspberry Pi buzzer/LED via gpiozero if present, else no-op."""

    def __init__(self, pin: int = 17) -> None:
        self._device = None
        try:
            from gpiozero import Buzzer  # type: ignore

            self._device = Buzzer(pin)
        except Exception:
            self._device = None

    def send(self, a: Assessment) -> None:
        if self._device is None:
            return
        beeps = {Level.DROWSY: 1, Level.CRITICAL: 3, Level.UNKNOWN: 2}.get(a.level, 0)
        for _ in range(beeps):
            self._device.on()
            time.sleep(0.15)
            self._device.off()
            time.sleep(0.1)


@dataclass
class AlertManager:
    # Alert sinks hear only DROWSY / CRITICAL / UNKNOWN, subject to
    # cooldowns: they announce events. State sinks hear every
    # assessment: they mirror the current level, so hardware outputs
    # (the UNO Q buzzer/LED/motor) also learn about CALIBRATING and
    # about recovery back to ALERT, instead of staying stuck on the
    # last alarm pattern.
    sinks: list[AlertSink] = field(default_factory=lambda: [ConsoleSink()])
    state_sinks: list[AlertSink] = field(default_factory=list)
    cooldown_s: dict[Level, float] = field(default_factory=lambda: {
        Level.DROWSY: 20.0, Level.CRITICAL: 5.0, Level.UNKNOWN: 30.0,
    })
    _last_sent: dict[Level, float] = field(default_factory=dict)
    _last_level: Level = Level.CALIBRATING

    def handle(self, a: Assessment) -> bool:
        """Mirror state, then send if this assessment deserves an alert."""
        for sink in self.state_sinks:
            sink.send(a)
        if a.level not in self.cooldown_s:
            self._last_level = a.level
            return False
        escalated = a.level is not self._last_level
        last = self._last_sent.get(a.level, -1e18)
        self._last_level = a.level
        if not escalated and a.timestamp - last < self.cooldown_s[a.level]:
            return False
        self._last_sent[a.level] = a.timestamp
        for sink in self.sinks:
            sink.send(a)
        return True
