# Architecture

The application samples a Windows laptop once a second. Each collection cycle produces a `Snapshot` for the dashboard, diagnostics, floating bar and tray.

```text
Windows RAPL and Power Meter ─┐
NVIDIA NVML ──────────────────┤
WMI and ACPI battery ─────────┼─► MonitoringEngine ─► Snapshot ─► Tk and tray
Win32 system and CPU times ───┘         │
                                        └─ DischargeForecast
```

## Readings

- `rapl.py` reads the CPU package energy counter and Windows Power Meter with PDH.
- `gpu.py` polls NVML on a dedicated thread. An error, a zero power reading or a sample older than 3.5 seconds clears the GPU metrics.
- `battery.py` uses the ACPI interface for battery capacity and queries `root\wmi` through pywin32 for live charge, voltage and power. It falls back to the device status and Windows power status.
- `processes.py` normalises process times by logical CPU count. It excludes idle and the foreground PID from the ranking. The aggregate uses system activity minus measured foreground CPU.
- `collector.py` chooses battery discharge on DC and the CPU package plus discrete GPU sum on AC. Windows Power Meter supplies the fallback. Missing readings use `None`.

## Predicting battery life

`runtime.py` keeps up to five minutes of discharge intervals in memory. Each interval is weighted by its duration. The instantaneous battery reading drives the live chart. A separate reference rate drives the estimated runtime.

1. The median of the first few seconds sets a baseline. During the first 20 seconds, a drop of more than 30% across at least two intervals lasting five seconds in total can replace a high startup baseline. Readings within 30% of that baseline form the ordinary load.
2. For higher or lower readings, excursions separated by less than eight seconds count as one event. The largest event contributes at most the combined excess energy of the other events. This limits the effect of a one-off launch while retaining recurring costs.
3. A sustained load change uses the most recent 30 seconds. At least 27 seconds must be more than 8% above or below the baseline, with a median change above 15% in the same direction. During the transition the previous workload remains available in case the user switches back. Another 30 seconds of consistent activity establishes the new baseline.
4. Exponential smoothing and an elapsed-time limit on changes keep the displayed estimate steady. Remaining Wh divided by the reference watts gives hours left. The chart range is independent of this calculation.

Power changes reset the estimate. A missing discharge reading suspends the forecast and a gap longer than 12 seconds resets it. The charge-time calculation uses a separate 20-second median.

Run `python -m unittest discover -s tests -p test_runtime.py` to replay brief launches, repeated lookups, sustained video loads, recovery and missing readings.

## Windows and history

`main.py` owns the Tk loop. Tray and single-instance callbacks post work through a queue. The collector and NVML sampler close their own resources on shutdown. The application retains its chart history while the dashboard is hidden and skips drawing it until the window is restored.

`readings.py` stores timestamped values. Changing the primary power source clears its series and preserves the independent CPU and GPU histories. `ui_chart.py` breaks the lines at missing samples. `placement.py` checks saved windows against the active displays and their work areas.

## Local files

The first writable directory is used in this order.

1. `%APPDATA%\NotebookPowerMonitor\`
2. `%LOCALAPPDATA%\NotebookPowerMonitor\`
3. `NotebookPowerMonitor-data\` alongside the executable
4. A temporary directory

`config.json` stores window placement, floating-bar visibility, tray behaviour and the selected chart range. `monitor.log` rotates at 768 KiB and keeps two backups. Diagnostic reports are assembled on the device.

See [releasing.md](releasing.md) for the Windows build and verification steps.
