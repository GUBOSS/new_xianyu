import tempfile
import unittest

from monitor.db import DB
from monitor.model import Item, Task, now
from monitor.rules import matches, process


class Rules(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.db = DB(d.name + "/store")
        self.t = Task(
            "air、pro", include="13寸", exclude="维修、回收", low=2, high=5000, drop=100
        )
        self.x = Item("1", "Air 13寸", 5000, "杭州", now(), "")
        self.db.save(self.t)
        self.db.query("update tasks set active=1")

    def check(self):
        return process(self.db, 1, 0, self.t, [self.x])

    def test_price(self):
        for p in (1, 2, 5000, 5001):
            self.x.price = p
            self.assertEqual(matches(self.t, self.x), 2 <= p <= 5000)
        self.x.price = 5
        self.x.title += "维修"
        self.assertFalse(matches(self.t, self.x))

    def test_drop(self):
        self.assertFalse(self.check())
        self.x.price = 4950
        self.assertFalse(self.check())
        self.x.price = 4900
        self.assertIn("降价", self.check()[0])
        self.assertFalse(self.check())
        self.assertEqual(len(self.db.query("select * from prices")), 3)

    def test_restart(self):
        self.t.silent = False
        self.assertEqual(len(self.check()), 1)
        self.db = DB(self.db.path)
        self.assertFalse(self.check())
        self.x.id = "2"
        self.assertTrue(self.check())

    def test_stale(self):
        self.db.save(self.t, 1)
        self.check()
        self.assertFalse(self.db.query("select * from goods"))
