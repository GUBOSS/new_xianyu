import json
from pathlib import Path

from PySide6 import QtWidgets as W
from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QPixmap

from .browser import WEB
from .excel import SOURCE
from .manual import Manual, listing
from .model import Task
from .refresh import GAP, MIN_GAP
from .shop import Shop, search_url, trusted

PAGES = [
    "监控首页",
    "监控任务",
    "商品列表",
    "收藏商品",
    "价格历史",
    "消息记录",
    "运行日志",
    "系统设置",
    "闲鱼搜索",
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
    "后台逐页刷新（0 关闭）",
]
CONFIG = {
    "暗色主题": False,
    "关闭到托盘": True,
    "开机自启动": False,
    "JSON 文件": "",
    GAP: MIN_GAP,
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
            if k == "web_minutes":
                w.setMaximum(10080)
                w.setSpecialValueText("关闭")
                w.setSuffix(" 分钟后开始下一轮")
            elif k == GAP:
                w.setMinimum(MIN_GAP)
                w.setToolTip("后台所有关键词、所有分页共用。请按授权要求调高间隔。")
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
    return b


class Window(W.QMainWindow):
    def __init__(self, db, cfg):
        super().__init__()
        self.db = db
        self.cfg = cfg
        self.setWindowTitle("闲鱼监控助手   ·   1.4")
        self.resize(1160, 740)
        root = W.QWidget()
        self.setCentralWidget(root)
        row = W.QHBoxLayout(root)
        row.setContentsMargins(0, 0, 0, 0)
        side = W.QFrame()
        side.setObjectName("side")
        side.setFixedWidth(183)
        column = W.QVBoxLayout(side)
        column.setContentsMargins(14, 22, 14, 16)
        brand = W.QLabel("   ◈   拾物")
        brand.setObjectName("brand")
        column.addWidget(brand)
        column.addSpacing(24)
        self.nav = W.QListWidget()

        self.nav.addItems(PAGES)
        column.addWidget(self.nav)
        version = W.QLabel("    闲鱼监控助手     1.4")
        version.setObjectName("version")
        column.addWidget(version)
        row.addWidget(side)
        self.stack = W.QStackedWidget()
        row.addWidget(self.stack)
        self.tables = {}
        self.cards = []
        for i, name in enumerate(PAGES):
            page = W.QWidget()
            self.stack.addWidget(page)
            layout = W.QVBoxLayout(page)
            layout.setContentsMargins(26, 20, 26, 18)
            layout.setSpacing(14)
            heading = W.QLabel(name)
            heading.setObjectName("heading")
            layout.addWidget(heading)
            bar = W.QHBoxLayout()
            layout.addLayout(bar)
            if i == 0:
                hero = W.QFrame()
                hero.setObjectName("hero")
                group = W.QVBoxLayout(hero)
                group.setContentsMargins(24, 20, 24, 24)
                group.setSpacing(14)
                title = W.QLabel("今天想找什么？")
                title.setObjectName("heroTitle")
                group.addWidget(title)
                search = W.QHBoxLayout()
                self.keyword = W.QLineEdit()
                self.keyword.setPlaceholderText("输入商品名称，例如 闪600")
                self.keyword.setClearButtonEnabled(True)
                self.keyword.returnPressed.connect(self.quick)
                self.cap = W.QDoubleSpinBox()
                self.cap.setRange(0, 100000000)
                self.cap.setSpecialValueText("最高价不限")
                self.cap.setPrefix("¥  ")
                self.cap.setButtonSymbols(W.QAbstractSpinBox.NoButtons)
                self.cap.setFixedWidth(140)
                self.region = W.QLineEdit()
                self.region.setPlaceholderText("全国")
                self.region.setFixedWidth(104)
                search.addWidget(self.keyword, 1)
                search.addWidget(self.cap)
                search.addWidget(self.region)
                start = button(search, "开始搜索   →", self.quick)
                start.setObjectName("search")
                group.addLayout(search)
                auto = W.QHBoxLayout()
                self.automatic = W.QCheckBox("后台逐页刷新")
                self.minutes = W.QSpinBox()
                self.minutes.setRange(1, 10080)
                self.minutes.setValue(5)
                self.minutes.setSuffix(" 分钟后开始下一轮")
                self.minutes.hide()
                self.automatic.toggled.connect(self.minutes.setVisible)
                self.automatic.toggled.connect(
                    lambda enabled, start=start: start.setText(
                        "开始监控   →" if enabled else "开始搜索   →"
                    )
                )
                auto.addWidget(self.automatic)
                auto.addWidget(self.minutes)
                auto.addStretch()
                auto.addWidget(
                    W.QLabel("仅在获准定时访问时开启，访问间隔可在系统设置中调整")
                )
                group.addLayout(auto)
                layout.addWidget(hero)
                grid = W.QGridLayout()
                grid.setSpacing(10)
                for j in range(6):
                    card = W.QLabel()
                    card.setObjectName("card")
                    card.setFixedHeight(88)
                    grid.addWidget(card, 0, j)
                    grid.setColumnStretch(j, 1)
                    self.cards.append(card)
                layout.addLayout(grid)
                recent = W.QHBoxLayout()
                label = W.QLabel("最近发现")
                label.setObjectName("section")
                recent.addWidget(label, 1)
                button(recent, "全部商品  →", lambda: self.nav.setCurrentRow(2))
                layout.addLayout(recent)
                self.recent = W.QListWidget()
                self.recent.setObjectName("recent")
                self.recent.itemDoubleClicked.connect(
                    lambda item: self.open_link(item.data(Qt.UserRole))
                )
                layout.addWidget(self.recent, 1)
            elif i == 8:
                self.shop = Shop(Path(self.db.path).parent)
                button(
                    bar,
                    "闲鱼首页 / 登录",
                    lambda: self.open_link("https://www.goofish.com/"),
                )
                button(bar, "回到首页", lambda: self.nav.setCurrentRow(0))
                button(
                    bar, "查看商品", lambda: self.nav.setCurrentRow(2)
                ).setObjectName("primary")
                bar.addStretch()
                layout.addWidget(self.shop, 1)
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
                    button(
                        bar, "＋ 新建任务", lambda: self.action("新建")
                    ).setObjectName("primary")
                    for label in ["启动", "暂停", "编辑"]:
                        button(bar, label, lambda _, s=label: self.action(s))
                    button(bar, "打开搜索页", self.web_search)
                    bar.addStretch()
                    more = W.QPushButton("更多")
                    menu = W.QMenu(more)
                    for label in ["全部启动", "全部停止", "删除"]:
                        menu.addAction(
                            label, lambda checked=False, s=label: self.action(s)
                        )
                    menu.addSeparator()
                    menu.addAction(
                        "用外部浏览器打开", lambda: self.web_search(external=True)
                    )
                    more.setMenu(menu)
                    bar.addWidget(more)
                    self.scan_status = W.QLabel()
                    self.scan_status.setTextFormat(Qt.PlainText)
                    self.scan_status.setWordWrap(True)
                    self.scan_status.setObjectName("scan")
                    layout.addWidget(self.scan_status)
                if i == 2:
                    self.scope = W.QComboBox()
                    self.scope.setMinimumWidth(200)
                    self.scope.setMaximumWidth(300)
                    self.scope.activated.connect(self.refresh)
                    self.scope.setToolTip(
                        "按任务查看最近一轮已读取的商品，更多历史可选全部商品"
                    )
                    bar.addWidget(self.scope)
                    self.count = W.QLabel()
                    bar.addWidget(self.count)
                    bar.addStretch()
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
                bar.addStretch()
                table.setShowGrid(False)
                table.verticalHeader().setDefaultSectionSize(45)
                table.horizontalHeader().setStretchLastSection(i != 1)
                table.horizontalHeader().setDefaultAlignment(
                    Qt.AlignLeft | Qt.AlignVCenter
                )
                table.setWordWrap(False)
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
        from .style import stylesheet

        self.setStyleSheet(stylesheet(bg, fg, panel, alt, self.cfg["暗色主题"]))

    def quick(self) -> None:
        """按首页条件复用或创建任务，并直接打开关键词搜索。"""
        key = self.keyword.text().strip(" 、")
        if not key or "、" in key:
            self.statusBar().showMessage(
                "请输入一个商品关键词，多关键词请在任务页设置", 5000
            )
            self.keyword.setFocus()
            return
        task = Task(
            key,
            high=self.cap.value(),
            area=self.region.text().strip(),
            source=WEB,
            web_minutes=self.minutes.value() if self.automatic.isChecked() else 0,
        )
        with self.db.open() as conn:
            existing = next(
                (
                    i
                    for i, data in conn.execute("SELECT id,data FROM tasks")
                    if Task(**json.loads(data)) == task
                ),
                None,
            )
            if existing is None:
                conn.execute(
                    "INSERT INTO tasks(data,active) VALUES(?,1)",
                    (json.dumps(vars(task)),),
                )
            else:
                conn.execute("UPDATE tasks SET active=1 WHERE id=?", (existing,))
        if task.web_minutes:
            self.nav.setCurrentRow(1)
            self.refresh()
        else:
            self.open_link(search_url(key))

    def open_link(self, url: QUrl | str) -> None:
        """在应用内查看闲鱼商品；其他来源的外部链接仍使用系统浏览器。"""
        if not url:
            return
        target = QUrl(url)
        if trusted(target):
            self.nav.setCurrentRow(8)
            self.shop.open(target)
        elif target.scheme() in ("http", "https"):
            QDesktopServices.openUrl(target)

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
            self.open_link(url)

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

    def web_search(self, checked=False, *, external: bool = False) -> None:
        """选择任务关键词，默认在内置搜索页打开。"""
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
        url = search_url(key)
        if not external:
            task = Task(**json.loads(rows[0][0]))
            if task.source == WEB and not task.web_minutes:
                self.db.query("UPDATE tasks SET active=1 WHERE id=?", (tid,))
            self.open_link(url)
        elif not QDesktopServices.openUrl(url):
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
                else Task("", source=WEB)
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
                f"仅在获准定时访问时开启。所有自动翻页共用 {self.cfg[GAP]} 秒间隔，"
                "请按授权要求在系统设置中调整。关闭时只识别前台搜索页。"
            )
            web_tip.setWordWrap(True)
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
                f.setRowVisible(controls["web_minutes"], name == WEB)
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
                else:
                    t.web_minutes = 0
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
        if s == "启动" and tid:
            rows = self.db.query("SELECT data FROM tasks WHERE id=?", (tid,))
            if rows:
                task = Task(**json.loads(rows[0][0]))
                if task.source == WEB and not task.web_minutes:
                    self.web_search()

    def latest_query(self) -> tuple[str, tuple]:
        """更新逐页监控的结果范围，返回对应 SQL 条件与参数。"""
        choices = self.db.query(
            "SELECT task,keyword FROM web_items UNION SELECT task,keyword FROM web_ready ORDER BY 1,2"
        )
        if choices != getattr(self, "scopes", None):
            old = self.scope.currentData()
            self.scopes = choices
            self.scope.clear()
            self.scope.addItem("全部商品")
            for index, (task, keyword) in enumerate(choices, 1):
                self.scope.addItem(f"最近一轮 · {task} · {keyword}", (task, keyword))
                if (task, keyword) == old:
                    self.scope.setCurrentIndex(index)
        if self.scope.currentData():
            return (
                "WHERE g.id IN (SELECT item FROM web_items WHERE task=? AND keyword=?) ",
                self.scope.currentData(),
            )
        return "", ()

    def refresh(self):
        """刷新当前页，保留选中的记录。"""
        i = self.stack.currentIndex()
        q = self.db.query
        if i in (7, 8):
            return
        if i == 0:
            recent = q(
                "SELECT title,price,area,url FROM goods ORDER BY rowid DESC LIMIT 8"
            )
            if getattr(self, "recent_rows", None) != recent:
                self.recent_rows = recent
                self.recent.clear()
                for title, price, area, url in recent:
                    amount = f"¥ {price:,.2f}" if price is not None else "待核价"
                    item = W.QListWidgetItem(
                        f"{amount}      {area or '地区未知'}     ·     {title}"
                    )
                    item.setData(Qt.UserRole, url)
                    self.recent.addItem(item)
                if not recent:
                    self.recent.addItem(
                        "还没有商品。搜索后，识别到的商品会出现在这里。"
                    )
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
                    f'{label}<br><span style="font-size:24px;font-weight:600">{q("SELECT count(*) FROM " + sql)[0][0]}</span>'
                )
            return
        if i == 1:
            heads = "编号 关键词 数据源 刷新方式 状态 价格范围"
            rows = [
                (
                    key,
                    t.keyword,
                    t.source,
                    (f"逐页 · {t.web_minutes} 分钟" if t.web_minutes else "前台识别")
                    if t.source == WEB
                    else f"{t.interval} 秒",
                    "运行中" if a else "暂停",
                    f"{t.low} ~ {t.high or '不限'}",
                )
                for key, data, a in q("SELECT id,data,active FROM tasks")
                for t in [Task(**json.loads(data))]
            ]
        elif i in (2, 3):
            heads = "ID 图片 商品名称 现价 上次价格 所在地 发布时间 发现时间 状态 详情链接 收藏 命中"
            where, params = ("WHERE fav ", ()) if i == 3 else self.latest_query()
            rows = q(
                """SELECT id,image,title,price,CASE WHEN g.price IS NULL
                THEN (SELECT price FROM prices p WHERE p.id=g.id ORDER BY rowid DESC LIMIT 1)
                ELSE (SELECT price FROM prices p WHERE p.id=g.id ORDER BY rowid DESC LIMIT 1 OFFSET 1) END,area,published,found,status,url,fav,matched FROM goods g """
                + where
                + "ORDER BY rowid DESC",
                params,
            )
            if i == 2:
                self.count.setText(f"{len(rows)} 件")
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
        for c in range(t.columnCount()):
            t.setColumnWidth(c, max(88, min(360, t.columnWidth(c) + 14)))
        if i in (2, 3):
            for c in [0, 9]:
                t.hideColumn(c)
            t.horizontalHeader().setSectionResizeMode(2, W.QHeaderView.Stretch)
        if i == 1:
            t.horizontalHeader().setSectionResizeMode(1, W.QHeaderView.Stretch)
