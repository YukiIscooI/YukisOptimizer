"""Structured diagnostic pages and evidence-driven dashboard findings."""
import tkinter as tk
from tkinter import ttk

import optimizer_explorer as explorer
import optimizer_insights as insights
import optimizer_tools as tools
from deck_widgets import ACCENT, CYAN, FONT, MONO


class ExplorerPages:
    def explorers_page(self):
        specs = [
            ("Volumes", "Every local volume, one view", "Capacity and free space per exposed mount. Network/filesystem permissions may affect results.",
             [("mount", "Mount / drive", 220), ("filesystem", "Filesystem", 130), ("size", "Capacity", 130), ("free", "Free bytes", 130), ("used_percent", "Used %", 95), ("device", "Device", 220)], explorer.volume_inventory),
            ("Connections", "See your local sockets", "Local socket inventory only. Process ownership may be hidden. Windows view covers TCP; Linux covers TCP/UDP.",
             [("protocol", "Protocol", 90), ("state", "State", 120), ("local", "Local endpoint", 230), ("peer", "Peer endpoint", 230), ("process", "Process / PID", 260)], explorer.connection_inventory),
            ("Recent events", "Warnings with their evidence", "Up to 80 user-journal warnings/errors on Linux, or Application log events on Windows. Empty means no accessible matches, not a perfect system.",
             [("time", "Timestamp", 220), ("level", "Level", 100), ("source", "Source", 170), ("message", "Message", 520)], explorer.event_inventory),
        ]
        for title, heading, note, columns, loader in specs:
            page = self.pages[title]
            self.heading(page, heading, note)
            bar = self.toolbar(page)
            table = self.make_table(page, columns)
            self.action(bar, "Refresh inventory", lambda t=table, l=loader: self.task("Reading local inventory…", l, t.set_rows), accent=True, width=180)
            self.action(bar, "Inspect selected", lambda t=table: self.inspect(t), width=165)
            self.action(bar, "Export filtered", lambda t=table, n=title: self.export_table(t, n.lower().replace(" ", "-")), width=160)
            table.tree.bind("<Double-Button-1>", lambda event, t=table: self.inspect(t))
            setattr(self, title.lower().replace(" ", "_") + "_table", table)

    def findings_panel(self, page):
        header = ttk.Frame(page)
        header.pack(fill="x", padx=24, pady=(4, 8))
        ttk.Label(header, text="SIGNAL → NEXT ACTION", font=(MONO, 10, "bold"), foreground=CYAN).pack(side="left")
        self.button(header, "Scan bottlenecks", self.refresh_findings, width=180, accent=True).pack(side="right")
        self.findings_note = tk.StringVar(value="Run a scan for measured CPU, memory and disk observations.")
        ttk.Label(page, textvariable=self.findings_note, style="Muted.TLabel", wraplength=840).pack(anchor="w", padx=24, pady=(0, 8))
        self.findings_table = self.make_table(page, [("level", "Signal", 115), ("title", "Finding", 230), ("evidence", "Evidence", 330), ("action", "Next action", 185)])
        self.findings_table.tree.configure(height=4)
        self.findings_table.tree.bind("<Double-Button-1>", lambda event: self.open_finding())
        bar = self.toolbar(page)
        self.action(bar, "Open next action →", self.open_finding, width=190, accent=True)
        self.action(bar, "Export findings", lambda: self.export_table(self.findings_table, "measured-findings"), width=170)

    def refresh_findings(self):
        def work():
            snapshot = insights.take_snapshot()
            processes = tools.process_inventory()
            return snapshot, processes, explorer.measured_findings(snapshot, processes)
        def done(result):
            snapshot, processes, rows = result
            self.findings_table.set_rows(rows)
            self.processes_table.set_rows(processes)
            self.latest_snapshot = snapshot
            self.findings_note.set(f"{len(rows)} observations • captured {snapshot['time']} • double-click a finding to investigate")
            self.toast("Measured findings ready")
        self.task("Sampling CPU, memory, disk and processes…", work, done)

    def open_finding(self):
        rows = self.require_selection(self.findings_table)
        if rows:
            self.show_page(rows[0]["workspace"])
