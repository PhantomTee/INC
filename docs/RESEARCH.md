# Research: ten edge drowsiness projects, and what INC took from each

Reviewed 14 December 2026. Selection criteria: driver drowsiness or
fatigue detection, explicitly aimed at edge hardware (Raspberry Pi,
Jetson, ESP32, or in-browser), public code. Stars are as observed on
the review date and are a weak signal; architecture and honesty of
evaluation mattered more.

| Project | Hardware | Approach | Licence |
|---|---|---|---|
| [neelanjan00/Driver-Drowsiness-Detection](https://github.com/neelanjan00/Driver-Drowsiness-Detection) (155 stars) | Desktop | dlib landmarks, EAR + MAR + head pose modules | none found |
| [alec-kr/DashSentinel](https://github.com/alec-kr/DashSentinel) | Pi-class + ESP8266 display | MediaPipe FaceMesh, frame-quality and landmark-visibility gates, multi-face driver selection, optional ONNX fusion | MIT |
| [MustafaNazeer/SafeEyes](https://github.com/MustafaNazeer/SafeEyes) | Raspberry Pi 4B | Landmark signals + trained eye-state and temporal fatigue classifiers, subject-independent evaluation, quantized deployment, tiered debounced alerts, eyes-off-road track | MIT |
| [mohameedhamdii/Edge-Deployed-Driver-Drowsiness-Distraction-Detector](https://github.com/mohameedhamdii/Edge-Deployed-Driver-Drowsiness-Distraction-Detector) | Raspberry Pi 4B, 10 FPS target | MediaPipe + dual-head MobileNetV3 (eye/mouth), rPPG heart rate, YOLO phone/seatbelt, PERCLOS state machine, EU DDAW/ADDW framing | MIT |
| [JJiiyun/jetson-driver-monitoring](https://github.com/JJiiyun/jetson-driver-monitoring) | Jetson Nano | YuNet + PFLD 68 landmarks, eye/yawn/PERCLOS risk FSM, OpenCV CUDA vs TensorRT FP32/FP16 benchmark incl. power | none found |
| [Yashaswini-S-Dongre/drowsy-detection-system](https://github.com/Yashaswini-S-Dongre/drowsy-detection-system) | Edge + simulators | Multi-modal: vision (EAR/PERCLOS/MAR/gaze) + vehicle dynamics + optional EEG/ECG, dynamic-attention fusion, three-tier intervention with hysteresis/cooldown | none found |
| [mohammad-sayem-uddin/driver-drowsiness-signal-reliability-gating](https://github.com/mohammad-sayem-uddin/driver-drowsiness-signal-reliability-gating) | Raspberry Pi | Heuristic vision with a RobustnessGuard signal-reliability gate, research-grade documentation | MIT |
| [AnirudhChhabra54/DriveGuard](https://github.com/AnirudhChhabra54/DriveGuard) | Browser | MediaPipe 468 landmarks + custom CNN in TensorFlow.js, INT8 quantized to 1.17 MB, EAR + PERCLOS, fully client-side | MIT (badge) |
| [alpha19102004/driver-drowsiness-detection-lightweight-model](https://github.com/alpha19102004/driver-drowsiness-detection-lightweight-model) | Jetson Nano, Pi 4 | Lightweight CNN comparison (MobileNet 12.4 FPS, ShuffleNet 15.8 FPS on Jetson Nano; ResNet-18 only 1.14 FPS on Pi 4), quantization/pruning | MIT |
| [jota-f/drowsinessSensor](https://github.com/jota-f/drowsinessSensor) | ESP32-CAM | Edge Impulse model for nod/yawn, progressive buzzer alerts, lighting adaptation | MIT |

## What the best projects do that most do not

1. **They gate the signal before trusting it.** DashSentinel checks
   blur, darkness, overexposure and landmark visibility, and has a
   `VISION DEGRADED` state. The reliability-gating project makes the
   same point as its central thesis. Fixed-threshold EAR scripts
   alarm when the camera is covered; gated systems say so.
2. **They fuse over time, not per frame.** SafeEyes, the Jetson FSM
   project and the multi-modal system all use temporal windows,
   PERCLOS and debounced tiered alerts. A single closed-eye frame is
   a blink; the pattern is the diagnosis.
3. **They evaluate honestly.** SafeEyes uses subject-independent
   splits and regenerates every reported number from a committed
   script. The lightweight-model project reports the Pi 4 number
   (1.14 FPS for ResNet-18) that kills the "just run a CNN" plan.
4. **They treat privacy as architecture.** DriveGuard and the
   EU-framed detector keep frames on-device and log events, not video.

## What INC adopted

- Reliability gating with an explicit `UNKNOWN` fault state
  (DashSentinel, reliability-gating project).
- Multi-signal temporal fusion: closure duration, 60 s PERCLOS,
  blink rate, yawn frequency, nods, gaze-off-road, with reasons
  attached to every risk contribution (SafeEyes, Jetson FSM,
  multi-modal fusion).
- Tiered alerts with hysteresis and cooldowns (SafeEyes, three-tier
  intervention protocol, ESP32 progressive alerts).
- Landmark geometry (EAR/MAR/head pose) as the always-available
  signal, because the Pi FPS numbers show a CNN cannot be the only
  path on low-end hardware (lightweight-model benchmarks).
- Privacy-first event logging: scores and reasons, never frames
  (DriveGuard, EU DDAW/ADDW detector).
- Edge profiles per device class with explicit frame budgets
  (Jetson TensorRT benchmarking discipline).

## What INC adds that none of the ten has

- **Per-driver adaptive calibration.** Every reviewed project uses a
  fixed EAR threshold (typically 0.21-0.25) or a trained classifier.
  INC learns the individual driver's open-eye baseline in the first
  seconds and sets the closure threshold relative to it, with blink
  rejection during calibration.
- **A zero-dependency core.** The fusion engine is pure standard
  library and unit-tested without a camera, a model file, or a
  dataset, so the safety logic can be verified on any machine and
  replayed from recorded signals (`--replay`).
- **Abstention as a first-class output.** Unreliable signal freezes
  judgement and escalates to `UNKNOWN` on its own cooldown, separate
  from drowsiness, so a blocked camera is never read as a safe driver.

## What INC deliberately does not do

- No rPPG heart rate, phone/seatbelt YOLO, EEG/ECG or steering
  dynamics. Each is a research project of its own; INC keeps the
  vision path dependable first. The fusion API accepts extra signals
  when they are ready.
- No accuracy claims. INC has not been evaluated on a labelled
  dataset with subject-independent splits, so it claims none. That
  evaluation, following the SafeEyes pattern, is the next milestone.
- No copied code. Several reviewed repositories have no licence, so
  their code cannot be reused. INC is an original implementation of
  published techniques (EAR, MAR, PERCLOS) and credits the projects
  above for design ideas in NOTICE.md.
