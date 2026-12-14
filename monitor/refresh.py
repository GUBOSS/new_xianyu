"""后台网页轮询。调度、限速和持久化运行在工作线程，Qt 只负责渲染。"""

import json
import math
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from queue import SimpleQueue

from .browser import WEB
from .db import DB
from .model import Item, Task
from .rules import process

GAP = "网页访问间隔（秒）"
MIN_GAP = 60


@dataclass(frozen=True, eq=False)
class Step:
    """单次导航令牌，以对象身份丢弃旧页面回调。"""

    keyword: str
    number: int
    previous: frozenset[str]


@dataclass
class Result:
    step: Step
    items: list[Item] = field(default_factory=list)
    total: int = 0
    more: bool = False
    error: str = ""
    blocked: bool = False


@dataclass
class Cycle:
    keyword: str
    targets: dict[tuple[int, int], Task]
    page: int = 1
    seen: set[str] = field(default_factory=set)
    previous: frozenset[str] = frozenset()
    total: int = 0
    unpriced: int = 0


class Refresh:
    def __init__(
        self,
        db: DB,
        navigate: Callable,
        log: Callable,
        notify: Callable,
        report: Callable,
        alert: Callable,
    ) -> None:
        """注入页面调度、日志、商品通知和状态回调，不接触浏览器凭据。"""
        self.db = db
        self.navigate = navigate
        self.log = log
        self.notify = notify
        self.report = report
        self.alert = alert
        self.results: SimpleQueue[Result] = SimpleQueue()
        self.due: dict[tuple[str, int, int], float] = {}
        self.failures: dict[str, int] = {}
        self.cycle: Cycle | None = None
        self.pending: Step | None = None
        self.last_status = ""
        rows = db.query("SELECT started FROM web_clock WHERE id=1")
        self.last = (
            time.monotonic() - max(0, time.time() - rows[0][0]) if rows else -math.inf
        )
        self.gap = MIN_GAP
        self.summary = ""

    def status(self, text: str) -> None:
        """仅在显示内容变化时通知界面。"""
        if self.last_status != text:
            self.last_status = text
            self.report(text)

    def close(self) -> None:
        """作废正在加载的页面，并通知主线程回收临时视图。"""
        if self.cycle:
            self.navigate(None)
        self.cycle = None
        self.pending = None

    def pause(self, targets: dict, reason: str) -> None:
        """持久暂停受影响的网页任务；不更改其他来源或已编辑的任务。"""
        with self.db.open() as c:
            c.executemany(
                "UPDATE tasks SET active=0,revision=revision+1 WHERE id=? AND revision=? AND active",
                list(targets),
            )
        self.summary = f"已暂停 {len(targets)} 个定时任务 · {reason}"
        self.status(self.summary)
        self.log(self.summary, True)
        self.alert(self.summary)
        self.close()

    def handle(self, result: Result, now: float, active: dict) -> None:
        """按页保存并去重，只有完整读完最后一页才完成首轮基线。"""
        run = self.cycle
        if run is None or self.pending is not result.step:
            return
        self.pending = None
        term = run.keyword
        if result.blocked:
            self.pause(
                active,
                f"{term} 第 {run.page} 页未完成，已保留 {len(run.seen)} 件 · {result.error}",
            )
            return
        ids = frozenset(i.id for i in result.items)
        if not result.error and run.page > 1 and not ids - run.seen:
            result.error = "翻页后没有新增编号"
        if result.total:
            run.total = result.total
        if run.total and run.page < run.total and not result.more:
            result.error = result.error or "未找到可用的下一页"
        # 同一商品在多页重复出现时，只使用本轮首次读取的报价。
        fresh = {x.id: x for x in result.items if x.id not in run.seen}
        run.seen.update(fresh)
        run.unpriced += sum(x.price is None for x in fresh.values())
        final = not result.more and not result.error
        for (tid, revision), task in run.targets.items():
            if not fresh and not final:
                continue
            for body in process(
                self.db,
                tid,
                revision,
                task,
                list(fresh.values()),
                search=term,
                first=run.page == 1,
                final=final,
            ):
                self.notify(body)
        progress = (
            f"{term} · 第 {run.page}/{run.total or '?'} 页 · 去重 {len(run.seen)} 件"
        )
        if result.error:
            tries = self.failures.get(term, 0) + 1
            self.failures[term] = tries
            self.summary = f"{progress} · 未完成：{result.error}"
            self.log(self.summary, True)
            self.status(self.summary)
            if tries >= 3:
                self.failures.pop(term, None)
                self.pause(run.targets, "连续三轮失败，请检查运行日志")
            else:
                for (tid, rev), task in run.targets.items():
                    self.due[term, tid, rev] = now + max(
                        task.web_minutes * 60, self.gap
                    ) * (2**tries)
                self.close()
        elif final:
            self.failures.pop(term, None)
            self.summary = f"{progress} · {run.unpriced} 件待核价"
            if not run.total:
                self.summary += " · 未发现下一页，仅确认已读结果"
            self.log(self.summary)
            self.status(self.summary)
            for (tid, rev), task in run.targets.items():
                self.due[term, tid, rev] = now + task.web_minutes * 60
            self.close()
        else:
            self.log(progress)
            run.previous = ids
            run.page += 1

    def tick(self, rows: list[tuple[int, int, str]], gap: int, now: float) -> None:
        """同步任务版本，串行分配每次导航。睡眠恢复后不补发积压请求。"""
        self.gap = max(MIN_GAP, gap)
        jobs = {}
        active = {}
        for tid, rev, data in rows:
            t = Task(**json.loads(data))
            if t.source != WEB or t.web_minutes <= 0:
                continue
            active[tid, rev] = t
            for word in t.keyword.split("、"):
                if word.strip():
                    jobs[word.strip(), tid, rev] = t
        for key in self.due.keys() - jobs.keys():
            del self.due[key]
        for key in jobs:
            self.due.setdefault(key, now)
        for word in self.failures.keys() - {key[0] for key in jobs}:
            del self.failures[word]
        if self.cycle and any(
            (self.cycle.keyword, tid, rev) not in jobs
            for tid, rev in self.cycle.targets
        ):
            self.close()
        while not self.results.empty():
            reply = self.results.get_nowait()
            if reply.step is self.pending and self.pending:
                self.handle(reply, now, active)
                return
        if not jobs:
            self.status(self.summary if self.summary.startswith("已暂停") else "")
            return
        if self.summary.startswith("已暂停"):
            self.summary = ""
        if self.pending:
            return
        run = self.cycle
        first = min(self.due, key=self.due.get)
        term = run.keyword if run else first[0]
        wait = math.ceil(
            max(self.last + self.gap, now if run else self.due[first]) - now
        )
        if wait > 0:
            label = (
                f"{term} · 去重 {len(run.seen)} 件 · 第 {run.page}/{run.total or '?'} 页"
                if run
                else f"{self.summary}   {term} 下轮"
            )
            self.status(f"{label.strip()} · {wait} 秒后")
            return
        if not run:
            # 只有同时到期的同词任务才共享一轮，避免缩短其他任务的周期。
            targets = {
                (tid, rev): task
                for (word, tid, rev), task in jobs.items()
                if word == term and self.due[word, tid, rev] <= now
            }
            run = self.cycle = Cycle(term, targets)
        self.last = now
        self.db.query("INSERT OR REPLACE INTO web_clock VALUES(1,?)", (time.time(),))
        self.pending = Step(term, run.page, run.previous)
        self.status(
            f"正在读取 {term} · 第 {run.page}/{run.total or '?'} 页 · 已收录 {len(run.seen)} 件"
        )
        self.navigate(self.pending)
