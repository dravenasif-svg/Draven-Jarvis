"""The common look of the extra windows (settings, memory graph, missions), in the colours of the identity in use."""
from PyQt6.QtCore import QEvent, QObject, Qt
from PyQt6.QtWidgets import QApplication, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

import theme


class _WhileSeen(QObject):
    def __init__(self, widget, timer):
        super().__init__(widget)
        self.timer = timer
        widget.installEventFilter(self)

    def eventFilter(self, _, e):
        if e.type() == QEvent.Type.Show:
            self.timer.start()
        elif e.type() == QEvent.Type.Hide:  # also when it is minimized
            self.timer.stop()
        return False


def while_seen(widget, timer, ms):
    """Run a drawing timer only while its widget is on the screen."""
    timer.setInterval(ms)
    if widget.isVisible():
        timer.start()
    _WhileSeen(widget, timer)


def sheet() -> str:
    t = theme.tint
    me = theme.me()
    return f"""
    QWidget {{ background: {t('#04121b')}; color: {t('#cfe6f2')}; font-family: Cousine, Consolas; font-size: 13px; }}
    QLabel {{ background: transparent; }} QLabel#dim {{ color: {t('#7b9aa6')}; }}
    QLabel#title {{ color: {me['main']}; font-size: 17px; letter-spacing: 2px; }}
    QLabel#head {{ color: {me['main']}; font-size: 14px; }}
    QPushButton, QComboBox, QLineEdit {{ background: {t('#071e2a')}; border: 1px solid {t('#155263')}; padding: 6px 11px; min-height: 18px; }}
    QPushButton:hover, QComboBox:hover {{ border-color: {me['main']}; }}
    QPushButton:checked, QPushButton#go {{ background: {t('#0d4555')}; border-color: {me['main']}; color: #ffffff; }}
    QPushButton:disabled {{ color: {t('#42636f')}; }} QLineEdit:focus, QPushButton:focus {{ border-color: {me['main']}; }}
    QComboBox QAbstractItemView {{ background: {t('#071e2a')}; border: 1px solid {t('#155263')}; selection-background-color: {t('#0d4555')}; }}
    QPlainTextEdit, QListWidget, QTextEdit {{ background: {t('#020b11')}; border: 1px solid {t('#12404f')}; padding: 5px; }}
    QListWidget::item {{ padding: 6px; }} QListWidget::item:selected {{ background: {t('#0d4555')}; color: #ffffff; }}
    QSlider::groove:horizontal {{ height: 4px; background: {t('#155263')}; }}
    QSlider::handle:horizontal {{ width: 14px; margin: -6px 0; background: {me['main']}; border-radius: 7px; }}
    QCheckBox::indicator {{ width: 15px; height: 15px; border: 1px solid {t('#1fa3b4')}; background: {t('#020b11')}; }}
    QCheckBox::indicator:checked {{ background: {me['main']}; }} QCheckBox {{ background: transparent; spacing: 9px; }}
    QScrollBar:vertical {{ width: 9px; background: transparent; }} QScrollBar::handle:vertical {{ background: {t('#155263')}; min-height: 30px; }}
    QScrollBar:horizontal {{ height: 9px; background: transparent; }} QScrollBar::handle:horizontal {{ background: {t('#155263')}; min-width: 30px; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }} QScrollArea {{ border: none; }}
    """


def label(text, name="", wrap=True):
    q = QLabel(text)
    q.setTextFormat(Qt.TextFormat.PlainText)
    q.setObjectName(name)
    q.setWordWrap(wrap)
    return q


def button(text, f=None, name="", check=False):
    b = QPushButton(text)
    b.setObjectName(name)
    b.setCheckable(check)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    if f:
        b.clicked.connect(lambda *_: f())
    return b


def row(*things, stretch=True):
    lay = QHBoxLayout()
    lay.setSpacing(8)
    for x in things:
        lay.addWidget(x) if isinstance(x, QWidget) else lay.addLayout(x)
    if stretch:
        lay.addStretch()
    return lay


class Window(QWidget):
    """Closes to nothing: hidden, and it does no work until it is opened again."""
    TITLE, SIZE = "", (900, 640)

    def __init__(self, ui, flags=Qt.WindowType.Window):
        super().__init__(None, flags)
        self.ui = ui
        self.setWindowTitle(self.TITLE)
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(18, 16, 18, 16)
        self.body.setSpacing(12)
        self.setStyleSheet(sheet())
        area = QApplication.primaryScreen().availableGeometry()
        w, h = min(self.SIZE[0], area.width() - 60), min(self.SIZE[1], area.height() - 80)
        self.setGeometry(area.x() + (area.width() - w) // 2, area.y() + (area.height() - h) // 2, w, h)

    def restyle(self):
        self.setStyleSheet(sheet())

    def open(self, *_):
        self.showNormal() if self.isMinimized() else self.show()
        self.raise_()
        self.activateWindow()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            self.close()
        else:
            super().keyPressEvent(e)

    def closeEvent(self, e):
        e.ignore()
        self.hide()
