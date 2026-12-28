# Notebook Power Monitor · 电量哨兵

English · [简体中文](README.zh-CN.md)

A Windows laptop monitor for power, battery life and background CPU activity. The interface is in Simplified Chinese. Extract the complete [release ZIP](https://github.com/oucdc/Power-Sentinel/releases) and open `电量哨兵.exe` with `_internal` alongside it.

![Example dashboard](docs/images/dashboard.png)

## Reading the dashboard

| Reading | Meaning |
| --- | --- |
| CPU + GPU 合计 | CPU package power plus discrete GPU power on AC |
| 电池放电功率 | Live battery output on DC |
| 整机功耗 | System power from Windows Power Meter when available as a fallback |
| 续航参考功耗 | Expected discharge rate based on recent activity |
| 预计续航 | Remaining energy in Wh divided by the reference rate in W |
| 距充满 | Energy needed to fill the battery divided by the median charging rate over the last 20 seconds |

The first 20 seconds of a discharge session show an initial estimate. A short application launch is visible in the live trace. The energy it consumes is reflected in the remaining capacity. Repeated launches contribute to the projected average, while a sustained change in load starts moving the forecast faster after roughly half a minute.

For example, 60 Wh at a steady 12 W gives five hours. A 12-second burst at 60 W uses 0.2 Wh. Returning to 12 W leaves about four hours and 59 minutes.

![Battery view with the reference power and projected runtime](docs/images/battery.png)

## Controls

- Select 30 seconds, 90 seconds or five minutes. Hover over the chart or focus it with Tab and use the arrow keys to inspect samples. Mean and peak readings follow the selected range.
- The background list ranks up to five processes by whole-machine CPU usage. The bars compare their relative usage. PIDs distinguish processes with the same name.
- Drag the floating bar to move it, double-click to open the dashboard or right-click for its menu. Runtime is shown in hours and minutes.
- Closing the dashboard normally keeps monitoring in the tray. Clear `关闭窗口时收至托盘` in the tray menu to exit on close. Launching the app again restores the running window.

![Floating bar](docs/images/floating-bar.png)

| Shortcut | Action |
| --- | --- |
| F1 | Open source status and diagnostics |
| Ctrl + Shift + F | Toggle the floating bar |
| Ctrl + Q | Quit |
| Esc | Close diagnostics or dismiss the chart inspector |

## Sources and diagnostics

![Source status and diagnostic details](docs/images/data-sources.png)

| Metric | Source |
| --- | --- |
| CPU package power | Windows RAPL energy counter |
| GPU power, temperature and utilisation | NVIDIA NVML |
| Battery charge, capacity and power | WMI and ACPI |
| System and process CPU usage | Windows system and process times |

A dash marks a missing reading. CPU and battery readings continue when the discrete GPU sleeps. The chart breaks at gaps in sampling. A change in power source starts a new series for the main reading and its statistics.

Press F1 to check the sensors, copy a diagnostic report or open the log folder. The app runs locally. It stores settings and logs under `%APPDATA%\NotebookPowerMonitor\` when writable. Copied reports omit the foreground application name and local log path.

## Run from source

Use Windows 10 or 11 with 64-bit Python 3.10 or later. From the [source repository](https://github.com/oucdc/Power-Sentinel), run the following commands.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m notebook_power_monitor
```

Launch with `--demo` for the demo view, `--no-floating` to hide the bar at startup or `--sources` to open diagnostics.

[Architecture and forecasting](docs/architecture.md) · [Build instructions](docs/releasing.md) · [Security](SECURITY.md) · [MIT license](LICENSE)
