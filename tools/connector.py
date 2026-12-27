"""
JARVIS connector — lets JARVIS on your laptop control THIS computer.

Copy this one file to the other computer (Windows, Linux or Mac, Python 3.8+,
nothing to install) and run it:

    python connector.py

The first run asks for the laptop's address, the device token (both are in
JARVIS: Settings, or config.json) and a name. They are saved next to this file
in connector.json. Every command is shown in this window. Close the window or
press Ctrl+C to disconnect; it does not start by itself or run hidden.

This computer runs whatever arrives, so the connection must be one that nobody
else can change: https. On the laptop, `tailscale serve --bg 8765` gives it such an
address (https://laptop.your-net.ts.net).
"""

import getpass
import ipaddress
import json
import os
import platform
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

CONFIG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "connector.json")
OUTPUT_LIMIT = 20000


def private(url):
    """Can nobody on the way read or change what this address sends?"""
    u = urllib.parse.urlsplit(url)
    host = (u.hostname or "").lower()
    if u.scheme == "https":
        return bool(host)
    # Not http to a Tailscale address: with Tailscale off, the same numbers belong
    # to somebody else's network.
    try:
        return u.scheme == "http" and ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def save(cfg):
    with open(CONFIG, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)
    try:
        os.chmod(CONFIG, 0o600)
    except OSError:
        pass


def settings():
    try:
        with open(CONFIG, encoding="utf-8") as f:
            cfg = json.load(f)
        if not cfg.get("key"):              # made by an earlier version
            cfg["key"] = secrets.token_urlsafe(32)
            save(cfg)
        return cfg
    except (OSError, ValueError):
        pass
    url = input("JARVIS address (for example https://laptop.your-net.ts.net): ").strip()
    if "://" not in url:
        url = "https://" + url
    cfg = {"url": url.rstrip("/"),
           "token": getpass.getpass("Device token (typing is hidden): ").strip(),
           "name": input(f"Name for this computer [{platform.node()}]: ").strip()
           or platform.node(),
           "key": secrets.token_urlsafe(32)}    # proves that this name is this computer
    save(cfg)
    return cfg


def post(cfg, path, body, timeout):
    req = urllib.request.Request(
        cfg["url"] + path, data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json",
                 "X-Jarvis-Device": cfg["token"], "X-Jarvis-Key": cfg["key"]})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def run(command, timeout):
    if os.name == "nt":
        argv = ["powershell", "-NoProfile", "-NonInteractive", "-Command", command]
    else:
        argv = ["/bin/sh", "-c", command]
    try:
        p = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           stdin=subprocess.DEVNULL, timeout=timeout)
        out = p.stdout.decode("utf-8", "replace").strip()
        code = p.returncode
    except subprocess.TimeoutExpired:
        return 124, f"Timed out after {timeout} seconds."
    except OSError as e:
        return 127, f"Could not run it: {e}"
    if len(out) > OUTPUT_LIMIT:
        out = out[:OUTPUT_LIMIT] + f"\n[output cut, {len(out)} characters in total]"
    return code, out


def main():
    cfg = settings()
    if not private(cfg["url"]):
        sys.exit("Not connected: others on the network could change the commands sent to "
                 f"{cfg['url']}. Run 'tailscale serve --bg 8765' on the laptop, delete "
                 "connector.json, and enter the https address it shows.")
    me = {"name": cfg["name"], "os": f"{platform.system()} {platform.release()}"}
    print(f"Connecting to {cfg['url']} as '{cfg['name']}'. Ctrl+C to stop.")
    connected, wait = False, 2
    while True:
        try:
            job = post(cfg, "/device/poll", me, timeout=40).get("job")
            if not connected:
                print("Connected. Waiting for JARVIS.")
            connected, wait = True, 2
            if job:
                print(time.strftime("[%H:%M:%S] ") + job["command"])
                code, out = run(job["command"], int(job.get("timeout", 60)))
                print(f"           exit code {code}")
                post(cfg, "/device/result",
                     {"name": cfg["name"], "id": job["id"], "code": code,
                      "output": out}, timeout=20)
        except urllib.error.HTTPError as e:
            if e.code == 401:
                sys.exit("Wrong device token. Delete connector.json and run again.")
            if e.code == 403:
                sys.exit(f"The name '{cfg['name']}' belongs to another computer. Choose another "
                         "in connector.json, or remove it from data/devices.json on the laptop.")
            print("JARVIS answered with an error:", e.code)
            time.sleep(wait)
        except (OSError, ValueError) as e:
            if connected or wait == 2:
                print("Cannot reach JARVIS, trying again:", e)
            connected = False
            time.sleep(wait)
            wait = min(wait * 2, 30)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nDisconnected.")
