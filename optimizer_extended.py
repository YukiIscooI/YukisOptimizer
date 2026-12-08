"""Local system inspectors and storage views. No system settings are changed."""
import datetime as dt
import os
from pathlib import Path
import platform
import shutil
import time

import optimizer_tools as tools
import yukis_optimizer as core


def record(name, value, source="OS"):
    return {"name": str(name), "value": str(value), "source": str(source)}


def uptime_inventory():
    if platform.system() == "Linux":
        seconds = float(Path("/proc/uptime").read_text().split()[0])
        boot = dt.datetime.fromtimestamp(time.time() - seconds).astimezone().isoformat(timespec="seconds")
        return [record("Uptime", f"{seconds / 3600:.2f} hours", "/proc/uptime"), record("Boot time (estimated)", boot)]
    if platform.system() == "Windows":
        import ctypes
        seconds = ctypes.windll.kernel32.GetTickCount64() / 1000
        return [record("Uptime", f"{seconds / 3600:.2f} hours", "GetTickCount64")]
    return [record("Uptime", "Not exposed on this platform")]


def thermal_inventory():
    if platform.system() != "Linux":
        return [record("Temperature sensors", "Use your hardware vendor's telemetry tool; no invented temperature")]
    rows = []
    for sensor in sorted(Path("/sys/class/hwmon").glob("hwmon*")):
        try:
            device = (sensor / "name").read_text().strip()
            for entry in sorted(sensor.glob("temp*_input")):
                try:
                    value = float(entry.read_text()) / 1000
                    if not -50 <= value <= 200:
                        continue
                    label_file = entry.with_name(entry.name.replace("_input", "_label"))
                    label = label_file.read_text().strip() if label_file.exists() else entry.stem.replace("_input", "")
                    rows.append(record(f"{device} / {label}", f"{value:.1f} °C", entry))
                except (OSError, ValueError):
                    continue
        except OSError:
            continue
    return rows or [record("Sensors", "No readable hwmon temperature sensors")]


def path_inventory(value=None):
    """Audit PATH locations without reading environment secrets or executing binaries."""
    value = os.environ.get("PATH", "") if value is None else value
    rows, seen = [], set()
    for index, segment in enumerate(value.split(os.pathsep)):
        path = Path(segment).expanduser() if segment else Path.cwd()
        try:
            normalized = os.path.normcase(str(path.resolve()))
            state = "Directory" if path.is_dir() else "Missing / not a directory"
            if normalized in seen:
                state += " • duplicate"
            if not segment:
                state += " • current-directory entry"
            if path.is_dir() and os.access(path, os.W_OK):
                state += " • writable by current user"
            seen.add(normalized)
            rows.append(record(f"PATH {index + 1:02d}", str(path), state))
        except OSError as exc:
            rows.append(record(f"PATH {index + 1:02d}", segment, str(exc)))
    return rows


def runtime_inventory():
    import sys
    rows = [record("Platform", platform.platform()), record("Python", sys.version.splitlines()[0]),
            record("Executable", sys.executable), record("Logical CPUs", os.cpu_count()),
            record("Home", Path.home()), record("Architecture", platform.machine())]
    for key in ("XDG_SESSION_TYPE", "XDG_CURRENT_DESKTOP", "DESKTOP_SESSION", "WAYLAND_DISPLAY", "DISPLAY"):
        if os.environ.get(key):
            rows.append(record(key, os.environ[key], "Session metadata"))
    return rows


def cpu_policy_inventory():
    if platform.system() != "Linux":
        return [record("Power policy", core.run(["powercfg.exe", "/GETACTIVESCHEME"]).strip(), "powercfg")]
    rows = []
    for folder in sorted(Path("/sys/devices/system/cpu/cpufreq").glob("policy*")):
        for key in ("scaling_governor", "scaling_driver", "scaling_cur_freq", "scaling_min_freq", "scaling_max_freq", "energy_performance_preference"):
            try:
                value = (folder / key).read_text().strip()
                if key.endswith("freq"):
                    value = f"{int(value) / 1000:.0f} MHz"
                rows.append(record(f"{folder.name} / {key}", value, "sysfs"))
            except (OSError, ValueError):
                continue
    return rows or [record("CPU policy", "No readable cpufreq policies")]


def memory_inventory():
    if platform.system() == "Linux":
        values = {}
        for line in Path("/proc/meminfo").read_text().splitlines():
            key, value = line.split(":", 1)
            values[key] = value.strip()
        keys = ("MemTotal", "MemAvailable", "Cached", "Buffers", "SwapTotal", "SwapFree", "Dirty", "Writeback", "Slab", "SReclaimable", "HugePages_Total")
        rows = []
        for key in keys:
            value = values.get(key, "Not exposed")
            if value.endswith(" kB"):
                value = core.human(int(value.split()[0]) * 1024)
            rows.append(record(key, value, "/proc/meminfo"))
        return rows
    total, available = tools.memory_info()
    return [record("Physical memory", core.human(total)), record("Available memory", core.human(available)),
            record("Used memory", core.human(total - available))]


def toolchain_inventory():
    names = ("git", "gh", "python3", "python", "node", "npm", "cargo", "rustc", "gcc", "clang", "cmake", "docker", "podman", "flatpak", "pwsh")
    return [record(name, shutil.which(name) or "Not on PATH", "Executable lookup only") for name in names]


def graphics_inventory():
    if platform.system() == "Windows":
        text = core.powershell("Get-CimInstance Win32_VideoController | Format-List Name,DriverVersion,VideoModeDescription,Status")
        return [record("Display adapters", text.strip(), "CIM")]
    rows = []
    for device in sorted(Path("/sys/class/drm").glob("card*-*")):
        try:
            status = (device / "status").read_text().strip()
            modes = (device / "modes").read_text().strip().replace("\n", ", ")
            rows.append(record(device.name, status + (" / " + modes if modes else ""), "DRM sysfs"))
        except OSError:
            continue
    return rows or [record("Connectors", "No readable DRM connectors")]


def battery_inventory():
    if platform.system() == "Windows":
        return [record("Battery", core.powershell("Get-CimInstance Win32_Battery | Format-List Name,BatteryStatus,EstimatedChargeRemaining,EstimatedRunTime").strip() or "No battery exposed", "CIM")]
    rows = []
    for device in sorted(Path("/sys/class/power_supply").glob("*")):
        for key in ("type", "status", "capacity", "cycle_count", "energy_full", "energy_full_design", "power_now"):
            try:
                value = (device / key).read_text().strip()
                if key.startswith("energy_"):
                    value = f"{int(value) / 1000000:.2f} Wh"
                elif key == "power_now":
                    value = f"{int(value) / 1000000:.2f} W"
                elif key == "capacity":
                    value += "%"
                rows.append(record(f"{device.name} / {key}", value, "sysfs"))
            except (OSError, ValueError):
                continue
    return rows or [record("Power supplies", "No readable battery or power-supply data")]


INSPECTORS = {"Uptime & boot": uptime_inventory, "Temperature sensors": thermal_inventory,
              "Memory & swap": memory_inventory, "CPU governors / frequency": cpu_policy_inventory,
              "Display connectors": graphics_inventory, "Battery & power supplies": battery_inventory,
              "PATH audit": path_inventory, "Developer toolchains": toolchain_inventory,
              "Runtime & desktop": runtime_inventory}

STORAGE_VIEWS = ("All files", "Large files ≥100 MiB", "Empty files", "Modified ≥1 year ago", "Modified ≤7 days")


def filter_storage(items, view, now=None):
    if view not in STORAGE_VIEWS:
        raise ValueError("Unknown storage view")
    now = time.time() if now is None else now
    def matches(item):
        age = now - item.get("mtime_ns", int(now * 1e9)) / 1e9
        if view == "Large files ≥100 MiB":
            return item["size"] >= 100 * 1024**2
        if view == "Empty files":
            return item["size"] == 0
        if view == "Modified ≥1 year ago":
            # This view measures modification age, not access time.
            return age >= 365 * 86400
        if view == "Modified ≤7 days":
            return 0 <= age <= 7 * 86400
        return True
    return [item for item in items if matches(item)]


def folder_breakdown(scan):
    root = Path(scan["root"])
    groups = {}
    for item in scan["files"]:
        parts = Path(item["path"]).relative_to(root).parts
        name = parts[0] if len(parts) > 1 else "(root files)"
        row = groups.setdefault(name, {"name": name, "count": 0, "size": 0})
        row["count"] += 1
        row["size"] += item["size"]
    return sorted(groups.values(), key=lambda row: row["size"], reverse=True)


def process_delta(before, after):
    """Pair by PID and name; PID reuse with the same name remains a limitation."""
    old = {(row["pid"], row["name"]): row for row in before}
    rows = []
    for row in after:
        prior = old.get((row["pid"], row["name"]))
        delta = row["rss"] - prior["rss"] if prior else None
        rows.append({**row, "baseline_rss": prior["rss"] if prior else None,
                     "delta_bytes": delta, "change": "New / unpaired" if delta is None else
                     ("+" if delta >= 0 else "−") + core.human(abs(delta))})
    return sorted(rows, key=lambda row: abs(row["delta_bytes"] or 0), reverse=True)
