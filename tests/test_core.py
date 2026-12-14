import unittest

from monitor.model import Task


class Core(unittest.TestCase):
    def test_defaults(self):
        self.assertTrue(Task("电脑").silent)
        self.assertGreater(Task("电脑").interval, 0)

    def test_storage(self):
        import asyncio
        import tempfile

        from monitor.db import DB
        from monitor.source import Mock

        with tempfile.TemporaryDirectory() as d:
            db = DB(d + "/test.db")
            t = Task("电脑")
            db.save(t)
            self.assertEqual(DB(db.path).query("select active from tasks"), [(0,)])
            self.assertEqual(len(asyncio.run(Mock().fetch(t))), 2)
