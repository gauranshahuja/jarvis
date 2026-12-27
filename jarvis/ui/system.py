"""What the PC is doing, for the panel on the desktop and the hologram's gauges.
Only counters and names of programs; it never leaves this computer."""

import os
import platform
import threading
import time

import psutil

_lock = threading.Lock()
_seen = {}          # name -> (when, value): how often each part is looked at


def _every(seconds, name, look):
    when, value = _seen.get(name, (0.0, None))
    if time.time() - when > seconds:
        try:
            value = look()
        except Exception:           # one missing counter must not empty the panel
            value = None
        _seen[name] = (time.time(), value)
    return value


def _registry(path, name):
    import winreg
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as key:
        return str(winreg.QueryValueEx(key, name)[0]).strip()


def _about():
    """What does not change while the PC runs."""
    def ask(path, name, otherwise=""):
        try:
            return _registry(path, name)
        except OSError:
            return otherwise
    nt = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion"
    build = ask(nt, "CurrentBuild", "0")
    windows = ask(nt, "ProductName", platform.system())
    if build.isdigit() and int(build) >= 22000:         # Windows 11 still says 10 here
        windows = windows.replace("Windows 10", "Windows 11")
    cards = []
    for i in range(6):
        card = ask(rf"SYSTEM\CurrentControlSet\Control\Class\{{4d36e968-e325-11ce-bfc1-08002be10318}}\{i:04}",
                   "DriverDesc")
        if card and card not in cards and "Basic" not in card:
            cards.append(card)
    cpu = ask(r"HARDWARE\DESCRIPTION\System\CentralProcessor\0", "ProcessorNameString", platform.processor())
    return {"host": platform.node(), "windows": f"{windows} {ask(nt, 'DisplayVersion')}".strip(),
            "build": build, "cpu": cpu.replace("(R)", "").replace("(TM)", "").replace(" CPU", ""),
            "gpu": [c.replace("(R)", "") for c in cards], "threads": psutil.cpu_count()}


_before = {}


def _cores():
    """Load of each core since the last look. psutil's own version starts anew on
    every thread, and here every question comes on a new one."""
    now = [(sum(t[:3]), t.idle) for t in psutil.cpu_times(percpu=True)]
    old, _before["cores"] = _before.get("cores"), now
    if not old:
        time.sleep(.15)
        return _cores()
    loads = []
    for (busy, idle), (busy0, idle0) in zip(now, old):
        total = busy - busy0 + idle - idle0
        loads.append(round(100 * (busy - busy0) / total, 1) if total > 0 else 0.0)
    return loads


def _network():
    now, count = time.time(), psutil.net_io_counters()
    old = _before.get("net")
    _before["net"] = (now, count.bytes_recv, count.bytes_sent)
    if not old or now <= old[0]:
        return {"down": 0, "up": 0}
    return {"down": max(0, round((count.bytes_recv - old[1]) / (now - old[0]))),
            "up": max(0, round((count.bytes_sent - old[2]) / (now - old[0])))}


def _disks():
    found = []
    for part in psutil.disk_partitions():
        if part.fstype and "fixed" in part.opts:
            use = psutil.disk_usage(part.mountpoint)
            found.append({"name": part.device.rstrip("\\"), "used": use.used, "total": use.total})
    return found[:4]


def _busiest():
    cores, found = psutil.cpu_count() or 1, {}
    for p in psutil.process_iter():
        try:
            if p.pid in (0, 4):
                continue
            name = os.path.splitext(p.name())[0]
            load, memory = found.get(name, (0, 0))
            found[name] = (load + p.cpu_percent() / cores, memory + p.memory_info().rss)
        except psutil.Error:
            pass
    top = sorted(found.items(), key=lambda x: (-round(x[1][0]), -x[1][1]))[:5]
    return [{"name": n, "cpu": round(c, 1), "memory": m} for n, (c, m) in top]


def gauges():
    """The three numbers in the corner of the hologram."""
    with _lock:
        cores = _every(1, "cores", _cores) or [0]
        battery = _every(5, "battery", psutil.sensors_battery)
        return {"cpu": sum(cores) / len(cores), "ram": psutil.virtual_memory().percent,
                "battery": battery.percent if battery else None}


def details():
    """Everything for the panel."""
    small = gauges()
    with _lock:
        ram = psutil.virtual_memory()
        battery = _seen["battery"][1]
        return {**small, "about": _every(1e9, "about", _about), "cores": _seen["cores"][1] or [],
                "uptime": round(time.time() - psutil.boot_time()),
                "memory": {"used": ram.total - ram.available, "total": ram.total},
                "disks": _every(30, "disks", _disks) or [],
                "network": _every(1, "network", _network) or {"down": 0, "up": 0},
                "plugged": battery.power_plugged if battery else None,
                "processes": _every(6, "processes", _busiest) or []}
