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
        self.desktop = None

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

    def on_desktop(self, on):
        """Stand behind the desktop icons (ui/desktop.py), or leave them."""
        if on:
            self.start()
            if self.desktop is None:
                from jarvis.ui.desktop import Desktop
                self.desktop = Desktop(self.url + "?desk", self.state)
            self.desktop.show()
        elif self.desktop:
            self.desktop.hide()

    def _system(self):
        try:
            from jarvis.ui import system
            return system.gauges()
        except Exception:
            return {}

    def snapshot(self):
        s = self.state
        hub = getattr(self.brain, "hub", None)
        return {"speaking": s.speaking, "level": round(s.level, 3),
                "status": s.status, "heard": s.problem or s.partial or s.heard,
                "reply": s.reply, "system": self._system(),
                "budget": BUDGET.status(), "work": s.work.snapshot(),
                "devices": sorted(hub.online()) if hub else [],
                "models": models(), "awake": s.awake}

    def desk(self):
        """What only the page on the desktop needs to know."""
        from jarvis.ui import desktop
        return {"covered": desktop.covered(), "pointer": desktop.pointer()}


def of(brain):
    """The one hologram of this JARVIS, made when it is first wanted."""
    if getattr(brain.ctx, "holo", None) is None:
        brain.ctx.holo = Hologram(brain.ctx.state, brain)
    return brain.ctx.holo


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

        def _json(self, what):
            self._send(200, json.dumps(what).encode("utf-8"), "application/json",
                       [("Cache-Control", "no-store")])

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
            address = urlsplit(self.path)
            path = unquote(address.path)
            if path == "/":
                self._file(os.path.join(WEB, "holo.html"))
            elif path == "/screen.jpg":
                picture = holo.state.work.picture
                if picture:
                    self._send(200, picture, "image/jpeg",
                               [("Cache-Control", "no-store")])
                else:
                    self._send(404, b"nothing yet", "text/plain")
            elif path in ("/hands.js", "/film.js", "/desk.js"):
                self._file(os.path.join(WEB, path[1:]))
            elif path == "/state":
                now = holo.snapshot()
                if address.query == "desk":
                    now.update(holo.desk())
                self._json(now)
            elif path == "/system":
                from jarvis.ui import system
                self._json(system.details())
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
