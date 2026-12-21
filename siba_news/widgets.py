"""Reusable UI building blocks."""
from __future__ import annotations

from PySide6.QtCore import (Property, QEasingCurve, QPoint, QPropertyAnimation, QRectF, QSize, Qt, QTimer, Signal)
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (QAbstractButton, QApplication, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSizePolicy, QSpinBox, QVBoxLayout, QWidget)

from . import icons
from .config import platform_label
from .formatting import fmt_datetime, fmt_short_date, relative_time, truncate
from .image_cache import ImageLabel
from .theme import palette, scaled_weight


def label(text: str = "", object_name: str = "", wrap: bool = False, color: str | None = None, size: int | None = None, weight: int | None = None) -> QLabel:
    lb = QLabel(text)
    if object_name:
        lb.setObjectName(object_name)
    lb.setWordWrap(wrap)
    lb.setTextInteractionFlags(Qt.NoTextInteraction)
    if color or size or weight:
        styles = []
        if color:
            styles.append(f"color:{color};")
        if size:
            styles.append(f"font-size:{size}px;")
        if weight:
            styles.append(f"font-weight:{scaled_weight(weight)};")
        lb.setStyleSheet("".join(styles))
    return lb


def clear_layout(layout):
    while layout.count():
        item = layout.takeAt(0)
        w = item.widget()
        if w is not None:
            # Detach immediately: deleteLater alone leaves the old widget painted
            # underneath newly built cards until the next deferred-delete pass.
            w.hide()
            w.setParent(None)
            w.deleteLater()
        elif item.layout() is not None:
            clear_layout(item.layout())


def hline() -> QFrame:
    f = QFrame()
    f.setObjectName("Divider")
    f.setFixedHeight(1)
    return f


def tag(text: str, tone: str = "") -> QLabel:
    lb = QLabel(text)
    lb.setObjectName("Tag")
    lb.setProperty("tone", tone)
    lb.setAlignment(Qt.AlignCenter)
    lb.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
    return lb


def set_tag(lb: QLabel, text: str, tone: str = ""):
    lb.setText(text)
    lb.setProperty("tone", tone)
    lb.style().unpolish(lb)
    lb.style().polish(lb)
    lb.update()


class IconChip(QLabel):
    def __init__(self, icon_name: str, tone: str = "accent", size: int = 40, parent=None):
        super().__init__(parent)
        self.setObjectName("IconChip")
        self.setProperty("tone", tone)
        self.setFixedSize(size, size)
        self.setAlignment(Qt.AlignCenter)
        c = palette(QApplication.instance().property("sibaTheme") or "light")
        color = {"violet": c["violet"], "gold": c["gold"], "success": c["success"], "teal": c["teal"], "danger": c["danger"], "info": c["info"]}.get(tone, c["accentText"])
        self.setPixmap(icons.pixmap(icon_name, color, int(size * 0.5)))


def icon_button(icon_name: str, tooltip: str = "", color: str | None = None, size: int = 34, icon_size: int = 18, object_name: str = "ToolButton") -> QPushButton:
    c = palette(QApplication.instance().property("sibaTheme") or "light")
    b = QPushButton()
    b.setObjectName(object_name)
    b.setIcon(icons.icon(icon_name, color or c["muted"], icon_size))
    b.setIconSize(QSize(icon_size, icon_size))
    b.setFixedSize(size, size)
    b.setCursor(Qt.PointingHandCursor)
    if tooltip:
        b.setToolTip(tooltip)
    return b


class ToggleSwitch(QAbstractButton):
    def __init__(self, checked: bool = False, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(checked)
        self.setFixedSize(44, 24)
        self.setCursor(Qt.PointingHandCursor)
        self._offset = 1.0 if checked else 0.0
        self._anim = QPropertyAnimation(self, b"offset", self)
        self._anim.setDuration(140)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self.toggled.connect(self._animate)

    def _get_offset(self):
        return self._offset

    def _set_offset(self, v):
        self._offset = float(v)
        self.update()

    offset = Property(float, _get_offset, _set_offset)

    def _animate(self, checked: bool):
        self._anim.stop()
        self._anim.setStartValue(self._offset)
        self._anim.setEndValue(1.0 if checked else 0.0)
        self._anim.start()

    def sizeHint(self):
        return QSize(44, 24)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        c = palette(QApplication.instance().property("sibaTheme") or "light")
        w, h = self.width(), self.height()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(c["accent"] if self.isChecked() else c["borderStrong"]))
        p.drawRoundedRect(QRectF(0, 0, w, h), h / 2, h / 2)
        if self.hasFocus():
            p.setBrush(Qt.NoBrush)
            p.setPen(QColor(c["accent"]))
            p.drawRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), h / 2, h / 2)
        x = 3 + self._offset * (w - h)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#FFFFFF"))
        p.drawEllipse(QRectF(x, 3, h - 6, h - 6))
        p.end()


class SegmentedControl(QFrame):
    changed = Signal(str)

    def __init__(self, options: list[tuple[str, str]], current: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("Segmented")
        self.buttons: dict[str, QPushButton] = {}
        lay = QHBoxLayout(self)
        lay.setContentsMargins(3, 3, 3, 3)
        lay.setSpacing(2)
        self._current = current or (options[0][0] if options else "")
        for key, text in options:
            b = QPushButton(text)
            b.setObjectName("SegButton")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setChecked(key == self._current)
            b.clicked.connect(lambda checked=False, k=key: self.set_value(k, emit=True))
            lay.addWidget(b)
            self.buttons[key] = b

    def value(self) -> str:
        return self._current

    def set_value(self, key: str, emit: bool = False):
        if key not in self.buttons:
            return
        self._current = key
        for k, b in self.buttons.items():
            b.setChecked(k == key)
        if emit:
            self.changed.emit(key)


class SearchBox(QLineEdit):
    searchChanged = Signal(str)

    def __init__(self, placeholder: str = "搜索…", parent=None):
        super().__init__(parent)
        self.setPlaceholderText(placeholder)
        self.setClearButtonEnabled(True)
        c = palette(QApplication.instance().property("sibaTheme") or "light")
        self.addAction(icons.icon("search", c["muted"], 17), QLineEdit.LeadingPosition)
        self.setMinimumHeight(38)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(230)
        self._timer.timeout.connect(lambda: self.searchChanged.emit(self.text().strip()))
        self.textChanged.connect(lambda _: self._timer.start())

    def set_keyword(self, text: str):
        """Set a query chosen by the app without echoing a debounced user edit."""
        self._timer.stop()
        self.blockSignals(True)
        self.setText(str(text or ""))
        self.blockSignals(False)


class ChipButton(QPushButton):
    def __init__(self, text: str, key: str = "", parent=None):
        super().__init__(text, parent)
        self.setObjectName("ChipButton")
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.key = key or text


class Banner(QFrame):
    def __init__(self, text: str = "", kind: str = "info", parent=None):
        super().__init__(parent)
        self.kind = kind
        self._lay = QHBoxLayout(self)
        self._lay.setContentsMargins(12, 9, 12, 9)
        self._lay.setSpacing(8)
        self._icon = QLabel()
        self._text = label(text, "", wrap=True)
        self._lay.addWidget(self._icon, 0, Qt.AlignTop)
        self._lay.addWidget(self._text, 1)
        self.set_message(text, kind)

    def set_message(self, text: str, kind: str | None = None):
        kind = kind or self.kind
        self.kind = kind
        c = palette(QApplication.instance().property("sibaTheme") or "light")
        spec = {"info": ("SoftBanner", "SoftBannerText", "info", c["accentText"]), "warn": ("WarnBanner", "WarnBannerText", "alert", c["warning"]), "success": ("SuccessBanner", "SuccessBannerText", "check", c["success"]), "danger": ("DangerBanner", "DangerBannerText", "alert", c["danger"])}[kind]
        self.setObjectName(spec[0])
        self._text.setObjectName(spec[1])
        self._icon.setPixmap(icons.pixmap(spec[2], spec[3], 16))
        self._text.setText(text)
        self.setVisible(bool(text))
        for w in (self, self._text, self._icon):
            w.style().unpolish(w)
            w.style().polish(w)
        self.update()


class StatCard(QFrame):
    def __init__(self, title: str, value: str, hint: str, icon_name: str, tone: str = "accent", parent=None):
        super().__init__(parent)
        self.setObjectName("StatCard")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(12)
        lay.addWidget(IconChip(icon_name, tone, 42), 0, Qt.AlignVCenter)
        col = QVBoxLayout()
        col.setSpacing(1)
        self.title = label(title, "StatLabel")
        self.value = label(value, "StatValue")
        self.hint = label(hint, "StatHint")
        col.addWidget(self.title)
        col.addWidget(self.value)
        col.addWidget(self.hint)
        lay.addLayout(col, 1)

    def update_value(self, value: str, hint: str | None = None):
        self.value.setText(value)
        if hint is not None:
            self.hint.setText(hint)


class EmptyState(QFrame):
    def __init__(self, title: str, description: str = "", icon_name: str = "search", parent=None, description_width: int | None = None):
        super().__init__(parent)
        self.setObjectName("EmptyState")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 38, 24, 38)
        lay.setSpacing(10)
        lay.setAlignment(Qt.AlignCenter)
        chip = IconChip(icon_name, "accent", 58)
        lay.addWidget(chip, 0, Qt.AlignHCenter)
        t = label(title, "EmptyTitle")
        t.setAlignment(Qt.AlignCenter)
        lay.addWidget(t)
        d = label(description, "Muted", wrap=True)
        d.setAlignment(Qt.AlignCenter)
        if description_width:
            # In roomy grid pages QLabel's wrapped sizeHint underestimates its
            # width and breaks the copy into a narrow, clipped column. Callers
            # with enough room can pin a readable measure explicitly.
            d.setFixedWidth(int(description_width))
        else:
            d.setMaximumWidth(420)
        lay.addWidget(d, 0, Qt.AlignHCenter)


class PageJumpControl(QWidget):
    """Compact, keyboard-friendly page picker for long result lists.

    Emits a 1-based page number only when the user presses Enter or clicks
    “跳转”; changing pages through prev/next merely updates the displayed value.
    """

    jumpRequested = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("PageJumpControl")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 0, 0, 0)
        lay.setSpacing(6)
        lay.addWidget(label("跳至", "Muted"))
        self.spin = QSpinBox()
        self.spin.setObjectName("PageJumpSpin")
        self.spin.setAccessibleName("要跳转的页码")
        self.spin.setAlignment(Qt.AlignCenter)
        self.spin.setFixedWidth(78)
        self.spin.setMinimumHeight(36)
        self.spin.setRange(1, 1)
        self.spin.setValue(1)
        lay.addWidget(self.spin)
        lay.addWidget(label("页", "Muted"))
        self.jump_btn = QPushButton("跳转")
        self.jump_btn.setObjectName("SecondaryButton")
        self.jump_btn.setAccessibleName("跳转到指定页")
        self.jump_btn.setCursor(Qt.PointingHandCursor)
        self.jump_btn.clicked.connect(self._emit_jump)
        lay.addWidget(self.jump_btn)
        self.spin.lineEdit().returnPressed.connect(self._emit_jump)
        self.set_pagination(1, 1)

    def set_pagination(self, current_page: int, total_pages: int):
        """Sync the 1-based display with the list, enabling only for 2+ pages."""
        total_pages = max(1, int(total_pages))
        current_page = max(1, min(total_pages, int(current_page)))
        self.spin.setRange(1, total_pages)
        self.spin.setValue(current_page)
        enabled = total_pages > 1
        self.spin.setEnabled(enabled)
        self.jump_btn.setEnabled(enabled)
        tip = f"输入 1–{total_pages} 的页码，按回车或点击「跳转」" if enabled else "当前结果只有一页"
        self.spin.setToolTip(tip)
        self.jump_btn.setToolTip(tip)

    def _emit_jump(self):
        if self.jump_btn.isEnabled():
            self.jumpRequested.emit(int(self.spin.value()))


class Toast(QFrame):
    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setObjectName("Toast")
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 10, 16, 10)
        lay.setSpacing(8)
        self._icon = QLabel()
        self._text = label("", "ToastText")
        lay.addWidget(self._icon)
        lay.addWidget(self._text)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)
        self.hide()

    def show_message(self, text: str, kind: str = "success", duration: int = 3200):
        icon_name = {"success": "check", "error": "alert", "warning": "alert", "info": "info"}.get(kind, "info")
        color = {"success": "#7CE3B6", "error": "#FF9AA2", "warning": "#FFD27D", "info": "#FFB3CE"}.get(kind, "#FFB3CE")
        self._icon.setPixmap(icons.pixmap(icon_name, color, 17))
        self._text.setText(text)
        self.adjustSize()
        self.reposition()
        self.raise_()
        self.show()
        self._timer.start(duration)

    def reposition(self):
        parent = self.parentWidget()
        if parent:
            x = (parent.width() - self.width()) // 2
            y = parent.height() - self.height() - 28
            self.move(max(12, x), max(12, y))


def make_banner(text: str, kind: str = "info") -> Banner:
    return Banner(text, kind)


class NewsCard(QFrame):
    clicked = Signal(int)
    favoriteClicked = Signal(int, bool)
    linkRequested = Signal(str)
    copyRequested = Signal(str, str)

    def __init__(self, news: dict, members: list[dict], c: dict, parent=None):
        super().__init__(parent)
        self.news = news
        self.setObjectName("NewsCard")
        # Cards have a measured, content-sized height. Preferred/Expanding here
        # lets QGridLayout stretch a lone result row to fill the whole viewport.
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setCursor(Qt.PointingHandCursor)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 12, 16, 11)
        outer.setSpacing(6)

        top = QHBoxLayout()
        top.setSpacing(5)
        tone = {"bilibili": "accent", "douyin": "violet", "weibo": "gold", "toutiao": "danger", "news": "teal", "official": "accent"}.get(news.get("platform"), "info")
        top.addWidget(tag(news.get("platform_label") or platform_label(news.get("platform")), tone))
        if news.get("is_seed"):
            top.addWidget(tag("离线快照", "outline"))
        if news.get("has_ambiguous"):
            t = tag("含同名待确认", "danger")
            t.setToolTip("文本中出现了可能重名的成员，请打开详情查看核对提示")
            top.addWidget(t)
        author = news.get("author") or news.get("source_name") or ""
        meta_parts = [p for p in [author, relative_time(news.get("published_at"))] if p]
        meta = label(" · ".join(meta_parts), "Muted")
        meta.setToolTip(f"来源：{author or '未注明'} ｜ 发布时间：{fmt_datetime(news.get('published_at'))}")
        top.addWidget(meta)
        top.addStretch(1)
        heat = QFrame()
        heat.setObjectName("SubtleCard")
        hl = QHBoxLayout(heat)
        hl.setContentsMargins(8, 3, 8, 3)
        hl.setSpacing(3)
        fl = QLabel()
        fl.setPixmap(icons.pixmap("flame", c["gold"], 13))
        hl.addWidget(fl)
        hv = label(f"{float(news.get('heat') or 0):.1f}", "", color=c["warning"], size=12, weight=700)
        hv.setToolTip("综合热度：由发布时效、来源权重、成员关联等本地计算，仅用于站内排序")
        hl.addWidget(hv)
        top.addWidget(heat)
        self.fav_btn = QPushButton()
        self.fav_btn.setObjectName("ToolButton")
        self.fav_btn.setFixedSize(28, 28)
        self.fav_btn.setCursor(Qt.PointingHandCursor)
        self.fav_btn.setCheckable(True)
        self.fav_btn.setChecked(bool(news.get("is_favorite")))
        self._set_fav_icon(c)
        self.fav_btn.setToolTip("取消收藏" if news.get("is_favorite") else "收藏这条资讯")
        self.fav_btn.clicked.connect(self._on_fav)
        top.addWidget(self.fav_btn)
        outer.addLayout(top)

        body = QHBoxLayout()
        body.setSpacing(15)
        left = QVBoxLayout()
        left.setSpacing(5)
        has_image = bool(news.get("image_url"))
        full_title = news.get("title") or "（无标题）"
        # Compact previews: two lines at the supported window widths, even with
        # the largest font setting and a thumbnail. Full text remains in tooltip
        # and the detail dialog.
        title = label(truncate(full_title, 36 if has_image else 46), "CardTitle", wrap=True)
        title.setTextInteractionFlags(Qt.NoTextInteraction)
        title.setToolTip(full_title)
        left.addWidget(title)
        summary_text = news.get("summary") or ""
        if summary_text:
            summ = label(truncate(summary_text, 50 if has_image else 80), "", wrap=True, color=c["muted"], size=13)
            summ.setToolTip(summary_text)
            left.addWidget(summ)
        if members:
            mrow = QHBoxLayout()
            mrow.setSpacing(6)
            for m in members[:4]:
                amb = bool(m.get("ambiguous"))
                mt = tag(("?" if amb else "@") + m["name"], "gold" if amb else "accent")
                mt.setToolTip(("同名待确认：" if amb else "关联成员：") + f"{m['name']} · {m.get('division', '')} {m.get('team', '')}（{m.get('status', '')}）")
                mrow.addWidget(mt)
            if len(members) > 4:
                mrow.addWidget(tag(f"+{len(members) - 4}", "outline"))
            mrow.addStretch(1)
            left.addLayout(mrow)
        # Keep the action footer anchored to the bottom of the card's measured
        # height; any small difference between cards in the same row sits here.
        left.addStretch(1)
        bottom = QHBoxLayout()
        bottom.setSpacing(4)
        read = QPushButton("查看详情与 AI 转写")
        read.setObjectName("LinkButton")
        read.setCursor(Qt.PointingHandCursor)
        read.clicked.connect(lambda: self.clicked.emit(int(news["id"])))
        self.read_btn = read
        bottom.addWidget(read)
        bottom.addWidget(label("→", "", color=c["link"], weight=700))
        bottom.addStretch(1)
        orig = icon_button("external", "在浏览器中打开原文链接", c["muted"], 30, 16)
        orig.clicked.connect(lambda: self.linkRequested.emit(news.get("url") or ""))
        bottom.addWidget(orig)
        cp = icon_button("copy", "复制原文链接", c["muted"], 30, 16)
        cp.clicked.connect(lambda: self.copyRequested.emit(news.get("url") or "", "原文链接已复制到剪贴板"))
        bottom.addWidget(cp)
        left.addLayout(bottom)
        body.addLayout(left, 1)
        if has_image:
            img = ImageLabel(placeholder=news.get("title") or "资讯配图", radius=12)
            img.setFixedSize(176, 112)
            img.set_image(news.get("image_url") or "", "", news.get("title") or "")
            body.addWidget(img, 0, Qt.AlignTop)
        outer.addLayout(body)

    def _set_fav_icon(self, c: dict):
        checked = self.fav_btn.isChecked()
        self.fav_btn.setIcon(icons.icon("heart", c["accent"] if checked else c["muted"], 19))
        self.fav_btn.setIconSize(QSize(19, 19))

    def _on_fav(self):
        checked = self.fav_btn.isChecked()
        self.fav_btn.setToolTip("取消收藏" if checked else "收藏这条资讯")
        self._set_fav_icon(palette(QApplication.instance().property("sibaTheme") or "light"))
        self.favoriteClicked.emit(int(self.news["id"]), checked)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit(int(self.news["id"]))
        super().mouseReleaseEvent(event)
