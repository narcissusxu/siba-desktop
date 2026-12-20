"""Asynchronous image cache, cover crop, and painted avatar/cover widgets."""
from __future__ import annotations

import hashlib
import logging
import urllib.request
from collections import OrderedDict
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QObject, QPointF, QRect, QRectF, QRunnable, QSize, Qt, QThreadPool, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QWidget

from . import icons
from .collectors import HEADERS
from .config import assets_dir, data_dir
from .formatting import sha1

log = logging.getLogger(__name__)


class _Bridge(QObject):
    loaded = Signal(str)
    failed = Signal(str)


class _FetchTask(QRunnable):
    def __init__(self, url: str, dest: Path, key: str, bridge: _Bridge):
        super().__init__()
        self.url, self.dest, self.key, self.bridge = url, dest, key, bridge
        self.setAutoDelete(True)

    def run(self):
        try:
            headers = dict(HEADERS)
            # Bilibili's image CDN rejects foreign hotlinks (including its own
            # video page as referer); its main site is the accepted referer.
            headers["Referer"] = "https://www.bilibili.com/" if any(h in self.url for h in ("hdslb.com", "bilibili.com")) else self.url
            headers["Accept"] = "image/avif,image/webp,image/apng,image/*,*/*;q=0.8"
            req = urllib.request.Request(self.url, headers=headers)
            with urllib.request.urlopen(req, timeout=14) as resp:
                data = resp.read(14_000_000)
                ctype = (resp.headers.get("Content-Type") or "").lower()
            if not data or ("text/html" in ctype and not data[:2] == b"\xff\xd8"):
                self.bridge.failed.emit(self.key)
                return
            self.dest.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.dest.with_suffix(".part")
            tmp.write_bytes(data)
            tmp.replace(self.dest)
            self.bridge.loaded.emit(self.key)
        except Exception as e:
            log.debug("image fetch failed %s: %s", self.url[:80], e)
            self.bridge.failed.emit(self.key)


class ImageStore(QObject):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.bridge = _Bridge()
        self.bridge.loaded.connect(self._on_loaded)
        self.bridge.failed.connect(self._on_failed)
        self.callbacks: dict[str, list[tuple[Callable, int]]] = {}
        self.pending: set[str] = set()
        self.mem: OrderedDict[str, QPixmap | None] = OrderedDict()
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(5)

    @staticmethod
    def cache_path_for(url: str) -> Path:
        return data_dir() / "cache" / "images" / (sha1(url) + ".bin")

    @staticmethod
    def asset_path_for(cached_path: str) -> Path | None:
        if cached_path and cached_path.startswith("asset://"):
            return assets_dir() / cached_path[len("asset://"):]
        return None

    def _local_path(self, url: str, cached_path: str) -> Path | None:
        if cached_path and cached_path.startswith("asset://"):
            p = assets_dir() / cached_path[len("asset://"):]
            return p if p.exists() else None
        if cached_path and Path(cached_path).is_absolute() and Path(cached_path).exists():
            return Path(cached_path)
        if url:
            p = self.cache_path_for(url)
            if p.exists():
                return p
        return None

    def _remember(self, key: str, pm: QPixmap | None):
        self.mem[key] = pm
        self.mem.move_to_end(key)
        while len(self.mem) > 180:
            self.mem.popitem(last=False)

    @staticmethod
    def scale(pm: QPixmap, max_width: int) -> QPixmap:
        if max_width and pm.width() > max_width:
            return pm.scaledToWidth(max_width, Qt.SmoothTransformation)
        return pm

    def request(self, url: str, cached_path: str, callback: Callable, max_width: int = 0):
        key = url or cached_path
        if not key:
            callback(None)
            return
        if key in self.mem:
            pm = self.mem[key]
            self.mem.move_to_end(key)
            callback(None if pm is None else self.scale(pm, max_width))
            return
        local = self._local_path(url, cached_path)
        if local is not None:
            pm = QPixmap(str(local))
            if not pm.isNull():
                self._remember(key, pm)
                callback(self.scale(pm, max_width))
                return
        if not url.startswith(("http://", "https://")):
            self._remember(key, None)
            callback(None)
            return
        self.callbacks.setdefault(key, []).append((callback, max_width))
        if key not in self.pending:
            self.pending.add(key)
            self.pool.start(_FetchTask(url, self.cache_path_for(url), key, self.bridge))

    def _on_loaded(self, key: str):
        self.pending.discard(key)
        cbs = self.callbacks.pop(key, [])
        path = self._local_path(key, "")
        pm = QPixmap(str(path)) if path is not None else QPixmap()
        if pm.isNull():
            self._remember(key, None)
            for cb, _ in cbs:
                try:
                    cb(None)
                except RuntimeError:
                    pass
            return
        self._remember(key, pm)
        for cb, mw in cbs:
            try:
                cb(self.scale(pm, mw))
            except RuntimeError:
                pass

    def _on_failed(self, key: str):
        self.pending.discard(key)
        cbs = self.callbacks.pop(key, [])
        self.mem[key] = None
        for cb, _ in cbs:
            try:
                cb(None)
            except RuntimeError:
                pass

    def sync_get(self, url: str, cached_path: str = "", max_width: int = 0) -> QPixmap | None:
        key = url or cached_path
        if key in self.mem:
            pm = self.mem[key]
            return None if pm is None else self.scale(pm, max_width)
        local = self._local_path(url, cached_path)
        if local is None:
            return None
        pm = QPixmap(str(local))
        if pm.isNull():
            return None
        self._remember(key, pm)
        return self.scale(pm, max_width)


STORE: ImageStore | None = None


def store() -> ImageStore:
    global STORE
    if STORE is None:
        STORE = ImageStore()
    return STORE


def cover_pixmap(pm: QPixmap, w: int, h: int, radius: int = 0) -> QPixmap:
    if pm is None or pm.isNull() or w <= 0 or h <= 0:
        return QPixmap()
    scaled = pm.scaled(w, h, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
    x = max(0, (scaled.width() - w) // 2)
    y = max(0, (scaled.height() - h) // 2)
    return scaled.copy(x, y, w, h)


def _hue_pair(seed: str) -> tuple[QColor, QColor]:
    pairs = [("#F8BBD0", "#E28BAE"), ("#CDB9F5", "#9A82E0"), ("#F8C9A5", "#E8A070"), ("#A8DBE8", "#68B6CB"), ("#B8E4CF", "#72C1A0"), ("#F1B9C9", "#C17DA6")]
    idx = int(hashlib.md5((seed or "siba").encode("utf-8")).hexdigest()[:6], 16) % len(pairs)
    return QColor(pairs[idx][0]), QColor(pairs[idx][1])


class AvatarWidget(QWidget):
    def __init__(self, size: int = 42, parent=None):
        super().__init__(parent)
        self._size = size
        self.setFixedSize(size, size)
        self._pm: QPixmap | None = None
        self._name = ""
        self._sid = ""
        self._requested = False

    def set_member(self, member: dict, allow_remote: bool = False):
        self._name = member.get("name") or ""
        self._sid = str(member.get("sid") or "")
        self._pm = None
        self._requested = False
        path = assets_dir() / "avatars" / f"{self._sid}.jpg"
        if self._sid and path.exists():
            pm = QPixmap(str(path))
            if not pm.isNull():
                self._pm = pm
        if self._pm is None and allow_remote and member.get("avatar_url"):
            self._requested = True
            sid = self._sid

            def done(pm):
                if self._sid == sid and pm is not None and not pm.isNull():
                    self._pm = pm
                    self.update()

            store().request(member["avatar_url"], "", done, 220)
        self.update()

    def set_pixmap(self, pm: QPixmap | None):
        self._pm = pm
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        rect = QRectF(1, 1, self._size - 2, self._size - 2)
        path = QPainterPath()
        path.addEllipse(rect)
        p.save()
        p.setClipPath(path)
        if self._pm is not None and not self._pm.isNull():
            src = self._pm
            # Center crop on the face (upper-middle of official portrait).
            side = min(src.width(), src.height())
            # Images may be portrait; use a near-square crop anchored at top third.
            if src.height() > src.width():
                crop_h = min(src.height(), int(src.width() * 1.15))
                y = max(0, int((src.height() - crop_h) * 0.18))
                src = src.copy(int((src.width() - side) / 2), y, side, min(crop_h, side)) if crop_h >= side else src.copy(int((src.width() - side) / 2), y, side, crop_h)
            else:
                src = src.copy(int((src.width() - side) / 2), max(0, int((src.height() - side) * 0.25)), side, side)
            p.drawPixmap(QRect(0, 0, self._size, self._size), src)
        else:
            c1, c2 = _hue_pair(self._name or self._sid)
            g = QLinearGradient(0, 0, self._size, self._size)
            g.setColorAt(0, c1)
            g.setColorAt(1, c2)
            p.fillRect(self.rect(), QBrush(g))
            ch = (self._name or "?")[0]
            f = QFont(self.font().family())
            f.setPixelSize(max(13, int(self._size * 0.40)))
            f.setWeight(QFont.Bold)
            p.setFont(f)
            p.setPen(QColor("#FFFFFF"))
            p.drawText(self.rect(), Qt.AlignCenter, ch)
        p.restore()
        if self._pm is not None:
            p.setPen(QPen(QColor(255, 255, 255, 110), 1.4))
            p.drawEllipse(rect.adjusted(0.6, 0.6, -0.6, -0.6))
        p.end()


class ImageLabel(QWidget):
    def __init__(self, placeholder: str = "", radius: int = 12, parent=None):
        super().__init__(parent)
        self._placeholder = placeholder
        self._radius = radius
        self._pm: QPixmap | None = None
        self._token = 0
        self.setMinimumSize(40, 40)
        self.setAttribute(Qt.WA_OpaquePaintEvent, False)

    def set_image(self, url: str, cached_path: str = "", placeholder: str = "", max_width: int = 1000):
        self._token += 1
        token = self._token
        if placeholder:
            self._placeholder = placeholder
        self._pm = None
        if url or cached_path:
            def done(pm):
                if token != self._token:
                    return
                self._pm = pm
                self.update()
            store().request(url, cached_path, done, max_width)
        self.update()

    def set_pixmap(self, pm: QPixmap | None):
        self._token += 1
        self._pm = pm
        self.update()

    def has_image(self) -> bool:
        return self._pm is not None and not self._pm.isNull()

    def paintEvent(self, event):
        w, h = self.width(), self.height()
        if w <= 0 or h <= 0:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        path = QPainterPath()
        path.addRoundedRect(QRectF(0, 0, w, h), self._radius, self._radius)
        p.setClipPath(path)
        if self._pm is not None and not self._pm.isNull():
            pm = cover_pixmap(self._pm, w, h)
            p.drawPixmap(0, 0, pm)
        else:
            c1, c2 = _hue_pair(self._placeholder or "siba")
            g = QLinearGradient(0, 0, w, h)
            g.setColorAt(0, c1)
            g.setColorAt(1, c2)
            p.fillRect(self.rect(), QBrush(g))
            # soft decorative circles
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, 36))
            p.drawEllipse(QPointF(w * 0.86, h * 0.12), w * 0.32, w * 0.32)
            p.drawEllipse(QPointF(w * 0.10, h * 0.95), w * 0.26, w * 0.26)
            ic_pm = icons.pixmap("sparkles", "#FFFFFF", max(18, min(34, int(min(w, h) * 0.26))))
            p.setOpacity(0.82)
            ix = (w - ic_pm.width() / ic_pm.devicePixelRatio()) / 2
            iy = (h - ic_pm.height() / ic_pm.devicePixelRatio()) / 2
            p.drawPixmap(int(ix), int(iy), ic_pm)
        p.end()
