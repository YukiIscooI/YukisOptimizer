"""Scrollable workspaces sized to the desktop instead of a fixed tall window."""
import tkinter as tk
from tkinter import ttk

from deck_widgets import PANEL


class ScrollWorkspace(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent)
        self.canvas = tk.Canvas(self, bg=PANEL, highlightthickness=0)
        self.scroll = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.scroll.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.canvas.configure(yscrollcommand=self.scroll.set)
        self.page = ttk.Frame(self.canvas)
        self.window = self.canvas.create_window(0, 0, window=self.page, anchor="nw")
        self.page.bind("<Configure>", self.resize)
        self.canvas.bind("<Configure>", self.resize)
        root = self.winfo_toplevel()
        for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            root.bind(sequence, self.wheel, add="+")

    def resize(self, event=None):
        width = max(1, self.canvas.winfo_width())
        height = max(self.canvas.winfo_height(), self.page.winfo_reqheight())
        self.canvas.itemconfigure(self.window, width=width, height=height)
        self.canvas.configure(scrollregion=(0, 0, width, height))

    def wheel(self, event):
        if not self.winfo_ismapped():
            return
        node = event.widget
        # Tables, entries and text viewers retain their own scroll behavior.
        if node.winfo_class() in ("Treeview", "Text", "Listbox", "TCombobox", "TSpinbox", "TEntry"):
            return
        while node is not None and node is not self:
            node = getattr(node, "master", None)
        if node is None:
            return
        direction = -1 if getattr(event, "num", None) == 4 or getattr(event, "delta", 0) > 0 else 1
        self.canvas.yview_scroll(direction * 3, "units")
        return "break"
