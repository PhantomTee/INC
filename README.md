# INC

Edge driver-drowsiness detection that runs entirely on the device.
No cloud, no frames stored, no biometric identification.

INC fuses eye closure, PERCLOS, blink behaviour, yawns, head nods and
gaze-off-road into one risk score with tiered alerts. It calibrates to
the individual driver instead of using a fixed eye threshold, and it
knows when it cannot see: a covered camera, a dark cabin or a
camera stream that stops altogether produces a distinct `UNKNOWN`
fault state, never a false drowsiness alarm and never silent
confidence.

The core engine is pure Python standard library, so it runs on a
Raspberry Pi 4/5, a Jetson Nano/Orin, or a laptop. Camera support
(MediaPipe FaceMesh + OpenCV) is an optional extra.

## Quick start

```bash
# No camera, no dependencies: scripted synthetic driver
python -m inc --demo

# Engine throughput on this device
python -m inc --benchmark

# Tests
python -m unittest discover -s tests -v
```

Live camera on an edge device:

```bash
pip install -r requirements-edge.txt
python -m inc --source 0 --profile raspberry-pi --buzzer-pin 17 --log events.jsonl
```

Profiles: `raspberry-pi`, `jetson`, `esp32-bridge`, `uno-q`, `desktop`.
See [docs/EDGE_DEPLOYMENT.md](docs/EDGE_DEPLOYMENT.md).

## Arduino UNO Q: Python + C++, laptop/phone camera over WiFi

INC splits across the UNO Q's two processors: the Python engine on
the Linux side, a C++ alert sketch (buzzer, LED, vibration motor,
watchdog) on the STM32 side, connected by the Arduino Bridge. The
camera can be a laptop webcam or a phone on the same WiFi:

```bash
python -m inc --listen-signals --uno-q          # on the UNO Q
python tools/camera_sender.py --signals <uno-q-ip>   # on the laptop
```

Full wiring, App Lab setup and the three camera options are in
[docs/UNO_Q.md](docs/UNO_Q.md).

## How it works

1. **Calibration.** The first seconds learn the driver's own open-eye
   EAR baseline (median, blink-rejected). The closure threshold is set
   relative to that driver, not a population constant.
2. **Reliability gating.** Every frame is scored for face confidence,
   landmark jitter, brightness and face size. Unreliable frames freeze
   judgement; three seconds of them raises `UNKNOWN`.
3. **Fusion.** Continuous closure (microsleep), rolling 60-second
   PERCLOS, blink rate, yawn frequency, head nods, head-down posture
   and sustained gaze/head away from the road each contribute weighted
   risk, with a human-readable reason for every contribution.
4. **Alerts.** Risk maps to `ALERT` / `DROWSY` / `CRITICAL` with
   hysteresis so alarms do not flap, plus per-level cooldowns so the
   driver does not learn to ignore them. Sinks: console, JSONL event
   log (scores only), webhook for fleets, Raspberry Pi GPIO buzzer.

```python
from inc import DrowsinessEngine, FrameSignals

engine = DrowsinessEngine()
assessment = engine.update(FrameSignals(timestamp=t, ear=0.31, mar=0.15))
print(assessment.level, assessment.risk, assessment.reasons)
```

## Why it is built this way

INC was designed after reviewing ten open-source edge drowsiness
projects (Raspberry Pi, Jetson, ESP32-CAM and in-browser). The full
comparison, what each project does best, and which ideas INC adopted
or deliberately rejected is in [docs/RESEARCH.md](docs/RESEARCH.md).
No code was copied from those projects; INC is an original
implementation and credits the ideas in [NOTICE.md](NOTICE.md).

## Replay recorded signals

```bash
python -m inc --replay examples/replay_sample.csv
```

CSV columns: `timestamp,ear,mar,pitch,yaw,gaze`.

## Safety note

INC is an engineering prototype, not a certified safety system and
not a medical device. It does not replace rest. If you are drowsy,
stop and sleep.

## License

MIT. See [LICENSE](LICENSE).
