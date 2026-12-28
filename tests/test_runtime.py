"""Deterministic playback of office, launch and video workloads."""

from __future__ import annotations

import random
import statistics
import unittest
from dataclasses import replace

from notebook_power_monitor.battery import BatteryRaw
from notebook_power_monitor.collector import MonitoringEngine
from notebook_power_monitor.runtime import DischargeForecast


def replay(power: list[float], interval: float = 1.0) -> list[float]:
    model = DischargeForecast()
    predictions = []
    for index, watts in enumerate(power):
        estimate = model.update(index * interval, watts)
        assert estimate is not None
        predictions.append(estimate)
    return predictions


class RuntimeTests(unittest.TestCase):
    def test_launch_spends_energy_once_and_preserves_live_watts(self) -> None:
        engine = MonitoringEngine()
        raw = BatteryRaw(
            present=True,
            ac_online=False,
            direction="discharging",
            discharging=True,
            remaining_wh=60,
            power_w=12,
        )
        for second in range(121):
            before, _ = engine._runtime_estimate(raw, now=second)
        self.assertEqual(before, 5 * 3600)
        for second in range(1, 13):
            launch = replace(raw, remaining_wh=60 - 60 * second / 3600, power_w=60)
            after, _ = engine._runtime_estimate(launch, now=120 + second)
            self.assertEqual(engine._select_total(launch, 30, 20, None)[0], 60)
        # 0.2 Wh spent during the launch is exactly one minute at 12 W.
        self.assertAlmostEqual(after, 299 * 60)
        self.assertAlmostEqual(engine._runtime_power_w, 12)

    def test_launch_already_in_progress_at_unplug(self) -> None:
        for dt in (0.5, 1, 2, 5):
            with self.subTest(interval=dt):
                # A launch spans the first twelve seconds after unplugging.
                trace = replay([60 if i * dt < 12 else 12 for i in range(1 + int(90 / dt))], dt)
                self.assertEqual(trace[0], 60)
                self.assertAlmostEqual(trace[int(20 / dt)], 12)
                self.assertAlmostEqual(trace[-1], 12)

    def test_initial_dip_and_initial_spike_need_confirmation(self) -> None:
        dip = replay([40] * 9 + [8] * 4 + [40] * 25)
        self.assertAlmostEqual(min(dip), 40)
        spike = replay([12] * 7 + [60] * 17 + [12] * 60)
        self.assertAlmostEqual(max(spike), 12)

    def test_modest_sustained_change_and_return(self) -> None:
        # A light video workload can be just a few watts above office work.
        trace = replay([12] * 300 + [15] * 120 + [12] * 120)
        self.assertAlmostEqual(trace[389], 15, delta=0.3)
        self.assertAlmostEqual(trace[509], 12, delta=0.3)

    def test_short_launch_at_different_sampling_intervals(self) -> None:
        for dt in (0.5, 1, 2, 5):
            with self.subTest(interval=dt):
                trace = replay([12] * int(120 / dt) + [80] * int(20 / dt) + [12] * int(60 / dt), dt)
                self.assertAlmostEqual(max(trace), 12)

    def test_burst_ending_at_change_threshold_recovers(self) -> None:
        trace = replay([12] * 121 + [60] * 30 + [12] * 60)
        self.assertLessEqual(max(trace[-60:]), trace[-61])
        self.assertLess(abs(trace[-1] - 12), 0.3)

    def test_repeated_video_lookups_count_towards_future_drain(self) -> None:
        trace = replay(([12] * 50 + [60] * 10) * 12)
        self.assertAlmostEqual(statistics.mean(trace[-180:]), 20, delta=0.6)

    def test_sustained_video_and_return_to_office_with_noisy_meter(self) -> None:
        rng = random.Random(905)
        for high in (18, 30, 60):
            with self.subTest(high=high):
                values = [w + rng.uniform(-2, 2) for w in [12] * 180 + [high] * 150 + [12] * 150]
                trace = replay(values)
                self.assertAlmostEqual(trace[179 + 90], high, delta=high * 0.06)
                self.assertAlmostEqual(trace[329 + 90], 12, delta=1)
                for a, b in zip(trace[10:-1], trace[11:], strict=True):
                    self.assertLess(abs(b / a - 1), 0.055)

    def test_missing_invalid_and_stale_readings(self) -> None:
        model = DischargeForecast()
        for i in range(61):
            model.update(i, 14)
        for i, value in enumerate((None, 0, -1, float("nan"), float("inf"))):
            self.assertIsNone(model.update(61 + i, value))
        self.assertEqual(model.update(66, 50), 14)
        self.assertAlmostEqual(model.duration, 60)
        self.assertEqual(model.update(81, 24), 24)
        self.assertEqual(model.duration, 0)
        self.assertEqual(model.update(10, 10), 10)

    def test_time_weighted_even_with_irregular_updates(self) -> None:
        model = DischargeForecast()
        for t in range(0, 301, 5):
            model.update(t, 12)
            if t < 300:
                model.update(t + 1, 14)
        self.assertAlmostEqual(model.duration, 300)
        self.assertAlmostEqual(model.update(300, 12), 12.4, delta=0.04)

    def test_brief_meter_dropout_before_launch_preserves_dc_baseline(self) -> None:
        engine = MonitoringEngine()
        office = BatteryRaw(
            present=True,
            ac_online=False,
            discharging=True,
            direction="discharging",
            remaining_wh=60,
            power_w=12,
        )
        for second in range(100):
            engine._runtime_estimate(office, second)
        missing = BatteryRaw(present=True, ac_online=False)
        self.assertEqual(engine._runtime_estimate(missing, 100), (None, None))
        self.assertIsNone(engine._runtime_power_w)
        launch = replace(office, power_w=60)
        self.assertEqual(engine._runtime_estimate(launch, 102), (18000, None))
        self.assertEqual(engine._runtime_estimate(missing, 105), (None, None))
        self.assertEqual(engine._runtime_estimate(launch, 120), (3600, None))

    def test_direction_changes_drop_history(self) -> None:
        engine = MonitoringEngine()
        raw = BatteryRaw(
            present=True,
            ac_online=False,
            direction="discharging",
            discharging=True,
            remaining_wh=36,
            full_wh=72,
            power_w=12,
        )
        for i in range(61):
            engine._runtime_estimate(raw, i)
        # Battery-assisted AC power does not predict time until unplugged.
        self.assertEqual(engine._runtime_estimate(replace(raw, ac_online=True), 61), (None, None))
        charging = replace(
            raw, direction="charging", ac_online=True, charging=True, discharging=False, power_w=18
        )
        self.assertEqual(engine._runtime_estimate(charging, 62), (None, 7200))
        self.assertEqual(
            engine._runtime_estimate(replace(charging, power_w=None), 63), (None, None)
        )
        self.assertEqual(engine._runtime_estimate(replace(raw, power_w=36), 65), (3600, None))
        self.assertEqual(engine._runtime_estimate(replace(raw, power_w=None), 66), (None, None))
        self.assertIsNone(engine._runtime_power_w)

    def test_remaining_capacity_required(self) -> None:
        engine = MonitoringEngine()
        raw = BatteryRaw(present=True, direction="discharging", power_w=12)
        self.assertEqual(engine._runtime_estimate(raw, 2), (None, None))
        self.assertEqual(engine._runtime_estimate(replace(raw, remaining_wh=0), 3), (0, None))
