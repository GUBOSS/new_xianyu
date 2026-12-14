import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from PySide6.QtCore import QTimer, QUrl

from monitor.db import DB
from monitor.model import Task
from monitor.refresh import Step
from monitor.shop import trusted
from monitor.ui import CONFIG, W, Window
from monitor.webscan import PageReader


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

    def test_upgrade_and_verify(self) -> None:
        """编辑旧版任务启用自动分页，打开搜索页验证不能自动恢复暂停的任务。"""
        app = W.QApplication.instance() or W.QApplication([])
        with tempfile.TemporaryDirectory() as d:
            db = DB(Path(d) / "data.db")
            data = vars(Task("闪600", source="闲鱼网页"))
            del data["web_minutes"]
            db.query("INSERT INTO tasks(data) VALUES(?)", (json.dumps(data),))
            win = Window(db, CONFIG.copy())
            win.nav.setCurrentRow(1)
            win.tables[1].selectRow(0)

            def edit() -> None:
                """用现有网页任务的表单开启后台轮询。"""
                dialog = app.activeModalWidget()
                for box in dialog.findChildren(W.QSpinBox):
                    if box.specialValueText() == "关闭":
                        box.setValue(10)
                dialog.findChild(W.QPushButton).click()

            QTimer.singleShot(0, edit)
            win.action("编辑")
            self.assertEqual(
                json.loads(db.query("SELECT data FROM tasks")[0][0])["web_minutes"], 10
            )
            with patch.object(win.shop, "open") as visit:
                win.web_search()
                visit.assert_called_once()
                self.assertEqual(db.query("SELECT active FROM tasks"), [(0,)])
                win.nav.setCurrentRow(1)
                win.action("启动")
                visit.assert_called_once()
                self.assertEqual(db.query("SELECT active FROM tasks"), [(1,)])
            win.timer.stop()

    def test_http_restrictions(self) -> None:
        """浏览器报告访问限制时立即返回一次暂停指令。"""
        from PySide6.QtWebEngineCore import QWebEngineLoadingInfo

        _app = W.QApplication.instance() or W.QApplication([])
        with tempfile.TemporaryDirectory() as d:
            win = Window(DB(Path(d) / "data.db"), CONFIG.copy())
            results = []
            reader = PageReader(win.shop, results.append)
            reader.view = Mock()
            info = Mock()
            info.ErrorDomain = QWebEngineLoadingInfo.ErrorDomain
            info.errorDomain.return_value = info.ErrorDomain.HttpStatusCodeDomain
            for code in (401, 403, 429):
                reader.current = Step("测试", 1, frozenset())
                info.errorCode.return_value = code
                reader.loading(reader.view, info)
                reader.loading(reader.view, info)
                self.assertTrue(results[-1].blocked)
                self.assertIn(str(code), results[-1].error)
            self.assertEqual(len(results), 3)
            win.timer.stop()

    def test_embedded(self):
        """独立运行 Qt 事件循环，确保测试真实使用 Qt WebEngine。"""
        self.run_fixture("tests.shop_fixture")

    def test_paged_search(self):
        """窗口隐藏时仍能逐页读取，遭遇验证时主动暂停。"""
        self.run_fixture("tests.scan_fixture")

    def run_fixture(self, module: str) -> None:
        """为网页联调提供独立数据目录和 Qt 运行环境。"""
        with tempfile.TemporaryDirectory() as d:
            result = subprocess.run(
                [sys.executable, "-m", module],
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
