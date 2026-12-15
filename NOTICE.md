# Notice and credits

INC is an original implementation by Thalhat Shuaib. No source code
was copied from the projects below. They were reviewed for design
ideas, and the comparison is documented in docs/RESEARCH.md.

Design ideas credited:

- alec-kr/DashSentinel (MIT): frame-quality and landmark-visibility
  gating, degraded-vision state.
- MustafaNazeer/SafeEyes (MIT): tiered debounced alerts, eyes-off-road
  track, honest subject-independent evaluation as the standard to meet.
- mohameedhamdii/Edge-Deployed-Driver-Drowsiness-Distraction-Detector
  (MIT): EU DDAW/ADDW framing, privacy-first on-device architecture.
- JJiiyun/jetson-driver-monitoring: PERCLOS risk FSM and Jetson
  TensorRT benchmarking discipline.
- Yashaswini-S-Dongre/drowsy-detection-system: multi-modal fusion and
  three-tier intervention with hysteresis and cooldown.
- mohammad-sayem-uddin/driver-drowsiness-signal-reliability-gating
  (MIT): signal-reliability gating as a central design principle.
- AnirudhChhabra54/DriveGuard: fully client-side privacy model,
  quantized-model footprint discipline.
- alpha19102004/driver-drowsiness-detection-lightweight-model (MIT):
  published FPS numbers for lightweight CNNs on Jetson Nano and Pi 4.
- jota-f/drowsinessSensor (MIT): ESP32-CAM progressive alerts.
- neelanjan00/Driver-Drowsiness-Detection: the classic EAR/MAR/head
  pose module split that most projects start from.

Eye Aspect Ratio, Mouth Aspect Ratio and PERCLOS are published
techniques from the driver-monitoring literature.
