"""内置搜索页。前台和独立的后台分页视图共用 Qt 管理的会话。"""

import json
from pathlib import Path
from urllib.parse import urlencode

from PySide6.QtCore import QTimer, QUrl, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from .browser import decode_page


def trusted(url: QUrl) -> bool:
    """仅允许闲鱼和关联登录站点的 HTTPS 顶层页面。"""
    host = url.host().lower()
    return (
        url.scheme() == "https"
        and url.port(443) == 443
        and any(
            host == root or host.endswith("." + root)
            for root in ("goofish.com", "taobao.com", "alipay.com", "xianyu.com")
        )
    )


def search_url(keyword: str) -> QUrl:
    """编码单个关键词，保留中文及特殊符号。"""
    return QUrl("https://www.goofish.com/search?" + urlencode({"q": keyword}))


class Shop(QWidget):
    submitted = Signal(int, object)

    def __init__(self, home: Path) -> None:
        super().__init__()
        self.home = home
        self.view = None
        self.serial = 0
        self.busy = False
        self.last = None
        self.current = QUrl()
        self.layout_box = QVBoxLayout(self)
        self.layout_box.setContentsMargins(0, 0, 0, 0)
        bar = QHBoxLayout()
        self.layout_box.addLayout(bar)
        self.status = QLabel("在首页输入关键词，或从任务列表打开搜索")
        bar.addWidget(self.status, 1)
        for title, fn in [
            ("返回", self.back),
            ("刷新页面", self.reload),
            ("重新识别", self.retry),
        ]:
            b = QPushButton(title)
            b.clicked.connect(fn)
            bar.addWidget(b)
        self.host = QLabel()
        self.host.setObjectName("hint")
        self.layout_box.addWidget(self.host)
        self.timer = QTimer(self)
        self.timer.setInterval(1600)
        self.timer.timeout.connect(self.scan)

    def prepare(self) -> None:
        """首次搜索才初始化浏览器。登录会话由 Qt 管理，应用不读取凭据。"""
        from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
        from PySide6.QtWebEngineWidgets import QWebEngineView

        class Page(QWebEnginePage):
            def acceptNavigationRequest(self, url, kind, main):
                return not main or trusted(url)

        code = (
            Path(__file__).resolve().parents[1] / "extension" / "collect.js"
        ).read_text(encoding="utf8")
        self.script = "(()=>{" + code + "\nreturn JSON.stringify(collect(true));})()"
        self.page_type = Page
        self.profile = QWebEngineProfile("Shop", self)
        self.profile.setPersistentStoragePath(str(self.home / "web"))
        self.profile.setCachePath(str(self.home / "cache"))
        self.profile.setPersistentCookiesPolicy(
            QWebEngineProfile.PersistentCookiesPolicy.AllowPersistentCookies
        )
        self.view = QWebEngineView(self)
        self.page = Page(self.profile, self.view)
        self.view.setPage(self.page)
        self.view.setZoomFactor(0.82)
        self.page.newWindowRequested.connect(self.popup)
        self.layout_box.addWidget(self.view, 1)
        self.view.loadStarted.connect(self.reset)
        self.view.urlChanged.connect(self.changed)
        self.view.loadFinished.connect(self.loaded)

    def popup(self, request) -> None:
        """把用户点击的商品详情留在当前视图内。"""
        if request.isUserInitiated() and trusted(request.requestedUrl()):
            self.view.load(request.requestedUrl())

    def open(self, url: QUrl) -> None:
        """用户发起一次访问。"""
        if not trusted(url):
            return
        try:
            if not self.view:
                self.prepare()
        except (ImportError, OSError):
            self.status.setText("内置浏览器加载失败，请检查完整安装包或运行 Debug.cmd")
            return
        self.current = url
        self.reset()
        self.view.load(url)

    def reset(self) -> None:
        """清除旧页面指纹并废弃异步回调。"""
        self.serial += 1
        self.timer.stop()
        self.busy = False
        self.last = None
        self.status.setText("正在打开页面…")

    def changed(self, url: QUrl) -> None:
        """区分登录页、详情页和搜索页，避免在其他页面运行识别脚本。"""
        self.reset()
        self.host.setText("安全连接   ·   " + url.host() if trusted(url) else "")
        if self.searching():
            self.status.setText("等待商品加载 · 如有验证请在下方完成")
            self.timer.start()
        else:
            self.status.setText("请在网页内完成登录或查看详情，然后返回搜索")

    def searching(self) -> bool:
        """是否位于允许识别的搜索结果路径。"""
        if not self.view:
            return False
        u = self.view.url()
        return (
            trusted(u)
            and u.host() == "www.goofish.com"
            and u.path().rstrip("/") == "/search"
        )

    def loaded(self, ok: bool) -> None:
        """页面加载完成后等待动态内容渲染。"""
        if not ok:
            self.timer.stop()
            self.status.setText("未能加载页面，请检查网络或完成验证后刷新")
        elif self.searching():
            self.timer.start()

    def scan(self) -> None:
        """只读本地 DOM，隔离脚本环境并忽略后台、重复和过期结果。"""
        if (
            self.busy
            or not self.isVisible()
            or self.window().isMinimized()
            or not self.searching()
        ):
            return
        self.busy = True
        serial = self.serial
        self.page.runJavaScript(
            self.script, 1, lambda result: self.receive(serial, result)
        )

    def receive(self, serial: int, result: str) -> None:
        """校验当前快照，商品价格或内容有变化时才投递给工作线程。"""
        if serial != self.serial:
            return
        self.busy = False
        if not result or not self.isVisible() or not self.searching():
            return
        try:
            data = json.loads(result)
            if not data.get("items"):
                self.last = None
                self.status.setText(
                    "未读到明确标价 · 请检查商品卡片或使用手动录入"
                    if data.get("skipped")
                    else "等待商品 · 请检查登录、验证或搜索结果"
                )
                return
            payload = json.dumps(data["items"], ensure_ascii=False).encode()
            if self.last == payload:
                return
            items = decode_page(payload)
        except (ValueError, TypeError, AttributeError):
            self.status.setText("商品数据不完整，请重新识别")
            return
        self.last = payload
        self.status.setText(f"识别 {len(items)} 件，正在筛选…")
        self.submitted.emit(serial, items)

    def report(self, serial: int, total: int, count: int) -> None:
        """显示桌面助手的实际处理结果。"""
        if serial == self.serial:
            self.status.setText(
                f"已识别 {total} 件   ·   关键词匹配 {count} 件"
                if count >= 0
                else "当前页仅供查看 · 后台逐页进度请看监控任务"
            )

    def back(self) -> None:
        """返回上一页或之前搜索的关键词。"""
        if self.view and self.view.history().canGoBack():
            self.view.back()
        elif self.current.isValid():
            self.open(self.current)

    def reload(self) -> None:
        """仅在用户点击刷新时重载。"""
        if self.view:
            self.view.reload()

    def retry(self) -> None:
        """手动重读本页，不发起网络请求。"""
        self.last = None
        self.scan()

    def shutdown(self) -> None:
        """退出前停止识别，先销毁页面再释放配置。"""
        self.serial += 1
        self.timer.stop()
        if self.view:
            from shiboken6 import delete

            delete(self.view)
            self.view = None
