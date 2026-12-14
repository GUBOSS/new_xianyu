import asyncio
import tempfile
import unittest
from unittest.mock import patch

import main
from monitor.db import DB
from monitor.model import Task
from monitor.ui import CONFIG, W
from monitor.worker import Restricted, Worker


class Backend(unittest.TestCase):
    def test_live(self):
        _app = W.QApplication.instance() or W.QApplication([])
        with (
            tempfile.TemporaryDirectory() as d,
            patch.object(main, "HOME", main.Path(d)),
            patch.object(main, "CONFIG_PATH", main.Path(d) / "config.json"),
        ):
            win = main.App()
            try:
                win.show()
                win.db.save(Task("Mac", silent=False))
                win.nav.setCurrentRow(1)
                win.action("全部启动")
                win.save_config(True)
                from PySide6.QtTest import QTest

                for _ in range(40):
                    QTest.qWait(100)
                    if len(win.db.query("select * from messages")) >= 3:
                        break
                self.assertEqual(len(win.db.query("select * from goods")), 2)
                self.assertEqual(len(win.db.query("select * from messages")), 3)
            finally:
                win.shutdown()
                win.hide()
            self.assertFalse(win.worker.is_alive())

    def test_denied(self):
        with tempfile.TemporaryDirectory() as d:
            db = DB(d + "/db")
            t = Task("Mac")
            db.save(t)
            db.query("update tasks set active=1")
            w = Worker(db, CONFIG, print)
            with patch.object(w.sources["Mock"], "fetch", side_effect=Restricted):
                asyncio.run(w.poll(1, 0, t))
            self.assertEqual(db.query("select active from tasks"), [(0,)])

    def test_json(self):
        from monitor.source import Local

        src = Local(main.Path(__file__).resolve().parents[1] / "examples/items.json")
        self.assertEqual(asyncio.run(src.fetch(Task("Mac")))[0].price, 4899)

    def test_push(self):
        import json

        from monitor.notify import deliver

        for name in ["Bark", "企业微信", "Webhook"]:
            with patch("monitor.notify.urlopen") as send:
                send.return_value.__enter__.return_value.read.return_value = (
                    b'{"code":200,"errcode":0}'
                )
                deliver(name, {name + " HTTPS": "https://example.org"}, "demo")
                self.assertIn("demo", str(json.loads(send.call_args.args[0].data)))

    def test_mail(self):
        from monitor.notify import deliver

        with (
            patch.dict("os.environ", XIANYU_SMTP_PASSWORD="test"),
            patch("monitor.notify.smtplib.SMTP_SSL") as smtp,
        ):
            deliver(
                "邮件",
                {**CONFIG, "发件邮箱": "a@example.org", "收件邮箱": "b@example.org"},
                "demo",
            )
            smtp.return_value.__enter__.return_value.send_message.assert_called_once()

    def test_retry(self):
        with tempfile.TemporaryDirectory() as d:
            db = DB(d + "/db")
            t = Task("Mac")
            db.save(t)
            db.query("update tasks set active=1")
            w = Worker(db, CONFIG, print)
            with (
                patch.object(
                    w.sources["Mock"], "fetch", side_effect=TimeoutError
                ) as fetch,
                patch("asyncio.sleep") as sleep,
            ):
                asyncio.run(w.poll(1, 0, t))
                self.assertEqual(fetch.await_count, 3)
                self.assertEqual(sleep.await_count, 60)
