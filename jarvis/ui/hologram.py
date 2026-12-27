"""
Hologram screen — a 3D workspace in the browser that you move with your hands.

Serves ui/web/holo.html on this PC only (127.0.0.1). The page reads /state for
JARVIS's voice level, last lines, system gauges and spending, shows any .stl file
from the models/ folder, and, while he works on the screen, what he sees. The webcam picture stays inside the browser.

Three.js and the hand tracker come from assets/web/ (put there by setup.bat).
A missing file is loaded from the public CDN instead.
"""

import json
import os
import re
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlsplit

from jarvis.mind.budget import BUDGET
from jarvis.paths import ROOT, asset, bundled

PORT = 8766
WEB = bundled("ui", "web")
VENDOR = asset("web")
MODELS = os.path.join(ROOT, "models")

THREE = "0.188.0"
TASKS_VISION = "1.5.0"
CDN = {
    "three/": f"https://cdn.jsdelivr.net/npm/three@{THREE}/build/",
    "tasks-vision/": f"https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@{TASKS_VISION}/",
    "hand_landmarker.task": "https://storage.googleapis.com/mediapipe-models/"
                            "hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task",
}
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript",
         ".mjs": "text/javascript", ".wasm": "application/wasm",
         ".stl": "model/stl", ".task": "application/octet-stream"}


def inside(root, relative):
    """The full path of a file inside `root`, or None. Refused by its spelling
    first: only looking at a path on another server would sign in to that server."""
    relative = relative.replace("\\", "/")
    if relative.startswith("/") or ":" in relative or "\0" in relative \
            or ".." in relative.split("/"):
        return None
    root = os.path.realpath(root)
    path = os.path.realpath(os.path.join(root, relative))
    if os.path.commonpath([root, path]) == root and os.path.isfile(path):
        return path
    return None


def models():
    try:
        return sorted(f for f in os.listdir(MODELS) if f.lower().endswith(".stl"))
    except OSError:
        return []


class Hologram:
    def __init__(self, state, brain=None, port=PORT):
        self.state, self.brain, self.port = state, brain, port
        self._server = None
        self._stats = (0.0, {})

    @property
    def url(self):
        return f"http://127.0.0.1:{self.port}/"

    def start(self):
        if self._server is None:
            self._server = ThreadingHTTPServer(("127.0.0.1", self.port),
                                               _handler(self))
            self.port = self._server.server_address[1]
            threading.Thread(target=self._server.serve_forever,
                             daemon=True).start()

    def open(self):
        self.start()
        webbrowser.open(self.url)

    def _system(self):
        if time.time() - self._stats[0] > 1.0:
            stats = {}
            try:
                import psutil
                battery = psutil.sensors_battery()
                stats = {"cpu": psutil.cpu_percent(),
                         "ram": psutil.virtual_memory().percent,
                         "battery": battery.percent if battery else None}
            except Exception:
                pass
            self._stats = (time.time(), stats)
        return self._stats[1]

    def snapshot(self):
        s = self.state
        hub = getattr(self.brain, "hub", None)
        return {"speaking": s.speaking, "level": round(s.level, 3),
                "status": s.status, "heard": s.problem or s.partial or s.heard,
                "reply": s.reply, "system": self._system(),
                "budget": BUDGET.status(), "work": s.work.snapshot(),
                "devices": sorted(hub.online()) if hub else [],
                "models": models()}


def _handler(holo):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, code, body, ctype, extra=()):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            for k, v in extra:
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _file(self, path, cache=False):
            with open(path, "rb") as f:
                body = f.read()
            ctype = TYPES.get(os.path.splitext(path)[1].lower(),
                              "application/octet-stream")
            self._send(200, body, ctype, [("Cache-Control", "max-age=86400"
                                           if cache else "no-store")])

        def do_GET(self):
            # a web page elsewhere must not be able to read /state through a
            # host name that points here
            host = self.headers.get("Host", "").rsplit(":", 1)[0]
            if host not in ("127.0.0.1", "localhost"):
                self._send(403, b"forbidden", "text/plain")
                return
            path = unquote(urlsplit(self.path).path)
            if path == "/":
                self._file(os.path.join(WEB, "holo.html"))
            elif path == "/screen.jpg":
                picture = holo.state.work.picture
                if picture:
                    self._send(200, picture, "image/jpeg",
                               [("Cache-Control", "no-store")])
                else:
                    self._send(404, b"nothing yet", "text/plain")
            elif path in ("/hands.js", "/film.js"):
                self._file(os.path.join(WEB, path[1:]))
            elif path == "/state":
                self._send(200, json.dumps(holo.snapshot()).encode("utf-8"),
                           "application/json", [("Cache-Control", "no-store")])
            elif path.startswith("/models/"):
                name = path[len("/models/"):]
                found = inside(MODELS, name) if name in models() else None
                if found:
                    self._file(found)
                else:
                    self._send(404, b"not found", "text/plain")
            elif path.startswith("/vendor/"):
                self._vendor(path[len("/vendor/"):])
            else:
                self._send(404, b"not found", "text/plain")

        def _vendor(self, name):
            found = inside(VENDOR, name)
            if found:
                self._file(found, cache=True)
                return
            for prefix, base in CDN.items():
                if name.startswith(prefix) and ".." not in name \
                        and re.fullmatch(r"[\w./-]+", name):
                    target = base + name[len(prefix):]
                    self._send(302, b"", "text/plain", [("Location", target)])
                    return
            self._send(404, b"not found", "text/plain")

    return Handler
