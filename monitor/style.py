"""桌面端统一样式。"""


def stylesheet(bg: str, fg: str, panel: str, alt: str, dark: bool) -> str:
    """用当前主题色生成导航、表单、列表和首页的样式。"""
    line = "#33435a" if dark else "#dfe6ee"
    selected = "#25504e" if dark else "#def4ed"
    return f"""
        QWidget {{font:14px "Microsoft YaHei UI","Noto Sans CJK SC";color:{fg};}}
        QMainWindow,QDialog,QStackedWidget {{background:{bg};}}
        QFrame#side,QListWidget {{background:#10263a;border:none;color:#bbccda;outline:0;}}
        QLabel#brand {{color:#a1f3d0;font-size:23px;font-weight:700;}}
        QLabel#version {{color:#93afc1;font-size:12px;}}
        QListWidget::item {{padding:12px 16px;margin:3px 0;border-radius:9px;}}
        QListWidget::item:hover {{background:#19354b;}}
        QListWidget::item:selected {{background:#245454;color:#cbffe8;font-weight:600;}}
        QLabel#heading {{font-size:23px;font-weight:700;}}
        QLabel#section {{font-size:17px;font-weight:600;}}
        QLabel#hint {{font-size:12px;color:#698594;}}
        QFrame#hero {{background:qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #12433f,stop:1 #14645c);border-radius:16px;}}
        QFrame#hero QCheckBox,QFrame#hero QLabel {{color:#ceece6;font-size:13px;}}
        QLabel#scan {{color:{"#86dbbf" if dark else "#116758"};font-weight:600;}}
        QFrame#hero QLabel#heroTitle {{color:white;font-size:20px;font-weight:600;}}
        QLabel#card,QListWidget#recent,QTableWidget {{background:{panel};color:{fg};border:1px solid {line};border-radius:12px;padding:10px;outline:0;}}
        QListWidget#recent::item {{padding:10px;color:{fg};}}
        QListWidget#recent::item:hover,QListWidget#recent::item:selected,QTableWidget::item:selected {{background:{selected};color:{fg};}}
        QTableWidget::item {{padding:6px;border-bottom:1px solid {line};}}
        QHeaderView::section {{background:{alt};border:none;padding:9px;color:{fg};font-weight:600;}}
        QLineEdit,QAbstractSpinBox,QComboBox,QPushButton,QToolButton {{background:{panel};border:1px solid {line};border-radius:8px;min-height:22px;padding:6px 11px;}}
        QAbstractSpinBox QLineEdit {{background:transparent;border:none;padding:0;}}
        QLineEdit:focus,QComboBox:focus,QAbstractSpinBox:focus {{border-color:#19ab8c;}}
        QPushButton:hover,QToolButton:hover {{background:{selected};}}
        QPushButton#primary {{background:#087665;color:white;border-color:#087665;font-weight:600;}}
        QPushButton#search {{background:#a8f2cb;color:#113e36;font-weight:700;border:0;padding:10px 20px;}}
        QPushButton#search:hover {{background:#caffdd;}}
        QPushButton#primary:hover {{background:#0f927c;}}
        QMenu,QComboBox QAbstractItemView {{background:{panel};color:{fg};padding:6px;}}
        QMenu::item {{padding:8px 18px;}}
        QMenu::item:selected {{background:{selected};}}
    """
