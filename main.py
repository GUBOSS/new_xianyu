import json
import logging
import os
import subprocess
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path
from queue import Full

from PySide6.QtCore import QLockFile, Qt, Signal

from monitor.db import DB
from monitor.refresh import Refresh
from monitor.source import Local
from monitor.ui import CONFIG, W, Window, read
from monitor.webscan import PageReader
from monitor.worker import Worker

HOME = Path(os.getenv("LOCALAPPDATA", Path.home())) / "XianyuMonitor"
CONFIG_PATH = HOME / "config.json"


def autorun(enabled: bool) -> None:
    """更新当前 Windows 用户的登录启动项。"""
    if sys.platform != "win32":
        if enabled:
            raise RuntimeError("仅支持 Windows")
        return
    import winreg

    with winreg.CreateKey(
        winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run"
    ) as key:
        if enabled:
            cmd = [sys.executable]
            if not getattr(sys, "frozen", False):
                cmd.append(str(Path(__file__).resolve()))
            winreg.SetValueEx(
                key, "XianyuMonitor", 0, winreg.REG_SZ, subprocess.list2cmdline(cmd)
            )
        else:
            try:
                winreg.DeleteValue(key, "XianyuMonitor")
            except FileNotFoundError:
                pass


class App(Window):
    navigate = Signal(object)
    progress = Signal(str)
    notice = Signal(str)
    imported = Signal(int, int, int)

    def __init__(self):
        cfg = CONFIG.copy()
        if CONFIG_PATH.exists():
            cfg.update(json.loads(CONFIG_PATH.read_text(encoding="utf8")))
        super().__init__(DB(HOME / "data.db"), cfg)
        self.setWindowIcon(self.style().standardIcon(W.QStyle.SP_ComputerIcon))
        self.tray = W.QSystemTrayIcon(self.windowIcon(), self)
        menu = W.QMenu(self)
        menu.addAction("显示窗口", self.showNormal)
        menu.addAction("退出", W.QApplication.quit)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(
            lambda reason: (
                self.showNormal() if reason == W.QSystemTrayIcon.Trigger else None
            )
        )
        if self.tray.isSystemTrayAvailable():
            self.tray.show()
        self.notice.connect(self.desktop)
        self.worker = Worker(self.db, cfg, self.notice.emit)
        self.imported.connect(self.shop.report)
        self.shop.submitted.connect(self.submit_page)
        self.worker.refresh = Refresh(
            self.db,
            self.navigate.emit,
            self.worker.log,
            self.worker.pending.put_nowait,
            self.progress.emit,
            self.notice.emit,
        )
        self.reader = PageReader(self.shop, self.worker.refresh.results.put)
        self.navigate.connect(self.reader.navigate)
        self.progress.connect(self.scan_status.setText)
        self.worker.start()

    def submit_page(self, serial: int, items: list) -> None:
        """将经过校验的网页商品投给后台，不在界面线程发送通知。"""
        try:
            self.worker.inbox.put_nowait((serial, items, self.imported.emit))
        except Full:
            self.shop.last = None
            self.shop.status.setText("等待处理前一批商品…")

    def desktop(self, body):
        if self.tray.isVisible():
            self.tray.showMessage("闲鱼监控助手", body)
        else:
            self.statusBar().showMessage(body, 15000)

    def save_config(self, test):
        """原子替换本机设置，并向后台传递新快照。"""
        cfg = read(self.settings)
        try:
            if cfg["开机自启动"] != self.cfg["开机自启动"]:
                autorun(cfg["开机自启动"])
            tmp = CONFIG_PATH.with_suffix(".tmp")
            tmp.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf8")
            tmp.replace(CONFIG_PATH)
        except (OSError, RuntimeError) as e:
            W.QMessageBox.warning(self, "保存失败", str(e))
            return
        self.cfg = cfg
        self.theme()
        self.worker.cfg = cfg
        self.worker.sources["JSON"] = Local(cfg["JSON 文件"])
        if test:
            self.worker.test.set()
        self.statusBar().showMessage(
            "已保存" + ("，请查看消息记录" if test else ""), 5000
        )

    def changeEvent(self, event):
        super().changeEvent(event)
        if (
            event.type() == event.Type.WindowStateChange
            and self.isMinimized()
            and self.tray.isVisible()
        ):
            self.hide()

    def closeEvent(self, event):
        if self.cfg["关闭到托盘"] and self.tray.isVisible():
            event.ignore()
            self.hide()
        else:
            W.QApplication.quit()

    def shutdown(self):
        self.timer.stop()
        self.worker.stop_event.set()
        self.reader.close()
        self.shop.shutdown()
        self.save_config(False)
        self.worker.join()
        self.tray.hide()


if __name__ == "__main__":
    HOME.mkdir(exist_ok=True)
    W.QApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
    app = W.QApplication(sys.argv)
    lock = QLockFile(str(HOME / "instance.lock"))
    if not lock.tryLock(0):
        sys.exit("已运行")
    logging.basicConfig(
        level=logging.INFO,
        handlers=[
            RotatingFileHandler(
                HOME / "run.log", maxBytes=1000000, backupCount=3, encoding="utf8"
            )
        ],
    )
    if sys.platform == "win32" and not getattr(sys, "frozen", False):
        import lzma

        from monitor.runtime import prepare_engine

        folder = (
            Path(__file__).resolve().parent
            / "tools"
            / "Lib"
            / "site-packages"
            / "PySide6"
        )
        if (folder / "Qt6WebEngineCore.dll.xz").is_file() and not (
            folder / "Qt6WebEngineCore.dll"
        ).is_file():
            splash = W.QProgressDialog("首次启动，正在准备内置浏览器…", None, 0, 0)
            splash.setWindowTitle("闲鱼监控助手")
            splash.setMinimumWidth(340)
            splash.show()
            app.processEvents()
            try:
                prepare_engine(folder)
            except (OSError, lzma.LZMAError, ValueError, EOFError):
                W.QMessageBox.critical(
                    None,
                    "初始化失败",
                    "请完整解压到可写目录，并确保有 200 MB 可用空间。",
                )
                sys.exit(1)
            splash.hide()
    window = App()
    app.aboutToQuit.connect(window.shutdown)
    window.show()
    sys.exit(app.exec())
