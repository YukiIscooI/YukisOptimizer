"""Read-only inspection and persistent preferences for YUKI'S OPTIMIZER."""
import csv
import ctypes
import hashlib
import io
import json
import os
from pathlib import Path
import platform
import shutil
import stat
import time

from yukis_optimizer import APP_DIR, human, powershell, run

DEFAULT_SETTINGS = {"opacity": 96, "animations": True, "live_metrics": True}


def normalize_settings(data):
    result = dict(DEFAULT_SETTINGS)
    if not isinstance(data, dict):
        return result
    try:
        result["opacity"] = max(85, min(100, int(data.get("opacity", 96))))
    except (ValueError, TypeError, OverflowError):
        pass
    for key in ("animations", "live_metrics"):
        if isinstance(data.get(key), bool):
            result[key] = data[key]
    return result


def load_settings():
    try:
        return normalize_settings(json.loads((APP_DIR / "settings.json").read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return dict(DEFAULT_SETTINGS)


def save_settings(data):
    APP_DIR.mkdir(parents=True, exist_ok=True)
    target = APP_DIR / "settings.json"
    temp = target.with_suffix(".tmp")
    temp.write_text(json.dumps(normalize_settings(data), indent=2), encoding="utf-8")
    temp.replace(target)


def memory_info():
    if platform.system() == "Linux":
        values = {}
        for line in Path("/proc/meminfo").read_text().splitlines():
            key, value = line.split(":", 1)
            values[key] = int(value.strip().split()[0]) * 1024
        return values["MemTotal"], values["MemAvailable"]
    if platform.system() == "Windows":
        class Status(ctypes.Structure):
            _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
                (name, ctypes.c_ulonglong) for name in ("total_phys", "avail_phys", "total_page",
                "avail_page", "total_virtual", "avail_virtual", "avail_extended")]
        status = Status()
        status.length = ctypes.sizeof(status)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return status.total_phys, status.avail_phys
    return 0, 0


def cpu_counters():
    if platform.system() == "Linux":
        values = [int(x) for x in Path("/proc/stat").read_text().splitlines()[0].split()[1:]]
        # Guest counters already belong to user/nice; do not count them twice.
        total = sum(values[:8])
        idle = values[3] + (values[4] if len(values) > 4 else 0)
        return total, idle
    if platform.system() == "Windows":
        idle, kernel, user = [ctypes.c_ulonglong() for _ in range(3)]
        if ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)):
            return kernel.value + user.value, idle.value
    return None


class MetricSampler:
    def __init__(self):
        self.previous = None

    def sample(self):
        counters = cpu_counters()
        usage = None
        if counters and self.previous:
            total = counters[0] - self.previous[0]
            idle = counters[1] - self.previous[1]
            if total > 0:
                usage = max(0, min(100, 100 * (total - idle) / total))
        self.previous = counters
        total_mem, free_mem = memory_info()
        disk = shutil.disk_usage(Path.home())
        return {"cpu_percent": usage, "memory_total": total_mem, "memory_available": free_mem,
                "disk_total": disk.total, "disk_free": disk.free}


def process_inventory():
    if platform.system() == "Windows":
        text = run(["tasklist.exe", "/FO", "CSV", "/NH"])
        rows = []
        for row in csv.reader(io.StringIO(text)):
            if len(row) >= 5 and row[1].isdigit():
                digits = "".join(c for c in row[4] if c.isdigit())
                rows.append({"pid": int(row[1]), "name": row[0], "rss": int(digits or 0) * 1024,
                             "state": row[2], "user": "current session inventory"})
        return sorted(rows, key=lambda x: x["rss"], reverse=True)
    rows = []
    import pwd
    for folder in Path("/proc").iterdir():
        if not folder.name.isdigit():
            continue
        try:
            info = {}
            for line in (folder / "status").read_text().splitlines():
                key, value = line.split(":", 1)
                info[key] = value.strip()
            uid = int(info.get("Uid", "0").split()[0])
            try:
                user = pwd.getpwuid(uid).pw_name
            except KeyError:
                user = str(uid)
            rows.append({"pid": int(folder.name), "name": info["Name"],
                         "rss": int(info.get("VmRSS", "0 kB").split()[0]) * 1024,
                         "state": info.get("State", "?"), "user": user})
        except (OSError, ValueError, KeyError):
            continue
    return sorted(rows, key=lambda x: x["rss"], reverse=True)


def startup_inventory():
    rows = []
    if platform.system() == "Windows":
        script = "@(Get-CimInstance Win32_StartupCommand | Select-Object Name,Command,Location,User) | ConvertTo-Json -Compress"
        data = json.loads(powershell(script).strip() or "[]")
        for item in ([data] if isinstance(data, dict) else data):
            rows.append({"name": item["Name"], "location": item["Location"], "command": item["Command"]})
    else:
        config = Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config")))
        locations = [config / "autostart"]
        locations += [Path(p) / "autostart" for p in os.environ.get("XDG_CONFIG_DIRS", "/etc/xdg").split(":") if p]
        for location in locations:
            if not location.is_dir():
                continue
            for entry in sorted(location.glob("*.desktop")):
                try:
                    values = {}
                    for line in entry.read_text(errors="replace").splitlines():
                        if "=" in line:
                            key, value = line.split("=", 1)
                            if key in ("Name", "Exec", "Hidden", "OnlyShowIn", "NotShowIn", "X-GNOME-Autostart-enabled"):
                                values[key] = value
                    rows.append({"name": values.get("Name", entry.stem), "location": str(entry),
                                 "command": values.get("Exec", "") + " | " + ", ".join(
                                     f"{k}={v}" for k, v in values.items() if k not in ("Name", "Exec"))})
                except OSError:
                    continue
    return rows


def service_inventory():
    if platform.system() == "Windows":
        data = json.loads(powershell("@(Get-Service | Select-Object Name,DisplayName,@{n='State';e={$_.Status.ToString()}}) | ConvertTo-Json -Compress").strip() or "[]")
        return [{"name": x["Name"], "state": x["State"], "description": x["DisplayName"]}
                for x in ([data] if isinstance(data, dict) else data)]
    if not shutil.which("systemctl"):
        return []
    text = run(["systemctl", "--user", "list-units", "--type=service", "--all", "--no-pager", "--plain", "--no-legend"])
    rows = []
    for line in text.splitlines():
        fields = line.strip().lstrip("● ").split(None, 4)
        if len(fields) >= 4:
            rows.append({"name": fields[0], "state": "/".join(fields[2:4]),
                         "description": fields[4] if len(fields) > 4 else ""})
    return rows


def network_report():
    # Local adapter/routing inspection only; no connections to external hosts.
    if platform.system() == "Windows":
        return run(["ipconfig.exe", "/all"]) + "\n\nROUTES\n" + run(["route.exe", "print"])
    if shutil.which("ip"):
        return "ADDRESSES\n" + run(["ip", "-brief", "address"]) + "\nROUTES\n" + run(["ip", "route", "show"])
    return "INTERFACE COUNTERS\n" + Path("/proc/net/dev").read_text()


def power_report():
    if platform.system() == "Windows":
        return run(["powercfg.exe", "/getactivescheme"]) + "\n" + run(["powercfg.exe", "/a"])
    lines = []
    for supply in sorted(Path("/sys/class/power_supply").glob("*")):
        for key in ("type", "status", "capacity", "energy_now", "energy_full", "power_now", "online"):
            try:
                lines.append(f"{supply.name} / {key}: {(supply / key).read_text().strip()}")
            except OSError:
                pass
    governors = set()
    for path in Path("/sys/devices/system/cpu").glob("cpu[0-9]*/cpufreq/scaling_governor"):
        try:
            governors.add(path.read_text().strip())
        except OSError:
            pass
    if governors:
        lines.append("CPU governors: " + ", ".join(sorted(governors)))
    return "\n".join(lines) or "No battery or CPU power-policy data exposed by this system."


def folder_scan(root, limit=25000):
    """Bounded, read-only analysis. Never traverse symlink folders or files."""
    root = Path(root).expanduser().resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Select a directory")
    rows, errors, inspected = [], 0, 0
    limited = False
    for base, dirs, files in os.walk(root, followlinks=False):
        inspected += 1
        if inspected > limit:
            limited = True
            break
        dirs[:] = sorted(d for d in dirs if not (Path(base) / d).is_symlink())
        for name in files:
            inspected += 1
            if inspected > limit:
                limited = True
                break
            path = Path(base) / name
            try:
                st = path.lstat()
                if not stat.S_ISREG(st.st_mode):
                    continue
                rows.append({"path": str(path), "size": st.st_size, "mtime_ns": st.st_mtime_ns,
                             "inode": st.st_ino, "device": st.st_dev})
            except OSError:
                errors += 1
        if limited:
            break
    rows.sort(key=lambda x: x["size"], reverse=True)
    return {"root": str(root), "files": rows, "bytes": sum(x["size"] for x in rows),
            "limited": limited, "errors": errors}


def file_sha256(path, max_bytes=512 * 1024 * 1024):
    path = Path(path)
    if path.is_symlink():
        raise ValueError("Select a regular file, not a symlink")
    before = path.stat()
    if not stat.S_ISREG(before.st_mode) or before.st_size > max_bytes:
        raise ValueError(f"File must be regular and at most {human(max_bytes)}")
    digest = hashlib.sha256()
    read_bytes = 0
    with path.open("rb") as handle:
        opened = os.fstat(handle.fileno())
        if (opened.st_dev, opened.st_ino) != (before.st_dev, before.st_ino):
            raise ValueError("File changed while opening")
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            read_bytes += len(chunk)
            if read_bytes > max_bytes:
                raise ValueError("File grew past the hash limit")
            digest.update(chunk)
        after = os.fstat(handle.fileno())
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise ValueError("File changed while hashing")
    return digest.hexdigest()


def duplicate_scan(items, budget=512 * 1024 * 1024):
    """Exact SHA-256 matches; limited total I/O; never deletes anything."""
    sizes = {}
    for item in items:
        if item["size"] > 0:
            sizes.setdefault(item["size"], []).append(item)
    groups, skipped, used = {}, 0, 0
    for size, candidates in sizes.items():
        if len(candidates) < 2:
            continue
        for item in candidates:
            if used + size > budget:
                skipped += 1
                continue
            used += size
            try:
                st = Path(item["path"]).stat()
                if (st.st_size, st.st_mtime_ns, st.st_ino, st.st_dev) != (
                        size, item["mtime_ns"], item["inode"], item["device"]):
                    raise ValueError("File changed since scan")
                key = (size, file_sha256(item["path"], max_bytes=budget - (used - size)))
                groups.setdefault(key, []).append(item["path"])
            except (OSError, ValueError):
                skipped += 1
    matches = [{"size": size, "sha256": digest, "paths": paths}
               for (size, digest), paths in groups.items() if len(paths) > 1]
    return {"groups": matches, "skipped": skipped, "bytes_hashed_budget": used}


def history_entries(limit=300):
    path = APP_DIR / "history.jsonl"
    if not path.exists():
        return []
    # Read at most the tail megabyte; incomplete leading line is discarded.
    with path.open("rb") as handle:
        handle.seek(0, 2)
        offset = max(0, handle.tell() - 1024 * 1024)
        handle.seek(offset)
        if offset:
            handle.readline()
        lines = handle.read().decode("utf-8", errors="replace").splitlines()
    entries = []
    for line in lines[-limit:]:
        try:
            item = json.loads(line)
            if isinstance(item, dict):
                entries.append(item)
        except ValueError:
            continue
    return entries


def export_rows(path, rows):
    """Write JSON or spreadsheet-friendly CSV, neutralizing formula prefixes."""
    path = Path(path)
    if path.suffix.lower() == ".csv":
        keys = list(dict.fromkeys(key for row in rows for key in row))
        with path.open("w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.DictWriter(handle, fieldnames=keys)
            writer.writeheader()
            for row in rows:
                cleaned = {}
                for key, value in row.items():
                    if isinstance(value, (list, dict)):
                        value = json.dumps(value, ensure_ascii=False)
                    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
                        value = "'" + value
                    cleaned[key] = value
                writer.writerow(cleaned)
    else:
        path.write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
