"""Live source status and a shareable diagnostic report."""

from __future__ import annotations

import os
import re
import tkinter as tk
from tkinter import messagebox, ttk
from typing import Any

from .models import Snapshot
from .placement import fit, work_area
from .readings import battery_state, power_title, watts
from .ui_theme import (
    BG,
    CARD,
    CYAN,
    DIM,
    GREEN,
    INSET,
    MUTED,
    SOFT,
    STATE_COLORS,
    TEXT,
    TRACK,
    Action,
    Panel,
    Theme,
)
from .util import APP_NAME, APP_VERSION, fmt_age, fmt_clock, fmt_pct, fmt_wh, log_path

STATES = {"ok": "正常", "warn": "部分可用", "off": "未启用", "error": "异常"}


def source_rows(s: Snapshot) -> list[tuple[str, str, str, str, str]]:
    bat = s.battery
    gpu = s.gpu
    rows = []
    for source, name, reading, description in (
        (s.rapl, "Windows RAPL", watts(s.cpu.power_w), s.cpu.name),
        (s.nvml, "NVIDIA NVML", watts(gpu.power_w), gpu.name),
        (s.battery_source, "电池 · WMI / ACPI", fmt_pct(bat.percent, 0), battery_state(bat)),
        (
            s.background_source,
            "进程采样",
            fmt_pct(s.background.background_pct),
            f"{s.background.sampled_processes} 个进程",
        ),
        (
            s.power_meter,
            "Windows Power Meter",
            watts(s.power_meter.extra.get("total_power_w")),
            "整机功耗",
        ),
    ):
        state = source.state
        label = STATES.get(state, "—")
        if source.state == "off":
            label = "未连接" if source is s.nvml else "无读数"
        elif source.state == "warn" and reading == "—":
            label = "等待中"
        if source is s.battery_source and not bat.present and source.state != "error":
            state, label = "off", "未连接"
        if source.state == "error":
            description = source.summary
        elif source is s.nvml and gpu.reason:
            description = gpu.reason
        elif source is s.rapl and s.cpu.power_reason:
            description = s.cpu.power_reason
        elif source is s.power_meter and reading == "—":
            description = "备用功耗来源"
        elif source is s.background_source and reading == "—":
            description = s.background.note or "等待读数"
        if s.demo and state == "ok" and source is not s.background_source:
            label = "演示"
        rows.append((name, state, label, reading, description))
    return rows


def build_report(s: Snapshot, stale: bool = False) -> str:
    title = f"{APP_NAME} {APP_VERSION}" + ("  演示模式" if s.demo else "")
    if stale or not s.seq:
        return title + ("\n采样中断" if stale else "\n正在连接传感器")
    lines = [
        f"{title}    {fmt_clock(s.timestamp)}    采样间隔 {s.refresh_s:g} 秒",
        f"{power_title(s)}    {watts(s.total_w)}    {s.total_reason or s.total_source}",
    ]
    for row, source in zip(
        source_rows(s),
        (s.rapl, s.nvml, s.battery_source, s.background_source, s.power_meter),
        strict=True,
    ):
        name, _, state, reading, description = row
        parts = [name, state, reading, description]
        if source.detail and source.detail not in parts:
            parts.append(source.detail)
        lines.append("    ".join(parts))
    lines.extend(detail_lines(s))
    # Keep local paths out of diagnostics even if an OS exception embeds one.
    return re.sub(r"(?i)[a-z]:[\\/][^'\"，\n]*", "[本地路径]", "\n".join(lines))


def detail_lines(s: Snapshot, *, local: bool = False) -> list[str]:
    """Show complementary metrics below the table. Keep application names local."""
    if not s.seq:
        return []
    if s.rapl.state == "error" and s.rapl.key == "collector":
        return [s.rapl.detail]
    lines = []
    if local:
        if s.total_reason:
            lines.append(f"功耗    {s.total_reason}")
        if s.rapl.detail:
            lines.append(f"CPU    {s.rapl.detail}")
    gpu = s.gpu
    if gpu.power_w is not None:
        metrics = ["GPU", f"占用率 {fmt_pct(gpu.util_pct)}"]
        if gpu.temp_c is not None:
            metrics.append(f"温度 {gpu.temp_c:.0f} °C")
        if s.nvml.extra.get("age") is not None:
            metrics.append(f"最近采样 {fmt_age(s.nvml.extra['age'])}")
        lines.append("    ".join(metrics))
    elif local and s.nvml.detail:
        lines.append(f"GPU    {s.nvml.detail}")
    bat = s.battery
    if bat.present:
        parts = ["电池"]
        for key, value in (
            ("剩余", bat.remaining_wh),
            ("满充", bat.full_wh),
            ("设计容量", bat.design_wh),
        ):
            if value is not None:
                parts.append(f"{key} {fmt_wh(value)}")
        if bat.voltage_v is not None:
            parts.append(f"电压 {bat.voltage_v:.2f} V")
        if bat.cycle_count is not None:
            parts.append(f"循环 {bat.cycle_count} 次")
        if bat.health_pct is not None:
            parts.append(f"健康度 {bat.health_pct:.0f}%")
        if len(parts) > 1:
            lines.append("    ".join(parts))
        if bat.power_w is not None:
            lines.append(
                f"{'充电' if bat.charging else '放电'}    {watts(bat.power_w)}    {bat.source}"
            )
        elif bat.reason and (bat.charging or bat.discharging):
            lines.append(bat.reason)
    if bat.runtime_power_w is not None:
        lines.append(
            f"续航    参考功耗 {watts(bat.runtime_power_w)}    采样 {bat.runtime_sample_s:.0f} 秒"
        )
    bg = s.background
    if bg.active_pct is not None:
        lines.append(
            f"CPU    全机占用 {fmt_pct(bg.active_pct)}    后台占用 {fmt_pct(bg.background_pct)}    后台占活跃时间 {fmt_pct(bg.share_of_active_pct)}"
        )
        if local and bg.foreground_excluded:
            lines.append(f"前台    {bg.foreground_name}    PID {bg.foreground_pid}")
    return lines


class SourcePanel(Panel):
    def show(self, snap: Snapshot, stale: bool) -> None:
        self.snap, self.stale = snap, stale
        self.refresh()

    def draw(self, w: float, h: float) -> None:
        s = self.theme.s
        snap = self.snap
        self.icon(20, 31, "power", CYAN, 20)
        self.label(50, 31, power_title(snap), size=15, bold=True)
        self.label(w - 20, 31, watts(snap.total_w), anchor="e", size=24, bold=True, numeric=True)
        self.rule(20, 61, w - 20, 61)
        if self.stale or not snap.seq:
            self.label(
                w / 2,
                (61 + h) / 2,
                "采样中断" if self.stale else "正在连接传感器",
                anchor="center",
                color=MUTED,
            )
            return
        for x, caption in (
            (20, "数据源"),
            (0.31 * w, "状态"),
            (0.58 * w, "当前读数"),
            (0.64 * w, "详情"),
        ):
            self.label(
                x, 85, caption, size=12, color=DIM, anchor="e" if caption == "当前读数" else "w"
            )
        for i, (name, state, label, reading, description) in enumerate(source_rows(snap)):
            y = 120 + i * 36
            color = STATE_COLORS[state]
            self.label(20, y, name, color=SOFT, limit=w * 0.31 - 31)
            dot = 0.31 * w + 4
            self.create_oval(s(dot - 3), s(y - 3), s(dot + 3), s(y + 3), fill=color, outline="")
            self.label(dot + 11, y, label, size=12.5, color=color)
            self.label(0.58 * w, y, reading, anchor="e", size=14, bold=True, numeric=True)
            self.label(0.64 * w, y, description, size=12.5, color=MUTED, limit=0.36 * w - 20)


class SourceDialog:
    def __init__(
        self, app: Any, root: tk.Tk, theme: Theme, snap: Snapshot, stale: bool = False
    ) -> None:
        self.app, self.root, self.theme = app, root, theme
        self.win = tk.Toplevel(root)
        self.win.withdraw()
        self.win.title("数据源与诊断 · 电量哨兵")
        self.win.configure(bg=BG)
        self.win.transient(root)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<Escape>", lambda _: self.close())
        self.win.bind("<Control-Shift-C>", lambda _: self.copy_diag())
        self._reset_job = None
        self._report = ""
        self._details = ""
        t = theme
        s = t.s
        x, y = root.winfo_rootx(), root.winfo_rooty()
        rw, rh = root.winfo_width(), root.winfo_height()
        area = work_area((x, y, x + rw, y + rh))
        width, height = min(s(840), area[2] - area[0] - 24), min(s(598), area[3] - area[1] - s(64))
        x, y = fit(
            area,
            (width + 16, height + s(44)),
            (x + (rw - width) // 2, y + (rh - height - s(40)) // 2),
        )
        self.win.geometry(f"{width}x{height}+{x}+{y}")
        self.win.minsize(min(s(720), width), min(s(524), height))
        body = tk.Frame(self.win, bg=BG)
        body.pack(fill="both", expand=True, padx=s(18), pady=s(16))
        head = tk.Frame(body, bg=BG)
        head.pack(fill="x", pady=(0, s(12)))
        tk.Label(head, text="数据源与诊断", font=t.font(19, "bold"), fg=TEXT, bg=BG).pack(
            side="left"
        )
        tk.Label(head, text=f"v{APP_VERSION}", font=t.num(13, False), fg=DIM, bg=BG).pack(
            side="left", padx=s(9)
        )
        self.copy_button = Action(
            head, t, "复制诊断", self.copy_diag, icon="copy", width=113, selected=True
        )
        self.copy_button.pack(side="right")
        Action(head, t, "打开日志目录", self.open_logs, icon="folder", width=136).pack(
            side="right", padx=s(10)
        )
        self.panel = SourcePanel(body, t)
        self.panel.configure(height=s(296))
        self.panel.pack(fill="x")
        sub = tk.Frame(body, bg=BG)
        sub.pack(fill="x", pady=(s(12), s(7)))
        tk.Label(sub, text="采样详情", font=t.font(14, "bold"), bg=BG, fg=SOFT).pack(side="left")
        self.result = tk.Label(sub, text="", font=t.font(12), bg=BG, fg=GREEN)
        self.result.pack(side="right")
        frame = tk.Frame(body, bg=INSET)
        frame.pack(fill="both", expand=True)
        self.diag_text = tk.Text(
            frame,
            bg=CARD,
            fg=SOFT,
            insertbackground=TEXT,
            selectbackground="#295570",
            selectforeground=TEXT,
            font=t.font(12),
            relief="flat",
            bd=0,
            wrap="word",
            height=3,
            highlightthickness=0,
            padx=s(14),
            pady=s(9),
            spacing3=s(4),
        )
        style = ttk.Style(self.win)
        style.theme_use("clam")
        style.configure(
            "Dark.Vertical.TScrollbar",
            background=TRACK,
            troughcolor=CARD,
            bordercolor=CARD,
            arrowcolor=MUTED,
            darkcolor=TRACK,
            lightcolor=TRACK,
        )
        scroll = ttk.Scrollbar(
            frame, orient="vertical", command=self.diag_text.yview, style="Dark.Vertical.TScrollbar"
        )
        self.diag_text.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.diag_text.pack(side="left", fill="both", expand=True)
        self.update_snapshot(snap, stale)
        self.focus()

    def open_logs(self) -> None:
        path = log_path()
        if path is None:
            messagebox.showinfo("日志目录", "本次运行未写入日志。", parent=self.win)
            return
        try:
            os.startfile(str(path.parent))
        except OSError as exc:
            messagebox.showwarning("无法打开日志目录", str(exc), parent=self.win)

    def copy_diag(self) -> None:
        try:
            self.win.clipboard_clear()
            self.win.clipboard_append(self._report)
        except tk.TclError:
            messagebox.showwarning("复制失败", "剪贴板正忙，请重试。", parent=self.win)
            return
        self.result.configure(text="诊断信息已复制")
        if self._reset_job:
            self.win.after_cancel(self._reset_job)
        self._reset_job = self.win.after(2000, lambda: self.result.configure(text=""))

    def update_snapshot(self, snap: Snapshot, stale: bool = False) -> None:
        self.panel.show(snap, stale)
        box = self.diag_text
        self._report = build_report(snap, stale)
        if stale or not snap.seq:
            text = "等待读数"
        else:
            text = "\n".join(detail_lines(snap, local=True))
        if self._details == text or (not stale and box.tag_ranges("sel")):
            return
        self._details = text
        scroll = box.yview()[0]
        box.configure(state="normal")
        box.delete("1.0", "end")
        box.insert("1.0", text)
        box.configure(state="disabled")
        box.yview_moveto(scroll)

    def focus(self) -> None:
        self.win.deiconify()
        self.win.lift()
        self.win.focus_force()

    def close(self) -> None:
        self.app.on_source_dialog_closed(self)
        self.win.destroy()
