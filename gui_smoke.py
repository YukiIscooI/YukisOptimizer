"""Display-required smoke test using temporary preferences and synthetic metrics.

Run directly on a desktop, or with xvfb-run -a python gui_smoke.py in Linux CI.
No cleanup, uninstall, export or persistent-preference operations are invoked.
"""
import tempfile
import time
import tkinter as tk
from pathlib import Path
from unittest.mock import patch

import optimizer_ui as ui


def main():
    errors = []
    fixture = {"cpu_percent": 32, "memory_total": 8 * 1024**3,
               "memory_available": 4 * 1024**3, "disk_total": 256 * 1024**3,
               "disk_free": 128 * 1024**3}
    with tempfile.TemporaryDirectory() as folder, \
            patch.object(ui.tools, "APP_DIR", Path(folder)), \
            patch.object(ui.tools.MetricSampler, "sample", side_effect=lambda: dict(fixture)), \
            patch.object(ui.core, "system_report", return_value="OS: GUI fixture\nNo system changes"):
        root = tk.Tk()
        root.report_callback_exception = lambda *args: errors.append(str(args))
        app = ui.App(root)

        def pump(seconds=0.25):
            end = time.monotonic() + seconds
            while time.monotonic() < end:
                root.update()
                time.sleep(0.01)

        try:
            pump(0.5)
            for name in app.pages:
                app.show_page(name)
                pump()
                assert app.workspaces[name].winfo_ismapped(), f"Hidden workspace: {name}"
                assert app.pages[name].winfo_ismapped(), f"Hidden page: {name}"
                assert app.pages[name].winfo_width() > 100, f"Collapsed page: {name}"
                assert all(not workspace.winfo_ismapped()
                           for title, workspace in app.workspaces.items() if title != name)
                app.nav_buttons[name].set_hover(1)
                app.nav_buttons[name].focus(True)
                app.nav_buttons[name].ripple(15, 20)
                pump(0.07)
                app.nav_buttons[name].set_hover(0)
                app.nav_buttons[name].focus(False)
            app.show_page("Tool library")
            app.librarytable.query.set("snapshot")
            assert 0 < len(app.librarytable.filtered()) < len(app.librarytable.rows)
            app.librarytable.query.set("")
            app.librarytable.sort("name")
            app.librarytable.tree.selection_set("0")
            app.open_library_tool()
            assert app.current == "Dashboard"
            app.palette()
            pump()
            app.palette_window.destroy()
            app.show_page("Health & snapshots")
            app.capture_snapshot(True)
            pump(0.8)
            assert app.baseline is not None
            app.capture_snapshot(False)
            pump(0.8)
            assert "BEFORE / AFTER" in app.healthtext.get("1.0", "end")
            app.animations.set(False)
            app.change_toggles()
            app.show_page("Dashboard")
            app.display_metrics(dict(fixture))
            app.opacity.set(90)
            app.change_opacity(90)
            app.toast("GUI smoke test passed")
            pump()
            # Destroy an animating button: its timer must be cancelled cleanly.
            button = app.button(app.root, "Fixture", lambda: None)
            button.pack()
            pump(0.05)
            app.settings["animations"] = True
            button.ripple(10, 10)
            button.destroy()
            pump(0.1)
            assert not errors, errors
            assert not app.busy
            print(f"GUI SMOKE PASSED: {len(app.pages)} pages, ripple, launcher, filtering, sorting, snapshots, opacity and reduced motion")
        finally:
            app.closed = True
            for timer in list(app.timers):
                root.after_cancel(timer)
            if app.transition:
                root.after_cancel(app.transition)
            root.destroy()


if __name__ == "__main__":
    main()
