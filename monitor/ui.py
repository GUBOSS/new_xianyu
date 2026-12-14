import json
from pathlib import Path
from urllib.parse import urlencode

from PySide6 import QtWidgets as W
from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QPixmap

from .browser import WEB
from .excel import SOURCE
from .manual import Manual, listing
from .model import Task

PAGES = [
    "监控首页",
    "监控任务",
    "商品列表",
    "收藏商品",
    "价格历史",
    "消息记录",
    "运行日志",
    "系统设置",
]
FIELDS = [
    "商品关键词（、分隔，任一）",
    "必须包含（、分隔，全部）",
    "排除关键词（、分隔）",
    "最低价格（元）",
    "最高价格（0 不限）",
    "所在地（空为全国）",
    "发布于几小时内（0 不限）",
    "成色（空不限）",
    "间隔（秒）",
    "降价提醒（元，0 关闭）",
    "首次仅建立历史",
    "数据源",
    "Excel 文件",
]
CONFIG = {
    "暗色主题": False,
    "关闭到托盘": True,
    "开机自启动": False,
    "JSON 文件": "",
    "桌面通知": True,
    "Bark HTTPS": "",
    "企业微信 HTTPS": "",
    "Webhook HTTPS": "",
    "SMTP SSL 主机": "",
    "SMTP 端口": 465,
    "发件邮箱": "",
    "收件邮箱": "",
}


def form(layout, values, labels):
    """根据字段默认类型生成表单，返回输入控件字典。"""
    controls = {}
    for (k, v), label in zip(values.items(), labels):
        if k == "source":
            w = W.QComboBox()
            w.addItems(["Mock", "JSON", "手动录入", SOURCE, WEB])
            w.setCurrentText(v)
        elif isinstance(v, bool):
            w = W.QCheckBox()
            w.setChecked(v)
        elif isinstance(v, (int, float)):
            w = W.QDoubleSpinBox() if k in ("low", "high", "drop") else W.QSpinBox()
            w.setRange(2 if k == "interval" else 0, 100000000)
            w.setValue(v)
        else:
            w = W.QLineEdit(v)
            if "HTTPS" in k:
                w.setEchoMode(W.QLineEdit.Password)
        layout.addRow(label, w)
        controls[k] = w
    return controls


def read(controls):
    """返回表单值，去除文本首尾空格。"""
    return {
        k: w.isChecked()
        if isinstance(w, W.QCheckBox)
        else w.currentText()
        if isinstance(w, W.QComboBox)
        else w.value()
        if isinstance(w, W.QAbstractSpinBox)
        else w.text().strip()
        for k, w in controls.items()
    }


def button(layout, text, fn):
    b = W.QPushButton(text)
    b.clicked.connect(fn)
    layout.addWidget(b)


class Window(W.QMainWindow):
    def __init__(self, db, cfg):
        super().__init__()
        self.db = db
        self.cfg = cfg
        self.setWindowTitle("闲鱼监控助手   /   V1.2")
        self.resize(1160, 740)
        root = W.QWidget()
        self.setCentralWidget(root)
        row = W.QHBoxLayout(root)
        self.nav = W.QListWidget()
        self.nav.setFixedWidth(176)
        self.nav.addItems(PAGES)
        row.addWidget(self.nav)
        self.stack = W.QStackedWidget()
        row.addWidget(self.stack)
        self.tables = {}
        self.cards = []
        for i, name in enumerate(PAGES):
            page = W.QWidget()
            self.stack.addWidget(page)
            layout = W.QVBoxLayout(page)
            layout.addWidget(W.QLabel("<h2>" + name + "</h2>"))
            bar = W.QHBoxLayout()
            layout.addLayout(bar)
            if i == 0:
                grid = W.QGridLayout()
                layout.addLayout(grid)
                for j in range(6):
                    card = W.QLabel()
                    card.setObjectName("card")
                    grid.addWidget(card, j // 3, j % 3)
                    self.cards.append(card)
                layout.addWidget(
                    W.QLabel(
                        "本地模式   ·   闲鱼网页 / 闲鱼 Excel / 手动录入 / Mock / JSON   ·   双击商品打开原链接"
                    )
                )
            elif i == 7:
                f = W.QFormLayout()
                layout.addLayout(f)
                self.settings = form(f, cfg, cfg.keys())
                button(bar, "选择 JSON", self.choose)
                button(bar, "保存设置", lambda: self.save_config(False))
                button(bar, "保存并测试通知", lambda: self.save_config(True))
                layout.addWidget(
                    W.QLabel(
                        "SMTP 密码从 XIANYU_SMTP_PASSWORD 环境变量读取。推送地址保存在本机，请保护配置文件。"
                    )
                )
                layout.addStretch()
            else:
                if i == 1:
                    for label in [
                        "新建",
                        "编辑",
                        "删除",
                        "启动",
                        "暂停",
                        "全部启动",
                        "全部停止",
                    ]:
                        button(bar, label, lambda _, s=label: self.action(s))
                    button(bar, "闲鱼网页搜索", self.web_search)
                    layout.addWidget(
                        W.QLabel(
                            "闲鱼网页任务需启动后，在搜索页点击扩展发送当前页。登录由浏览器管理。"
                        )
                    )
                if i in (2, 3):
                    button(bar, "切换收藏", self.favorite)
                    button(bar, "录入闲鱼商品", lambda: self.record_item(False))
                    button(bar, "更新选中报价", lambda: self.record_item(True))
                table = W.QTableWidget()
                layout.addWidget(table)
                self.tables[i] = table
                table.setEditTriggers(W.QAbstractItemView.NoEditTriggers)
                table.setSelectionBehavior(W.QAbstractItemView.SelectRows)
                table.setSelectionMode(W.QAbstractItemView.SingleSelection)
                table.verticalHeader().hide()
                table.setAlternatingRowColors(True)
                if i in (2, 3):
                    table.cellDoubleClicked.connect(self.link)
        self.nav.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.nav.currentRowChanged.connect(self.refresh)
        self.theme()
        self.nav.setCurrentRow(0)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(2000)

    def theme(self):
        bg, fg, panel, alt = (
            ("#141c29", "#edf3ff", "#202d40", "#26354b")
            if self.cfg["暗色主题"]
            else ("#f2f6fa", "#172942", "#ffffff", "#edf4f8")
        )
        self.setStyleSheet(f"""
        QWidget {{font: 14px 'Microsoft YaHei UI'; color:{fg};background:{bg};}}
        QListWidget,QTableWidget,QLabel#card,QHeaderView::section,QLineEdit,QAbstractSpinBox,QComboBox {{background:{panel};border:0;border-radius:8px;padding:6px;alternate-background-color:{alt};gridline-color:{alt};}}
        QListWidget::item,QLabel#card {{padding:18px;}}
        QListWidget::item:selected,QPushButton,QTableWidget::item:selected {{background:#087c70;color:white;border-radius:6px;padding:8px;}}
        QPushButton:hover {{background:#109d89;}}""")

    def choose(self):
        path, _ = W.QFileDialog.getOpenFileName(
            self, "选择授权数据", "", "JSON (*.json)"
        )
        if path:
            self.settings["JSON 文件"].setText(path)

    def selected(self):
        t = self.tables[self.stack.currentIndex()]
        if t.currentRow() >= 0:
            return t.item(t.currentRow(), 0).text()

    def favorite(self):
        self.db.query("UPDATE goods SET fav=1-fav WHERE id=?", (self.selected(),))
        self.refresh()

    def link(self, r, c):
        url = self.sender().item(r, 9).text()
        if url:
            QDesktopServices.openUrl(QUrl(url))

    def record_item(self, update: bool) -> None:
        """打开本地录入框，更新时从所选手动商品恢复字段。"""
        values = dict.fromkeys(
            ["url", "title", "price", "area", "published", "condition"], ""
        )
        if update:
            key = self.selected() or ""
            rows = self.db.query(
                "SELECT data FROM manual_items WHERE id=?",
                (key.removeprefix("手动录入:"),),
            )
            if not key.startswith("手动录入:") or not rows:
                self.statusBar().showMessage("请先选择手动录入的商品", 5000)
                return
            item = json.loads(rows[0][0])
            values = {k: str(item[k]) for k in values}
            values["price"] = f"{item['price']:.2f}"
        dialog = W.QDialog(self)
        dialog.setWindowTitle("手动录入 · 仅保存到本机")
        dialog.setMinimumWidth(490)
        layout = W.QFormLayout(dialog)
        layout.addRow(
            W.QLabel("需启动关键词匹配的「手动录入」任务，下一轮才会更新列表和提醒。")
        )
        fields = form(
            layout,
            values,
            [
                "详情链接",
                "商品名称",
                "当前价格（元）",
                "所在地",
                "发布时间（可空）",
                "成色",
            ],
        )
        fields["url"].setReadOnly(update)
        fields["published"].setPlaceholderText("YYYY-MM-DD HH:MM")

        def save() -> None:
            """校验输入并保存最近报价。"""
            try:
                entry = listing(**read(fields))
            except ValueError as exc:
                W.QMessageBox.warning(dialog, "请检查输入", str(exc))
                return
            Manual(self.db).save(entry)
            self.statusBar().showMessage("报价已保存，等待手动录入任务查询", 6000)
            dialog.accept()

        button(layout, "保存报价", save)
        dialog.exec()

    def web_search(self) -> None:
        """从选中任务选择一个关键词，交给系统浏览器搜索，不读取会话。"""
        tid = self.selected()
        if not tid:
            self.statusBar().showMessage("请先选择监控任务", 5000)
            return
        rows = self.db.query("SELECT data FROM tasks WHERE id=?", (tid,))
        if not rows:
            self.refresh()
            return
        keys = [
            k.strip()
            for k in json.loads(rows[0][0])["keyword"].split("、")
            if k.strip()
        ]
        if not keys:
            return
        key = keys[0]
        if len(keys) > 1:
            key, ok = W.QInputDialog.getItem(
                self, "闲鱼网页搜索", "选择关键词", keys, 0, False
            )
            if not ok:
                return
        url = QUrl("https://www.goofish.com/search?" + urlencode({"q": key}))
        if not QDesktopServices.openUrl(url):
            W.QMessageBox.warning(self, "无法打开浏览器", "请检查系统默认浏览器设置。")

    def action(self, s):
        """按选中任务 ID 执行管理操作。"""
        tid = self.selected()
        if not tid and s != "新建" and not s.startswith("全部"):
            return
        if s in ("新建", "编辑"):
            if s == "新建":
                tid = None
            task = (
                Task(
                    **json.loads(
                        self.db.query("SELECT data FROM tasks WHERE id=?", (tid,))[0][0]
                    )
                )
                if tid
                else Task("")
            )
            d = W.QDialog(self)
            d.setWindowTitle(s + "监控任务")
            d.setMinimumWidth(460)
            f = W.QFormLayout(d)
            controls = form(f, vars(task), FIELDS)
            b = W.QPushButton("保存任务")
            pick = W.QToolButton()
            pick.setText("选择 .xlsx")
            controls["sheet"].setReadOnly(True)
            controls["sheet"].setPlaceholderText("选择参考项目导出的商品表")
            note = W.QLabel("自动跟踪同目录同前缀的时间戳表格。仅本地读取，不联网。")
            f.addRow(pick, note)
            web_tip = W.QLabel(
                "启动后在闲鱼搜索页点击浏览器扩展发送商品，不会自动刷新网页。"
            )
            f.addRow(web_tip)
            f.addRow(b)

            def choose_sheet() -> None:
                """选取授权的本地工作簿，取消时保留原设置。"""
                filename, _ = W.QFileDialog.getOpenFileName(
                    d, "选择闲鱼商品表", "", "Excel (*.xlsx)"
                )
                if filename:
                    controls["sheet"].setText(filename)

            def show_sheet(name: str) -> None:
                """根据所选来源切换文件控件。"""
                f.setRowVisible(controls["sheet"], name == SOURCE)
                f.setRowVisible(pick, name == SOURCE)
                f.setRowVisible(web_tip, name == WEB)
                for field in ("hours", "condition", "interval"):
                    f.setRowVisible(controls[field], name != WEB)

            pick.clicked.connect(choose_sheet)
            controls["source"].currentTextChanged.connect(show_sheet)
            show_sheet(task.source)

            def submit():
                t = Task(**read(controls))
                if t.source == WEB:
                    t.hours = 0
                    t.condition = ""
                if t.source == SOURCE and not t.sheet:
                    W.QMessageBox.warning(
                        d, "请选择文件", "请选择参考项目导出的 .xlsx 文件"
                    )
                    return
                if t.source == SOURCE and (t.hours or t.condition):
                    W.QMessageBox.warning(
                        d,
                        "请检查",
                        "参考表无发布时间和成色，请将发布时限设为 0 并清空成色",
                    )
                    return
                if not t.keyword.strip(" 、") or (t.high and t.high < t.low):
                    W.QMessageBox.warning(d, "请检查", "需要关键词且价格范围有效")
                    return
                self.db.save(t, tid)
                d.accept()

            b.clicked.connect(submit)
            d.exec()
        elif s == "删除":
            if (
                W.QMessageBox.question(self, "确认", "删除此任务？")
                == W.QMessageBox.Yes
            ):
                self.db.query("DELETE FROM tasks WHERE id=?", (tid,))
        else:
            self.db.query(
                "UPDATE tasks SET revision=revision+1, active=?"
                + ("" if s.startswith("全部") else " WHERE id=?"),
                (int("启动" in s),)
                if s.startswith("全部")
                else (int(s == "启动"), tid),
            )
        self.refresh()

    def refresh(self):
        """刷新当前页，保留选中的记录。"""
        i = self.stack.currentIndex()
        q = self.db.query
        if i == 7:
            return
        if i == 0:
            for card, label, sql in zip(
                self.cards,
                ["监控任务", "运行中", "今日新增", "符合条件", "通知成功", "异常记录"],
                [
                    "tasks",
                    "tasks WHERE active",
                    "goods WHERE date(found)=date('now','localtime')",
                    "goods WHERE matched",
                    "messages WHERE result='成功'",
                    "events WHERE level='ERROR'",
                ],
            ):
                card.setText(
                    f"{label}<h1>{q('SELECT count(*) FROM ' + sql)[0][0]}</h1>"
                )
            return
        if i == 1:
            heads = "编号 关键词 数据源 间隔(秒) 状态 价格范围"
            rows = [
                (
                    key,
                    t.keyword,
                    t.source,
                    "点击发送" if t.source == WEB else t.interval,
                    "运行中" if a else "暂停",
                    f"{t.low} ~ {t.high or '不限'}",
                )
                for key, data, a in q("SELECT id,data,active FROM tasks")
                for t in [Task(**json.loads(data))]
            ]
        elif i in (2, 3):
            heads = "ID 图片 商品名称 现价 上次价格 所在地 发布时间 发现时间 状态 详情链接 收藏 命中"
            rows = q(
                """SELECT id,image,title,price,(SELECT price FROM prices p WHERE p.id=g.id ORDER BY rowid DESC LIMIT 1 OFFSET 1),area,published,found,status,url,fav,matched FROM goods g """
                + ("WHERE fav " if i == 3 else "")
                + "ORDER BY rowid DESC"
            )
        elif i == 4:
            heads = "商品ID 价格 时间"
            rows = q("SELECT * FROM prices ORDER BY rowid DESC")
        elif i == 5:
            heads = "时间 渠道 内容 结果"
            rows = q("SELECT * FROM messages ORDER BY rowid DESC")
        else:
            heads = "时间 级别 内容"
            rows = q("SELECT * FROM events ORDER BY rowid DESC LIMIT 500")
        t = self.tables[i]
        if getattr(t, "cache", None) == rows:
            return
        old = self.selected()
        t.cache = rows
        t.clearContents()
        t.setRowCount(len(rows))
        t.setColumnCount(len(heads.split()))
        t.setHorizontalHeaderLabels(heads.split())
        for r, row in enumerate(rows):
            for c, v in enumerate(row):
                cell = W.QTableWidgetItem(str(v if v is not None else "—"))
                cell.setToolTip(cell.text())
                if i in (2, 3) and c == 1 and v and Path(v).is_file():
                    cell.setText("")
                    cell.setData(Qt.DecorationRole, QPixmap(v).scaledToHeight(48))
                    t.setRowHeight(r, 56)
                t.setItem(r, c, cell)
            if str(row[0]) == old:
                t.selectRow(r)
        t.resizeColumnsToContents()
