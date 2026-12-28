"""Typography, colours and drawing primitives shared by the monitor windows."""

from __future__ import annotations

import tkinter as tk
import tkinter.font as tkfont
from collections.abc import Callable

from PIL import Image, ImageDraw, ImageTk

BG = "#0D1118"
CARD = "#161D27"
INSET = "#101620"
HOVER = "#273445"
BORDER = "#2A3544"
TRACK = "#2D394A"
TEXT = "#F3F7FC"
SOFT = "#D2DAE5"
MUTED = "#A2B1C4"
DIM = "#8C9DB3"
CYAN = "#58D7FA"
CPU = "#A5A6FF"
GPU = "#FFB975"
GREEN = "#62DFB1"
AMBER = "#FFC370"
RED = "#FF8793"
ACTIVE = "#204252"
STATE_COLORS = {"ok": GREEN, "warn": AMBER, "error": RED, "off": DIM}


def icon_image(name: str, size: int, color: str) -> Image.Image:
    """Small, pixel-scaled line icons, drawn on a common 24 unit grid."""
    k = size * 4 / 24
    img = Image.new("RGBA", (size * 4, size * 4))
    pen = ImageDraw.Draw(img)
    stroke = round(1.9 * k)

    def line(*coords: float) -> None:
        pen.line([round(v * k) for v in coords], fill=color, width=stroke, joint="curve")

    def rect(x: float, y: float, w: float, h: float, r: float = 1, solid: bool = False) -> None:
        pen.rounded_rectangle(
            (x * k, y * k, (x + w) * k, (y + h) * k),
            radius=r * k,
            outline=color,
            fill=color if solid else None,
            width=stroke,
        )

    if name == "power":
        line(1, 13, 6, 13, 9, 4, 14, 20, 17, 11, 23, 11)
    elif name == "battery":
        rect(1, 6, 19, 12, 3)
        rect(4.5, 9.5, 9, 5, 0.5, True)
        line(22, 10, 22, 14)
    elif name == "process":
        rect(3, 12, 3, 9, 1, True)
        rect(10, 3, 3, 18, 1, True)
        rect(17, 8, 3, 13, 1, True)
    elif name == "cpu":
        rect(4, 4, 16, 16, 3)
        rect(8, 8, 8, 8)
        for i in (8, 12, 16):
            line(i, 1, i, 4)
            line(i, 19, i, 23)
            line(1, i, 4, i)
            line(19, i, 23, i)
    elif name == "gpu":
        rect(1, 5, 22, 14, 2)
        for i in (7, 16.5):
            pen.ellipse(
                ((i - 3.5) * k, 8.5 * k, (i + 3.5) * k, 15.5 * k), outline=color, width=stroke
            )
        line(5, 21, 14, 21)
    elif name == "sources":
        for y in (3, 13):
            rect(2, y, 20, 8, 2)
            line(5, y + 4, 8, y + 4)
    elif name == "float":
        rect(1, 3, 22, 18, 3)
        rect(5, 7, 14, 4, 1, True)
    elif name == "copy":
        rect(8, 8, 13, 14, 2)
        line(5, 16, 3, 16, 3, 3, 16, 3, 16, 5)
    elif name == "folder":
        line(2, 18, 2, 4, 9, 4, 12, 7, 21, 7, 21, 10)
        line(2, 19, 5, 10, 22, 10, 19, 20, 2, 20)
    elif name == "close":
        line(5, 5, 19, 19)
        line(5, 19, 19, 5)
    elif name == "more":
        for x in (4, 12, 20):
            rect(x - 1.6, 10.4, 3.2, 3.2, 1.6, True)
    elif name == "grip":
        for x in (9, 15):
            for y in (5, 12, 19):
                rect(x - 1.5, y - 1.5, 3, 3, 1.5, True)
    elif name == "plug":
        line(8, 2, 8, 8)
        line(16, 2, 16, 8)
        line(4, 8, 20, 8, 19, 14, 16, 17, 8, 17, 5, 14, 4, 8)
        line(12, 17, 12, 23)
    return img.resize((size, size), Image.Resampling.LANCZOS)


class Theme:
    def __init__(self, root: tk.Tk, scale: float = 1.15) -> None:
        self.root = root
        self.scale = scale
        families = set(tkfont.families(root))
        self.family = next(
            (f for f in ("Microsoft YaHei UI", "Microsoft YaHei") if f in families), "Segoe UI"
        )
        self.digits = "Segoe UI Semibold" if "Segoe UI Semibold" in families else "Segoe UI"
        self._fonts: dict[tuple, tkfont.Font] = {}
        self._icons: dict[tuple, ImageTk.PhotoImage] = {}

    def s(self, px: float) -> int:
        return round(px * self.scale)

    def font(
        self, px: float = 13, weight: str = "normal", family: str | None = None
    ) -> tkfont.Font:
        key = (-max(9, self.s(px)), weight, family or self.family)
        if key not in self._fonts:
            self._fonts[key] = tkfont.Font(
                root=self.root, family=key[2], size=key[0], weight=weight
            )
        return self._fonts[key]

    def num(self, px: float, bold: bool = True) -> tkfont.Font:
        return self.font(px, family=self.digits if bold else "Segoe UI")

    def icon(self, name: str, px: float, color: str) -> ImageTk.PhotoImage:
        key = name, self.s(px), color
        if key not in self._icons:
            self._icons[key] = ImageTk.PhotoImage(icon_image(*key), master=self.root)
        return self._icons[key]


def ellipsis(text: str, font: tkfont.Font, width: float) -> str:
    if font.measure(text) <= width:
        return text
    low, high = 0, len(text)
    while high - low > 1:
        mid = (low + high) // 2
        if font.measure(text[:mid] + "…") <= width:
            low = mid
        else:
            high = mid
    return text[:low] + "…"


def round_box(
    c: tk.Canvas,
    x: float,
    y: float,
    w: float,
    h: float,
    r: float,
    fill: str,
    outline: str = "",
    **kwargs,
) -> int:
    r = min(r, w / 2, h / 2)
    return c.create_polygon(
        x + r,
        y,
        x + w - r,
        y,
        x + w,
        y,
        x + w,
        y + r,
        x + w,
        y + h - r,
        x + w,
        y + h,
        x + w - r,
        y + h,
        x + r,
        y + h,
        x,
        y + h,
        x,
        y + h - r,
        x,
        y + r,
        x,
        y,
        smooth=True,
        splinesteps=20,
        fill=fill,
        outline=outline,
        **kwargs,
    )


class Action(tk.Canvas):
    """Keyboard-operable toolbar action with explicit hover and focus states."""

    def __init__(
        self,
        parent: tk.Misc,
        theme: Theme,
        text: str,
        command: Callable,
        *,
        icon: str = "",
        width: int = 104,
        height: int = 36,
        bg: str = BG,
        quiet: bool = False,
        selected: bool = False,
        size: int = 13,
    ) -> None:
        self.theme = theme
        self.label = text
        self.icon_name = icon
        self.command = command
        self.quiet = quiet
        self.selected = selected
        self.size = size
        self.hover = False
        self.pressed = False
        super().__init__(
            parent,
            width=theme.s(width),
            height=theme.s(height),
            bg=bg,
            highlightthickness=0,
            bd=0,
            takefocus=True,
            cursor="hand2",
        )
        for key in ("<Configure>", "<FocusIn>", "<FocusOut>"):
            self.bind(key, self.paint)
        self.bind("<Enter>", lambda _: self._over(True))
        self.bind("<Leave>", lambda _: self._over(False))
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<ButtonRelease-1>", self._release)
        for key in ("<Return>", "<space>", "<KP_Enter>"):
            self.bind(key, self._activate)

    def _activate(self, _event) -> str:
        self.command()
        return "break"

    def _over(self, inside: bool) -> None:
        self.hover = inside
        self.paint()

    def _press(self, _event) -> None:
        self.pressed = True
        self.paint()

    def _release(self, event) -> None:
        activate = (
            self.pressed
            and 0 <= event.x < self.winfo_width()
            and 0 <= event.y < self.winfo_height()
        )
        self.pressed = False
        self.paint()
        if activate:
            self.command()

    def set(self, label: str, selected: bool = False) -> None:
        if (self.label, self.selected) != (label, selected):
            self.label, self.selected = label, selected
            self.paint()

    def paint(self, _event=None) -> None:
        self.delete("all")
        t = self.theme
        s = t.s
        w, h = self.winfo_width(), self.winfo_height()
        if w < 3 or h < 3:
            return
        fill = ACTIVE if self.selected else (self["bg"] if self.quiet else CARD)
        fg = CYAN if self.selected else (MUTED if self.quiet else SOFT)
        if self.hover:
            fg = TEXT
            fill = "#305668" if self.selected else HOVER
        if self.pressed:
            fill = TRACK
        edge = CYAN if self.focus_get() == self else ("" if self.quiet or self.selected else BORDER)
        round_box(self, 1, 1, w - 3, h - 3, s(8), fill, edge)
        font = t.font(self.size, "bold" if self.selected else "normal")
        pad = s(7) if self.icon_name and self.label else 0
        cx = w / 2
        if self.icon_name:
            img = t.icon(self.icon_name, 17, fg)
            self.create_image(cx - (font.measure(self.label) + pad) / 2, h / 2, image=img)
            cx += (img.width() + pad) / 2
        if self.label:
            self.create_text(cx, h / 2, text=self.label, font=font, fill=fg)


class Panel(tk.Canvas):
    """A resize-aware surface. Dimensions inside draw() are logical pixels."""

    def __init__(self, parent: tk.Misc, theme: Theme, **kwargs) -> None:
        super().__init__(parent, width=1, height=1, bg=BG, highlightthickness=0, bd=0, **kwargs)
        self.theme = theme
        self._job: str | None = None
        self.bind("<Configure>", lambda _: self.refresh())

    def refresh(self) -> None:
        if self._job is None:
            self._job = self.after_idle(self._redraw)

    def _redraw(self) -> None:
        self._job = None
        w, h = self.winfo_width(), self.winfo_height()
        if min(w, h) < 50:
            return
        self.delete("all")
        round_box(self, 1, 1, w - 3, h - 3, self.theme.s(16), CARD, BORDER)
        self.draw(w / self.theme.scale, h / self.theme.scale)

    def draw(self, w: float, h: float) -> None:
        raise NotImplementedError

    def label(
        self,
        x: float,
        y: float,
        text: str,
        *,
        size: float = 13,
        color: str = TEXT,
        bold: bool = False,
        numeric: bool = False,
        anchor: str = "w",
        limit: float | None = None,
        **kwargs,
    ) -> float:
        t = self.theme
        font = t.num(size, bold) if numeric else t.font(size, "bold" if bold else "normal")
        if limit is not None:
            text = ellipsis(text, font, t.s(limit))
        self.create_text(t.s(x), t.s(y), anchor=anchor, font=font, fill=color, text=text, **kwargs)
        return x + font.measure(text) / t.scale

    def icon(self, x: float, y: float, name: str, color: str = CYAN, size: int = 20) -> None:
        t = self.theme
        self.create_image(t.s(x), t.s(y), image=t.icon(name, size, color), anchor="w")

    def rule(self, x: float, y: float, x2: float, y2: float, color: str = BORDER) -> None:
        s = self.theme.s
        self.create_line(s(x), s(y), s(x2), s(y2), fill=color)

    def meter(self, x: float, y: float, w: float, h: float, pct: float | None, color: str) -> None:
        s = self.theme.s
        length = s(w)
        round_box(self, s(x), s(y), length, s(h), s(h / 2), TRACK)
        if pct is not None and pct > 0:
            round_box(
                self, s(x), s(y), max(1, round(length * min(100, pct) / 100)), s(h), s(h / 2), color
            )
