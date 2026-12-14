import asyncio
import json
import logging
import threading
from datetime import datetime

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from .excel import SOURCE, Excel, SheetError
from .manual import Manual
from .model import Task, now
from .notify import deliver
from .rules import process
from .source import Local, Mock, Restricted


class Worker(threading.Thread):
    def __init__(self, db, cfg, desktop):
        super().__init__()
        self.db = db
        self.cfg = cfg
        self.desktop = desktop
        self.stop_event = threading.Event()
        self.test = threading.Event()
        self.running = set()
        self.sources = {
            SOURCE: Excel(),
            "手动录入": Manual(db),
            "Mock": Mock(),
            "JSON": Local(cfg["JSON 文件"]),
        }

    def log(self, detail, error=False):
        """仅记录异常类型，避免泄露推送地址。"""
        level = "ERROR" if error else "INFO"
        logging.getLogger(__name__).log(
            logging.ERROR if error else logging.INFO, detail
        )
        self.db.query("INSERT INTO events VALUES(?,?,?)", (now(), level, detail))

    async def send(self, body):
        """并行分发通知并分别记录结果。"""
        cfg = self.cfg

        async def one(name):
            result = "成功"
            try:
                if name == "桌面":
                    self.desktop(body)
                else:
                    await asyncio.to_thread(deliver, name, cfg, body)
            except Exception as e:  # noqa: BLE001 — 隔离单个任务或渠道故障
                result = type(e).__name__
                self.log(name + " 发送失败 " + result, True)
            self.db.query(
                "INSERT INTO messages VALUES(?,?,?,?)", (now(), name, body, result)
            )

        channels = [k for k in ("Bark", "企业微信", "Webhook") if cfg[k + " HTTPS"]]
        if cfg["桌面通知"]:
            channels.append("桌面")
        if cfg["SMTP SSL 主机"]:
            channels.append("邮件")
        if not channels:
            self.log("未启用通知渠道", True)
        await asyncio.gather(*(one(k) for k in channels))

    async def poll(self, tid, rev, t):
        """每轮最多三次请求，授权错误立即暂停。"""
        if tid in self.running:
            return
        self.running.add(tid)
        try:
            source = self.sources[t.source]
            for n in range(3):
                if self.stop_event.is_set() or not self.db.query(
                    "SELECT id FROM tasks WHERE id=? AND revision=? AND active",
                    (tid, rev),
                ):
                    return
                try:
                    items = await asyncio.wait_for(source.fetch(t), 30)
                    break
                except SheetError as exc:
                    self.log(f"任务 {tid} Excel 导入失败：{exc}", True)
                    return
                except (Restricted, PermissionError):
                    self.db.query(
                        "UPDATE tasks SET active=0,revision=revision+1 WHERE id=? AND revision=?",
                        (tid, rev),
                    )
                    self.log(f"任务 {tid} 访问受限，已暂停", True)
                    return
                except Exception as e:
                    if n == 2:
                        raise
                    self.log(f"任务 {tid} 重试 {n + 1} {type(e).__name__}")
                    for _ in range(10 * max(source.min_interval, 2 ** (n + 1))):
                        if self.stop_event.is_set():
                            return
                        await asyncio.sleep(0.1)
            for body in process(self.db, tid, rev, t, items):
                await self.send(body)
            self.log(f"任务 {tid} 已读取 {len(items)} 件")
        except Exception as e:  # noqa: BLE001 — 隔离单个任务或渠道故障
            self.log(f"任务 {tid} 失败 {type(e).__name__}", True)
        finally:
            self.running.discard(tid)

    async def main(self):
        """按任务版本同步调度器，退出前等待进行中的通知。"""
        scheduler = AsyncIOScheduler()
        scheduler.start()
        versions = {}
        try:
            while not self.stop_event.is_set():
                rows = self.db.query("SELECT id,revision,data FROM tasks WHERE active")
                current = {i: r for i, r, _ in rows}
                for i in versions.keys() - current.keys():
                    scheduler.remove_job(str(i))
                for i, r, data in rows:
                    if versions.get(i) == r:
                        continue
                    t = Task(**json.loads(data))
                    scheduler.add_job(
                        self.poll,
                        "interval",
                        seconds=max(t.interval, self.sources[t.source].min_interval),
                        args=(i, r, t),
                        id=str(i),
                        replace_existing=True,
                        next_run_time=datetime.now(),
                        coalesce=True,
                    )
                versions = current
                if self.test.is_set():
                    self.test.clear()
                    await self.send("测试通知 · 闲鱼监控助手 " + now())
                await asyncio.sleep(0.3)
        finally:
            scheduler.pause()
            while self.running:
                await asyncio.sleep(0.1)
            scheduler.shutdown()

    def run(self):
        asyncio.run(self.main())
