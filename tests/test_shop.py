import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QUrl

from monitor.db import DB
from monitor.shop import trusted
from monitor.ui import CONFIG, W, Window


class SearchTests(unittest.TestCase):
    def test_navigation(self):
        self.assertTrue(trusted(QUrl("https://www.goofish.com/search")))
        for url in [
            "https://goofish.com.other.net",
            "file:///settings",
            "http://www.goofish.com",
            "https://www.goofish.com:8443",
        ]:
            self.assertFalse(trusted(QUrl(url)))

    def test_quick_search(self):
        _app = W.QApplication.instance() or W.QApplication([])
        with tempfile.TemporaryDirectory() as d:
            db = DB(Path(d) / "data.db")
            win = Window(db, CONFIG.copy())
            win.keyword.setText("闪600")
            win.cap.setValue(23000)
            win.region.setText("重庆")
            with patch.object(win.shop, "open") as visit:
                win.quick()
                db.query("UPDATE tasks SET active=0")
                win.quick()
                self.assertEqual(
                    visit.call_args.args[0].toString(),
                    "https://www.goofish.com/search?q=闪600",
                )
            self.assertEqual(db.query("SELECT active FROM tasks"), [(1,)])
            data = json.loads(db.query("SELECT data FROM tasks")[0][0])
            self.assertEqual(
                (data["source"], data["high"], data["area"]),
                ("闲鱼网页", 23000, "重庆"),
            )
            win.timer.stop()

    def test_embedded(self):
        """独立运行 Qt 事件循环，确保测试真实使用 Qt WebEngine。"""
        with tempfile.TemporaryDirectory() as d:
            result = subprocess.run(
                [sys.executable, "-m", "tests.shop_fixture"],
                env={
                    **os.environ,
                    "LOCALAPPDATA": d,
                    "XDG_DATA_HOME": d,
                    "QT_QPA_PLATFORM": "offscreen",
                },
                timeout=35,
                check=False,
                capture_output=True,
            )
            self.assertEqual(
                result.returncode, 0, result.stderr.decode(errors="replace")[-1500:]
            )
