import os
import tempfile
import unittest

os.environ["QT_QPA_PLATFORM"] = "offscreen"
from monitor.db import DB
from monitor.model import Task
from monitor.ui import CONFIG, W, Window


class UI(unittest.TestCase):
    def test_pages_and_tasks(self):
        app = W.QApplication.instance() or W.QApplication([])
        with tempfile.TemporaryDirectory() as d:
            db = DB(d + "/db")
            db.save(Task("电脑"))
            win = Window(db, CONFIG.copy())
            for i in range(8):
                win.nav.setCurrentRow(i)
                app.processEvents()
            win.nav.setCurrentRow(1)
            win.action("全部启动")
            self.assertEqual(db.query("select active from tasks"), [(1,)])
            win.action("全部停止")
            self.assertEqual(db.query("select active from tasks"), [(0,)])
            win.timer.stop()
            win.hide()

    def test_dialog(self):
        from unittest.mock import patch

        from PySide6.QtCore import QTimer

        app = W.QApplication.instance() or W.QApplication([])
        with tempfile.TemporaryDirectory() as d:
            db = DB(d + "/db")
            win = Window(db, CONFIG.copy())
            win.nav.setCurrentRow(1)

            def submit():
                dialog = app.activeModalWidget()
                dialog.findChild(W.QLineEdit).setText("平板")
                dialog.findChild(W.QPushButton).click()

            for op in ("新建", "编辑"):
                QTimer.singleShot(0, submit)
                win.action(op)
                self.assertEqual(win.tables[1].item(0, 1).text(), "平板")
                win.tables[1].selectRow(0)
            for op, state in (("启动", 1), ("暂停", 0)):
                with patch.object(win.shop, "open") as opened:
                    win.action(op)
                    if state:
                        opened.assert_called_once()
                        self.assertEqual(win.nav.currentRow(), 8)
                        win.nav.setCurrentRow(1)
                self.assertEqual(db.query("select active from tasks"), [(state,)])
            with patch.object(
                W.QMessageBox, "question", return_value=W.QMessageBox.Yes
            ):
                win.action("删除")
            self.assertEqual(db.query("select * from tasks"), [])
            win.timer.stop()

    def test_web_search(self):
        """验证单次手动打开、关键词编码及取消操作，避免真实联网。"""
        from unittest.mock import patch
        from urllib.parse import parse_qs, urlsplit

        _app = W.QApplication.instance() or W.QApplication([])
        with (
            tempfile.TemporaryDirectory() as d,
            patch("monitor.ui.QDesktopServices.openUrl") as launch,
        ):
            db = DB(d + "/db")
            db.save(Task("电脑、相机 & C++#1"))
            win = Window(db, CONFIG.copy())
            win.nav.setCurrentRow(1)
            win.tables[1].selectRow(0)
            with patch.object(W.QInputDialog, "getItem", return_value=("", False)):
                win.web_search(external=True)
            launch.assert_not_called()
            with patch.object(
                W.QInputDialog, "getItem", return_value=("相机 & C++#1", True)
            ):
                win.web_search(external=True)
            launch.assert_called_once()
            url = urlsplit(bytes(launch.call_args.args[0].toEncoded()).decode())
            self.assertEqual(
                (url.scheme, url.netloc, url.path),
                ("https", "www.goofish.com", "/search"),
            )
            self.assertEqual(parse_qs(url.query), {"q": ["相机 & C++#1"]})
            self.assertEqual(db.query("select active from tasks"), [(0,)])
            win.timer.stop()

    def test_manual_dialog(self):
        import asyncio

        from PySide6.QtCore import QTimer

        from monitor.manual import Manual
        from monitor.rules import process

        app = W.QApplication.instance() or W.QApplication([])
        with tempfile.TemporaryDirectory() as d:
            db = DB(d + "/db")
            t = Task("电脑", source="手动录入")
            db.save(t)
            db.query("UPDATE tasks SET active=1")
            win = Window(db, CONFIG.copy())
            win.nav.setCurrentRow(2)

            def fill():
                dlg = app.activeModalWidget()
                fields = dlg.findChildren(W.QLineEdit)
                if not fields[0].isReadOnly():
                    fields[0].setText("https://www.goofish.com/item?id=123")
                    fields[1].setText("电脑")
                    fields[2].setText("1100")
                else:
                    fields[2].setText("900")
                dlg.findChild(W.QPushButton).click()

            for update in (False, True):
                QTimer.singleShot(0, fill)
                win.record_item(update)
                process(db, 1, 0, t, asyncio.run(Manual(db).fetch(t)))
                win.refresh()
                win.tables[2].selectRow(0)
            self.assertEqual(db.query("SELECT price FROM goods"), [(900,)])
            win.timer.stop()

    def test_excel_picker(self):
        import json
        from unittest.mock import patch

        from PySide6.QtCore import QTimer

        app = W.QApplication.instance() or W.QApplication([])
        with tempfile.TemporaryDirectory() as d:
            db = DB(d + "/db")
            win = Window(db, CONFIG.copy())
            win.nav.setCurrentRow(1)

            def fill():
                dialog = app.activeModalWidget()
                dialog.findChild(W.QLineEdit).setText("电脑")
                dialog.findChild(W.QComboBox).setCurrentText("闲鱼 Excel")
                dialog.findChild(W.QToolButton).click()
                dialog.findChild(W.QPushButton).click()

            with patch.object(
                W.QFileDialog, "getOpenFileName", return_value=("电脑.xlsx", "")
            ):
                QTimer.singleShot(0, fill)
                win.action("新建")
            t = json.loads(db.query("select data from tasks")[0][0])
            self.assertEqual((t["source"], t["sheet"]), ("闲鱼 Excel", "电脑.xlsx"))
            win.timer.stop()
