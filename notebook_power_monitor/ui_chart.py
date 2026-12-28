"""Time-scaled, gap-aware power traces with a sample inspector."""

from __future__ import annotations

import math
import tkinter as tk

from PIL import Image, ImageColor, ImageDraw, ImageTk

from .readings import Point, Window, watts
from .ui_theme import BORDER, CARD, CPU, CYAN, DIM, GPU, INSET, MUTED, SOFT, TEXT, Theme, round_box
from .util import fmt_clock

COLORS = (CYAN, CPU, GPU)


def axis_step(peak: float) -> float:
    """Use four intervals with a readable 1 / 1.5 / 2 / 2.5 / 3 / 4 / 5 / 6 / 8 step."""
    target = max(1, peak * 1.04 / 4)
    base = 10 ** math.floor(math.log10(target))
    return next(
        step * base for step in (1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10) if step * base >= target
    )


def segments(points: list[Point], index: int, gap: float) -> list[list[tuple[float, float]]]:
    runs = []
    current = []
    for point in points:
        value = point.values[index]
        if value is None or (current and point.time - current[-1][0] > gap):
            if current:
                runs.append(current)
            current = []
        if value is not None:
            current.append((point.time, value))
    if current:
        runs.append(current)
    return runs


class Chart(tk.Canvas):
    def __init__(self, parent: tk.Misc, theme: Theme) -> None:
        super().__init__(
            parent,
            bg=CARD,
            width=1,
            height=1,
            highlightthickness=0,
            bd=0,
            cursor="crosshair",
            takefocus=True,
        )
        self.theme = theme
        self.data = Window(90, [], None, None)
        self.names = ("合计", "CPU", "GPU")
        self._plot: ImageTk.PhotoImage | None = None
        self._selected: float | None = None
        self._mouse: int | None = None
        self._job = None
        self._xs: list[int] = []
        self._status = ""
        self._base = None
        self._shaded = None
        self._base_key = None
        self._gap = 2.5
        self.bind("<Configure>", lambda _: self.schedule())
        self.bind("<Motion>", self._motion)
        self.bind("<Button-1>", self._motion)
        self.bind("<Leave>", lambda _: self._clear())
        self.bind("<FocusOut>", lambda _: self._clear())
        self.bind("<FocusIn>", lambda _: self._key(0))
        self.bind("<Left>", lambda _: self._key(-1))
        self.bind("<Right>", lambda _: self._key(1))
        self.bind("<Escape>", lambda _: self._clear())

    def show(self, data: Window, label: str, status: str, interval: float) -> None:
        self.data = data
        self.names = (label, "CPU", "GPU")
        self._gap = max(1.5, interval * 2.4)
        self._status = status
        self.schedule()

    def schedule(self) -> None:
        if self._job is None:
            self._job = self.after_idle(self._draw)

    def _key(self, direction: int) -> str:
        if self.data.points:
            self._mouse = None
            points = self.data.points
            index = next(
                (i for i, p in enumerate(points) if p.time == self._selected), len(points) - 1
            )
            self._selected = points[max(0, min(len(points) - 1, index + direction))].time
            self._inspect()
        return "break"

    def _clear(self) -> None:
        self._selected, self._mouse = None, None
        self.delete("tip")

    def _motion(self, event) -> None:
        self._mouse = event.x
        self._selected = None
        self._inspect()

    def _inspect(self) -> None:
        self.delete("tip")
        points = self.data.points
        if not points or len(points) != len(self._xs):
            return
        if self._mouse is not None:
            index = min(range(len(points)), key=lambda i: abs(self._xs[i] - self._mouse))
            if abs(self._xs[index] - self._mouse) > max(self.theme.s(18), self._step_px):
                return
        elif self._selected is not None:
            index = next((i for i, p in enumerate(points) if p.time == self._selected), 0)
            self._selected = points[index].time
        else:
            return
        t = self.theme
        s = t.s
        x = self._xs[index]
        point = points[index]
        self.create_line(x, self._top, x, self._bottom, fill=MUTED, dash=(3, 4), tags="tip")
        for val, color in zip(point.values, COLORS, strict=True):
            if val is None:
                continue
            y = self._bottom - round(val * self._y_scale)
            r = s(4)
            self.create_oval(
                x - r, y - r, x + r, y + r, fill=color, outline=CARD, width=2, tags="tip"
            )
        width, height = s(171), s(111)
        left = x + s(14) if x + width + s(14) < self.winfo_width() else x - width - s(14)
        top = max(1, min(self._top + s(2), self.winfo_height() - height - 2))
        round_box(self, left, top, width, height, s(9), INSET, "#40526A", tags="tip")
        self.create_text(
            left + s(13),
            top + s(18),
            text=fmt_clock(point.time),
            fill=TEXT,
            font=t.num(13),
            anchor="w",
            tags="tip",
        )
        for i, (name, value, color) in enumerate(
            zip(self.names, point.values, COLORS, strict=True)
        ):
            y = top + s(43 + 23 * i)
            self.create_text(
                left + s(13), y, text=name, fill=color, font=t.font(12), anchor="w", tags="tip"
            )
            self.create_text(
                left + width - s(12),
                y,
                text=watts(value),
                fill=SOFT,
                font=t.num(13),
                anchor="e",
                tags="tip",
            )

    def _draw(self) -> None:
        self._job = None
        t = self.theme
        s = t.s
        width, height = self.winfo_width(), self.winfo_height()
        if width < s(150) or height < s(80):
            return
        self.delete("all")
        points = self.data.points
        values = [v for p in points for v in p.values if v is not None]
        self._xs = []
        if not values:
            self.create_text(
                width // 2,
                height // 2,
                text=self._status or "等待功耗读数",
                font=t.font(14),
                fill=MUTED,
            )
            return
        end = points[-1].time
        age = end - points[0].time
        # Fill the chart as samples arrive. Avoid stretching a second of data
        # over the entire selected period at launch.
        span = next(n for n in (10, 30, 60, 90, 180, 300) if n >= min(age, self.data.seconds))
        span = min(span, self.data.seconds)
        left, right = s(39), width - s(9)
        self._top, self._bottom = s(12), height - s(31)
        w, h = right - left, self._bottom - self._top
        step = axis_step(max(values))
        self._y_scale = h / (4 * step)
        self._step_px = w / span * self._gap / 2

        def xpos(stamp: float) -> int:
            return right - round(w * (end - stamp) / span)

        self._xs = [xpos(p.time) for p in points]
        for i in range(5):
            y = self._bottom - round(h * i / 4)
            self.create_text(
                left - s(10), y, text=f"{i * step:g}", anchor="e", fill=DIM, font=t.num(12, False)
            )

        ticks = 5 if span in (10, 300) else 6
        if w < s(510) and ticks == 6:
            ticks = 3
        for i in range(ticks + 1):
            x = right - round(w * i / ticks)
            sec = round(span * i / ticks)
            label = f"−{sec // 60} 分" if span == 300 else f"−{sec} 秒"
            if i == 0:
                label = "现在"
            self.create_text(
                x,
                height - s(10),
                text=label,
                font=t.font(11.5),
                fill=MUTED,
                anchor="e" if not i else ("w" if i == ticks else "center"),
            )

        pad = s(6)
        size = (w + 2 * pad, h + 2 * pad)
        self._grid(size, pad, w, h, ticks)
        # Only the 8-bit masks are supersampled. Rasterise all runs of a
        # colour into one mask, even when many readings have dropped out.
        factor = 3 if w * h < 450000 else 2
        big_size = (size[0] * factor, size[1] * factor)
        image = self._base.copy()
        for index, color in enumerate(COLORS):
            runs = segments(points, index, self._gap)
            if not runs:
                continue
            mask = Image.new("L", big_size)
            pen = ImageDraw.Draw(mask)
            fill = Image.new("L", size) if index == 0 else None
            for run in runs:
                coords = [
                    (xpos(stamp) - left + pad, pad + h - value * self._y_scale)
                    for stamp, value in run
                ]
                if len(coords) > 1:
                    if fill is not None:
                        ImageDraw.Draw(fill).polygon(
                            [*coords, (coords[-1][0], h + pad), (coords[0][0], h + pad)], fill=255
                        )
                    pen.line(
                        [(x * factor, round(y * factor)) for x, y in coords],
                        fill=255,
                        width=round((2.4 if not index else 1.8) * t.scale * factor),
                        joint="curve",
                    )
                if run[-1][0] == end or len(coords) == 1:
                    x, y = coords[-1]
                    x, y = x * factor, round(y * factor)
                    radius = round((4 if run[-1][0] == end else 1.5) * t.scale * factor)
                    pen.ellipse((x - radius, y - radius, x + radius, y + radius), fill=255)
            if fill is not None:
                image.paste(self._shaded, mask=fill)
            image.paste(color, (0, 0, *size), mask.reduce(factor))
        if self._plot and (self._plot.width(), self._plot.height()) == size:
            self._plot.paste(image)
        else:
            self._plot = ImageTk.PhotoImage(image, master=self)
        self.create_image(left - pad, self._top - pad, anchor="nw", image=self._plot)
        self._inspect()

    def _grid(self, size: tuple[int, int], pad: int, w: int, h: int, ticks: int) -> None:
        key = size, ticks, pad
        if self._base_key == key:
            return
        grid = Image.new("RGB", size, CARD)
        pen = ImageDraw.Draw(grid)
        for i in range(5):
            y = pad + h - round(h * i / 4)
            pen.line((pad, y, pad + w, y), fill=BORDER)
        for i in range(1, ticks):
            x = pad + w - round(w * i / ticks)
            for y in range(pad, h + pad - 1, 7):
                pen.line((x, y, x, y + 1), fill=BORDER)
        fade = Image.new("L", (1, size[1]))
        fade.putdata([round(64 * (1 - y / size[1]) ** 1.4) for y in range(size[1])])
        shaded = grid.copy()
        shaded.paste(
            ImageColor.getrgb(CYAN), (0, 0, *size), fade.resize(size, Image.Resampling.NEAREST)
        )
        self._base_key, self._base, self._shaded = key, grid, shaded
