# YUKI'S OPTIMIZER — Glass Edition 2.1

## GitHub publishing

See [PUBLISHING.md](PUBLISHING.md) for uploading under your GitHub account, configuring your commit identity, and downloading Windows/Linux builds from GitHub Actions.

A standard-library Python desktop maintenance tool for Windows and Linux. Review-first, with no background service or automatic system changes.

## Dark animated interface

- Rounded dark cards, purple/cyan accents, eased hover states and clipped click ripples.
- Animated page transitions and live CPU/memory telemetry cards with a two-minute CPU graph.
- Adjustable **85–100% whole-window opacity**. This depends on the desktop compositor; it is not native acrylic, blur or per-panel transparency.
- Reduced-motion toggle, keyboard-focus outlines, Enter/Space activation and Ctrl+K searchable tool launcher.
- Scrollable sidebar, searchable/sortable multi-select inventories, JSON/CSV export and notification toasts.
- **31 documented capabilities across 13 workspaces**, listed in Tool library. This includes diagnostics, UI controls and exports—not 31 performance tweaks or an invented 1,000-feature count. Platform-specific inspectors require the corresponding OS tools.

## Features

- CPU, memory and disk diagnostics, live graphs and detailed system reports.
- Read-only process, startup, service, network and power-policy inventories.
- Folder analysis, largest files, file-type breakdown, bounded SHA-256 duplicate analysis and individual file checksums.
- Session-only before/after resource snapshots, observed deltas, resource-pressure guidance and optional JSON snapshot export.
- Hardware, storage-device and OS release inspectors. Reports may include local device names or host metadata.
- Preview old, untouched temporary files; permanently delete only selected files.
- Revalidate file identity and containment before deletion. Skip symlinks and Linux files owned by other users.
- List removable Windows Appx applications for the current user, filtering frameworks and a conservative protected-prefix list.
- List user-installed Flatpak apps and uninstall selected apps.
- Inventory native Linux packages via apt, dnf/rpm or pacman; export removal commands for manual dependency review rather than removing system packages in the UI.
- Local JSONL action history at `~/.yukis-optimizer/history.jsonl`.
- Background workers keep the UI responsive during scans and package actions.

This is maintenance software, not a guaranteed performance boost. It does not disable security, update services, drivers, or edit undocumented registry settings. Package names are an inventory, not a recommendation to remove them. Protected Appx filtering is conservative, not an exhaustive guarantee: review every selection.

## Run

Requires Python 3.9+ and Tkinter. No pip dependencies are needed to run the source.

Windows (Python from python.org, with Tcl/Tk enabled):

```powershell
py -3 yukis_optimizer.py
```

Linux:

```sh
# Debian / Ubuntu, if Tkinter is missing:
sudo apt install python3-tk
# Fedora: sudo dnf install python3-tkinter
# Arch: sudo pacman -S tk
python3 yukis_optimizer.py
```

Run as your regular user, not Administrator/root. System package removal belongs in a terminal where the package manager can display its dependency plan and request sudo. Flatpak inventory/removal covers the user installation only.

Headless previews:

```sh
python3 yukis_optimizer.py --report
python3 yukis_optimizer.py --scan --days 14
python3 -m unittest -v
```

## Build a Windows EXE

Build **on Windows**; PyInstaller is not a cross-compiler.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install pyinstaller
.\.venv\Scripts\python.exe -m PyInstaller --clean --onefile --windowed --name YukisOptimizer yukis_optimizer.py
```

Output: `dist\YukisOptimizer.exe`. Unsigned self-built executables may prompt Windows SmartScreen. There is no code-signing certificate included.

## Build a Linux executable

Build on the Linux distribution/architecture you intend to support, preferably the oldest compatible distribution:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install pyinstaller
.venv/bin/python -m PyInstaller --clean --onefile --windowed --name YukisOptimizer yukis_optimizer.py
./dist/YukisOptimizer
```

A graphical desktop is required for the GUI; `--report` and `--scan` work without one.

## Workflow and limitations

1. Review diagnostics. High CPU/memory usage needs workload-specific investigation; cleaning files mainly recovers disk space.
2. Close apps, scan temp files, and select files you recognize as expendable. Age defaults to seven days; files recently read, changed, or modified are excluded. A scan visits at most 50,000 file entries.
3. Deletion is permanent, not a recycle-bin move. Back up needed data yourself. No rollback is promised.
4. Load packages and preview removal commands. Current-user Appx and Flatpak removal is available in-app after confirmation. Uninstalling may lose app state; reinstall manually if needed.
5. For native Linux packages, export commands, inspect each line, and review dependency effects in the terminal. There are no force flags, automatic yes flags, purge flags, or bulk autoremove.

Cleanup performs revalidation but is not designed to resist an actively malicious process racing path changes. Do not run it elevated or in an adversarial shared-temp environment. Audit logs contain file paths and package names; treat them as local private data.

Not implemented: registry cleanup, service tweaking, startup disabling, browser-profile cleanup, driver removal, arbitrary directory deletion, process injection, RAM 'boosting', or universal OS debloating. There is no universal list of expendable OS components.

## Validation status

On the local Linux desktop, **46 unit tests passed**, and a GUI smoke test exercised all 13 pages, ripple/hover effects, launcher, table filtering/sorting, session snapshots, opacity API calls and reduced motion. Unit tests also cover cleanup rules, path/identity checks, settings, bounded hashing, duplicate grouping, CSV formula neutralization, animation geometry and snapshot comparison.

Run the checks yourself:

```sh
python3 -m unittest -v
python3 gui_smoke.py  # requires a display; uses fixture telemetry and temporary preferences
# On a headless Linux host with Xvfb installed:
xvfb-run -a python3 gui_smoke.py
```

GitHub Actions is configured for unit tests, GUI smoke tests and PyInstaller builds on Linux and Windows. Configuring a workflow is not evidence that its remote runs passed. Windows behavior, real Appx removal, packaged executables, compositor transparency and subjective visual quality still need platform testing. The smoke test performs no real cleanup or app removal. Inspect real removal plans before use.
