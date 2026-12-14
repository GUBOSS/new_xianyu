import asyncio
import tempfile
import unittest
from pathlib import Path

from openpyxl import Workbook

from monitor.db import DB
from monitor.excel import SOURCE, SheetError, read_sheet
from monitor.model import Task
from monitor.ui import CONFIG
from monitor.worker import Worker


def write_sheet(path: Path, rows: list[tuple[str, str | int]]) -> None:
    """按参考项目的六列表头生成测试文件。"""
    book = Workbook()
    book.active.append(["用户名字", "简介", "链接", "价格", "地区", "图片"])
    for key, price in rows:
        book.active.append(
            [
                "测试",
                "包邮 +++ 电脑",
                f"https://www.goofish.com/item?id={key}",
                price,
                "杭州",
            ]
        )
    book.save(path)
    book.close()


class ExcelTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "电脑_20261201_010101.xlsx"

    def test_rows(self):
        write_sheet(
            self.path,
            [("1", 5000), ("2", "未知"), ("1", "￥4,900.25元"), ("invalid", 2)],
        )
        items = read_sheet(self.path)
        self.assertEqual(
            [(x.id, x.title, x.price, x.area, x.published) for x in items],
            [("1", "电脑", 4900.25, "杭州", "")],
        )

    def test_latest(self):
        write_sheet(self.path, [("1", 5000)])
        write_sheet(self.root / "别的电脑_20261203_010101.xlsx", [("3", 1)])
        db = DB(self.root / "test.db")
        task = Task("电脑", source=SOURCE, sheet=str(self.path), drop=100)
        db.save(task)
        db.query("UPDATE tasks SET active=1")
        notices = []
        worker = Worker(db, CONFIG, notices.append)
        asyncio.run(worker.poll(1, 0, task))
        self.assertEqual(notices, [])
        write_sheet(self.root / "电脑_20261202_010101.xlsx", [("1", 4900), ("2", 4900)])
        for _ in range(2):
            asyncio.run(worker.poll(1, 0, task))
        self.assertEqual(len(notices), 2)
        self.assertIn("降价", notices[0])
        self.assertIn("新品", notices[1])
        self.assertEqual(len(db.query("select * from prices")), 3)

    def test_invalid(self):
        self.path.write_bytes(b"unfinished")
        with self.assertRaises(SheetError):
            read_sheet(self.path)
        write_sheet(self.path, [("1", "未知")])
        with self.assertRaises(SheetError):
            read_sheet(self.path)
