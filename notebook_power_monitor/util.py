"""Small helpers: formatting, paths, logging and Win32 resource access."""

from __future__ import annotations

import logging
import logging.handlers
import math
import os
import sys
import tempfile
import time
from collections.abc import Iterator
from pathlib import Path

from . import __app_name__, __version__

APP_ID = "NotebookPowerMonitor"
APP_NAME = __app_name__
APP_VERSION = __version__
_APP_DIR: Path | None = None


def _writable_dir(path: Path) -> bool:
    try:
        path.mkdir(parents=True, exist_ok=True)
        # An explicit directory also works when the system temp folder is
        # unavailable. Concurrent instances must never share a probe file.
        with tempfile.TemporaryFile(dir=path) as probe:
            probe.write(b"ok")
        return True
    except OSError:
        return False


def _data_locations() -> Iterator[Path]:
    for variable in ("APPDATA", "LOCALAPPDATA"):
        value = os.environ.get(variable)
        if value:
            yield Path(value) / APP_ID
    yield Path(sys.executable).parent / f"{APP_ID}-data"
    # Resolving the system temp directory itself can raise FileNotFoundError.
    try:
        yield Path(tempfile.gettempdir()) / APP_ID
    except OSError:
        return


def app_data_dir() -> Path:
    """Use the first writable location, or read existing settings in place."""
    global _APP_DIR
    if _APP_DIR is None:
        locations = _data_locations()
        first = next(locations)
        if _writable_dir(first):
            _APP_DIR = first
        else:
            _APP_DIR = next((path for path in locations if _writable_dir(path)), first)
    return _APP_DIR


def resource_path(relative: str) -> Path:
    """Resolve a packaged asset both in source and in a PyInstaller build."""
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return Path(base) / relative
    return Path(__file__).resolve().parent / relative


def setup_logging() -> logging.Logger:
    logger = logging.getLogger(APP_ID)
    logger.setLevel(logging.INFO)
    if logger.handlers:
        return logger
    formatter = logging.Formatter("%(asctime)s %(levelname)s [%(threadName)s] %(message)s")
    # In a console build (and in normal source runs) expose tracebacks on
    # stderr as well, which makes a silently failing UI tick diagnosable.
    if sys.stderr is not None:
        try:
            stream = logging.StreamHandler(sys.stderr)
            stream.setFormatter(formatter)
            logger.addHandler(stream)
        except Exception:
            pass
    path: Path | None = None
    try:
        path = app_data_dir() / "monitor.log"
        handler = None
        last_error: Exception | None = None
        for _attempt in range(4):
            try:
                handler = logging.handlers.RotatingFileHandler(
                    path, maxBytes=768 * 1024, backupCount=2, encoding="utf-8"
                )
                break
            except PermissionError as exc:
                last_error = exc
                time.sleep(0.15)
        if handler is None:
            raise last_error or PermissionError(str(path))
        handler.setFormatter(formatter)
        logger.addHandler(handler)
        logger.info("Logging to %s", path)
    except Exception:
        try:
            fallback = Path(tempfile.gettempdir()) / f"{APP_ID}-monitor.log"
            handler = logging.handlers.RotatingFileHandler(
                fallback, maxBytes=512 * 1024, backupCount=1, encoding="utf-8"
            )
            handler.setFormatter(formatter)
            logger.addHandler(handler)
            logger.exception("Primary log path failed (%s); using %s", path, fallback)
        except Exception:
            if not logger.handlers:
                logger.addHandler(logging.NullHandler())
            logger.exception("Could not create any log file")
    return logger


LOG = setup_logging()


def log_path() -> Path | None:
    for handler in LOG.handlers:
        if isinstance(handler, logging.FileHandler):
            return Path(handler.baseFilename)
    return None


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def is_number(value: object) -> bool:
    try:
        v = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return False
    return math.isfinite(v)


def fmt_power(value: float | None, digits: int = 1, dash: str = "—") -> str:
    if not is_number(value):
        return dash
    v = float(value)  # type: ignore[arg-type]
    if v < 0:
        return dash
    return f"{v:.{digits}f}"


def fmt_pct(value: float | None, digits: int = 1, dash: str = "—") -> str:
    if not is_number(value):
        return dash
    return f"{clamp(float(value), 0.0, 100.0):.{digits}f}%"


def fmt_wh(value: float | None) -> str:
    if not is_number(value):
        return "—"
    return f"{float(value):.1f} Wh"


def fmt_runtime(seconds: float | None) -> str:
    if not is_number(seconds):
        return "—"
    s = max(0.0, float(seconds))
    total_min = int(round(s / 60.0))
    if total_min < 1:
        return "不足 1 分钟"
    if total_min < 60:
        return f"{total_min} 分钟"
    hours, minutes = divmod(total_min, 60)
    if hours >= 24:
        days, hours = divmod(hours, 24)
        return f"{days} 天 {hours} 小时"
    return f"{hours} 小时 {minutes:02d} 分"


def fmt_short_runtime(seconds: float | None) -> str:
    if not is_number(seconds):
        return "—"
    s = max(0.0, float(seconds))
    total_min = int(round(s / 60.0))
    if total_min < 1:
        return "<1 分"
    hours, minutes = divmod(total_min, 60)
    if hours >= 24:
        return f"{hours // 24}天{hours % 24}时"
    return f"{hours}:{minutes:02d}"


def fmt_age(seconds: float | None) -> str:
    if not is_number(seconds):
        return "—"
    s = max(0.0, float(seconds))
    if s < 1.5:
        return "刚刚"
    if s < 60:
        return f"{int(s)} 秒前"
    return f"{int(s // 60)} 分钟前"


def fmt_clock(ts: float | None = None) -> str:
    return time.strftime("%H:%M:%S", time.localtime(ts or time.time()))


def short_name(name: str, limit: int = 26) -> str:
    clean = (name or "").strip()
    if clean.lower().endswith(".exe"):
        clean = clean[:-4]
    if len(clean) <= limit:
        return clean
    return clean[: limit - 1] + "…"


def format_hw_path(path: str) -> str:
    if not path:
        return "未设置"
    return path


def resource_icon_path() -> Path | None:
    for rel in ("assets/app.ico", "assets/icon.ico"):
        p = resource_path(rel)
        if p.is_file():
            return p
    return None


def open_path(path: str | Path) -> None:
    try:
        os.startfile(str(path))  # type: ignore[attr-defined]
    except Exception:
        LOG.exception("Could not open path: %s", path)
