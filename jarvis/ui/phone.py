"""
Remote bridge — lets a phone (or any other device of yours) send JARVIS a text
command over the network and get the reply back as text, so the phone can
speak it into your earphones.

    phone earphone mic -> phone browser -> POST /command -> Brain.handle()
    phone earphone     <- phone browser <- {"replies": [...]}
    phone earphone     <- phone browser <- POST /speak (JARVIS's own voice, WAV)

It is also where your other computers connect (connector.py, devices.py).

Off by default. Turn on in Settings, or in config.json:

    "bridge_enabled": true,          # start the server with JARVIS
    "bridge_port": 8765,             # optional
    "bridge_host": "auto",           # optional, see hosts() below
    "bridge_local_voice": false      # true = laptop ALSO speaks remote replies

Two random tokens are written to config.json on first start. The phone sends
"bridge_token" with every request: whoever has it can drive this PC. Other
computers send "device_token", which only lets them receive commands.

Plain http can be read and changed by others on the same Wi-Fi. So the bridge
answers only on this PC and on its Tailscale address, where the network itself
is encrypted, unless you name another address in bridge_host. Phone browsers
give the microphone only to https pages; "tailscale serve" makes one, see README.

Standard library only: no new dependencies.
"""

import hmac
import json
import secrets
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from jarvis.mind import policy
from jarvis.mind.budget import BUDGET
from jarvis.core import STOP_WORDS, load_config, save_config
from jarvis.hands.devices import DeviceHub, clean_name
from jarvis.paths import bundled

DEFAULT_PORT = 8765
MAX_BODY = 4096          # bytes; a spoken command is tiny
MAX_RESULT = 256 * 1024  # bytes; command output from another computer


def ensure_token(key="bridge_token"):
    """Return a token, creating and saving it on first use."""
    cfg = load_config()
    token = cfg.get(key)
    if not token:
        token = secrets.token_urlsafe(24)
        cfg[key] = token
        save_config(cfg)
    return token


def tailscale_address():
    """This PC's address in your Tailscale network, or None."""
    try:
        import psutil
        for name, addresses in psutil.net_if_addrs().items():
            for a in addresses:
                if "tailscale" in name.lower() and a.family == socket.AF_INET:
                    return a.address
    except Exception as e:
        print("network addresses:", e)
    return None


def hosts(cfg):
    """Where to listen. "auto": nowhere that others could read along."""
    chosen = cfg.get("bridge_host", "auto")
    if chosen != "auto":
        return [chosen]
    return ["127.0.0.1"] + [h for h in [tailscale_address()] if h]


def address():
    """The address your other devices can use."""
    cfg = load_config()
    host = hosts(cfg)[-1]
    if host == "0.0.0.0":
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect(("192.0.2.1", 9))     # picks a route, sends nothing
                host = s.getsockname()[0]
        except OSError:
            host = "127.0.0.1"
    if host == "127.0.0.1":
        return "Only this PC can connect. Install Tailscale to use your phone."
    return f"http://{host}:{cfg.get('bridge_port', DEFAULT_PORT)}"


def remote_allowed(text):
    """Decide whether a command that arrived over the network may run.
    The rule itself lives in policy.decide(); anything short of ALLOW is
    refused here, because there is nobody at the laptop to approve it."""
    verdict = policy.decide(policy.REMOTE_COMMAND, text, remote=True)
    if verdict == policy.ALLOW:
        return True, ""
    return False, "That one is not allowed remotely, sir."


class Bridge:
    def __init__(self, brain, state):
        self.brain = brain
        self.state = state
        self.token = ensure_token()
        self.device_token = ensure_token("device_token")
        self.local_voice = bool(load_config().get("bridge_local_voice", False))
        self.hub = DeviceHub()

    def speech(self, text, lang):
        """`text` as WAV in JARVIS's own voice, or None when the neural voice
        is not installed (the phone then uses its built-in voice)."""
        voice = self.brain.voice
        neural = getattr(voice, "neural", None)
        if not neural or not text.strip():
            return None
        try:
            return neural.wav(text, lang, voice.rate)
        except Exception as e:
            print("bridge speech error:", e)
            return None

    def run_command(self, text):
        """Run one command through the normal skill router and return the
        list of lines JARVIS said in response."""
        text = (text or "").strip().lower()
        if not text:
            return []
        allowed, why = remote_allowed(text)
        if not allowed:
            return [why or "That command is not allowed remotely, sir."]

        if text in STOP_WORDS and not self.brain.asking:
            self.brain.interrupt()     # now, without waiting for its turn
            return []

        with self.brain.lock, self.brain.voice.capture() as said:
            self.state.source = "remote"   # lets the agent's policy know
            try:
                self.brain.handle(text)
            finally:
                self.state.source = "voice"
                self.state.status = "listening"
        if self.local_voice:
            for line in said:
                self.brain.voice.q.put((line, self.state.lang))
        return list(said)


def _make_handler(bridge):
    class Handler(BaseHTTPRequestHandler):
        server_version = "JarvisBridge/1"

        def log_message(self, *args):   # keep the console quiet
            pass

        def _send(self, code, body, ctype="application/json"):
            data = body if isinstance(body, bytes) else body.encode("utf-8")
            self.send_response(code)
            if not ctype.startswith(("audio/", "image/")):
                ctype += "; charset=utf-8"
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def _authorized(self, device=False):
            got = self.headers.get(
                "X-Jarvis-Device" if device else "X-Jarvis-Token", "")
            want = bridge.device_token if device else bridge.token
            ok = hmac.compare_digest(got.encode(), want.encode())
            if not ok:
                time.sleep(1.0)        # slow down token guessing
            return ok

        def do_GET(self):
            if self.path in ("/", "/index.html"):
                try:
                    with open(bundled("ui", "web", "remote.html"), "rb") as f:
                        self._send(200, f.read(), "text/html")
                except OSError:
                    self._send(500, "remote.html missing", "text/plain")
            elif self.path == "/ping":
                if self._authorized():
                    self._send(200, json.dumps({
                        "ok": True, "lang": bridge.state.lang,
                        "budget": BUDGET.status(),
                        "work": bridge.state.work.snapshot()}))
                else:
                    self._send(401, json.dumps({"error": "bad token"}))
            elif self.path == "/screen":
                picture = bridge.state.work.picture
                if not self._authorized():
                    self._send(401, json.dumps({"error": "bad token"}))
                elif picture:
                    self._send(200, picture, "image/jpeg")
                else:
                    self._send(404, json.dumps({"error": "nothing yet"}))
            else:
                self._send(404, json.dumps({"error": "not found"}))

        def do_POST(self):
            device = self.path in ("/device/poll", "/device/result")
            if not device and self.path not in ("/command", "/speak"):
                self._send(404, json.dumps({"error": "not found"}))
                return
            if not self._authorized(device):
                self._send(401, json.dumps({"error": "bad token"}))
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = 0
            if length <= 0 or length > (MAX_RESULT if device else MAX_BODY):
                self._send(400, json.dumps({"error": "bad length"}))
                return
            try:
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
                text = str(payload.get("text", ""))
            except (ValueError, AttributeError):
                self._send(400, json.dumps({"error": "bad json"}))
                return
            if device:
                self._device(payload)
                return
            if self.path == "/speak":
                audio = bridge.speech(text, str(payload.get("lang", "en")))
                if audio:
                    self._send(200, audio, "audio/wav")
                else:
                    self._send(404, json.dumps({"error": "no neural voice"}))
                return
            replies = bridge.run_command(text)
            self._send(200, json.dumps({
                "replies": replies, "lang": bridge.state.lang,
                "sources": getattr(bridge.state, "sources", []),
                # what a yes would allow, word for word; shown, not spoken
                "question": bridge.brain.agent.question}))

        def _device(self, payload):
            """A connector asking for work, or handing back a result."""
            name = clean_name(payload.get("name", ""))
            if not name:
                self._send(400, json.dumps({"error": "bad name"}))
                return
            mine, new = bridge.hub.owns(name, self.headers.get("X-Jarvis-Key", ""))
            if not mine:
                time.sleep(1.0)
                self._send(403, json.dumps({"error": "this name belongs to another computer"}))
                return
            if new:
                bridge.brain.voice.say(f"A new computer has joined, sir: {name}.")
            if self.path == "/device/poll":
                job = bridge.hub.poll(name, payload.get("os", ""))
                self._send(200, json.dumps({"job": job}))
            else:
                try:
                    ok = bridge.hub.result(name, payload.get("id"),
                                           payload.get("code", 1),
                                           payload.get("output", ""))
                except (TypeError, ValueError):
                    ok = False
                self._send(200, json.dumps({"ok": ok}))

    return Handler


def start(brain, state):
    """Start the bridge in a background thread if config enables it.
    Returns the Bridge, or None when disabled / the port is unavailable."""
    cfg = load_config()
    if not cfg.get("bridge_enabled", False):
        return None
    port = int(cfg.get("bridge_port", DEFAULT_PORT))
    bridge = Bridge(brain, state)
    brain.connect_devices(bridge.hub)
    up = []
    for host in hosts(cfg):
        try:
            server = ThreadingHTTPServer((host, port), _make_handler(bridge))
        except OSError as e:
            print(f"bridge unavailable on {host}:{port}:", e)
            continue
        threading.Thread(target=server.serve_forever, daemon=True).start()
        up.append(host)
        print(f"bridge listening on {host}:{port} (token is in config.json)")
        if host not in ("127.0.0.1", "localhost") and host != tailscale_address():
            print("  WARNING: others on this network can read and change what is sent.")
    return bridge if up else None
