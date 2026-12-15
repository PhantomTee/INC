# Edge deployment

## Raspberry Pi 4/5 (primary target)

```bash
sudo apt install -y python3-pip python3-opencv
pip install -r requirements-edge.txt
python -m inc --source 0 --profile raspberry-pi --buzzer-pin 17 --log events.jsonl
```

- 640x480 at a 15 FPS target keeps MediaPipe FaceMesh inside the
  frame budget on CPU. The INC fusion engine itself costs well under
  a millisecond per frame (`python -m inc --benchmark`); landmark
  inference is the bottleneck.
- Buzzer or LED on GPIO 17 via gpiozero (`--buzzer-pin`). Alert
  pattern: 1 beep drowsy, 3 beeps critical, 2 beeps camera fault.
- Run at boot with the systemd unit in `deploy/inc.service`.
- Night driving needs infrared illumination; without it INC will
  correctly report `UNKNOWN` (too dark) instead of guessing. An
  850 nm IR illuminator plus a NoIR camera is the standard fix.

## Jetson Nano / Orin

```bash
pip install -r requirements-edge.txt
python -m inc --source 0 --profile jetson --log events.jsonl
```

1280x720 at 30 FPS. The Jetson has headroom to add a TensorRT FP16
eye-state model beside the landmarks; feed its output in as an extra
signal rather than replacing the geometry path, so a model failure
degrades to landmark-only instead of blindness.

## ESP32-CAM (bridge mode)

An ESP32-CAM cannot run FaceMesh. Two honest options:

1. Stream MJPEG to a companion Pi/phone and point INC at the stream:
   `python -m inc --source http://<esp32-ip>:81/stream --profile esp32-bridge`
2. Run a tiny Edge Impulse nod/yawn model on the ESP32 itself (the
   approach jota-f/drowsinessSensor takes) and treat it as a coarse
   first alarm, with INC on the companion device for the full fusion.

## Desktop development

```bash
python -m inc --demo        # synthetic driver, no camera
python -m inc --benchmark   # engine throughput
python -m inc --replay examples/replay_sample.csv
python -m inc --source 0 --profile desktop
```

## Fleet use

`--webhook https://your-endpoint/events` POSTs alert events as JSON
(level, risk, reasons, timestamp). Frames and landmarks never leave
the device; the JSONL log contains scores and reasons only.
