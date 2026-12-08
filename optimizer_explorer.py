"""Read-only explorers and measured findings. No remote probes or OS mutations."""
import datetime as dt
import json
import os
from pathlib import Path
import platform
import shutil

import optimizer_tools as tools
import yukis_optimizer as core


def json_rows(text):
    data = json.loads(text.strip() or "[]")
    if isinstance(data, dict):
        return [data]
    if not isinstance(data, list):
        raise ValueError("Expected an inventory array")
    return data


def decode_mount(value):
    for code, char in (("\\040", " "), ("\\011", "\t"), ("\\012", "\n"), ("\\134", "\\")):
        value = value.replace(code, char)
    return value


def parse_mounts(text):
    rows = []
    virtual = {"proc", "sysfs", "devpts", "cgroup", "cgroup2", "securityfs", "debugfs",
               "tracefs", "configfs", "pstore", "mqueue", "hugetlbfs", "fusectl", "autofs"}
    seen = set()
    for line in text.splitlines():
        fields = line.split()
        if len(fields) < 3 or fields[2] in virtual:
            continue
        mount = decode_mount(fields[1])
        if mount in seen:
            continue
        seen.add(mount)
        rows.append({"mount": mount, "device": decode_mount(fields[0]), "filesystem": fields[2]})
    return rows


def volume_inventory():
    if platform.system() == "Windows":
        data = json_rows(core.powershell("@(Get-CimInstance Win32_LogicalDisk -Filter 'DriveType=3' | Select-Object DeviceID,FileSystem,Size,FreeSpace,VolumeName) | ConvertTo-Json -Compress"))
        return [{"mount": x["DeviceID"], "device": x.get("VolumeName") or "Local disk", "filesystem": x.get("FileSystem") or "?",
                 "size": int(x.get("Size") or 0), "free": int(x.get("FreeSpace") or 0),
                 "used_percent": round(100 * (1 - int(x.get("FreeSpace") or 0) / int(x["Size"])), 1) if x.get("Size") else None}
                for x in data]
    result = []
    for row in parse_mounts(Path("/proc/mounts").read_text()):
        try:
            usage = shutil.disk_usage(row["mount"])
            result.append({**row, "size": usage.total, "free": usage.free,
                           "used_percent": round(100 * usage.used / usage.total, 1) if usage.total else None})
        except OSError:
            continue
    return result


def parse_ss(text):
    rows = []
    for line in text.splitlines():
        fields = line.split(maxsplit=6)
        if len(fields) < 6:
            continue
        rows.append({"protocol": fields[0], "state": fields[1], "local": fields[4],
                     "peer": fields[5], "process": fields[6] if len(fields) > 6 else "Not exposed"})
    return rows


def connection_inventory():
    if platform.system() == "Windows":
        script = "@(Get-NetTCPConnection | Select-Object State,LocalAddress,LocalPort,RemoteAddress,RemotePort,OwningProcess) | ConvertTo-Json -Compress"
        return [{"protocol": "TCP", "state": str(x.get("State", "?")),
                 "local": f"{x['LocalAddress']}:{x['LocalPort']}", "peer": f"{x['RemoteAddress']}:{x['RemotePort']}",
                 "process": str(x["OwningProcess"])} for x in json_rows(core.powershell(script))]
    if not shutil.which("ss"):
        raise RuntimeError("Install iproute2 to use the socket explorer (ss executable)")
    return parse_ss(core.run(["ss", "-H", "-t", "-u", "-a", "-n", "-p"], timeout=15))


def event_inventory():
    """Bounded recent warnings/errors; logs may contain private local information."""
    if platform.system() == "Windows":
        script = "@(Get-WinEvent -FilterHashtable @{LogName='Application';Level=2,3} -MaxEvents 80 -ErrorAction Stop | Select-Object @{n='Time';e={$_.TimeCreated.ToString('o')}},LevelDisplayName,ProviderName,Id,Message) | ConvertTo-Json -Compress"
        return [{"time": x["Time"], "level": x["LevelDisplayName"], "source": x["ProviderName"],
                 "message": str(x.get("Message", ""))[:3000]} for x in json_rows(core.powershell(script))]
    if not shutil.which("journalctl"):
        raise RuntimeError("This view requires journalctl")
    text = core.run(["journalctl", "--user", "--no-pager", "-n", "80", "-p", "warning", "-o", "json"], timeout=15)
    rows = []
    for line in text.splitlines():
        try:
            entry = json.loads(line)
            stamp = dt.datetime.fromtimestamp(int(entry["__REALTIME_TIMESTAMP"]) / 1e6, dt.timezone.utc).isoformat(timespec="seconds")
            rows.append({"time": stamp, "level": {"0": "Emergency", "1": "Alert", "2": "Critical", "3": "Error", "4": "Warning"}.get(str(entry.get("PRIORITY")), "Warning"),
                         "source": str(entry.get("SYSLOG_IDENTIFIER", entry.get("_COMM", "User journal"))),
                         "message": str(entry.get("MESSAGE", ""))[:3000]})
        except (ValueError, KeyError, TypeError, OverflowError, OSError):
            continue
    return rows


def measured_findings(snapshot, processes):
    """Threshold observations, not a health score or an automatic-removal plan."""
    rows = []
    def add(level, title, evidence, workspace, action):
        rows.append({"level": level, "title": title, "evidence": evidence, "workspace": workspace, "action": action})
    cpu = snapshot.get("cpu_percent")
    if cpu is not None and cpu >= 85:
        add("Investigate", "CPU busy in this sample", f"{cpu:.1f}% utilization in a brief sample", "Processes", "Inspect workloads")
    total, available = snapshot.get("memory_total", 0), snapshot.get("memory_available", 0)
    if total and (total - available) / total >= .85:
        add("Investigate", "Memory pressure", f"{core.human(available)} available of {core.human(total)}", "Process trends", "Compare memory growth")
    disk_total, free = snapshot.get("disk_total", 0), snapshot.get("disk_free", 0)
    if disk_total and free / disk_total < .15:
        add("Investigate", "Home volume low on space", f"{core.human(free)} free ({100 * free / disk_total:.1f}%)", "Storage lab", "Map large files")
    candidates = [x for x in processes if x.get("rss", 0) > 0]
    if candidates:
        largest = max(candidates, key=lambda x: x["rss"])
        add("Observation", "Largest resident-memory process", f"{largest['name']} / PID {largest['pid']} / {core.human(largest['rss'])}", "Processes", "Inspect process")
    if not any(x["level"] == "Investigate" for x in rows):
        add("Observation", "No threshold pressure in this sample", "Brief measurements do not rule out workload-specific problems.", "Benchmarks", "Measure a repeatable probe")
    return rows
