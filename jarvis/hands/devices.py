"""
Other computers JARVIS can control.

Each one runs connector.py, which dials OUT to this laptop's bridge and waits
for work, so no port is opened on the other computer:

    connector.py  -> POST /device/poll    (waits; gets a command or nothing)
    connector.py  -> POST /device/result  (sends the output back)

A connector signs in with "device_token", which is separate from the phone's
"bridge_token": it can only fetch work and return results, so a computer that
leaks it cannot be used to command this laptop.

Each connector also makes up a key of its own. The first one to use a name owns
it: data/devices.json keeps the key's fingerprint, and nobody else can take that
computer's work or answer for it. Delete the entry to free the name. When the file
can't be read, nobody is let in: an empty list would give every name away.
"""

import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time

from jarvis.paths import data

MAX_DEVICES = 20
ONLINE_SECONDS = 45         # no poll for this long = offline
POLL_WAIT = 20              # seconds one poll is held open


def clean_name(name):
    return re.sub(r"[^a-z0-9 _-]", "", str(name).lower()).strip()[:40]


def _known():
    """{name: fingerprint}, or None when the file is there but can't be read."""
    try:
        with open(data("devices.json"), encoding="utf-8") as f:
            known = json.load(f)
        return known if isinstance(known, dict) else None
    except FileNotFoundError:
        pass
    except (OSError, ValueError):
        return None
    try:                            # where the version before kept them
        with open(data("config.json"), encoding="utf-8") as f:
            known = json.load(f).get("devices", {})
        return known if isinstance(known, dict) else None
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, AttributeError):
        return None


class DeviceHub:
    def __init__(self):
        self._cond = threading.Condition()
        self._devices = {}      # name -> {"os", "seen", "jobs": [job]}
        self._running = {}      # job id -> job

    def owns(self, name, key):
        """Is this the computer the name belongs to? (yes/no, joined just now)"""
        if not isinstance(key, str) or len(key) < 20:
            return False, False
        mark = hashlib.sha256(key.encode("utf-8")).hexdigest()
        with self._cond:
            known = _known()
            if known is None:
                print("devices: data/devices.json can't be read, so nobody is let in")
                return False, False
            if name in known:
                return hmac.compare_digest(str(known[name]), mark), False
            if len(known) >= MAX_DEVICES:
                return False, False
            path = data("devices.json")
            try:
                with open(path + ".tmp", "w", encoding="utf-8") as f:
                    json.dump({**known, name: mark}, f, indent=2)
                os.replace(path + ".tmp", path)
            except OSError as e:
                print("devices:", e)
                return False, False
            return True, True

    def online(self):
        """{name: os} of the computers connected right now."""
        with self._cond:
            now = time.time()
            return {n: d["os"] for n, d in self._devices.items()
                    if now - d["seen"] < ONLINE_SECONDS}

    def poll(self, name, os_name, wait=POLL_WAIT):
        """Called by a connector. A job dict, or None when nothing came up."""
        end = time.time() + wait
        with self._cond:
            d = self._devices.setdefault(name, {"jobs": []})
            d["os"] = str(os_name)[:60]
            while True:
                d["seen"] = time.time()
                if d["jobs"]:
                    job = d["jobs"].pop(0)
                    self._running[job["id"]] = job
                    return {"id": job["id"], "command": job["command"],
                            "timeout": job["timeout"]}
                left = end - time.time()
                if left <= 0:
                    return None
                self._cond.wait(left)

    def result(self, name, job_id, code, output):
        with self._cond:
            job = self._running.get(job_id)
            if not job or job["device"] != name:
                return False
            del self._running[job_id]
            job["result"] = (int(code), str(output))
            self._cond.notify_all()
            return True

    def run(self, name, command, timeout=60):
        """Run a command on a connected computer. (exit code, output), or
        raises LookupError / TimeoutError with a message for the model."""
        name = clean_name(name)
        online = self.online()
        if name not in online:
            raise LookupError("Not connected: " + (name or "(no name)")
                              + ". Connected now: "
                              + (", ".join(f"{n} ({o})" for n, o in online.items())
                                 or "none") + ".")
        job = {"id": secrets.token_hex(16), "device": name,
               "command": command, "timeout": timeout}
        end = time.time() + timeout + 10
        with self._cond:
            self._devices[name]["jobs"].append(job)
            self._cond.notify_all()
            while "result" not in job:
                left = end - time.time()
                if left <= 0:
                    # never picked up: withdraw it, so it cannot run later
                    if job in self._devices[name]["jobs"]:
                        self._devices[name]["jobs"].remove(job)
                        raise TimeoutError(f"{name} did not pick the command "
                                           "up. It was not run.")
                    self._running.pop(job["id"], None)
                    raise TimeoutError(f"{name} did not answer in time. The "
                                       "command may still have run.")
                self._cond.wait(left)
        return job["result"]
