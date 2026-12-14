"""验证隐藏视图中分页、动态加载和遇到验证时的停机处理。"""

import sys
from unittest.mock import patch

from PySide6.QtCore import Qt, QUrl

from main import HOME, App, W
from monitor.refresh import GAP
from monitor.shop import trusted
from tests.shop_fixture import wait_until

HTML = """
<html><body>
  <div class="pager"><button disabled>‹</button><span id="num"></span>
    <button id="right" onclick="show(++n)">›</button></div>
  <main></main>
  <script>
  let n=1;
  function show(index) {
    document.getElementById('num').textContent=index+'/7';
    document.getElementById('right').disabled=index===7;
    let cards='';
    for (let i=Math.max(1,(index-1)*30);i<=Math.min(200,index*30);i++) {
      const price=i===77?'面议':'￥'+(1000+i);
      cards+='<a href="/item?id='+i+'"><h3>闪600 '+i+'</h3><div class="price">'+price+'</div></a>';
    }
    setTimeout(()=>{document.querySelector('main').innerHTML=cards},50);
  }
  show(1);
  </script>
</body></html>
"""


def run() -> None:
    """用本地测试页执行完整 7 页流程，禁止发出外部搜索请求。"""
    W.QApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
    app = W.QApplication(sys.argv)
    HOME.mkdir(exist_ok=True)
    win = App()
    q = win.db.query
    requests = []

    def load(url: QUrl) -> None:
        """使用真实的 WebEngine 渲染固定数据，第二轮模拟登录失效。"""
        requests.append(url)
        win.reader.view.setHtml(
            HTML if len(requests) == 1 else "<p>请完成安全验证</p>", url
        )

    try:
        with (
            patch("monitor.shop.trusted", lambda u: u.scheme() == "data" or trusted(u)),
            patch.object(win.reader, "load", load),
            patch("monitor.refresh.MIN_GAP", 1),
            patch.object(win.shop, "open") as foreground,
        ):
            win.worker.cfg[GAP] = 1
            win.reader.timer.setInterval(150)
            win.keyword.setText("闪600")
            win.automatic.setChecked(True)
            win.quick()
            assert win.nav.currentRow() == 1
            win.hide()
            wait_until(lambda: q("SELECT keyword FROM web_ready") == [("闪600",)], 22)
            assert q("SELECT count(*),count(price) FROM goods") == [(200, 199)]
            assert q("SELECT count(*) FROM prices") == [(199,)]
            assert not q("SELECT * FROM messages")
            assert len(requests) == 1
            wait_until(
                lambda: len(q("SELECT * FROM events WHERE detail LIKE '%去重%'")) == 7
            )
            win.nav.setCurrentRow(2)
            win.scope.setCurrentIndex(1)
            win.refresh()
            assert win.count.text() == "200 件" and win.tables[2].rowCount() == 200
            win.nav.setCurrentRow(0)
            win.refresh()
            win.keyword.setText("登录检查")
            win.quick()
            wait_until(lambda: len(q("SELECT id FROM tasks WHERE NOT active")) == 2)
            wait_until(lambda: "已暂停" in win.scan_status.text())
            assert len(requests) == 2
            assert not q("SELECT keyword FROM web_ready WHERE keyword='登录检查'")
            foreground.assert_not_called()
            app.processEvents()
    except Exception:
        print(win.scan_status.text(), q("SELECT * FROM events"), file=sys.stderr)
        raise
    finally:
        win.shutdown()


if __name__ == "__main__":
    run()
