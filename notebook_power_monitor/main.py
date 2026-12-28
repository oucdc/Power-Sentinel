"""Application shell, window lifecycle and refresh loop."""

from __future__ import annotations

import ctypes
import queue
import sys
import tempfile
import time
import tkinter as tk
import traceback
from collections.abc import Callable
from ctypes import wintypes
from pathlib import Path
from tkinter import messagebox

from .collector import DemoEngine, MonitoringEngine
from .config import Config
from .dialogs import SourceDialog
from .floating import FloatingBar
from .models import Snapshot
from .placement import display_scale, main_bounds, parse_geometry, work_area
from .readings import History, stale_sample
from .single_instance import SingleInstance
from .tray import TrayController
from .ui_cards import BatteryPanel, HeaderBar, PowerPanel, ProcessPanel
from .ui_theme import BG, Theme
from .util import (
    APP_NAME,
    APP_VERSION,
    LOG,
    app_data_dir,
    resource_icon_path,
)


def setup_dpi_awareness() -> None:
    # Per-monitor V2 keeps the app on the primary monitor from being bitmap
    # scaled when the user has a 150% secondary display.  Fall back gracefully
    # on older Windows versions.
    try:
        if ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            return
    except Exception:
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
        return
    except Exception:
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def set_app_user_model_id() -> None:
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            "Mechrevo.NotebookPowerMonitor"
        )
    except Exception:
        pass


def dark_title_bar(window: tk.Misc) -> None:
    try:
        window.update_idletasks()
        user32 = ctypes.windll.user32
        user32.GetAncestor.restype = ctypes.c_void_p
        user32.GetAncestor.argtypes = [ctypes.c_void_p, wintypes.UINT]
        hwnd = int(window.winfo_id())
        root_hwnd = user32.GetAncestor(hwnd, 2) or hwnd
        value = ctypes.c_int(1)
        for attribute in (20, 19):
            result = ctypes.windll.dwmapi.DwmSetWindowAttribute(
                root_hwnd, attribute, ctypes.byref(value), ctypes.sizeof(value)
            )
            if result == 0:
                break
    except Exception:
        pass


class PowerMonitorApp:
    def __init__(
        self,
        root: tk.Tk,
        config: Config,
        engine: MonitoringEngine | DemoEngine,
        demo: bool = False,
        single_instance: SingleInstance | None = None,
    ) -> None:
        self.root = root
        self.config = config
        self.engine = engine
        self.demo = demo
        self._closing = False
        self._tick_job: str | None = None
        self.single_instance = single_instance
        self._last_seq = -1
        self._stale = False
        self._last_render_stale = False
        self._history = History()
        self._shown = Snapshot(demo=demo)
        self._source_dialog: SourceDialog | None = None
        self._tray_hint_shown = False
        self._ui_queue: queue.SimpleQueue = queue.SimpleQueue()
        self.icon_path = resource_icon_path()
        self.tray = TrayController(self, self.icon_path)
        self.floating: FloatingBar | None = None

        root.title(APP_NAME)
        if demo:
            root.title("电量哨兵 · 演示模式")
        root.configure(bg=BG)
        root.option_add("*tearOff", False)
        if self.icon_path:
            try:
                root.iconbitmap(default=str(self.icon_path))
            except Exception:
                pass
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        root.report_callback_exception = self._report_callback_exception
        root.bind("<Map>", self._mapped, add="+")
        root.bind("<F1>", lambda _e: self.show_sources())
        root.bind("<Control-Shift-F>", lambda _e: self.toggle_floating())
        root.bind("<Control-q>", lambda _e: self.quit_app())

        self._build_window_geometry()
        self._build_ui()
        self._build_floating()
        self._restore_zoomed()

        self.engine.start()
        if self.single_instance is not None:
            self.single_instance.start_listener(lambda: self.post(self.show_main))
        self.root.after(500, self._start_tray)
        self._tick_job = self.root.after(300, self._tick)
        self.root.after(220, lambda: dark_title_bar(self.root))
        if self.config.get("floating_visible", True):
            self.root.after(260, self._show_initial_floating)
        self._render(self._shown, force=True)
        LOG.info("%s %s started (demo=%s)", APP_NAME, APP_VERSION, demo)

    # -- construction --------------------------------------------------
    def _build_window_geometry(self) -> None:
        saved = parse_geometry(self.config.get("main_geometry"))
        area = work_area(saved)
        self.theme = Theme(self.root, display_scale(area))
        t = self.theme
        w, h, x, y = main_bounds(area, saved, t.scale)
        self.root.minsize(t.s(960), t.s(600))
        self.root.geometry(f"{w}x{h}+{x}+{y}")
        # Tk initially estimates the non-client border at the primary DPI.
        # Request the same client size again when Windows has placed the frame.
        self.root.after(120, lambda: self._apply_client_size(w, h))
        LOG.info("Window %sx%s at %s,%s, scale %.2f, work area %s", w, h, x, y, t.scale, area)

    def _apply_client_size(self, width: int, height: int) -> None:
        if self.root.state() != "normal":
            return
        dx = width - self.root.winfo_width()
        dy = height - self.root.winfo_height()
        if (dx or dy) and abs(dx) < 60 and abs(dy) < 100:
            user = ctypes.windll.user32
            user.GetAncestor.restype = wintypes.HWND
            handle = wintypes.HWND(user.GetAncestor(self.root.winfo_id(), 2))
            rect = wintypes.RECT()
            if user.GetWindowRect(handle, ctypes.byref(rect)):
                user.SetWindowPos(
                    handle,
                    0,
                    0,
                    0,
                    rect.right - rect.left + dx,
                    rect.bottom - rect.top + dy,
                    0x0002 | 0x0004 | 0x0010,
                )

    def _build_ui(self) -> None:
        t = self.theme
        s = t.s
        shell = tk.Frame(self.root, bg=BG)
        shell.pack(fill="both", expand=True, padx=s(20), pady=(s(15), s(20)))
        self.header = HeaderBar(shell, t, self.show_sources, self.toggle_floating)
        self.header.pack(fill="x", pady=(0, s(15)))
        content = tk.Frame(shell, bg=BG)
        content.pack(fill="both", expand=True)
        content.grid_columnconfigure(0, weight=64, uniform="columns")
        content.grid_columnconfigure(1, weight=36, uniform="columns")
        content.grid_rowconfigure(0, weight=45, uniform="rows")
        content.grid_rowconfigure(1, weight=55, uniform="rows")
        self.power = PowerPanel(
            content, t, self._history, self.config.get("history_seconds"), self._set_period
        )
        self.power.grid(row=0, column=0, rowspan=2, sticky="nsew", padx=(0, s(14)))
        self.battery = BatteryPanel(content, t)
        self.battery.grid(row=0, column=1, sticky="nsew", pady=(0, s(14)))
        self.processes = ProcessPanel(content, t)
        self.processes.grid(row=1, column=1, sticky="nsew")

    def _set_period(self, seconds: int) -> None:
        self.config.set("history_seconds", seconds)
        self.config.save()

    def _mapped(self, event) -> None:
        if event.widget is self.root and not self._closing and hasattr(self, "power"):
            self._render(self._shown, force=True)

    def _build_floating(self) -> None:
        self.floating = FloatingBar(self, self.root, self.theme)
        self.header.set_floating_visible(False)

    def _restore_zoomed(self) -> None:
        if self.config.get("main_zoomed"):
            try:
                self.root.state("zoomed")
            except tk.TclError:
                pass

    def _start_tray(self) -> None:
        self.tray.start()
        if self.tray.available:
            self.tray.update(self._shown, self._stale)

    def _show_initial_floating(self) -> None:
        if self.floating and not self._closing and not self.floating.visible:
            self.floating.show()

    # -- callbacks -----------------------------------------------------
    @property
    def floating_visible(self) -> bool:
        return bool(self.floating and self.floating.visible)

    def show_main(self) -> None:
        if self._closing:
            return
        try:
            self.root.deiconify()
            self.root.lift()
            self.root.focus_force()
            if self._source_dialog is not None:
                self._source_dialog.focus()
        except tk.TclError:
            pass

    def show_sources(self) -> None:
        if self._closing:
            return
        self.show_main()
        snap = self._shown
        if self._source_dialog is not None:
            self._source_dialog.update_snapshot(snap, self._stale)
            self._source_dialog.focus()
            return
        self._source_dialog = SourceDialog(self, self.root, self.theme, snap, self._stale)
        self.root.after(
            100, lambda: dark_title_bar(self._source_dialog.win) if self._source_dialog else None
        )

    def on_source_dialog_closed(self, dialog: SourceDialog) -> None:
        if self._source_dialog is dialog:
            self._source_dialog = None

    def toggle_floating(self) -> None:
        if not self.floating:
            return
        self.floating.toggle()

    def toggle_close_to_tray(self) -> None:
        self.config.set("close_to_tray", not self.config.get("close_to_tray"))
        self.config.save()
        self.tray.refresh_menu()

    def on_floating_visibility(self, visible: bool) -> None:
        self.header.set_floating_visible(visible)
        if visible and self.floating:
            self.floating.update(self._shown, self._stale)
        self.tray.refresh_menu()

    def post(self, func: Callable[[], None]) -> None:
        """Queue a callback for the Tk thread.

        Tray callbacks run on worker threads.  Calling Tk directly from those
        threads is not safe, so all UI work is funnelled through the main-loop
        tick.
        """
        if self._closing:
            return
        self._ui_queue.put(func)

    def _drain_ui_queue(self) -> None:
        while not self._closing:
            try:
                func = self._ui_queue.get_nowait()
            except queue.Empty:
                return
            try:
                func()
            except Exception:
                LOG.exception("Queued UI callback failed")

    # -- refresh -------------------------------------------------------
    def _tick(self) -> None:
        if self._closing:
            return
        self._drain_ui_queue()
        if self._closing:
            return
        try:
            snap = self.engine.latest()
            self._stale = stale_sample(snap, time.time())
            new_data = snap.seq != self._last_seq
            changed = self._stale != self._last_render_stale
            if changed and self._stale:
                self._history.clear()
            if new_data or changed:
                if snap.seq and not self._stale:
                    self._history.append(snap)
                self._shown = Snapshot(demo=self.demo) if self._stale else snap
                self._render(self._shown)
                self._last_render_stale = self._stale
                self._last_seq = snap.seq
        except Exception:
            LOG.exception("UI refresh failed")
            try:
                with open(
                    Path(tempfile.gettempdir()) / "NotebookPowerMonitor-ui-error.log",
                    "a",
                    encoding="utf-8",
                ) as handle:
                    traceback.print_exc(file=handle)
            except Exception:
                pass
        finally:
            if not self._closing:
                self._tick_job = self.root.after(300, self._tick)

    def _render(self, snap: Snapshot, force: bool = False) -> None:
        stale = self._stale
        if force or self.root.winfo_ismapped():
            self.header.update_status(snap, stale)
            self.power.show(snap, stale)
            self.battery.show(snap, stale)
            self.processes.show(snap, stale)
        if self.floating and self.floating.visible:
            self.floating.update(snap, stale)
        if self.tray.available:
            self.tray.update(snap, stale)
        if self._source_dialog is not None:
            self._source_dialog.update_snapshot(snap, stale)

    # -- lifecycle -----------------------------------------------------
    def _save_window_state(self) -> None:
        try:
            if self.root.state() == "zoomed":
                self.config.set("main_zoomed", True)
            elif self.root.state() == "normal":
                self.config.set("main_zoomed", False)
                geometry = self.root.geometry()
                if parse_geometry(geometry):
                    self.config.set("main_geometry", geometry)
            self.config.set("floating_visible", bool(self.floating and self.floating.visible))
            self.config.save()
        except Exception:
            LOG.exception("Failed to save window state")

    def on_close(self) -> None:
        if self._closing:
            return
        self._save_window_state()
        if self.tray.available and self.config.get("close_to_tray"):
            if self._source_dialog is not None:
                self._source_dialog.close()
            try:
                self.root.withdraw()
            except tk.TclError:
                pass
            if not self._tray_hint_shown:
                self._tray_hint_shown = True
                self.tray.notify(
                    "已收至托盘，点击图标可打开主窗口。",
                    "电量哨兵",
                )
        else:
            self.quit_app()

    def quit_app(self) -> None:
        if self._closing:
            return
        self._closing = True
        LOG.info("Exiting")
        if self._tick_job:
            try:
                self.root.after_cancel(self._tick_job)
            except Exception:
                pass
        self._save_window_state()
        try:
            self.engine.stop()
        except Exception:
            LOG.exception("Engine stop failed")
        try:
            self.tray.stop()
        except Exception:
            LOG.exception("Tray stop failed")
        if self.floating:
            try:
                self.floating.destroy()
            except Exception:
                pass
        if self._source_dialog is not None:
            try:
                self._source_dialog.win.destroy()
            except Exception:
                pass
            self._source_dialog = None
        if self.single_instance is not None:
            try:
                self.single_instance.close()
            except Exception:
                pass
        try:
            self.root.destroy()
        except tk.TclError:
            pass

    def _report_callback_exception(self, exc, value, tb) -> None:
        LOG.exception("Unhandled Tk callback exception", exc_info=(exc, value, tb))
        try:
            messagebox.showerror(
                "电量哨兵遇到错误",
                f"{value}\n\n日志文件\n{app_data_dir() / 'monitor.log'}",
                parent=self.root,
            )
        except Exception:
            pass


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    demo = "--demo" in argv
    no_floating = "--no-floating" in argv
    setup_dpi_awareness()
    set_app_user_model_id()
    config = Config()
    if no_floating:
        config.set("floating_visible", False)
    instance = SingleInstance()
    if instance.already_running:
        instance.signal_existing()
        instance.close()
        return 0
    try:
        root = tk.Tk(className="NotebookPowerMonitor")
    except tk.TclError as exc:
        LOG.exception("Could not create Tk root")
        instance.close()
        try:
            ctypes.windll.user32.MessageBoxW(
                None,
                f"无法初始化图形界面：{exc}",
                "电量哨兵",
                0x10,
            )
        except Exception:
            pass
        return 1
    try:
        engine: MonitoringEngine | DemoEngine
        if demo:
            engine = DemoEngine(interval=1.0)
        else:
            engine = MonitoringEngine(interval=1.0)
        app = PowerMonitorApp(root, config, engine, demo=demo, single_instance=instance)
        if demo:
            LOG.info("Demo mode enabled")
        if "--sources" in argv:
            root.after(1200, app.show_sources)
        root.mainloop()
        instance.close()
        return 0
    except Exception:
        LOG.exception("Fatal application error")
        try:
            messagebox.showerror(
                "电量哨兵启动失败",
                f"程序启动失败，详情见日志：\n{app_data_dir() / 'monitor.log'}",
                parent=root,
            )
        except Exception:
            pass
        instance.close()
        try:
            root.destroy()
        except Exception:
            pass
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
