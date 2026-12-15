"""INC App Lab entry point for the Arduino UNO Q (Linux/Python side).

Copy the inc/ package next to this file in your App Lab app, with
firmware/uno_q/sketch/sketch.ino as the sketch. This program:

- listens on WiFi for landmark signals from a laptop/phone camera
  (UDP 8766) and JPEG frames (HTTP 8765, phone browser page at /)
- runs the INC drowsiness engine behind an input watchdog: if the
  camera stream stops, the level goes UNKNOWN instead of freezing
  on the last assessment
- drives the buzzer/LED/vibration motor through the C++ sketch over
  the Arduino Bridge, with a heartbeat the sketch watchdog checks.
  The heartbeat only proves Python is alive; a lost camera is
  reported as UNKNOWN by the input watchdog, and if Python itself
  dies the sketch watchdog raises the fault pattern.

Set INC_MODE=frames to run MediaPipe on the UNO Q itself instead of
receiving signals. Signals mode is recommended: the laptop/phone does
the vision work, the board does the judging and the alerting. In
signals mode the phone frame endpoint still works if OpenCV and
MediaPipe happen to be installed on the board; if they are not, the
first frame prints a warning instead of being silently discarded.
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
from inc.watchdog import InputWatchdog  # noqa: E402


def main() -> None:
    uno_q = UnoQAlertSink()
    # uno_q is a state sink: the sketch must hear CALIBRATING and
    # recovery to ALERT too, not only cooldown-gated alarms, or its
    # buzzer/LED/motor stay stuck on the last alarm pattern.
    alerts = AlertManager(
        sinks=[ConsoleSink(), JsonlEventSink("inc-events.jsonl")],
        state_sinks=[uno_q],
    )
    watchdog = InputWatchdog(DrowsinessEngine(), alerts)
    watchdog.start()

    def heartbeat() -> None:
        while True:
            uno_q.heartbeat()
            time.sleep(3)

    threading.Thread(target=heartbeat, daemon=True).start()
    print("INC on UNO Q: Python engine live, C++ sketch owns buzzer/LED/motor.")

    frame_lock = threading.Lock()
    adapter_state: dict = {"adapter": None, "warned": False}

    def on_frame(jpeg: bytes) -> None:
        # FrameReceiver calls this from a thread per frame; MediaPipe
        # is not thread-safe, so serialise frame processing.
        with frame_lock:
            if adapter_state["adapter"] is None:
                try:
                    import cv2  # type: ignore  # noqa: F401
                    import numpy  # type: ignore  # noqa: F401

                    from inc.mediapipe_adapter import MediaPipeAdapter

                    adapter_state["adapter"] = MediaPipeAdapter()
                except Exception:
                    if not adapter_state["warned"]:
                        adapter_state["warned"] = True
                        print(
                            "INC: JPEG frames are arriving but OpenCV/"
                            "MediaPipe are not installed on the board, "
                            "so frames cannot be judged. Use signals "
                            "mode (camera_sender.py --signals) or "
                            "install requirements-edge.txt."
                        )
                    return
            import cv2  # type: ignore
            import numpy as np  # type: ignore

            frame = cv2.imdecode(np.frombuffer(jpeg, np.uint8),
                                 cv2.IMREAD_COLOR)
            if frame is not None:
                watchdog.handle(adapter_state["adapter"].process(frame))

    try:
        if os.environ.get("INC_MODE") == "frames":
            FrameReceiver(port=8765).run(on_frame)
        else:
            # Also serve the phone page / frame endpoint in the
            # background so either camera source can connect.
            threading.Thread(
                target=lambda: FrameReceiver(port=8765).run(on_frame),
                daemon=True,
            ).start()
            SignalReceiver(port=8766).run(watchdog.handle)
    finally:
        watchdog.stop()


if __name__ == "__main__":
    main()
