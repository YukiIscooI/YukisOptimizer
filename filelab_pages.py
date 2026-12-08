"""File fingerprints, comparison and ZIP metadata workspaces."""
import json
import tkinter as tk
from tkinter import filedialog, ttk

import optimizer_filelab as filelab
from deck_widgets import CYAN, MONO


class FileLabPages:
    def file_lab_page(self):
        page = self.pages["File lab"]
        self.heading(page, "Know exactly what you downloaded.",
                     "SHA-256, SHA-512 and BLAKE2b fingerprints; compare two captured files. Files are read, never executed. Limit: 512 MiB each.")
        self.file_slots = {"A": None, "B": None}
        self.file_labels = {}
        for slot in ("A", "B"):
            bar = self.toolbar(page)
            self.action(bar, f"Choose file {slot}", lambda s=slot: self.choose_fingerprint(s), accent=slot == "A", width=165)
            label = tk.StringVar(value="No file selected")
            ttk.Label(bar, textvariable=label, style="Muted.TLabel", wraplength=500).pack(side="left", padx=10)
            self.file_labels[slot] = label
        bar = self.toolbar(page)
        self.action(bar, "Compare A ↔ B", self.compare_files, width=175)
        self.action(bar, "Copy fingerprints", lambda: self.copy(self.file_text.get("1.0", "end-1c")), width=180)
        self.action(bar, "Export fingerprints", self.export_fingerprints, width=190)
        self.file_status = tk.StringVar(value="Select either file to inspect it; select both to compare.")
        ttk.Label(page, textvariable=self.file_status, foreground=CYAN, font=(MONO, 10), wraplength=760).pack(anchor="w", padx=24, pady=(0, 12))
        self.file_text = self.text_box(page)
        self.set_text(self.file_text, "Fingerprints will appear here. A matching fingerprint is not a malware scan or proof of origin.")

    def choose_fingerprint(self, slot):
        if self.busy:
            self.toast("Let the current operation finish first")
            return
        filename = filedialog.askopenfilename(parent=self.root, title=f"Choose file {slot} to fingerprint")
        if filename:
            self.task(f"Reading file {slot} fingerprints…", lambda: filelab.fingerprint_file(filename),
                      lambda result: self.record_fingerprint(slot, result))

    def record_fingerprint(self, slot, result):
        self.file_slots[slot] = result
        self.file_labels[slot].set(f"{self.human(result['size'])}  /  {result['path']}")
        self.file_status.set(f"File {slot} fingerprint captured • compare again if either file changes")
        self.set_text(self.file_text, json.dumps(self.file_slots, indent=2, ensure_ascii=False))

    def compare_files(self):
        if not all(self.file_slots.values()):
            self.toast("Choose both files first")
            return
        result = filelab.compare_fingerprints(self.file_slots["A"], self.file_slots["B"])
        self.file_status.set("MATCH / same captured content" if result["same_content"] else "DIFFERENT / captured content differs")
        self.set_text(self.file_text, json.dumps({"comparison": result, "fingerprints": self.file_slots}, indent=2, ensure_ascii=False))

    def export_fingerprints(self):
        if any(self.file_slots.values()):
            self.save_json({"schema": 1, "files": self.file_slots}, "file-fingerprints")
        else:
            self.toast("Capture a fingerprint first")

    def archive_page(self):
        page = self.pages["Archive lens"]
        self.heading(page, "Look inside. Don't unpack.",
                     "ZIP entry sizes, compression ratios, encrypted entries and suspicious paths. Metadata-only inspection; no extraction or malware check. Max 128 MiB / 5,000 entries.")
        bar = self.toolbar(page)
        self.action(bar, "Choose ZIP", self.choose_archive, accent=True, width=150)
        self.action(bar, "Inspect selected", lambda: self.inspect(self.archive_table), width=170)
        self.action(bar, "Export entries", lambda: self.export_table(self.archive_table, "zip-entries"), width=170)
        self.archive_status = tk.StringVar(value="Select a ZIP archive to see its contents.")
        ttk.Label(page, textvariable=self.archive_status, style="Muted.TLabel", wraplength=760).pack(anchor="w", padx=24, pady=(0, 12))
        self.archive_table = self.make_table(page, [("name", "Entry", 350), ("size", "Expanded bytes", 135),
            ("compressed", "Packed bytes", 135), ("ratio", "Ratio ×", 90), ("status", "Metadata flags", 230)])
        self.archive_table.tree.bind("<Double-Button-1>", lambda e: self.inspect(self.archive_table))

    def choose_archive(self):
        if self.busy:
            self.toast("Let the current operation finish first")
            return
        filename = filedialog.askopenfilename(parent=self.root, title="Inspect ZIP metadata", filetypes=[("ZIP archive", "*.zip"), ("All files", "*")])
        if filename:
            self.task("Reading ZIP metadata…", lambda: filelab.inspect_zip(filename), self.record_archive)

    def record_archive(self, result):
        self.archive_table.set_rows(result["entries"])
        flagged = sum(row["status"] != "No listed warning" for row in result["entries"])
        self.archive_status.set(f"{len(result['entries']):,} entries / {self.human(result['expanded_bytes'])} expanded / {flagged} flagged • No files extracted")
