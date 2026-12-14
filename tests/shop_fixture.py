"""本地静态页面联调，不请求闲鱼，也不使用真实账号。"""

import sys
import time
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from main import HOME, App, W
from monitor.model import Task
from monitor.shop import search_url, trusted


def wait_until(predicate, seconds: float = 9) -> None:
    """处理界面事件并等待后台结果，超时即报错。"""
    end = time.monotonic() + seconds
    while not predicate():
        if time.monotonic() > end:
            raise TimeoutError("内置浏览器未返回预期结果")
        W.QApplication.processEvents()
        time.sleep(0.015)


def run() -> None:
    """加载测试页，验证首批建档和动态变化时的通知。"""
    W.QApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
    app = W.QApplication(sys.argv)
    HOME.mkdir(exist_ok=True)
    win = App()
    try:
        win.show()
        win.db.save(Task("闪600", area="重庆", high=23000, drop=100, source="闲鱼网页"))
        q = win.db.query
        q("UPDATE tasks SET active=1")
        win.nav.setCurrentRow(8)
        shop = win.shop
        shop.prepare()
        # Qt 的 setHtml 仅在测试中使用 data: 导航，基准 URL 决定隔离脚本的 origin。
        with patch(
            "monitor.shop.trusted", lambda u: u.scheme() == "data" or trusted(u)
        ):
            shop.view.setHtml(
                '<html><body><a href="/item?id=123"><h3>闪600</h3><div class="price">2.18万</div><span class="area">重庆</span></a></body></html>',
                search_url("闪600"),
            )
            wait_until(lambda: q("SELECT price FROM goods") == [(21800,)])
            assert not q("SELECT * FROM messages")
            win.nav.setCurrentRow(0)
            shop.page.runJavaScript(
                "document.querySelector('.price').textContent='2.16万'"
            )
            QTest.qWait(1900)
            assert q("SELECT price FROM goods") == [(21800,)]
            win.nav.setCurrentRow(8)
            wait_until(lambda: len(q("SELECT * FROM messages")) == 1)
            assert q("SELECT price FROM goods") == [(21600,)]
            shop.retry()
            QTest.qWait(700)
            assert len(q("SELECT * FROM messages")) == 1
            app.processEvents()
    finally:
        win.shutdown()
        win.hide()


if __name__ == "__main__":
    run()
