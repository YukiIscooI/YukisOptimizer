"""Bounded benchmarks, repeatable read-only workflows and folder manifests."""
import datetime as dt
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import shutil
import tempfile
import time

import optimizer_insights as insights
import optimizer_tools as tools
import yukis_optimizer as core


def stamp():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def cpu_benchmark(seconds=1.0, block_size=1024 * 1024):
    """Single-worker SHA-256 throughput, not an FPS or whole-system score."""
    seconds = float(seconds)
    if not math.isfinite(seconds) or not 0.05 <= seconds <= 3:
        raise ValueError("Benchmark duration must be 0.05–3 seconds")
    if not isinstance(block_size, int) or not 1024 <= block_size <= 4 * 1024 * 1024:
        raise ValueError("Block size must be 1 KiB–4 MiB")
    block = b"Y" * block_size
    samples = []
    started = time.perf_counter()
    count = 0
    interval_start, interval_count = started, 0
    while time.perf_counter() - started < seconds:
        hashlib.sha256(block).digest()
        count += 1
        now = time.perf_counter()
        if now - interval_start >= 0.1:
            samples.append((count - interval_count) * block_size / (now - interval_start) / 1024**2)
            interval_start, interval_count = now, count
    elapsed = time.perf_counter() - started
    return {"kind": "SHA-256 / single worker", "time": stamp(), "elapsed": elapsed,
            "mib_per_second": count * block_size / elapsed / 1024**2, "samples": samples,
            "bytes": count * block_size, "host": platform.node(),
            "note": "Python/OpenSSL throughput; affected by load, crypto acceleration and runtime. Not a gaming score."}


def disk_benchmark(directory, mebibytes=16):
    """Write/fsync/read our own temporary file. Never modify existing files."""
    if not isinstance(mebibytes, int) or not 1 <= mebibytes <= 64:
        raise ValueError("Disk probe size must be 1–64 MiB")
    root = Path(directory).expanduser().resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Choose a directory")
    if shutil.disk_usage(root).free < (mebibytes + 32) * 1024**2:
        raise ValueError("Probe requires 32 MiB spare space beyond its test file")
    block = os.urandom(1024 * 1024)
    with tempfile.TemporaryFile(dir=root, prefix="yuki-probe-") as handle:
        started = time.perf_counter()
        for _ in range(mebibytes):
            handle.write(block)
        handle.flush()
        os.fsync(handle.fileno())
        write_seconds = time.perf_counter() - started
        handle.seek(0)
        started = time.perf_counter()
        read_bytes = 0
        for _ in range(mebibytes):
            read_bytes += len(handle.read(1024 * 1024))
        read_seconds = time.perf_counter() - started
        if read_bytes != mebibytes * 1024**2:
            raise OSError("Incomplete probe read")
    return {"kind": "Temporary-file I/O", "time": stamp(), "directory": str(root),
            "size_mib": mebibytes, "write_mib_s": mebibytes / max(write_seconds, 1e-9),
            "read_mib_s": mebibytes / max(read_seconds, 1e-9), "host": platform.node(),
            "note": "Write includes fsync; reads may be served by OS cache. This is not sustained device throughput."}


WORKFLOWS = {
    "Performance triage": {"description": "Resource snapshot → largest processes → hardware details.",
                           "steps": ("Resource snapshot", "Processes", "Hardware")},
    "Startup review": {"description": "Launch entries → user services → resource snapshot.",
                       "steps": ("Startup", "Services", "Resource snapshot")},
    "Space audit": {"description": "Storage devices → 14-day temp preview → resource snapshot. Nothing deleted.",
                    "steps": ("Storage devices", "Temp preview", "Resource snapshot")},
    "System dossier": {"description": "OS release → hardware → network → power → resources.",
                       "steps": ("OS release", "Hardware", "Network", "Power", "Resource snapshot")},
}


def temp_preview():
    files, limited = core.cleanup_scan(days=14)
    return {"candidates": len(files), "bytes": sum(x["size"] for x in files),
            "limited": limited, "files": files}


def workflow_loaders():
    return {"Resource snapshot": insights.take_snapshot, "Processes": tools.process_inventory,
            "Hardware": insights.hardware_report, "Startup": tools.startup_inventory,
            "Services": tools.service_inventory, "Storage devices": insights.storage_report,
            "Temp preview": temp_preview, "OS release": insights.release_report,
            "Network": tools.network_report, "Power": tools.power_report}


def run_workflow(name, progress=None):
    if name not in WORKFLOWS:
        raise ValueError("Unknown workflow")
    result = {"schema": 1, "workflow": name, "time": stamp(), "steps": []}
    loaders = workflow_loaders()
    for index, step in enumerate(WORKFLOWS[name]["steps"]):
        if progress:
            progress(index, step, "Running")
        started = time.perf_counter()
        try:
            data = loaders[step]()
            entry = {"name": step, "status": "Done", "result": data}
        except Exception as exc:
            entry = {"name": step, "status": "Error", "error": str(exc)}
        entry["seconds"] = round(time.perf_counter() - started, 3)
        result["steps"].append(entry)
        if progress:
            progress(index, step, entry["status"])
    return result


def capability_inventory():
    specs = [("Python", "Built in", "Core application"), ("Tk", "Built in", "Desktop rendering")]
    if platform.system() == "Windows":
        specs += [("powershell.exe", "PATH", "Appx, system inspectors"), ("tasklist.exe", "PATH", "Process inventory"),
                  ("ipconfig.exe", "PATH", "Network report"), ("powercfg.exe", "PATH", "Power report")]
    else:
        specs += [("flatpak", "PATH", "User Flatpak applications"), ("systemctl", "PATH", "User service inventory"),
                  ("ip", "PATH", "Network report"), ("lsblk", "PATH", "Storage-device report"),
                  ("lspci", "PATH", "Display hardware"), ("rpm", "PATH", "RPM inventory"),
                  ("dpkg-query", "PATH", "Debian inventory"), ("pacman", "PATH", "Arch inventory")]
    rows = []
    for name, source, use in specs:
        path = "Runtime" if source == "Built in" else shutil.which(name)
        rows.append({"name": name, "status": "Available" if path else "Missing", "use": use, "path": path or "—"})
    return rows


def make_manifest(scan):
    root = Path(scan["root"])
    files = []
    for item in scan["files"]:
        files.append({"path": Path(item["path"]).relative_to(root).as_posix(),
                      "size": item["size"], "mtime_ns": item["mtime_ns"]})
    return {"schema": "yuki-folder-1", "root": str(root), "time": stamp(),
            "limited": bool(scan["limited"]), "errors": int(scan["errors"]), "files": files}


def validate_manifest(data):
    if not isinstance(data, dict) or data.get("schema") != "yuki-folder-1":
        raise ValueError("Choose a Yuki folder manifest")
    if not isinstance(data.get("root"), str) or not isinstance(data.get("files"), list) or len(data["files"]) > 25000:
        raise ValueError("Invalid manifest structure or entry count")
    seen = set()
    for item in data["files"]:
        if not isinstance(item, dict):
            raise ValueError("Invalid manifest entry")
        path = item.get("path")
        if not isinstance(path, str) or not path or path in seen or "\\" in path:
            raise ValueError("Invalid or duplicate relative path")
        if path.startswith("/") or ".." in path.split("/") or ":" in path.split("/")[0]:
            raise ValueError("Manifest paths must stay relative")
        for key in ("size", "mtime_ns"):
            if type(item.get(key)) is not int or item[key] < 0:
                raise ValueError("Invalid manifest metadata")
        seen.add(path)
    return data


def load_manifest(path):
    path = Path(path)
    if path.stat().st_size > 16 * 1024**2:
        raise ValueError("Manifest exceeds 16 MiB")
    return validate_manifest(json.loads(path.read_text(encoding="utf-8")))


def compare_manifests(before, after):
    validate_manifest(before)
    validate_manifest(after)
    if before["root"] != after["root"]:
        raise ValueError("Compare manifests for the same folder")
    old = {x["path"]: x for x in before["files"]}
    new = {x["path"]: x for x in after["files"]}
    rows = []
    for path in sorted(old.keys() | new.keys()):
        a, b = old.get(path), new.get(path)
        status = "Added" if a is None else "Removed" if b is None else "Changed" if a != b else None
        if status:
            rows.append({"status": status, "path": path, "before_size": a["size"] if a else 0,
                         "after_size": b["size"] if b else 0,
                         "delta": (b["size"] if b else 0) - (a["size"] if a else 0)})
    return {"rows": rows, "partial": bool(before.get("limited") or after.get("limited") or
            before.get("errors") or after.get("errors")),
            "note": "Metadata comparison, not content verification. Limited/error scans are partial; missing entries may not be deleted files."}
