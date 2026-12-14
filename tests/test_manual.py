import asyncio
import tempfile
import unittest

from monitor.db import DB
from monitor.manual import Manual, listing
from monitor.model import Task
from monitor.rules import matches
from monitor.ui import CONFIG
from monitor.worker import Worker

URL = "https://www.goofish.com/item?id=123"


class ManualTests(unittest.TestCase):
    def test_validation(self):
        item = listing(URL + "&extra=1", "电脑", "99.90")
        self.assertEqual(item.url, URL)
        self.assertFalse(matches(Task("电脑", hours=24), item))
        for link in [
            URL + "&id=2",
            URL.replace(".com", ".com.invalid"),
            "https://example.org/",
        ]:
            with self.assertRaises(ValueError):
                listing(link, "电脑", "12")
        with self.assertRaises(ValueError):
            listing(URL, "电脑", "NaN")

    def test_price_update(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = DB(tmp + "/test.db")
            task = Task("电脑", source="手动录入", drop=100)
            db.save(task)
            db.query("UPDATE tasks SET active=1")
            messages = []
            worker = Worker(db, CONFIG, messages.append)
            for price in ["1100", "1050", "1000", "1000"]:
                Manual(db).save(listing(URL, "电脑", price))
                asyncio.run(worker.poll(1, 0, task))
            self.assertEqual(len(messages), 1)
            self.assertIn("降价", messages[0])
            self.assertEqual(db.query("SELECT price FROM goods"), [(1000,)])
            self.assertEqual(len(db.query("SELECT * FROM prices")), 3)
