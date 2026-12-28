# 电量哨兵

[English](README.md) · 简体中文

在 Windows 笔记本上查看实时功耗、剩余续航和后台 CPU 占用。解压 [发布包](https://github.com/oucdc/Power-Sentinel/releases)，保留同目录的 `_internal`，双击 `电量哨兵.exe`。

![电量哨兵主窗口示例](docs/images/dashboard.png)

## 看懂功耗与续航

| 读数 | 含义 |
| --- | --- |
| CPU + GPU 合计 | 插电时显示处理器封装和独立显卡的功耗之和 |
| 电池放电功率 | 使用电池时，电池此刻输出的功率 |
| 整机功耗 | 设备提供 Windows Power Meter 时的备用读数 |
| 续航参考功耗 | 根据最近的电池放电情况估算接下来的平均功耗 |
| 预计续航 | 当前剩余容量（Wh）除以续航参考功耗（W） |
| 距充满 | 剩余待充容量除以最近 20 秒的充电功率中位数 |

刚开始使用电池时，前 20 秒显示「初估续航」。打开应用、加载视频产生的短时峰值会出现在曲线上。剩余容量已经计入这段耗电，偶发峰值对后续预测的影响很小。反复打开视频时，预测会逐步纳入这些额外开销。持续切换到新负载约半分钟后，预测会加快调整。

比如电池还剩 60 Wh，办公功耗为 12 W，预计可用 5 小时。短时以 60 W 运行 12 秒，耗电 0.2 Wh。回到原来的办公负载，预计还可用约 4 小时 59 分钟。

![电池供电与续航示例](docs/images/battery.png)

## 日常操作

- **查趋势**　选择 30 秒、90 秒或 5 分钟。鼠标移到曲线上可以查看当时的读数，也可以用 Tab 选中图表后按左右方向键逐点查看。平均值和峰值随时间范围更新。
- **查进程**　后台列表按 CPU 占用排序，显示占用最高的五个进程。进程号（PID）用于区分同名进程。短条比较列表内的相对大小，百分比按全机 CPU 计算。
- **用悬浮条**　拖动调整位置，双击打开主窗口，右键打开菜单。时间按小时和分钟显示。
- **收至托盘**　默认关闭主窗口后继续监测。在托盘菜单中取消「关闭窗口时收至托盘」，即可改为关闭时退出。再次启动程序会唤醒已有窗口。

![悬浮条](docs/images/floating-bar.png)

| 快捷键 | 操作 |
| --- | --- |
| F1 | 打开数据源与诊断 |
| Ctrl + Shift + F | 显示或隐藏悬浮条 |
| Ctrl + Q | 退出程序 |
| Esc | 关闭诊断窗口或收起图表提示 |

## 数据源与诊断

![数据源与诊断示例](docs/images/data-sources.png)

| 项目 | 来源 |
| --- | --- |
| CPU 功耗 | Windows RAPL 能量计数器 |
| GPU 功耗、温度和占用率 | NVIDIA 驱动提供的 NVML |
| 电量、容量、充放电功率 | WMI 和 ACPI 电池接口 |
| CPU 占用 | Windows 系统与进程计时器 |

「—」表示当前缺少读数。独显休眠时，CPU 和电池仍可单独查看。切换供电方式后，主功耗曲线和统计使用新来源的数据。图表在缺测处断开。

按 F1 可以查看每个数据源的状态、复制诊断信息或打开日志目录。应用在本机运行。配置与日志优先存放在 `%APPDATA%\NotebookPowerMonitor\`，复制的诊断信息省略前台应用名和本机日志路径。

## 源码运行

适用于 Windows 10 / 11 和 64 位 Python 3.10 及以上版本。获取 [项目源码](https://github.com/oucdc/Power-Sentinel) 后，在项目根目录运行以下命令。

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m notebook_power_monitor
```

使用 `--demo` 查看演示模式，`--no-floating` 启动时隐藏悬浮条，`--sources` 打开诊断窗口。

[架构与预测方法](docs/architecture.md) · [构建说明](docs/releasing.md) · [安全报告](SECURITY.md) · [MIT 许可](LICENSE)
