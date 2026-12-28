"""Estimate future battery drain independently from the instantaneous power trace."""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass

INITIAL_S = 20
HISTORY_S = 300
BURST_GAP_S = 8
CHANGE_S = 30
MAX_GAP_S = 12


@dataclass(frozen=True)
class Interval:
    start: float
    end: float
    watts: float

    @property
    def duration(self) -> float:
        return self.end - self.start


def _median(samples: list[Interval]) -> float:
    """Weighted by elapsed seconds so irregular polling preserves the workload mix."""
    half = sum(sample.duration for sample in samples) / 2
    for sample in sorted(samples, key=lambda sample: sample.watts):
        half -= sample.duration
        if half <= 0:
            return sample.watts
    return samples[-1].watts


def _repeated_energy(samples: list[Interval], normal: float) -> float:
    """The forecast counts a burst only to the degree it has repeated.

    Group nearby readings into one launch. Cap the largest excursion's
    predicted contribution at that of all the other excursions combined.
    A single launch has already been paid for in the remaining Wh.
    """
    bursts: list[float] = []
    last = None
    for s in samples:
        if last is None or s.start - last >= BURST_GAP_S:
            bursts.append(0.0)
        bursts[-1] += abs(s.watts - normal) * s.duration
        last = s.end
    total = sum(bursts)
    return min(total, 2 * (total - max(bursts, default=0.0)))


def _typical_power(samples: list[Interval], middle: float) -> float:
    ordinary = [s for s in samples if 0.70 * middle <= s.watts <= 1.30 * middle]
    if not ordinary:
        return _median(samples)
    normal = sum(s.watts * s.duration for s in ordinary) / sum(s.duration for s in ordinary)
    elapsed = sum(s.duration for s in samples)
    extra = _repeated_energy([s for s in samples if s.watts > 1.30 * middle], normal)
    saved = _repeated_energy([s for s in samples if s.watts < 0.70 * middle], normal)
    return normal + (extra - saved) / elapsed


class DischargeForecast:
    """Smooth future drain separately from the live, unfiltered watts."""

    def __init__(self) -> None:
        self.samples: deque[Interval] = deque()
        self.reset()

    def reset(self) -> None:
        self.samples.clear()
        self._reference: float | None = None
        self._last: float | None = None
        self._center = 0.0
        self._change_start: float | None = None
        self._fast_until = 0.0
        self._missing = False

    @property
    def duration(self) -> float:
        return sum(s.duration for s in self.samples)

    def _startup_drop(self) -> float | None:
        """Detect a launch already in progress at the first battery reading."""
        lower = []
        for sample in reversed(self.samples):
            if sample.watts >= self._center * 0.7:
                break
            lower.append(sample)
        # A confirmed drop during warm-up can replace an all-spike baseline.
        # An upward spike still has to pass the sustained-change test.
        if len(lower) >= 2 and sum(s.duration for s in lower) >= 5:
            return _median(lower)
        return None

    def _target(self, now: float) -> float:
        # Keep the original workload during a provisional change. If a launch
        # ends just as it crosses the threshold the forecast can recover at once.
        recent = [s for s in self.samples if s.end > now - CHANGE_S]
        high, low = self._center * 1.08, self._center * 0.92
        above = sum(s.end - max(s.start, now - CHANGE_S) for s in recent if s.watts > high)
        below = sum(s.end - max(s.start, now - CHANGE_S) for s in recent if s.watts < low)
        middle = _median(recent)
        shifted = (
            above >= 0.9 * CHANGE_S and middle > self._center * 1.15 and recent[-1].watts > high
        ) or (below >= 0.9 * CHANGE_S and middle < self._center * 0.85 and recent[-1].watts < low)
        if shifted:
            if self._change_start is None:
                self._change_start = now
            self._fast_until = now + CHANGE_S
            if now - self._change_start >= CHANGE_S:
                self.samples = deque(recent)
                self._center = middle
                self._change_start = None
            return _typical_power(recent, middle)
        self._change_start = None
        if self.duration > 120:
            self._center = _median(list(self.samples))
        return _typical_power(list(self.samples), self._center)

    def update(self, now: float, watts: float | None) -> float | None:
        if self._last is not None and (now < self._last or now - self._last > MAX_GAP_S):
            self.reset()
        if watts is None or not math.isfinite(watts) or watts <= 0.05:
            self._missing = True
            return None
        if self._last is None:
            self._last, self._reference, self._center = now, watts, watts
            self._missing = False
            return watts
        if self._missing:
            # Skip the unobserved interval instead of filling it with the next value.
            self._missing = False
            self._last = now
            self._change_start = None
            return self._reference
        dt = now - self._last
        if dt < 0.1:
            return self._reference
        self.samples.append(Interval(self._last, now, watts))
        self._last = now
        while self.samples[0].end <= now - HISTORY_S:
            self.samples.popleft()
        head = self.samples[0]
        if head.start < now - HISTORY_S:
            self.samples[0] = Interval(now - HISTORY_S, head.end, head.watts)
        previous = self._reference
        duration = self.duration
        if previous is None or duration <= 5:
            self._center = _median(list(self.samples))
            self._reference = self._center
        elif duration <= INITIAL_S and (lower := self._startup_drop()) is not None:
            self._center = self._reference = lower
        else:
            target = self._target(now)
            # Never extend a large correction against a clear reversal of load.
            if (target > previous and watts < 0.7 * previous) or (
                target < previous and watts > 1.3 * previous
            ):
                return previous
            tau = 12 if now < self._fast_until or duration < 60 else 35
            alpha = -math.expm1(-dt / tau)
            adjusted = previous + alpha * (target - previous)
            limit = math.exp(0.05 * dt)
            self._reference = max(previous / limit, min(previous * limit, adjusted))
        return self._reference
