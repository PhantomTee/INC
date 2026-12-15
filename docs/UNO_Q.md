# INC on the Arduino UNO Q (Python + C++, WiFi camera)

The UNO Q is a dual-brain board, and INC splits across both brains
the way the board intends:

- **Python on the Linux side** (Qualcomm Dragonwing QRB2210, Debian):
  the INC drowsiness engine, WiFi receivers, event log.
- **C++ sketch on the microcontroller side** (STM32U585): buzzer, LED
  and vibration motor with non-blocking patterns, plus a watchdog.
  If Python stops heartbeating for 10 seconds, the MCU raises its own
  fault pattern. A dead detector never looks like a safe driver.
- **Arduino Bridge** connects them: Python calls
  `inc_alert(level, risk)` and `inc_heartbeat()` in the sketch.

The camera does not need to be wired to the board. A laptop webcam or
a phone camera connects over WiFi in one of three ways.

## Camera option 1: laptop webcam, signals only (recommended)

The laptop runs landmark extraction; only numbers cross the WiFi.
No video leaves the laptop, bandwidth is negligible, and the UNO Q
does no vision work.

```bash
# On the UNO Q (or in App Lab, see below)
python -m inc --listen-signals --uno-q --log inc-events.jsonl

# On the laptop
pip install opencv-python mediapipe
python tools/camera_sender.py --signals <uno-q-ip>
```

## Camera option 2: laptop webcam, JPEG frames

The UNO Q receives frames and runs MediaPipe itself. Heavier on the
board, useful when the laptop should stay dumb.

```bash
# On the UNO Q
pip install -r requirements-edge.txt
python -m inc --listen-frames --uno-q

# On the laptop
python tools/camera_sender.py --push <uno-q-ip>
```

Or serve MJPEG from the laptop and let INC pull it:

```bash
python tools/camera_sender.py --serve 8080          # laptop
python -m inc --source http://<laptop-ip>:8080/video --profile uno-q --uno-q
```

## Camera option 3: phone camera

Two routes:

1. **IP-camera app (simplest).** Install an app that serves MJPEG
   (for example "IP Webcam" on Android), start its server, then:
   `python -m inc --source http://<phone-ip>:8080/video --profile uno-q --uno-q`
2. **Phone browser page.** With `--listen-frames` running, open
   `http://<uno-q-ip>:8765/` on the phone. Caveat: mobile browsers
   only allow camera access in a secure context (HTTPS or localhost),
   so on plain HTTP most phones will block it and the page will say
   so. Route 1 avoids this entirely.

Find the UNO Q address from your router, App Lab, or `hostname -I`
on the board. Laptop, phone and board must be on the same WiFi.

## App Lab setup

1. Create a new app in Arduino App Lab.
2. Sketch: replace `sketch/sketch.ino` with
   `firmware/uno_q/sketch/sketch.ino` from this repo.
3. Python: use `firmware/uno_q/python/main.py` as the Python entry
   and copy the `inc/` package beside it.
4. Wire the outputs: buzzer to D8, LED + 220 ohm resistor to D9,
   vibration motor to D10 through a transistor or MOSFET (never
   direct from the pin). MCU headers are 3.3 V logic.
5. Run the app, then start the laptop or phone camera as above.

If the camera stream stops (laptop asleep, phone off the WiFi,
sender crashed), the Python input watchdog raises UNKNOWN after
3 seconds of silence instead of freezing on the last level, so a
dead camera never looks like a safe driver. No camera connected at
all faults after a 15-second startup grace. Reconnecting the camera
clears the fault on its own.

Alert patterns from the sketch: drowsy = two beeps + vibration pulses
per second; critical = continuous buzzer + vibration; unknown/camera
fault = slow single beep with blinking LED; calibrating = LED pulse,
silent.

## Which mode should you use?

Signals mode. The laptop or phone already has a camera and enough
CPU for landmarks; the UNO Q's job is judging, alerting in real time
through the MCU, and failing loudly when anything in the chain dies.
Frame mode exists for when the camera device cannot run MediaPipe.
