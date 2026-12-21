"""Frameless, rounded dialogs that share the application's glass chrome.

Native Windows dialogs add their own caption bar (and therefore a second close
button).  Every in-app dialog inherits this small base instead: the outer
QDialog is transparent, a ``WindowRoot`` paints the soft shadow and a
``WindowSurface`` is the rounded content canvas.  Subclasses build their layout
inside ``self.surface`` and provide their own close action.

Dragging and resizing are delegated to Windows through WM_NCHITTEST, exactly
like the main window.  A short header band behaves as a caption; interactive
controls in that band keep receiving clicks normally.
"""
from __future__ import annotations

import sys
from ctypes import wintypes

from PySide6.QtCore import QEvent, QPoint, QRect, Qt
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import (
    QAbstractButton, QAbstractSpinBox, QApplication, QComboBox, QDialog,
    QLabel, QLineEdit, QPlainTextEdit, QTextEdit, QVBoxLayout, QWidget,
)

from .theme import palette
from .window_chrome import SHADOW_MARGIN, WindowRoot, WindowSurface

DIALOG_RADIUS = 22
DIALOG_DRAG_BAND = 58

# Win32 non-client hit-test results.
HTTRANSPARENT = -1
HTCLIENT = 1
HTCAPTION = 2
HTLEFT = 10
HTRIGHT = 11
HTTOP = 12
HTTOPLEFT = 13
HTTOPRIGHT = 14
HTBOTTOM = 15
HTBOTTOMLEFT = 16
HTBOTTOMRIGHT = 17


def _dialog_colors() -> dict:
    app = QApplication.instance()
    return palette(app.property("sibaTheme") or "light")


class FramelessDialog(QDialog):
    """A QDialog without the operating-system title bar."""

    FRAME_MARGIN = SHADOW_MARGIN
    FRAME_RADIUS = DIALOG_RADIUS

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("FramelessDialog")
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setAutoFillBackground(False)
        # Beat the application-wide QDialog background rule; the visible paint
        # is produced by the rounded WindowSurface below.
        self.setStyleSheet("QDialog#FramelessDialog { background: transparent; border: none; }")
        self.c = _dialog_colors()

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.frame_root = WindowRoot(self)
        self.frame_root.setObjectName("DialogRoot")
        self.frame_root.set_chrome_palette(self.c)
        self.frame_root.set_frame_state(self.FRAME_MARGIN, self.FRAME_RADIUS, False)
        outer.addWidget(self.frame_root)
        inner = QVBoxLayout(self.frame_root)
        # WindowRoot paints its layered shadow in the same inset band that the
        # main window reserves around WindowSurface.  The canvas therefore sits
        # FRAME_MARGIN inside the root on every side (content size + 2*margin).
        inner.setContentsMargins(self.FRAME_MARGIN, self.FRAME_MARGIN, self.FRAME_MARGIN, self.FRAME_MARGIN)
        inner.setSpacing(0)
        self.surface = WindowSurface(self.frame_root, self.c, self.FRAME_RADIUS)
        self.surface.setObjectName("DialogSurface")
        inner.addWidget(self.surface)
        self._dialog_drag_blocked = False

    # Keep the public resize()/setMinimumSize() API in content dimensions so
    # each dialog keeps the layout it was designed for; the transparent shadow
    # margin is added around that canvas.
    def resize(self, *args):
        if len(args) == 1 and hasattr(args[0], "width"):
            w, h = args[0].width(), args[0].height()
        elif len(args) == 2:
            w, h = args
        else:
            return super().resize(*args)
        m = self.FRAME_MARGIN
        return super().resize(int(w) + 2 * m, int(h) + 2 * m)

    def setMinimumSize(self, *args):
        if len(args) == 1 and hasattr(args[0], "width"):
            w, h = args[0].width(), args[0].height()
        elif len(args) == 2:
            w, h = args
        else:
            return super().setMinimumSize(*args)
        m = self.FRAME_MARGIN
        return super().setMinimumSize(int(w) + 2 * m, int(h) + 2 * m)

    # ------------------------------------------------------------------ native chrome
    @staticmethod
    def _blocks_caption(widget: QWidget | None) -> bool:
        """True when the point is over a control that needs normal mouse input."""
        node = widget
        while node is not None:
            if isinstance(node, (QAbstractButton, QLineEdit, QAbstractSpinBox, QComboBox,
                                 QPlainTextEdit, QTextEdit)):
                return True
            if isinstance(node, QLabel):
                flags = node.textInteractionFlags()
                if flags & (Qt.TextSelectableByMouse | Qt.LinksAccessibleByMouse):
                    return True
            node = node.parentWidget()
        return False

    def _native_hit_test(self, local: QPoint) -> int:
        surface = getattr(self, "surface", None)
        if surface is None:
            return HTCLIENT
        origin = surface.mapTo(self, QPoint(0, 0))
        sr = QRect(origin, surface.size())
        if not sr.contains(local):
            return HTTRANSPARENT
        x, y = local.x() - origin.x(), local.y() - origin.y()
        w, h = sr.width(), sr.height()
        edge, corner = 7, 17
        if x <= edge and y <= corner:
            return HTTOPLEFT
        if x >= w - edge - 1 and y <= corner:
            return HTTOPRIGHT
        if x <= corner and y >= h - edge - 1:
            return HTBOTTOMLEFT
        if x >= w - corner - 1 and y >= h - edge - 1:
            return HTBOTTOMRIGHT
        if x <= edge:
            return HTLEFT
        if x >= w - edge - 1:
            return HTRIGHT
        if y <= edge:
            return HTTOP
        if y >= h - edge - 1:
            return HTBOTTOM
        if 0 <= y < DIALOG_DRAG_BAND and not self._dialog_drag_blocked:
            child = surface.childAt(x, y)
            if not self._blocks_caption(child):
                return HTCAPTION
        return HTCLIENT

    def nativeEvent(self, eventType, message):
        if sys.platform == "win32" and message is not None:
            try:
                msg = wintypes.MSG.from_address(int(message))
                if msg.message == 0x0084:  # WM_NCHITTEST
                    local = self.mapFromGlobal(QCursor.pos())
                    return True, int(self._native_hit_test(local))
            except Exception:
                pass
        return super().nativeEvent(eventType, message)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.EnabledChange and hasattr(self, "surface"):
            self._dialog_drag_blocked = not self.isEnabled()
