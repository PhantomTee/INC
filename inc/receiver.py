"""WiFi camera/signal receivers for INC on the Arduino UNO Q.

The UNO Q has no camera of its own in this setup, so the camera lives
where it already exists: a laptop webcam or a phone. Three ways in,
all over the local WiFi network, all standard library:

1. Signals (best): the laptop/phone runs landmark extraction locally
   and sends only numbers (EAR, MAR, pitch, yaw, gaze) as JSON over
   UDP. Tiny bandwidth, no video leaves the camera device.
   See tools/camera_sender.py --signals.
2. Frames: the laptop/phone POSTs JPEG frames to the UNO Q over HTTP
   (POST /frame). The UNO Q runs MediaPipe on each frame.
3. MJPEG pull: a phone IP-camera app or the laptop sender serves an
   MJPEG stream and INC pulls it with --source http://<ip>:<port>/video.

Receivers only transport data; the DrowsinessEngine judges it.
"""
from __future__ import annotations

import json
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable

from .fusion import FrameSignals
from .reliability import FrameQuality

PHONE_PAGE = """<!doctype html>
<html><head><meta charset="utf-8"><title>INC phone camera</title></head>
<body style="font-family:sans-serif;background:#111;color:#eee;text-align:center">
<h2>INC phone camera</h2>
<video id="v" autoplay playsinline muted style="width:92vw;max-width:480px"></video>
<p id="s">starting camera...</p>
<script>
const v=document.getElementById('v'),s=document.getElementById('s');
const c=document.createElement('canvas');c.width=640;c.height=480;
navigator.mediaDevices.getUserMedia({video:{facingMode:'user'},audio:false})
.then(stream=>{v.srcObject=stream;s.textContent='streaming to INC over WiFi';
 setInterval(()=>{const x=c.getContext('2d');x.drawImage(v,0,0,640,480);
  c.toBlob(b=>fetch('/frame',{method:'POST',body:b}),'image/jpeg',0.7);},100);})
.catch(e=>{s.textContent='camera blocked: '+e.message+
 ' (browsers require HTTPS or localhost for camera access;'+
 ' use an IP-camera app MJPEG stream instead, see docs/UNO_Q.md)';});
</script></body></html>"""


def signals_from_json(payload: bytes, fallback_timestamp: float) -> FrameSignals:
    """Parse one signal datagram. Raises ValueError on bad input."""
    data = json.loads(payload.decode("utf-8"))
    quality = data.get("quality") or {}
    return FrameSignals(
        timestamp=float(data.get("timestamp", fallback_timestamp)),
        ear=float(data["ear"]),
        mar=float(data.get("mar", 0.0)),
        pitch_deg=float(data.get("pitch", data.get("pitch_deg", 0.0))),
        yaw_deg=float(data.get("yaw", data.get("yaw_deg", 0.0))),
        gaze_ratio=float(data.get("gaze", data.get("gaze_ratio", 0.5))),
        quality=FrameQuality(
            face_confidence=float(quality.get("face_confidence", 1.0)),
            landmark_jitter=float(quality.get("landmark_jitter", 0.0)),
            brightness=float(quality.get("brightness", 0.5)),
            face_fraction=float(quality.get("face_fraction", 0.2)),
        ),
    )


def signals_to_json(signals: FrameSignals) -> bytes:
    return json.dumps({
        "timestamp": signals.timestamp, "ear": signals.ear, "mar": signals.mar,
        "pitch": signals.pitch_deg, "yaw": signals.yaw_deg,
        "gaze": signals.gaze_ratio,
        "quality": {
            "face_confidence": signals.quality.face_confidence,
            "landmark_jitter": signals.quality.landmark_jitter,
            "brightness": signals.quality.brightness,
            "face_fraction": signals.quality.face_fraction,
        },
    }).encode("utf-8")


class SignalReceiver:
    """UDP listener for signal JSON from a laptop or phone."""

    def __init__(self, port: int = 8766, host: str = "0.0.0.0") -> None:
        self.port = port
        self.host = host
        self._sock: socket.socket | None = None

    def run(self, on_signals: Callable[[FrameSignals], None]) -> None:
        import time

        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.bind((self.host, self.port))
        print(f"INC listening for camera signals on udp://{self.host}:{self.port} "
              "(laptop/phone: tools/camera_sender.py --signals <this-ip>)")
        try:
            while True:
                payload, _ = self._sock.recvfrom(4096)
                try:
                    on_signals(signals_from_json(payload, time.monotonic()))
                except (ValueError, KeyError, UnicodeDecodeError):
                    continue  # a malformed datagram must not kill the loop
        except KeyboardInterrupt:
            pass
        finally:
            self._sock.close()


class FrameReceiver:
    """HTTP server receiving JPEG frames; serves the phone camera page."""

    def __init__(self, port: int = 8765, host: str = "0.0.0.0") -> None:
        self.port = port
        self.host = host

    def run(self, on_frame: Callable[[bytes], None]) -> None:
        receiver = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):  # keep the console clean
                pass

            def do_GET(self):
                if self.path in ("/", "/index.html"):
                    body = PHONE_PAGE.encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                elif self.path == "/health":
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(b"ok")
                else:
                    self.send_response(404)
                    self.end_headers()

            def do_POST(self):
                if self.path != "/frame":
                    self.send_response(404)
                    self.end_headers()
                    return
                length = int(self.headers.get("Content-Length") or 0)
                frame = self.rfile.read(length) if length else b""
                self.send_response(204)
                self.end_headers()
                if frame:
                    threading.Thread(target=on_frame, args=(frame,),
                                     daemon=True).start()

        server = ThreadingHTTPServer((self.host, self.port), Handler)
        print(f"INC frame receiver on http://{self.host}:{self.port} "
              f"(phone: open that address; laptop: camera_sender.py --push)")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.server_close()
