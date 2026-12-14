import asyncio
import json
import logging
import threading
import time
from datetime import datetime
from queue import Empty, Queue

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from .browser import PORT, WEB, receive
from .excel import SOURCE, Excel, SheetError
from .manual import Manual
from .model import Item, Task, now
from .notify import deliver
from .refresh import GAP, MIN_GAP, Refresh
from .rules import process, words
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
        self.refresh: Refresh | None = None
        self.inbox = Queue(maxsize=8)
        self.pending: asyncio.Queue[str] = asyncio.Queue()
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

    def accept_page(self, items: list[Item]) -> int:
        """把当前页交给运行中的网页任务。返回匹配商品数，无任务时返回 -1。"""
        if self.stop_event.is_set() or self.pending.qsize() > 500:
            return -1
        found = set()
        enabled = False
        for tid, rev, data in self.db.query(
            "SELECT id,revision,data FROM tasks WHERE active"
        ):
            task = Task(**json.loads(data))
            if task.source != WEB or task.web_minutes:
                continue
            enabled = True
            keys = words(task.keyword)
            selected = [x for x in items if any(k in x.title.casefold() for k in keys)]
            # 其他关键词的页面不能提前结束本任务的首次静默。
            if not selected:
                continue
            for alert in process(self.db, tid, rev, task, selected):
                self.pending.put_nowait(alert)
            found.update(x.id for x in selected)
        if enabled:
            self.log(f"网页收到 {len(items)} 件，关键词匹配 {len(found)} 件")
        return len(found) if enabled else -1

    async def main(self):
        """按任务版本同步调度器，退出前等待进行中的通知。"""
        scheduler = AsyncIOScheduler()
        scheduler.start()
        versions = {}
        server = None
        retry_at = 0.0
        loop = asyncio.get_running_loop()
        try:
            while not self.stop_event.is_set():
                rows = self.db.query("SELECT id,revision,data FROM tasks WHERE active")
                if self.refresh:
                    try:
                        self.refresh.tick(
                            rows, self.cfg.get(GAP, MIN_GAP), time.monotonic()
                        )
                    except Exception as exc:  # noqa: BLE001 — 隔离后台网页调度故障
                        self.refresh.close()
                        error = f"后台逐页刷新已停止，请检查数据或重启软件 · {type(exc).__name__}"
                        self.refresh.status(error)
                        self.log(error, True)
                        self.refresh = None
                has_web = any(
                    task.source == WEB and not task.web_minutes
                    for _, _, data in rows
                    for task in [Task(**json.loads(data))]
                )
                if has_web and not server and loop.time() >= retry_at:
                    try:
                        server = await asyncio.start_server(
                            lambda r, w: receive(r, w, self.accept_page),
                            "127.0.0.1",
                            PORT,
                            limit=8192,
                        )
                        self.log("网页识别已启用，外部扩展也可连接")
                    except OSError:
                        self.log(f"无法开启网页接收，请检查本机端口 {PORT}", True)
                        retry_at = loop.time() + 30
                if server and not has_web:
                    server.close()
                    await server.wait_closed()
                    server = None
                rows = [row for row in rows if json.loads(row[2]).get("source") != WEB]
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
                try:
                    serial, items, reply = self.inbox.get_nowait()
                except Empty:
                    pass
                else:
                    count = self.accept_page(items)
                    reply(serial, len(items), count)
                if self.test.is_set():
                    self.test.clear()
                    await self.send("测试通知 · 闲鱼监控助手 " + now())
                if not self.pending.empty():
                    await self.send(self.pending.get_nowait())
                else:
                    await asyncio.sleep(0.3)
        finally:
            scheduler.pause()
            if server:
                server.close()
                await server.wait_closed()
            while not self.pending.empty():
                await self.send(self.pending.get_nowait())
            while self.running:
                await asyncio.sleep(0.1)
            scheduler.shutdown()

    def run(self):
        asyncio.run(self.main())
