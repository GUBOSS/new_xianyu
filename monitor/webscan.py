"""用独立的 Qt 网页读取搜索分页，所有 WebEngine 调用都在界面线程。"""

import json
import time
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import parse_qs

from PySide6.QtCore import QObject, QTimer, QUrl, Slot

if TYPE_CHECKING:
    from PySide6.QtWebEngineCore import QWebEngineLoadingInfo
    from PySide6.QtWebEngineWidgets import QWebEngineView

from .browser import decode_page
from .refresh import Result, Step
from .shop import Shop, search_url, trusted

RESTRICTED = "需要登录、验证或访问受限，请在闲鱼搜索页检查后手动启动"


class PageReader(QObject):
    def __init__(self, shop: Shop, reply: Callable[[Result], None]) -> None:
        """复用内置浏览器的会话，仅向调度器传递经校验的商品或失败原因。"""
        super().__init__(shop)
        self.shop = shop
        self.reply = reply
        self.view = None
        self.current: Step | None = None
        self.keyword = ""
        self.busy = False
        self.timer = QTimer(self)
        self.timer.setInterval(900)
        self.timer.timeout.connect(self.read)

    def close(self) -> None:
        """先作废回调，再释放临时页面，保留前台搜索页。"""
        self.current = None
        self.timer.stop()
        if self.view is not None:
            from shiboken6 import delete

            view, self.view = self.view, None
            delete(view)

    def complete(self, result: Result) -> None:
        """每次导航只报告一次，忽略取消或超时后的回调。"""
        if result.step is self.current:
            self.current = None
            self.timer.stop()
            self.reply(result)

    def load(self, url: QUrl) -> None:
        """仅首屏使用搜索链接，后续页由网站自己的下一页控件加载。"""
        self.view.load(url)

    def loading(self, view: "QWebEngineView", info: "QWebEngineLoadingInfo") -> None:
        """对 HTTP 限制立即停止，其他加载错误通知调度器退避。"""
        step = self.current
        if not step or self.view is not view:
            return
        if info.errorDomain() in (
            info.ErrorDomain.HttpStatusCodeDomain,
            info.ErrorDomain.HttpErrorDomain,
        ) and info.errorCode() in (401, 403, 429):
            self.complete(
                Result(
                    step, error=f"HTTP {info.errorCode()} · {RESTRICTED}", blocked=True
                )
            )
        elif info.status() == info.LoadStatus.LoadFailedStatus:
            self.complete(Result(step, error="页面加载失败"))

    @Slot(object)
    def navigate(self, step: Step | None) -> None:
        """处理一次经过限速的导航指令。空指令表示取消或一轮结束。"""
        if step is None or step.number == 1:
            self.close()
        if step is None:
            return
        self.current = step
        self.started = time.monotonic()
        self.deadline = self.started + 40
        self.last = None
        self.busy = False
        self.timer.start()
        try:
            if step.number == 1:
                from PySide6.QtWebEngineWidgets import QWebEngineView

                if self.shop.view is None:
                    self.shop.prepare()
                folder = Path(__file__).resolve().parents[1] / "extension"
                self.script = "\n".join(
                    (folder / name).read_text(encoding="utf8")
                    for name in ("collect.js", "pager.js")
                )
                self.keyword = step.keyword
                view = self.view = QWebEngineView(self.shop)
                view.hide()
                view.resize(1280, 900)
                page = self.shop.page_type(self.shop.profile, view)
                view.setPage(page)
                page.loadingChanged.connect(lambda info: self.loading(view, info))
                self.load(search_url(step.keyword))
            elif self.view is None or self.keyword != step.keyword:
                self.complete(Result(step, error="分页会话已结束"))
            else:
                self.invoke(step, True)
        except (ImportError, OSError, RuntimeError):
            self.complete(Result(step, error="内置浏览器初始化失败，请检查安装包"))

    def read(self) -> None:
        """等待页面稳定，不因本地读取超时重新点击下一页。"""
        step = self.current
        if not step:
            return
        if time.monotonic() >= self.deadline:
            self.complete(Result(step, error="等待商品加载或翻页超时"))
        elif not self.busy and not self.view.page().isLoading():
            self.invoke(step, False)

    def invoke(self, step: Step, advance: bool) -> None:
        """仅在对应关键词的闲鱼搜索页执行隔离脚本。"""
        u = self.view.url()
        if not (
            trusted(u)
            and u.host() == "www.goofish.com"
            and u.path().rstrip("/") == "/search"
        ):
            self.complete(Result(step, error=RESTRICTED, blocked=True))
            return
        if parse_qs(u.query(QUrl.FullyEncoded)).get("q") != [step.keyword]:
            self.complete(Result(step, error="搜索关键词已变化"))
            return
        self.busy = True
        script = (
            "(()=>{"
            + self.script
            + "\nreturn JSON.stringify(inspectSearch("
            + json.dumps(advance)
            + ","
            + str(step.number - 1)
            + "));})()"
        )
        self.view.page().runJavaScript(
            script, 1, lambda raw: self.receive(step, advance, raw)
        )

    def receive(self, step: Step, advance: bool, raw: str) -> None:
        """连续两次读到相同商品和页码才交付，防止将旧卡片算作新页。"""
        if self.current is not step:
            return
        self.busy = False
        if not raw:
            return
        try:
            data = json.loads(raw)
            if data.get("blocked"):
                self.complete(Result(step, error=RESTRICTED, blocked=True))
                return
            if advance:
                if not data.get("clicked"):
                    self.complete(Result(step, error="无法点击下一页"))
                return
            if data["index"] not in (0, step.number):
                self.last = None
                return
            rows = data["items"]
            if (not rows and not data["empty"]) or (
                step.previous and frozenset(row["id"] for row in rows) == step.previous
            ):
                self.last = None
                return
            if self.last != raw:
                self.last = raw
                return
            # 部分页面先显示卡片，分页控件稍后才出现。多等几秒再判断末页。
            if (
                not data["empty"]
                and (data["stalled"] or (not data["total"] and not data["more"]))
                and time.monotonic() - self.started < 6
            ):
                return
            items = (
                decode_page(json.dumps(rows).encode(), full_page=True) if rows else []
            )
            error = "下一页不可用" if data["stalled"] else ""
            self.complete(Result(step, items, data["total"], data["more"], error))
        except (ValueError, TypeError, KeyError, AttributeError):
            self.complete(Result(step, error="网页商品格式变化，请检查页面"))
