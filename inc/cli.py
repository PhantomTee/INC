"""INC command line.

Modes:
  --demo       synthetic driver, no camera needed (calibration, then
               alert driving, then yawns, microsleep, camera blocked)
  --benchmark  engine throughput on this device
  --replay F   replay a CSV of signals (timestamp,ear,mar,pitch,yaw,gaze)
  --source N   live camera via OpenCV + MediaPipe (edge extras)
"""
from __future__ import annotations

import argparse
import csv
import math
import sys
import threading
import time

from .alerts import AlertManager, ConsoleSink, GpioBuzzerSink, JsonlEventSink, WebhookSink
from .config import get_profile
from .fusion import DrowsinessEngine, FrameSignals
from .reliability import FrameQuality
from .watchdog import InputWatchdog


def _synthetic_driver(fps: int = 15):
    """Yield (signals, narration) for a scripted 75-second drive."""
    t = 0.0
    step = 1.0 / fps

    def emit(seconds, ear, mar=0.15, pitch=0.0, yaw=0.0, gaze=0.5,
             quality=None, note=""):
        nonlocal t
        frames = []
        for i in range(int(seconds * fps)):
            frames.append((FrameSignals(
                timestamp=t, ear=ear(i) if callable(ear) else ear, mar=mar,
                pitch_deg=pitch, yaw_deg=yaw, gaze_ratio=gaze,
                quality=quality or FrameQuality(),
            ), note if i == 0 else ""))
            t += step
        return frames

    yield from emit(4, 0.31, note="calibrating on this driver's open-eye baseline")
    yield from emit(10, lambda i: 0.05 if i % 60 < 3 else 0.31,
                    note="alert driving, normal blinks")
    for label in ("a long yawn", "another yawn", "third yawn inside five minutes"):
        yield from emit(3, 0.30, mar=0.72, note=label)
        yield from emit(3, 0.30, mar=0.15)
    yield from emit(4, 0.29, pitch=24.0, note="head nodding down")
    yield from emit(3, 0.04, note="microsleep: eyes closed for three seconds")
    yield from emit(6, 0.31, note="recovered, eyes open")
    yield from emit(5, 0.0, quality=FrameQuality(face_confidence=0.0, brightness=0.02),
                    note="camera covered: INC must say UNKNOWN, not drowsy")
    yield from emit(5, 0.31, gaze=0.9, note="looking sideways at a phone")
    yield from emit(5, 0.31, note="back to alert driving")


def run_demo() -> int:
    engine = DrowsinessEngine()
    alerts = AlertManager()
    last_level = None
    for signals, note in _synthetic_driver():
        if note:
            print(f"\n-- {note}")
        a = engine.update(signals)
        sent = alerts.handle(a)
        if a.level is not last_level and not sent:
            print(f"[{a.level.value.upper()}] risk={a.risk:.0f} "
                  f"perclos={a.perclos:.0%} calibration={a.calibration_progress:.0%}")
        last_level = a.level
    print("\nDemo complete. No camera, no frames stored, scores only.")
    return 0


def run_benchmark(seconds: float = 3.0) -> int:
    engine = DrowsinessEngine()
    start = time.perf_counter()
    frames = 0
    t = 0.0
    while time.perf_counter() - start < seconds:
        ear = 0.31 + 0.02 * math.sin(t)
        engine.update(FrameSignals(timestamp=t, ear=ear, mar=0.2))
        t += 1.0 / 30.0
        frames += 1
    elapsed = time.perf_counter() - start
    print(f"engine throughput: {frames / elapsed:,.0f} frames/sec "
          f"({elapsed / frames * 1e6:.1f} us/frame) on this device")
    print("Landmark inference, not fusion, is the edge bottleneck; "
          "budget it with --profile (see docs/EDGE_DEPLOYMENT.md).")
    return 0


def run_replay(path: str, alerts: AlertManager) -> int:
    engine = DrowsinessEngine()
    with open(path, newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            signals = FrameSignals(
                timestamp=float(row["timestamp"]), ear=float(row["ear"]),
                mar=float(row.get("mar") or 0), pitch_deg=float(row.get("pitch") or 0),
                yaw_deg=float(row.get("yaw") or 0),
                gaze_ratio=float(row.get("gaze") or 0.5),
            )
            alerts.handle(engine.update(signals))
    return 0


def run_camera(source: str, profile_name: str, alerts: AlertManager) -> int:
    try:
        import cv2  # type: ignore
    except ImportError:
        print("OpenCV is not installed. Install the edge extras: "
              "pip install -r requirements-edge.txt", file=sys.stderr)
        return 2
    from .mediapipe_adapter import MediaPipeAdapter

    profile = get_profile(profile_name)
    capture = cv2.VideoCapture(int(source) if source.isdigit() else source)
    capture.set(cv2.CAP_PROP_FRAME_WIDTH, profile.frame_width)
    capture.set(cv2.CAP_PROP_FRAME_HEIGHT, profile.frame_height)
    if not capture.isOpened():
        print(f"could not open camera source {source!r}", file=sys.stderr)
        return 2
    adapter = MediaPipeAdapter()
    watchdog = InputWatchdog(DrowsinessEngine(), alerts)
    watchdog.start()
    print(f"INC running on profile {profile.name} "
          f"({profile.frame_width}x{profile.frame_height}, target {profile.target_fps} fps). "
          "Ctrl+C to stop. Frames are processed on-device and never stored.")
    try:
        while True:
            ok, frame = capture.read()
            if not ok:
                # Stream stalled/dropped: the watchdog turns silence
                # into UNKNOWN instead of freezing on the last level.
                time.sleep(0.1)
                continue
            watchdog.handle(adapter.process(frame))
    except KeyboardInterrupt:
        pass
    finally:
        watchdog.stop()
        capture.release()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="inc", description=__doc__)
    parser.add_argument("--demo", action="store_true", help="synthetic driver, no camera")
    parser.add_argument("--benchmark", action="store_true", help="engine throughput")
    parser.add_argument("--replay", metavar="CSV", help="replay recorded signals")
    parser.add_argument("--source", metavar="N", help="camera index or stream URL")
    parser.add_argument("--profile", default="desktop",
                        help="raspberry-pi | jetson | esp32-bridge | desktop")
    parser.add_argument("--log", metavar="PATH", help="append events to a JSONL file")
    parser.add_argument("--webhook", metavar="URL", help="POST alert events to this URL")
    parser.add_argument("--buzzer-pin", type=int, help="Raspberry Pi GPIO buzzer pin")
    parser.add_argument("--uno-q", action="store_true",
                        help="drive buzzer/LED/motor via the UNO Q C++ sketch (Bridge)")
    parser.add_argument("--listen-signals", metavar="PORT", type=int, nargs="?",
                        const=8766, help="receive landmark signals over WiFi (UDP)")
    parser.add_argument("--listen-frames", metavar="PORT", type=int, nargs="?",
                        const=8765, help="receive JPEG frames over WiFi (HTTP)")
    args = parser.parse_args(argv)

    sinks = [ConsoleSink()]
    if args.log:
        sinks.append(JsonlEventSink(args.log))
    if args.webhook:
        sinks.append(WebhookSink(args.webhook))
    if args.buzzer_pin is not None:
        sinks.append(GpioBuzzerSink(args.buzzer_pin))
    state_sinks = []
    if args.uno_q:
        from .uno_q import UnoQAlertSink

        # State sink, not alert sink: the sketch must hear CALIBRATING
        # and recovery to ALERT too, and steady levels refresh its
        # watchdog. Alert cooldowns would leave it stuck alarming.
        state_sinks.append(UnoQAlertSink())
    alerts = AlertManager(sinks=sinks, state_sinks=state_sinks)

    if args.demo:
        return run_demo()
    if args.benchmark:
        return run_benchmark()
    if args.replay:
        return run_replay(args.replay, alerts)
    if args.source is not None:
        return run_camera(args.source, args.profile, alerts)
    if args.listen_signals is not None:
        from .receiver import SignalReceiver

        watchdog = InputWatchdog(DrowsinessEngine(), alerts)
        watchdog.start()
        try:
            SignalReceiver(port=args.listen_signals).run(watchdog.handle)
        finally:
            watchdog.stop()
        return 0
    if args.listen_frames is not None:
        try:
            import cv2  # type: ignore
            import numpy as np  # type: ignore
        except ImportError:
            print("Frame mode needs OpenCV + MediaPipe on this device: "
                  "pip install -r requirements-edge.txt. Or use "
                  "--listen-signals and let the laptop/phone do vision.",
                  file=sys.stderr)
            return 2
        from .mediapipe_adapter import MediaPipeAdapter
        from .receiver import FrameReceiver

        watchdog = InputWatchdog(DrowsinessEngine(), alerts)
        watchdog.start()
        adapter = MediaPipeAdapter()
        frame_lock = threading.Lock()

        def on_frame(jpeg: bytes) -> None:
            # FrameReceiver calls this from a thread per frame;
            # MediaPipe and the engine are single-threaded here.
            with frame_lock:
                frame = cv2.imdecode(np.frombuffer(jpeg, np.uint8),
                                     cv2.IMREAD_COLOR)
                if frame is not None:
                    watchdog.handle(adapter.process(frame))

        try:
            FrameReceiver(port=args.listen_frames).run(on_frame)
        finally:
            watchdog.stop()
        return 0
    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
