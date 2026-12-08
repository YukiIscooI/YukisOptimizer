"""Animation primitives shared by the UI and headless tests."""
import math


def mix(a, b, factor):
    factor = max(0, min(1, factor))
    av = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    bv = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * factor):02x}" for x, y in zip(av, bv))


def ease_out(progress):
    return 1 - (1 - max(0, min(1, progress))) ** 3


def rounded_points(x1, y1, x2, y2, radius=12):
    radius = max(0, min(radius, (x2 - x1) / 2, (y2 - y1) / 2))
    return (x1 + radius, y1, x2 - radius, y1, x2, y1,
            x2, y1 + radius, x2, y2 - radius, x2, y2,
            x2 - radius, y2, x1 + radius, y2, x1, y2,
            x1, y2 - radius, x1, y1 + radius, x1, y1)


def ripple_segments(width, height, x, y, radius, padding=2, corner=10):
    """Horizontal circle spans clipped to the inside of a rounded button."""
    if radius <= 0 or width <= padding * 2 or height <= padding * 2:
        return []
    corner = min(corner, (height - padding * 2) / 2, (width - padding * 2) / 2)
    spans = []
    top = max(padding, math.ceil(y - radius))
    bottom = min(height - padding, math.floor(y + radius))
    for row in range(top, bottom, 3):
        distance = row - y
        half = math.sqrt(max(0, radius * radius - distance * distance))
        inset = 0
        if row < padding + corner:
            dy = padding + corner - row
            inset = corner - math.sqrt(max(0, corner * corner - dy * dy))
        elif row > height - padding - corner:
            dy = row - (height - padding - corner)
            inset = corner - math.sqrt(max(0, corner * corner - dy * dy))
        left = max(padding + inset, x - half)
        right = min(width - padding - inset, x + half)
        if left < right:
            spans.append((left, row, right, row))
    return spans
