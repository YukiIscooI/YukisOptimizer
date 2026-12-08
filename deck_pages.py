"""Control-deck workspaces, kept separate from the core maintenance UI."""
import json
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import optimizer_lab as lab
from deck_widgets import BG, PANEL, CARD, LINE, TEXT, MUTED, ACCENT, CYAN, FONT, MONO, LaunchTile


class DeckPages:
    human = staticmethod(__import__("yukis_optimizer").human)

    def workflows_page(self):
        page = self.pages["Workflows"]
        self.heading(page, "One workflow. A clear trail.", "Repeatable diagnostics with live step status. These workflows inspect; they never uninstall or delete.")
        grid = ttk.Frame(page)
        grid.pack(fill="x", padx=24, pady=(0, 16))
        for index, (name, spec) in enumerate(lab.WORKFLOWS.items()):
            tile = LaunchTile(grid, self, f"0{index + 1}", name, spec["description"], "Run workflow →",
                              lambda n=name: self.run_deck_workflow(n), tint=ACCENT if index % 2 == 0 else CYAN)
            tile.grid(row=index // 2, column=index % 2, sticky="nsew", padx=(0, 10), pady=(0, 10))
            grid.columnconfigure(index % 2, weight=1, uniform="workflow")
        self.workflow_state = tk.StringVar(value="Choose a workflow to begin")
        ttk.Label(page, textvariable=self.workflow_state, font=(MONO, 10), foreground=CYAN).pack(anchor="w", padx=24, pady=(0, 8))
        self.workflow_steps = ttk.Treeview(page, columns=("step", "state"), show="headings", height=5)
        self.workflow_steps.heading("step", text="Step")
        self.workflow_steps.heading("state", text="Status")
        self.workflow_steps.column("state", width=110)
        self.workflow_steps.pack(fill="x", padx=24, pady=(0, 12))
        bar = self.toolbar(page)
        self.action(bar, "Inspect result", self.inspect_workflow, width=160)
        self.action(bar, "Export result", self.export_workflow, width=160)
        self.workflow_result = None

    def run_deck_workflow(self, name):
        if self.busy:
            self.toast("Let the current operation finish first")
            return
        self.show_page("Workflows")
        self.workflow_steps.delete(*self.workflow_steps.get_children())
        for i, step in enumerate(lab.WORKFLOWS[name]["steps"]):
            self.workflow_steps.insert("", "end", iid=str(i), values=(step, "Queued"))
        self.workflow_result = None
        self.workflow_state.set(name + " / running")
        def progress(index, step, state):
            self.events.put(("workflow_progress", None, (index, step, state), None))
        def done(result):
            self.workflow_result = result
            failures = sum(x["status"] == "Error" for x in result["steps"])
            self.workflow_state.set(f"{name} / complete • {failures} step errors")
            self.toast("Workflow complete; inspect the results")
        self.task("Running " + name + "…", lambda: lab.run_workflow(name, progress), done)

    def inspect_workflow(self):
        if self.workflow_result is None:
            self.toast("Run a workflow first")
            return
        self.detail("Workflow results", json.dumps(self.workflow_result, indent=2, ensure_ascii=False))

    def export_workflow(self):
        if self.workflow_result is None:
            self.toast("Run a workflow first")
            return
        self.save_json(self.workflow_result, "workflow-result")

    def benchmark_page(self):
        page = self.pages["Benchmarks"]
        self.heading(page, "Numbers, not boost promises.", "Short, bounded probes. Save a baseline and repeat under the same workload; no made-up overall score.")
        bar = self.toolbar(page)
        self.action(bar, "CPU / SHA-256", self.bench_cpu, accent=True, width=170)
        self.action(bar, "Disk / 16 MiB", self.bench_disk, width=170)
        self.action(bar, "Export session", self.export_benchmarks, width=180)
        self.bench_note = tk.StringVar(value="CPU: one worker for ~1 second. Disk: explicit folder choice, one temporary 16 MiB file.")
        ttk.Label(page, textvariable=self.bench_note, style="Muted.TLabel", wraplength=760).pack(anchor="w", padx=24, pady=(0, 12))
        self.bench_chart = tk.Canvas(page, bg=BG, height=180, highlightthickness=1, highlightbackground=LINE)
        self.bench_chart.pack(fill="x", padx=24, pady=(0, 12))
        self.bench_chart.bind("<Configure>", lambda e: self.draw_benchmark())
        self.benchmark_results = []
        self.bench_table = self.make_table(page, [("time", "UTC time", 200), ("kind", "Probe", 210),
                                                  ("value", "Primary throughput", 200), ("delta", "vs first probe", 150)])
        bar = self.toolbar(page)
        self.action(bar, "Inspect selected", lambda: self.inspect(self.bench_table), width=170)
        self.action(bar, "Export table", lambda: self.export_table(self.bench_table, "benchmark-table"), width=160)
        self.draw_benchmark()

    def bench_cpu(self):
        self.task("Running a bounded single-worker CPU probe…", lab.cpu_benchmark, self.record_benchmark)

    def bench_disk(self):
        if self.busy:
            return
        if not messagebox.askokcancel("Disk probe", "Writes and removes its own 16 MiB temporary file. Reads may hit OS cache. Continue?", parent=self.root):
            return
        name = filedialog.askdirectory(parent=self.root, title="Choose the disk-probe directory")
        if name:
            self.task("Writing, syncing and reading a 16 MiB temporary file…", lambda: lab.disk_benchmark(name), self.record_benchmark)

    def record_benchmark(self, result):
        self.benchmark_results.append(result)
        self.benchmark_results = self.benchmark_results[-100:]
        rows, first = [], {}
        for entry in self.benchmark_results:
            key = (entry["kind"], entry.get("directory", ""))
            value = entry.get("mib_per_second", entry.get("write_mib_s", 0))
            baseline = first.setdefault(key, value)
            delta = f"{(value / baseline - 1) * 100:+.1f}%" if baseline else "—"
            rows.append({"time": entry["time"], "kind": entry["kind"], "value": f"{value:,.1f} MiB/s", "delta": delta, "details": entry})
        self.bench_table.set_rows(rows)
        self.bench_note.set(result["note"])
        self.draw_benchmark()
        self.toast("Probe complete • result added to this session")

    def draw_benchmark(self):
        canvas = self.bench_chart
        canvas.delete("all")
        w, h = canvas.winfo_width(), canvas.winfo_height()
        entries = self.benchmark_results
        if not entries:
            canvas.create_text(w / 2, h / 2, text="Run a probe to build a measured session history", fill=MUTED, font=(FONT, 12))
            return
        last = entries[-1]
        samples = last.get("samples") or [last["write_mib_s"], last["read_mib_s"]]
        maximum = max(samples or [1]) or 1
        canvas.create_text(16, 14, anchor="nw", text=last["kind"] + " / MiB·s⁻¹", fill=MUTED, font=(MONO, 9))
        step = (w - 40) / max(1, len(samples))
        for i, value in enumerate(samples):
            x = 20 + i * step
            y = h - 22 - value / maximum * (h - 64)
            canvas.create_rectangle(x + 2, y, x + step - 3, h - 22, fill=ACCENT if i % 2 == 0 else CYAN, outline="")
        if "write_mib_s" in last:
            canvas.create_text(w / 2, h - 10, text="WRITE + FSYNC                         READ (CACHE-AFFECTED)", fill=MUTED, font=(MONO, 8))

    def export_benchmarks(self):
        if not self.benchmark_results:
            self.toast("Run a probe first")
            return
        self.save_json({"schema": 1, "results": self.benchmark_results}, "benchmark-session")

    def capabilities_page(self):
        page = self.pages["Capabilities"]
        self.heading(page, "What this machine actually supports.", "Detect the local tools behind each platform feature. Missing dependencies are shown, not silently simulated.")
        bar = self.toolbar(page)
        self.action(bar, "Detect tools", lambda: self.task("Detecting local dependencies…", lab.capability_inventory, self.cap_table.set_rows), accent=True, width=165)
        self.action(bar, "Export inventory", lambda: self.export_table(self.cap_table, "capabilities"), width=175)
        self.cap_table = self.make_table(page, [("name", "Dependency", 170), ("status", "Status", 120),
                                                ("use", "Used for", 240), ("path", "Resolved path", 300)])

    def make_table(self, page, columns):
        from optimizer_ui import DataTable
        table = DataTable(page, columns)
        table.pack(fill="both", expand=True, padx=24, pady=(0, 14))
        return table

    def save_json(self, result, name):
        filename = filedialog.asksaveasfilename(parent=self.root, initialfile=name + ".json", defaultextension=".json", filetypes=[("JSON", "*.json")])
        if filename:
            try:
                Path(filename).write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
                self.toast("Exported locally • includes paths or host metadata")
            except OSError as exc:
                messagebox.showerror("Export error", str(exc), parent=self.root)

    def save_folder_manifest(self):
        if not self.scan_result:
            self.toast("Scan a folder first")
            return
        self.save_json(lab.make_manifest(self.scan_result), "folder-manifest")

    def compare_folder_manifest(self):
        if not self.scan_result or self.busy:
            self.toast("Scan the current folder first")
            return
        filename = filedialog.askopenfilename(parent=self.root, title="Choose the earlier folder manifest", filetypes=[("JSON", "*.json")])
        if filename:
            current = lab.make_manifest(self.scan_result)
            self.task("Comparing folder metadata…", lambda: lab.compare_manifests(lab.load_manifest(filename), current),
                      lambda result: self.detail("Folder changes", json.dumps(result, indent=2, ensure_ascii=False)))

    def select_storage_tile(self, item):
        if item.get("aggregate"):
            self.toast("This tile groups smaller files; inspect the table for details")
            return
        self.storage_view.set("All files")
        self.storagetable.set_rows(self.scan_result["files"])
        self.storagetable.query.set("")
        for index, row in enumerate(self.storagetable.rows):
            if row["path"] == item["path"]:
                iid = str(index)
                self.storagetable.tree.selection_set(iid)
                self.storagetable.tree.see(iid)
                self.status.set(item["path"])
                break
