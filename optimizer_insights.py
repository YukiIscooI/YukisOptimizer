"""Bounded local diagnostics and honest before/after telemetry comparisons."""
from collections import defaultdict
import datetime as dt
import json
import os
from pathlib import Path
import platform
import shutil
import time

import optimizer_tools as tools
from yukis_optimizer import human, powershell, run


TOOL_CATALOG = [
    ("CPU telemetry", "Dashboard", "Read", "Delta-based CPU utilization and a two-minute history."),
    ("Memory telemetry", "Dashboard", "Read", "Physical memory used and available; no RAM-flushing gimmicks."),
    ("Disk telemetry", "Dashboard", "Read", "Free space on the volume containing your home folder."),
    ("System report", "Dashboard", "Read", "OS, architecture, Python version, CPU count and memory."),
    ("Temp-file preview", "Temp cleanup", "Read", "Bounded scan of untouched, current-user temporary files."),
    ("Selected temp deletion", "Temp cleanup", "Changes files", "Permanent deletion after confirmation and identity checks."),
    ("Cleanup age filter", "Temp cleanup", "Read", "Choose an untouched age between 7 and 365 days."),
    ("App inventory", "Applications", "Read", "Windows current-user Appx or Linux Flatpak/native packages."),
    ("Removal-plan preview", "Applications", "Read", "Review exact removal commands before acting."),
    ("Removal-plan export", "Applications", "Writes export", "Save a shell or PowerShell plan for dependency review."),
    ("Selected user-app uninstall", "Applications", "Changes apps", "Confirm selected current-user Appx/Flatpak removal."),
    ("Native-package review", "Applications", "Read", "Export apt, dnf or pacman commands; no automatic execution."),
    ("Process inspector", "Processes", "Read", "PID, name and resident-memory inventory."),
    ("Startup inspector", "Startup", "Read", "Windows startup commands or Linux XDG autostart entries."),
    ("Service inspector", "Services", "Read", "Windows services or Linux user systemd service states."),
    ("Largest-file analyzer", "Storage lab", "Read", "Size-sorted file inventory in a folder you choose."),
    ("Duplicate-content finder", "Storage lab", "Read", "SHA-256 duplicate candidates with bounded hashing I/O."),
    ("File checksum", "Storage lab", "Read", "SHA-256 of a selected regular file up to 512 MiB."),
    ("File-type breakdown", "Storage lab", "Read", "Aggregate storage usage by extension."),
    ("Network inspector", "Network", "Read", "Local addresses and routes; no external probe traffic."),
    ("Power inspector", "Power", "Read", "Active policy, supported sleep states or Linux battery/governors."),
    ("Health snapshot", "Health & snapshots", "Read", "Two CPU samples, memory and disk measurements."),
    ("Before/after comparison", "Health & snapshots", "Read", "Compare two session snapshots without promising speed gains."),
    ("Workload guidance", "Health & snapshots", "Read", "Explain measured resource pressure with practical next steps."),
    ("Hardware report", "Health & snapshots", "Read", "Local CPU and display-device information where exposed."),
    ("Storage-device report", "Health & snapshots", "Read", "Linux block-device inventory or Windows logical disks."),
    ("OS release report", "Health & snapshots", "Read", "Local release, kernel and runtime versions."),
    ("Action-history inspector", "History", "Read", "Bounded view of the local JSONL maintenance log."),
    ("Filtered JSON/CSV export", "Tool library", "Writes export", "Export loaded rows; CSV formula prefixes are neutralized."),
    ("Appearance preferences", "Settings", "Writes preferences", "Window opacity, reduced motion and live telemetry toggles."),
    ("Tool launcher", "Tool library", "Navigation", "Search available operations and jump to their workspace."),
]


def catalog_rows():
    return [{"name": name, "workspace": workspace, "effect": effect, "description": description}
            for name, workspace, effect, description in TOOL_CATALOG]


def take_snapshot():
    sampler = tools.MetricSampler()
    sampler.sample()
    time.sleep(0.35)
    result = sampler.sample()
    total, free = result["memory_total"], result["memory_available"]
    result.update({"schema": 1, "time": dt.datetime.now(dt.timezone.utc).isoformat(),
                   "os": platform.system(), "host": platform.node(),
                   "volume": str(Path.home().anchor),
                   "memory_used_percent": 100 * (total - free) / total if total else None})
    return result


def compare_snapshots(before, after):
    for key in ("host", "os", "volume", "memory_total", "disk_total"):
        if before.get(key) != after.get(key):
            raise ValueError("Compare snapshots from the same host and volume configuration.")
    lines = ["BEFORE / AFTER — observed values, not a controlled benchmark",
             f"Before: {before['time']}", f"After:  {after['time']}", ""]
    for key, label in (("cpu_percent", "CPU utilization"), ("memory_used_percent", "Memory used")):
        a, b = before.get(key), after.get(key)
        lines.append(f"{label}: {a:.1f}% → {b:.1f}% ({b - a:+.1f} percentage points)"
                     if a is not None and b is not None else f"{label}: no comparable samples")
    a, b = before["disk_free"], after["disk_free"]
    delta = b - a
    lines += [f"Disk free: {human(a)} → {human(b)}",
              f"Free-space change: {'+' if delta >= 0 else '-'}{human(abs(delta))}", "",
              "Workloads, background jobs and caching affect these numbers.",
              "Repeat the same workload under the same conditions to evaluate performance."]
    return "\n".join(lines)


def recommendations(snapshot):
    notes = []
    cpu = snapshot.get("cpu_percent")
    if cpu is not None and cpu >= 85:
        notes.append("CPU pressure: inspect Processes and repeat the measurement. A short sample may capture normal work.")
    memory = snapshot.get("memory_used_percent")
    if memory is not None and memory >= 85:
        notes.append("Memory pressure: save your work and close unused apps/tabs. Clearing RAM caches can slow future launches.")
    total, free = snapshot.get("disk_total", 0), snapshot.get("disk_free", 0)
    if total and free / total < 0.15:
        notes.append("Low free space: review Temp cleanup and Storage lab; back up important files before removal.")
    if not notes:
        notes.append("No threshold pressure in this brief snapshot. A slow application may need workload-specific profiling.")
    notes += ["Startup and service inventories are for inspection, not blanket-disable recommendations.",
              "Install OS/driver updates through your platform's supported tools.",
              "Maintenance recovers space; it does not guarantee more FPS, faster networking or lower input latency."]
    return "\n\n".join(notes)


def extension_summary(items):
    groups = defaultdict(lambda: {"count": 0, "size": 0})
    for item in items:
        extension = Path(item["path"]).suffix.casefold() or "(no extension)"
        groups[extension]["count"] += 1
        groups[extension]["size"] += item["size"]
    return sorted([{"extension": key, **value} for key, value in groups.items()],
                  key=lambda row: row["size"], reverse=True)


def hardware_report():
    if platform.system() == "Windows":
        return powershell("Get-CimInstance Win32_Processor | Format-List Name,NumberOfCores,NumberOfLogicalProcessors,MaxClockSpeed; Get-CimInstance Win32_VideoController | Format-List Name,DriverVersion,VideoModeDescription")
    lines = [f"Architecture: {platform.machine()}", f"Logical CPUs: {os.cpu_count()}"]
    cpu = Path("/proc/cpuinfo")
    if cpu.exists():
        names = sorted(set(line.split(":", 1)[1].strip() for line in cpu.read_text(errors="replace").splitlines()
                           if line.startswith(("model name", "Hardware"))))
        lines += ["CPU: " + name for name in names]
    if shutil.which("lspci"):
        devices = run(["lspci"], timeout=15)
        lines += [line for line in devices.splitlines() if any(k in line.lower() for k in ("vga", "3d controller", "display controller"))]
    return "\n".join(lines)


def storage_report():
    if platform.system() == "Windows":
        return powershell("Get-CimInstance Win32_LogicalDisk | Select-Object DeviceID,VolumeName,FileSystem,Size,FreeSpace | Format-Table -AutoSize | Out-String -Width 200")
    if shutil.which("lsblk"):
        return run(["lsblk", "-o", "NAME,TYPE,SIZE,FSTYPE,MOUNTPOINTS"], timeout=15)
    return "Home volume:\n" + json.dumps(dict(zip(("total", "used", "free"), shutil.disk_usage(Path.home()))), indent=2)


def release_report():
    lines = [f"OS: {platform.system()}", f"Release: {platform.release()}",
             f"Version: {platform.version()}", f"Runtime: Python {platform.python_version()}"]
    if platform.system() == "Linux" and Path("/etc/os-release").exists():
        lines += ["", Path("/etc/os-release").read_text(errors="replace")]
    return "\n".join(lines)


INSPECTORS = {"Hardware": hardware_report, "Storage devices": storage_report, "OS release": release_report}
