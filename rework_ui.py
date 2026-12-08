from pathlib import Path
p = Path('optimizer_ui.py')
s = p.read_text()
s = s.replace('"""Dark animated Tk interface; no additional runtime dependencies."""', '"""Ember control deck: animated, local-first maintenance interface."""')
s = s.replace('from ui_effects import ease_out, mix, ripple_segments, rounded_points', '''from ui_effects import ease_out, mix, ripple_segments, rounded_points
from deck_widgets import (BG, PANEL, CARD, LINE, TEXT, MUTED, ACCENT, CYAN, DANGER,
                          FONT, MONO, ReactorBanner, LaunchTile, StorageMap)
from deck_pages import DeckPages
from extended_pages import ExtendedPages
import optimizer_extended as extended
import optimizer_lab as lab''')
start = s.index('BG = "#090d16"')
end = s.index('\n\nclass RippleButton', start)
s = s[:start] + s[end:]
s = s.replace('class App:', 'class App(DeckPages, ExtendedPages):')
s = s.replace('self.base = "#322b51" if accent else CARD', 'self.base = "#3b251f" if accent else CARD\n        self.navigation = False\n        self.selected = False')
s = s.replace('base = mix(self.base, "#3d526d", self.hover * 0.38)', 'base = mix(self.base, "#674334", self.hover * 0.38)')
s = s.replace('self.create_text(width / 2, height / 2, text=self.text, fill=self.ink,', '''if self.navigation and self.selected:
            self.create_line(4, 12, 4, height - 12, fill=ACCENT, width=3)
        self.create_text(18 if self.navigation else width / 2, height / 2,
                         anchor="w" if self.navigation else "center", text=self.text, fill=self.ink,''')
s = s.replace('self.tree.tag_configure("odd", background="#141e30")', 'self.tree.tag_configure("odd", background="#1c1c1f")')
s = s.replace('root.geometry("1260x890")', 'root.geometry("1320x960")')
s = s.replace('root.minsize(1100, 820)', 'root.minsize(1180, 900)')
s = s.replace('"Processes", "Startup", "Services", "Storage lab", "Network", "Power", "History", "Settings"):', '"Processes", "Process trends", "Startup", "Services", "Storage lab", "Sensor deck",\n                      "Workflows", "Benchmarks", "Capabilities", "Network", "Power", "History", "Settings"):')
s = s.replace('button.pack(fill="x", padx=14, pady=3)', 'button.navigation = True\n            button.pack(fill="x", padx=14, pady=2)')
s = s.replace('self.dashboard_page()\n        self.library_page()', '''self.dashboard_page()
        self.workflows_page()
        self.benchmark_page()
        self.capabilities_page()
        self.diagnostics_page()
        self.process_trends_page()
        self.library_page()''')
s = s.replace('("selected", "#3f3561")', '("selected", "#51372a")')
s = s.replace('selectbackground="#3f3561"', 'selectbackground="#51372a"')
s = s.replace('text="GLASS EDITION  /  2.1"', 'text="CONTROL DECK  /  EMBER 3.0"')
s = s.replace('bg="#292340"', 'bg="#31241d"')
s = s.replace('button.base = "#322b51" if name == title else CARD', 'button.selected = name == title\n            button.base = "#3b251f" if name == title else PANEL')
s = s.replace('''                self.busy = False
                self.progress.stop()''', '''                if kind == "workflow_progress":
                    index, step, state = result
                    self.workflow_steps.item(str(index), values=(step, state))
                    self.workflow_state.set(f"{step} / {state.lower()}")
                    continue
                self.busy = False
                self.progress.stop()''')
s = s.replace('''        self.heading(page, "Your system. Your control.",
                     "Live telemetry, deliberate maintenance, and local-only reports. Nothing gets removed automatically.")''', '''        self.reactor = ReactorBanner(page, self)
        self.reactor.pack(fill="x", padx=24, pady=(20, 14))''')
s = s.replace('''        self.graph = tk.Canvas(page, bg=BG, height=90''', '''        self.graph = tk.Canvas(page, bg=BG, height=108''')
s = s.replace('''        bar = self.toolbar(page)
        self.action(bar, "Refresh diagnostics", self.refresh_report''', '''        quick = ttk.Frame(page)
        quick.pack(fill="x", padx=24, pady=(0, 12))
        launches = [("01", "Investigate lag", "Resource pressure, heavy processes and hardware in one trail.", "Run triage →", lambda: self.run_deck_workflow("Performance triage")),
                    ("02", "Map your storage", "Interactive size map, exact duplicates and folder change tracking.", "Open storage →", lambda: self.show_page("Storage lab")),
                    ("03", "Measure the change", "CPU and temporary-file I/O probes with a session baseline.", "Open probes →", lambda: self.show_page("Benchmarks"))]
        for i, args in enumerate(launches):
            tile = LaunchTile(quick, self, *args, tint=ACCENT if i != 1 else CYAN)
            tile.grid(row=0, column=i, sticky="nsew", padx=(0, 10 if i < 2 else 0))
            quick.columnconfigure(i, weight=1, uniform="launch")
        bar = self.toolbar(page)
        self.action(bar, "Refresh diagnostics", self.refresh_report''')
s = s.replace('''            self.graph.create_line(*points, fill=CYAN, width=2)''', '''            self.graph.create_polygon(points[0], height - 8, *points, points[-2], height - 8,
                                      fill="#252d1c", outline="")
            self.graph.create_line(*points, fill=mix(BG, CYAN, 0.2), width=7)
            self.graph.create_line(*points, fill=CYAN, width=2)
            x, y = points[-2:]
            self.graph.create_oval(x - 3, y - 3, x + 3, y + 3, fill=TEXT, outline=CYAN)''')
s = s.replace('"Untouched ≥1 year"', '"Modified ≥1 year ago"')
s = s.replace('''        self.storage_summary = tk.StringVar''', '''        bar = self.toolbar(page)
        self.action(bar, "Save manifest", self.save_folder_manifest, width=155)
        self.action(bar, "Compare manifest", self.compare_folder_manifest, width=165)
        self.action(bar, "Folder footprint", self.show_folder_breakdown, width=160)
        self.storage_view = tk.StringVar(value="All files")
        picker = ttk.Combobox(bar, textvariable=self.storage_view, values=extended.STORAGE_VIEWS, state="readonly", width=25)
        picker.pack(side="left", padx=(8, 0))
        picker.bind("<<ComboboxSelected>>", self.apply_storage_view)
        self.storage_map = StorageMap(page, self, self.select_storage_tile)
        self.storage_map.pack(fill="x", padx=24, pady=(0, 12))
        self.storage_summary = tk.StringVar''')
s = s.replace('''            self.storagetable.set_rows(result["files"])''', '''            self.storage_view.set("All files")
            self.storagetable.set_rows(result["files"])
            self.storage_map.set_items(result["files"])''')
s = s.replace('''        self.storagetable.query.set("")''', '''        self.storage_view.set("All files")
        self.storagetable.set_rows(self.scan_result["files"])
        self.storagetable.query.set("")''')
p.write_text(s)
# Accurate modification-age name, not access-time claim.
p = Path('optimizer_extended.py')
s = p.read_text().replace('Untouched ≥1 year', 'Modified ≥1 year ago')
p.write_text(s)
# Existing mixin owns tile selection.
p = Path('deck_pages.py')
s = p.read_text().replace('''        self.storagetable.query.set("")''', '''        self.storage_view.set("All files")
        self.storagetable.set_rows(self.scan_result["files"])
        self.storagetable.query.set("")''')
p.write_text(s)
