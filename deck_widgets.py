"""Ember visual language: charcoal, warm ivory, vermilion and acid-lime."""
import math
import platform
import time
import tkinter as tk

from ui_effects import mix, rounded_points

BG = "#0c0c0d"
PANEL = "#121214"
CARD = "#1b1b1e"
LINE = "#323235"
TEXT = "#f1eee7"
MUTED = "#a5a29b"
ACCENT = "#ff6940"
CYAN = "#cfef73"  # Secondary accent retained under the existing public name.
DANGER = "#ff7287"
FONT = "Segoe UI" if platform.system() == "Windows" else "DejaVu Sans"
MONO = "Consolas" if platform.system() == "Windows" else "DejaVu Sans Mono"


class ReactorBanner(tk.Canvas):
    """Decorative orbit, explicitly not telemetry. Only animate on the home page."""
    def __init__(self, parent, app):
        super().__init__(parent, bg=BG, height=156, highlightthickness=0)
        self.app = app
        self.phase = 0
        self.timer = None
        self.bind("<Configure>", lambda e: self.draw())
        self.bind("<Destroy>", self.stop)
        self.tick()

    def stop(self, event=None):
        if event is None or event.widget is self:
            if self.timer:
                self.after_cancel(self.timer)
                self.timer = None

    def tick(self):
        self.timer = None
        if self.app.closed:
            return
        if self.app.current == "Dashboard":
            if self.app.settings["animations"]:
                self.phase += 0.012
            self.draw()
        self.timer = self.after(50 if self.app.current == "Dashboard" and self.app.settings["animations"] else 500, self.tick)

    def draw(self):
        self.delete("all")
        w = max(2, self.winfo_width())
        h = max(2, self.winfo_height())
        self.create_polygon(*rounded_points(1, 1, w - 1, h - 1, 18), smooth=True, fill=CARD, outline=LINE)
        # Narrow warm light falloff on the left, rather than a solid accent panel.
        for i in range(28):
            self.create_line(14 + i, 18, 14 + i, h - 18, fill=mix(CARD, ACCENT, 0.35 * (1 - i / 28)**2))
        self.create_text(58, 30, anchor="w", text="Y / CONTROL DECK       •       EMBER 3.0", fill=ACCENT, font=(MONO, 9, "bold"))
        self.create_text(58, 72, anchor="w", text="YOUR MACHINE. RECLAIMED.", fill=TEXT, font=(FONT, 23, "bold"))
        self.create_text(58, 114, anchor="w", text="Track the load. Find the waste. Make the call.", fill=MUTED, font=(FONT, 11))
        if w < 750:
            return
        cx, cy = w - 120, h / 2
        for offset in range(-80, 81, 20):
            self.create_line(cx - 80, cy + offset, cx + 80, cy + offset, fill=mix(CARD, LINE, 0.45))
            self.create_line(cx + offset, cy - 70, cx + offset, cy + 70, fill=mix(CARD, LINE, 0.45))
        for radius, color in ((56, LINE), (42, ACCENT), (27, LINE)):
            self.create_oval(cx - radius, cy - radius, cx + radius, cy + radius, outline=color, width=1)
        for i in range(12):
            angle = i * math.tau / 12
            self.create_line(cx + 61 * math.cos(angle), cy + 61 * math.sin(angle),
                             cx + 65 * math.cos(angle), cy + 65 * math.sin(angle), fill=MUTED)
        for radius, offset, color in ((56, 0, ACCENT), (42, 2.5, CYAN)):
            angle = self.phase + offset
            x, y = cx + radius * math.cos(angle), cy + radius * math.sin(angle)
            self.create_oval(x - 4, y - 4, x + 4, y + 4, fill=color, outline=BG)
        self.create_arc(cx - 56, cy - 56, cx + 56, cy + 56,
                        start=math.degrees(self.phase), extent=64, style="arc", outline=ACCENT, width=3)
        self.create_arc(cx - 42, cy - 42, cx + 42, cy + 42,
                        start=-math.degrees(self.phase) + 120, extent=90, style="arc", outline=CYAN, width=2)
        self.create_text(cx, cy, text="Y", fill=TEXT, font=(FONT, 26, "bold"))


class LaunchTile(tk.Frame):
    def __init__(self, parent, app, index, title, description, button, command, tint=ACCENT):
        super().__init__(parent, bg=CARD, highlightbackground=LINE, highlightthickness=1)
        strip = tk.Frame(self, bg=tint, height=2)
        strip.pack(fill="x")
        head = tk.Frame(self, bg=CARD)
        head.pack(fill="x", padx=16, pady=(12, 6))
        tk.Label(head, text=index, bg=CARD, fg=tint, font=(MONO, 10, "bold")).pack(side="left", padx=(0, 10))
        tk.Label(head, text=title, bg=CARD, fg=TEXT, font=(FONT, 12, "bold")).pack(side="left")
        desc = tk.Label(self, text=description, bg=CARD, fg=MUTED, font=(FONT, 9),
                        anchor="w", justify="left", wraplength=250)
        desc.pack(fill="x", padx=16, pady=(0, 10))
        self.bind("<Configure>", lambda e: desc.configure(wraplength=max(80, e.width - 32)))
        app.button(self, button, command, width=190, accent=True).pack(fill="x", padx=14, pady=(0, 12))


def storage_rectangles(items, width, height, limit=24):
    """Weighted recursive bisection. Positive-area tiles cover the map exactly."""
    positive = [x for x in items if x.get("size", 0) > 0]
    positive.sort(key=lambda x: x["size"], reverse=True)
    display = positive[:limit]
    if len(positive) > limit:
        display += [{"path": f"Other {len(positive) - limit:,} files", "size": sum(x["size"] for x in positive[limit:]), "aggregate": True}]
    result = []
    def split(rows, x, y, w, h):
        if not rows:
            return
        if len(rows) == 1:
            result.append({"item": rows[0], "rect": (x, y, x + w, y + h)})
            return
        total = sum(r["size"] for r in rows)
        subtotal, cut = 0, 1
        for i, row in enumerate(rows[:-1]):
            subtotal += row["size"]
            cut = i + 1
            if subtotal >= total / 2:
                break
        fraction = subtotal / total
        if w >= h:
            split(rows[:cut], x, y, w * fraction, h)
            split(rows[cut:], x + w * fraction, y, w * (1 - fraction), h)
        else:
            split(rows[:cut], x, y, w, h * fraction)
            split(rows[cut:], x, y + h * fraction, w, h * (1 - fraction))
    if width > 0 and height > 0:
        split(display, 0, 0, width, height)
    return result


class StorageMap(tk.Canvas):
    def __init__(self, parent, app, selected):
        super().__init__(parent, bg=BG, height=176, highlightthickness=1, highlightbackground=LINE, cursor="hand2")
        self.app, self.selected = app, selected
        self.items, self.rectangles = [], []
        self.hovered = None
        self.bind("<Configure>", lambda e: self.draw())
        self.bind("<Motion>", self.motion)
        self.bind("<Leave>", lambda e: self.set_hover(None))
        self.bind("<Button-1>", self.click)

    def set_items(self, items):
        self.items = list(items)
        self.hovered = None
        self.draw()

    def set_hover(self, value):
        if value != self.hovered:
            self.hovered = value
            self.draw()

    def at(self, x, y):
        for index, tile in enumerate(self.rectangles):
            left, top, right, bottom = tile["rect"]
            if left <= x < right and top <= y < bottom:
                return index
        return None

    def motion(self, event):
        index = self.at(event.x, event.y)
        self.set_hover(index)
        if index is not None:
            item = self.rectangles[index]["item"]
            self.app.status.set(f"{self.app.human(item['size'])}  •  {item['path']}")

    def click(self, event):
        index = self.at(event.x, event.y)
        if index is not None:
            self.selected(self.rectangles[index]["item"])

    def draw(self):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        self.rectangles = storage_rectangles(self.items, w, h)
        if not self.rectangles:
            self.create_text(w / 2, h / 2, text="Choose a folder to reveal its storage footprint", fill=MUTED, font=(FONT, 11))
            return
        palette = ("#522d25", "#343e29", "#48372a", "#3b303e", "#313e3b", "#484228")
        for i, tile in enumerate(self.rectangles):
            x1, y1, x2, y2 = tile["rect"]
            color = palette[i % len(palette)]
            active = i == self.hovered
            self.create_rectangle(x1 + 1, y1 + 1, x2 - 1, y2 - 1, fill=mix(color, ACCENT, 0.22) if active else color,
                                  outline=ACCENT if active else LINE)
            if x2 - x1 > 82 and y2 - y1 > 42:
                from pathlib import Path
                name = Path(tile["item"]["path"]).name
                chars = max(4, int((x2 - x1 - 16) / 7))
                name = name if len(name) <= chars else name[:chars - 1] + "…"
                self.create_text(x1 + 10, y1 + 13, text=name, anchor="nw", fill=TEXT, font=(FONT, 9, "bold"))
                self.create_text(x1 + 10, y1 + 33, text=self.app.human(tile["item"]["size"]), anchor="nw", fill=MUTED, font=(MONO, 8))
