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
import queue
import shlex
import shutil
import subprocess
import tempfile
import threading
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
    import tkinter as tk
    from tkinter import ttk, messagebox, filedialog

    class App:
        def __init__(self, root):
            self.root = root
            self.files = []
            self.apps = []
            self.events = queue.Queue()
            self.busy = False
            root.title("YUKI'S OPTIMIZER — Windows / Linux")
            root.geometry("1050x730")
            style = ttk.Style()
            if "clam" in style.theme_names():
                style.theme_use("clam")
            ttk.Label(root, text="YUKI'S OPTIMIZER", font=("Segoe UI", 22, "bold")).pack(anchor="w", padx=18, pady=(12, 4))
            ttk.Label(root, text="Review first • no registry hacks • no automatic service disabling • audit log").pack(anchor="w", padx=18)
            tabs = ttk.Notebook(root)
            tabs.pack(fill="both", expand=True, padx=16, pady=12)
            overview, cleanup, software = [ttk.Frame(tabs) for _ in range(3)]
            for tab, title in zip((overview, cleanup, software), ("System", "Temp cleanup", "Debloat / packages")):
                tabs.add(tab, text=title)
            self.report = tk.Text(overview, wrap="word", height=18)
            self.report.pack(fill="both", expand=True, padx=10, pady=10)
            ttk.Button(overview, text="Refresh diagnostics", command=self.diagnostics).pack(anchor="w", padx=10, pady=8)
            ttk.Label(overview, text="Optimization is workload-dependent. This tool does not promise FPS or network speed gains.").pack(anchor="w", padx=10, pady=8)
            controls = ttk.Frame(cleanup)
            controls.pack(fill="x", padx=10, pady=8)
            ttk.Label(controls, text="Minimum untouched age (days, 7–365):").pack(side="left")
            self.days = tk.StringVar(value="7")
            ttk.Spinbox(controls, from_=7, to=365, width=6, textvariable=self.days).pack(side="left", padx=8)
            ttk.Button(controls, text="Scan / preview", command=self.scan).pack(side="left", padx=6)
            ttk.Button(controls, text="Delete selected files", command=self.clean).pack(side="left", padx=6)
            ttk.Label(cleanup, text="Only OS temporary files. Close apps first. Deleted files are not backed up. Ctrl/Shift selects multiple rows.").pack(anchor="w", padx=10)
            self.filetree = self.tree(cleanup, ("size", "path"), ("Size", "Path"))
            pkgbuttons = ttk.Frame(software)
            pkgbuttons.pack(fill="x", padx=10, pady=8)
            ttk.Button(pkgbuttons, text="Load installed packages", command=self.load_apps).pack(side="left", padx=4)
            ttk.Button(pkgbuttons, text="Preview removal", command=self.preview).pack(side="left", padx=4)
            ttk.Button(pkgbuttons, text="Export commands", command=self.export).pack(side="left", padx=4)
            ttk.Button(pkgbuttons, text="Remove selected user apps", command=self.remove).pack(side="left", padx=4)
            ttk.Label(software, text="Appx / user Flatpak: in-app removal. Native Linux packages: export, review dependencies in terminal.").pack(anchor="w", padx=10)
            ttk.Label(software, text="Installed does not mean bloat. Keep apps you need. User-app removal may discard app state.").pack(anchor="w", padx=10)
            self.apptree = self.tree(software, ("kind", "name", "id"), ("Type", "Name", "Package ID"))
            self.status = tk.StringVar(value="Ready — actions require an explicit selection.")
            ttk.Label(root, textvariable=self.status).pack(fill="x", padx=18, pady=(0, 10))
            self.root.after(100, self.poll)
            self.diagnostics()

        def tree(self, parent, cols, headings):
            frame = ttk.Frame(parent)
            frame.pack(fill="both", expand=True, padx=10, pady=10)
            tree = ttk.Treeview(frame, columns=cols, show="headings", selectmode="extended")
            for col, heading in zip(cols, headings):
                tree.heading(col, text=heading)
                tree.column(col, width=100 if col in ("size", "kind") else 350)
            y = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
            x = ttk.Scrollbar(frame, orient="horizontal", command=tree.xview)
            tree.configure(yscrollcommand=y.set, xscrollcommand=x.set)
            tree.grid(row=0, column=0, sticky="nsew")
            y.grid(row=0, column=1, sticky="ns")
            x.grid(row=1, column=0, sticky="ew")
            frame.rowconfigure(0, weight=1)
            frame.columnconfigure(0, weight=1)
            return tree

        def task(self, title, work, done):
            if self.busy:
                messagebox.showinfo("Working", "Wait for the current operation to finish.")
                return
            self.busy = True
            self.status.set(title)
            def worker():
                try:
                    self.events.put((done, work(), None))
                except Exception as e:
                    self.events.put((done, None, str(e)))
            threading.Thread(target=worker, daemon=True).start()

        def poll(self):
            try:
                while True:
                    done, result, error = self.events.get_nowait()
                    self.busy = False
                    self.status.set("Ready")
                    if error:
                        messagebox.showerror("Operation error", error)
                    else:
                        done(result)
            except queue.Empty:
                pass
            self.root.after(100, self.poll)

        def diagnostics(self):
            def done(text):
                self.report.delete("1.0", "end")
                self.report.insert("end", text)
            self.task("Reading system information…", system_report, done)

        def scan(self):
            try:
                days = int(self.days.get())
                if not 7 <= days <= 365:
                    raise ValueError()
            except ValueError:
                messagebox.showerror("Age", "Enter a whole number from 7 to 365.")
                return
            def done(result):
                self.files, limited = result
                self.filetree.delete(*self.filetree.get_children())
                for i, item in enumerate(self.files):
                    self.filetree.insert("", "end", iid=str(i), values=(human(item["size"]), item["path"]))
                self.status.set(f"{len(self.files)} candidates / {human(sum(x['size'] for x in self.files))}" + (" — scan limit reached" if limited else ""))
            self.task("Scanning temporary files…", lambda: cleanup_scan(days), done)

        def selected(self, tree, source):
            return [dict(source[int(i)]) for i in tree.selection()]

        def clean(self):
            if self.busy:
                return
            items = self.selected(self.filetree, self.files)
            if not items:
                messagebox.showinfo("Selection", "Select files to delete after scanning.")
                return
            if messagebox.askyesno("Confirm permanent deletion", f"Delete {len(items)} selected temporary files ({human(sum(x['size'] for x in items))})?\nClose running apps first. There is no undo."):
                def done(result):
                    self.files = []
                    self.filetree.delete(*self.filetree.get_children())
                    messagebox.showinfo("Cleanup result", result)
                self.task("Deleting selected files…", lambda: clean_files(items), done)

        def load_apps(self):
            def done(items):
                self.apps = items
                self.apptree.delete(*self.apptree.get_children())
                for i, item in enumerate(items):
                    self.apptree.insert("", "end", iid=str(i), values=(item["kind"], item["name"], item["id"]))
                self.status.set(f"Loaded {len(items)} packages. Nothing selected automatically.")
            self.task("Loading package inventory…", packages, done)

        def command_text(self, items):
            return "\n".join(removal_command(item) for item in items)

        def preview(self):
            items = self.selected(self.apptree, self.apps)
            if not items:
                messagebox.showinfo("Selection", "Select packages first.")
                return
            win = tk.Toplevel(self.root)
            win.title("Removal plan — no changes executed")
            text = tk.Text(win, width=100, height=24, wrap="word")
            text.pack(fill="both", expand=True)
            text.insert("end", "Review every package. Native package managers will show dependencies before confirmation.\n\n" + self.command_text(items))
            text.configure(state="disabled")

        def export(self):
            items = self.selected(self.apptree, self.apps)
            if not items:
                messagebox.showinfo("Selection", "Select packages first.")
                return
            windows = platform.system() == "Windows"
            filename = filedialog.asksaveasfilename(defaultextension=".ps1" if windows else ".sh", initialfile="review-removal-plan")
            if not filename:
                return
            header = "# Review each removal command before running.\n"
            if not windows:
                header = "#!/bin/sh\nset -e\n" + header
            try:
                Path(filename).write_text(header + self.command_text(items) + "\n", encoding="utf-8")
                audit("export_plan", {"path": filename, "packages": items})
                messagebox.showinfo("Exported", f"Saved to {filename}. Inspect it before running. No commands were executed.")
            except OSError as e:
                messagebox.showerror("Export error", str(e))

        def remove(self):
            if self.busy:
                return
            items = self.selected(self.apptree, self.apps)
            if not items:
                messagebox.showinfo("Selection", "Select user applications first.")
                return
            if any(x["kind"] not in ("appx", "flatpak") for x in items):
                messagebox.showinfo("Terminal review", "Use Export commands for native Linux packages, then review the package manager's dependency plan in a terminal.")
                return
            names = "\n".join(x["name"] for x in items)
            if messagebox.askyesno("Confirm app removal", f"Uninstall these applications for your user?\n\n{names}\n\nApp data may be removed. Reinstallation is not automatic."):
                def done(result):
                    messagebox.showinfo("Removal results", result)
                    self.load_apps()
                self.task("Removing selected user apps…", lambda: remove_user_apps(items), done)

    root = tk.Tk()
    App(root)
    root.mainloop()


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
