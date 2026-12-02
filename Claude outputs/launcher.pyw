"""
Launcher  —  starts the programs you've made, sorted into groups.

Styled like I.O.T / V.O.T: a frameless window on a diagonal gradient with see-through rounded panels (the
palettes, style sheet and window chrome are copied from I.O.T's scripts\\iot_qt.py so this file stands alone).

  * Left panel   : your groups. "+ New" makes one; right-click a group to rename, reorder or delete it.
  * Programs     : the chosen group's programs as tiles (icon, line, name, green play box, version).
                   Click = show its description below, double-click or the green box = run it,
                   right-click = edit / move / remove. Scrolls when there are more than fit.
  * Messages     : about a quarter of the height: the clicked program's description, then what's happened
                   (started, closed, errors).

Drop files (programs, scripts, shortcuts) onto the window to add them to the current group.
Saved in launcher_settings.json next to this file; errors go to launcher_crash.log.

Python package:  pip install PySide6
"""
import os
import re
import sys
import json
import html
import time
import shlex
import threading
import traceback
import subprocess
from datetime import datetime

# --- .pyw support: with no console, stdout/stderr are None, so print() would fail. Keep printed text instead.
if sys.stdout is None or sys.stderr is None:
    import io as _io
    _console = _io.StringIO()
    if sys.stdout is None:
        sys.stdout = _console
    if sys.stderr is None:
        sys.stderr = _console

APP_NAME = "Launcher"
APP_SUBTITLE = "Program Launcher"
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
IS_WIN = sys.platform == "win32"


def _require(module, pip_name):
    """A missing package is explained (and how to install it) instead of a bare traceback."""
    try:
        return __import__(module)
    except ImportError as err:
        text = (f"{APP_NAME} needs the '{pip_name}' package, which isn't installed for this Python:\n"
                f"{sys.executable}\n\nInstall it with:\n    \"{sys.executable}\" -m pip install {pip_name}\n\n({err})")
        print(text, file=sys.stderr)
        if IS_WIN:
            try:
                import ctypes
                ctypes.windll.user32.MessageBoxW(None, text, f"{APP_NAME} couldn't start", 0x10)
            except Exception:
                pass
        sys.exit(1)


_require("PySide6", "PySide6")

from PySide6.QtCore import (QEvent, QFileInfo, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer,  # noqa: E402
                            QUrl, Signal)
from PySide6.QtGui import (QColor, QDesktopServices, QFont, QFontDatabase, QGuiApplication, QIcon,  # noqa: E402
                           QKeySequence, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QShortcut)
from PySide6.QtWidgets import (QApplication, QDialog, QFileDialog, QFileIconProvider, QFrame,  # noqa: E402
                               QGraphicsDropShadowEffect, QGridLayout, QHBoxLayout, QLabel, QLayout, QLineEdit,
                               QMainWindow, QMenu, QPlainTextEdit, QPushButton, QScrollArea, QSizePolicy, QSplitter,
                               QTextBrowser, QVBoxLayout, QWidget)


def _resolve_config_dir():
    """Settings and log live next to the script; if that folder is read-only, use the usual per-user place."""
    try:
        probe = os.path.join(SCRIPT_DIR, ".launcher_write_test")
        with open(probe, "w"):
            pass
        os.remove(probe)
        return SCRIPT_DIR
    except OSError:
        if IS_WIN:
            base = os.environ.get("APPDATA") or os.path.expanduser("~")
        elif sys.platform == "darwin":
            base = os.path.expanduser("~/Library/Application Support")
        else:
            base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
        path = os.path.join(base, "Launcher")
        os.makedirs(path, exist_ok=True)
        return path


CONFIG_DIR = _resolve_config_dir()
SETTINGS_FILE = os.path.join(CONFIG_DIR, "launcher_settings.json")
CRASH_LOG_FILE = os.path.join(CONFIG_DIR, "launcher_crash.log")

FRAMELESS = True          # False = use the normal title bar
SIDEBAR_WIDTH = 290       # about the width of Claude Desktop's sidebar
TILE_W, TILE_H, ICON_PX = 150, 196, 64
URL_RE = re.compile(r"^[a-z][a-z0-9+.\-]*://", re.I)
QUICK_EXIT_SECONDS = 10   # a program that closes with an error this soon after starting is reported
LOG_LIMIT = 200


def log_crash(kind, exc_type, exc, tb):
    """Writes an error to launcher_crash.log with the system details."""
    traceback.print_exception(exc_type, exc, tb)
    try:
        import platform
        import PySide6
        from PySide6.QtCore import qVersion
        if os.path.exists(CRASH_LOG_FILE) and os.path.getsize(CRASH_LOG_FILE) > 1_000_000:
            os.replace(CRASH_LOG_FILE, CRASH_LOG_FILE + ".old")
        with open(CRASH_LOG_FILE, "a", encoding="utf-8") as handle:
            handle.write(f"{datetime.now():%Y-%m-%d %H:%M:%S}  {kind}  |  {platform.platform()}  |  "
                         f"Python {platform.python_version()}  |  Qt {qVersion()} (PySide6 {PySide6.__version__})\n")
            handle.write("".join(traceback.format_exception(exc_type, exc, tb)) + "\n")
    except Exception:
        pass


# ==================================================================== palettes (I.O.T's, plus the play button)

PALETTES = {
    "dark": {
        "grad_start": "#000000", "grad_end": "#0a1f5c",
        "text": "#e8ecf8", "muted": "#8ea0c8", "field": "#aab8da", "faint": "#5d6b92",
        "accent": "#4d8dff", "accent_strong": "#2f6bff", "accent_soft": "rgba(77,141,255,60)",
        "success": "#3ddc97", "danger": "#ff6b7a", "warning": "#f5b54a",
        "card_bg": "rgba(255,255,255,12)", "card_border": "rgba(255,255,255,26)",
        "row_bg": "rgba(6,14,40,170)", "row_border": "rgba(120,150,255,38)", "row_hover": "rgba(120,160,255,110)",
        "info_bg": "rgba(0,0,0,70)", "info_border": "rgba(140,170,255,30)",
        "input_bg": "rgba(0,0,0,120)", "input_border": "rgba(140,170,255,50)",
        "btn_bg": "rgba(255,255,255,20)", "btn_border": "rgba(255,255,255,34)", "btn_hover": "rgba(255,255,255,36)",
        "btn_pressed": "rgba(255,255,255,14)", "btn_disabled_text": "rgba(232,236,248,80)",
        "btn_disabled_bg": "rgba(255,255,255,8)",
        "scroll": "rgba(255,255,255,45)", "scroll_hover": "rgba(255,255,255,80)",
        "tooltip_bg": "#0d1838", "tooltip_border": "#2f4a9a", "menu_bg": "#0b1430", "menu_border": "#2f4a9a",
        "win_btn": "#c8d2ee", "edge": (120, 150, 255, 60),
        "danger_bg": "rgba(255,90,110,40)", "danger_border": "rgba(255,107,122,90)",
        "danger_hover": "rgba(255,90,110,80)", "shadow": (0, 0, 0, 160), "divider": (255, 255, 255, 18),
        "row_active": "rgba(77,141,255,70)", "tile_line": "rgba(140,170,255,45)",
        "play": "#1f9d55", "play_hover": "#27b765", "play_pressed": "#17803f",
    },
    "light": {
        "grad_start": "#ffffff", "grad_end": "#c3d3ff",
        "text": "#0f1b3d", "muted": "#56668f", "field": "#3f507c", "faint": "#9aa6c6",
        "accent": "#2f6bff", "accent_strong": "#2f6bff", "accent_soft": "rgba(47,107,255,45)",
        "success": "#13a06b", "danger": "#e0475a", "warning": "#c98410",
        "card_bg": "rgba(255,255,255,130)", "card_border": "rgba(47,80,170,38)",
        "row_bg": "rgba(255,255,255,185)", "row_border": "rgba(60,100,220,45)", "row_hover": "rgba(47,107,255,140)",
        "info_bg": "rgba(236,241,255,200)", "info_border": "rgba(60,100,220,35)",
        "input_bg": "rgba(255,255,255,225)", "input_border": "rgba(60,100,220,70)",
        "btn_bg": "rgba(255,255,255,175)", "btn_border": "rgba(47,80,170,55)", "btn_hover": "rgba(255,255,255,250)",
        "btn_pressed": "rgba(222,231,255,255)", "btn_disabled_text": "rgba(15,27,61,90)",
        "btn_disabled_bg": "rgba(255,255,255,90)",
        "scroll": "rgba(15,27,61,55)", "scroll_hover": "rgba(15,27,61,95)",
        "tooltip_bg": "#ffffff", "tooltip_border": "#9db4ec", "menu_bg": "#ffffff", "menu_border": "#9db4ec",
        "win_btn": "#33426b", "edge": (60, 100, 220, 70),
        "danger_bg": "rgba(224,71,90,28)", "danger_border": "rgba(224,71,90,110)",
        "danger_hover": "rgba(224,71,90,60)", "shadow": (30, 50, 120, 60), "divider": (15, 27, 61, 22),
        "row_active": "rgba(47,107,255,45)", "tile_line": "rgba(60,100,220,50)",
        "play": "#1f9d55", "play_hover": "#27b765", "play_pressed": "#17803f",
    },
}
P = dict(PALETTES["dark"])   # the current palette (changed in place by set_palette)
_theme_listeners = []


def on_theme_change(callback):
    _theme_listeners.append(callback)


def set_palette(name):
    P.clear()
    P.update(PALETTES[name])
    app = QApplication.instance()
    if app:
        app.setStyleSheet(build_qss())
    for listener in list(_theme_listeners):
        try:
            listener()
        except RuntimeError:   # a listener whose widget has gone
            _theme_listeners.remove(listener)


def build_qss():
    p = P
    return f"""
* {{ color: {p['text']}; }}
QWidget#transparent {{ background: transparent; border: none; }}
QLabel#title {{ font-size: 24pt; font-weight: 800; letter-spacing: 2px; }}
QLabel#subtitle {{ color: {p['muted']}; font-size: 10pt; font-weight: 600; }}
QLabel#h2 {{ font-size: 15pt; font-weight: 800; }}
QLabel#muted {{ color: {p['muted']}; }}
QLabel#faint {{ color: {p['faint']}; }}
QLabel#fieldlabel {{ color: {p['field']}; font-weight: 700; font-size: 9pt; letter-spacing: 1px; }}
QLabel#empty {{ color: {p['muted']}; font-size: 12pt; }}
QFrame#card {{ background: {p['card_bg']}; border: 1px solid {p['card_border']}; border-radius: 20px; }}
QFrame#card QLabel, QFrame#tile QLabel, QFrame#grouprow QLabel {{ background: transparent; border: none; }}
QFrame#tile {{ background: {p['row_bg']}; border: 1px solid {p['row_border']}; border-radius: 14px; }}
QFrame#tile[state="hover"] {{ border: 1px solid {p['row_hover']}; }}
QFrame#tile[state="selected"] {{ border: 2px solid {p['accent']}; }}
QFrame#tileline {{ background: {p['tile_line']}; border: none; }}
QLabel#tilename {{ color: {p['text']}; font-size: 9pt; font-weight: 600; }}
QLabel#tilename[state="selected"] {{ color: {p['accent']}; font-weight: 700; }}
QLabel#version {{ color: {p['muted']}; font-size: 9pt; font-weight: 600; }}
QFrame#grouprow {{ background: transparent; border: none; border-radius: 10px; }}
QFrame#grouprow:hover {{ background: {p['btn_hover']}; }}
QFrame#grouprow[active="true"] {{ background: {p['row_active']}; }}
QLabel#groupname {{ font-size: 10pt; }}
QLabel#groupname[active="true"] {{ color: {p['accent']}; font-weight: 700; }}
QLabel#groupcount {{ color: {p['faint']}; font-size: 9pt; }}
QLineEdit, QPlainTextEdit {{ background: {p['input_bg']}; border: 1px solid {p['input_border']};
    border-radius: 10px; padding: 6px 10px; selection-background-color: {p['accent_strong']}; }}
QLineEdit:focus, QPlainTextEdit:focus {{ border: 1px solid {p['accent']}; }}
QTextBrowser#messages {{ background: transparent; border: none; }}
QPushButton {{ background: {p['btn_bg']}; border: 1px solid {p['btn_border']};
    border-radius: 12px; padding: 9px 20px; font-weight: 700; }}
QPushButton:hover {{ background: {p['btn_hover']}; }}
QPushButton:pressed {{ background: {p['btn_pressed']}; }}
QPushButton:disabled {{ color: {p['btn_disabled_text']}; background: {p['btn_disabled_bg']}; }}
QPushButton#primary {{ border: none; color: #ffffff;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #3a78ff, stop:1 #1c3fae); }}
QPushButton#primary:hover {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #5a8fff, stop:1 #2650cc); }}
QPushButton#danger {{ background: {p['danger_bg']}; border: 1px solid {p['danger_border']}; }}
QPushButton#danger:hover {{ background: {p['danger_hover']}; }}
QPushButton#small {{ padding: 6px 14px; border-radius: 10px; }}
QPushButton#ghost {{ background: transparent; border: none; padding: 6px 10px; }}
QPushButton#ghost:hover {{ background: {p['btn_hover']}; }}
QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget#transparent {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 14px; margin: 4px; }}
QScrollBar::handle:vertical {{ background: {p['scroll']}; border-radius: 3px; min-height: 50px; }}
QScrollBar::handle:vertical:hover {{ background: {p['scroll_hover']}; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ height: 0; background: none; }}
QSplitter::handle {{ background: transparent; }}
QMenu {{ background: {p['menu_bg']}; border: 1px solid {p['menu_border']}; border-radius: 10px; padding: 6px; }}
QMenu::item {{ padding: 7px 26px 7px 30px; border-radius: 7px; background: transparent; }}
QMenu::item:selected {{ background: {p['accent_strong']}; color: #ffffff; }}
QMenu::item:disabled {{ color: {p['faint']}; }}
QMenu::separator {{ height: 1px; background: {p['card_border']}; margin: 5px 10px; }}
QPushButton#winbtn, QPushButton#winclose {{ background: transparent; border: none; border-radius: 8px;
    padding: 0; min-width: 50px; max-width: 50px; min-height: 36px; max-height: 36px; color: {p['win_btn']}; }}
QPushButton#winbtn:hover {{ background: {p['btn_hover']}; }}
QPushButton#winbtn:pressed {{ background: {p['btn_pressed']}; }}
QPushButton#winclose:hover {{ background: #e81123; color: #ffffff; }}
QPushButton#winclose:pressed {{ background: #b40f1d; }}
QToolTip {{ background: {p['tooltip_bg']}; color: {p['text']}; border: 1px solid {p['tooltip_border']};
    border-radius: 8px; padding: 6px; }}
"""


# ==================================================================== small helpers (as I.O.T)

def later(callback, ms=0):
    QTimer.singleShot(ms, callback)


def paint_gradient(widget):
    painter = QPainter(widget)
    rect = widget.rect()
    gradient = QLinearGradient(QPointF(rect.topLeft()), QPointF(rect.bottomRight()))
    gradient.setColorAt(0.0, QColor(P["grad_start"]))
    gradient.setColorAt(1.0, QColor(P["grad_end"]))
    painter.fillRect(rect, gradient)
    painter.end()


def set_round_corners(widget):
    """Windows 11: ask DWM for rounded corners + shadow on a frameless window."""
    if not IS_WIN:
        return
    try:
        import ctypes
        pref = ctypes.c_int(2)  # DWMWCP_ROUND
        ctypes.windll.dwmapi.DwmSetWindowAttribute(int(widget.winId()), 33, ctypes.byref(pref), ctypes.sizeof(pref))
    except Exception:
        pass


def repolish(widget):
    widget.style().unpolish(widget)
    widget.style().polish(widget)
    widget.update()


def set_prop(widget, name, value):
    """Sets a style-sheet property (e.g. a tile's state) and re-applies the style if it changed."""
    if widget.property(name) != value:
        widget.setProperty(name, value)
        repolish(widget)


def add_shadow(widget, blur=40, offset=8):
    shadow = QGraphicsDropShadowEffect(widget)
    shadow.setBlurRadius(blur)
    shadow.setOffset(0, offset)
    shadow.setColor(QColor(*P["shadow"]))
    widget.setGraphicsEffect(shadow)
    on_theme_change(lambda: shadow.setColor(QColor(*P["shadow"])))
    return shadow


def card(parent=None):
    frame = QFrame(parent)
    frame.setObjectName("card")
    add_shadow(frame)
    return frame


def button(text, kind="", tip="", callback=None):
    widget = QPushButton(text)
    if kind:
        widget.setObjectName(kind)
    if tip:
        widget.setToolTip(tip)
    widget.setCursor(Qt.CursorShape.PointingHandCursor)
    if callback:
        widget.clicked.connect(lambda _=False: callback())
    return widget


def label(text="", kind="", wrap=False):
    widget = QLabel(text)
    if kind:
        widget.setObjectName(kind)
    if wrap:
        widget.setWordWrap(True)
    return widget


def caps(text):
    return label(text.upper(), "fieldlabel")


def _icon_font():
    families = set(QFontDatabase.families())
    for family in ("Segoe Fluent Icons", "Segoe MDL2 Assets"):
        if family in families:
            return family
    return None


def _buttons_row(*widgets):
    row = QHBoxLayout()
    row.addStretch(1)
    for widget in widgets:
        widget.setMinimumWidth(110)
        row.addWidget(widget)
    return row


# ==================================================================== window chrome (as I.O.T / V.O.T)

class WindowControls(QWidget):
    """Minimise / maximise-restore / close buttons for the frameless main window."""

    def __init__(self, win, parent):
        super().__init__(parent)
        self.win = win
        family = _icon_font()
        self.glyphs = ({"min": "", "max": "", "restore": "", "close": ""} if family else
                       {"min": "—", "max": "☐", "restore": "❐", "close": "✕"})
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        self.b_min = self._button("min", "winbtn", "Minimise", family)
        self.b_max = self._button("max", "winbtn", "Maximise", family)
        self.b_close = self._button("close", "winclose", "Close", family)
        for widget in (self.b_min, self.b_max, self.b_close):
            row.addWidget(widget)
        self.b_min.clicked.connect(win.showMinimized)
        self.b_max.clicked.connect(self.toggle_max)
        self.b_close.clicked.connect(win.close)
        self.adjustSize()

    def _button(self, key, kind, tip, family):
        widget = QPushButton(self.glyphs[key])
        widget.setObjectName(kind)
        widget.setToolTip(tip)
        widget.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        widget.setFont(QFont(family, 10) if family else QFont(widget.font().family(), 12))
        return widget

    def toggle_max(self):
        if self.win.isMaximized():
            self.win.showNormal()
        else:
            self.win.showMaximized()

    def sync(self):
        maxed = self.win.isMaximized()
        self.b_max.setText(self.glyphs["restore" if maxed else "max"])
        self.b_max.setToolTip("Restore" if maxed else "Maximise")


def _edges_at(widget, pos, margin=8):
    rect, edges = widget.rect(), Qt.Edge(0)
    if pos.x() <= margin:
        edges |= Qt.Edge.LeftEdge
    if pos.x() >= rect.width() - margin:
        edges |= Qt.Edge.RightEdge
    if pos.y() <= margin:
        edges |= Qt.Edge.TopEdge
    if pos.y() >= rect.height() - margin:
        edges |= Qt.Edge.BottomEdge
    return edges


def _cursor_for(edges):
    L, R, T, B = Qt.Edge.LeftEdge, Qt.Edge.RightEdge, Qt.Edge.TopEdge, Qt.Edge.BottomEdge
    if (edges & L and edges & T) or (edges & R and edges & B):
        return Qt.CursorShape.SizeFDiagCursor
    if (edges & R and edges & T) or (edges & L and edges & B):
        return Qt.CursorShape.SizeBDiagCursor
    if edges & L or edges & R:
        return Qt.CursorShape.SizeHorCursor
    if edges & T or edges & B:
        return Qt.CursorShape.SizeVerCursor
    return None


class WindowRoot(QWidget):
    """Central widget of the frameless window: paints the gradient, drags from the header, resizes from edges."""

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.drag_limit = 100          # dragging allowed above this y (the header)
        self.controls = None
        self.setMouseTracking(True)

    def _edges(self, pos):
        if not FRAMELESS or self.win.isMaximized() or self.win.isFullScreen():
            return Qt.Edge(0)
        return _edges_at(self, pos)

    def mouseMoveEvent(self, event):
        if not event.buttons():
            cursor = _cursor_for(self._edges(event.position().toPoint()))
            self.setCursor(cursor) if cursor else self.unsetCursor()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        self.unsetCursor()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if FRAMELESS and event.button() == Qt.MouseButton.LeftButton:
            pos = event.position().toPoint()
            handle = self.win.windowHandle()
            edges = self._edges(pos)
            if edges and handle:
                handle.startSystemResize(edges)
                event.accept()
                return
            if pos.y() < self.drag_limit and handle:
                handle.startSystemMove()       # native move: keeps Windows snap
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):
        if FRAMELESS and event.button() == Qt.MouseButton.LeftButton and event.position().y() < self.drag_limit:
            if self.controls:
                self.controls.toggle_max()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.controls:
            self.controls.move(self.width() - self.controls.width() - 10, 10)
            self.controls.raise_()

    def paintEvent(self, event):
        paint_gradient(self)
        if FRAMELESS and not self.win.isMaximized():
            painter = QPainter(self)
            painter.setPen(QPen(QColor(*P["edge"]), 1))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(self.rect().adjusted(0, 0, -1, -1))
            painter.end()


class GradientDialog(QDialog):
    """Themed dialog: its own title strip + close button, drags from the strip."""
    BAR = 58

    def __init__(self, parent=None, title=""):
        super().__init__(parent)
        self._bar_fitted = False
        self._centred = False
        self._title = self._close = None
        self.setWindowTitle(title)
        if FRAMELESS:
            self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
            self._title = QLabel(title, self)
            self._title.setObjectName("h2")
            self._title.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            self._title.adjustSize()
            family = _icon_font()
            self._close = QPushButton("" if family else "✕", self)
            self._close.setObjectName("winclose")
            self._close.setToolTip("Close")
            self._close.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self._close.setFont(QFont(family, 10) if family else QFont(self.font().family(), 12))
            self._close.clicked.connect(self.reject)

    def _place_chrome(self):
        if self._title:
            self._title.adjustSize()
            self._title.move(26, (self.BAR - self._title.height()) // 2 + 2)
            self._close.adjustSize()
            self._close.move(self.width() - self._close.width() - 10, 10)
            self._close.raise_()

    def _fit_bar(self):
        layout = self.layout()
        if FRAMELESS and layout and not self._bar_fitted:
            margins = layout.contentsMargins()
            layout.setContentsMargins(margins.left(), self.BAR, margins.right(), margins.bottom())
            self._bar_fitted = True

    def showEvent(self, event):
        self._fit_bar()
        super().showEvent(event)
        if FRAMELESS:
            self._place_chrome()
            set_round_corners(self)
        if not self._centred:
            self._centred = True
            self.centre_on_screen()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._place_chrome()

    def centre_on_screen(self):
        layout = self.layout()
        if layout:
            layout.activate()
        self.resize(self.size().expandedTo(self.sizeHint()))
        anchor = self.parentWidget() or self
        screen = (anchor.screen() or QGuiApplication.primaryScreen()).availableGeometry()
        frame = self.frameGeometry()
        frame.moveCenter(screen.center())
        self.move(max(screen.left(), frame.left()), max(screen.top(), frame.top()))

    def paintEvent(self, event):
        paint_gradient(self)
        if FRAMELESS:
            painter = QPainter(self)
            painter.setPen(QPen(QColor(*P["edge"]), 1))
            painter.drawRect(self.rect().adjusted(0, 0, -1, -1))
            painter.setPen(QPen(QColor(*P["divider"]), 1))
            painter.drawLine(18, self.BAR - 6, self.width() - 18, self.BAR - 6)
            painter.end()

    def mousePressEvent(self, event):
        if FRAMELESS and event.button() == Qt.MouseButton.LeftButton and self.windowHandle():
            if event.position().y() < self.BAR:
                self.windowHandle().startSystemMove()
                event.accept()
                return
        super().mousePressEvent(event)


class MessageDialog(GradientDialog):
    """Themed message: icon, text, buttons. .choice is the index pressed."""

    def __init__(self, parent, title, text, buttons=("OK",), primary=0, danger=None, kind="info"):
        super().__init__(parent, title)
        self.choice = -1
        outer = QVBoxLayout(self)
        outer.setContentsMargins(28, 24, 28, 22)
        outer.setSpacing(18)
        top = QHBoxLayout()
        top.setSpacing(18)
        color = {"warn": P["warning"], "question": P["accent"], "error": P["danger"]}.get(kind, P["accent"])
        glyph = {"warn": "!", "question": "?", "error": "✖"}.get(kind, "i")
        icon = QLabel(glyph)
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon.setFixedSize(44, 44)
        tint = QColor(color)
        icon.setStyleSheet(f"border-radius: 22px; background: rgba({tint.red()},{tint.green()},{tint.blue()},50); "
                           f"color: {color}; border: 2px solid {color}; font-size: 16pt; font-weight: 800;")
        message = QLabel(text)
        message.setWordWrap(True)
        message.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        message.setMinimumWidth(440)
        top.addWidget(icon, 0, Qt.AlignmentFlag.AlignTop)
        top.addWidget(message, 1)
        outer.addLayout(top)
        row = QHBoxLayout()
        row.addStretch(1)
        for index, text_ in enumerate(buttons):
            widget = button(text_, "danger" if index == danger else "primary" if index == primary else "")
            widget.setMinimumWidth(110)
            widget.clicked.connect(lambda _=False, i=index: self._pick(i))
            if index == primary:
                widget.setDefault(True)
                widget.setFocus()
            row.addWidget(widget)
        outer.addLayout(row)

    def _pick(self, index):
        self.choice = index
        self.accept()


class FlowLayout(QLayout):
    """Lays its items out left to right and wraps onto the next row when they don't fit (I.O.T's toolbar layout,
    here with rows starting on the left like desktop icons)."""

    def __init__(self, parent=None, h_spacing=14, v_spacing=14):
        super().__init__(parent)
        self._items = []
        self._h, self._v = h_spacing, v_spacing

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, index):
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index):
        return self._items.pop(index) if 0 <= index < len(self._items) else None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._do_layout(QRect(0, 0, width, 0), True)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._do_layout(rect, False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        margins = self.contentsMargins()
        return size + QSize(margins.left() + margins.right(), margins.top() + margins.bottom())

    def _do_layout(self, rect, test_only):
        margins = self.contentsMargins()
        area = rect.adjusted(margins.left(), margins.top(), -margins.right(), -margins.bottom())
        x, y, line_height = area.x(), area.y(), 0
        for item in self._items:
            hint = item.sizeHint()
            if x + hint.width() > area.right() + 1 and x > area.x():
                x = area.x()
                y += line_height + self._v
                line_height = 0
            if not test_only:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x += hint.width() + self._h
            line_height = max(line_height, hint.height())
        return y + line_height - rect.y() + margins.bottom()


# ==================================================================== icons

_icon_provider = None


def _screen_ratio():
    screen = QGuiApplication.primaryScreen()
    return screen.devicePixelRatio() if screen else 1.0


def placeholder_pixmap(name, size):
    """A rounded square with the program's first letter, coloured from its name, for programs with no icon."""
    ratio = _screen_ratio()
    pixmap = QPixmap(int(size * ratio), int(size * ratio))
    pixmap.setDevicePixelRatio(ratio)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    hue = sum(ord(c) for c in name) * 37 % 360
    top, bottom = QColor.fromHsv(hue, 150, 235), QColor.fromHsv((hue + 25) % 360, 190, 170)
    gradient = QLinearGradient(QPointF(0, 0), QPointF(size, size))
    gradient.setColorAt(0, top)
    gradient.setColorAt(1, bottom)
    path = QPainterPath()
    path.addRoundedRect(QRectF(3, 3, size - 6, size - 6), size * 0.22, size * 0.22)
    painter.fillPath(path, gradient)
    font = QFont(QApplication.font().family(), 1)
    font.setPixelSize(int(size * 0.46))
    font.setBold(True)
    painter.setFont(font)
    painter.setPen(QColor("#ffffff"))
    painter.drawText(QRectF(0, 0, size, size), Qt.AlignmentFlag.AlignCenter, (name.strip()[:1] or "?").upper())
    painter.end()
    return pixmap


def _expand(path):
    return os.path.expandvars(os.path.expanduser((path or "").strip().strip('"')))


def program_pixmap(prog, size=ICON_PX):
    """The tile's icon: a chosen image > the file's own icon (as Explorer shows it) > a lettered placeholder."""
    global _icon_provider
    ratio = _screen_ratio()
    icon = None
    custom = _expand(prog.get("icon"))
    target = _expand(prog.get("path"))
    if _icon_provider is None:
        _icon_provider = QFileIconProvider()
    try:
        if custom and os.path.isfile(custom):
            if custom.lower().endswith((".exe", ".dll", ".lnk")):
                icon = _icon_provider.icon(QFileInfo(custom))
            else:
                icon = QIcon(custom)            # .ico files: Qt picks the best size inside
        elif target and not URL_RE.match(target) and os.path.exists(target):
            icon = _icon_provider.icon(QFileInfo(target))
    except Exception:
        icon = None
    if icon is not None and not icon.isNull():
        pixmap = icon.pixmap(QSize(size, size), ratio)
        if not pixmap.isNull() and pixmap.width() >= 8:
            if pixmap.width() / pixmap.devicePixelRatio() < size * 0.9:   # small icons: grow them smoothly
                pixmap = pixmap.scaled(int(size * ratio), int(size * ratio), Qt.AspectRatioMode.KeepAspectRatio,
                                       Qt.TransformationMode.SmoothTransformation)
                pixmap.setDevicePixelRatio(ratio)
            return pixmap
    return placeholder_pixmap(prog.get("name") or "?", size)


# ==================================================================== launching

def _python_for(ext):
    """pythonw.exe for .pyw (no console window), python.exe for .py, from the Python running the launcher."""
    interpreter = sys.executable
    if IS_WIN:
        folder = os.path.dirname(interpreter)
        wanted = "pythonw.exe" if ext == ".pyw" else "python.exe"
        if os.path.isfile(os.path.join(folder, wanted)):
            interpreter = os.path.join(folder, wanted)
    return interpreter


def launch_program(prog):
    """Starts a program. Returns (message, Popen or None); raises with a friendly message on failure."""
    target = (prog.get("path") or "").strip().strip('"')
    if not target:
        raise ValueError("it has no program link yet — right-click it and choose Edit.")
    if URL_RE.match(target):
        if not QDesktopServices.openUrl(QUrl(target)):
            raise OSError(f"nothing on this computer opens {target}")
        return f"Opened {target}", None

    path = _expand(target)
    if not os.path.exists(path):
        raise FileNotFoundError(f"the program link points to something that isn't there:\n{path}")
    try:
        args = [a.strip('"') for a in shlex.split(prog.get("args") or "", posix=not IS_WIN)]
    except ValueError as err:
        raise ValueError(f"the arguments couldn't be read ({err}) — check the quotes.")
    workdir = _expand(prog.get("workdir")) or (path if os.path.isdir(path) else os.path.dirname(path))
    if workdir and not os.path.isdir(workdir):
        raise FileNotFoundError(f"its Start in folder isn't there:\n{workdir}")
    ext = os.path.splitext(path)[1].lower()
    flags = 0

    runnable = (".exe", ".com", ".bat", ".cmd", ".py", ".pyw") if IS_WIN else (".py", ".pyw")
    if os.path.isdir(path) or ext not in runnable and not (not IS_WIN and os.access(path, os.X_OK)):
        # folders, shortcuts (.lnk), documents... opened the way Explorer would
        if args:
            raise ValueError("arguments only work with programs and scripts (.exe, .bat, .cmd, .py, .pyw), "
                             "not shortcuts or other files.")
        if IS_WIN:
            os.startfile(path)
        elif not QDesktopServices.openUrl(QUrl.fromLocalFile(path)):
            raise OSError("nothing on this computer opens that kind of file")
        return f"Opened {os.path.basename(path) or path}", None

    if ext in (".py", ".pyw"):
        command = [_python_for(ext), path] + args
        if IS_WIN and ext == ".py":
            flags = subprocess.CREATE_NEW_CONSOLE
    else:
        command = [path] + args
        if IS_WIN and ext in (".bat", ".cmd", ".com"):
            flags = subprocess.CREATE_NEW_CONSOLE
    process = subprocess.Popen(command, cwd=workdir or None, creationflags=flags, close_fds=True,
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return f"Started {os.path.basename(path)}", process


# ==================================================================== settings

def load_settings():
    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        if not isinstance(data, dict):
            data = {}
    except (OSError, ValueError):
        data = {}
    data.setdefault("theme", "dark")
    data.setdefault("groups", [])
    data.setdefault("current", 0)
    data["groups"] = [g for g in data["groups"] if isinstance(g, dict) and g.get("name")]
    for group in data["groups"]:
        group.setdefault("programs", [])
    return data


def save_settings(data):
    temp = SETTINGS_FILE + ".tmp"
    with open(temp, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2, ensure_ascii=False)
    os.replace(temp, SETTINGS_FILE)


# ==================================================================== widgets

class PlayButton(QPushButton):
    """The green box with a 'play' arrow that runs the program."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(46, 30)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setToolTip("Run")

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        colour = P["play_pressed"] if self.isDown() else P["play_hover"] if self.underMouse() else P["play"]
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(rect, 8, 8)
        painter.fillPath(path, QColor(colour))
        painter.setPen(QPen(QColor(255, 255, 255, 45), 1))
        painter.drawPath(path)
        cx, cy, s = rect.center().x() + 1.5, rect.center().y(), rect.height() * 0.24
        arrow = QPainterPath()
        arrow.moveTo(cx - s * 0.85, cy - s)
        arrow.lineTo(cx + s, cy)
        arrow.lineTo(cx - s * 0.85, cy + s)
        arrow.closeSubpath()
        painter.fillPath(arrow, QColor("#ffffff"))
        painter.end()


class ProgramTile(QFrame):
    """One program, like a desktop shortcut: icon, a line, its name, then the green play box and the version."""
    clicked = Signal(int)
    run_requested = Signal(int)
    menu_requested = Signal(int, QPoint)

    def __init__(self, index, prog):
        super().__init__()
        self.index = index
        self.setObjectName("tile")
        self.setFixedSize(TILE_W, TILE_H)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.selected = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 14, 12, 12)
        layout.setSpacing(7)

        self.icon = QLabel()
        self.icon.setFixedSize(ICON_PX, ICON_PX)
        self.icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.icon.setPixmap(program_pixmap(prog))
        layout.addWidget(self.icon, 0, Qt.AlignmentFlag.AlignHCenter)

        line = QFrame()
        line.setObjectName("tileline")
        line.setFixedHeight(1)
        layout.addWidget(line)

        self.name = label(prog.get("name") or "?", "tilename", wrap=True)
        self.name.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        self.name.setFixedHeight(self.name.fontMetrics().lineSpacing() * 2 + 2)   # up to two lines, like Explorer
        layout.addWidget(self.name)
        layout.addStretch(1)

        bottom = QHBoxLayout()
        bottom.setSpacing(8)
        bottom.addStretch(1)
        self.play = PlayButton()
        self.play.clicked.connect(lambda: self.run_requested.emit(self.index))
        bottom.addWidget(self.play)
        version = (prog.get("version") or "").strip()
        if version:
            if version[:1].isdigit():
                version = "v" + version
            self.version = label(version, "version")
            self.version.setMaximumWidth(TILE_W - 46 - 40)
            bottom.addWidget(self.version)
        bottom.addStretch(1)
        layout.addLayout(bottom)

        tip = prog.get("path") or "No program link yet"
        self.setToolTip(f"{prog.get('name')}\n{tip}")

    def set_selected(self, selected):
        self.selected = selected
        self._state("selected" if selected else "")

    def _state(self, state):
        set_prop(self, "state", state)
        set_prop(self.name, "state", state)

    def enterEvent(self, event):
        if not self.selected:
            self._state("hover")
        super().enterEvent(event)

    def leaveEvent(self, event):
        if not self.selected:
            self._state("")
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.index)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.run_requested.emit(self.index)
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def contextMenuEvent(self, event):
        self.menu_requested.emit(self.index, event.globalPos())
        event.accept()


class GroupRow(QFrame):
    """A group in the left panel: its name and how many programs it holds."""
    clicked = Signal(int)
    menu_requested = Signal(int, QPoint)

    def __init__(self, index, group, active):
        super().__init__()
        self.index = index
        self.setObjectName("grouprow")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setProperty("active", "true" if active else "false")
        row = QHBoxLayout(self)
        row.setContentsMargins(14, 9, 14, 9)
        name = label(group["name"], "groupname")
        name.setProperty("active", "true" if active else "false")
        name.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        row.addWidget(name, 1)
        row.addWidget(label(str(len(group["programs"])), "groupcount"))
        self.setToolTip(group["name"])

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.index)
            event.accept()
            return
        super().mousePressEvent(event)

    def contextMenuEvent(self, event):
        self.menu_requested.emit(self.index, event.globalPos())
        event.accept()


class ProgramsArea(QWidget):
    """The inside of the scrolling programs panel (the tiles flow left to right, then wrap)."""
    background_clicked = Signal()
    background_menu = Signal(QPoint)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.background_clicked.emit()
        super().mousePressEvent(event)

    def contextMenuEvent(self, event):
        self.background_menu.emit(event.globalPos())
        event.accept()


# ==================================================================== dialogs

class TextPrompt(GradientDialog):
    """One text field. ask() returns the text, or None if cancelled."""

    def __init__(self, parent, title, subtitle, field_label, value, confirm_text):
        super().__init__(parent, title)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(28, 18, 28, 22)
        outer.setSpacing(10)
        if subtitle:
            outer.addWidget(label(subtitle, "muted", wrap=True))
            outer.addSpacing(6)
        outer.addWidget(caps(field_label))
        self.field = QLineEdit(value)
        self.field.setMinimumWidth(440)
        outer.addWidget(self.field)
        outer.addSpacing(10)
        ok = button(confirm_text, "primary", callback=self.accept)
        ok.setDefault(True)
        outer.addLayout(_buttons_row(button("Cancel", callback=self.reject), ok))
        self.field.selectAll()
        self.field.setFocus()

    @classmethod
    def ask(cls, parent, title, subtitle, field_label, value, confirm_text):
        dialog = cls(parent, title, subtitle, field_label, value, confirm_text)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return None
        return dialog.field.text().strip() or None


class ProgramDialog(GradientDialog):
    """Add or edit a program: name, link, arguments, start folder, icon, version and description."""

    def __init__(self, parent, prog=None, editing=False):
        super().__init__(parent, "Edit Program" if editing else "Add Program")
        prog = prog or {}
        self.result_data = None
        outer = QVBoxLayout(self)
        outer.setContentsMargins(28, 24, 28, 22)
        outer.setSpacing(6)
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(4)
        self.fields = {}
        rows = (("name", "Name", "", None),
                ("path", "Program link", ".exe, .pyw, .py, .bat, a shortcut, a folder or a web address",
                 self._browse_program),
                ("args", "Arguments", "optional — passed to the program when it starts", None),
                ("workdir", "Start in", "optional — the program's own folder if empty", self._browse_folder),
                ("icon", "Icon", "optional — an image or .ico; the program's own icon if empty", self._browse_icon),
                ("version", "Version", "e.g. 1.4.2", None))
        r = 0
        for key, text, hint, browse in rows:
            grid.addWidget(caps(text), r, 0, 1, 2)
            field = QLineEdit(prog.get(key, ""))
            field.setPlaceholderText(hint)
            field.setMinimumWidth(520)
            self.fields[key] = field
            grid.addWidget(field, r + 1, 0)
            if browse:
                grid.addWidget(button("Browse…", "small", callback=browse), r + 1, 1)
            grid.setRowMinimumHeight(r + 2, 8)
            r += 3
        outer.addLayout(grid)
        outer.addWidget(caps("Description"))
        self.description = QPlainTextEdit(prog.get("description", ""))
        self.description.setPlaceholderText("Shown in the Messages panel when you click the program")
        self.description.setFixedHeight(130)
        outer.addWidget(self.description)
        outer.addSpacing(12)
        ok = button("Save" if editing else "Add", "primary", callback=self._save)
        ok.setDefault(True)
        outer.addLayout(_buttons_row(button("Cancel", callback=self.reject), ok))
        self.fields["name" if not prog.get("name") or editing else "version"].setFocus()

    def _set(self, key, value):
        self.fields[key].setText(value)

    def _browse_program(self):
        start = os.path.dirname(_expand(self.fields["path"].text())) or os.path.expanduser("~")
        path, _ = QFileDialog.getOpenFileName(self, "Choose the program", start,
                                              "Programs (*.exe *.pyw *.py *.bat *.cmd *.lnk);;All files (*)")
        if path:
            path = os.path.normpath(path)
            self._set("path", path)
            if not self.fields["name"].text().strip():
                self._set("name", os.path.splitext(os.path.basename(path))[0])

    def _browse_folder(self):
        path = QFileDialog.getExistingDirectory(self, "Start in folder", self.fields["workdir"].text()
                                                or os.path.dirname(_expand(self.fields["path"].text())))
        if path:
            self._set("workdir", os.path.normpath(path))

    def _browse_icon(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose an icon", os.path.dirname(_expand(
            self.fields["path"].text())), "Images and icons (*.png *.ico *.svg *.jpg *.jpeg *.bmp *.gif *.webp "
            "*.exe);;All files (*)")
        if path:
            self._set("icon", os.path.normpath(path))

    def _save(self):
        data = {key: field.text().strip() for key, field in self.fields.items()}
        data["description"] = self.description.toPlainText().strip()
        if not data["name"]:
            MessageDialog(self, "Name needed", "Please give the program a name — it's shown under its icon.",
                          kind="warn").exec()
            self.fields["name"].setFocus()
            return
        if not data["path"]:
            MessageDialog(self, "Program link needed", "Please choose the program (or type a web address) so the "
                          "green ▶ button knows what to run.", kind="warn").exec()
            self.fields["path"].setFocus()
            return
        self.result_data = data
        self.accept()

    @classmethod
    def ask(cls, parent, prog=None, editing=False):
        dialog = cls(parent, prog, editing)
        dialog.exec()
        return dialog.result_data


# ==================================================================== main window

class LauncherWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME}  —  {APP_SUBTITLE}")
        self.setMinimumSize(820, 560)
        if FRAMELESS:
            self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint |
                                Qt.WindowType.WindowMinMaxButtonsHint | Qt.WindowType.WindowSystemMenuHint)
        self.setAcceptDrops(True)
        self.data = load_settings()
        set_palette(self.data["theme"] if self.data["theme"] in PALETTES else "dark")
        self.selected = None          # index of the clicked program in the current group
        self.tiles = []
        self.log = []                 # (time, text, kind) — what has happened, newest last
        self.running = []             # (process, name, started) for programs started here
        self._build_ui()
        self.refresh_groups()
        self.refresh_programs()
        self.render_messages()
        on_theme_change(self._theme_changed)
        self._watch = QTimer(self, interval=1000)
        self._watch.timeout.connect(self._check_running)
        self._watch.start()
        for keys, action in ((("Return", "Enter"), self._run_selected), (("Delete",), self._remove_selected),
                             (("F2",), self._edit_selected), (("Ctrl+N",), self.add_program)):
            for key in keys:
                QShortcut(QKeySequence(key), self, activated=action)

    # ------------------------------------------------------------------ data

    @property
    def groups(self):
        return self.data["groups"]

    @property
    def group(self):
        if not self.groups:
            return None
        self.data["current"] = min(max(int(self.data.get("current", 0)), 0), len(self.groups) - 1)
        return self.groups[self.data["current"]]

    def save(self):
        try:
            save_settings(self.data)
        except OSError as err:
            self.add_log(f"Couldn't save your groups to {SETTINGS_FILE}: {err}", "error")
            log_crash("save failed", type(err), err, err.__traceback__)

    # ------------------------------------------------------------------ building the window

    def _build_ui(self):
        root = WindowRoot(self)
        self.root = root
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(24, 50 if FRAMELESS else 22, 24, 22)
        outer.setSpacing(16)

        head = QHBoxLayout()
        head.setSpacing(10)
        titles = QVBoxLayout()
        titles.setSpacing(0)
        titles.addWidget(label(APP_NAME, "title"))
        titles.addWidget(label(APP_SUBTITLE.upper(), "subtitle"))
        head.addLayout(titles)
        head.addStretch(1)
        self.theme_button = button("", "", "", self.toggle_theme)
        self.theme_button.setMinimumWidth(104)
        self.theme_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        head.addWidget(self.theme_button, 0, Qt.AlignmentFlag.AlignBottom)
        outer.addLayout(head)
        self._sync_theme_button()

        # left: groups  |  right: programs over messages
        self.split = QSplitter(Qt.Orientation.Horizontal)
        self.split.setHandleWidth(16)
        self.split.setChildrenCollapsible(False)
        outer.addWidget(self.split, 1)

        side = card()
        side.setMinimumWidth(200)
        side_layout = QVBoxLayout(side)
        side_layout.setContentsMargins(14, 18, 14, 14)
        side_layout.setSpacing(10)
        side_head = QHBoxLayout()
        side_head.setContentsMargins(6, 0, 0, 0)
        side_head.addWidget(caps("Groups"))
        side_head.addStretch(1)
        new_group = button("+  New", "small", "Make a new group (then add programs to it)", self.new_group)
        new_group.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        side_head.addWidget(new_group)
        side_layout.addLayout(side_head)
        group_scroll = QScrollArea()
        group_scroll.setWidgetResizable(True)
        group_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.group_box = QWidget()
        self.group_box.setObjectName("transparent")
        self.group_list = QVBoxLayout(self.group_box)
        self.group_list.setContentsMargins(0, 0, 0, 0)
        self.group_list.setSpacing(3)
        group_scroll.setWidget(self.group_box)
        side_layout.addWidget(group_scroll, 1)
        hint = label("Right-click a group to rename, move or delete it.", "faint", wrap=True)
        hint.setContentsMargins(6, 0, 6, 0)
        side_layout.addWidget(hint)
        self.split.addWidget(side)

        self.right = QSplitter(Qt.Orientation.Vertical)
        self.right.setHandleWidth(16)
        self.right.setChildrenCollapsible(False)
        self.split.addWidget(self.right)
        self.split.setStretchFactor(0, 0)
        self.split.setStretchFactor(1, 1)

        programs = card()
        programs.setMinimumHeight(240)
        prog_layout = QVBoxLayout(programs)
        prog_layout.setContentsMargins(22, 16, 12, 12)
        prog_layout.setSpacing(10)
        prog_head = QHBoxLayout()
        prog_head.setContentsMargins(0, 0, 10, 0)
        self.group_title = label("", "h2")
        self.group_title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        prog_head.addWidget(self.group_title, 1)
        self.add_button = button("+  Add Program", "primary", "Add a program to this group  (Ctrl+N, or drop files "
                                 "onto the window)", self.add_program)
        self.add_button.setObjectName("primary")
        self.add_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        prog_head.addWidget(self.add_button)
        prog_layout.addLayout(prog_head)
        self.prog_scroll = QScrollArea()
        self.prog_scroll.setWidgetResizable(True)
        self.prog_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.prog_area = ProgramsArea()
        self.prog_area.setObjectName("transparent")
        self.prog_area.background_clicked.connect(lambda: self.select(None))
        self.prog_area.background_menu.connect(self._background_menu)
        self.flow = FlowLayout(self.prog_area)
        self.flow.setContentsMargins(2, 4, 10, 8)
        self.prog_scroll.setWidget(self.prog_area)
        self.empty_label = label("", "empty", wrap=True)
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        prog_layout.addWidget(self.prog_scroll, 1)
        prog_layout.addWidget(self.empty_label, 1)
        self.right.addWidget(programs)

        messages = card()
        messages.setMinimumHeight(110)
        msg_layout = QVBoxLayout(messages)
        msg_layout.setContentsMargins(22, 12, 14, 10)
        msg_layout.setSpacing(4)
        msg_head = QHBoxLayout()
        msg_head.addWidget(caps("Messages"))
        msg_head.addStretch(1)
        clear = button("Clear log", "ghost", "Clear the list of what has happened", self.clear_log)
        clear.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        msg_head.addWidget(clear)
        msg_layout.addLayout(msg_head)
        self.messages = QTextBrowser()
        self.messages.setObjectName("messages")
        self.messages.setOpenLinks(False)
        self.messages.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        msg_layout.addWidget(self.messages, 1)
        self.right.addWidget(messages)
        self.right.setStretchFactor(0, 3)
        self.right.setStretchFactor(1, 1)

        if FRAMELESS:
            root.controls = WindowControls(self, root)
            root.drag_limit = 100

    def place_panels(self):
        """Group panel at its saved (or Claude Desktop-like) width; messages ≈ a quarter of the height."""
        total = self.split.width()
        side = int(self.data.get("sidebar_width") or SIDEBAR_WIDTH)
        self.split.setSizes([side, max(300, total - side)])
        height = self.right.height()
        share = float(self.data.get("messages_share") or 0.25)
        share = min(max(share, 0.12), 0.6)
        self.right.setSizes([int(height * (1 - share)), int(height * share)])

    # ------------------------------------------------------------------ groups

    def refresh_groups(self):
        while self.group_list.count():
            item = self.group_list.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        if not self.groups:
            empty = label("No groups yet.\nPress “+ New” to make one.", "faint", wrap=True)
            empty.setContentsMargins(8, 6, 8, 6)
            self.group_list.addWidget(empty)
        current = self.data["current"] if self.groups else -1
        for index, group in enumerate(self.groups):
            row = GroupRow(index, group, index == current)
            row.clicked.connect(self.choose_group)
            row.menu_requested.connect(self._group_menu)
            self.group_list.addWidget(row)
        self.group_list.addStretch(1)

    def choose_group(self, index):
        if index == self.data.get("current") and self.tiles:
            return
        self.data["current"] = index
        self.selected = None
        self.save()
        self.refresh_groups()
        self.refresh_programs()
        self.render_messages()

    def new_group(self):
        name = TextPrompt.ask(self, "New Group", "Groups hold your programs — for example “Image tools” or "
                              "“Games”.", "Group name", "", "Create")
        if not name:
            return
        if any(g["name"].lower() == name.lower() for g in self.groups):
            MessageDialog(self, "Name in use", f"There's already a group called “{name}”.", kind="warn").exec()
            return
        self.groups.append({"name": name, "programs": []})
        self.add_log(f"Made the group “{name}”.")
        self.choose_group(len(self.groups) - 1)

    def _group_menu(self, index, pos):
        menu = QMenu(self)
        menu.addAction("Rename…", lambda: self.rename_group(index))
        up = menu.addAction("Move Up", lambda: self.move_group(index, -1))
        up.setEnabled(index > 0)
        down = menu.addAction("Move Down", lambda: self.move_group(index, 1))
        down.setEnabled(index < len(self.groups) - 1)
        menu.addSeparator()
        menu.addAction("Delete Group…", lambda: self.delete_group(index))
        menu.exec(pos)

    def rename_group(self, index):
        group = self.groups[index]
        name = TextPrompt.ask(self, "Rename Group", "", "Group name", group["name"], "Rename")
        if name and name != group["name"]:
            self.add_log(f"Renamed the group “{group['name']}” to “{name}”.")
            group["name"] = name
            self.save()
            self.refresh_groups()
            self.refresh_programs()

    def move_group(self, index, step):
        other = index + step
        groups = self.groups
        groups[index], groups[other] = groups[other], groups[index]
        current = self.data["current"]
        self.data["current"] = other if current == index else index if current == other else current
        self.save()
        self.refresh_groups()

    def delete_group(self, index):
        group = self.groups[index]
        count = len(group["programs"])
        dialog = MessageDialog(self, "Delete Group",
                               f"Delete the group “{group['name']}”"
                               + (f" and its {count} program link{'s' if count != 1 else ''}?" if count else "?")
                               + "\n\nOnly the links in the launcher go — the programs themselves aren't touched.",
                               buttons=("Cancel", "Delete"), primary=0, danger=1, kind="warn")
        dialog.exec()
        if dialog.choice != 1:
            return
        del self.groups[index]
        if self.data["current"] > index or (self.data["current"] == index and index == len(self.groups)):
            self.data["current"] = max(0, self.data["current"] - 1)
        self.selected = None
        self.add_log(f"Deleted the group “{group['name']}”.")
        self.save()
        self.refresh_groups()
        self.refresh_programs()
        self.render_messages()

    # ------------------------------------------------------------------ programs

    def refresh_programs(self):
        while self.flow.count():
            item = self.flow.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.tiles = []
        group = self.group
        self.group_title.setText(group["name"] if group else "No group chosen")
        self.add_button.setEnabled(group is not None)
        if group is None or not group["programs"]:
            self.empty_label.setText("Make a group on the left to get started." if group is None else
                                     "No programs in this group yet.\nPress “+ Add Program”, or drop programs "
                                     "onto the window.")
            self.prog_scroll.hide()
            self.empty_label.show()
            return
        self.empty_label.hide()
        self.prog_scroll.show()
        for index, prog in enumerate(group["programs"]):
            tile = ProgramTile(index, prog)
            tile.clicked.connect(self.select)
            tile.run_requested.connect(self.run)
            tile.menu_requested.connect(self._tile_menu)
            self.flow.addWidget(tile)
            self.tiles.append(tile)
        if self.selected is not None and self.selected < len(self.tiles):
            self.tiles[self.selected].set_selected(True)
        else:
            self.selected = None
        self.prog_area.updateGeometry()

    def select(self, index):
        self.selected = index
        for i, tile in enumerate(self.tiles):
            tile.set_selected(i == index)
        self.render_messages()

    def add_program(self, preset=None):
        if self.group is None:
            if not self._offer_group():
                return
        data = ProgramDialog.ask(self, preset)
        if data:
            self.group["programs"].append(data)
            self.add_log(f"Added “{data['name']}” to “{self.group['name']}”.")
            self.save()
            self.refresh_groups()
            self.refresh_programs()
            self.select(len(self.group["programs"]) - 1)
            later(lambda: self.prog_scroll.ensureWidgetVisible(self.tiles[-1]) if self.tiles else None, 50)

    def _offer_group(self):
        dialog = MessageDialog(self, "Make a group first", "Programs live in groups. Make your first group now?",
                               buttons=("Cancel", "New Group…"), primary=1, kind="question")
        dialog.exec()
        if dialog.choice == 1:
            self.new_group()
        return self.group is not None

    def edit_program(self, index):
        prog = self.group["programs"][index]
        data = ProgramDialog.ask(self, prog, editing=True)
        if data:
            prog.update(data)
            self.save()
            self.refresh_programs()
            self.select(index)

    def remove_program(self, index):
        prog = self.group["programs"][index]
        dialog = MessageDialog(self, "Remove Program", f"Remove “{prog['name']}” from “{self.group['name']}”?\n\n"
                               "Only the link in the launcher goes — the program itself isn't touched.",
                               buttons=("Cancel", "Remove"), primary=0, danger=1, kind="warn")
        dialog.exec()
        if dialog.choice != 1:
            return
        del self.group["programs"][index]
        self.selected = None
        self.add_log(f"Removed “{prog['name']}” from “{self.group['name']}”.")
        self.save()
        self.refresh_groups()
        self.refresh_programs()
        self.render_messages()

    def move_program(self, index, step):
        programs = self.group["programs"]
        other = index + step
        programs[index], programs[other] = programs[other], programs[index]
        self.selected = other
        self.save()
        self.refresh_programs()
        self.render_messages()

    def move_to_group(self, index, group_index):
        prog = self.group["programs"].pop(index)
        self.groups[group_index]["programs"].append(prog)
        self.selected = None
        self.add_log(f"Moved “{prog['name']}” to “{self.groups[group_index]['name']}”.")
        self.save()
        self.refresh_groups()
        self.refresh_programs()
        self.render_messages()

    def open_location(self, index):
        prog = self.group["programs"][index]
        target = (prog.get("path") or "").strip().strip('"')
        if URL_RE.match(target):
            QDesktopServices.openUrl(QUrl(target))
            return
        path = _expand(target)
        if not os.path.exists(path):
            self.add_log(f"Couldn't show “{prog['name']}”: {path or 'no program link'} isn't there.", "error")
            return
        if IS_WIN:
            subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
        else:
            QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(path)))

    def _tile_menu(self, index, pos):
        self.select(index)
        count = len(self.group["programs"])
        menu = QMenu(self)
        menu.addAction("▶   Run", lambda: self.run(index))
        menu.addAction("Edit…", lambda: self.edit_program(index))
        menu.addAction("Open File Location", lambda: self.open_location(index))
        menu.addSeparator()
        left = menu.addAction("Move Left", lambda: self.move_program(index, -1))
        left.setEnabled(index > 0)
        right = menu.addAction("Move Right", lambda: self.move_program(index, 1))
        right.setEnabled(index < count - 1)
        others = [(i, g) for i, g in enumerate(self.groups) if i != self.data["current"]]
        if others:
            sub = menu.addMenu("Move to Group")
            for i, g in others:
                sub.addAction(g["name"], lambda i=i: self.move_to_group(index, i))
        menu.addSeparator()
        menu.addAction("Remove…", lambda: self.remove_program(index))
        menu.exec(pos)

    def _background_menu(self, pos):
        self.select(None)
        menu = QMenu(self)
        menu.addAction("Add Program…", self.add_program)
        menu.exec(pos)

    def _run_selected(self):
        if self.selected is not None and self.group:
            self.run(self.selected)

    def _remove_selected(self):
        if self.selected is not None and self.group:
            self.remove_program(self.selected)

    def _edit_selected(self):
        if self.selected is not None and self.group:
            self.edit_program(self.selected)

    # ------------------------------------------------------------------ running

    def run(self, index):
        prog = self.group["programs"][index]
        name = prog.get("name") or "?"
        try:
            message, process = launch_program(prog)
        except Exception as err:
            text = str(err) or err.__class__.__name__
            self.add_log(f"Couldn't start “{name}”: {text}", "error")
            return
        if process is not None:
            self.running.append((process, name, time.monotonic()))
        self.add_log(f"{message}  ({name})", "ok")

    def _check_running(self):
        still = []
        for process, name, started in self.running:
            code = process.poll()
            if code is None:
                still.append((process, name, started))
            elif time.monotonic() - started < QUICK_EXIT_SECONDS:
                # quick exits are only worth a line when they failed (some programs hand over to another and close)
                if code != 0:
                    self.add_log(f"“{name}” closed straight away with error code {code} — it may have crashed on "
                                 "start-up (check its own log, or run it from a console to see why).", "error")
            else:
                self.add_log(f"“{name}” closed" + (f" (code {code})." if code else "."), "info")
        self.running = still

    # ------------------------------------------------------------------ messages

    def add_log(self, text, kind="info"):
        self.log.append((datetime.now().strftime("%H:%M:%S"), text, kind))
        del self.log[:-LOG_LIMIT]
        self.render_messages()

    def clear_log(self):
        self.log = []
        self.render_messages()

    def render_messages(self):
        """The clicked program's description first, then what has happened (newest first)."""
        if not hasattr(self, "messages"):
            return
        esc = html.escape
        colours = {"ok": P["success"], "error": P["danger"], "warn": P["warning"], "info": P["text"]}
        parts = []
        prog = None
        if self.selected is not None and self.group and self.selected < len(self.group["programs"]):
            prog = self.group["programs"][self.selected]
        if prog:
            version = (prog.get("version") or "").strip()
            if version[:1].isdigit():
                version = "v" + version
            parts.append(f"<div style='font-size:13pt;font-weight:800;'>{esc(prog.get('name') or '?')}"
                         + (f"&nbsp;&nbsp;<span style='color:{P['muted']};font-size:10pt;font-weight:600;'>"
                            f"{esc(version)}</span>" if version else "") + "</div>")
            parts.append(f"<div style='color:{P['faint']};font-size:9pt;'>{esc(prog.get('path') or '')}</div>")
            description = (prog.get("description") or "").strip()
            if description:
                parts.append("<div style='margin-top:8px;'>" + esc(description).replace("\n", "<br>") + "</div>")
            else:
                parts.append(f"<div style='margin-top:8px;color:{P['muted']};'>No description yet — right-click the "
                             "program and choose Edit to add one.</div>")
        elif not self.groups:
            parts.append(f"<div style='color:{P['muted']};'>Welcome! Make a group on the left, add your programs to "
                         "it, then press a green ▶ to run one. Click a program to see its description here.</div>")
        else:
            parts.append(f"<div style='color:{P['muted']};'>Click a program to see its description here. "
                         "Double-click or press ▶ to run it; right-click for more.</div>")
        if self.log:
            parts.append(f"<div style='margin-top:12px;color:{P['field']};font-size:8pt;font-weight:700;"
                         "letter-spacing:1px;'>RECENT</div>")
            for stamp, text, kind in reversed(self.log):
                parts.append(f"<div><span style='color:{P['faint']};'>{stamp}</span>&nbsp;&nbsp;"
                             f"<span style='color:{colours.get(kind, P['text'])};'>"
                             f"{esc(text).replace(chr(10), '<br>')}</span></div>")
        self.messages.setHtml("".join(parts))

    # ------------------------------------------------------------------ drag and drop

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls() and any(u.isLocalFile() for u in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self, event):
        paths = [os.path.normpath(u.toLocalFile()) for u in event.mimeData().urls() if u.isLocalFile()]
        event.acceptProposedAction()
        if not paths:
            return
        later(lambda: self._add_dropped(paths))

    def _add_dropped(self, paths):
        if self.group is None and not self._offer_group():
            return
        if len(paths) == 1:
            path = paths[0]
            self.add_program({"name": os.path.splitext(os.path.basename(path))[0] or path, "path": path})
            return
        for path in paths:
            self.group["programs"].append({"name": os.path.splitext(os.path.basename(path))[0] or path,
                                           "path": path})
        self.add_log(f"Added {len(paths)} programs to “{self.group['name']}” (right-click one › Edit to add its "
                     "version and description).")
        self.save()
        self.refresh_groups()
        self.refresh_programs()

    # ------------------------------------------------------------------ theme / window

    def toggle_theme(self):
        self.data["theme"] = "light" if self.data["theme"] == "dark" else "dark"
        set_palette(self.data["theme"])
        self.save()

    def _sync_theme_button(self):
        dark = self.data["theme"] == "dark"
        self.theme_button.setText("☀   Light" if dark else "☾   Dark")
        self.theme_button.setToolTip("Switch to the light theme" if dark else "Switch to the dark theme")

    def _theme_changed(self):
        self._sync_theme_button()
        self.render_messages()
        self.root.update()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange and self.root.controls:
            self.root.controls.sync()
            self.root.update()

    def showEvent(self, event):
        super().showEvent(event)
        if FRAMELESS:
            set_round_corners(self)
        if not getattr(self, "_placed", False):
            self._placed = True
            later(self.place_panels)

    def restore_geometry(self):
        geometry = self.data.get("window")
        screen = QGuiApplication.primaryScreen().availableGeometry()
        if isinstance(geometry, list) and len(geometry) == 4:
            rect = QRect(*[int(v) for v in geometry])
            if any(s.availableGeometry().intersects(rect) for s in QGuiApplication.screens()):
                self.setGeometry(rect)
                return
        width, height = min(1320, screen.width() - 80), min(860, screen.height() - 80)
        self.setGeometry(QRect(screen.center().x() - width // 2, screen.center().y() - height // 2, width, height))

    def closeEvent(self, event):
        normal = self.normalGeometry() if self.isMaximized() else self.geometry()
        self.data["window"] = [normal.x(), normal.y(), normal.width(), normal.height()]
        self.data["maximised"] = self.isMaximized()
        sizes = self.split.sizes()
        if sizes and sizes[0] > 0:
            self.data["sidebar_width"] = sizes[0]
        heights = self.right.sizes()
        if sum(heights) > 0:
            self.data["messages_share"] = round(heights[1] / sum(heights), 3)
        self.save()
        super().closeEvent(event)


# ==================================================================== start-up

def install_crash_logging():
    """Errors go to launcher_crash.log (with the system details) and are shown in a dialog instead of vanishing."""
    import faulthandler
    try:
        faulthandler.enable(open(CRASH_LOG_FILE, "a", encoding="utf-8"))   # hard crashes (inside Qt) too
    except Exception:
        pass

    def hook(exc_type, exc, tb):
        if issubclass(exc_type, KeyboardInterrupt):
            return
        log_crash("error", exc_type, exc, tb)
        try:
            if QApplication.instance():
                text = "".join(traceback.format_exception(exc_type, exc, tb))
                dialog = MessageDialog(None, f"{APP_NAME} error",
                                       f"Something went wrong. Details were saved to:\n{CRASH_LOG_FILE}\n\n"
                                       + text.strip().splitlines()[-1],
                                       buttons=("Copy details", "OK"), primary=1, kind="error")
                dialog.exec()
                if dialog.choice == 0:
                    QApplication.clipboard().setText(text)
        except Exception:
            pass

    sys.excepthook = hook
    threading.excepthook = lambda args: log_crash("error (thread)", args.exc_type, args.exc_value, args.exc_traceback)
    return hook


def create_app():
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setStyle("Fusion")
    font = QFont("Segoe UI", 10) if IS_WIN else QFont(app.font().family(), 10)
    font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
    app.setFont(font)
    app.setStyleSheet(build_qss())
    return app


def finish_qt():
    """Destroys every remaining window before the process ends (Python's own shutdown with Qt windows still
    alive can crash during unload, as I.O.T found)."""
    for widget in QApplication.topLevelWidgets():
        widget.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    QApplication.processEvents()


def main():
    hook = install_crash_logging()
    try:
        app = create_app()
        window = LauncherWindow()
        window.restore_geometry()
        if window.data.get("maximised"):
            window.showMaximized()
        else:
            window.show()
        code = app.exec()
        del window
        finish_qt()
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(code)
    except SystemExit:
        raise
    except BaseException:
        hook(*sys.exc_info())
        sys.exit(1)


if __name__ == "__main__":
    main()
