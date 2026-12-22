"""Gallery with full-screen preview and the AI newsroom page."""
from __future__ import annotations

import time
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFrame,
    QGridLayout, QHBoxLayout, QLabel, QPlainTextEdit, QProgressBar, QPushButton,
    QScrollArea, QSizePolicy, QSpinBox, QStackedLayout, QTextBrowser, QVBoxLayout, QWidget,
)

from . import icons
from .ai_service import markdown_to_plain, resolve_provider_config, word_count
from .config import platform_label
from .dialog_chrome import FramelessDialog
from .dialogs import AIHistoryDialog
from .formatting import fmt_datetime, relative_time, safe_filename, truncate
from .image_cache import ImageLabel, store
from .pages_core import ClickableFrame, TONE_BY_PLATFORM, page_header, theme_colors
from .security import decrypt_secret
from .tasks import AIGenerateWorker, PhotoDownloadWorker
from .widgets import (
    Banner, ChipButton, EmptyState, IconChip, PageJumpControl, SearchBox, ToggleSwitch, clear_layout,
    hline, icon_button, label, tag,
)


PHOTO_TONES = {"官方": "accent", "微博": "gold", "小红书": "danger", "Instagram": "violet", "抖音": "violet", "B站": "accent"}


def _photo_tone(source: str) -> str:
    for key, tone in PHOTO_TONES.items():
        if key.lower() in (source or "").lower():
            return tone
    return "teal"


def _stamp(ts, pattern: str) -> str:
    try:
        return datetime.fromtimestamp(int(ts or time.time())).strftime(pattern)
    except (TypeError, ValueError, OSError, OverflowError):
        return datetime.now().strftime(pattern)


def _photo_source_label(source: str) -> str:
    source = source or "未知来源"
    if "官网" in source:
        return "官方公式照"
    return truncate(source.replace("官方", "").strip() or source, 12)


class PhotoCard(ClickableFrame):
    downloadRequested = Signal(int)

    def __init__(self, photo: dict, c: dict, parent=None):
        super().__init__("Card", parent)
        self.photo = photo
        self.c = c
        self.setMinimumWidth(210)
        self.setMaximumWidth(460)
        self.setMinimumHeight(292)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(7)
        img = ImageLabel(photo.get("title") or photo.get("member_name") or "丝芭图集", 12)
        img.setFixedHeight(170)
        img.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        img.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        img.set_image(photo.get("url") or "", photo.get("cached_path") or "", photo.get("title") or "", 620)
        self.image = img
        lay.addWidget(img)
        title = label(truncate(photo.get("title") or "未命名图片", 25), "", wrap=False, size=13, weight=700)
        title.setToolTip(photo.get("title") or "")
        lay.addWidget(title)
        who = photo.get("member_name") or "未关联成员"
        meta = QHBoxLayout()
        meta.setSpacing(6)
        meta.addWidget(label(who, "Muted", size=12))
        meta.addStretch(1)
        meta.addWidget(tag(_photo_source_label(photo.get("source") or ""), _photo_tone(photo.get("source") or "")))
        lay.addLayout(meta)
        foot = QHBoxLayout()
        foot.setSpacing(4)
        foot.addWidget(label(_stamp(photo.get("published_at"), "%Y-%m-%d") if photo.get("published_at") else "日期未知", "Faint", size=11))
        foot.addStretch(1)
        dl = icon_button("download", "下载这张图片", c["muted"], 30, 16)
        dl.setObjectName("CardDownload")
        dl.clicked.connect(lambda: self.downloadRequested.emit(int(photo["id"])))
        foot.addWidget(dl)
        lay.addLayout(foot)


class _ZoomView(QWidget):
    """Fits the original image; wheel / double-click / buttons zoom around the centre."""

    def __init__(self, c: dict, parent=None):
        super().__init__(parent)
        self.c = c
        self.pm: QPixmap | None = None
        self.error = ""
        self.zoom = 1.0
        self.pan = QPointF(0, 0)
        self._dragging = False
        self._drag_from = QPointF()
        self._drag_pan = QPointF()
        self.setMinimumSize(420, 360)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMouseTracking(True)

    def set_image(self, url: str, cached: str = "", title: str = ""):
        self.pm = None
        self.error = ""
        self._reset_view()
        if not (url or cached):
            self.error = "没有可显示的图片"
            self.update()
            return
        self.repaint()

        def done(pm):
            try:
                if pm is None or pm.isNull():
                    self.error = "图片暂时无法加载，可稍后重试或打开原文查看"
                    self.pm = None
                else:
                    self.pm = pm
                    self._reset_view()
            finally:
                self.update()

        store().request(url, cached, done, 0)

    def _reset_view(self):
        self.zoom = 1.0
        self.pan = QPointF(0, 0)

    def reset_view(self):
        self._reset_view()
        self.update()

    def _base_scale(self) -> float:
        if self.pm is None or self.pm.isNull():
            return 1.0
        return min((self.width() - 20) / max(1, self.pm.width()), (self.height() - 20) / max(1, self.pm.height()))

    def _set_zoom(self, value: float, anchor: QPointF | None = None):
        value = max(1.0, min(6.0, value))
        if self.pm is None:
            return
        old = self.zoom
        if anchor is not None and old > 0:
            center = QPointF(self.width() / 2, self.height() / 2)
            rel = anchor - center
            ratio = value / old
            self.pan = QPointF((self.pan.x() + rel.x()) * ratio - rel.x(), (self.pan.y() + rel.y()) * ratio - rel.y())
        if value == 1.0:
            self.pan = QPointF(0, 0)
        self.zoom = value
        self._clamp_pan()
        self.update()

    def zoom_by(self, factor: float):
        self._set_zoom(self.zoom * factor)

    def _clamp_pan(self):
        if self.pm is None:
            return
        dw = max(0.0, self.pm.width() * self._base_scale() * self.zoom - (self.width() - 20)) / 2
        dh = max(0.0, self.pm.height() * self._base_scale() * self.zoom - (self.height() - 20)) / 2
        self.pan = QPointF(max(-dw, min(dw, self.pan.x())), max(-dh, min(dh, self.pan.y())))

    def resizeEvent(self, event):
        self._clamp_pan()
        super().resizeEvent(event)

    def wheelEvent(self, event):
        if self.pm is not None:
            self._set_zoom(self.zoom * (1.16 if event.angleDelta().y() > 0 else 1 / 1.16), event.position())
            event.accept()

    def mouseDoubleClickEvent(self, event):
        if self.zoom > 1.01:
            self.reset_view()
        else:
            self._set_zoom(2.0, event.position())

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self.zoom > 1.01:
            self._dragging = True
            self._drag_from = event.position()
            self._drag_pan = QPointF(self.pan)
            self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, event):
        if self._dragging:
            self.pan = self._drag_pan + (event.position() - self._drag_from)
            self._clamp_pan()
            self.update()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._dragging = False
            self.unsetCursor()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        r = QRectF(self.rect())
        p.fillRect(r, QColor(self.c["cardAlt"]))
        if self.pm is not None and not self.pm.isNull():
            w, h = self.pm.width(), self.pm.height()
            scale = self._base_scale() * self.zoom
            dw, dh = w * scale, h * scale
            dx = (self.width() - dw) / 2 + self.pan.x()
            dy = (self.height() - dh) / 2 + self.pan.y()
            p.drawPixmap(QRectF(dx, dy, dw, dh), self.pm, QRectF(0, 0, w, h))
        else:
            p.setPen(QColor(self.c["muted"]))
            f = p.font()
            f.setPixelSize(14)
            p.setFont(f)
            p.drawText(r.adjusted(30, 30, -30, -30), Qt.AlignCenter | Qt.TextWordWrap, self.error or "正在加载原图…")
        p.end()


class ImagePreviewDialog(FramelessDialog):
    """Large preview with previous / next, zoom, original link and one-click download."""

    def __init__(self, db, photo_id: int, parent=None, member_id: int = 0, source: str = "", search: str = ""):
        super().__init__(parent)
        self.db = db
        self.c = theme_colors()
        self.context = {"member_id": member_id, "source": source, "search": search}
        self.rows = db.query_photos(member_id, source, search, limit=500) if any([member_id, source, search]) else []
        self.worker: PhotoDownloadWorker | None = None
        self.setWindowTitle("图片预览")
        self.setModal(True)
        self.resize(1240, 850)
        self.setMinimumSize(1000, 680)
        root = QVBoxLayout(self.surface)
        root.setContentsMargins(22, 16, 22, 16)
        root.setSpacing(10)
        head = QHBoxLayout()
        head.setSpacing(8)
        chip = IconChip("image", "accent", 40)
        head.addWidget(chip)
        self.head_title = label("图片预览", "SectionTitle")
        head.addWidget(self.head_title)
        self.counter = label("", "Muted")
        head.addWidget(self.counter)
        head.addStretch(1)
        self.zoom_label = label("适应窗口", "Muted")
        head.addWidget(self.zoom_label)
        zo = icon_button("minus", "缩小（滚轮）", self.c["muted"], 32, 16)
        zo.clicked.connect(lambda: self.view.zoom_by(1 / 1.25))
        zi = icon_button("plus", "放大（滚轮 / 双击）", self.c["muted"], 32, 16)
        zi.clicked.connect(lambda: self.view.zoom_by(1.25))
        fit = QPushButton("适应窗口")
        fit.setObjectName("SecondaryButton")
        fit.setCursor(Qt.PointingHandCursor)
        fit.clicked.connect(self._fit)
        head.addWidget(zo)
        head.addWidget(zi)
        head.addWidget(fit)
        close = icon_button("x", "关闭 (Esc)", self.c["muted"], 34, 18)
        close.clicked.connect(self.accept)
        head.addWidget(close)
        root.addLayout(head)

        body = QHBoxLayout()
        body.setSpacing(10)
        self.prev_btn = icon_button("chevron-left", "上一张 (←)", self.c["text2"], 42, 23)
        self.prev_btn.setStyleSheet("QPushButton{background:%s;border:1px solid %s;border-radius:21px;} QPushButton:hover{border-color:%s;color:%s;}" % (self.c["card"], self.c["border"], self.c["accent"], self.c["accentText"]))
        self.prev_btn.clicked.connect(lambda: self._step(-1))
        body.addWidget(self.prev_btn, 0, Qt.AlignVCenter)
        frame = QFrame()
        frame.setObjectName("Card")
        fl = QVBoxLayout(frame)
        fl.setContentsMargins(6, 6, 6, 6)
        self.view = _ZoomView(self.c)
        fl.addWidget(self.view)
        body.addWidget(frame, 1)
        self.next_btn = icon_button("chevron-right", "下一张 (→)", self.c["text2"], 42, 23)
        self.next_btn.setStyleSheet(self.prev_btn.styleSheet())
        self.next_btn.clicked.connect(lambda: self._step(1))
        body.addWidget(self.next_btn, 0, Qt.AlignVCenter)

        side = QFrame()
        side.setObjectName("Card")
        side.setFixedWidth(296)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(18, 18, 18, 16)
        sl.setSpacing(10)
        self.side_source = tag("", "accent")
        sr = QHBoxLayout()
        sr.addWidget(self.side_source)
        sr.addStretch(1)
        sl.addLayout(sr)
        self.side_title = label("", "", wrap=True, size=18, weight=800)
        self.side_title.setTextInteractionFlags(Qt.TextSelectableByMouse)
        sl.addWidget(self.side_title)
        self.side_meta = label("", "Muted", wrap=True)
        sl.addWidget(self.side_meta)
        sl.addWidget(hline())
        tip_title = label("浏览提示", "SectionTitle")
        sl.addWidget(tip_title)
        sl.addWidget(label("← / → 切换相邻图片\n滚轮或双击放大，放大后可拖动\n按 Esc 关闭预览", "Muted", wrap=True, size=12))
        sl.addStretch(1)
        self.banner = Banner("", "success")
        self.banner.hide()
        sl.addWidget(self.banner)
        self.download_btn = QPushButton("  下载这张图片")
        self.download_btn.setObjectName("PrimaryButton")
        self.download_btn.setIcon(icons.icon("download", self.c["onAccent"], 17))
        self.download_btn.setCursor(Qt.PointingHandCursor)
        self.download_btn.setMinimumHeight(40)
        self.download_btn.clicked.connect(self._download)
        sl.addWidget(self.download_btn)
        src_btn = QPushButton("  打开原文链接")
        src_btn.setObjectName("SecondaryButton")
        src_btn.setIcon(icons.icon("external", self.c["text2"], 16))
        src_btn.setCursor(Qt.PointingHandCursor)
        src_btn.clicked.connect(self._open_source)
        sl.addWidget(src_btn)
        copyright_note = label("图片版权归原平台及创作者所有。仅供个人收藏与浏览，请勿用于商业传播。", "Faint", wrap=True, size=11)
        sl.addWidget(copyright_note)
        body.addWidget(side)
        root.addLayout(body, 1)

        self.ids: list[int] = [int(r["id"]) for r in self.rows]
        if int(photo_id) not in self.ids:
            self.ids.insert(0, int(photo_id))
        self.index = self.ids.index(int(photo_id))
        self.current: dict | None = None
        self._show_current()

    def _step(self, delta: int):
        if len(self.ids) <= 1:
            return
        self.index = (self.index + delta) % len(self.ids)
        self._show_current()

    def _show_current(self):
        if not self.ids:
            return
        self.current = self.db.get_photo(self.ids[self.index])
        if not self.current:
            return
        photo = self.current
        self.counter.setText(f"{self.index + 1} / {len(self.ids)}")
        self.prev_btn.setEnabled(len(self.ids) > 1)
        self.next_btn.setEnabled(len(self.ids) > 1)
        self.side_source.setText(_photo_source_label(photo.get("source") or "未知来源"))
        self._retag(self.side_source, _photo_tone(photo.get("source") or ""))
        self.side_title.setText(photo.get("title") or "未命名图片")
        who = photo.get("member_name") or "未关联成员"
        team = " ".join(x for x in [photo.get("member_division") or "", photo.get("member_team") or ""] if x)
        meta_lines = [f"关联成员：{who}" + (f" · {team}" if team else ""), f"来源：{photo.get('source') or '未知来源'}"]
        if photo.get("published_at"):
            meta_lines.append(f"发布时间：{fmt_datetime(photo.get('published_at'))}")
        self.side_meta.setText("\n".join(meta_lines))
        self.head_title.setText(truncate(photo.get("title") or "图片预览", 34))
        self.zoom_label.setText("适应窗口")
        self.view.set_image(photo.get("url") or "", photo.get("cached_path") or "", photo.get("title") or "")
        self.banner.hide()
        self.download_btn.setEnabled(self.worker is None or not self.worker.isRunning())

    def _retag(self, lb: QLabel, tone: str):
        from .widgets import set_tag

        set_tag(lb, lb.text(), tone)

    def _fit(self):
        self.view.reset_view()
        self.zoom_label.setText("适应窗口")

    def _open_source(self):
        url = (self.current or {}).get("source_url") or ""
        if url:
            QDesktopServices.openUrl(QUrl(url))
        else:
            self.banner.set_message("这条图片没有记录原文链接。", "info")

    def _download(self):
        if not self.current or (self.worker is not None and self.worker.isRunning()):
            return
        self.download_btn.setEnabled(False)
        self.download_btn.setText("  正在下载…")
        self.banner.hide()
        self.worker = PhotoDownloadWorker(self.db, [self.current], self)
        self.worker.done.connect(self._on_download_done)
        self.worker.start()

    def _on_download_done(self, result: dict):
        if not self.isVisible():
            return
        self.download_btn.setEnabled(True)
        self.download_btn.setText("  重新下载这张图片")
        if result.get("saved"):
            msg = f"已保存到 {result.get('dir') or ''}"
            self.banner.set_message(msg, "success")
        else:
            msg = "；".join(result.get("errors") or ["下载失败，请稍后重试。"])
            self.banner.set_message("下载失败：" + msg, "danger")
        self.banner.show()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Left:
            self._step(-1)
        elif event.key() == Qt.Key_Right:
            self._step(1)
        elif event.key() in (Qt.Key_Escape,):
            self.reject()
        elif event.key() in (Qt.Key_Plus, Qt.Key_Equal):
            self.view.zoom_by(1.25)
        elif event.key() == Qt.Key_Minus:
            self.view.zoom_by(1 / 1.25)
        elif event.key() == Qt.Key_0:
            self._fit()
        else:
            super().keyPressEvent(event)

    def closeEvent(self, event):
        if self.worker is not None and self.worker.isRunning():
            # Let the download finish; the worker is parented to this dialog.
            self.worker.wait(1500)
        super().closeEvent(event)


class GalleryPage(QWidget):
    def __init__(self, shell, parent=None):
        super().__init__(parent)
        self.shell = shell
        self.db = shell.db
        self.c = theme_colors()
        self.page = 0
        self.page_size = 12
        self.total = 0
        self.rows: list[dict] = []
        self.cards: list[PhotoCard] = []
        self.source = ""
        self.member_id = 0
        self._archive_member_name = ""
        self._archive_origin = ""
        self.worker: PhotoDownloadWorker | None = None
        self.last_dir = self.db.get_setting("download_dir", "")
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 18)
        root.setSpacing(12)
        right = QHBoxLayout()
        right.setSpacing(8)
        self.folder_btn = QPushButton("  下载目录")
        self.folder_btn.setObjectName("SecondaryButton")
        self.folder_btn.setIcon(icons.icon("folder", self.c["text2"], 16))
        self.folder_btn.setCursor(Qt.PointingHandCursor)
        self.folder_btn.clicked.connect(self._open_download_dir)
        right.addWidget(self.folder_btn)
        self.download_all_btn = QPushButton("  下载当前筛选")
        self.download_all_btn.setObjectName("PrimaryButton")
        self.download_all_btn.setIcon(icons.icon("download", self.c["onAccent"], 16))
        self.download_all_btn.setCursor(Qt.PointingHandCursor)
        self.download_all_btn.setToolTip("按当前成员、来源与搜索条件批量下载全部匹配图片")
        self.download_all_btn.clicked.connect(self._download_all)
        right.addWidget(self.download_all_btn)
        root.addWidget(page_header("丝芭图集", "舞台、公演与成员风采，一处收藏；图片版权归原平台及创作者所有。", right))

        top = QHBoxLayout()
        top.setSpacing(8)
        self.search = SearchBox("搜索图片标题、成员或来源…")
        self.search.setMinimumWidth(300)
        self.search.searchChanged.connect(self._on_search)
        top.addWidget(self.search, 1)
        self.member_combo = QComboBox()
        self.member_combo.setMinimumWidth(190)
        self.member_combo.setMaximumWidth(250)
        self.member_combo.setMinimumHeight(38)
        self.member_combo.setToolTip("按成员筛选，可一键下载该成员的全部图片")
        top.addWidget(self.member_combo)
        root.addLayout(top)

        chips = QHBoxLayout()
        chips.setSpacing(6)
        chips.addWidget(label("来源", "Faint"))
        self.source_buttons: dict[str, QPushButton] = {}
        self.chip_host = QWidget()
        self.chip_layout = QHBoxLayout(self.chip_host)
        self.chip_layout.setContentsMargins(0, 0, 0, 0)
        self.chip_layout.setSpacing(6)
        chips.addWidget(self.chip_host)
        chips.addStretch(1)
        root.addLayout(chips)

        info = QHBoxLayout()
        self.result_label = label("", "Muted")
        info.addWidget(self.result_label)
        info.addStretch(1)
        info.addWidget(label("个人收藏 · 请尊重原作者版权", "Faint"))
        root.addLayout(info)
        self.banner = Banner("", "info")
        self.banner.hide()
        root.addWidget(self.banner)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.host = QWidget()
        self.grid = QGridLayout(self.host)
        self.grid.setContentsMargins(0, 0, 6, 4)
        self.grid.setHorizontalSpacing(13)
        self.grid.setVerticalSpacing(13)
        self.grid.setAlignment(Qt.AlignTop)
        self.scroll.setWidget(self.host)
        root.addWidget(self.scroll, 1)

        foot = QHBoxLayout()
        foot.addStretch(1)
        self.prev_btn = QPushButton("←  上一页")
        self.prev_btn.setObjectName("SecondaryButton")
        self.prev_btn.setCursor(Qt.PointingHandCursor)
        self.prev_btn.clicked.connect(self._prev_page)
        self.page_label = label("", "Muted")
        self.next_btn = QPushButton("下一页  →")
        self.next_btn.setObjectName("SecondaryButton")
        self.next_btn.setCursor(Qt.PointingHandCursor)
        self.next_btn.clicked.connect(self._next_page)
        foot.addWidget(self.prev_btn)
        foot.addWidget(self.page_label)
        foot.addWidget(self.next_btn)
        self.page_jump = PageJumpControl()
        self.page_jump.jumpRequested.connect(self._jump_to_page)
        foot.addWidget(self.page_jump)
        foot.addStretch(1)
        root.addLayout(foot)
        self._populate_filters()
        self.refresh()

    def _populate_filters(self):
        self.member_combo.blockSignals(True)
        self.member_combo.clear()
        self.member_combo.addItem("全部成员", 0)
        try:
            rows = self.db.query("SELECT DISTINCT m.id, m.name FROM photos p JOIN members m ON m.id=p.member_id WHERE p.is_duplicate=0 ORDER BY m.name")
            for r in rows:
                self.member_combo.addItem(r["name"], int(r["id"]))
        except Exception:
            pass
        self.member_combo.blockSignals(False)
        self.member_combo.currentIndexChanged.connect(self._on_member_changed)
        self._build_source_chips()

    def _build_source_chips(self):
        clear_layout(self.chip_layout)
        self.source_buttons = {}
        options: list[tuple[str, str]] = [("", "全部")]
        has_official = bool(self.db.one("SELECT 1 AS x FROM photos WHERE is_duplicate=0 AND source LIKE '%官方%' LIMIT 1"))
        if has_official:
            options.append(("official", "官方公式照"))
        for src in self.db.photo_sources():
            if has_official and "官方" in src:
                continue
            options.append((src, truncate(src, 14)))
        if len(options) > 8:
            options = options[:8]
        for key, text in options:
            b = ChipButton(text, key)
            b.setChecked(key == self.source)
            b.clicked.connect(lambda checked=False, k=key: self._set_source(k))
            self.source_buttons[key] = b
            self.chip_layout.addWidget(b)

    def open_member(self, member_id: int) -> bool:
        """Focus the gallery on one member, clearing every other active filter.

        Called from the member detail's "查看全部". Returns False for an
        unknown or invalid member so the caller can stay on the current page.
        """
        try:
            member = self.db.get_member(int(member_id))
        except (TypeError, ValueError):
            member = None
        if not member:
            self.shell.toast("未找到该成员的图集", "info")
            return False
        canonical_id = int(member["id"])
        self._archive_member_name = ""
        self._archive_origin = ""
        self.search.set_keyword("")
        self.source = ""
        for key, button in self.source_buttons.items():
            button.setChecked(key == "")
        self.member_combo.blockSignals(True)
        idx = self.member_combo.findData(canonical_id)
        if idx < 0:
            # Members without any photos are not in the initial dropdown; add
            # a real entry so their (empty) gallery still names the person.
            self.member_combo.addItem(str(member.get("name") or f"成员 {canonical_id}"), canonical_id)
            idx = self.member_combo.findData(canonical_id)
        self.member_combo.setCurrentIndex(idx)
        self.member_combo.blockSignals(False)
        self.member_id = canonical_id
        self.page = 0
        self.banner.hide()
        self.refresh(reset_page=True)
        self.scroll.verticalScrollBar().setValue(0)
        self.scroll.horizontalScrollBar().setValue(0)
        return True

    def _open_archive_member(self, name: str, origin: str) -> bool:
        keyword = " ".join(str(name or "").split())
        if not keyword:
            return False
        self.member_combo.blockSignals(True)
        self.member_combo.setCurrentIndex(0)
        self.member_combo.blockSignals(False)
        self.member_id = 0
        self.source = ""
        for key, button in self.source_buttons.items():
            button.setChecked(key == "")
        self.search.set_keyword(keyword)
        self._archive_member_name = keyword
        self._archive_origin = origin
        self.page = 0
        self.banner.hide()
        self.refresh(reset_page=True)
        self.scroll.verticalScrollBar().setValue(0)
        self.scroll.horizontalScrollBar().setValue(0)
        return True

    def open_history_member(self, name: str) -> bool:
        """Search collected public photos for a member in the history archive."""
        return self._open_archive_member(name, "history")

    def open_cp_member(self, name: str) -> bool:
        """Search collected public photos for a person shown in a CP record."""
        return self._open_archive_member(name, "cp")

    def _on_search(self, _):
        self._archive_member_name = ""
        self._archive_origin = ""
        self.page = 0
        self.refresh()

    def _on_member_changed(self, _):
        self._archive_member_name = ""
        self._archive_origin = ""
        self.member_id = int(self.member_combo.currentData() or 0)
        self.page = 0
        self.refresh()

    def _set_source(self, key: str):
        self._archive_member_name = ""
        self._archive_origin = ""
        self.source = key
        for k, b in self.source_buttons.items():
            b.setChecked(k == key)
        self.page = 0
        self.refresh()

    def _prev_page(self):
        if self.page > 0:
            self.page -= 1
            self.refresh()
            self.scroll.verticalScrollBar().setValue(0)

    def _next_page(self):
        if (self.page + 1) * self.page_size < self.total:
            self.page += 1
            self.refresh()
            self.scroll.verticalScrollBar().setValue(0)

    def _jump_to_page(self, target: int):
        """Jump directly to a 1-based page, clamping stale or out-of-range input."""
        pages = max(1, (int(getattr(self, "total", 0)) + self.page_size - 1) // self.page_size)
        try:
            target = int(target)
        except (TypeError, ValueError):
            target = self.page + 1
        target = max(1, min(pages, target))
        self.page_jump.set_pagination(target, pages)
        self.page = target - 1
        self.refresh()
        self.scroll.verticalScrollBar().setValue(0)

    def refresh(self, reset_page: bool = False):
        if reset_page:
            self.page = 0
        search = self.search.text().strip()
        self.total = self.db.count_photos(self.member_id, self.source, search)
        pages = max(1, (self.total + self.page_size - 1) // self.page_size)
        if self.page >= pages:
            self.page = pages - 1
        self.rows = self.db.query_photos(self.member_id, self.source, search, limit=self.page_size, offset=self.page * self.page_size)
        clear_layout(self.grid)
        self.cards = []
        if not self.rows:
            if self._archive_member_name:
                if getattr(self, "_archive_origin", "history") == "cp":
                    empty = EmptyState(
                        f"已收录图集中暂未找到「{self._archive_member_name}」",
                        "已按成员姓名检索全部公开图集。CP 档案中的头像仅用于人物识别，不替代公开图集；后续同步的公开配图也会自动纳入检索。",
                        "image",
                        description_width=620,
                    )
                else:
                    empty = EmptyState(
                        f"暂未收录「{self._archive_member_name}」的相关图集",
                        "已按姓名检索全部公开图集。历史档案中的已核验肖像可在「历史成员」详情查看；后续同步的公开配图也会自动纳入检索。",
                        "image",
                        description_width=620,
                    )
            else:
                empty = EmptyState("还没有匹配的图片", "试试更换成员或来源；也可以在首页点击「同步最新热点」获取公开资讯配图。", "image")
            self.grid.addWidget(empty, 0, 0, 1, 4)
        else:
            cols = 4
            for col in range(cols):
                self.grid.setColumnStretch(col, 1)
            for idx, photo in enumerate(self.rows):
                card = PhotoCard(photo, self.c)
                card.clicked.connect(lambda pid=int(photo["id"]): self._open_preview(pid))
                card.downloadRequested.connect(self._download_one)
                self.cards.append(card)
                self.grid.addWidget(card, idx // cols, idx % cols)
        scope = self.member_combo.currentText() if self.member_id else ""
        if self._archive_member_name and not self.member_id:
            if getattr(self, "_archive_origin", "history") == "cp":
                scope = f"CP 相关成员「{self._archive_member_name}」相关"
            else:
                scope = f"历史成员「{self._archive_member_name}」相关"
        self.result_label.setText(f"共 {self.total} 张图片" + (f"  ·  {scope}" if scope else ""))
        self.page_label.setText(f"第 {self.page + 1} / {pages} 页")
        self.prev_btn.setEnabled(self.page > 0)
        self.next_btn.setEnabled(self.page + 1 < pages)
        self.page_jump.set_pagination(self.page + 1, pages)
        self.download_all_btn.setEnabled(self.total > 0 and not (self.worker is not None and self.worker.isRunning()))

    def _open_preview(self, photo_id: int):
        if not any(int(r["id"]) == int(photo_id) for r in self.rows):
            return
        dialog = ImagePreviewDialog(self.db, photo_id, self, member_id=self.member_id, source=self.source, search=self.search.text().strip())
        dialog.exec()

    def _filters(self) -> tuple[int, str, str]:
        return self.member_id, self.source, self.search.text().strip()

    def _start_download(self, photos: list[dict], what: str):
        if self.worker is not None and self.worker.isRunning():
            self.shell.toast("已有图片正在下载，请稍候", "info")
            return
        if not photos:
            self.shell.toast("没有可下载的图片", "info")
            return
        self.banner.set_message(f"正在下载{what} · 0 / {len(photos)}", "info")
        self.banner.show()
        self.download_all_btn.setEnabled(False)
        self.worker = PhotoDownloadWorker(self.db, photos, self)
        self.worker.progress.connect(self._on_download_progress)
        self.worker.done.connect(self._on_download_done)
        self.worker.start()

    def _on_download_progress(self, info: dict):
        self.banner.set_message(f"正在下载 · {info.get('done', 0)} / {info.get('total', 0)}", "info")

    def _on_download_done(self, result: dict):
        self.last_dir = result.get("dir") or self.last_dir
        saved, failed = int(result.get("saved") or 0), int(result.get("failed") or 0)
        if saved and not failed:
            self.banner.set_message(f"已保存 {saved} 张图片到：{self.last_dir}", "success")
            self.shell.toast(f"已下载 {saved} 张图片", "success")
        elif saved:
            err = "；".join((result.get("errors") or [])[:2])
            self.banner.set_message(f"已保存 {saved} 张，{failed} 张失败（{err}）。文件位于：{self.last_dir}", "warn")
        else:
            err = "；".join((result.get("errors") or ["请检查网络或下载目录是否可写"])[:2])
            self.banner.set_message(f"下载失败：{err}", "danger")
        self.banner.show()
        self.download_all_btn.setEnabled(self.total > 0)

    def _download_one(self, photo_id: int):
        photo = self.db.get_photo(int(photo_id))
        if photo:
            self._start_download([photo], "这张图片")

    def _download_all(self):
        mid, source, search = self._filters()
        rows = self.db.query_photos(mid, source, search, limit=5000, offset=0)
        what = f"当前筛选的 {len(rows)} 张图片" if not self.member_id else f"{self.member_combo.currentText()} 的 {len(rows)} 张图片"
        self._start_download(rows, what)

    def _open_download_dir(self):
        directory = Path(self.last_dir or self.db.get_setting("download_dir", "")).expanduser()
        try:
            directory.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            self.shell.toast(f"无法创建下载目录：{e}", "error")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(directory)))

    def refresh_theme(self):
        self.refresh()


class AIPage(QWidget):
    """Embedded AI newsroom. Materials arrive from Hot News multi-select or a one-click sample."""

    def __init__(self, shell, parent=None):
        super().__init__(parent)
        self.shell = shell
        self.db = shell.db
        self.c = theme_colors()
        self.selected_ids: list[int] = []
        self.preselect_members: set[int] = set()
        self.news_list: list[dict] = []
        self.member_map_all: dict[int, list[dict]] = {}
        self.member_buttons: dict[int, QPushButton] = {}
        self.material_switches: dict[int, ToggleSwitch] = {}
        self.member_rows: list[tuple[QPushButton, dict]] = []
        self.worker: AIGenerateWorker | None = None
        self.running = False
        self.result: dict | None = None
        self.cfg: dict = {}
        self.key_plain = ""
        self.cfg_ready = False
        self.provider = "deepseek"
        self.settings: dict = {}
        self._building = False

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 18)
        root.setSpacing(12)
        head_right = QHBoxLayout()
        head_right.setSpacing(8)
        hist = QPushButton("  历史稿件")
        hist.setObjectName("SecondaryButton")
        hist.setIcon(icons.icon("clock", self.c["text2"], 16))
        hist.setCursor(Qt.PointingHandCursor)
        hist.clicked.connect(lambda: AIHistoryDialog(self.db, self).exec())
        head_right.addWidget(hist)
        cfg_btn = QPushButton("  AI 配置")
        cfg_btn.setObjectName("SecondaryButton")
        cfg_btn.setIcon(icons.icon("key", self.c["text2"], 16))
        cfg_btn.setCursor(Qt.PointingHandCursor)
        cfg_btn.clicked.connect(lambda: self.shell.show_page("settings", "ai"))
        head_right.addWidget(cfg_btn)
        root.addWidget(page_header("AI 新闻稿", "把已选热点素材交给 AI 梳理成稿；事实与传闻请核对后再发布。", head_right))

        top = QHBoxLayout()
        top.setSpacing(8)
        self.cfg_banner = Banner("", "warn")
        top.addWidget(self.cfg_banner, 1)
        self.busy_label = label("", "Muted")
        top.addWidget(self.busy_label)
        root.addLayout(top)

        body = QHBoxLayout()
        body.setSpacing(14)
        left = QFrame()
        left.setObjectName("Card")
        left.setFixedWidth(378)
        ll = QVBoxLayout(left)
        ll.setContentsMargins(15, 14, 11, 14)
        ll.setSpacing(9)
        lh = QHBoxLayout()
        lh.addWidget(label("创作工作台", "SectionTitle"))
        lh.addStretch(1)
        self.pick_link = QPushButton("从热点挑选  →")
        self.pick_link.setObjectName("LinkButton")
        self.pick_link.setCursor(Qt.PointingHandCursor)
        self.pick_link.clicked.connect(self._go_pick)
        lh.addWidget(self.pick_link)
        ll.addLayout(lh)
        lscroll = QScrollArea()
        lscroll.setWidgetResizable(True)
        lscroll.setFrameShape(QFrame.NoFrame)
        lhost = QWidget()
        self.left_layout = QVBoxLayout(lhost)
        self.left_layout.setContentsMargins(0, 0, 6, 0)
        self.left_layout.setSpacing(8)
        lscroll.setWidget(lhost)
        ll.addWidget(lscroll, 1)
        self.generate_btn = QPushButton("  开始生成新闻稿")
        self.generate_btn.setObjectName("PrimaryButton")
        self.generate_btn.setIcon(icons.icon("sparkles", self.c["onAccent"], 17))
        self.generate_btn.setCursor(Qt.PointingHandCursor)
        self.generate_btn.setMinimumHeight(42)
        self.generate_btn.clicked.connect(self._generate)
        ll.addWidget(self.generate_btn)
        body.addWidget(left)

        right = QFrame()
        right.setObjectName("Card")
        rl = QVBoxLayout(right)
        rl.setContentsMargins(18, 14, 18, 14)
        rl.setSpacing(9)
        rh = QHBoxLayout()
        rh.addWidget(label("稿件预览", "SectionTitle"))
        rh.addStretch(1)
        self.status_label = label("等待素材", "Muted")
        rh.addWidget(self.status_label)
        rl.addLayout(rh)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(5)
        self.progress.hide()
        rl.addWidget(self.progress)
        self.error_banner = Banner("", "danger")
        self.error_banner.hide()
        rl.addWidget(self.error_banner)
        # Parent the stack and its first page to the (still hidden) right-hand
        # card before inserting them. A parentless QStackedLayout briefly turns
        # its first widget into a real top-level window; during a theme rebuild
        # Windows then paints that blank white 288×235 window above the loading
        # veil while the old surface fades (the "空白小窗口" flash).
        self.stack = QStackedLayout()
        self.idle = EmptyState("从一条热点，到一篇有依据的新闻稿", "先在左侧确认报道对象与素材，再点击「开始生成新闻稿」。生成结果会保存在本机历史稿件中。", "sparkles", parent=right)
        self.result_view = self._build_result_view(parent=right)
        self.stack.addWidget(self.idle)
        self.stack.addWidget(self.result_view)
        rl.addLayout(self.stack, 1)
        self.action_bar = QHBoxLayout()
        self.action_bar.setSpacing(8)
        self.copy_plain_btn = self._result_button("复制纯文本", "copy", self._copy_plain, primary=True)
        self.copy_md_btn = self._result_button("复制 Markdown", "copy", self._copy_markdown)
        self.export_btn = self._result_button("导出 .md", "download", self._export_markdown)
        self.action_bar.addWidget(self.copy_plain_btn)
        self.action_bar.addWidget(self.copy_md_btn)
        self.action_bar.addWidget(self.export_btn)
        self.action_bar.addStretch(1)
        rl.addLayout(self.action_bar)
        body.addWidget(right, 1)
        root.addLayout(body, 1)
        self._set_result_actions_visible(False)
        self.refresh()

    def _result_button(self, text: str, icon_name: str, slot, primary: bool = False) -> QPushButton:
        b = QPushButton("  " + text)
        b.setObjectName("PrimaryButton" if primary else "SecondaryButton")
        b.setIcon(icons.icon(icon_name, self.c["onAccent"] if primary else self.c["text2"], 16))
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(slot)
        return b

    def _build_result_view(self, parent: QWidget | None = None) -> QWidget:
        w = QWidget(parent)
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self.result_meta = label("", "Muted", wrap=True)
        lay.addWidget(self.result_meta)
        self.result_scroll = QScrollArea()
        self.result_scroll.setWidgetResizable(True)
        self.result_scroll.setFrameShape(QFrame.NoFrame)
        host = QWidget()
        hl = QVBoxLayout(host)
        hl.setContentsMargins(0, 0, 8, 0)
        hl.setSpacing(10)
        self.preview_title = label("", "", wrap=True, size=22, weight=800)
        self.preview_title.setTextInteractionFlags(Qt.TextSelectableByMouse)
        hl.addWidget(self.preview_title)
        hl.addWidget(hline())
        self.preview_body = QTextBrowser()
        self.preview_body.setOpenExternalLinks(True)
        self.preview_body.setFrameShape(QFrame.NoFrame)
        self.preview_body.setStyleSheet("QTextBrowser{background:transparent;border:none;padding:0;color:%s;}" % self.c["text2"])
        self.preview_body.document().setDocumentMargin(0)
        hl.addWidget(self.preview_body, 1)
        self.result_scroll.setWidget(host)
        lay.addWidget(self.result_scroll, 1)
        return w

    def _set_result_actions_visible(self, visible: bool):
        for b in (self.copy_plain_btn, self.copy_md_btn, self.export_btn):
            b.setVisible(visible)

    # ------------------------------------------------------------------ materials
    def load_materials(self, news_ids: list[int], preselect_member_ids: list[int] | None = None):
        ids: list[int] = []
        for x in news_ids or []:
            try:
                v = int(x)
            except (TypeError, ValueError):
                continue
            if v not in ids:
                ids.append(v)
        self.selected_ids = ids
        self.preselect_members = {int(x) for x in (preselect_member_ids or [])}
        self.refresh()
        if ids:
            self.shell.toast(f"已载入 {len(ids)} 条素材，可继续调整", "success")

    def set_materials(self, news_ids: list[int]):
        self.load_materials(news_ids)

    def _go_pick(self):
        self.shell.show_page("hot", "pick")

    def _use_latest(self):
        rows = self.db.query_news({"sort": "time"}, limit=5, offset=0)
        self.load_materials([int(n["id"]) for n in rows])

    def _clear_materials(self):
        self.selected_ids = []
        self.preselect_members = set()
        self.refresh()

    def refresh(self):
        self.settings = self.db.get_all_settings()
        self.provider = self.settings.get("active_provider") or "deepseek"
        self.cfg = resolve_provider_config(self.provider, self.db.get_ai_config(self.provider))
        self.key_plain = decrypt_secret(self.cfg.get("key_enc"))
        self.cfg_ready = bool(self.key_plain and self.cfg.get("base_url") and self.cfg.get("model"))
        if self.cfg_ready:
            self.cfg_banner.hide()
        else:
            msg = "尚未完成 AI 配置（需要 API Key、Base URL 与模型）。请先前往「设置 → AI 配置」保存并测试连接。"
            self.cfg_banner.set_message(msg, "warn")
            self.cfg_banner.show()
        self.news_list = self.db.news_by_ids(self.selected_ids)
        self.selected_ids = [int(n["id"]) for n in self.news_list]
        self.member_map_all = self.db.news_members_map(self.selected_ids)
        self._rebuild_left()
        self._update_counts()

    def _rebuild_left(self):
        self._building = True
        clear_layout(self.left_layout)
        self.member_buttons = {}
        self.member_rows = []
        self.material_switches = {}
        self.left_layout.addWidget(label("报道对象", "SectionTitle"))
        self.member_summary = label("", "Faint")
        self.left_layout.addWidget(self.member_summary)
        candidates: dict[int, dict] = {}
        for n in self.news_list:
            for m in self.member_map_all.get(int(n["id"]), []):
                candidates.setdefault(int(m["member_id"]), m)
        self.member_select_all = None
        if not candidates:
            self.left_layout.addWidget(label("所选素材暂未识别到具体成员，将作为综合资讯转写。" if self.news_list else "还没有报道对象，先挑选素材吧。", "Muted", wrap=True, size=12))
        else:
            self.left_layout.addWidget(label("默认勾选已确认的成员；同名或昵称推测项需人工确认后再选。", "Muted", wrap=True, size=12))
            mhost = QWidget()
            ml = QVBoxLayout(mhost)
            ml.setContentsMargins(0, 0, 4, 0)
            ml.setSpacing(5)
            for mid, m in candidates.items():
                amb = bool(m.get("ambiguous"))
                txt = f"{m['name']}  ·  {'待确认' if amb else (m.get('division') or '') + ' ' + (m.get('team') or '')}".strip()
                btn = ChipButton(txt)
                selected = (mid in self.preselect_members) if self.preselect_members else (not amb)
                btn.setChecked(selected)
                btn.setToolTip("同名或昵称推测，尚未确认；勾选即表示你已人工确认" if amb else f"已确认关联：{m['name']}（{m.get('status', '')}）")
                btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
                btn.toggled.connect(self._update_counts)
                ml.addWidget(btn)
                self.member_buttons[mid] = btn
                self.member_rows.append((btn, m))
            self.left_layout.addWidget(mhost)
        self.left_layout.addSpacing(3)
        mh = QHBoxLayout()
        mh.addWidget(label("转写素材", "SectionTitle"))
        mh.addStretch(1)
        if self.news_list:
            clear = QPushButton("清空")
            clear.setObjectName("LinkButton")
            clear.setCursor(Qt.PointingHandCursor)
            clear.clicked.connect(self._clear_materials)
            mh.addWidget(clear)
        self.left_layout.addLayout(mh)
        self.material_count = label("", "Faint")
        self.left_layout.addWidget(self.material_count)
        if not self.news_list:
            hint = label("在「热点聚合」里打开素材选择模式，勾选一条或多条资讯后点击「交给 AI 转写」；也可以让系统载入最新素材。", "Muted", wrap=True, size=12)
            self.left_layout.addWidget(hint)
            for text, icon_name, slot, primary in [
                ("从热点聚合挑选素材", "news", self._go_pick, True),
                ("载入最新 5 条素材", "sparkles", self._use_latest, False),
            ]:
                b = QPushButton("  " + text)
                b.setObjectName("PrimaryButton" if primary else "SecondaryButton")
                b.setIcon(icons.icon(icon_name, self.c["onAccent"] if primary else self.c["text2"], 16))
                b.setCursor(Qt.PointingHandCursor)
                b.setMinimumHeight(36)
                b.clicked.connect(slot)
                self.left_layout.addWidget(b)
        else:
            for n in self.news_list:
                row = QFrame()
                row.setObjectName("SubtleCard")
                rl = QHBoxLayout(row)
                rl.setContentsMargins(8, 8, 8, 8)
                rl.setSpacing(8)
                sw = ToggleSwitch(True)
                sw.setToolTip("保留 / 移除这条素材")
                sw.toggled.connect(self._update_counts)
                rl.addWidget(sw, 0, Qt.AlignTop)
                col = QVBoxLayout()
                col.setSpacing(3)
                t = label(truncate(n.get("title") or "", 40), "", wrap=True, size=12, weight=600)
                col.addWidget(t)
                mrow = QHBoxLayout()
                mrow.setSpacing(5)
                mrow.addWidget(tag(n.get("platform_label") or platform_label(n.get("platform") or "news"), TONE_BY_PLATFORM.get(n.get("platform") or "news", "teal")))
                mrow.addWidget(label(relative_time(n.get("published_at")), "Faint", size=11))
                mrow.addStretch(1)
                col.addLayout(mrow)
                rl.addLayout(col, 1)
                self.left_layout.addWidget(row)
                self.material_switches[int(n["id"])] = sw
        self.left_layout.addSpacing(3)
        self.left_layout.addWidget(label("本次生成参数", "SectionTitle"))
        pc = QFrame()
        pc.setObjectName("SubtleCard")
        pl = QVBoxLayout(pc)
        pl.setContentsMargins(11, 9, 11, 9)
        pl.setSpacing(7)
        pm = QHBoxLayout()
        pm.addWidget(label("服务商 / 模型", "Muted"))
        pm.addStretch(1)
        pm.addWidget(tag(f"{self.cfg.get('label') or self.provider} · {self.cfg.get('model') or '未设置'}", "accent"))
        pl.addLayout(pm)
        tr = QHBoxLayout()
        tr.addWidget(label("创作温度", "Muted"))
        tr.addStretch(1)
        self.temp_spin = QDoubleSpinBox()
        self.temp_spin.setRange(0.0, 1.5)
        self.temp_spin.setSingleStep(0.05)
        self.temp_spin.setDecimals(2)
        try:
            self.temp_spin.setValue(float(self.cfg.get("temperature") if self.cfg.get("temperature") is not None else self.settings.get("ai_temperature", 0.7)))
        except (TypeError, ValueError):
            self.temp_spin.setValue(0.7)
        self.temp_spin.setFixedWidth(96)
        self.temp_spin.setToolTip("越低越贴近素材原文，越高表达越灵活")
        tr.addWidget(self.temp_spin)
        pl.addLayout(tr)
        wr = QHBoxLayout()
        wr.addWidget(label("目标篇幅", "Muted"))
        wr.addStretch(1)
        self.words_spin = QSpinBox()
        self.words_spin.setRange(300, 3500)
        self.words_spin.setSingleStep(50)
        try:
            self.words_spin.setValue(int(self.cfg.get("max_words") or self.settings.get("ai_max_words") or 900))
        except (TypeError, ValueError):
            self.words_spin.setValue(900)
        self.words_spin.setSuffix(" 字")
        self.words_spin.setFixedWidth(106)
        wr.addWidget(self.words_spin)
        pl.addLayout(wr)
        self.left_layout.addWidget(pc)
        self.prompt_toggle = QPushButton("自定义本次写作提示词")
        self.prompt_toggle.setObjectName("LinkButton")
        self.prompt_toggle.setCursor(Qt.PointingHandCursor)
        self.prompt_toggle.clicked.connect(self._toggle_prompt)
        self.left_layout.addWidget(self.prompt_toggle, 0, Qt.AlignLeft)
        self.prompt_edit = QPlainTextEdit()
        self.prompt_edit.setPlaceholderText("留空则使用设置中的默认提示词")
        self.prompt_edit.setFixedHeight(122)
        self.prompt_edit.setVisible(False)
        self.left_layout.addWidget(self.prompt_edit)
        self.left_layout.addStretch(1)
        self._building = False

    def _toggle_prompt(self):
        vis = not self.prompt_edit.isVisible()
        self.prompt_edit.setVisible(vis)
        if vis and not self.prompt_edit.toPlainText().strip():
            self.prompt_edit.setPlainText(self.settings.get("prompt") or "")
        self.prompt_toggle.setText("收起写作提示词" if vis else "自定义本次写作提示词")

    def _update_counts(self, *_):
        if self._building:
            return
        mids = [mid for mid, b in self.member_buttons.items() if b.isChecked()]
        if hasattr(self, "member_summary"):
            self.member_summary.setText(f"已选 {len(mids)} 位报道对象" if self.member_buttons else "")
        nids = [nid for nid, sw in self.material_switches.items() if sw.isChecked()]
        if hasattr(self, "material_count"):
            self.material_count.setText(f"已保留 {len(nids)} / {len(self.material_switches)} 条素材" if self.material_switches else "")
        if hasattr(self, "generate_btn"):
            self.generate_btn.setEnabled(self.cfg_ready and bool(nids) and not self.running)
            self.generate_btn.setText("  正在生成…" if self.running else "  重新生成新闻稿" if self.result else "  开始生成新闻稿")
        if not self.running:
            if self.news_list and not self.result:
                self.status_label.setText("素材就绪，等待生成")
            elif not self.news_list and not self.result:
                self.status_label.setText("等待素材")

    def _set_busy(self, busy: bool):
        self.running = busy
        for w in [self.temp_spin, self.words_spin, self.prompt_toggle, self.prompt_edit, self.pick_link]:
            w.setEnabled(not busy)
        for w in self.member_buttons.values():
            w.setEnabled(not busy)
        for w in self.material_switches.values():
            w.setEnabled(not busy)
        self.progress.setVisible(busy)
        self._update_counts()

    def _generate(self):
        if self.running:
            return
        mids = [mid for mid, b in self.member_buttons.items() if b.isChecked()]
        nids = [nid for nid, sw in self.material_switches.items() if sw.isChecked()]
        self.error_banner.hide()
        if not nids:
            self._show_error("请至少保留一条转写素材。")
            return
        if not self.cfg_ready:
            self._show_error("尚未完成 AI 配置，请先前往「AI 配置」保存 API Key、Base URL 与模型。")
            return
        # Reload latest config in case it changed after the page was built.
        self.cfg = resolve_provider_config(self.provider, self.db.get_ai_config(self.provider))
        self.key_plain = decrypt_secret(self.cfg.get("key_enc"))
        if not self.key_plain:
            self.cfg_ready = False
            self._show_error("未能读取本机保存的 API Key（可能已失效）。请到「AI 配置」重新填写并保存。")
            return
        selected_news = [n for n in self.news_list if int(n["id"]) in nids]
        member_map_selected = {int(n["id"]): [m for m in self.member_map_all.get(int(n["id"]), []) if int(m["member_id"]) in mids] for n in selected_news}
        member_names = [m["name"] for m in self.db.get_members_by_ids(mids)]
        template = self.prompt_edit.toPlainText().strip() or self.settings.get("prompt") or ""
        local_cfg = dict(self.cfg)
        local_cfg["temperature"] = float(self.temp_spin.value())
        local_cfg["max_words"] = int(self.words_spin.value())
        self.result = None
        self._set_result_actions_visible(False)
        self.stack.setCurrentWidget(self.idle)
        self.status_label.setText("AI 正在阅读素材并撰写…")
        self.status_label.setObjectName("Muted")
        self._repolish(self.status_label)
        self.busy_label.setText("通常需要 10–40 秒，请保持网络畅通")
        self._set_busy(True)
        self.worker = AIGenerateWorker(self.db, self.provider, self.cfg.get("model") or "", local_cfg, self.key_plain, template, member_names, selected_news, member_map_selected, mids, self)
        self.worker.done.connect(self._on_generated)
        self.worker.finished.connect(self._on_worker_finished)
        self.worker.start()

    @staticmethod
    def _repolish(w: QWidget):
        w.style().unpolish(w)
        w.style().polish(w)

    def _show_error(self, message: str):
        self.error_banner.set_message(message, "danger")
        self.error_banner.show()

    def _on_generated(self, result: dict):
        self._set_busy(False)
        self.busy_label.setText("")
        if not result.get("ok"):
            self.result = None
            self.status_label.setText("生成失败")
            self.status_label.setObjectName("DangerText")
            self._repolish(self.status_label)
            self.stack.setCurrentWidget(self.idle)
            self._show_error(result.get("message") or "生成失败，请稍后重试。")
            if result.get("detail"):
                self.error_banner.setToolTip("服务端详情：" + str(result.get("detail")))
            if result.get("kind") in ("auth", "config", "endpoint", "model"):
                self.cfg_ready = False
            self._update_counts()
            return
        self.result = result
        self.error_banner.hide()
        self.status_label.setText("生成完成 · 请核对事实后发布")
        self.status_label.setObjectName("SuccessText")
        self._repolish(self.status_label)
        body = result.get("body") or ""
        self.result_meta.setText(f"{result.get('provider')} / {result.get('model')}  ·  耗时 {result.get('elapsed', 0)} 秒  ·  约 {word_count(body)} 字  ·  {fmt_datetime(result.get('created_at'))}")
        self.preview_title.setText(result.get("title") or "未命名稿件")
        self.preview_body.setMarkdown(body)
        self.stack.setCurrentWidget(self.result_view)
        self.result_scroll.verticalScrollBar().setValue(0)
        self._set_result_actions_visible(True)
        self._update_counts()

    def _on_worker_finished(self):
        self._update_counts()

    def _copy_plain(self):
        if self.result:
            QApplication.clipboard().setText(f"{self.result['title']}\n\n{markdown_to_plain(self.result['body'])}")
            self.shell.toast("已复制纯文本稿件", "success")

    def _copy_markdown(self):
        if self.result:
            QApplication.clipboard().setText(f"# {self.result['title']}\n\n{self.result['body']}")
            self.shell.toast("已复制 Markdown 稿件", "success")

    def _export_markdown(self):
        if not self.result:
            return
        default_dir = Path(self.settings.get("download_dir") or str(Path.home() / "Downloads")).expanduser()
        try:
            default_dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        stamp = _stamp(self.result.get("created_at"), "%Y%m%d_%H%M")
        default_path = default_dir / f"{safe_filename(self.result['title'], 48)}_{stamp}.md"
        path, _ = QFileDialog.getSaveFileName(self, "导出新闻稿为 Markdown", str(default_path), "Markdown 文件 (*.md);;文本文件 (*.txt)")
        if not path:
            return
        try:
            Path(path).write_text(f"# {self.result['title']}\n\n{self.result['body']}\n", encoding="utf-8")
            self.shell.toast("稿件已导出", "success")
        except OSError as e:
            self._show_error(f"导出失败：{e}")
