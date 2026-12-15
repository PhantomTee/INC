"""INC App Lab entry point for the Arduino UNO Q (Linux/Python side).

Copy the inc/ package next to this file in your App Lab app, with
firmware/uno_q/sketch/sketch.ino as the sketch. This program:

- listens on WiFi for landmark signals from a laptop/phone camera
  (UDP 8766) and JPEG frames (HTTP 8765, phone browser page at /)
- runs the INC drowsiness engine
- drives the buzzer/LED/vibration motor through the C++ sketch over
  the Arduino Bridge, with a heartbeat the sketch watchdog checks

Set INC_MODE=frames to run MediaPipe on the UNO Q itself instead of
receiving signals. Signals mode is recommended: the laptop/phone does
the vision work, the board does the judging and the alerting.
"""
from __future__ import annotations

import os
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from inc.alerts import AlertManager, ConsoleSink, JsonlEventSink  # noqa: E402
from inc.fusion import DrowsinessEngine  # noqa: E402
from inc.receiver import FrameReceiver, SignalReceiver  # noqa: E402
from inc.uno_q import UnoQAlertSink  # noqa: E402


def main() -> None:
    engine = DrowsinessEngine()
    uno_q = UnoQAlertSink()
    # uno_q is a state sink: the sketch must hear CALIBRATING and
    # recovery to ALERT too, not only cooldown-gated alarms, or its
    # buzzer/LED/motor stay stuck on the last alarm pattern.
    alerts = AlertManager(
        sinks=[ConsoleSink(), JsonlEventSink("inc-events.jsonl")],
        state_sinks=[uno_q],
    )
    lock = threading.Lock()

    def on_signals(signals) -> None:
        with lock:
            alerts.handle(engine.update(signals))

    def heartbeat() -> None:
        while True:
            uno_q.heartbeat()
            time.sleep(3)

    threading.Thread(target=heartbeat, daemon=True).start()
    print("INC on UNO Q: Python engine live, C++ sketch owns buzzer/LED/motor.")

    if os.environ.get("INC_MODE") == "frames":
        import cv2  # type: ignore
        import numpy as np  # type: ignore

        from inc.mediapipe_adapter import MediaPipeAdapter

        adapter = MediaPipeAdapter()

        def on_frame(jpeg: bytes) -> None:
            frame = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
            if frame is not None:
                on_signals(adapter.process(frame))

        FrameReceiver(port=8765).run(on_frame)
    else:
        # Also serve the phone page / frame endpoint in the background
        # so either camera source can connect.
        threading.Thread(
            target=lambda: FrameReceiver(port=8765).run(lambda jpeg: None),
            daemon=True,
        ).start()
        SignalReceiver(port=8766).run(on_signals)


if __name__ == "__main__":
    main()
