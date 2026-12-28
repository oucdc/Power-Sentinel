"""Startup also works with read-only folders and no default TEMP."""

from __future__ import annotations

import logging
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, PropertyMock, patch

from notebook_power_monitor import util
from notebook_power_monitor.tray import TrayController


class StartupTests(unittest.TestCase):
    def test_writes_in_profile_without_resolving_temp(self) -> None:
        with (
            TemporaryDirectory() as profile,
            patch.dict(os.environ, APPDATA=profile),
            patch.object(util, "_APP_DIR", None),
            patch.object(util.tempfile, "gettempdir", side_effect=FileNotFoundError) as resolve,
        ):
            directory = util.app_data_dir()
            self.assertEqual(directory, Path(profile) / util.APP_ID)
            self.assertTrue(directory.is_dir())
            self.assertFalse(list(directory.iterdir()))
            resolve.assert_not_called()

    def test_local_profile_when_roaming_read_only(self) -> None:
        with (
            TemporaryDirectory() as profile,
            patch.dict(os.environ, APPDATA=str(Path(profile) / "file"), LOCALAPPDATA=profile),
            patch.object(util, "_APP_DIR", None),
            patch.object(util.tempfile, "gettempdir", side_effect=FileNotFoundError),
        ):
            (Path(profile) / "file").touch()
            self.assertEqual(util.app_data_dir(), Path(profile) / util.APP_ID)

    def test_read_only_launch_with_no_console_or_temp(self) -> None:
        logger = logging.Logger("read-only")
        with (
            patch.dict(os.environ, APPDATA="profile"),
            patch.object(util, "_APP_DIR", None),
            patch.object(util, "_writable_dir", return_value=False),
            patch.object(util.tempfile, "gettempdir", side_effect=FileNotFoundError),
            patch.object(sys, "stderr", None),
            patch.object(logging, "getLogger", return_value=logger),
            patch.object(logging.handlers, "RotatingFileHandler", side_effect=OSError),
        ):
            self.assertEqual(util.app_data_dir(), Path("profile") / util.APP_ID)
            self.assertIs(util.setup_logging(), logger)
            self.assertIsInstance(logger.handlers[0], logging.NullHandler)
            with patch.object(util, "LOG", logger):
                self.assertIsNone(util.log_path())

    def test_tray_unavailable_when_icon_setup_fails(self) -> None:
        tray = TrayController(Mock(), None)
        icon = Mock()
        type(icon).visible = PropertyMock(side_effect=OSError)
        with self.assertLogs(util.APP_ID, "ERROR"):
            tray._setup(icon)
        self.assertFalse(tray.available)
        icon.stop.assert_called_once()

    def test_tray_setup_after_shutdown_does_not_show_an_icon(self) -> None:
        tray = TrayController(Mock(), None)
        tray.stop()
        icon = Mock(visible=False)
        tray._setup(icon)
        self.assertFalse(icon.visible)
        self.assertFalse(tray.available)
        icon.stop.assert_called_once()
