"""用受控时钟和临时数据库验证后台分页。"""

import json
import tempfile
import time
import unittest
from pathlib import Path

from monitor.browser import WEB, decode_page
from monitor.db import DB
from monitor.model import Item, Task
from monitor.refresh import Refresh, Result
from monitor.ui import CONFIG
from monitor.worker import Worker


def product(key: int, price: float | None = 100, title: str = "闪600") -> Item:
    """生成无个人信息的测试商品。"""
    return Item(str(key), title, price, "重庆", "", "")


class Pagination(unittest.TestCase):
    def setUp(self) -> None:
        """每个用例使用全新数据库和模拟的 Qt 通知接收器。"""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = DB(Path(tmp.name) / "db")
        self.q = self.db.query
        self.visits = []
        self.alerts = []
        self.errors = []
        self.log = []
        self.status = []
        self.scan = self.scheduler()
        self.add(Task("闪600", drop=10, high=120, source=WEB, web_minutes=1))

    def scheduler(self) -> Refresh:
        """模拟应用启动。"""
        return Refresh(
            self.db,
            self.visits.append,
            lambda text, error=False: self.log.append(text),
            self.alerts.append,
            self.status.append,
            self.errors.append,
        )

    def add(self, task: Task) -> None:
        """创建并启动任务。"""
        self.db.save(task)
        self.q("UPDATE tasks SET active=1")

    def tick(self, at: float, gap: int = 60) -> None:
        """在指定秒数运行一次调度。"""
        rows = self.q("SELECT id,revision,data FROM tasks WHERE active")
        self.scan.tick(rows, gap, at)

    def reply(self, at: float, items: list[Item], **kwargs) -> None:
        """模拟浏览器只发送一次结果。"""
        self.assertIsNotNone(self.scan.pending)
        self.scan.results.put(Result(self.scan.pending, items, **kwargs))
        self.tick(at)

    def test_all_pages(self) -> None:
        """7 页跨页重复编号只存一次，首轮全部静默，再次读取识别新品和降价。"""
        for page in range(7):
            now = page * 60
            self.tick(now)
            self.assertEqual(self.scan.pending.number, page + 1)
            batch = [
                product(i)
                for i in range(max(1, page * 30), min(200, (page + 1) * 30) + 1)
            ]
            self.reply(now + 1, batch, total=7, more=page != 6)
            self.assertEqual(self.q("SELECT ready FROM tasks"), [(int(page == 6),)])
            self.tick(now + 59)
            self.assertIsNone(self.scan.pending)
        self.assertEqual(len(self.q("SELECT * FROM goods")), 200)
        self.assertEqual(len(self.q("SELECT * FROM prices")), 200)
        self.assertFalse(self.alerts)
        self.tick(421)
        self.reply(
            422,
            [
                product(1, 90),
                product(2, 91),
                product(201),
                product(202, 160),
                product(203, title="无关推荐"),
                product(204, None),
            ],
            total=1,
        )
        self.assertEqual(len(self.q("SELECT * FROM goods")), 204)
        self.assertEqual(len(self.q("SELECT * FROM web_items")), 6)
        self.assertEqual(len(self.alerts), 2)
        self.assertIn("降价", self.alerts[0])
        self.assertIn("新品", self.alerts[1])
        self.assertIn("1 件待核价", self.log[-1])

    def test_incomplete(self) -> None:
        """缺少下一页和停在原地的分页不可以算作首轮完成。"""
        self.tick(0)
        self.reply(1, [product(1)], total=2)
        self.assertIn("未完成", self.log[-1])
        self.assertEqual(self.q("SELECT count(*) FROM goods"), [(1,)])
        self.tick(120)
        self.assertIsNone(self.scan.pending)
        self.tick(121)
        self.reply(122, [product(1)], more=True)
        self.tick(181)
        self.reply(182, [product(1)], more=True)
        self.assertIn("没有新增编号", self.log[-1])
        self.tick(421)
        self.assertIsNone(self.scan.pending)
        self.tick(422)
        self.reply(423, [], error="网络不可用")
        self.assertEqual(self.q("SELECT active,ready FROM tasks"), [(0, 0)])
        self.assertFalse(self.q("SELECT * FROM web_ready"))
        self.assertEqual(len(self.errors), 1)

    def test_stop_edit_stale(self) -> None:
        """修改任务或停止后不能把旧页面商品交给新版本。"""
        self.tick(0)
        self.db.save(Task("新关键词", source=WEB, web_minutes=1), 1)
        self.reply(1, [product(1)])
        self.assertIsNone(self.visits[-1])
        self.tick(60)
        self.assertEqual(self.scan.pending.keyword, "新关键词")
        self.q("UPDATE tasks SET active=0")
        self.reply(61, [product(2)])
        self.assertFalse(self.q("SELECT * FROM goods"))

    def test_backoff_restriction(self) -> None:
        """验证页面立即停止共享会话的定时任务，不影响手动搜索和离线数据源。"""
        self.add(Task("平板", source=WEB, web_minutes=2))
        self.add(Task("平板", source=WEB))
        self.add(Task("平板"))
        self.tick(0)
        self.reply(1, [], error="HTTP 429", blocked=True)
        self.tick(10000)
        self.assertIsNone(self.scan.pending)
        self.assertEqual(
            self.q("SELECT active FROM tasks ORDER BY id"), [(0,), (0,), (1,), (1,)]
        )
        self.assertIn("429", self.errors[0])

    def test_keywords_and_periods(self) -> None:
        """多个任务共用到期的关键词，另一个关键词仍独立建立首次基线。"""
        self.add(Task("闪600、平板电脑", source=WEB, web_minutes=15))
        self.tick(0)
        self.assertEqual(len(self.scan.cycle.targets), 2)
        self.reply(1, [product(1)], total=1)
        self.tick(59, 0)
        self.assertIsNone(self.scan.pending)
        self.tick(60)
        self.assertEqual(self.scan.pending.keyword, "平板电脑")
        self.reply(61, [product(2, title="平板电脑")], total=1)
        self.assertFalse(self.alerts)
        self.assertEqual(len(self.q("SELECT * FROM web_ready")), 3)
        self.tick(120)
        self.assertEqual(list(self.scan.cycle.targets), [(1, 0)])
        self.reply(121, [product(3)], total=1)
        self.assertEqual(len(self.alerts), 1)
        self.db.save(Task("电脑"), 2)
        self.assertEqual(self.q("SELECT task FROM web_ready"), [(1,)])

    def test_restart(self) -> None:
        """重启后保留访问间隔和历史，未核价后恢复原价不生成重复历史。"""
        self.tick(0)
        self.reply(1, [product(1)], total=1)
        self.scan = self.scheduler()
        now = time.monotonic()
        self.tick(now)
        self.assertIsNone(self.scan.pending)
        self.tick(now + 61)
        self.reply(now + 62, [product(1, None)], total=1)
        self.tick(now + 122)
        self.reply(now + 123, [product(1), product(2)], total=1)
        self.assertEqual(len(self.alerts), 1)
        self.assertEqual(len(self.q("SELECT * FROM prices")), 2)

    def test_no_foreground_mix(self) -> None:
        """前台快照不能提前结束自动任务的首轮。旧任务默认不自动访问。"""
        worker = Worker(self.db, CONFIG.copy(), self.alerts.append)
        self.assertEqual(worker.accept_page([product(1)]), -1)
        self.assertFalse(self.q("SELECT * FROM goods"))
        self.q(
            "UPDATE tasks SET data=?",
            (json.dumps({"keyword": "闪600", "source": WEB}),),
        )
        self.tick(0)
        self.assertFalse(self.visits)
        self.assertEqual(worker.accept_page([product(1)]), 1)

    def test_full_page_limit(self) -> None:
        """内置页不截断至 200，扩展的原有输入上限保持不变。"""
        payload = json.dumps(
            [
                {"id": str(i), "title": "闪600", "area": "重庆", "price": "100"}
                for i in range(251)
            ]
        ).encode()
        self.assertEqual(len(decode_page(payload, full_page=True)), 251)
        with self.assertRaises(ValueError):
            decode_page(payload)
