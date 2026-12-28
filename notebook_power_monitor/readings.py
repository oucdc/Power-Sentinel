"""Shared labels and a time-based history for the dashboard and compact views."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, replace
from statistics import fmean

from .models import BatteryInfo, Snapshot
from .runtime import INITIAL_S
from .util import fmt_power, fmt_short_runtime

PERIODS = {30: "30 秒", 90: "90 秒", 300: "5 分钟"}


def power_title(snap: Snapshot, short: bool = False) -> str:
    if snap.total_kind == "meter":
        return "整机" if short else "整机功耗"
    if snap.total_kind == "computed" or (not snap.total_kind and snap.battery.ac_online):
        return "CPU + GPU" if short else "CPU + GPU 合计"
    if (
        snap.total_kind == "battery"
        or snap.battery.discharging
        or (snap.battery.present and snap.battery.ac_online is False)
    ):
        return "放电" if short else "电池放电功率"
    return "功耗" if short else "实时功耗"


def watts(value: float | None) -> str:
    number = fmt_power(value)
    return number if number == "—" else f"{number} W"


def battery_state(bat: BatteryInfo) -> str:
    if not bat.present:
        return "未检测到电池"
    if bat.charging:
        return "充电中"
    if bat.discharging:
        return "放电中" if bat.ac_online else "电池供电"
    if bat.ac_online:
        return "已接通电源"
    return "电池供电" if bat.ac_online is False else "状态未知"


def battery_time(bat: BatteryInfo) -> tuple[str, float | None]:
    if bat.charging:
        return "距充满", bat.time_to_full_seconds
    if bat.ac_online is not True and (bat.discharging or bat.ac_online is False):
        if bat.runtime_seconds is not None and bat.runtime_sample_s < INITIAL_S:
            return "初估续航", bat.runtime_seconds
        return "预计续航", bat.runtime_seconds
    return "", None


def compact_battery(bat: BatteryInfo) -> tuple[str, str]:
    label, seconds = battery_time(bat)
    if label and seconds is not None:
        return label, fmt_short_runtime(seconds)
    if not bat.present:
        return "供电", "外接电源" if bat.ac_online else "—"
    return "状态", battery_state(bat)


def stale_sample(snap: Snapshot, now: float) -> bool:
    age = now - snap.timestamp
    return age > max(4.0, snap.refresh_s * 3.5) or age < -1.0


@dataclass(frozen=True)
class Point:
    time: float
    values: tuple[float | None, float | None, float | None]


@dataclass(frozen=True)
class Window:
    seconds: int
    points: list[Point]
    mean: float | None
    peak: float | None


class History:
    """Keep independent component traces when the total changes source."""

    def __init__(self) -> None:
        self._points: deque[Point] = deque(maxlen=650)
        self._kind = ""

    def clear(self) -> None:
        self._points.clear()
        self._kind = ""

    def append(self, snap: Snapshot) -> None:
        stamp = snap.timestamp
        if self._points and stamp <= self._points[-1].time:
            self.clear()
        while self._points and stamp - self._points[0].time > max(PERIODS):
            self._points.popleft()
        # Changes in units of comparison (DC discharge vs. AC component sum)
        # invalidate earlier totals. A dropped reading only breaks the path.
        kind = snap.total_kind
        if not kind:
            if snap.battery.ac_online:
                kind = "computed"
            elif snap.battery.discharging or snap.battery.ac_online is False:
                kind = "battery"
        if kind and self._kind and kind != self._kind:
            self._points = deque(
                (replace(p, values=(None, *p.values[1:])) for p in self._points),
                maxlen=self._points.maxlen,
            )
        if kind:
            self._kind = kind
        self._points.append(Point(stamp, (snap.total_w, snap.cpu.power_w, snap.gpu.power_w)))

    def window(self, seconds: int) -> Window:
        end = self._points[-1].time if self._points else 0
        points = [p for p in self._points if p.time >= end - seconds]
        totals = [p.values[0] for p in points if p.values[0] is not None]
        return Window(seconds, points, fmean(totals) if totals else None, max(totals, default=None))
