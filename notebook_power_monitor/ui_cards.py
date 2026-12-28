"""Dashboard surfaces for the current readings, battery and background CPU."""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable

from PIL import Image, ImageTk

from .models import BatteryInfo, CpuInfo, GpuInfo, Snapshot
from .readings import PERIODS, History, battery_state, battery_time, power_title, watts
from .ui_chart import COLORS, Chart
from .ui_theme import (
    AMBER,
    BG,
    BORDER,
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
    TRACK,
    Action,
    Panel,
    Theme,
    round_box,
)
from .util import fmt_clock, fmt_pct, fmt_power, fmt_runtime, fmt_wh, resource_path, short_name


class HeaderBar(tk.Frame):
    def __init__(
        self, parent: tk.Misc, theme: Theme, on_sources: Callable, on_floating: Callable
    ) -> None:
        super().__init__(parent, bg=BG, height=theme.s(46))
        self.theme = theme
        s = theme.s
        with Image.open(resource_path("assets/icon-512.png")) as image:
            self.logo = ImageTk.PhotoImage(
                image.resize((s(40), s(40)), Image.Resampling.LANCZOS), master=self
            )
        tk.Label(self, bg=BG, image=self.logo, bd=0, padx=0, pady=0).pack(side="left")
        tk.Label(self, text="电量哨兵", fg=TEXT, font=theme.font(21, "bold"), bg=BG, bd=0).pack(
            side="left", padx=(s(9), s(18))
        )
        tk.Frame(self, width=1, height=s(20), bg=BORDER).pack(side="left")
        self.light = tk.Canvas(self, height=s(12), width=s(12), bg=BG, highlightthickness=0, bd=0)
        self.light.pack(side="left", padx=(s(17), s(5)))
        self.status = tk.Label(self, fg=SOFT, font=theme.font(12.5), bg=BG)
        self.status.pack(side="left")
        self.clock = tk.Label(self, fg=MUTED, font=theme.num(13, False), bg=BG)
        self.clock.pack(side="left", padx=s(8))
        self.floating_button = Action(
            self, theme, "显示悬浮条", on_floating, icon="float", width=129
        )
        self.floating_button.pack(side="right")
        self.sources = Action(self, theme, "数据源", on_sources, icon="sources", width=102)
        self.sources.pack(side="right", padx=s(10))

    def set_floating_visible(self, visible: bool) -> None:
        self.floating_button.set("隐藏悬浮条" if visible else "显示悬浮条", visible)

    def update_status(self, snap: Snapshot, stale: bool) -> None:
        if stale:
            text, color = "采样中断", RED
        elif snap.total_reason.startswith("采集异常"):
            text, color = "采样重试中", AMBER
        elif snap.demo:
            text, color = "演示模式", AMBER
        elif not snap.seq:
            text, color = "连接中", DIM
        else:
            text, color = "实时监测", GREEN
        s = self.theme.s
        self.light.delete("all")
        self.light.create_oval(s(2), s(2), s(9), s(9), fill=color, outline="")
        self.status.configure(text=text, fg=SOFT if color == GREEN else color)
        self.clock.configure(text=fmt_clock(snap.timestamp) if snap.seq and not stale else "")


class PowerPanel(Panel):
    def __init__(
        self, parent: tk.Misc, theme: Theme, history: History, period: int, on_period: Callable
    ) -> None:
        super().__init__(parent, theme)
        self.history = history
        self.period = period if type(period) is int and period in PERIODS else 90
        self.on_period = on_period
        self.snap = Snapshot()
        self.stale = False
        self.chart = Chart(self, theme)
        self.actions = {}
        for span, label in PERIODS.items():
            self.actions[span] = Action(
                self,
                theme,
                label,
                lambda seconds=span: self.select(seconds),
                bg=INSET,
                width=65,
                height=31,
                quiet=True,
                selected=span == self.period,
                size=12,
            )

    def select(self, period: int) -> None:
        if period == self.period:
            return
        self.period = period
        for key, button in self.actions.items():
            button.set(PERIODS[key], key == period)
        self.on_period(period)
        self.refresh()

    def show(self, snap: Snapshot, stale: bool) -> None:
        self.snap = snap
        self.stale = stale
        self.refresh()

    def draw(self, w: float, h: float) -> None:
        s = self.theme.s
        snap = self.snap
        data = self.history.window(self.period)
        pad = 24
        compact = h < 560
        self.icon(pad, 37, "power", CYAN, 22)
        self.label(pad + 31, 37, power_title(snap), size=16, bold=True)
        x = w - pad - 203
        round_box(self, s(x), s(18), s(203), s(38), s(10), INSET)
        for i, button in enumerate(self.actions.values()):
            button.place(x=s(x + 4 + i * 65), y=s(21.5))
        y = 86 if compact else 96
        number = fmt_power(snap.total_w)
        edge = self.label(
            pad - 2,
            y,
            number,
            size=52 if compact else 58,
            bold=True,
            numeric=True,
            color=TEXT if snap.total_w is not None else DIM,
        )
        if snap.total_w is not None:
            self.label(edge + 8, y + 11, "W", size=23, bold=True, numeric=True, color=MUTED)
        else:
            message = "采样中断" if self.stale else (snap.total_reason or "正在连接传感器")
            if self.snap.seq:
                self.label(edge + 12, y + 2, message, size=13, color=MUTED, limit=w - 342)
        for offset, caption, value in ((136, "平均", data.mean), (24, "峰值", data.peak)):
            self.label(w - offset, y - 12, caption, anchor="e", color=MUTED, size=12)
            self.label(
                w - offset,
                y + 12,
                watts(value),
                size=19,
                anchor="e",
                numeric=True,
                bold=True,
                color=SOFT if value is not None else DIM,
            )

        divider = h - (143 if compact else min(185, 156 + max(0, h - 620) * 0.2))
        chart_top = y + (38 if compact else 49)
        self.chart.place(
            x=s(pad), y=s(chart_top), width=s(w - 2 * pad), height=s(divider - chart_top - 46)
        )
        legend = "合计" if snap.total_kind == "computed" else power_title(snap, True)
        if legend == "CPU + GPU":
            legend = "合计"
        self.chart.show(data, legend, "正在重新连接传感器" if self.stale else "", snap.refresh_s)
        for i, name in enumerate((legend, "CPU", "GPU")):
            lx = w / 2 - 108 + 86 * i
            ly = divider - 23
            self.create_line(
                s(lx), s(ly), s(lx + 18), s(ly), fill=COLORS[i], width=s(2), capstyle="round"
            )
            self.create_oval(
                s(lx + 6), s(ly - 3), s(lx + 12), s(ly + 3), fill=COLORS[i], outline=""
            )
            self.label(lx + 26, ly, name, color=SOFT, size=12)
        self.rule(pad, divider, w - pad, divider)
        self.rule(w / 2, divider + 20, w / 2, h - 20)
        self._device(pad, divider, w / 2 - pad * 2, h - divider, snap.cpu)
        self._device(w / 2 + pad, divider, w / 2 - pad * 2, h - divider, snap.gpu)

    def _device(self, x: float, y: float, w: float, h: float, device: CpuInfo | GpuInfo) -> None:
        cpu = isinstance(device, CpuInfo)
        color = CPU if cpu else GPU
        title = "CPU" if cpu else "GPU"
        name = device.name.replace("NVIDIA GeForce ", "").replace(" Laptop GPU", " Laptop")
        self.icon(x, y + 29, title.lower(), color)
        self.label(x + 28, y + 29, title, size=15, numeric=True, bold=True, color=color)
        self.label(
            x + 70, y + 29, name if name != title else "", size=12, color=MUTED, limit=w - 70
        )
        cy = y + h * 0.46
        edge = self.label(
            x,
            cy,
            fmt_power(device.power_w),
            size=32,
            bold=True,
            numeric=True,
            color=TEXT if device.power_w is not None else DIM,
        )
        if device.power_w is not None:
            self.label(edge + 6, cy + 5, "W", size=16, bold=True, numeric=True, color=MUTED)
        elif self.snap.seq:
            reason = "等待读数"
            if not cpu and ("休眠" in device.reason or "断电" in device.reason):
                reason = "独显休眠"
            elif not cpu and self.snap.nvml.state == "off":
                reason = "独显未连接"
            elif cpu and self.snap.rapl.state == "off":
                reason = "功耗不可用"
            self.label(edge + 10, cy, reason, color=MUTED, size=12, limit=w - 60)
        if device.temp_c is not None:
            self.label(
                x + w,
                cy + 3,
                f"{device.temp_c:.0f} °C",
                anchor="e",
                color=SOFT,
                size=15,
                bold=True,
                numeric=True,
            )
        self.label(x, y + h - 46, "占用率", color=MUTED, size=12)
        self.label(
            x + w,
            y + h - 46,
            fmt_pct(device.util_pct, 1),
            size=14,
            numeric=True,
            bold=True,
            color=SOFT,
            anchor="e",
        )
        self.meter(x, y + h - 27, w, 6, device.util_pct, color)


def capacity_row(bat: BatteryInfo, show_remaining: bool) -> tuple[str, str]:
    if show_remaining and bat.remaining_wh is not None:
        if bat.full_wh is not None:
            return "剩余 / 满充", f"{bat.remaining_wh:.1f} / {fmt_wh(bat.full_wh)}"
        return "剩余容量", fmt_wh(bat.remaining_wh)
    return "满充容量", fmt_wh(bat.full_wh)


class BatteryPanel(Panel):
    def show(self, snap: Snapshot, stale: bool) -> None:
        self.snap, self.stale = snap, stale
        self.refresh()

    def draw(self, w: float, h: float) -> None:
        s = self.theme.s
        snap = self.snap
        bat = snap.battery
        x = 22
        self.icon(x, 31, "battery", GREEN, 21)
        self.label(x + 30, 31, "电池", size=16, bold=True)
        if not bat.present:
            if self.stale:
                state = "等待电池数据"
            elif not snap.seq or snap.battery_source.state == "error":
                state = "等待读数"
            else:
                state = "未检测到电池"
            self.icon(w / 2 - 21, h / 2 - 4, "battery", DIM, 42)
            self.label(w / 2, h / 2 + 38, state, anchor="center", color=MUTED)
            return
        color = GREEN
        if bat.percent is not None and not bat.ac_online:
            color = RED if bat.percent <= 15 else (AMBER if bat.percent <= 30 else GREEN)
        status = battery_state(bat)
        self.label(w - x, 31, status, size=12.5, anchor="e", color=color)
        if bat.ac_online:
            self.icon(
                w - x - self.theme.font(12.5).measure(status) / self.theme.scale - 21,
                31,
                "plug",
                color,
                15,
            )
        cy = max(69, h * 0.31)
        number = f"{bat.percent:.0f}" if bat.percent is not None else "—"
        edge = self.label(x - 1, cy, number, numeric=True, size=40, bold=True)
        if bat.percent is not None:
            self.label(edge + 3, cy + 7, "%", numeric=True, size=21, bold=True, color=MUTED)
        caption, seconds = battery_time(bat)
        if caption:
            self.label(w - x, cy - 10, caption, anchor="e", size=12, color=MUTED)
            self.label(
                w - x,
                cy + 12,
                fmt_runtime(seconds),
                anchor="e",
                size=15,
                bold=True,
                color=SOFT,
                limit=w - 148,
            )
        elif bat.remaining_wh is not None:
            self.label(w - x, cy - 10, "剩余容量", anchor="e", size=12, color=MUTED)
            self.label(
                w - x,
                cy + 12,
                fmt_wh(bat.remaining_wh),
                anchor="e",
                numeric=True,
                size=19,
                bold=True,
                color=SOFT,
            )
        # Independent segments keep partial charge visible even near 0%.
        y = round(h * 0.47)
        n = max(20, min(48, round((w - 2 * x) / 9)))
        for i in range(n):
            left = s(x + (w - 2 * x) * i / n)
            right = s(x + (w - 2 * x) * (i + 1) / n) - s(2)
            frac = min(1, max(0, (bat.percent or 0) * n / 100 - i))
            if frac < 1:
                round_box(self, left, s(y), right - left, s(16), s(2), TRACK)
            if frac > 0:
                round_box(self, left, s(y), (right - left) * frac, s(16), s(2), color)

        info = [capacity_row(bat, bool(caption))]
        if bat.runtime_power_w is not None:
            info.append(("续航参考功耗", watts(bat.runtime_power_w)))
        elif bat.power_w is not None and (bat.charging or bat.discharging):
            info.append(("充电功率" if bat.charging else "放电功率", watts(bat.power_w)))
        elif bat.voltage_v is not None:
            info.append(("电压", f"{bat.voltage_v:.2f} V"))
        if bat.health_pct is not None:
            info.append(("健康度", f"{bat.health_pct:.0f}%"))
        elif bat.cycle_count is not None:
            info.append(("循环次数", str(bat.cycle_count)))
        rows = [(k, v) for k, v in info if v != "—"]
        if not rows:
            self.label(x, h * 0.73, "电池仅提供电量百分比", color=MUTED)
        for i, (title, value) in enumerate(rows):
            ry = y + 27 + (h - y - 42) * (i + 0.5) / len(rows)
            self.label(x, ry, title, color=MUTED, size=13)
            self.label(w - x, ry, value, anchor="e", numeric=True, size=14, bold=True, color=SOFT)


class ProcessPanel(Panel):
    def show(self, snap: Snapshot, stale: bool) -> None:
        self.snap, self.stale = snap, stale
        self.refresh()

    def draw(self, w: float, h: float) -> None:
        info = self.snap.background
        pad = 22
        self.icon(pad, 32, "process", CYAN, 19)
        self.label(pad + 29, 32, "后台进程", size=16, bold=True)
        self.label(
            w - pad,
            32,
            f"CPU   {fmt_pct(info.background_pct)}",
            anchor="e",
            color=CYAN,
            size=16,
            numeric=True,
            bold=True,
        )
        pid_x = w * 0.58
        self.label(pad, 70, "进程名", color=DIM, size=12)
        self.label(pid_x, 70, "PID", anchor="e", color=DIM, size=12)
        self.label(w - pad, 70, "CPU 占用", anchor="e", color=DIM, size=12)
        self.rule(pad, 87, w - pad, 87)
        if not info.top:
            state = (
                "等待进程数据"
                if self.stale
                else ("正在采样" if info.active_pct is None else "暂无活跃进程")
            )
            self.label(w / 2, (87 + h) / 2, state, color=MUTED, anchor="center")
            return
        row = (h - 102) / 5
        peak = max(p.cpu_pct for p in info.top)
        for i, p in enumerate(info.top[:5]):
            y = 88 + (i + 0.5) * row
            self.label(pad, y, short_name(p.name, 128), size=13, color=SOFT, limit=pid_x - pad - 58)
            self.label(pid_x, y, str(p.pid), anchor="e", size=12.5, color=MUTED, numeric=True)
            # Relative lengths compare the listed processes, with no 100% track.
            length = (w - pad - pid_x - 84) * p.cpu_pct / max(0.1, peak)
            s = self.theme.s
            round_box(self, s(pid_x + 20), s(y - 2), max(1, s(length)), s(4), s(2), CYAN)
            self.label(
                w - pad, y, fmt_pct(p.cpu_pct, 1), anchor="e", size=14, numeric=True, bold=True
            )
