"""Send a laptop webcam to INC on the Arduino UNO Q over WiFi.

Run this on the laptop. Three modes:

  # Best: landmarks on the laptop, only numbers over WiFi (UDP)
  python tools/camera_sender.py --signals 192.168.1.42

  # JPEG frames pushed to the UNO Q, which runs MediaPipe itself
  python tools/camera_sender.py --push 192.168.1.42

  # MJPEG server on the laptop; INC pulls it
  python tools/camera_sender.py --serve 8080
  # then on the UNO Q: python -m inc --source http://<laptop-ip>:8080/video

Phone instead of laptop: use an IP-camera app that serves MJPEG and
point INC at its stream URL, or open http://<uno-q-ip>:8765/ in the
phone browser (see docs/UNO_Q.md for the HTTPS caveat).
"""
from __future__ import annotations

import argparse
import socket
import sys
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def _open_camera(index: int, width: int = 640, height: int = 480):
    try:
        import cv2  # type: ignore
    except ImportError:
        print("OpenCV is not installed on this laptop: "
              "pip install opencv-python mediapipe", file=sys.stderr)
        raise SystemExit(2)
    capture = cv2.VideoCapture(index)
    capture.set(cv2.CAP_PROP_FRAME_WIDTH, width)
    capture.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
    if not capture.isOpened():
        print(f"could not open webcam {index}", file=sys.stderr)
        raise SystemExit(2)
    return cv2, capture


def run_signals(host: str, port: int, camera: int, fps: int) -> int:
    from inc.mediapipe_adapter import MediaPipeAdapter
    from inc.receiver import signals_to_json

    cv2, capture = _open_camera(camera)
    adapter = MediaPipeAdapter()
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    print(f"sending landmark signals to udp://{host}:{port} at {fps} fps "
          "(no video leaves this laptop). Ctrl+C to stop.")
    try:
        while True:
            ok, frame = capture.read()
            if ok:
                sock.sendto(signals_to_json(adapter.process(frame)), (host, port))
            time.sleep(1.0 / fps)
    except KeyboardInterrupt:
        pass
    finally:
        capture.release()
    return 0


def run_push(host: str, port: int, camera: int, fps: int) -> int:
    cv2, capture = _open_camera(camera)
    url = f"http://{host}:{port}/frame"
    print(f"pushing JPEG frames to {url} at {fps} fps. Ctrl+C to stop.")
    try:
        while True:
            ok, frame = capture.read()
            if ok:
                ok, jpeg = cv2.imencode(".jpg", frame,
                                        [cv2.IMWRITE_JPEG_QUALITY, 70])
                if ok:
                    request = urllib.request.Request(
                        url, data=jpeg.tobytes(), method="POST",
                        headers={"Content-Type": "image/jpeg"})
                    try:
                        urllib.request.urlopen(request, timeout=1).close()
                    except OSError:
                        pass
            time.sleep(1.0 / fps)
    except KeyboardInterrupt:
        pass
    finally:
        capture.release()
    return 0


def run_serve(port: int, camera: int, fps: int) -> int:
    cv2, capture = _open_camera(camera)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if self.path != "/video":
                self.send_response(404)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type",
                             "multipart/x-mixed-replace; boundary=frame")
            self.end_headers()
            try:
                while True:
                    ok, frame = capture.read()
                    if not ok:
                        continue
                    ok, jpeg = cv2.imencode(".jpg", frame,
                                            [cv2.IMWRITE_JPEG_QUALITY, 70])
                    if not ok:
                        continue
                    self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\n"
                                     b"Content-Length: "
                                     + str(len(jpeg)).encode() + b"\r\n\r\n"
                                     + jpeg.tobytes() + b"\r\n")
                    time.sleep(1.0 / fps)
            except (BrokenPipeError, ConnectionResetError):
                pass

    print(f"MJPEG webcam at http://0.0.0.0:{port}/video "
          f"(on the UNO Q: python -m inc --source http://<laptop-ip>:{port}/video)")
    try:
        ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        capture.release()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--signals", metavar="UNO_Q_IP",
                       help="send landmark signals (UDP) to the UNO Q")
    group.add_argument("--push", metavar="UNO_Q_IP",
                       help="push JPEG frames (HTTP) to the UNO Q")
    group.add_argument("--serve", metavar="PORT", type=int,
                       help="serve MJPEG for INC to pull")
    parser.add_argument("--camera", type=int, default=0)
    parser.add_argument("--fps", type=int, default=15)
    parser.add_argument("--signal-port", type=int, default=8766)
    parser.add_argument("--frame-port", type=int, default=8765)
    args = parser.parse_args()
    if args.signals:
        return run_signals(args.signals, args.signal_port, args.camera, args.fps)
    if args.push:
        return run_push(args.push, args.frame_port, args.camera, args.fps)
    return run_serve(args.serve, args.camera, args.fps)


if __name__ == "__main__":
    raise SystemExit(main())
