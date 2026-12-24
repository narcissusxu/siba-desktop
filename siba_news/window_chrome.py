"""Borderless, integrated window chrome and the ambient particle layer.

The actual Win32 hit-testing lives in ``MainWindow.nativeEvent``.  This module
only paints the rounded surface, shadow, title bar and slow background motes.
"""
from __future__ import annotations

import math
import random
import time

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import (
    QColor, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient,
)
from PySide6.QtWidgets import (
    QApplication, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget,
)

from . import icons
from .glass import paint_ambient
from .theme import palette

SHADOW_MARGIN = 14
WINDOW_RADIUS = 24
TITLEBAR_HEIGHT = 52
SIDEBAR_WIDTH = 232


def _rgba(color: str | QColor, alpha: int) -> QColor:
    value = QColor(color)
    value.setAlpha(max(0, min(255, int(alpha))))
    return value


def _top_rounded_path(rect: QRectF, radius: float) -> QPainterPath:
    """Rounded top corners, square bottom edge — used by the integrated header."""
    r = max(0.0, min(float(radius), rect.width() / 2.0, rect.height()))
    path = QPainterPath()
    if r <= 0.01:
        path.addRect(rect)
        return path
    path.moveTo(rect.left(), rect.bottom())
    path.lineTo(rect.left(), rect.top() + r)
    path.quadTo(rect.left(), rect.top(), rect.left() + r, rect.top())
    path.lineTo(rect.right() - r, rect.top())
    path.quadTo(rect.right(), rect.top(), rect.right(), rect.top() + r)
    path.lineTo(rect.right(), rect.bottom())
    path.closeSubpath()
    return path


class WindowRoot(QWidget):
    """Transparent outer layer that carries the soft, painted window shadow."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("AppRoot")
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setAutoFillBackground(False)
        self.margin = SHADOW_MARGIN
        self.radius = WINDOW_RADIUS
        self.colors = palette("light")
        self.maximized = False

    def set_chrome_palette(self, colors: dict):
        self.colors = dict(colors)
        self.update()

    def set_frame_state(self, margin: int, radius: float, maximized: bool):
        self.margin = int(margin)
        self.radius = float(radius)
        self.maximized = bool(maximized)
        self.update()

    def paintEvent(self, event):
        if self.margin <= 0 or self.maximized:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setPen(Qt.NoPen)
        c = self.colors
        surface = QRectF(self.rect()).adjusted(self.margin, self.margin, -self.margin, -self.margin)
        if surface.width() < 10 or surface.height() < 10:
            return
        shadow = QColor(c.get("shadow", "#1D1119"))
        dark = c.get("name") == "dark"
        # Layered rounded fills approximate a soft Gaussian shadow.  They sit
        # under the opaque surface, so the halo is only visible outside its rim.
        layers = (
            (12.0, 7.0, 24 if dark else 5),
            (9.0, 6.0, 30 if dark else 7),
            (6.0, 5.0, 38 if dark else 10),
            (3.0, 3.0, 50 if dark else 15),
        )
        for grow, dy, alpha in layers:
            p.setBrush(_rgba(shadow, alpha))
            p.drawRoundedRect(
                surface.adjusted(-grow, -grow + dy, grow, grow + dy),
                self.radius + grow * 0.58, self.radius + grow * 0.58,
            )
        p.end()


class WindowSurface(QWidget):
    """Opaque rounded canvas; all application layers are its children."""

    def __init__(self, parent=None, colors: dict | None = None, radius: float = WINDOW_RADIUS):
        super().__init__(parent)
        self.setObjectName("WindowSurface")
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setAutoFillBackground(False)
        self.colors = dict(colors or palette("light"))
        self.radius = float(radius)

    def set_chrome_palette(self, colors: dict):
        self.colors = dict(colors)
        self.update()

    def set_radius(self, radius: float):
        self.radius = float(radius)
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        c = self.colors
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        if rect.width() < 2 or rect.height() < 2:
            return
        radius = max(0.0, min(self.radius, rect.width() / 2.0, rect.height() / 2.0))
        path = QPainterPath()
        path.addRoundedRect(rect, radius, radius)
        base = QColor(c["bg"])
        top = QColor(c["bg"]).lighter(103 if c.get("name") == "light" else 107)
        wash = QLinearGradient(rect.topLeft(), rect.bottomLeft())
        wash.setColorAt(0.0, top)
        wash.setColorAt(0.24, base)
        wash.setColorAt(1.0, base)
        p.setPen(Qt.NoPen)
        p.setBrush(wash)
        p.drawPath(path)
        # Soft aurora colour behind the translucent glass material.  Kept very
        # low-contrast so copy stays calm and legible in both themes.
        p.save()
        p.setClipPath(path)
        paint_ambient(p, rect, c)
        p.restore()
        if radius > 0.01:
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(_rgba(c.get("border", "#EDE2E7"), 210 if c.get("name") == "dark" else 170), 1.0))
            p.drawRoundedRect(rect, radius, radius)
        p.end()


class WindowControl(QPushButton):
    """Quiet caption button with a hue-aware hover treatment."""

    def __init__(self, name: str, icon_name: str, hover_icon: str | None = None, danger: bool = False, parent=None):
        super().__init__(parent)
        self.setObjectName(name)
        self.setFixedSize(42, 32)
        self.setIconSize(QSize(16, 16))
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self._normal_icon = icon_name
        self._hover_icon = hover_icon or icon_name
        self._danger = bool(danger)
        self._hovered = False
        self._pressed = False
        self._colors = palette("light")

    def set_visual(self, colors: dict, icon_name: str | None = None, hover_icon: str | None = None):
        self._colors = dict(colors)
        if icon_name is not None:
            self._normal_icon = icon_name
        if hover_icon is not None:
            self._hover_icon = hover_icon
        c = self._colors
        hover_bg = "#D93B48" if self._danger else c["cardAlt"]
        press_bg = "#BE2D3A" if self._danger else c["border"]
        self.setStyleSheet(
            "QPushButton{background:transparent;border:none;border-radius:9px;padding:0;}"
            f"QPushButton:hover{{background:{hover_bg};}} QPushButton:pressed{{background:{press_bg};}}"
        )
        if self._danger and self._hovered:
            color = "#FFFFFF"
        else:
            color = c["text"] if self._hovered else c["muted"]
        self.setIcon(icons.icon(self._hover_icon if self._hovered else self._normal_icon, color, 16))

    def enterEvent(self, event):
        self._hovered = True
        self.set_visual(self._colors)
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        self.set_visual(self._colors)
        super().leaveEvent(event)


class WindowTitleBar(QWidget):
    """One continuous caption strip: brand flows from the sidebar into the page."""

    def __init__(self, shell, parent=None):
        super().__init__(parent)
        self.shell = shell
        self.setObjectName("TitleBar")
        self.setFixedHeight(TITLEBAR_HEIGHT)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAutoFillBackground(False)
        self.colors = dict(shell._colors())
        self.radius = float(WINDOW_RADIUS)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(20, 0, 10, 0)
        lay.setSpacing(0)

        self.brand = QWidget(self)
        self.brand.setObjectName("TitleBrand")
        self.brand.setAttribute(Qt.WA_TranslucentBackground, True)
        self.brand.setFixedWidth(SIDEBAR_WIDTH - 26)
        bl = QHBoxLayout(self.brand)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(9)
        self.mark = QLabel(self.brand)
        self.mark.setObjectName("TitleMark")
        self.mark.setFixedSize(28, 28)
        self.mark.setAlignment(Qt.AlignCenter)
        self.mark.setStyleSheet("background: rgba(255,255,255,0.10); border-radius: 8px;")
        bl.addWidget(self.mark)
        # Pin the main wordmark's optical center to the 28px mark (y=12..40):
        # its glyphs sit at y=18..34, centered on the mark's y=26 axis. The
        # small English caption hangs underneath as a secondary overline.
        names_wrap = QWidget(self.brand)
        names_wrap.setObjectName("TitleBrandCopy")
        names_wrap.setAttribute(Qt.WA_TranslucentBackground, True)
        names_wrap.setAutoFillBackground(False)
        names_wrap.setFixedHeight(TITLEBAR_HEIGHT)
        names = QVBoxLayout(names_wrap)
        names.setContentsMargins(0, 13, 0, 0)
        names.setSpacing(0)
        self.brand_title = QLabel("丝芭热点播报", names_wrap)
        self.brand_title.setObjectName("TitleBrandName")
        self.brand_sub = QLabel("SIBA NEWS DESK", names_wrap)
        self.brand_sub.setObjectName("TitleBrandSub")
        names.addWidget(self.brand_title)
        names.addWidget(self.brand_sub)
        bl.addWidget(names_wrap, 0, Qt.AlignTop)
        bl.addStretch(1)
        lay.addWidget(self.brand)
        lay.addStretch(1)

        self.min_btn = WindowControl("WinMinButton", "minus", parent=self)
        self.max_btn = WindowControl("WinMaxButton", "win_max", parent=self)
        self.close_btn = WindowControl("WinCloseButton", "x", "x", danger=True, parent=self)
        self.min_btn.setToolTip("最小化")
        self.max_btn.setToolTip("最大化")
        self.close_btn.setToolTip("关闭")
        self.min_btn.setAccessibleName("最小化")
        self.max_btn.setAccessibleName("最大化")
        self.close_btn.setAccessibleName("关闭")
        self.min_btn.clicked.connect(shell.showMinimized)
        self.max_btn.clicked.connect(shell._toggle_maximize)
        self.close_btn.clicked.connect(shell.close)
        lay.addWidget(self.min_btn)
        lay.addWidget(self.max_btn)
        lay.addWidget(self.close_btn)
        self.set_palette(self.colors, self.radius)

    @property
    def controls(self) -> tuple[QPushButton, QPushButton, QPushButton]:
        return self.min_btn, self.max_btn, self.close_btn

    def set_palette(self, colors: dict, radius: float | None = None):
        self.colors = dict(colors)
        if radius is not None:
            self.radius = float(radius)
        c = self.colors
        accent = "#FF9DBD" if c.get("name") == "dark" else "#FF9DBD"
        self.mark.setPixmap(icons.pixmap("logo", accent, 19))
        is_max = bool(getattr(self.shell, "_chrome_maximized", False))
        self.max_btn.set_visual(c, "win_restore" if is_max else "win_max")
        self.max_btn.setToolTip("还原" if is_max else "最大化")
        self.max_btn.setAccessibleName("还原" if is_max else "最大化")
        self.min_btn.set_visual(c)
        self.close_btn.set_visual(c)
        self.update()

    def paintEvent(self, event):
        c = self.colors
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        rect = QRectF(self.rect())
        path = _top_rounded_path(rect, self.radius)
        p.setClipPath(path)
        p.fillRect(rect, QColor(c["bg"]))
        # The sidebar hue is carried up into the caption, then dissolves into
        # the page canvas instead of ending at a hard vertical seam.
        soft = QColor(c["sidebar"])
        g = QLinearGradient(0.0, 0.0, rect.width(), 0.0)
        pivot = SIDEBAR_WIDTH / max(1.0, rect.width())
        g.setColorAt(0.0, soft)
        g.setColorAt(max(0.001, min(0.99, pivot)), soft)
        g.setColorAt(max(0.002, min(0.998, pivot + 0.075)), QColor(c["bg"]))
        g.setColorAt(1.0, QColor(c["bg"]))
        p.fillRect(rect, g)
        # A very soft berry bloom near the caption keeps it alive without a rule.
        bloom = QRadialGradient(QPointF(rect.width() * 0.56, 0.0), max(260.0, rect.width() * 0.32))
        bloom.setColorAt(0.0, _rgba(c["accent"], 18 if c.get("name") == "dark" else 10))
        bloom.setColorAt(1.0, _rgba(c["accent"], 0))
        p.fillRect(rect, bloom)
        p.end()


class ParticleField(QWidget):
    """Slow, low-contrast motes behind content. Pausable and pointer-transparent."""

    def __init__(self, parent=None, colors: dict | None = None, *, enabled: bool = True,
                 left_reserved: int = SIDEBAR_WIDTH, top_reserved: int = TITLEBAR_HEIGHT):
        super().__init__(parent)
        self.setObjectName("ParticleField")
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFocusPolicy(Qt.NoFocus)
        self.colors = dict(colors or palette("light"))
        self._left = int(left_reserved)
        self._top = int(top_reserved)
        self._enabled = bool(enabled)
        self._time = 0.0
        self._last = time.perf_counter()
        rng = random.Random(20261221)
        tones = ("accent", "violet", "gold", "teal", "accent", "violet")
        # Still an airy field (not a starfield): 58 soft motes, a refinement
        # after the earlier 38 -> 46 pass.  Drift and sway are about a fifth
        # quicker so the added depth feels gently alive instead of hurried.
        count = 58
        self._particles = []
        for i in range(count):
            self._particles.append({
                "nx": rng.random(),
                "ny": rng.random(),
                "rise": rng.uniform(0.0054, 0.0150),
                "sway": rng.uniform(7.0, 23.0),
                "sway_speed": rng.uniform(0.216, 0.624),
                "phase": rng.uniform(0.0, math.tau),
                "twinkle_speed": rng.uniform(0.41, 1.13),
                "radius": rng.uniform(1.25, 3.25),
                "strength": rng.uniform(0.45, 1.0),
                "tone": tones[i % len(tones)],
            })
        # Stable ordering by depth gives larger motes slightly more presence.
        self._particles.sort(key=lambda q: q["radius"])
        self._timer = QTimer(self)
        self._timer.setInterval(38)
        self._timer.timeout.connect(self._tick)
        self.set_enabled(self._enabled)

    def set_chrome_palette(self, colors: dict):
        self.colors = dict(colors)
        self.update()

    def set_enabled(self, enabled: bool):
        enabled = bool(enabled)
        self._enabled = enabled
        self._timer.stop()
        if enabled:
            self.show()
            self.lower()
            self._last = time.perf_counter()
            if self.isVisible():
                self._timer.start()
        else:
            self.hide()
        self.update()

    @property
    def animating(self) -> bool:
        return bool(self._enabled and self._timer.isActive())

    @property
    def is_enabled(self) -> bool:
        return bool(self._enabled)

    def stop(self):
        self._enabled = False
        self._timer.stop()

    def showEvent(self, event):
        super().showEvent(event)
        if self._enabled and not self._timer.isActive():
            self._last = time.perf_counter()
            self._timer.start()

    def hideEvent(self, event):
        self._timer.stop()
        super().hideEvent(event)

    def _advance(self, dt: float):
        dt = max(0.0, min(float(dt), 0.1))
        self._time += dt
        for q in self._particles:
            q["ny"] = (q["ny"] - q["rise"] * dt) % 1.0
            q["phase"] += q["sway_speed"] * dt

    def _tick(self):
        if not self._enabled or not self.isVisible():
            return
        now = time.perf_counter()
        self._advance(now - self._last)
        self._last = now
        self.update()

    def paintEvent(self, event):
        if not self._enabled or self.width() < 80 or self.height() < 80:
            return
        c = self.colors
        dark = c.get("name") == "dark"
        x0 = float(self._left + 12)
        y0 = float(self._top + 10)
        x1 = float(self.width() - 14)
        y1 = float(self.height() - 16)
        w, h = x1 - x0, y1 - y0
        if w < 40 or h < 40:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setPen(Qt.NoPen)
        t = self._time
        for i, q in enumerate(self._particles):
            # Fade in/out at the top/bottom edge so particles never pop.
            edge = min(1.0, q["ny"] / 0.12, (1.0 - q["ny"]) / 0.10)
            edge = max(0.0, min(1.0, edge))
            if edge <= 0.01:
                continue
            breath = 0.5 + 0.5 * math.sin(t * q["twinkle_speed"] + q["phase"] * 1.7)
            strength = q["strength"] * (0.46 + 0.54 * breath) * edge
            # Very faint connecting sparkles near larger motes add depth at a glance.
            color = QColor(c.get(q["tone"], c["accent"]))
            x = x0 + q["nx"] * w + math.sin(q["phase"]) * q["sway"]
            y = y0 + q["ny"] * h + math.cos(q["phase"] * 0.73) * q["sway"] * 0.28
            rad = q["radius"]
            halo_r = rad * (5.2 if dark else 5.8)
            halo_alpha = int((92 if dark else 68) * strength)
            if halo_alpha > 1:
                glow = QRadialGradient(QPointF(x, y), halo_r)
                glow.setColorAt(0.0, _rgba(color, halo_alpha))
                glow.setColorAt(0.42, _rgba(color, int(halo_alpha * 0.36)))
                glow.setColorAt(1.0, _rgba(color, 0))
                p.setBrush(glow)
                p.drawEllipse(QPointF(x, y), halo_r, halo_r)
            core_alpha = int((150 if dark else 104) * strength)
            if i % 4 == 0:
                # Every fourth mote is a tiny four-point glint rather than a dot.
                glen = rad * 2.2
                p.setBrush(_rgba(color, core_alpha))
                path = QPainterPath()
                path.moveTo(x, y - glen)
                path.quadTo(x + rad * 0.3, y - rad * 0.3, x + glen, y)
                path.quadTo(x + rad * 0.3, y + rad * 0.3, x, y + glen)
                path.quadTo(x - rad * 0.3, y + rad * 0.3, x - glen, y)
                path.quadTo(x - rad * 0.3, y - rad * 0.3, x, y - glen)
                p.drawPath(path)
            else:
                p.setBrush(_rgba(color, core_alpha))
                p.drawEllipse(QPointF(x, y), rad, rad)
        p.end()
