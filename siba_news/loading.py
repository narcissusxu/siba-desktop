"""Motion language for waiting states: branded page/theme veil + live activity HUD.

Both widgets are lightweight custom-painted overlays.  They never run a nested
event loop and never take part in background work; the shell simply tells them
when a visible waiting state begins and ends.  Honours the app's motion setting.
"""
from __future__ import annotations

import math
import time
from collections import OrderedDict

from PySide6.QtCore import (
    Property, QEasingCurve, QPointF, QPropertyAnimation, QRectF, Qt, QTimer, Signal,
)
from PySide6.QtGui import (
    QColor, QConicalGradient, QFont, QFontMetricsF, QLinearGradient, QPainter,
    QPainterPath, QPen, QRadialGradient,
)
from PySide6.QtWidgets import QApplication, QWidget

from . import icons
from .theme import palette


def _app_colors() -> dict:
    return palette(str(QApplication.instance().property("sibaTheme") or "light"))


def _with_alpha(color: QColor | str, alpha: int) -> QColor:
    c = QColor(color)
    c.setAlpha(max(0, min(255, int(alpha))))
    return c


def _activity_line(p: QPainter, x: float, y: float, w: float, h: float, c: dict, t: float, animated: bool):
    """A rounded track with a soft travelling highlight."""
    if w <= 2:
        return
    track = QRectF(x, y, w, h)
    p.setPen(Qt.NoPen)
    p.setBrush(_with_alpha(c["accentSoft"], 230))
    p.drawRoundedRect(track, h / 2, h / 2)
    hl = max(42.0, w * 0.42)
    if animated:
        travel = (t * 0.72) % 1.0
        start = x - hl + travel * (w + hl)
    else:
        start = x + max(0.0, (w - hl) * 0.35)
    clip = QPainterPath()
    clip.addRoundedRect(track, h / 2, h / 2)
    p.save()
    p.setClipPath(clip)
    g = QLinearGradient(start, 0, start + hl, 0)
    hot = QColor(c["accent"])
    g.setColorAt(0.0, _with_alpha(hot, 0))
    g.setColorAt(0.32, _with_alpha(hot, 210))
    g.setColorAt(0.62, _with_alpha(QColor(c["accent"]).lighter(122), 255))
    g.setColorAt(1.0, _with_alpha(hot, 0))
    p.setBrush(g)
    p.drawRect(QRectF(start, y, hl, h))
    p.restore()


class LoadingOverlay(QWidget):
    """Frosted transition veil with an orbiting branded loader.

    mode="page"  -> covers only the page stack, title e.g. 正在打开「热点聚合」
    mode="theme" -> covers the whole window in the TARGET palette while the UI
                    is rebuilt page-by-page, so the next frame already feels new.
    """
    hidden = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("LoadingOverlay")
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, False)
        self.setFocusPolicy(Qt.NoFocus)
        self._token = 0
        self._title = ""
        self._subtitle = ""
        self._mode = "page"
        self._full = False
        self._animated = True
        self._colors: dict | None = None
        self._veil = 0.0
        self._phase = 0.0
        self._started = 0.0
        self._min_ms = 260
        self._hiding = False
        self._clip_shape: QPainterPath | None = None

        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._tick)
        self._fade = QPropertyAnimation(self, b"veil", self)
        self._fade.setEasingCurve(QEasingCurve.OutCubic)
        self._fade.finished.connect(self._on_fade_finished)
        self._finish_timer = QTimer(self)
        self._finish_timer.setSingleShot(True)
        self._finish_timer.timeout.connect(self._begin_fade_out)
        self.hide()

    # ---------------- animatable veil opacity
    def _get_veil(self) -> float:
        return float(self._veil)

    def _set_veil(self, value: float):
        self._veil = max(0.0, min(1.0, float(value)))
        self.update()

    veil = Property(float, _get_veil, _set_veil)

    # ---------------- read-only state for the shell/tests
    @property
    def token(self) -> int:
        return self._token

    @property
    def mode(self) -> str:
        return self._mode

    @property
    def is_full(self) -> bool:
        return bool(self._full)

    @property
    def is_hiding(self) -> bool:
        return bool(self._hiding)

    @property
    def phase(self) -> float:
        return float(self._phase)

    def _tick(self):
        self._phase = max(0.0, time.perf_counter() - self._started)
        self.update()

    def begin(self, title: str, subtitle: str = "", *, mode: str = "page", full: bool = False,
              colors: dict | None = None, animated: bool = True, min_ms: int = 260) -> int:
        """Show/re-target the veil and return a token used to finish this request."""
        self._token += 1
        token = self._token
        self._finish_timer.stop()
        self._fade.stop()
        self._timer.stop()
        self._hiding = False
        self._title = str(title)
        self._subtitle = str(subtitle)
        self._mode = str(mode)
        self._full = bool(full)
        self._colors = dict(colors) if colors is not None else _app_colors()
        self._animated = bool(animated)
        self._min_ms = max(0, int(min_ms))
        self._started = time.perf_counter()
        self._phase = 0.0 if self._animated else 0.62
        was_visible = self.isVisible()
        if self._animated:
            self._timer.start()
        self.show()
        self.raise_()
        if self._animated:
            start = float(self._veil) if was_visible and self._veil > 0.05 else 0.0
            self._fade.setDuration(150 if start < 0.5 else 110)
            self._fade.setStartValue(start)
            self._fade.setEndValue(1.0)
            self._fade.start()
        else:
            self._set_veil(1.0)
        self.update()
        return token

    def finish(self, token: int | None = None):
        """Mark the current request ready; fade out after its minimum on-screen time."""
        if token is not None and int(token) != self._token:
            return
        if self._hiding or not self.isVisible():
            return
        if not self._animated:
            self._hide_now()
            return
        elapsed_ms = (time.perf_counter() - self._started) * 1000.0
        remaining = int(max(0.0, self._min_ms - elapsed_ms))
        self._hiding = True
        self._finish_timer.start(remaining)

    def _begin_fade_out(self):
        if not self.isVisible():
            return
        self._fade.stop()
        self._fade.setDuration(200)
        self._fade.setStartValue(float(self._veil))
        self._fade.setEndValue(0.0)
        self._fade.start()

    def _on_fade_finished(self):
        if self._hiding and self._veil <= 0.001:
            self._hide_now()

    def _hide_now(self):
        self._finish_timer.stop()
        self._timer.stop()
        self._fade.stop()
        self._hiding = False
        self._veil = 0.0
        self.hide()
        self.hidden.emit()

    def cancel(self):
        self._token += 1
        self._finish_timer.stop()
        self._timer.stop()
        self._fade.stop()
        self._hiding = False
        self._veil = 0.0
        self.hide()

    def set_clip_shape(self, shape):
        """Clip the veil to the rounded window surface (shape in parent coords)."""
        if shape is None:
            self._clip_shape = None
        else:
            local = QPainterPath(shape)
            local.translate(-self.x(), -self.y())
            self._clip_shape = local
        self.update()

    # ---------------- painting
    def paintEvent(self, event):
        if not self._title:
            return
        c = self._colors or _app_colors()
        veil = float(self._veil)
        if veil <= 0.001 or self.width() < 40 or self.height() < 40:
            return
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform, True)
        if self._clip_shape is not None:
            p.setClipPath(self._clip_shape)
        w, h = float(self.width()), float(self.height())
        bg = QColor(c["bg"])
        bg.setAlpha(255 if self._full else int(244 * veil))
        p.fillRect(self.rect(), bg)
        p.save()
        p.setOpacity(veil)
        t = self._phase if self._animated else 0.62

        # Airy brand-coloured light pools give the veil depth without clutter.
        top = QRadialGradient(QPointF(w * 0.80, h * 0.10), max(240.0, w * 0.30))
        top.setColorAt(0.0, _with_alpha(c["accent"], 38 if self._full else 50))
        top.setColorAt(0.46, _with_alpha(c["accent"], 14))
        top.setColorAt(1.0, _with_alpha(c["accent"], 0))
        p.fillRect(self.rect(), top)
        low = QRadialGradient(QPointF(w * 0.16, h * 0.92), max(260.0, w * 0.32))
        low.setColorAt(0.0, _with_alpha(c["violet"], 29))
        low.setColorAt(0.5, _with_alpha(c["violet"], 8))
        low.setColorAt(1.0, _with_alpha(c["violet"], 0))
        p.fillRect(self.rect(), low)

        # A few quiet dust motes that breathe gently around the card.
        p.setPen(Qt.NoPen)
        for i, (dx, dy, rr, ph) in enumerate([(-270, -112, 3.2, 0.3), (286, -72, 2.4, 1.2), (-244, 126, 2.0, 2.1), (262, 138, 3.0, 0.7), (316, 44, 1.8, 1.8)]):
            tw = 0.55 + 0.45 * math.sin(t * 1.8 + ph)
            col = c["accent"] if i % 2 == 0 else c["violet"]
            p.setBrush(_with_alpha(col, int((24 + 26 * tw) * (0.9 if self._full else 0.78))))
            p.drawEllipse(QPointF(w / 2 + dx, h / 2 + dy), rr * (0.9 + 0.15 * tw), rr * (0.9 + 0.15 * tw))

        # The backdrop breathes in gently, but the main card must become solid
        # quickly: fading the whole scene together lets page headlines ghost
        # through the loading copy during the first frames, which looks broken.
        card_rise = max(0.0, min(1.0, veil / 0.48))
        card_rise = card_rise * card_rise * (3.0 - 2.0 * card_rise)
        p.setOpacity(card_rise)

        pw, ph = 448.0, 188.0
        if w < pw + 64:
            pw = max(328.0, w - 64.0)
        if h < ph + 80:
            ph = max(164.0, h - 80.0)
        left, top_y = (w - pw) / 2.0, (h - ph) / 2.0
        panel = QRectF(left, top_y, pw, ph)

        # Soft multi-layer shadow (painted, so no expensive QGraphicsEffect).
        for grow, dy, alpha in ((16.0, 13.0, 7), (10.0, 10.0, 10), (4.0, 7.0, 13)):
            p.setPen(Qt.NoPen)
            p.setBrush(_with_alpha(c["shadow"], alpha))
            p.drawRoundedRect(panel.adjusted(-grow, -grow + dy, grow, grow + dy), 25 + grow / 2, 25 + grow / 2)

        # Frosted card surface: a subtle diagonal tint from card to accent wash.
        surf = QLinearGradient(panel.topLeft(), panel.bottomRight())
        surf.setColorAt(0.0, QColor(c["card"]))
        surf.setColorAt(1.0, QColor(c["card"]).lighter(104) if c["name"] == "light" else QColor(c["card"]).lighter(112))
        p.setPen(Qt.NoPen)
        p.setBrush(surf)
        p.drawRoundedRect(panel, 25, 25)
        rim = QLinearGradient(panel.topLeft(), panel.bottomRight())
        rim.setColorAt(0.0, _with_alpha(c["borderStrong"], 210))
        rim.setColorAt(0.55, _with_alpha(c["border"], 185))
        rim.setColorAt(1.0, _with_alpha(c["accent"], 112))
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(rim, 1.1))
        p.drawRoundedRect(panel.adjusted(0.6, 0.6, -0.6, -0.6), 25, 25)
        # Tiny top highlight like light catching glass.
        p.setPen(Qt.NoPen)
        p.setBrush(_with_alpha("#FFFFFF", 78 if c["name"] == "light" else 20))
        p.drawRoundedRect(QRectF(left + 28, top_y + 1.2, pw - 56, 1.4), 0.7, 0.7)

        compact = pw < 410
        orb_x = left + (72.0 if compact else 82.0)
        orb_y = top_y + ph / 2.0 - 1.0
        self._paint_orb(p, orb_x, orb_y, c, t)

        text_x = left + (130.0 if compact else 150.0)
        text_w = max(150.0, pw - (text_x - left) - 27.0)

        # Small editorial eyebrow.
        eye_font = QFont(self.font())
        eye_font.setPixelSize(9)
        eye_font.setWeight(QFont.Weight.DemiBold)
        eye_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.5)
        p.setFont(eye_font)
        p.setPen(QColor(c["accentText"]))
        eye_text = "APPEARANCE STUDIO  ·  PLEASE WAIT" if self._mode == "theme" else "SIBA NEWS DESK  ·  LOADING"
        p.drawText(QRectF(text_x, top_y + 36, text_w + 6, 15), Qt.AlignLeft | Qt.AlignVCenter, eye_text)

        # Title: shrink slightly on narrow stacks so it never clips.
        title_font = QFont(self.font())
        title_font.setPixelSize(19)
        title_font.setWeight(QFont.Weight.Bold)
        while QFontMetricsF(title_font).horizontalAdvance(self._title) > text_w and title_font.pixelSize() > 15:
            title_font.setPixelSize(title_font.pixelSize() - 1)
        p.setFont(title_font)
        p.setPen(QColor(c["text"]))
        title = QFontMetricsF(title_font).elidedText(self._title, Qt.ElideRight, text_w)
        p.drawText(QRectF(text_x, top_y + 57, text_w, 30), Qt.AlignLeft | Qt.AlignVCenter, title)

        # Subtitle.
        sub_font = QFont(self.font())
        sub_font.setPixelSize(12)
        sub_font.setWeight(QFont.Weight.Normal)
        p.setFont(sub_font)
        p.setPen(QColor(c["muted"]))
        fm_sub = QFontMetricsF(sub_font)
        sub = fm_sub.elidedText(self._subtitle, Qt.ElideRight, text_w)
        p.drawText(QRectF(text_x, top_y + 92, text_w, 23), Qt.AlignLeft | Qt.AlignVCenter, sub)

        # Moving accent hairline + microcopy.
        _activity_line(p, text_x, top_y + 128, min(text_w, 244.0), 3.2, c, t, self._animated)
        micro_font = QFont(self.font())
        micro_font.setPixelSize(10)
        micro_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.35)
        p.setFont(micro_font)
        p.setPen(QColor(c["faint"]))
        p.drawText(QRectF(text_x, top_y + 141, text_w, 16), Qt.AlignLeft | Qt.AlignVCenter, "正在准备，请稍候  ·  很快就好")

        # A small twinkle beside the eyebrow adds a restrained jewellery accent.
        spark = icons.pixmap("sparkles", c["accent"], 13)
        p.setOpacity(card_rise * (0.66 + 0.22 * math.sin(t * 2.5)))
        p.drawPixmap(QPointF(left + pw - 38, top_y + 28), spark)
        p.restore()
        p.end()

    def _paint_orb(self, p: QPainter, ox: float, oy: float, c: dict, t: float):
        accent = QColor(c["accent"])
        # Breathing halo.
        pulse = 0.5 + 0.5 * math.sin(t * 3.1)
        p.setPen(Qt.NoPen)
        p.setBrush(_with_alpha(accent, int(10 + 10 * pulse)))
        p.drawEllipse(QPointF(ox, oy), 52.0 + 1.8 * pulse, 52.0 + 1.8 * pulse)
        # Faint orbit track.
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(_with_alpha(c["accentSoft"], 235), 4.6, Qt.SolidLine, Qt.RoundCap))
        p.drawEllipse(QPointF(ox, oy), 38.2, 38.2)
        # Sweeping tricolour arc.
        g = QLinearGradient(ox - 38, oy - 38, ox + 38, oy + 38)
        g.setColorAt(0.0, QColor("#FF8FB1"))
        g.setColorAt(0.48, accent)
        g.setColorAt(1.0, QColor(c["violet"]))
        head = ((-t * 255.0) % 360.0) if self._animated else 208.0
        arc_rect = QRectF(ox - 38.2, oy - 38.2, 76.4, 76.4)
        p.setPen(QPen(g, 4.6, Qt.SolidLine, Qt.RoundCap))
        p.drawArc(arc_rect, int(head * 16), int(-108 * 16))
        # Comet head.
        rad = math.radians(head)
        hx, hy = ox + 38.2 * math.cos(rad), oy - 38.2 * math.sin(rad)
        p.setPen(Qt.NoPen)
        p.setBrush(_with_alpha(accent, 48))
        p.drawEllipse(QPointF(hx, hy), 6.5, 6.5)
        p.setBrush(_with_alpha(QColor("#FF8FB1"), 255))
        p.drawEllipse(QPointF(hx, hy), 2.8, 2.8)

        # Brand tile with a soft heartbeat.
        tile = 60.0 * (1.0 + 0.018 * math.sin(t * 3.1))
        p.save()
        p.translate(ox, oy + 2.0)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 28))
        p.drawRoundedRect(QRectF(-tile / 2, -tile / 2 + 5.0, tile, tile), 16.5, 16.5)
        p.setBrush(QColor(0, 0, 0, 30))
        p.drawRoundedRect(QRectF(-tile / 2, -tile / 2 + 2.5, tile, tile), 16.5, 16.5)
        tg = QLinearGradient(-tile / 2, -tile / 2, tile / 2, tile / 2)
        tg.setColorAt(0.0, QColor("#FF9DBB"))
        tg.setColorAt(0.48, QColor("#F55384"))
        tg.setColorAt(1.0, QColor("#B92C71"))
        p.setBrush(tg)
        p.drawRoundedRect(QRectF(-tile / 2, -tile / 2, tile, tile), 16.5, 16.5)
        gloss = QLinearGradient(0, -tile / 2, 0, 2)
        gloss.setColorAt(0.0, QColor(255, 255, 255, 52))
        gloss.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.setBrush(gloss)
        p.drawRoundedRect(QRectF(-tile / 2 + 2, -tile / 2 + 1.5, tile - 4, tile * 0.46), 14.0, 14.0)
        star = icons.pixmap("logo", "#FFFFFF", 35)
        p.drawPixmap(QPointF(-17.5, -18.0), star)
        p.restore()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.update()


class ActivityIndicator(QWidget):
    """Non-blocking activity HUD: a top ribbon + floating bottom-right capsule.

    The shell tracks named jobs (collect / search) so concurrent work never
    cancels another indicator.  Mouse events pass straight through to the UI.
    """

    PRIORITY = {"collect": 0, "search": 1}

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("ActivityIndicator")
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self._ops: "OrderedDict[str, dict]" = OrderedDict()
        self._animated = True
        self._opacity = 0.0
        self._phase = 0.0
        self._started = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._tick)
        self._rise = QPropertyAnimation(self, b"hudOpacity", self)
        self._rise.setDuration(190)
        self._rise.setEasingCurve(QEasingCurve.OutCubic)
        self.hide()

    def _get_opacity(self) -> float:
        return float(self._opacity)

    def _set_opacity(self, value: float):
        self._opacity = max(0.0, min(1.0, float(value)))
        self.update()

    hudOpacity = Property(float, _get_opacity, _set_opacity)

    def set_motion(self, enabled: bool):
        self._animated = bool(enabled)
        if self._animated:
            self._started = time.perf_counter() - self._phase
            if self.isVisible():
                self._timer.start()
                if self._opacity < 0.99:
                    self._rise.stop()
                    self._rise.setStartValue(float(self._opacity))
                    self._rise.setEndValue(1.0)
                    self._rise.start()
        else:
            self._timer.stop()
            self._rise.stop()
            self._opacity = 1.0 if self.isVisible() else 0.0
            self.update()

    def _tick(self):
        self._phase = time.perf_counter() - self._started
        self.update()

    def start(self, key: str, title: str, detail: str = ""):
        existed = key in self._ops
        self._ops[key] = {"title": str(title), "detail": str(detail)}
        if existed:
            self.update()
            return
        if not self.isVisible():
            self._phase = 0.0
            self._started = time.perf_counter()
            self.show()
            self.raise_()
            if self._animated:
                self._rise.stop()
                self._rise.setStartValue(0.0)
                self._rise.setEndValue(1.0)
                self._rise.start()
                self._timer.start()
            else:
                self._opacity = 1.0
                self.update()
        else:
            self.update()

    def update_job(self, key: str, *, title: str | None = None, detail: str | None = None):
        if key not in self._ops:
            return
        if title is not None:
            self._ops[key]["title"] = str(title)
        if detail is not None:
            self._ops[key]["detail"] = str(detail)
        self.update()

    def stop(self, key: str):
        self._ops.pop(key, None)
        if not self._ops:
            self._timer.stop()
            self._rise.stop()
            self._opacity = 0.0
            self.hide()
        else:
            self.update()

    def clear(self):
        self._ops.clear()
        self._timer.stop()
        self._rise.stop()
        self._opacity = 0.0
        self.hide()

    def active_keys(self) -> list[str]:
        return list(self._ops.keys())

    def current_job(self) -> dict | None:
        if not self._ops:
            return None
        # Lowest priority number wins; ties keep insertion order.
        key = min(enumerate(self._ops.keys()), key=lambda pair: (self.PRIORITY.get(pair[1], 9), pair[0]))[1]
        data = dict(self._ops[key])
        data["key"] = key
        return data

    def current_key(self) -> str:
        job = self.current_job()
        return str(job["key"]) if job else ""

    def paintEvent(self, event):
        job = self.current_job()
        if job is None or self.width() < 100 or self.height() < 80 or self._opacity <= 0.005:
            return
        c = _app_colors()
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform, True)
        rise = float(self._opacity)
        t = self._phase if self._animated else 0.64
        w, h = float(self.width()), float(self.height())

        # 1) Hairline activity ribbon across the very top of the workspace.
        p.setOpacity(rise)
        _activity_line(p, 0.0, 0.0, w, 3.2, c, t, self._animated)

        # 2) Floating dark-glass capsule, bottom-right, never intercepting clicks.
        title = str(job.get("title") or "正在处理")
        detail = str(job.get("detail") or "")
        title_font = QFont(self.font())
        title_font.setPixelSize(13)
        title_font.setWeight(QFont.Weight.DemiBold)
        detail_font = QFont(self.font())
        detail_font.setPixelSize(12)
        detail_font.setWeight(QFont.Weight.Normal)
        fm_t, fm_d = QFontMetricsF(title_font), QFontMetricsF(detail_font)
        if detail:
            detail = fm_d.elidedText(detail, Qt.ElideRight, 274.0)
        title_w = fm_t.horizontalAdvance(title)
        detail_w = fm_d.horizontalAdvance(detail) if detail else 0.0
        gap = 14.0 if detail else 0.0
        pill_h = 46.0
        pill_w = 16.0 + 24.0 + 12.0 + title_w + gap + detail_w + 19.0
        max_w = max(180.0, w - 48.0)
        pill_w = min(max_w, pill_w)
        x = w - pill_w - 24.0
        y = h - pill_h - 22.0 + (1.0 - rise) * 7.0
        pill = QRectF(x, y, pill_w, pill_h)
        # Shadow + body.
        p.setPen(Qt.NoPen)
        for grow, dy, alpha in ((5.0, 5.0, 16), (2.0, 3.0, 24)):
            p.setBrush(QColor(0, 0, 0, int(alpha * rise)))
            p.drawRoundedRect(pill.adjusted(-grow, -grow + dy, grow, grow + dy), 16 + grow, 16 + grow)
        body = QColor(c["sidebar"])
        body.setAlpha(248)
        p.setBrush(body)
        p.drawRoundedRect(pill, 16, 16)
        rim = QLinearGradient(pill.topLeft(), pill.bottomRight())
        rim.setColorAt(0.0, _with_alpha(c["accent"], 175))
        rim.setColorAt(0.55, _with_alpha(c["sidebarActive"], 235))
        rim.setColorAt(1.0, _with_alpha(c["accent"], 98))
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(rim, 1.0))
        p.drawRoundedRect(pill.adjusted(0.5, 0.5, -0.5, -0.5), 16, 16)

        # Mini orbit spinner.
        sx, sy = x + 28.0, y + pill_h / 2.0
        p.setPen(QPen(QColor(255, 255, 255, 38), 2.3, Qt.SolidLine, Qt.RoundCap))
        p.drawEllipse(QPointF(sx, sy), 9.0, 9.0)
        sg = QLinearGradient(sx - 9, sy - 9, sx + 9, sy + 9)
        sg.setColorAt(0.0, QColor("#FFB3CC"))
        sg.setColorAt(0.55, QColor(c["accent"]).lighter(135))
        sg.setColorAt(1.0, QColor(c["accent"]))
        head = ((-t * 320.0) % 360.0) if self._animated else 186.0
        p.setPen(QPen(sg, 2.5, Qt.SolidLine, Qt.RoundCap))
        p.drawArc(QRectF(sx - 9.0, sy - 9.0, 18.0, 18.0), int(head * 16), int(-104 * 16))
        rad = math.radians(head)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#FFE0EA"))
        p.drawEllipse(QPointF(sx + 9.0 * math.cos(rad), sy - 9.0 * math.sin(rad)), 1.55, 1.55)

        tx = x + 52.0
        p.setFont(title_font)
        p.setPen(QColor("#FFFFFF"))
        p.drawText(QRectF(tx, y + 3.0, title_w + 2, pill_h - 6.0), Qt.AlignLeft | Qt.AlignVCenter, title)
        if detail:
            p.setFont(detail_font)
            p.setPen(_with_alpha(c["sidebarText"], 228))
            dx = tx + title_w + gap
            # Subtle separator dot between title and live stage.
            p.setPen(Qt.NoPen)
            p.setBrush(_with_alpha(c["accent"], 190))
            p.drawEllipse(QPointF(tx + title_w + gap / 2.0, y + pill_h / 2.0), 1.6, 1.6)
            p.setPen(_with_alpha(c["sidebarText"], 228))
            p.setFont(detail_font)
            p.drawText(QRectF(dx, y + 3.0, max(0.0, x + pill_w - dx - 12.0), pill_h - 6.0), Qt.AlignLeft | Qt.AlignVCenter, detail)
        p.end()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.update()
