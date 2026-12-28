"""Restore windows inside their monitor's usable work area, including negative origins."""

from __future__ import annotations

import ctypes
import re
from ctypes import wintypes

Rect = tuple[int, int, int, int]


class MonitorInfo(ctypes.Structure):
    _fields_ = [
        ("size", wintypes.DWORD),
        ("monitor", wintypes.RECT),
        ("work", wintypes.RECT),
        ("flags", wintypes.DWORD),
    ]


def parse_geometry(value: object) -> Rect | None:
    match = re.fullmatch(r"(\d{1,5})x(\d{1,5})\+(-?\d{1,6})\+(-?\d{1,6})", str(value))
    if match:
        width, height, x, y = map(int, match.groups())
        if width and height:
            return x, y, x + width, y + height
    return None


def _monitor(rect: Rect | None) -> int:
    user = ctypes.windll.user32
    user.MonitorFromRect.restype = wintypes.HANDLE
    user.MonitorFromRect.argtypes = [ctypes.POINTER(wintypes.RECT), wintypes.DWORD]
    proposed = wintypes.RECT(*(rect or (0, 0, 1, 1)))
    return user.MonitorFromRect(ctypes.byref(proposed), 1)


def work_area(rect: Rect | None = None) -> Rect:
    user = ctypes.windll.user32
    user.GetMonitorInfoW.restype = wintypes.BOOL
    user.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(MonitorInfo)]
    handle = _monitor(rect)
    info = MonitorInfo()
    info.size = ctypes.sizeof(info)
    if handle and user.GetMonitorInfoW(handle, ctypes.byref(info)):
        r = info.work
        return r.left, r.top, r.right, r.bottom
    return 0, 0, user.GetSystemMetrics(0), user.GetSystemMetrics(1)


def display_scale(area: Rect) -> float:
    x, y = wintypes.UINT(), wintypes.UINT()
    try:
        rc = ctypes.windll.shcore.GetDpiForMonitor(
            wintypes.HANDLE(_monitor(area)), 0, ctypes.byref(x), ctypes.byref(y)
        )
        dpi = x.value / 96 if rc == 0 else 1.0
    except OSError:
        dpi = 1.0
    return min(max(1.15, dpi), (area[2] - area[0] - 24) / 960, (area[3] - area[1]) / 656)


def fit(
    area: Rect, size: tuple[int, int], position: tuple[int, int] | None = None
) -> tuple[int, int]:
    left, top, right, bottom = area
    w, h = size
    x, y = position or ((right + left - w) // 2, (bottom + top - h) // 2)
    return max(left, min(x, right - w)), max(top, min(y, bottom - h))


def main_bounds(area: Rect, saved: Rect | None, scale: float) -> tuple[int, int, int, int]:
    left, top, right, bottom = area
    frame_w = max(16, round(16 * scale))
    max_w, max_h = right - left - max(24, frame_w), bottom - top - round(56 * scale)
    default = (min(round(1140 * scale), max_w), min(round(716 * scale), max_h))
    if saved:
        x, y, x2, y2 = saved
        w, h = x2 - x, y2 - y
        if round(960 * scale) <= w <= max_w and round(600 * scale) <= h <= max_h:
            if x2 > left and y2 > top and x < right and y < bottom:
                return w, h, *fit(area, (w + frame_w, h + round(44 * scale)), (x, y))
    w, h = default
    return w, h, *fit(area, (w + frame_w, h + round(44 * scale)))
