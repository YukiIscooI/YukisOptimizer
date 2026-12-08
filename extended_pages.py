"""Additional control-deck pages: actionable tables, not decorative statistics."""
import tkinter as tk
from tkinter import ttk

import optimizer_extended as extended
import optimizer_tools as tools
from deck_widgets import FONT, MONO, ACCENT, CYAN, MUTED


class ExtendedPages:
    def diagnostics_page(self):
        page = self.pages["Sensor deck"]
        self.heading(page, "Machine signals", "Temperatures, CPU policy, swap and battery data straight from the OS. Availability depends on hardware and platform.")
        bar = self.toolbar(page)
        self.sensor_choice = tk.StringVar(value="Temperature sensors")
        ttk.Combobox(bar, textvariable=self.sensor_choice, values=list(extended.INSPECTORS),
                     state="readonly", width=29).pack(side="left", padx=(0, 12))
        self.action(bar, "Read signals", self.read_signals, accent=True, width=145)
        self.action(bar, "Export view", lambda: self.export_table(self.sensor_table, "machine-signals"), width=145)
        self.sensor_table = self.make_table(page, [("name", "Signal", 230), ("value", "Reading", 340), ("source", "Source / status", 220)])
        self.sensor_table.tree.bind("<Double-Button-1>", lambda e: self.inspect(self.sensor_table))

    def read_signals(self):
        name = self.sensor_choice.get()
        self.task("Reading " + name.lower() + "…", extended.INSPECTORS[name], self.sensor_table.set_rows)

    def process_trends_page(self):
        page = self.pages["Process trends"]
        self.heading(page, "Find what grows", "Capture two process inventories and compare resident memory. PID/name pairing is approximate; this is not a memory-leak diagnosis.")
        bar = self.toolbar(page)
        self.action(bar, "Set baseline", self.set_process_baseline, width=165, accent=True)
        self.action(bar, "Compare now", self.compare_processes, width=165)
        self.action(bar, "Export changes", lambda: self.export_table(self.trend_table, "process-memory-delta"), width=165)
        self.process_baseline = None
        self.trend_note = tk.StringVar(value="No baseline yet • no processes are terminated")
        ttk.Label(page, textvariable=self.trend_note, foreground=CYAN, font=(MONO, 10)).pack(anchor="w", padx=24, pady=(0, 16))
        self.trend_table = self.make_table(page, [("pid", "PID", 85), ("name", "Process", 280), ("rss", "Resident memory", 140), ("change", "Since baseline", 190)])
        self.trend_table.tree.bind("<Double-Button-1>", lambda e: self.inspect(self.trend_table))

    def set_process_baseline(self):
        def done(rows):
            self.process_baseline = rows
            self.trend_table.set_rows([{**row, "change": "Baseline"} for row in rows])
            self.trend_note.set(f"Baseline: {len(rows):,} processes • compare after your workload")
        self.task("Capturing process baseline…", tools.process_inventory, done)

    def compare_processes(self):
        if self.process_baseline is None:
            self.toast("Set a process baseline first")
            return
        def done(rows):
            self.trend_table.set_rows(extended.process_delta(self.process_baseline, rows))
            self.trend_note.set(f"Compared {len(rows):,} processes • exited processes excluded; PID reuse can affect pairing")
        self.task("Comparing resident memory…", tools.process_inventory, done)

    def apply_storage_view(self, event=None):
        if self.scan_result:
            self.storagetable.set_rows(extended.filter_storage(self.scan_result["files"], self.storage_view.get()))

    def show_folder_breakdown(self):
        if not self.scan_result:
            self.toast("Choose a folder first")
            return
        rows = extended.folder_breakdown(self.scan_result)
        lines = ["TOP-LEVEL FOLDER FOOTPRINT", "Within the current scan limit; no files changed.", ""]
        lines.extend(f"{self.human(row['size']):>12}  {row['count']:>7,} files  {row['name']}" for row in rows)
        self.detail("Folder footprint", "\n".join(lines))
