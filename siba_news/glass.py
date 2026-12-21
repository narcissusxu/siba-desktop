"""Frosted-glass surfaces and cursor-following light.

Qt style sheets can draw translucent fills, but they cannot blur what sits
behind a child widget.  ``GlassAtmosphere`` therefore paints the cards itself:
each panel samples a softly blurred, low-resolution copy of the live ambience,
adds a tinted frosted layer, a diagonal specular sheen and fine grain, then a
thin light-catching rim.  It is deliberately applied through an application
event filter so every existing card class (dialogs included) gets the same
material without changing their layouts or behaviour.

``PointerGlowOverlay`` is a transparent, click-through layer which follows the
cursor over cards, buttons and fields.  It draws a soft radial bloom clipped to
the hovered control plus a brighter rim.  It never intercepts mouse input.
"""
from __future__ import annotations

import math
import random
import time

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QBrush, QColor, QCursor, QImage, QLinearGradient, QPainter, QPainterPath,
    QPen, QRadialGradient,
)
from PySide6.QtWidgets import (
    QAbstractButton, QAbstractSpinBox, QApplication, QComboBox, QFrame, QLineEdit,
    QPlainTextEdit, QTextEdit, QWidget,
)
from shiboken6 import isValid


def _rgba(color: str | QColor, alpha: int) -> QColor:
    value = QColor(color)
    value.setAlpha(max(0, min(255, int(alpha))))
    return value


def paint_ambient(p: QPainter, rect: QRectF, colors: dict) -> None:
    """Paint a low-frequency aurora wash used behind the frosted panels.

    The same function feeds the surface and the low-resolution backdrop cache,
    so a glass card softens the very colours that pass underneath it.
    """
    if rect.width() < 2 or rect.height() < 2:
        return
    dark = colors.get("name") == "dark"
    w, h = rect.width(), rect.height()
    span = max(w, h)
    p.save()
    p.setPen(Qt.NoPen)
    # (focus x, focus y, radius factor, colour, peak alpha)
    if dark:
        blobs = (
            (0.78, 0.04, 0.56, "#C13B82", 84),
            (0.08, 0.36, 0.51, "#6B46D9", 73),
            (0.94, 0.54, 0.43, "#2E66CF", 55),
            (0.58, 0.94, 0.48, "#168A91", 42),
            (0.28, 0.90, 0.31, "#D8893C", 25),
            (0.47, 0.22, 0.29, "#FF6B9E", 25),
        )
    else:
        blobs = (
            (0.82, 0.02, 0.50, "#FFD2AC", 118),
            (0.10, 0.29, 0.46, "#F5AECE", 106),
            (0.94, 0.48, 0.41, "#AEC9FA", 85),
            (0.52, 0.94, 0.47, "#A8E6DB", 58),
            (0.20, 0.91, 0.37, "#C8B4F4", 82),
            (0.48, 0.09, 0.31, "#FFECC4", 75),
        )
    for fx, fy, fr, color, alpha in blobs:
        center = QPointF(rect.left() + w * fx, rect.top() + h * fy)
        radius = max(120.0, span * fr)
        grad = QRadialGradient(center, radius)
        grad.setColorAt(0.0, _rgba(color, alpha))
        grad.setColorAt(0.42, _rgba(color, int(alpha * 0.68)))
        grad.setColorAt(0.76, _rgba(color, int(alpha * 0.23)))
        grad.setColorAt(1.0, _rgba(color, 0))
        p.fillRect(rect, grad)
    # A handful of larger, softer bokeh lights add depth below the tiny motes.
    # They are intentionally static: the glass should feel calm, not busy.
    rng = random.Random(81 if dark else 29)
    for _ in range(10 if dark else 8):
        fx = rng.uniform(0.07, 1.0)
        fy = rng.uniform(0.09, 0.97)
        radius = rng.uniform(26.0, 72.0)
        color = rng.choice(("#FF8FBE", "#B5A2FF", "#8EDCD8", "#FFE3B6"))
        peak = rng.randint(17, 34) if dark else rng.randint(17, 31)
        center = QPointF(rect.left() + w * fx, rect.top() + h * fy)
        grad = QRadialGradient(center, radius)
        grad.setColorAt(0.0, _rgba(color, peak))
        grad.setColorAt(0.56, _rgba(color, int(peak * 0.5)))
        grad.setColorAt(1.0, _rgba(color, 0))
        p.fillRect(rect, grad)
    p.restore()


def _gorgeous_grain(light: bool) -> QImage:
    """Small deterministic grain tile (white/black specks at very low alpha)."""
    size = 112
    image = QImage(size, size, QImage.Format_ARGB32)
    image.fill(Qt.transparent)
    rng = random.Random(7042 if light else 7043)
    for y in range(size):
        for x in range(size):
            value = rng.random()
            if light:
                # Mostly white frost, occasional dark micro-speck for tooth.
                if value < 0.36:
                    image.setPixelColor(x, y, QColor(255, 255, 255, 0))
                elif value < 0.90:
                    image.setPixelColor(x, y, QColor(255, 255, 255, rng.randint(2, 15)))
                else:
                    image.setPixelColor(x, y, QColor(82, 42, 66, rng.randint(2, 7)))
            else:
                if value < 0.44:
                    image.setPixelColor(x, y, QColor(255, 255, 255, 0))
                elif value < 0.92:
                    image.setPixelColor(x, y, QColor(255, 255, 255, rng.randint(1, 10)))
                else:
                    image.setPixelColor(x, y, QColor(0, 0, 0, rng.randint(3, 12)))
    return image


# Object names painted by ``GlassAtmosphere``.  Radius follows the visual
# silhouette used by the old style sheet; ``kind`` selects the material.
GLASS_SPECS: dict[str, tuple[float, str]] = {
    "Card": (16.0, "glass"),
    "NewsCard": (16.0, "glass"),
    "StatCard": (16.0, "glass"),
    "CardDownload": (14.0, "glass"),
    "SubtleCard": (12.0, "glass"),
    "SourceRow": (11.0, "subtle"),
    "Segmented": (11.0, "subtle"),
    "DialogCard": (18.0, "dialog"),
    "PickBar": (12.0, "pick"),
    "HeroCard": (20.0, "hero"),
    "SoftBanner": (11.0, "banner_info"),
    "WarnBanner": (11.0, "banner_warn"),
    "SuccessBanner": (11.0, "banner_success"),
    "DangerBanner": (11.0, "banner_danger"),
    "Toast": (12.0, "toast"),
}


class GlassAtmosphere(QObject):
    """Application-wide frosted-glass painter plus pointer light controller."""

    def __init__(self, window: QWidget):
        super().__init__(window)
        self.window = window
        self.colors: dict = {}
        self._backdrop = QImage()
        self._backdrop_key: tuple = ()
        self._grain_light = _gorgeous_grain(True)
        self._grain_dark = _gorgeous_grain(False)
        self._overlays: dict[int, QWidget] = {}
        self._overlay: PointerGlowOverlay | None = None
        self._target: QWidget | None = None
        self._kind = ""
        self._opacity = 0.0
        self._glow_x = 0.0
        self._glow_y = 0.0
        self._last_tick = time.perf_counter()
        self._suspended_until = 0.0
        self.pointer_enabled = True
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)
        self._timer = QTimer(self)
        self._timer.setInterval(32)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    # --------------------------------------------------------------- palette/cache
    def set_palette(self, colors: dict):
        key = (colors.get("name"), colors.get("bg"), colors.get("accent"), colors.get("card"))
        if self.colors and self._backdrop_key[:4] == key:
            self.colors = dict(colors)
            return
        self.colors = dict(colors)
        self._backdrop = QImage()
        self._backdrop_key = ()
        surface = getattr(self.window, "window_surface", None)
        if surface is not None and isValid(surface):
            surface.update()
        w = getattr(self.window, "window_surface", None)
        if w is not None and isValid(w):
            w.update()
        for overlay in self._overlays.values():
            if isValid(overlay):
                overlay.set_colors(self.colors)
                overlay.update()

    def _ensure_backdrop(self) -> QImage:
        surface = getattr(self.window, "window_surface", None)
        if surface is None or not isValid(surface):
            return QImage()
        sw, sh = max(1, surface.width()), max(1, surface.height())
        key = (self.colors.get("name"), self.colors.get("bg"), self.colors.get("accent"), self.colors.get("card"), sw, sh)
        if key == self._backdrop_key and not self._backdrop.isNull():
            return self._backdrop
        # Deliberately tiny.  Drawing this soft aurora up to card size with
        # smooth bilinear filtering is a real backdrop blur at a fraction of
        # the cost of blurring every frame at native resolution.
        cw = 196
        ch = max(72, int(round(cw * sh / max(1, sw))))
        image = QImage(cw, ch, QImage.Format_ARGB32_Premultiplied)
        c = self.colors
        dark = c.get("name") == "dark"
        base = QColor(c.get("bg", "#F6F1F3"))
        image.fill(base)
        p = QPainter(image)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.scale(cw / sw, ch / sh)
        logical = QRectF(0, 0, sw, sh)
        top = base.lighter(104 if not dark else 108)
        wash = QLinearGradient(logical.topLeft(), logical.bottomLeft())
        wash.setColorAt(0.0, top)
        wash.setColorAt(0.28, base)
        wash.setColorAt(1.0, base)
        p.fillRect(logical, wash)
        paint_ambient(p, logical, c)
        p.end()
        self._backdrop = image
        self._backdrop_key = key
        return image

    # --------------------------------------------------------------- glass paint
    def eventFilter(self, obj, event):
        if event.type() == QEvent.Paint and isinstance(obj, QFrame):
            name = obj.objectName()
            if name in GLASS_SPECS:
                try:
                    self._paint_glass(obj, name)
                except RuntimeError:
                    return False
                return True
        return False

    def _tint(self, c: dict, name: str) -> QColor:
        dark = c.get("name") == "dark"
        kind = GLASS_SPECS[name][1]
        if name == "DialogCard":
            return QColor(33, 26, 40, 218) if dark else QColor(255, 255, 255, 204)
        if name == "Toast":
            return QColor(18, 13, 20, 238) if dark else QColor(32, 23, 31, 232)
        if kind == "pick":
            return _rgba(c["accentSoft"], 190 if dark else 171)
        if kind == "subtle":
            return QColor(43, 33, 51, 158) if dark else QColor(255, 250, 252, 148)
        if kind == "banner_info":
            return _rgba(c["accentSoft"], 190) if dark else _rgba(c["accentSoft"], 176)
        if kind == "banner_warn":
            return _rgba(c["warningSoft"], 188) if dark else _rgba(c["warningSoft"], 178)
        if kind == "banner_success":
            return _rgba(c["successSoft"], 188) if dark else _rgba(c["successSoft"], 178)
        if kind == "banner_danger":
            return _rgba(c["dangerSoft"], 188) if dark else _rgba(c["dangerSoft"], 178)
        # Primary reading surfaces.
        return QColor(29, 23, 36, 188) if dark else QColor(255, 255, 255, 174)

    def _paint_glass(self, obj: QFrame, name: str):
        c = self.colors or {}
        if not c:
            from .theme import palette
            app = QApplication.instance()
            c = palette(str(app.property("sibaTheme") or "light") if app is not None else "light")
        radius, kind = GLASS_SPECS[name]
        w, h = obj.width(), obj.height()
        if w < 2 or h < 2:
            return
        dark = c.get("name") == "dark"
        # A small glass panel living on the dark sidebar keeps the sidebar's
        # own tinted material instead of sampling the light page ambience.
        ancestor = obj.parentWidget()
        in_sidebar = False
        while ancestor is not None:
            if ancestor.objectName() == "Sidebar":
                in_sidebar = True
                break
            ancestor = ancestor.parentWidget()
        dark_visual = dark or in_sidebar
        p = QPainter(obj)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        rect = QRectF(obj.rect())
        outer = rect.adjusted(0.5, 0.5, -0.5, -0.5)
        r = max(0.0, min(float(radius), outer.width() / 2.0, outer.height() / 2.0))
        path = QPainterPath()
        path.addRoundedRect(outer, r, r)
        p.save()
        p.setClipPath(path)
        if in_sidebar:
            p.fillRect(rect, QColor(255, 255, 255, 17))
        elif kind == "hero":
            grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
            grad.setColorAt(0.0, _rgba(c["heroFrom"], 236 if dark else 226))
            grad.setColorAt(0.55, _rgba(c["heroMid"], 236 if dark else 226))
            grad.setColorAt(1.0, _rgba(c["heroTo"], 236 if dark else 228))
            p.fillRect(rect, grad)
        else:
            # 1. The blurred backdrop under this exact widget rectangle.
            surface = getattr(self.window, "window_surface", None)
            mapped = False
            if (
                surface is not None and isValid(surface)
                and obj.window() is self.window
                and surface.isAncestorOf(obj)
            ):
                try:
                    tl = obj.mapTo(surface, QPoint(0, 0))
                    cache = self._ensure_backdrop()
                    if not cache.isNull():
                        sx = cache.width() / max(1, surface.width())
                        sy = cache.height() / max(1, surface.height())
                        source = QRectF(tl.x() * sx, tl.y() * sy, w * sx, h * sy)
                        p.drawImage(rect, cache, source)
                        mapped = True
                except RuntimeError:
                    mapped = False
            if not mapped:
                p.fillRect(rect, QColor(c["bg"]))
                paint_ambient(p, rect.translated(obj.mapToGlobal(QPoint(0, 0))), c)
            # 2. Milky frosted veil: translucent enough to let hue travel,
            #    dense enough to keep small copy crisp and high contrast.
            tint = self._tint(c, name)
            p.fillRect(rect, tint)
            # 3. Coloured light trapped in the glass (stronger on tinted bars).
            if kind == "pick":
                bloom = QRadialGradient(QPointF(w * 0.16, h * 0.1), max(w * 0.72, 180))
                bloom.setColorAt(0.0, _rgba(c["accent"], 26 if dark else 19))
                bloom.setColorAt(1.0, _rgba(c["accent"], 0))
                p.fillRect(rect, bloom)
        # 4. Diagonal specular sheen, like light sliding over polished glass.
        sheen = QLinearGradient(rect.topLeft(), QPointF(rect.left() + w * 0.72, rect.top() + h))
        if in_sidebar:
            strong, mid = 24, 3
        else:
            strong = {"hero": 42, "toast": 20, "pick": 62 if not dark else 34}.get(kind, 74 if not dark else 35)
            mid = {"hero": 10, "toast": 4, "pick": 20 if not dark else 9}.get(kind, 18 if not dark else 8)
        sheen.setColorAt(0.0, QColor(255, 255, 255, strong))
        sheen.setColorAt(0.34, QColor(255, 255, 255, mid))
        sheen.setColorAt(0.72, QColor(255, 255, 255, 0))
        sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.fillRect(rect, sheen)
        # 5. Micro-frost grain, tiled.  Barely visible individually but it
        #    removes the synthetic look of a plain transparent rectangle.
        p.setOpacity(0.66 if not dark_visual else 0.58)
        p.fillRect(rect, QBrush(self._grain_light if not dark_visual else self._grain_dark))
        p.setOpacity(1.0)
        p.restore()
        # 6. Light-catching edge: brighter at the top-left, tinted at the base.
        rim = QLinearGradient(rect.topLeft(), rect.bottomRight())
        if kind == "toast":
            rim.setColorAt(0.0, QColor(255, 255, 255, 62))
            rim.setColorAt(0.5, QColor(255, 255, 255, 19))
            rim.setColorAt(1.0, QColor(255, 155, 195, 35))
        elif dark_visual:
            rim.setColorAt(0.0, QColor(255, 255, 255, 82))
            rim.setColorAt(0.42, QColor(255, 255, 255, 30))
            rim.setColorAt(1.0, _rgba(c["accent"], 58))
        else:
            rim.setColorAt(0.0, QColor(255, 255, 255, 236))
            rim.setColorAt(0.44, QColor(255, 255, 255, 155))
            rim.setColorAt(1.0, _rgba(c["borderStrong"], 178))
        if kind == "pick":
            rim.setColorAt(0.46, _rgba(c["accent"], 165 if dark else 122))
            rim.setColorAt(1.0, _rgba(c["accent"], 190))
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QBrush(rim), 1.05))
        p.drawPath(path)
        # Inner top hairline catches the brightest part of the bevel.
        if kind not in ("toast",):
            inner = QPainterPath()
            inset = outer.adjusted(1.15, 1.15, -1.15, -1.15)
            inner.addRoundedRect(inset, max(0.0, r - 1.0), max(0.0, r - 1.0))
            glaze = QLinearGradient(rect.topLeft(), rect.bottomRight())
            glaze.setColorAt(0.0, QColor(255, 255, 255, 134 if not dark_visual else 43))
            glaze.setColorAt(0.36, QColor(255, 255, 255, 38 if not dark_visual else 12))
            glaze.setColorAt(0.72, QColor(255, 255, 255, 0))
            p.setPen(QPen(QBrush(glaze), 0.9))
            p.drawPath(inner)
        p.end()

    # --------------------------------------------------------------- pointer light
    def suspend(self):
        """Immediately clear glow, e.g. while a full loading veil is visible."""
        self._suspended_until = time.perf_counter() + 0.18
        self._target = None
        self._opacity = 0.0
        self._hide_overlays()

    def clear_pointer(self):
        self._target = None
        self._opacity = 0.0
        self._hide_overlays()

    def _hide_overlays(self):
        for ov in self._overlays.values():
            if isValid(ov):
                ov.set_opacity(0.0)

    @staticmethod
    def _pick_kind(widget: QWidget | None) -> tuple[QWidget | None, str]:
        cur = widget
        while cur is not None and cur is not _GLOBAL_OVERLAY_SENTINEL[0]:
            if isinstance(cur, PointerGlowOverlay):
                return None, ""
            if cur.objectName() in ("LoadingOverlay", "ActivityIndicator", "PageGlow", "HudOverlay"):
                return None, ""
            if isinstance(cur, QAbstractButton) and cur.isEnabled() and cur.isVisible():
                # Toggles and switches paint themselves; the radial bloom would
                # cover their thumb.  Give them a gentler button halo instead.
                return cur, "toggle" if cur.objectName() == "ToggleSwitch" else "button"
            if isinstance(cur, (QLineEdit, QTextEdit, QPlainTextEdit, QAbstractSpinBox, QComboBox)):
                return cur, "input"
            if isinstance(cur, QFrame) and cur.objectName() in GLASS_SPECS and cur.isVisible():
                return cur, "glass"
            cur = cur.parentWidget()
        return None, ""

    def _overlay_for(self, top: QWidget) -> PointerGlowOverlay:
        key = id(top)
        ov = self._overlays.get(key)
        if ov is None or not isValid(ov) or ov.parentWidget() is not top:
            ov = PointerGlowOverlay(top, self.colors)
            self._overlays[key] = ov
            # Keep older dead entries from accumulating after dialog closes.
            self._overlays = {k: v for k, v in self._overlays.items() if isValid(v)}
        if ov.width() != top.width() or ov.height() != top.height():
            ov.setGeometry(top.rect())
        if not ov.isVisible():
            ov.show()
        ov.raise_()
        return ov

    def _tick(self):
        now = time.perf_counter()
        dt = min(0.075, max(0.001, now - self._last_tick))
        self._last_tick = now
        if not self.pointer_enabled or not isValid(self.window) or not self.window.isVisible() or self.window.isMinimized():
            self._hide_overlays()
            self._target = None
            self._opacity = 0.0
            return
        if now < self._suspended_until:
            return
        pos = QCursor.pos()
        under = QApplication.widgetAt(pos)
        target, kind = self._pick_kind(under)
        if target is not None and target.objectName() == "ToggleSwitch":
            # Native toggle keeps its own clear physical response; skip bloom.
            target, kind = None, ""
        if target is not None:
            top = target.window()
            # A theme/layout rebuild can leave a hovered child detached from
            # the window for a few frames before deleteLater runs.  Never map
            # coordinates through such a widget; only the main window and its
            # owned dialogs are valid light surfaces.
            owned = top is self.window or (top is not None and self.window.isAncestorOf(top))
            if top is None or not top.isVisible() or not owned:
                target, kind = None, ""
        if target is not None:
            ov = self._overlay_for(top)
            local = ov.mapFromGlobal(pos)
            tl = target.mapTo(top, QPoint(0, 0))
            rect = QRect(tl.x(), tl.y(), target.width(), target.height())
            # The overlay lives on the top-level window, above the page's
            # scroll areas.  A glass frame can be much taller than its
            # viewport and, once scrolled, its geometry extends behind the
            # title bar / sidebar or below the window.  Confine every stroke
            # to the part that is actually visible through all ancestors,
            # otherwise the hovered rim paints across the rest of the app.
            clip = self._visible_clip(target, top, rect)
            if clip.isEmpty():
                target, kind = None, ""
        if target is not None:
            if target is not self._target or kind != self._kind:
                self._target = target
                self._kind = kind
                self._glow_x, self._glow_y = float(local.x()), float(local.y())
                self._opacity = max(self._opacity * 0.35, 0.18)
            else:
                # Smooth the light slightly; it should feel like a soft beam,
                # not a hard cursor-shaped cutout.
                blend = min(0.62, dt * 23.0)
                self._glow_x += (local.x() - self._glow_x) * blend
                self._glow_y += (local.y() - self._glow_y) * blend
            self._opacity = min(1.0, self._opacity + dt * 8.8)
            for key, other in self._overlays.items():
                if isValid(other) and other is not ov:
                    other.set_opacity(0.0)
            ov.set_light(
                rect, QPointF(self._glow_x, self._glow_y), kind, target.objectName(),
                target.isChecked() if isinstance(target, QAbstractButton) and target.isCheckable() else False,
                self._opacity, clip,
            )
        else:
            if self._target is not None and not isValid(self._target):
                self._target = None
            if self._target is None:
                self._opacity = 0.0
                self._hide_overlays()
            else:
                self._opacity = max(0.0, self._opacity - dt * 7.4)
                for ov in self._overlays.values():
                    if isValid(ov):
                        ov.set_opacity(self._opacity)
                if self._opacity <= 0.0:
                    self._target = None
                    self._hide_overlays()

    @staticmethod
    def _visible_clip(target: QWidget, top: QWidget, rect: QRect) -> QRectF:
        """Intersect a target's overlay rectangle with its clipping ancestors.

        Coordinates are in ``top`` space (the click-through overlay's parent).
        Qt clips child widgets to every ancestor widget, including the viewport
        of a QAbstractScrollArea.  The top-level overlay is above those
        ancestors, so it must reproduce the same clip explicitly.
        """
        if top is None or target is None or rect.isEmpty():
            return QRectF()
        clip = QRectF(rect)
        ancestor = target.parentWidget()
        while ancestor is not None and ancestor is not top:
            try:
                if not isValid(ancestor) or not ancestor.isVisible():
                    return QRectF()
                origin = ancestor.mapTo(top, QPoint(0, 0))
            except RuntimeError:
                return QRectF()
            clip = clip.intersected(QRectF(origin.x(), origin.y(), ancestor.width(), ancestor.height()))
            if clip.isEmpty():
                return QRectF()
            ancestor = ancestor.parentWidget()
        # The overlay itself is exactly the size of ``top``.  Keep the clip
        # inside it as a final guard for partially constructed dialogs.
        return clip.intersected(QRectF(0.0, 0.0, float(top.width()), float(top.height())))


# Small mutable sentinel used to stop ancestor walks at overlay roots without
# importing a module-level singleton widget (there is none until a window opens).
_GLOBAL_OVERLAY_SENTINEL: list[QWidget | None] = [None]


class PointerGlowOverlay(QWidget):
    """Click-through glass light that follows the pointer over controls."""

    def __init__(self, parent: QWidget, colors: dict | None = None):
        super().__init__(parent)
        self.setObjectName("PageGlow")
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setAutoFillBackground(False)
        self.setFocusPolicy(Qt.NoFocus)
        self.colors = dict(colors or {})
        self._rect = QRect()
        self._cursor = QPointF()
        self._kind = ""
        self._name = ""
        self._checked = False
        self._clip = QRectF()
        self._opacity = 0.0
        self.hide()

    def set_colors(self, colors: dict):
        self.colors = dict(colors)

    def set_opacity(self, value: float):
        self._opacity = float(max(0.0, min(1.0, value)))
        if self._opacity <= 0.0:
            if self.isVisible():
                self.update()
        else:
            self.update()

    def set_light(
        self, rect: QRect, cursor: QPointF, kind: str, name: str, checked: bool,
        opacity: float, clip: QRectF | None = None,
    ):
        self._rect = QRect(rect)
        self._clip = QRectF(clip) if clip is not None else QRectF(rect)
        self._cursor = QPointF(cursor)
        self._kind = kind
        self._name = name
        self._checked = bool(checked)
        self._opacity = max(0.0, min(1.0, float(opacity)))
        self.update()

    @staticmethod
    def _radius(name: str, kind: str, rect: QRect) -> float:
        if kind == "glass":
            return GLASS_SPECS.get(name, (14.0, "glass"))[0]
        return {
            "PrimaryButton": 10.0, "SecondaryButton": 10.0, "HeroPrimary": 10.0,
            "HeroGhost": 10.0, "GhostButton": 9.0, "DangerButton": 9.0,
            "OutlineDanger": 9.0, "ToolButton": 9.0, "LinkButton": 8.0,
            "ChipButton": min(15.0, rect.height() / 2.0), "CategoryChip": 9.0,
            "SegButton": 8.0, "NavButton": 11.0, "ThemeMini": 9.0,
            "WinMinButton": 9.0, "WinMaxButton": 9.0, "WinCloseButton": 9.0,
        }.get(name, 10.0 if kind != "glass" else 12.0)

    def paintEvent(self, event):
        if self._opacity <= 0.0 or self._rect.isEmpty() or not self.colors or self._clip.isEmpty():
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        # Reproduce QScrollArea / parent clipping on the top-level overlay.
        # Without this, a tall glass row scrolled inside a viewport paints its
        # rim over the title bar, sidebar and outside the rounded app window.
        p.setClipRect(self._clip)
        p.setOpacity(self._opacity)
        c = self.colors
        dark = c.get("name") == "dark"
        rect = QRectF(self._rect).adjusted(0.5, 0.5, -0.5, -0.5)
        radius = min(self._radius(self._name, self._kind, self._rect), rect.width() / 2.0, rect.height() / 2.0)
        path = QPainterPath()
        path.addRoundedRect(rect, radius, radius)
        accent = c.get("accent", "#D6336C")
        cursor = self._cursor
        cursor.setX(max(rect.left(), min(rect.right(), cursor.x())))
        cursor.setY(max(rect.top(), min(rect.bottom(), cursor.y())))
        # Buttons radiate a restrained halo *outside* their silhouette.  This
        # keeps the reaction visible without washing over the caption, which
        # matters most on filled pink CTAs in dark mode.
        if self._kind == "button" and self._name not in ("LinkButton", "CategoryChip"):
            outer_rect = QRectF(rect).adjusted(-30.0, -30.0, 30.0, 30.0)
            outer_path = QPainterPath()
            outer_path.addRoundedRect(outer_rect, radius + 30.0, radius + 30.0)
            outside = outer_path.subtracted(path)
            p.save()
            # Intersect with (never replace) the visible-ancestor clip set
            # above, so button auras cannot leak past a scroll viewport either.
            p.setClipPath(outside, Qt.IntersectClip)
            # Fade to zero before the expanded clip boundary, otherwise the
            # halo itself looks like a second hard-edged rectangle.
            aura = QRadialGradient(cursor, max(56.0, min(170.0, rect.height() * 1.8)))
            hot = "#E23D75" if self._name == "WinCloseButton" else accent
            aura.setColorAt(0.0, _rgba(hot, 88 if dark else 66))
            aura.setColorAt(0.48, _rgba("#FF7EAD", 32 if dark else 24))
            aura.setColorAt(1.0, _rgba(hot, 0))
            p.fillRect(outer_rect, aura)
            p.restore()
        p.save()
        p.setClipPath(path, Qt.IntersectClip)
        dim = max(rect.width(), rect.height())
        if self._kind == "glass":
            # Rose light first, then a small pearly nucleus.  Together they
            # look like light bending inside the frosted slab.
            halo = QRadialGradient(cursor, max(118.0, min(320.0, dim * 0.62)))
            halo.setColorAt(0.0, _rgba(accent, 62 if dark else 56))
            halo.setColorAt(0.34, _rgba("#FF91B9" if dark else "#FF7EAD", 36 if dark else 34))
            halo.setColorAt(0.72, _rgba("#FFBFD7" if dark else "#FFC1D7", 11 if dark else 11))
            halo.setColorAt(1.0, _rgba(accent, 0))
            p.fillRect(rect, halo)
            pearl = QRadialGradient(cursor, max(48.0, min(150.0, dim * 0.27)))
            pearl.setColorAt(0.0, QColor(255, 255, 255, 62 if dark else 96))
            pearl.setColorAt(0.46, QColor(255, 255, 255, 22 if dark else 38))
            pearl.setColorAt(1.0, QColor(255, 255, 255, 0))
            p.fillRect(rect, pearl)
            # A crisp, softly tinted highlight running along the side nearest
            # the pointer gives the frosted panel its illuminated edge.
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(_rgba(accent, 184 if dark else 164), 1.45))
            p.drawPath(path)
            p.restore()
            p.end()
            return
        if self._kind == "input":
            halo = QRadialGradient(cursor, max(78.0, dim * 0.72))
            halo.setColorAt(0.0, _rgba(accent, 48 if dark else 30))
            halo.setColorAt(0.5, _rgba("#FF9FC2", 21 if dark else 15))
            halo.setColorAt(1.0, _rgba(accent, 0))
            p.fillRect(rect, halo)
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(_rgba(accent, 185 if dark else 155), 1.25))
            p.drawPath(path)
            p.restore()
            p.end()
            return
        # Buttons and small controls: a responsive pool of light travelling
        # underneath the caption, capped by a bright travelling rim.
        filled = self._name in ("PrimaryButton", "DangerButton") or self._checked and self._name in ("NavButton", "ChipButton")
        danger = self._name == "WinCloseButton"
        if danger:
            inner, mid, rim_color = "#FFFFFF", "#FFB0B0", "#FFD1D1"
        elif filled:
            inner, mid, rim_color = "#FFFFFF", "#FFE8F0", "#FFFFFF"
        else:
            inner, mid, rim_color = "#FFFFFF", accent, accent
        reach = max(36.0, min(260.0, math.hypot(rect.width(), rect.height()) * 0.82))
        halo = QRadialGradient(cursor, reach)
        if filled or danger:
            halo.setColorAt(0.0, _rgba(inner, 46 if dark else 52))
            halo.setColorAt(0.36, _rgba(mid, 22 if dark else 26))
            halo.setColorAt(1.0, _rgba(mid, 0))
        else:
            halo.setColorAt(0.0, _rgba(inner, 78 if dark else 86))
            halo.setColorAt(0.38, _rgba(mid, 42 if dark else 38))
            halo.setColorAt(1.0, _rgba(mid, 0))
        p.fillRect(rect, halo)
        if self._name in ("WinMinButton", "WinMaxButton", "WinCloseButton"):
            # Caption buttons already carry a coloured hover fill from their
            # own style; keep the travelling highlight delicate.
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(_rgba(rim_color, 78 if dark else 105), 1.0))
        elif self._name in ("LinkButton", "GhostButton", "CategoryChip", "TableRowButton", "HeroGhost"):
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(_rgba(rim_color, 100 if dark else 108), 1.0))
        else:
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(_rgba(rim_color, 232 if dark else 220), 1.35))
        p.drawPath(path)
        p.restore()
        p.end()
