#!/usr/bin/env python3
"""YUKI'S OPTIMIZER: review-first desktop maintenance for Windows and Linux."""
import argparse
import ctypes
import datetime as dt
import getpass
import json
import os
from pathlib import Path
import platform
import shlex
import shutil
import subprocess
import tempfile
import time

APP_DIR = Path.home() / ".yukis-optimizer"
PROTECTED_WINDOWS = ("Microsoft.Windows", "Microsoft.SecHealth", "Microsoft.DesktopAppInstaller",
                     "Microsoft.Store", "Microsoft.VCLibs", "Microsoft.NET", "Microsoft.UI.Xaml",
                     "Microsoft.AAD", "Microsoft.Accounts", "Microsoft.LockApp", "Microsoft.CredDialog")
# Package inventories are discovered from the OS, never from arbitrary UI input.


def run(args, timeout=120):
    result = subprocess.run(args, capture_output=True, text=True, errors="replace", timeout=timeout)
    if result.returncode:
        raise RuntimeError((result.stderr or result.stdout or f"Exit {result.returncode}")[-6000:])
    return result.stdout


def powershell(script):
    return run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script])


def human(size):
    size = float(size)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if size < 1024 or unit == "TiB":
            return f"{size:.1f} {unit}"
        size /= 1024


def audit(event, details):
    APP_DIR.mkdir(parents=True, exist_ok=True)
    with (APP_DIR / "history.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps({"time": dt.datetime.now().isoformat(), "event": event, "details": details}) + "\n")


def system_report():
    home = Path.home()
    disk = shutil.disk_usage(home)
    lines = [f"OS: {platform.platform()}", f"Architecture: {platform.machine()}",
             f"User: {getpass.getuser()}", f"Logical CPUs: {os.cpu_count()}",
             f"Home disk: {human(disk.free)} free / {human(disk.total)} total",
             f"Python: {platform.python_version()}"]
    if platform.system() == "Linux":
        try:
            mem = {}
            for line in Path("/proc/meminfo").read_text().splitlines():
                key, value = line.split(":", 1)
                mem[key] = int(value.strip().split()[0]) * 1024
            lines += [f"Memory: {human(mem['MemAvailable'])} available / {human(mem['MemTotal'])} total",
                      f"Load averages: {os.getloadavg()}"]
        except (OSError, KeyError, ValueError):
            pass
    elif platform.system() == "Windows":
        class MemoryStatus(ctypes.Structure):
            _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
                (name, ctypes.c_ulonglong) for name in ("total_phys", "avail_phys", "total_page",
                "avail_page", "total_virtual", "avail_virtual", "avail_extended")]
        status = MemoryStatus()
        status.length = ctypes.sizeof(status)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            lines.append(f"Memory: {human(status.avail_phys)} available / {human(status.total_phys)} total")
    return "\n".join(lines)


def temp_root():
    return Path(tempfile.gettempdir()).resolve()


def cleanup_scan(days=7, limit=50000):
    """Only old regular files under OS temp, owned by this user on Linux."""
    root = temp_root()
    cutoff = time.time() - days * 86400
    results = []
    inspected = 0
    uid = os.getuid() if hasattr(os, "getuid") else None
    for base, dirs, files in os.walk(root, followlinks=False):
        dirs[:] = [d for d in dirs if not (Path(base) / d).is_symlink()]
        for name in files:
            inspected += 1
            if inspected > limit:
                return results, True
            path = Path(base) / name
            try:
                st = path.lstat()
                if path.is_symlink() or not path.is_file():
                    continue
                if uid is not None and st.st_uid != uid:
                    continue
                if max(st.st_mtime, st.st_ctime, st.st_atime) > cutoff:
                    continue
                if name.lower().endswith((".lock", ".sock", ".pid")):
                    continue
                results.append({"path": str(path), "size": st.st_size, "mtime_ns": st.st_mtime_ns,
                                "inode": st.st_ino, "device": st.st_dev})
            except OSError:
                continue
    return results, False


def clean_files(items):
    root = temp_root()
    freed = 0
    removed = []
    skipped = []
    for item in items:
        path = Path(item["path"])
        try:
            # Re-check containment, identity and symlinks immediately before deletion.
            resolved = path.resolve(strict=True)
            resolved.relative_to(root)
            if resolved != path or path.is_symlink() or not path.is_file():
                raise ValueError("Path changed")
            st = path.stat()
            if (st.st_size, st.st_mtime_ns, st.st_ino, st.st_dev) != (
                    item["size"], item["mtime_ns"], item["inode"], item["device"]):
                raise ValueError("File changed since preview")
            if hasattr(os, "getuid") and st.st_uid != os.getuid():
                raise ValueError("Ownership changed")
            path.unlink()
            freed += item["size"]
            removed.append(str(path))
        except (OSError, ValueError) as e:
            skipped.append(f"{path}: {e}")
    audit("cleanup", {"freed_bytes": freed, "removed": removed, "skipped": skipped})
    return f"Removed {len(removed)} files; freed {human(freed)}. Skipped {len(skipped)}.\n" + "\n".join(skipped[:30])


def packages():
    items = []
    if platform.system() == "Windows":
        script = "@(Get-AppxPackage | Where-Object { -not $_.IsFramework -and -not $_.NonRemovable } | Select-Object Name,PackageFullName) | ConvertTo-Json -Compress"
        data = json.loads(powershell(script).strip() or "[]")
        if isinstance(data, dict):
            data = [data]
        for item in data:
            name = item["Name"]
            if not name.startswith(PROTECTED_WINDOWS):
                items.append({"name": name, "id": item["PackageFullName"], "kind": "appx"})
    elif platform.system() == "Linux":
        if shutil.which("flatpak"):
            for line in run(["flatpak", "list", "--user", "--app", "--columns=application,name"]).splitlines():
                fields = line.split("\t", 1)
                if fields[0]:
                    items.append({"name": fields[-1], "id": fields[0], "kind": "flatpak"})
        if shutil.which("apt-mark"):
            kind, lines = "apt", run(["apt-mark", "showmanual"]).splitlines()
        elif shutil.which("dnf"):
            kind, lines = "dnf", run(["rpm", "-qa", "--qf", "%{NAME}\n"]).splitlines()
        elif shutil.which("pacman"):
            kind, lines = "pacman", run(["pacman", "-Qqe"]).splitlines()
        else:
            kind, lines = "", []
        for name in lines:
            if name.strip():
                items.append({"name": name, "id": name, "kind": kind})
    return sorted(items, key=lambda x: (x["kind"], x["name"].lower()))


def removal_command(item):
    ident, kind = item["id"], item["kind"]
    if kind == "appx":
        quoted = "'" + ident.replace("'", "''") + "'"
        return f"Remove-AppxPackage -Package {quoted} -ErrorAction Stop"
    if kind == "flatpak":
        return shlex.join(["flatpak", "uninstall", "--user", "--", ident])
    commands = {"apt": ["sudo", "apt-get", "remove", "--", ident],
                "dnf": ["sudo", "dnf", "remove", "--", ident],
                "pacman": ["sudo", "pacman", "-R", "--", ident]}
    return shlex.join(commands[kind])


def remove_user_apps(items):
    output = []
    for item in items:
        try:
            if item["kind"] == "appx":
                if item["name"].startswith(PROTECTED_WINDOWS):
                    raise ValueError("Protected component")
                result = powershell(removal_command(item))
            elif item["kind"] == "flatpak":
                result = run(["flatpak", "uninstall", "--user", "--noninteractive", "--", item["id"]])
            else:
                raise ValueError("System packages are terminal-review only")
            message = f"Removed {item['name']}\n{result}"
        except Exception as e:
            message = f"{item['name']}: {e}"
        output.append(message)
        audit("package_removal", {"package": item, "result": message})
    return "\n".join(output)


def launch_gui():
    from optimizer_ui import launch_gui as start_desktop
    start_desktop()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", action="store_true", help="Print diagnostics without opening the GUI")
    parser.add_argument("--scan", action="store_true", help="Preview temp cleanup as JSON; deletes nothing")
    parser.add_argument("--days", type=int, default=7)
    args = parser.parse_args()
    if args.report:
        print(system_report())
    elif args.scan:
        if not 7 <= args.days <= 365:
            parser.error("--days must be between 7 and 365")
        files, limited = cleanup_scan(args.days)
        print(json.dumps({"files": files, "limited": limited, "bytes": sum(x["size"] for x in files)}, indent=2))
    else:
        launch_gui()


if __name__ == "__main__":
    main()
