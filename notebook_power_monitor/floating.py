"""Borderless always-on-top floating bar."""

from __future__ import annotations

import ctypes
import tkinter as tk
from typing import Any

from .models import Snapshot
from .placement import fit, work_area
from .readings import compact_battery, power_title, watts
from .ui_theme import (
    BORDER,
    CARD,
    CPU,
    CYAN,
    DIM,
    GPU,
    GREEN,
    INSET,
    MUTED,
    RED,
    SOFT,
    TEXT,
    Action,
    Theme,
)
from .util import fmt_pct

GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_APPWINDOW = 0x00040000
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_FRAMECHANGED = 0x0020


class FloatingBar:
    BASE_W = 596
    BASE_H = 62

    def __init__(self, app: Any, root: tk.Tk, theme: Theme) -> None:
        self.app = app
        self.root = root
        self.theme = theme
        self.visible = False
        self._drag: tuple[int, int] | None = None

        self.win = tk.Toplevel(root)
        self.win.withdraw()
        self.win.title("电量哨兵 · 悬浮条")
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        try:
            self.win.attributes("-alpha", 0.985)
        except tk.TclError:
            pass
        w = theme.s(self.BASE_W)
        h = theme.s(self.BASE_H)
        self.win.geometry(f"{w}x{h}")
        self.win.configure(bg=CARD)

        self.outer = tk.Frame(
            self.win,
            bg=CARD,
            highlightthickness=theme.s(1),
            highlightbackground=BORDER,
            bd=0,
        )
        self.outer.pack(fill="both", expand=True)
        s = theme.s
        grip = tk.Label(self.outer, bg=CARD, image=theme.icon("grip", 18, DIM), cursor="fleur")
        grip.pack(side="left", padx=(s(5), s(9)))
        buttons = tk.Frame(self.outer, bg=CARD)
        buttons.pack(side="right", padx=(0, s(6)))
        self.more = Action(
            buttons,
            theme,
            "",
            self._popup_menu,
            icon="more",
            width=30,
            height=32,
            bg=CARD,
            quiet=True,
        )
        self.more.pack(side="left")
        self.close_button = Action(
            buttons, theme, "", self.hide, icon="close", width=30, height=32, bg=CARD, quiet=True
        )
        self.close_button.pack(side="left")
        metrics = tk.Frame(self.outer, bg=CARD)
        metrics.pack(side="left", fill="both", expand=True)
        metrics.grid_rowconfigure(0, weight=1)
        self.metric_labels = []
        for col, (caption, color) in enumerate(
            (("功耗", CYAN), ("CPU", CPU), ("GPU", GPU), ("电量", GREEN), ("供电", TEXT))
        ):
            metrics.grid_columnconfigure(col, weight=1, uniform="metric")
            cell = tk.Frame(metrics, bg=CARD)
            cell.grid(row=0, column=col, sticky="ew")
            cap = tk.Label(cell, text=caption, bg=CARD, fg=MUTED, font=theme.font(11), bd=0, pady=0)
            cap.pack(anchor="w")
            value = tk.Label(cell, text="—", bg=CARD, fg=color, font=theme.num(17), bd=0, pady=0)
            value.pack(anchor="w")
            self.metric_labels.append((cap, value, color))

        self.menu = tk.Menu(self.win, tearoff=0, bg=INSET, fg=SOFT, font=theme.font(12))
        self.menu.add_command(label="显示主窗口", command=self.app.show_main)
        self.menu.add_command(label="数据源与诊断", command=self.app.show_sources)
        self.menu.add_separator()
        self.menu.add_command(label="悬浮条置于顶部中央", command=self.reset_position)
        self.menu.add_command(label="隐藏悬浮条", command=self.hide)
        self.menu.add_command(label="退出电量哨兵", command=self.app.quit_app)
        self.win.bind("<Escape>", lambda _: self.hide())
        self._bind_drag(self.outer)

    def _apply_native_style(self) -> None:
        try:
            hwnd = int(self.win.winfo_id())
            ctypes.windll.user32.GetParent.restype = ctypes.c_void_p
            parent = ctypes.windll.user32.GetParent(hwnd)
            target = parent or hwnd
            user32 = ctypes.windll.user32
            get_long = getattr(user32, "GetWindowLongPtrW", user32.GetWindowLongW)
            set_long = getattr(user32, "SetWindowLongPtrW", user32.SetWindowLongW)
            get_long.restype = ctypes.c_ssize_t
            get_long.argtypes = [ctypes.c_void_p, ctypes.c_int]
            set_long.restype = ctypes.c_ssize_t
            set_long.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]
            style = int(get_long(target, GWL_EXSTYLE))
            style = (style | WS_EX_TOOLWINDOW) & ~WS_EX_APPWINDOW
            set_long(target, GWL_EXSTYLE, style)
            user32.SetWindowPos(
                target,
                0,
                0,
                0,
                0,
                0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_FRAMECHANGED,
            )
            w = self.win.winfo_width()
            h = self.win.winfo_height()
            radius = self.theme.s(15)
            ctypes.windll.gdi32.CreateRoundRectRgn.restype = ctypes.c_void_p
            region = ctypes.windll.gdi32.CreateRoundRectRgn(0, 0, w + 1, h + 1, radius, radius)
            if region:
                ctypes.windll.user32.SetWindowRgn(
                    ctypes.c_void_p(target), ctypes.c_void_p(region), True
                )
        except Exception:
            pass

    def _bind_drag(self, widget: tk.Widget) -> None:
        if not isinstance(widget, Action):
            widget.bind("<Button-3>", self._popup_menu, add="+")
            widget.bind("<ButtonPress-1>", self._start_drag, add="+")
            widget.bind("<B1-Motion>", self._drag_move, add="+")
            widget.bind("<ButtonRelease-1>", self._end_drag, add="+")
            widget.bind("<Double-Button-1>", lambda _e: self.app.show_main(), add="+")
        for child in widget.winfo_children():
            self._bind_drag(child)

    def _start_drag(self, event) -> None:
        try:
            self._drag = (event.x_root - self.win.winfo_x(), event.y_root - self.win.winfo_y())
        except tk.TclError:
            self._drag = None

    def _drag_move(self, event) -> None:
        if not self._drag:
            return
        x = event.x_root - self._drag[0]
        y = event.y_root - self._drag[1]
        self.win.geometry(f"+{x}+{y}")

    def _end_drag(self, _event) -> None:
        if not self._drag:
            return
        self._drag = None
        x, y = self._clamp_position(self.win.winfo_x(), self.win.winfo_y())
        self.win.geometry(f"+{x}+{y}")
        self.win.update_idletasks()
        self._save_position()

    def _save_position(self) -> None:
        try:
            x, y = self.win.winfo_x(), self.win.winfo_y()
            self.app.config.set("floating_x", x)
            self.app.config.set("floating_y", y)
            self.app.config.save()
        except Exception:
            pass

    def _default_position(self) -> tuple[int, int]:
        left, top, right, _ = work_area()
        return (left + right - self.theme.s(self.BASE_W)) // 2, top + self.theme.s(18)

    def reset_position(self) -> None:
        x, y = self._default_position()
        self.win.geometry(f"+{x}+{y}")
        self.win.update_idletasks()
        self._save_position()

    def _clamp_position(self, x: int, y: int) -> tuple[int, int]:
        w, h = self.theme.s(self.BASE_W), self.theme.s(self.BASE_H)
        area = work_area((x, y, x + w, y + h))
        return fit(area, (w, h), (x, y))

    def _popup_menu(self, event=None) -> None:
        if event is not None:
            try:
                self.menu.tk_popup(event.x_root, event.y_root)
            finally:
                self.menu.grab_release()
        else:
            try:
                x = self.more.winfo_rootx()
                y = self.win.winfo_y() + self.win.winfo_height()
                self.menu.tk_popup(x, y)
            finally:
                self.menu.grab_release()

    def show(self) -> None:
        cfg_x = self.app.config.get("floating_x")
        cfg_y = self.app.config.get("floating_y")
        if cfg_x is None or cfg_y is None:
            x, y = self._default_position()
        else:
            try:
                x, y = self._clamp_position(int(cfg_x), int(cfg_y))
            except (TypeError, ValueError):
                x, y = self._default_position()
        self.win.geometry(f"+{x}+{y}")
        self.win.deiconify()
        self.win.attributes("-topmost", True)
        self.win.lift()
        self.visible = True
        self.app.config.set("floating_visible", True)
        self.app.config.save()
        self.app.on_floating_visibility(True)
        self.win.update_idletasks()
        self._apply_native_style()

    def hide(self) -> None:
        self.win.withdraw()
        self.visible = False
        self.app.config.set("floating_visible", False)
        self.app.config.save()
        self.app.on_floating_visibility(False)

    def toggle(self) -> None:
        if self.visible:
            self.hide()
        else:
            self.show()

    def destroy(self) -> None:
        try:
            self.win.destroy()
        except tk.TclError:
            pass

    def update(self, snap: Snapshot, stale: bool = False) -> None:
        bat = snap.battery
        title = "采样中断" if stale else ("演示" if snap.demo else power_title(snap, True))
        state, detail = compact_battery(bat) if snap.seq else ("供电", "—")
        gpu = "GPU 休眠" if "休眠" in snap.gpu.reason else "GPU"
        rows = (
            (title, watts(snap.total_w)),
            ("CPU", watts(snap.cpu.power_w)),
            (gpu, watts(snap.gpu.power_w)),
            ("电量", fmt_pct(bat.percent, 0)),
            (state, detail),
        )
        for i, ((cap, value, color), (label, text)) in enumerate(
            zip(self.metric_labels, rows, strict=True)
        ):
            if i == 3 and bat.percent is not None and bat.percent <= 15 and not bat.ac_online:
                color = RED
            cap.configure(text=label, fg=RED if i == 0 and stale else MUTED)
            font = (
                self.theme.font(14, "bold")
                if i == 4 and state in ("状态", "供电")
                else self.theme.num(17)
            )
            value.configure(text=text, fg=DIM if text == "—" else color, font=font)
