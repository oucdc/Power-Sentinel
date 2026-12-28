"""Platform-independent display decisions, tested without a Tk desktop."""

from __future__ import annotations

import time
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from notebook_power_monitor.collector import MonitoringEngine
from notebook_power_monitor.config import Config
from notebook_power_monitor.dialogs import build_report, detail_lines
from notebook_power_monitor.gpu import GpuSampler
from notebook_power_monitor.models import (
    BackgroundInfo,
    BatteryInfo,
    CpuInfo,
    GpuInfo,
    GpuNvmlReading,
    Snapshot,
    SourceStatus,
)
from notebook_power_monitor.placement import fit, main_bounds, parse_geometry
from notebook_power_monitor.readings import (
    History,
    Point,
    compact_battery,
    power_title,
    stale_sample,
    watts,
)
from notebook_power_monitor.ui_cards import capacity_row
from notebook_power_monitor.ui_chart import axis_step, segments


def ac_sample(stamp: float = 100) -> Snapshot:
    return Snapshot(
        seq=1,
        timestamp=stamp,
        total_kind="computed",
        total_w=50,
        cpu=CpuInfo(power_w=30),
        gpu=GpuInfo(power_w=20),
        battery=BatteryInfo(present=True, percent=65, ac_online=True),
    )


class DashboardTests(unittest.TestCase):
    def test_range_uses_timestamps_and_skips_dropped_values(self) -> None:
        h = History()
        for stamp, value in ((5, 200), (65, 110), (90, None), (100, 50), (105, 30)):
            h.append(replace(ac_sample(stamp), total_w=value))
        self.assertEqual(h.window(30).mean, 40)
        self.assertEqual(h.window(90).peak, 110)
        self.assertEqual(h.window(300).peak, 200)
        h.append(ac_sample(406))
        self.assertEqual(len(h.window(300).points), 1)

    def test_switching_power_source_keeps_components_separate(self) -> None:
        h = History()
        h.append(ac_sample(1))
        h.append(replace(ac_sample(2), total_kind="battery", total_w=23))
        data = h.window(90)
        self.assertEqual(data.peak, 23)
        self.assertEqual(data.points[0].values, (None, 30, 20))
        h.append(replace(ac_sample(3), total_kind="meter", total_w=66))
        self.assertEqual(h.window(90).mean, 66)

    def test_suspension_and_missing_samples_break_line(self) -> None:
        points = [
            Point(i, (w, 12, None)) for i, w in ((1, 23), (2, None), (3, 60), (4, 61), (10, 17))
        ]
        self.assertEqual(segments(points, 0, 2.4), [[(1, 23)], [(3, 60), (4, 61)], [(10, 17)]])
        self.assertEqual(segments(points, 2, 2.4), [])
        self.assertTrue(stale_sample(ac_sample(), 105))
        self.assertTrue(stale_sample(ac_sample(), 80))
        self.assertFalse(stale_sample(ac_sample(), 103))
        for peak in (2, 18, 36, 93, 400, 1050):
            self.assertGreaterEqual(4 * axis_step(peak), peak)

    def test_time_jump_resets_history(self) -> None:
        h = History()
        h.append(ac_sample(100))
        h.append(ac_sample(80))
        self.assertEqual(len(h.window(90).points), 1)

    def test_power_labels_and_empty_values(self) -> None:
        sample = ac_sample()
        self.assertEqual(power_title(sample), "CPU + GPU 合计")
        self.assertEqual(power_title(replace(sample, total_kind="meter")), "整机功耗")
        self.assertEqual(power_title(replace(sample, total_kind="battery")), "电池放电功率")
        self.assertEqual(watts(None), "—")
        self.assertEqual(watts(0), "0.0 W")

    def test_capacity_runtime_and_charge(self) -> None:
        b = BatteryInfo(present=True, remaining_wh=36, full_wh=72)
        self.assertEqual(capacity_row(b, True), ("剩余 / 满充", "36.0 / 72.0 Wh"))
        self.assertEqual(capacity_row(b, False), ("满充容量", "72.0 Wh"))
        self.assertEqual(
            compact_battery(replace(b, charging=True, time_to_full_seconds=3600)),
            ("距充满", "1:00"),
        )
        self.assertEqual(
            compact_battery(
                replace(b, discharging=True, runtime_seconds=7200, runtime_sample_s=60)
            ),
            ("预计续航", "2:00"),
        )

    def test_report_omits_local_paths_and_foreground(self) -> None:
        status = SourceStatus("nvml", "GPU", "warn", "错误", r"C:\Users\Example\monitor.log")
        sample = replace(
            ac_sample(),
            nvml=status,
            background=BackgroundInfo(
                active_pct=18, foreground_name="LocalOnlyApp", foreground_excluded=True
            ),
        )
        report = build_report(sample)
        self.assertNotIn("LocalOnlyApp", report)
        self.assertNotIn("Example", report)
        self.assertIn("LocalOnlyApp", "\n".join(detail_lines(sample, local=True)))
        self.assertNotIn("50.0", build_report(sample, True))
        self.assertIn("采样中断", build_report(sample, True))

    def test_sensor_failure_does_not_reuse_battery_or_process_data(self) -> None:
        engine = MonitoringEngine()
        engine._latest = ac_sample()
        failed = engine._failed_snapshot(ValueError("test"))
        self.assertIsNone(failed.total_w)
        self.assertIsNone(failed.battery.percent)
        self.assertIsNone(failed.gpu.power_w)
        self.assertEqual(failed.background_source.state, "error")
        self.assertIn("ValueError", build_report(failed))

    def test_gpu_status_is_independent_on_timeout(self) -> None:
        poller = GpuSampler()
        poller._state = GpuNvmlReading(available=True, power_w=30, timestamp=time.time() - 5)
        poller._last_status = SourceStatus("nvml", "GPU", "ok", "GPU")
        _, age, status = poller.sample()
        self.assertGreater(age, 3.5)
        self.assertEqual(status.state, "warn")
        status.extra["age"] = age
        self.assertEqual(poller._last_status.state, "ok")
        self.assertNotIn("age", poller._last_status.extra)


class WindowTests(unittest.TestCase):
    def test_negative_origins_preserved(self) -> None:
        area = (-2560, 0, 0, 1528)
        rect = parse_geometry("1500x920+-2048+72")
        self.assertEqual(main_bounds(area, rect, 1.5), (1500, 920, -2048, 72))
        self.assertEqual(fit(area, (650, 70), (-2600, 1800)), (-2560, 1458))

    def test_invalid_or_disconnected_monitor_uses_work_area(self) -> None:
        self.assertIsNone(parse_geometry("wrong"))
        self.assertIsNone(parse_geometry("0x900+99+20"))
        for rect in (
            parse_geometry("2654x1564+-3162+609"),
            parse_geometry("1180x630+-1900+32"),
            None,
        ):
            w, h, x, y = main_bounds((0, 0, 1366, 720), rect, 1.0)
            self.assertGreaterEqual(x, 0)
            self.assertGreaterEqual(y, 0)
            self.assertLessEqual(x + w + 16, 1366)
            self.assertLessEqual(y + h + 44, 720)

    def test_legacy_and_invalid_config(self) -> None:
        with (
            TemporaryDirectory() as tmp,
            patch("notebook_power_monitor.config.CONFIG_PATH", Path(tmp) / "config.json"),
        ):
            file = Path(tmp) / "config.json"
            file.write_text(
                '{"main_geometry":"1100x716+-1300+0","floating_x":-760,"floating_visible":false,"history_seconds":[]}'
            )
            config = Config()
            self.assertEqual(config.get("floating_x"), -760)
            self.assertFalse(config.get("floating_visible"))
            self.assertEqual(config.get("history_seconds"), 90)
            config.set("history_seconds", 300)
            config.save()
            self.assertEqual(Config().get("history_seconds"), 300)
