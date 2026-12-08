"""Ember control deck: animated, local-first maintenance interface."""
import json
import math
import os
from pathlib import Path
import platform
import queue
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import yukis_optimizer as core
import optimizer_tools as tools
import optimizer_insights as insights
from ui_effects import ease_out, mix, ripple_segments, rounded_points
from deck_widgets import (BG, PANEL, CARD, LINE, TEXT, MUTED, ACCENT, CYAN, DANGER,
                          FONT, MONO, ReactorBanner, LaunchTile, StorageMap)
from deck_pages import DeckPages
from extended_pages import ExtendedPages
from explorer_pages import ExplorerPages
from scroll_workspace import ScrollWorkspace
from filelab_pages import FileLabPages
import optimizer_extended as extended
import optimizer_lab as lab



class RippleButton(tk.Canvas):
    """Canvas button with clipped ripple, eased hover, and keyboard activation."""
    def __init__(self, parent, text, command, app, width=170, accent=False, danger=False):
        super().__init__(parent, width=width, height=42, bg=PANEL, highlightthickness=0,
                         bd=0, cursor="hand2", takefocus=1)
        self.text, self.command, self.app = text, command, app
        self.base = "#3b251f" if accent else CARD
        self.navigation = False
        self.selected = False
        self.ink = DANGER if danger else ACCENT if accent else TEXT
        self.hover = 0.0
        self.target = 0.0
        self.focused = False
        self.pressed = False
        self.ripples = []
        self.timer = None
        self.bind("<Enter>", lambda e: self.set_hover(1))
        self.bind("<Leave>", lambda e: self.set_hover(0))
        self.bind("<ButtonPress-1>", self.press)
        self.bind("<ButtonRelease-1>", self.release)
        self.bind("<Return>", self.keyboard)
        self.bind("<space>", self.keyboard)
        self.bind("<FocusIn>", lambda e: self.focus(True))
        self.bind("<FocusOut>", lambda e: self.focus(False))
        self.bind("<Configure>", lambda e: self.draw())
        self.bind("<Destroy>", self.destroyed)
        self.draw()

    def destroyed(self, event):
        if event.widget is self and self.timer:
            try:
                self.after_cancel(self.timer)
            except tk.TclError:
                pass
            self.timer = None

    def focus(self, value):
        self.focused = value
        self.draw()

    def set_hover(self, value):
        self.target = value
        self.animate()

    def press(self, event):
        self.focus_set()
        self.pressed = True
        self.ripple(event.x, event.y)

    def release(self, event):
        inside = 0 <= event.x < self.winfo_width() and 0 <= event.y < self.winfo_height()
        if self.pressed and inside:
            self.command()
        self.pressed = False

    def keyboard(self, event):
        self.ripple(self.winfo_width() / 2, self.winfo_height() / 2)
        self.command()
        return "break"

    def ripple(self, x, y):
        if self.app.settings["animations"]:
            self.ripples.append((x, y, time.monotonic()))
            self.ripples = self.ripples[-3:]
        self.animate()

    def animate(self):
        if self.timer is not None:
            return
        self.tick()

    def tick(self):
        self.timer = None
        if not self.winfo_exists():
            return
        if self.app.settings["animations"]:
            self.hover += (self.target - self.hover) * 0.25
        else:
            self.hover = self.target
            self.ripples.clear()
        now = time.monotonic()
        self.ripples = [r for r in self.ripples if now - r[2] < 0.52]
        self.draw()
        if abs(self.hover - self.target) > 0.01 or self.ripples:
            self.timer = self.after(16, self.tick)

    def draw(self):
        self.delete("all")
        width = max(1, self.winfo_width())
        height = max(1, self.winfo_height())
        base = mix(self.base, "#674334", self.hover * 0.38)
        self.create_polygon(*rounded_points(1, 1, width - 1, height - 1, 11),
                            smooth=True, splinesteps=20, fill=base,
                            outline=ACCENT if self.focused else LINE, width=1)
        now = time.monotonic()
        for x, y, started in self.ripples:
            progress = min(1, (now - started) / 0.52)
            radius = math.hypot(width, height) * ease_out(progress)
            color = mix(base, ACCENT, (1 - progress) * 0.42)
            for span in ripple_segments(width, height, x, y, radius):
                self.create_line(*span, fill=color, width=3)
        if self.navigation and self.selected:
            self.create_line(4, 12, 4, height - 12, fill=ACCENT, width=3)
        self.create_text(18 if self.navigation else width / 2, height / 2,
                         anchor="w" if self.navigation else "center", text=self.text, fill=self.ink,
                         font=(FONT, 10, "bold"))


class MetricCard(tk.Canvas):
    """Rounded telemetry card with eased value/bar transitions."""
    def __init__(self, parent, title, app):
        super().__init__(parent, height=124, width=200, bg=PANEL, bd=0, highlightthickness=0)
        self.title, self.app = title, app
        self.value = self.target = 0.0
        self.has_value = False
        self.history = []
        self.timer = None
        self.bind("<Configure>", lambda e: self.draw())
        self.bind("<Destroy>", self.destroyed)

    def destroyed(self, event):
        if event.widget is self and self.timer:
            try:
                self.after_cancel(self.timer)
            except tk.TclError:
                pass
            self.timer = None

    def update_value(self, value):
        if value is None:
            return
        self.target = float(value)
        self.history = (self.history + [self.target])[-30:]
        if not self.has_value or not self.app.settings["animations"]:
            self.value = self.target
        self.has_value = True
        if self.timer is None:
            self.tick()

    def tick(self):
        self.timer = None
        if not self.winfo_exists():
            return
        if self.app.settings["animations"]:
            self.value += (self.target - self.value) * 0.2
        else:
            self.value = self.target
        self.draw()
        tolerance = max(0.05, abs(self.target) * 0.0001)
        if abs(self.target - self.value) > tolerance:
            self.timer = self.after(16, self.tick)
        else:
            self.value = self.target
            self.draw()

    def draw(self):
        self.delete("all")
        w, h = max(2, self.winfo_width()), max(2, self.winfo_height())
        self.create_polygon(*rounded_points(1, 1, w - 1, h - 1, 16), smooth=True,
                            splinesteps=20, fill=CARD, outline=LINE)
        tint = CYAN if self.title == "DISK FREE" else ACCENT
        self.create_text(18, 22, text=self.title, fill=MUTED, anchor="w", font=(MONO, 8, "bold"))
        display = core.human(self.value) if self.title == "DISK FREE" else f"{self.value:.0f}%"
        self.create_text(18, 63, text=display if self.has_value else "Sampling…", fill=TEXT,
                         anchor="w", font=(FONT, 27, "bold"))
        # Real sample history rather than a decorative random chart.
        if len(self.history) > 1 and w > 245:
            left, right, top, bottom = w - 100, w - 18, 43, 87
            low = min(self.history) if self.title == "DISK FREE" else 0
            high = max(self.history) if self.title == "DISK FREE" else 100
            span = max(1, high - low)
            points = []
            for index, sample in enumerate(self.history):
                points += [left + index * (right - left) / (len(self.history) - 1),
                           bottom - (sample - low) / span * (bottom - top)]
            self.create_line(*points, fill=mix(CARD, tint, 0.18), width=6)
            self.create_line(*points, fill=tint, width=2)
        self.create_line(18, h - 18, max(18, w - 18), h - 18, fill=LINE, width=3)
        if self.has_value and self.title != "DISK FREE":
            fraction = max(0, min(1, self.value / 100))
            self.create_line(18, h - 18, 18 + max(0, w - 36) * fraction, h - 18,
                             fill=tint if fraction < 0.85 else DANGER, width=3)


class DataTable(ttk.Frame):
    def __init__(self, parent, columns, label="Search rows…"):
        super().__init__(parent)
        self.columns = columns
        self.rows = []
        self.query = tk.StringVar()
        self.count = tk.StringVar(value="0 rows")
        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(0, 8))
        ttk.Label(bar, text=label).pack(side="left", padx=(0, 8))
        entry = ttk.Entry(bar, textvariable=self.query, width=32)
        entry.pack(side="left", fill="x", expand=True)
        ttk.Label(bar, textvariable=self.count).pack(side="right", padx=10)
        frame = ttk.Frame(self)
        frame.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(frame, columns=[c[0] for c in columns], show="headings",
                                 selectmode="extended")
        self.sort_key = None
        self.reverse = False
        for key, heading, width in columns:
            self.tree.heading(key, text=heading, command=lambda k=key: self.sort(k))
            self.tree.column(key, width=width, minwidth=70, stretch=True)
        self.tree.tag_configure("odd", background="#1c1c1f")
        y = ttk.Scrollbar(frame, orient="vertical", command=self.tree.yview)
        x = ttk.Scrollbar(frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=y.set, xscrollcommand=x.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        y.grid(row=0, column=1, sticky="ns")
        x.grid(row=1, column=0, sticky="ew")
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)
        self.query.trace_add("write", lambda *a: self.render())
        self.tree.bind("<Control-a>", self.select_all)

    def select_all(self, event=None):
        self.tree.selection_set(self.tree.get_children())
        return "break"

    def set_rows(self, rows):
        self.rows = list(rows)
        self.render()

    def sort(self, key):
        self.reverse = not self.reverse if self.sort_key == key else False
        self.sort_key = key
        self.render()

    def visible_rows(self):
        query = self.query.get().casefold()
        indices = [i for i, row in enumerate(self.rows)
                   if not query or query in " ".join(str(v) for v in row.values()).casefold()]
        if self.sort_key:
            key = self.sort_key
            def value(i):
                v = self.rows[i].get(key, "")
                return (0, v) if isinstance(v, (float, int)) else (1, str(v).casefold())
            indices.sort(key=value, reverse=self.reverse)
        return indices

    def render(self):
        selected = set(self.tree.selection())
        self.tree.delete(*self.tree.get_children())
        indices = self.visible_rows()
        for offset, i in enumerate(indices):
            row = self.rows[i]
            values = [core.human(row.get(k, 0)) if k in ("size", "rss") else row.get(k, "")
                      for k, _, _ in self.columns]
            self.tree.insert("", "end", iid=str(i), values=values, tags=("odd",) if offset % 2 else ())
        kept = [str(i) for i in indices if str(i) in selected]
        self.tree.selection_set(kept)
        self.count.set(f"{len(indices):,} / {len(self.rows):,} rows")

    def selected(self):
        return [dict(self.rows[int(i)]) for i in self.tree.selection()]

    def filtered(self):
        return [self.rows[i] for i in self.visible_rows()]


class App(DeckPages, ExtendedPages, ExplorerPages, FileLabPages):
    def __init__(self, root):
        self.root = root
        self.settings = tools.load_settings()
        self.events = queue.Queue()
        self.busy = False
        self.closed = False
        self.timers = set()
        self.transition = None
        self.sampler = tools.MetricSampler()
        self.metric_busy = False
        self.cpu_history = []
        self.scan_result = None
        self.last_report = ""
        self.baseline = None
        self.latest_snapshot = None
        self.toast_timer = None
        self.current = "Dashboard"
        root.title("YUKI'S OPTIMIZER")
        root.geometry(f"{min(1360, max(960, root.winfo_screenwidth() - 80))}x{min(960, max(620, root.winfo_screenheight() - 100))}")
        root.minsize(960, 620)
        root.configure(bg=BG)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.style()
        self.status = tk.StringVar(value="Ready • no automatic system changes")
        self.setup_shell()
        self.pages = {}
        self.workspaces = {}
        self.nav_buttons = {}
        groups = {
            "Dashboard": "OVERVIEW", "Temp cleanup": "MAINTENANCE",
            "Processes": "INVESTIGATE", "Workflows": "MEASURE & PLAN",
            "History": "PERSONAL",
        }
        for title in ("Dashboard", "Tool library", "Health & snapshots", "Temp cleanup", "Applications",
                      "Processes", "Process trends", "Startup", "Services", "Storage lab", "Sensor deck",
                      "Volumes", "File lab", "Archive lens", "Connections", "Recent events", "Network", "Power",
                      "Workflows", "Benchmarks", "Capabilities", "History", "Settings"):
            if title in groups:
                tk.Label(self.sidebar, text=groups[title], bg=PANEL, fg=MUTED,
                         font=(MONO, 8, "bold")).pack(anchor="w", padx=18, pady=(16, 7))
            workspace = ScrollWorkspace(self.content)
            self.workspaces[title] = workspace
            self.pages[title] = workspace.page
            button = self.button(self.sidebar, title, lambda t=title: self.show_page(t), width=190)
            button.navigation = True
            button.pack(fill="x", padx=14, pady=2)
            self.nav_buttons[title] = button
        self.dashboard_page()
        self.workflows_page()
        self.benchmark_page()
        self.capabilities_page()
        self.file_lab_page()
        self.archive_page()
        self.diagnostics_page()
        self.process_trends_page()
        self.library_page()
        self.health_page()
        self.cleanup_page()
        self.apps_page()
        self.inventory_page("Processes", [("pid", "PID", 80), ("name", "Name", 260),
                            ("rss", "Memory", 110), ("state", "State", 160), ("user", "User", 160)],
                            tools.process_inventory, "Snapshot sorted by resident memory. No process termination.")
        self.inventory_page("Startup", [("name", "Name", 230), ("location", "Location", 320),
                            ("command", "Command / conditions", 420)], tools.startup_inventory,
                            "Inspect launch entries. Linux lists XDG desktop entries; activation depends on your desktop.")
        self.inventory_page("Services", [("name", "Service", 240), ("state", "State", 160),
                            ("description", "Description", 400)], tools.service_inventory,
                            "Read-only service inventory. Linux scope: user systemd services.")
        self.storage_page()
        self.report_page("Network", tools.network_report,
                         "Local adapter addresses and routing. No network-speed or ping claims.")
        self.report_page("Power", tools.power_report,
                         "Active power policy and battery information. No policy changes.")
        self.history_page()
        self.settings_page()
        self.apply_opacity()
        self.show_page("Dashboard", animate=False)
        root.bind("<Control-k>", lambda e: self.palette())
        root.bind("<Control-K>", lambda e: self.palette())
        self.later(80, self.poll)
        self.later(250, self.sample_metrics)
        self.refresh_report()

    def later(self, delay, callback):
        if self.closed:
            return None
        holder = []
        def wrapped():
            self.timers.discard(holder[0])
            if not self.closed:
                callback()
        timer = self.root.after(delay, wrapped)
        holder.append(timer)
        self.timers.add(timer)
        return timer

    def style(self):
        style = ttk.Style(self.root)
        if "clam" in style.theme_names():
            style.theme_use("clam")
        style.configure(".", background=PANEL, foreground=TEXT, font=(FONT, 10))
        style.configure("TFrame", background=PANEL)
        style.configure("TLabel", background=PANEL, foreground=TEXT)
        style.configure("Muted.TLabel", foreground=MUTED)
        style.configure("Title.TLabel", font=(FONT, 23, "bold"), foreground=TEXT)
        style.configure("Metric.TLabel", font=(FONT, 22, "bold"), foreground=CYAN)
        style.configure("TEntry", fieldbackground=CARD, foreground=TEXT, insertcolor=TEXT, bordercolor=LINE)
        style.configure("TSpinbox", fieldbackground=CARD, foreground=TEXT, arrowcolor=TEXT)
        style.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=TEXT,
                        borderwidth=0, rowheight=29)
        style.configure("Treeview.Heading", background=CARD, foreground=MUTED, relief="flat", padding=8)
        style.map("Treeview", background=[("selected", "#51372a")], foreground=[("selected", "#ffffff")])
        style.map("Treeview.Heading", background=[("active", LINE)])
        style.configure("TScrollbar", background=LINE, troughcolor=PANEL, arrowcolor=MUTED, borderwidth=0)
        style.configure("TCheckbutton", background=PANEL, foreground=TEXT)
        style.map("TCheckbutton", background=[("active", PANEL)], foreground=[("active", ACCENT)])
        style.configure("Horizontal.TProgressbar", troughcolor=CARD, background=ACCENT, borderwidth=0)
        style.configure("Horizontal.TScale", background=PANEL, troughcolor=CARD)

    def setup_shell(self):
        header = tk.Frame(self.root, bg=BG, height=80)
        header.pack(fill="x")
        tk.Label(header, text="YUKI'S OPTIMIZER", bg=BG, fg=TEXT,
                 font=(FONT, 22, "bold")).pack(side="left", padx=24, pady=20)
        tk.Label(header, text="CONTROL DECK  /  EMBER 3.0", bg=BG, fg=ACCENT,
                 font=(FONT, 10, "bold")).pack(side="left", padx=10)
        self.button(header, "Search tools  Ctrl+K", self.palette, width=200).pack(side="right", padx=24)
        body = tk.Frame(self.root, bg=BG)
        body.pack(fill="both", expand=True, padx=16)
        nav = tk.Frame(body, bg=PANEL, width=218)
        nav.pack(side="left", fill="y", padx=(0, 14))
        nav.pack_propagate(False)
        nav_canvas = tk.Canvas(nav, bg=PANEL, highlightthickness=0, width=218)
        nav_scroll = ttk.Scrollbar(nav, orient="vertical", command=nav_canvas.yview)
        nav_scroll.pack(side="right", fill="y")
        nav_canvas.pack(side="left", fill="both", expand=True)
        nav_canvas.configure(yscrollcommand=nav_scroll.set)
        self.sidebar = tk.Frame(nav_canvas, bg=PANEL)
        nav_window = nav_canvas.create_window(0, 0, window=self.sidebar, anchor="nw")
        self.sidebar.bind("<Configure>", lambda e: nav_canvas.configure(scrollregion=nav_canvas.bbox("all")))
        nav_canvas.bind("<Configure>", lambda e: nav_canvas.itemconfigure(nav_window, width=e.width))
        def scroll_nav(event):
            nav_canvas.yview_scroll(-1 if getattr(event, "num", None) == 4 or getattr(event, "delta", 0) > 0 else 1, "units")
        for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            nav_canvas.bind(sequence, scroll_nav)
        tk.Label(self.sidebar, text="WORKSPACE", bg=PANEL, fg=MUTED,
                 font=(FONT, 9, "bold")).pack(anchor="w", padx=18, pady=(18, 10))
        self.content = tk.Frame(body, bg=PANEL)
        self.content.pack(side="left", fill="both", expand=True)
        footer = tk.Frame(self.root, bg=BG)
        footer.pack(fill="x", padx=24, pady=12)
        tk.Label(footer, textvariable=self.status, bg=BG, fg=MUTED,
                 font=(FONT, 9), anchor="w").pack(side="left", fill="x", expand=True)
        self.progress = ttk.Progressbar(footer, length=160, mode="indeterminate")
        self.progress.pack(side="right")
        self.toast_frame = tk.Frame(self.root, bg="#31241d", highlightbackground=ACCENT, highlightthickness=1)
        self.toast_label = tk.Label(self.toast_frame, bg="#31241d", fg=TEXT,
                                    font=(FONT, 10), padx=20, pady=12, wraplength=420)
        self.toast_label.pack()

    def button(self, parent, text, command, **kwargs):
        return RippleButton(parent, text, command, self, **kwargs)

    def heading(self, page, title, subtitle):
        ttk.Label(page, text=title, style="Title.TLabel").pack(anchor="w", padx=24, pady=(22, 6))
        ttk.Label(page, text=subtitle, style="Muted.TLabel", wraplength=760).pack(anchor="w", padx=24, pady=(0, 16))

    def toolbar(self, page):
        bar = ttk.Frame(page)
        bar.pack(fill="x", padx=24, pady=(0, 12))
        return bar

    def action(self, bar, text, command, **kwargs):
        button = self.button(bar, text, command, **kwargs)
        button.pack(side="left", padx=(0, 8))
        return button

    def text_box(self, page):
        frame = ttk.Frame(page)
        frame.pack(fill="both", expand=True, padx=24, pady=(0, 20))
        text = tk.Text(frame, bg=BG, fg=TEXT, insertbackground=TEXT, selectbackground="#51372a",
                       relief="flat", bd=0, font=(MONO, 10), wrap="word", padx=14, pady=14,
                       highlightthickness=1, highlightbackground=LINE)
        scroll = ttk.Scrollbar(frame, command=text.yview)
        text.configure(yscrollcommand=scroll.set)
        text.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        text.configure(state="disabled")
        return text

    def set_text(self, widget, content):
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("end", content)
        widget.configure(state="disabled")

    def show_page(self, title, animate=True):
        if self.transition:
            self.root.after_cancel(self.transition)
            self.transition = None
        for workspace in self.workspaces.values():
            workspace.place_forget()
        self.current = title
        for name, button in self.nav_buttons.items():
            button.selected = name == title
            button.base = "#3b251f" if name == title else PANEL
            button.ink = ACCENT if name == title else TEXT
            button.draw()
        page = self.workspaces[title]
        page.place(x=0, y=0, relwidth=1, relheight=1)
        page.after_idle(page.resize)
        if animate and self.settings["animations"]:
            started = time.monotonic()
            def step():
                if self.closed:
                    return
                progress = min(1, (time.monotonic() - started) / 0.22)
                page.place_configure(x=round(20 * (1 - progress) ** 3))
                self.transition = self.root.after(16, step) if progress < 1 else None
            step()

    def task(self, title, work, done):
        if self.busy:
            self.status.set("An operation is running; wait for it to finish.")
            return
        self.busy = True
        self.status.set(title)
        self.progress.start(12)
        def worker():
            try:
                self.events.put(("task", done, work(), None))
            except Exception as exc:
                self.events.put(("task", done, None, str(exc)))
        threading.Thread(target=worker, daemon=True).start()

    def poll(self):
        try:
            while True:
                kind, done, result, error = self.events.get_nowait()
                if kind == "metric":
                    self.metric_busy = False
                    if not error:
                        self.display_metrics(result)
                    else:
                        self.metric_note.set("Metrics temporarily unavailable: " + error[:120])
                    continue
                if kind == "workflow_progress":
                    index, step, state = result
                    self.workflow_steps.item(str(index), values=(step, state))
                    self.workflow_state.set(f"{step} / {state.lower()}")
                    continue
                self.busy = False
                self.progress.stop()
                self.status.set("Ready")
                if error:
                    messagebox.showerror("Operation error", error, parent=self.root)
                else:
                    try:
                        done(result)
                    except Exception as exc:
                        messagebox.showerror("Display error", str(exc), parent=self.root)
        except queue.Empty:
            pass
        self.later(80, self.poll)

    def toast(self, text):
        if self.closed:
            return
        if self.toast_timer:
            self.root.after_cancel(self.toast_timer)
            self.timers.discard(self.toast_timer)
        self.toast_label.configure(text=text)
        self.toast_frame.place(relx=1, rely=1, x=-24, y=-60, anchor="se")
        self.toast_frame.lift()
        self.toast_timer = self.later(2600, self.toast_frame.place_forget)

    def library_page(self):
        page = self.pages["Tool library"]
        self.heading(page, "Useful tools. Zero filler.",
                     f"{len(insights.TOOL_CATALOG)} documented capabilities across {len(self.pages)} workspaces. OS support varies; no invented 1,000-feature claim.")
        bar = self.toolbar(page)
        self.action(bar, "Open workspace", self.open_library_tool, accent=True, width=180)
        self.action(bar, "Inspect capability", lambda: self.inspect(self.librarytable), width=180)
        self.action(bar, "Export catalog", lambda: self.export_table(self.librarytable, "tool-catalog"), width=160)
        self.librarytable = DataTable(page, [("name", "Capability", 210), ("workspace", "Workspace", 160),
                                           ("effect", "Effect", 140), ("description", "Description", 450)])
        self.librarytable.pack(fill="both", expand=True, padx=24, pady=(0, 20))
        self.librarytable.set_rows(insights.catalog_rows())
        self.librarytable.tree.bind("<Double-Button-1>", lambda e: self.open_library_tool())

    def open_library_tool(self):
        rows = self.require_selection(self.librarytable)
        if rows:
            self.show_page(rows[0]["workspace"])

    def health_page(self):
        page = self.pages["Health & snapshots"]
        self.heading(page, "Measure. Compare. Understand.",
                     "Session snapshots expose observed changes. CPU/RAM vary with workload; these are not controlled benchmark scores.")
        bar = self.toolbar(page)
        self.action(bar, "Capture baseline", lambda: self.capture_snapshot(True), width=170, accent=True)
        self.action(bar, "Capture / compare", lambda: self.capture_snapshot(False), width=185)
        self.action(bar, "Export snapshot", self.export_snapshot, width=170)
        bar = self.toolbar(page)
        self.inspector = tk.StringVar(value="Hardware")
        ttk.Combobox(bar, textvariable=self.inspector, values=list(insights.INSPECTORS),
                     state="readonly", width=20).pack(side="left", padx=(0, 10))
        self.action(bar, "Read inspector", self.read_inspector, width=160)
        self.action(bar, "Export report", lambda: self.save_text(self.healthtext.get("1.0", "end-1c"), "health-report"), width=160)
        self.healthtext = self.text_box(page)
        self.set_text(self.healthtext, "Capture a baseline before maintenance, then capture again after.\n\nSnapshots stay in this session unless you export one.\nHardware, storage-device and OS reports are read-only.")

    def capture_snapshot(self, baseline):
        if not baseline and self.baseline is None:
            self.toast("Capture a baseline first")
            return
        def done(snapshot):
            self.latest_snapshot = snapshot
            if baseline:
                self.baseline = snapshot
                text = "BASELINE CAPTURED\n\n" + json.dumps(snapshot, indent=2)
            else:
                text = insights.compare_snapshots(self.baseline, snapshot)
            self.set_text(self.healthtext, text + "\n\nRESOURCE GUIDANCE\n\n" + insights.recommendations(snapshot))
            self.toast("Baseline captured" if baseline else "Comparison ready")
        self.task("Sampling local resources…", insights.take_snapshot, done)

    def export_snapshot(self):
        if not self.latest_snapshot:
            self.toast("Capture a snapshot first")
            return
        filename = filedialog.asksaveasfilename(parent=self.root, initialfile="yuki-snapshot.json", defaultextension=".json")
        if filename:
            try:
                Path(filename).write_text(json.dumps(self.latest_snapshot, indent=2), encoding="utf-8")
                self.toast("Snapshot exported; host metadata is included")
            except OSError as exc:
                messagebox.showerror("Export error", str(exc), parent=self.root)

    def read_inspector(self):
        loader = insights.INSPECTORS[self.inspector.get()]
        self.task("Reading local system details…", loader, lambda result: self.set_text(self.healthtext, result))

    def dashboard_page(self):
        page = self.pages["Dashboard"]
        self.reactor = ReactorBanner(page, self)
        self.reactor.pack(fill="x", padx=24, pady=(20, 14))
        cards = ttk.Frame(page)
        cards.pack(fill="x", padx=24, pady=(0, 10))
        self.metric_cards = {}
        for i, (key, title) in enumerate((("cpu", "CPU USAGE"), ("memory", "MEMORY USED"), ("disk", "DISK FREE"))):
            card = MetricCard(cards, title, self)
            card.grid(row=0, column=i, sticky="nsew", padx=(0, 10 if i < 2 else 0))
            cards.columnconfigure(i, weight=1, uniform="metric")
            self.metric_cards[key] = card
        self.graph = tk.Canvas(page, bg=BG, height=108, highlightthickness=1, highlightbackground=LINE)
        self.graph.pack(fill="x", padx=24, pady=(0, 6))
        self.graph.bind("<Configure>", lambda e: self.draw_graph())
        self.metric_note = tk.StringVar(value="CPU samples arrive every two seconds; first sample establishes a baseline.")
        ttk.Label(page, textvariable=self.metric_note, style="Muted.TLabel").pack(anchor="w", padx=24, pady=(0, 12))
        quick = ttk.Frame(page)
        quick.pack(fill="x", padx=24, pady=(0, 12))
        launches = [("01", "Investigate lag", "Resource pressure, heavy processes and hardware in one trail.", "Run triage →", lambda: self.run_deck_workflow("Performance triage")),
                    ("02", "Map your storage", "Interactive size map, exact duplicates and folder change tracking.", "Open storage →", lambda: self.show_page("Storage lab")),
                    ("03", "Measure the change", "CPU and temporary-file I/O probes with a session baseline.", "Open probes →", lambda: self.show_page("Benchmarks"))]
        for i, args in enumerate(launches):
            tile = LaunchTile(quick, self, *args, tint=ACCENT if i != 1 else CYAN)
            tile.grid(row=0, column=i, sticky="nsew", padx=(0, 10 if i < 2 else 0))
            quick.columnconfigure(i, weight=1, uniform="launch")
        bar = self.toolbar(page)
        self.action(bar, "Refresh diagnostics", self.refresh_report, accent=True, width=190)
        self.action(bar, "Export report", lambda: self.save_text(self.last_report, "system-report"))
        self.action(bar, "Copy report", lambda: self.copy(self.last_report), width=140)
        self.report = self.text_box(page)

    def sample_metrics(self):
        if self.settings["live_metrics"] and not self.metric_busy:
            self.metric_busy = True
            def worker():
                try:
                    self.events.put(("metric", None, self.sampler.sample(), None))
                except Exception as exc:
                    self.events.put(("metric", None, None, str(exc)))
            threading.Thread(target=worker, daemon=True).start()
        self.later(2000, self.sample_metrics)

    def display_metrics(self, result):
        cpu = result["cpu_percent"]
        self.metric_cards["cpu"].update_value(cpu)
        total, free = result["memory_total"], result["memory_available"]
        self.metric_cards["memory"].update_value(100 * (total - free) / total if total else None)
        self.metric_cards["disk"].update_value(result["disk_free"])
        self.metric_note.set(f"RAM {core.human(total - free)} / {core.human(total)} • Home disk {core.human(result['disk_total'])} • 2s samples")
        if cpu is not None:
            self.cpu_history.append(cpu)
            self.cpu_history = self.cpu_history[-60:]
        self.draw_graph()

    def draw_graph(self):
        self.graph.delete("all")
        width, height = self.graph.winfo_width(), self.graph.winfo_height()
        for fraction in (0.25, 0.5, 0.75):
            self.graph.create_line(0, height * fraction, width, height * fraction, fill=CARD)
        if len(self.cpu_history) > 1:
            points = []
            for i, value in enumerate(self.cpu_history):
                points += [8 + i * (width - 16) / 59, height - 8 - value * (height - 16) / 100]
            self.graph.create_polygon(points[0], height - 8, *points, points[-2], height - 8,
                                      fill="#252d1c", outline="")
            self.graph.create_line(*points, fill=mix(BG, CYAN, 0.2), width=7)
            self.graph.create_line(*points, fill=CYAN, width=2)
            x, y = points[-2:]
            self.graph.create_oval(x - 3, y - 3, x + 3, y + 3, fill=TEXT, outline=CYAN)
        self.graph.create_text(width - 12, 14, text="CPU / 120s", anchor="e", fill=MUTED, font=(FONT, 8))

    def refresh_report(self):
        def done(text):
            self.last_report = text
            self.set_text(self.report, text)
        self.task("Reading system diagnostics…", core.system_report, done)

    def cleanup_page(self):
        page = self.pages["Temp cleanup"]
        self.heading(page, "Temp cleanup", "Preview old temporary files. Delete only selected files; deletion is permanent. Close apps first.")
        bar = self.toolbar(page)
        ttk.Label(bar, text="Untouched days").pack(side="left", padx=(0, 6))
        self.days = tk.StringVar(value="7")
        ttk.Spinbox(bar, from_=7, to=365, textvariable=self.days, width=5).pack(side="left", padx=(0, 12))
        self.action(bar, "Scan / preview", self.scan_temp, width=150, accent=True)
        self.action(bar, "Delete selected", self.clean_temp, width=160, danger=True)
        self.action(bar, "Export preview", lambda: self.export_table(self.filetable, "temp-preview"), width=150)
        self.temp_summary = tk.StringVar(value="OS temp only • symlinks excluded • 50,000 file-entry scan limit")
        ttk.Label(page, textvariable=self.temp_summary, style="Muted.TLabel").pack(anchor="w", padx=24, pady=(0, 10))
        self.filetable = DataTable(page, [("size", "Size", 110), ("path", "Path", 640)])
        self.filetable.pack(fill="both", expand=True, padx=24, pady=(0, 20))

    def scan_temp(self):
        try:
            days = int(self.days.get())
            if not 7 <= days <= 365:
                raise ValueError()
        except ValueError:
            messagebox.showerror("Age", "Enter a whole number from 7 to 365.", parent=self.root)
            return
        def done(result):
            files, limited = result
            self.filetable.set_rows(files)
            self.temp_summary.set(f"{len(files):,} candidates • {core.human(sum(x['size'] for x in files))}" +
                                  (" • scan limit reached" if limited else " • preview only"))
        self.task("Scanning temporary files…", lambda: core.cleanup_scan(days), done)

    def clean_temp(self):
        if self.busy:
            return
        items = self.require_selection(self.filetable)
        if not items:
            return
        if messagebox.askyesno("Confirm permanent deletion",
                               f"Delete {len(items)} selected temp files ({core.human(sum(x['size'] for x in items))})?\n\nNo undo. Close apps first.", parent=self.root):
            def done(result):
                self.filetable.set_rows([])
                self.temp_summary.set("Cleanup finished. Scan again for a fresh preview.")
                self.detail("Cleanup result", result)
            self.task("Deleting selected temporary files…", lambda: core.clean_files(items), done)

    def apps_page(self):
        page = self.pages["Applications"]
        self.heading(page, "Applications & debloat", "An inventory, not a removal recommendation. Native Linux packages require terminal dependency review.")
        bar = self.toolbar(page)
        self.action(bar, "Load packages", self.load_apps, width=150, accent=True)
        self.action(bar, "Preview plan", self.preview_apps, width=135)
        self.action(bar, "Export plan", self.export_plan, width=130)
        self.action(bar, "Remove user apps", self.remove_apps, width=180, danger=True)
        bar = self.toolbar(page)
        self.action(bar, "Export inventory", lambda: self.export_table(self.apptable, "packages"), width=175)
        self.action(bar, "Copy selected IDs", lambda: self.copy("\n".join(x["id"] for x in self.require_selection(self.apptable))), width=175)
        self.apptable = DataTable(page, [("kind", "Type", 85), ("name", "Name", 280), ("id", "Package ID", 400)])
        self.apptable.pack(fill="both", expand=True, padx=24, pady=(0, 20))

    def load_apps(self):
        self.task("Loading package inventory…", core.packages, self.apptable.set_rows)

    def require_selection(self, table):
        rows = table.selected()
        if not rows:
            messagebox.showinfo("Selection", "Select one or more rows first.", parent=self.root)
        return rows

    def plan(self, items):
        return "\n".join(core.removal_command(x) for x in items)

    def preview_apps(self):
        items = self.require_selection(self.apptable)
        if items:
            self.detail("Removal plan — preview only", "Review every package and its dependencies. No commands executed.\n\n" + self.plan(items))

    def export_plan(self):
        items = self.require_selection(self.apptable)
        if not items:
            return
        windows = platform.system() == "Windows"
        name = filedialog.asksaveasfilename(parent=self.root, initialfile="review-removal-plan",
                                           defaultextension=".ps1" if windows else ".sh")
        if name:
            try:
                header = "# Review each removal command before running.\n"
                if not windows:
                    header = "#!/bin/sh\nset -e\n" + header
                Path(name).write_text(header + self.plan(items) + "\n", encoding="utf-8")
                core.audit("export_plan", {"path": name, "packages": items})
                self.status.set("Removal plan exported; nothing executed.")
            except OSError as exc:
                messagebox.showerror("Export error", str(exc), parent=self.root)

    def remove_apps(self):
        if self.busy:
            return
        items = self.require_selection(self.apptable)
        if not items:
            return
        if any(x["kind"] not in ("appx", "flatpak") for x in items):
            self.detail("Terminal review", "Export the plan for native Linux packages and inspect dependency changes in your terminal.")
            return
        names = "\n".join(x["name"] for x in items)
        if messagebox.askyesno("Confirm user-app removal", f"Uninstall these user apps? App data may be removed.\n\n{names}", parent=self.root):
            def done(result):
                self.detail("Removal results", result)
                self.load_apps()
            self.task("Removing selected user applications…", lambda: core.remove_user_apps(items), done)

    def inventory_page(self, title, columns, loader, subtitle):
        page = self.pages[title]
        self.heading(page, title, subtitle)
        bar = self.toolbar(page)
        table = DataTable(page, columns)
        self.action(bar, "Refresh inventory", lambda: self.task(f"Reading {title.lower()}…", loader, table.set_rows), accent=True, width=180)
        self.action(bar, "Export filtered", lambda: self.export_table(table, title.lower()), width=170)
        self.action(bar, "Inspect selected", lambda: self.inspect(table), width=170)
        table.pack(fill="both", expand=True, padx=24, pady=(0, 20))
        setattr(self, title.lower() + "_table", table)

    def inspect(self, table):
        rows = self.require_selection(table)
        if rows:
            self.detail("Selected row details", json.dumps(rows, indent=2, ensure_ascii=False))

    def storage_page(self):
        page = self.pages["Storage lab"]
        self.heading(page, "Storage lab", "Read-only folder analysis, largest files, exact duplicate groups, and SHA-256. No files are removed here.")
        bar = self.toolbar(page)
        self.action(bar, "Choose folder", self.choose_folder, width=155, accent=True)
        self.action(bar, "Find duplicates", self.find_duplicates, width=170)
        self.action(bar, "SHA-256 file", self.hash_file, width=145)
        self.action(bar, "Export files", lambda: self.export_table(self.storagetable, "folder-files"), width=140)
        bar = self.toolbar(page)
        self.action(bar, "File-type breakdown", self.file_types, width=190)
        self.action(bar, "Inspect selected", lambda: self.inspect(self.storagetable), width=170)
        bar = self.toolbar(page)
        self.action(bar, "Save manifest", self.save_folder_manifest, width=155)
        self.action(bar, "Compare manifest", self.compare_folder_manifest, width=165)
        self.action(bar, "Folder footprint", self.show_folder_breakdown, width=160)
        self.storage_view = tk.StringVar(value="All files")
        picker = ttk.Combobox(bar, textvariable=self.storage_view, values=extended.STORAGE_VIEWS, state="readonly", width=25)
        picker.pack(side="left", padx=(8, 0))
        picker.bind("<<ComboboxSelected>>", self.apply_storage_view)
        self.storage_map = StorageMap(page, self, self.select_storage_tile)
        self.storage_map.pack(fill="x", padx=24, pady=(0, 12))
        self.storage_summary = tk.StringVar(value="25,000 visited-entry limit • duplicate hashing capped at 512 MiB total I/O")
        ttk.Label(page, textvariable=self.storage_summary, style="Muted.TLabel", wraplength=760).pack(anchor="w", padx=24, pady=(0, 10))
        self.storagetable = DataTable(page, [("size", "Size", 110), ("path", "File path", 660)])
        self.storagetable.pack(fill="both", expand=True, padx=24, pady=(0, 20))

    def choose_folder(self):
        if self.busy:
            return
        name = filedialog.askdirectory(parent=self.root, title="Choose folder to analyze")
        if not name:
            return
        def done(result):
            self.scan_result = result
            self.storage_view.set("All files")
            self.storagetable.set_rows(result["files"])
            self.storage_map.set_items(result["files"])
            self.storage_summary.set(f"{len(result['files']):,} files • {core.human(result['bytes'])} • {result['root']}" +
                                     (" • entry limit reached" if result["limited"] else "") + f" • {result['errors']} read errors")
        self.task("Analyzing folder without changing files…", lambda: tools.folder_scan(name), done)

    def find_duplicates(self):
        if not self.scan_result:
            messagebox.showinfo("Storage scan", "Choose and scan a folder first.", parent=self.root)
            return
        items = list(self.scan_result["files"])
        def done(result):
            lines = [f"Exact duplicate groups: {len(result['groups'])}", f"Files skipped by limits or changes: {result['skipped']}",
                     "Identical contents can still serve different purposes. No files deleted.\n"]
            for group in result["groups"]:
                lines += [f"{core.human(group['size'])} each | SHA-256 {group['sha256']}", *group["paths"], ""]
            self.detail("Duplicate analysis", "\n".join(lines))
        self.task("Hashing duplicate-size candidates…", lambda: tools.duplicate_scan(items), done)

    def file_types(self):
        if not self.scan_result:
            self.status.set("Choose and scan a folder first.")
            return
        summary = insights.extension_summary(self.scan_result["files"])
        lines = ["Storage by file type (within the scan limit)", ""]
        lines += [f"{row['extension']:18} {row['count']:7,} files   {core.human(row['size'])}" for row in summary]
        self.detail("File-type breakdown", "\n".join(lines))

    def hash_file(self):
        if self.busy:
            return
        name = filedialog.askopenfilename(parent=self.root, title="Choose a file (up to 512 MiB)")
        if name:
            self.task("Calculating SHA-256…", lambda: tools.file_sha256(name),
                      lambda digest: self.detail("SHA-256 result", name + "\n\n" + digest))

    def report_page(self, title, loader, subtitle):
        page = self.pages[title]
        self.heading(page, title + " inspector", subtitle)
        bar = self.toolbar(page)
        text = self.text_box(page)
        # Repack toolbar above the text area.
        bar.pack_forget()
        bar.pack(fill="x", padx=24, pady=(0, 12), before=text.master)
        def get_text():
            return text.get("1.0", "end-1c")
        self.action(bar, "Refresh", lambda: self.task(f"Reading {title.lower()} data…", loader, lambda value: self.set_text(text, value)), accent=True, width=140)
        self.action(bar, "Export report", lambda: self.save_text(get_text(), title.lower() + "-report"), width=170)
        self.action(bar, "Copy report", lambda: self.copy(get_text()), width=150)

    def history_page(self):
        page = self.pages["History"]
        self.heading(page, "Local action history", "Cleanup and package actions recorded locally. Exported logs may contain private file paths and package names.")
        bar = self.toolbar(page)
        self.historytable = DataTable(page, [("time", "Time", 200), ("event", "Event", 180), ("details", "Details", 500)])
        def loaded(rows):
            self.historytable.set_rows([{**x, "details": json.dumps(x.get("details", {}), ensure_ascii=False)} for x in reversed(rows)])
        self.action(bar, "Refresh history", lambda: self.task("Reading local history…", tools.history_entries, loaded), width=165, accent=True)
        self.action(bar, "Export filtered", lambda: self.export_table(self.historytable, "action-history"), width=165)
        self.action(bar, "Inspect selected", lambda: self.inspect(self.historytable), width=170)
        self.historytable.pack(fill="both", expand=True, padx=24, pady=(0, 20))

    def settings_page(self):
        page = self.pages["Settings"]
        self.heading(page, "Make it yours", "Transparency is compositor-dependent. This is whole-window opacity, not a native blur/acrylic effect.")
        area = ttk.Frame(page)
        area.pack(fill="x", padx=24, pady=12)
        self.opacity = tk.DoubleVar(value=self.settings["opacity"])
        self.opacity_label = tk.StringVar(value=f"Window opacity: {self.settings['opacity']}%")
        ttk.Label(area, textvariable=self.opacity_label, font=(FONT, 12, "bold")).pack(anchor="w", pady=(0, 8))
        ttk.Scale(area, from_=85, to=100, variable=self.opacity, command=self.change_opacity, length=420).pack(anchor="w", pady=(0, 16))
        self.opacity_note = tk.StringVar(value="")
        ttk.Label(area, textvariable=self.opacity_note, style="Muted.TLabel").pack(anchor="w", pady=(0, 16))
        self.animations = tk.BooleanVar(value=self.settings["animations"])
        self.live = tk.BooleanVar(value=self.settings["live_metrics"])
        ttk.Checkbutton(area, text="Animations & ripple effects", variable=self.animations, command=self.change_toggles).pack(anchor="w", pady=8)
        ttk.Checkbutton(area, text="Live dashboard telemetry (2-second interval)", variable=self.live, command=self.change_toggles).pack(anchor="w", pady=8)
        ttk.Label(area, text="Turn off animations for reduced motion; use 100% opacity for maximum contrast.", style="Muted.TLabel").pack(anchor="w", pady=12)
        self.button(area, "Save preferences", self.save_preferences, accent=True, width=190).pack(anchor="w", pady=14)
        ttk.Label(area, text="Keyboard: Tab / Shift+Tab to navigate • Enter / Space to activate\nCtrl+K: tool launcher • Ctrl+A: select all visible table rows\nClick column headings to sort; searches apply to exported table rows.",
                  style="Muted.TLabel", justify="left").pack(anchor="w", pady=20)
        ttk.Label(area, text="No telemetry upload, background service, driver removal, or automatic service disabling.\nMaintenance can recover disk space; benchmark your workload to measure performance.",
                  style="Muted.TLabel", justify="left").pack(anchor="w", pady=16)

    def change_opacity(self, value):
        self.settings["opacity"] = round(float(value))
        self.opacity_label.set(f"Window opacity: {self.settings['opacity']}%")
        self.apply_opacity()

    def apply_opacity(self):
        try:
            self.root.attributes("-alpha", self.settings["opacity"] / 100)
            self.opacity_note.set("85–100%; support depends on the desktop compositor.")
        except tk.TclError:
            self.opacity_note.set("This desktop keeps the window opaque; other visual effects remain available.")

    def change_toggles(self):
        self.settings["animations"] = self.animations.get()
        self.settings["live_metrics"] = self.live.get()
        if not self.settings["animations"] and self.transition:
            self.root.after_cancel(self.transition)
            self.transition = None
            self.pages[self.current].place_configure(x=0)
        if not self.settings["live_metrics"]:
            self.metric_note.set("Live telemetry paused in Settings.")

    def save_preferences(self):
        try:
            tools.save_settings(self.settings)
            self.status.set("Preferences saved locally.")
            self.toast("Appearance preferences saved")
        except OSError as exc:
            messagebox.showerror("Preferences", str(exc), parent=self.root)

    def palette(self):
        if getattr(self, "palette_window", None) and self.palette_window.winfo_exists():
            self.palette_window.lift()
            return
        win = tk.Toplevel(self.root)
        self.palette_window = win
        win.title("Jump to a tool")
        win.geometry("500x440")
        win.configure(bg=PANEL)
        win.transient(self.root)
        query = tk.StringVar()
        ttk.Label(win, text="Find your workspace", font=(FONT, 16, "bold")).pack(anchor="w", padx=18, pady=18)
        entry = ttk.Entry(win, textvariable=query)
        entry.pack(fill="x", padx=18)
        listing = tk.Listbox(win, bg=BG, fg=TEXT, selectbackground="#51372a", selectforeground=TEXT,
                             font=(FONT, 12), relief="flat", highlightthickness=0, activestyle="none")
        listing.pack(fill="both", expand=True, padx=18, pady=18)
        matches = []
        def update(*args):
            q = query.get().casefold()
            entries = [(name, name) for name in self.pages]
            entries += [(row["name"] + "  →  " + row["workspace"], row["workspace"])
                        for row in insights.catalog_rows()]
            matches[:] = [(label, page) for label, page in entries if q in label.casefold()]
            listing.delete(0, "end")
            for label, page in matches:
                listing.insert("end", label)
            if matches:
                listing.selection_set(0)
        def select(event=None):
            indices = listing.curselection()
            if indices:
                self.show_page(matches[indices[0]][1])
                win.destroy()
            return "break"
        def down(event):
            listing.focus_set()
            return "break"
        query.trace_add("write", update)
        listing.bind("<Return>", select)
        listing.bind("<Double-Button-1>", select)
        entry.bind("<Return>", select)
        entry.bind("<Down>", down)
        win.bind("<Escape>", lambda e: win.destroy())
        update()
        entry.focus_set()

    def copy(self, text):
        if text:
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
            self.status.set("Copied to clipboard.")
            self.toast("Copied to clipboard")
        else:
            self.status.set("Nothing to copy yet; refresh or select rows first.")

    def save_text(self, text, name):
        if not text:
            self.status.set("Refresh the report first.")
            return
        filename = filedialog.asksaveasfilename(parent=self.root, initialfile=name + ".txt", defaultextension=".txt")
        if filename:
            try:
                Path(filename).write_text(text, encoding="utf-8")
                self.status.set("Report exported.")
            except OSError as exc:
                messagebox.showerror("Export error", str(exc), parent=self.root)

    def export_table(self, table, name):
        rows = table.filtered()
        if not rows:
            self.status.set("No rows to export; load an inventory first.")
            return
        filename = filedialog.asksaveasfilename(parent=self.root, initialfile=name + ".json", defaultextension=".json",
                                               filetypes=[("JSON", "*.json"), ("CSV", "*.csv")])
        if filename:
            self.task("Exporting filtered inventory…", lambda: tools.export_rows(filename, rows),
                      lambda _: self.status.set("Inventory exported. Local paths may be included."))

    def detail(self, title, text):
        win = tk.Toplevel(self.root)
        win.title(title)
        win.geometry("850x580")
        win.configure(bg=PANEL)
        win.transient(self.root)
        bar = ttk.Frame(win)
        bar.pack(fill="x", padx=24, pady=14)
        self.action(bar, "Copy", lambda: self.copy(text), width=110)
        self.action(bar, "Export text", lambda: self.save_text(text, "details"), width=150)
        self.set_text(self.text_box(win), text)
        win.bind("<Escape>", lambda e: win.destroy())

    def close(self):
        if self.busy:
            messagebox.showinfo("Operation in progress", "Let the current operation finish before closing.", parent=self.root)
            return
        self.closed = True
        for timer in list(self.timers):
            self.root.after_cancel(timer)
        self.timers.clear()
        if self.transition:
            self.root.after_cancel(self.transition)
        self.root.destroy()


def launch_gui():
    root = tk.Tk()
    App(root)
    root.mainloop()
