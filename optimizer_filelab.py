"""Bounded, read-only file inspection. Archives are listed, never extracted."""
import hashlib
import os
from pathlib import Path, PurePosixPath
import stat
import zipfile

MAX_FILE_BYTES = 512 * 1024**2
MAX_ARCHIVE_BYTES = 128 * 1024**2
MAX_ARCHIVE_ENTRIES = 5000


def _open_regular(path, limit):
    path = Path(path).expanduser()
    before = path.lstat()
    if not stat.S_ISREG(before.st_mode):
        raise ValueError("Choose a regular file, not a directory or symbolic link")
    if before.st_size > limit:
        raise ValueError(f"File exceeds this tool's {limit // 1024**2} MiB limit")
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags)
    try:
        opened = os.fstat(fd)
        if not stat.S_ISREG(opened.st_mode) or (opened.st_dev, opened.st_ino) != (before.st_dev, before.st_ino):
            raise ValueError("File changed before inspection; select it again")
        return path, os.fdopen(fd, "rb"), opened
    except BaseException:
        os.close(fd)
        raise


def fingerprint_file(path, limit=MAX_FILE_BYTES):
    path, handle, before = _open_regular(path, limit)
    hashes = {name: hashlib.new(name) for name in ("sha256", "sha512", "blake2b")}
    count = 0
    with handle:
        while True:
            block = handle.read(min(1024**2, limit - count + 1))
            if not block:
                break
            count += len(block)
            if count > limit:
                raise ValueError("File grew beyond the inspection limit")
            for digest in hashes.values():
                digest.update(block)
        after = os.fstat(handle.fileno())
    if (before.st_size, before.st_mtime_ns, before.st_ctime_ns) != (after.st_size, after.st_mtime_ns, after.st_ctime_ns) or count != before.st_size:
        raise ValueError("File changed while hashing; retry when it is idle")
    return {"path": str(path.absolute()), "size": count, "mtime_ns": before.st_mtime_ns,
            **{name: digest.hexdigest() for name, digest in hashes.items()}}


def compare_fingerprints(left, right):
    return {"left": left["path"], "right": right["path"],
            "same_content": left["size"] == right["size"] and left["sha256"] == right["sha256"],
            "note": "Compares captured SHA-256 fingerprints; files may change after capture."}


def inspect_zip(path):
    path, handle, _ = _open_regular(path, MAX_ARCHIVE_BYTES)
    with handle, zipfile.ZipFile(handle) as archive:
        entries = archive.infolist()
        if len(entries) > MAX_ARCHIVE_ENTRIES:
            raise ValueError(f"Archive has more than {MAX_ARCHIVE_ENTRIES:,} entries")
        rows = []
        for entry in entries:
            normalized = entry.filename.replace("\\", "/")
            parts = PurePosixPath(normalized).parts
            warnings = []
            if normalized.startswith("/") or ".." in parts or (parts and ":" in parts[0]):
                warnings.append("Outside-root path")
            if stat.S_ISLNK(entry.external_attr >> 16):
                warnings.append("Symbolic link")
            if entry.flag_bits & 1:
                warnings.append("Encrypted")
            ratio = entry.file_size / max(1, entry.compress_size)
            if entry.file_size >= 1024**2 and ratio > 100:
                warnings.append("High expansion ratio")
            rows.append({"name": entry.filename, "size": entry.file_size,
                         "compressed": entry.compress_size, "ratio": round(ratio, 1),
                         "status": " / ".join(warnings) or "No listed warning"})
    return {"path": str(path.absolute()), "entries": rows,
            "expanded_bytes": sum(row["size"] for row in rows),
            "compressed_bytes": sum(row["compressed"] for row in rows),
            "note": "Metadata inspection only. No extraction, decompression, CRC or malware check performed."}
