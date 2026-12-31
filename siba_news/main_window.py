"""Application shell: sidebar, page stack, collectors, dialogs and theming."""
from __future__ import annotations

import html
import os
import re
import sys
import time
import ctypes
from ctypes import wintypes
from datetime import datetime

from PySide6.QtCore import QEvent, QPoint, QRect, QRectF, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QCursor, QDesktopServices, QFont, QIcon, QLinearGradient, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QMainWindow,
    QPushButton, QScrollArea, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget,
)

from . import __version__, icons
from .config import APP_NAME, data_dir, default_download_dir
from .dialog_chrome import FramelessDialog
from .dialogs import NewsDetailDialog
from .glass import GlassAtmosphere
from .image_cache import AvatarWidget
from .loading import ActivityIndicator, LoadingOverlay
from .member_utils import normalize_weibo_uid, weibo_profile_url
from .pages_core import HomePage, HotNewsPage, MembersPage
from .pages_choice import MyChoicePage
from .pages_cp import CpTracePage
from .pages_history import HistoryMembersPage
from .pages_more import AIPage, GalleryPage
from .pages_settings import SettingsPage
from .tasks import CollectWorker
from .theme import (
    FONT_WEIGHT_BASE, apply_theme, palette, resolve_font_weight, resolve_palette_name,
)
from .widgets import Banner, Toast, icon_button, label, tag
from .window_chrome import (
    ParticleField, SHADOW_MARGIN, SIDEBAR_WIDTH, TITLEBAR_HEIGHT, WINDOW_RADIUS,
    WindowRoot, WindowSurface, WindowTitleBar,
)


def app_icon() -> QIcon:
    """Draw the brand mark in memory so it works from source and from a one-file exe."""
    pm = QPixmap(256, 256)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, True)
    # Berry gradient tile with a rounded shape.
    path = QPainterPath()
    path.addRoundedRect(QRectF(12, 12, 232, 232), 58, 58)
    g = QLinearGradient(12, 12, 244, 244)
    g.setColorAt(0.0, QColor("#FF8FB1"))
    g.setColorAt(0.55, QColor("#F14D7D"))
    g.setColorAt(1.0, QColor("#B92C71"))
    p.fillPath(path, g)
    logo = icons.pixmap("logo", "#FFFFFF", 158)
    p.drawPixmap((256 - 158) // 2, (256 - 158) // 2, logo)
    p.end()
    return QIcon(pm)


def _strip_html(text: str) -> str:
    text = re.sub(r"(?i)<br\s*/?>", "\n", text or "")
    text = re.sub(r"<[^>]+>", "", text)
    return html.unescape(text).strip()


# ============================================================================ Member detail
class MemberDetailDialog(FramelessDialog):
    """Read-only public profile card with timeline, related news and safe follow-up actions."""

    editRequested = Signal(int, str)
    aiRequested = Signal(list, list)
    newsRequested = Signal(int)
    galleryRequested = Signal(int)

    def __init__(self, db, member_id: int, parent=None):
        super().__init__(parent)
        self.db = db
        self.member = db.get_member(int(member_id)) or {}
        self.member_id = int(self.member.get("id") or member_id)
        self.setWindowTitle("成员档案 · " + str(self.member.get("name") or ""))
        self.setMinimumSize(780, 700)
        self.resize(840, 780)
        self.setModal(True)
        self.c = palette(QApplication.instance().property("sibaTheme") or "light")
        root = QVBoxLayout(self.surface)
        root.setContentsMargins(22, 20, 22, 18)
        root.setSpacing(12)
        if not self.member:
            empty = label("未找到这位成员的档案，可能已被移除或数据库正在初始化。", "Muted", wrap=True)
            root.addWidget(empty)
            btn = QPushButton("关闭")
            btn.setObjectName("SecondaryButton")
            btn.clicked.connect(self.accept)
            root.addWidget(btn, 0, Qt.AlignRight)
            return
        root.addWidget(self._build_hero())
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        host = QWidget()
        body = QVBoxLayout(host)
        body.setContentsMargins(0, 0, 8, 4)
        body.setSpacing(12)
        body.addWidget(self._build_facts())
        timeline = self._build_timeline()
        if timeline is not None:
            body.addWidget(timeline)
        body.addWidget(self._build_related())
        body.addStretch(1)
        scroll.setWidget(host)
        root.addWidget(scroll, 1)
        root.addLayout(self._build_actions())

    def _card(self) -> tuple[QFrame, QVBoxLayout]:
        frame = QFrame()
        frame.setObjectName("Card")
        lay = QVBoxLayout(frame)
        lay.setContentsMargins(18, 14, 18, 14)
        lay.setSpacing(10)
        return frame, lay

    def _heading(self, title: str, note: str = "") -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(8)
        mark = QLabel()
        mark.setPixmap(icons.pixmap("dot", self.c["accent"], 10))
        row.addWidget(mark)
        row.addWidget(label(title, "SectionTitle"))
        if note:
            row.addWidget(label(note, "Faint", size=12))
        row.addStretch(1)
        return row

    def _build_hero(self) -> QFrame:
        m = self.member
        frame = QFrame()
        frame.setObjectName("HeroCard")
        lay = QHBoxLayout(frame)
        lay.setContentsMargins(22, 18, 22, 18)
        lay.setSpacing(18)
        avatar = AvatarWidget(92)
        avatar.set_member(m)
        lay.addWidget(avatar, 0, Qt.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(7)
        name_row = QHBoxLayout()
        name_row.setSpacing(8)
        nm = QLabel(str(m.get("name") or ""))
        nm.setStyleSheet("color: #FFFFFF; font-size: 26px; font-weight: 800;")
        name_row.addWidget(nm)
        status = str(m.get("status") or "未知")
        status_tone = "success" if status == "在团" else ("violet" if status == "毕业" else "outline")
        name_row.addWidget(tag(status, status_tone))
        weibo_uid = normalize_weibo_uid(m.get("weibo_uid"))
        weibo_url = weibo_profile_url(weibo_uid)
        if weibo_url:
            weibo_link = QPushButton("微博主页")
            weibo_link.setObjectName("HeroWeiboLink")
            weibo_link.setIcon(icons.icon("external", "#FFFFFF", 14))
            weibo_link.setCursor(Qt.PointingHandCursor)
            weibo_link.setToolTip(f"打开 {m.get('name', '')} 的微博主页（官网公开资料登记的 UID：{weibo_uid}）")
            weibo_link.setStyleSheet(
                "QPushButton { background: transparent; color: #FFFFFF; font-weight: 600; padding: 3px 2px; text-align: left; }"
                "QPushButton:hover { color: #FFE3EE; }"
            )
            weibo_link.clicked.connect(
                lambda checked=False, url=weibo_url: QDesktopServices.openUrl(QUrl(url))
            )
            name_row.addWidget(weibo_link, 0, Qt.AlignVCenter)
        else:
            missing = QLabel("微博主页 · 暂未找到")
            missing.setStyleSheet("color: rgba(255, 255, 255, 0.74); font-size: 12px;")
            missing.setToolTip("官网公开资料未登记该成员的微博 UID，因此不生成推测链接。")
            name_row.addWidget(missing, 0, Qt.AlignVCenter)
        if m.get("is_manual"):
            name_row.addWidget(tag("人工补录", "gold"))
        if len(m.get("merged_sids") or []) > 0:
            name_row.addWidget(tag(f"已合并 {len(m['merged_sids'])} 条多队记录", "gold"))
        name_row.addStretch(1)
        col.addLayout(name_row)
        dept = " · ".join(x for x in [str(m.get("division") or ""), str(m.get("team") or "")] if x) or "部门待补充"
        sub = QLabel(dept + (f"   |   昵称 {m.get('nickname')}" if m.get("nickname") else ""))
        sub.setObjectName("HeroSub")
        col.addWidget(sub)
        catch = str(m.get("catch_phrase") or "").strip()
        if catch:
            q = QLabel("“" + catch + "”")
            q.setObjectName("HeroSub")
            q.setWordWrap(True)
            col.addWidget(q)
        col.addStretch(1)
        meta = QLabel(f"成员编号 {m.get('sid', '—')}   ·   资料来源：{m.get('source') or '公开资料'}")
        meta.setObjectName("HeroMeta")
        col.addWidget(meta)
        lay.addLayout(col, 1)
        return frame

    def _build_facts(self) -> QFrame:
        m = self.member
        frame, lay = self._card()
        lay.addLayout(self._heading("基本资料", "以官网公开信息为准 · 支持人工校正"))
        items = [
            ("birthday", "生日", m.get("birthday"), "calendar"),
            ("join_date", "加入日期", m.get("join_date"), "clock"),
            ("height", "身高", (str(m.get("height")) + " cm") if m.get("height") else "", "user"),
            ("star_sign", "星座", m.get("star_sign"), "star"),
            ("birth_place", "出生地", m.get("birth_place"), "home"),
            ("blood_type", "血型", (str(m.get("blood_type")) + " 型") if m.get("blood_type") else "", "heart"),
        ]
        grid = QGridLayout()
        grid.setHorizontalSpacing(22)
        grid.setVerticalSpacing(10)
        shown = 0
        for key, title, value, _ic in items:
            if value is None or str(value).strip() in ("", "未知", "0"):
                continue
            box = QFrame()
            box.setObjectName("SubtleCard")
            bl = QVBoxLayout(box)
            bl.setContentsMargins(12, 8, 12, 8)
            bl.setSpacing(2)
            bl.addWidget(label(title, "Faint", size=11))
            val = label(str(value), "", size=14, weight=600, wrap=True)
            val.setTextInteractionFlags(Qt.TextSelectableByMouse)
            bl.addWidget(val)
            grid.addWidget(box, shown // 3, shown % 3)
            shown += 1
        if shown:
            for c in range(3):
                grid.setColumnStretch(c, 1)
            lay.addLayout(grid)
        text_rows = [
            ("特长", m.get("specialty")), ("爱好", m.get("hobby")), ("所属公司", m.get("company")),
            ("别名 / 昵称", " / ".join(x for x in [str(m.get("nickname") or ""), str(m.get("aliases") or "")] if x.strip())),
            ("个人简介", m.get("bio")),
        ]
        have_text = False
        for title, raw in text_rows:
            value = _strip_html(str(raw or ""))
            if not value or value == "0":
                continue
            have_text = True
            row = QHBoxLayout()
            row.setSpacing(12)
            k = label(title, "Faint", size=12)
            k.setFixedWidth(84)
            k.setAlignment(Qt.AlignLeft | Qt.AlignTop)
            row.addWidget(k)
            v = label(value, "", size=13, wrap=True)
            v.setTextInteractionFlags(Qt.TextSelectableByMouse)
            row.addWidget(v, 1)
            lay.addLayout(row)
        if not shown and not have_text:
            lay.addWidget(label("暂无更多公开资料，可点击下方「编辑资料」进行人工补录。", "Muted", wrap=True))
        return frame

    def _build_timeline(self) -> QFrame | None:
        history = self.member.get("history") or []
        items: list[tuple[str, str, str]] = []
        for h in history:
            if not isinstance(h, dict):
                continue
            start = str(h.get("start") or "").strip()
            end = str(h.get("end") or "").strip()
            kind = str(h.get("type") or "经历").strip()
            team = str(h.get("team") or "").strip()
            text_val = _strip_html(str(h.get("text") or "")).replace("\n", " ").strip()
            # Each entry is a dated milestone (join / transfer / award), not
            # necessarily an ongoing tenure. Do not append "至今" to old events.
            when = start + (f" → {end}" if end and start else end if end else "")
            if not when:
                when = "时间未注明"
            tail = " · ".join(x for x in [team, kind] if x)
            items.append((when, tail, text_val or "阶段记录"))
        if not items:
            exp = _strip_html(str(self.member.get("raw_experience") or ""))
            for line in [x.strip() for x in exp.splitlines() if x.strip()]:
                items.append(("", "", line))
        if not items:
            return None
        frame, lay = self._card()
        merged_n = len(self.member.get("merged_sids") or [])
        timeline_note = f"共 {len(items)} 段经历 · 在团 / 毕业 / 队伍变动一目了然"
        if merged_n:
            timeline_note += f" · 已合并 {merged_n} 条多队记录"
        lay.addLayout(self._heading("履历时间线", timeline_note))
        for when, tail, text_val in items[:40]:
            row = QFrame()
            row.setObjectName("SubtleCard")
            rl = QHBoxLayout(row)
            rl.setContentsMargins(12, 9, 12, 9)
            rl.setSpacing(12)
            date_col = QVBoxLayout()
            date_col.setSpacing(2)
            date_col.addWidget(label(when or "经历", "", size=12, weight=700, color=self.c["accentText"]))
            if tail:
                date_col.addWidget(label(tail, "Faint", size=11))
            rl.addLayout(date_col, 0)
            body = label(text_val, "", size=13, wrap=True)
            body.setTextInteractionFlags(Qt.TextSelectableByMouse)
            rl.addWidget(body, 1)
            lay.addWidget(row)
        return frame

    def _build_related(self) -> QFrame:
        frame, lay = self._card()
        rows = self.db.query_news({"member_id": self.member_id, "sort": "time"}, limit=5, offset=0)
        lay.addLayout(self._heading("相关热点资讯", f"最近 {len(rows)} 条" if rows else ""))
        if not rows:
            lay.addWidget(label("暂时没有与她相关的已收录资讯。同步最新热点后再来看看，或直接使用 AI 创作台生成应援内容。", "Muted", wrap=True))
            return frame
        for n in rows:
            row = QFrame()
            row.setObjectName("SubtleCard")
            rl = QHBoxLayout(row)
            rl.setContentsMargins(12, 8, 10, 8)
            rl.setSpacing(8)
            tone = {"bilibili": "accent", "douyin": "violet", "weibo": "gold", "toutiao": "danger", "news": "teal"}.get(str(n.get("platform")), "outline")
            rl.addWidget(tag(str(n.get("platform_label") or "资讯"), tone))
            title = label(str(n.get("title") or "（无标题）"), "", size=13, weight=600, wrap=True)
            rl.addWidget(title, 1)
            from .formatting import fmt_datetime
            rl.addWidget(label(fmt_datetime(n.get("published_at")), "Faint", size=11))
            view = QPushButton("查看原文")
            view.setObjectName("LinkButton")
            view.setCursor(Qt.PointingHandCursor)
            nid = int(n["id"])
            view.clicked.connect(lambda checked=False, x=nid: self._open_news(x))
            rl.addWidget(view)
            lay.addWidget(row)
        return frame

    def _open_news(self, news_id: int):
        self.newsRequested.emit(int(news_id))
        self.accept()

    def _build_actions(self) -> QHBoxLayout:
        bar = QHBoxLayout()
        bar.setSpacing(8)
        hint = QLabel("资料仅供学习交流与个人收藏，请以官方发布为准。")
        hint.setObjectName("Faint")
        bar.addWidget(hint)
        bar.addStretch(1)
        gallery = QPushButton("  图集")
        gallery.setObjectName("SecondaryButton")
        gallery.setIcon(icons.icon("image", self.c["text"], 16))
        gallery.setCursor(Qt.PointingHandCursor)
        gallery.clicked.connect(self._gallery)
        bar.addWidget(gallery)
        ai = QPushButton("  AI 创作")
        ai.setObjectName("SecondaryButton")
        ai.setIcon(icons.icon("sparkles", self.c["text"], 16))
        ai.setCursor(Qt.PointingHandCursor)
        ai.clicked.connect(self._ai)
        bar.addWidget(ai)
        edit = QPushButton("  编辑资料")
        edit.setObjectName("PrimaryButton")
        edit.setIcon(icons.icon("edit", self.c["onAccent"], 16))
        edit.setCursor(Qt.PointingHandCursor)
        edit.clicked.connect(self._edit)
        bar.addWidget(edit)
        close = QPushButton("关闭")
        close.setObjectName("SecondaryButton")
        close.setCursor(Qt.PointingHandCursor)
        close.clicked.connect(self.accept)
        bar.addWidget(close)
        return bar

    def _gallery(self):
        self.galleryRequested.emit(self.member_id)
        self.accept()

    def _ai(self):
        rows = self.db.query_news({"member_id": self.member_id, "sort": "time"}, limit=6, offset=0)
        self.aiRequested.emit([int(n["id"]) for n in rows], [self.member_id])
        self.accept()

    def _edit(self):
        self.editRequested.emit(self.member_id, str(self.member.get("name") or ""))
        self.accept()


# ============================================================================ Main window
class MainWindow(QMainWindow):
    PAGE_META = [
        ("home", "首页概览", "home"),
        ("hot", "热点聚合", "flame"),
        ("members", "成员百科", "users"),
        ("history", "历史成员", "history"),
        ("cp", "CP 追溯", "heart"),
        ("gallery", "热点图集", "image"),
        ("choice", "我的心选", "star"),
        ("ai", "AI 创作台", "sparkles"),
        ("settings", "设置", "settings"),
    ]

    def __init__(self, db):
        super().__init__()
        self.db = db
        self.settings = db.get_all_settings()
        self.collecting = False
        self.worker: CollectWorker | None = None
        self.current = "home"
        self.pages: dict[str, QWidget] = {}
        self.nav_buttons: dict[str, QPushButton] = {}
        self._pending_close = False
        self._last_summary: dict | None = None
        self._applying_theme = False
        self._theme_dirty = False
        self._theme_stage_token = 0
        self._theme_queue: list[str] = []
        self._theme_snapshot: tuple[str, str | None] = ("home", None)
        self._theme_was_motion = True
        self._theme_overlay_token = 0
        self._theme_toast_pending = False
        self._transition_seq = 0
        self._transition_token = 0
        self._pending_transition: tuple[int, str, object, bool] | None = None
        self._chrome_maximized = False
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(app_icon())
        self.setWindowFlags(Qt.Window | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        # 1440×900 is both the launch size and the smallest supported canvas.
        # Smaller viewports made multi-column cards and long Chinese labels
        # collide; users can still maximise or resize larger on bigger screens.
        self.setMinimumSize(1440 + SHADOW_MARGIN * 2, 900 + SHADOW_MARGIN * 2)
        self.resize(1440 + SHADOW_MARGIN * 2, 900 + SHADOW_MARGIN * 2)

        self.auto_timer = QTimer(self)
        self.auto_timer.setSingleShot(True)
        self.auto_timer.timeout.connect(lambda: self.start_collect(manual=False))
        self._theme_timer = QTimer(self)
        self._theme_timer.setSingleShot(True)
        self._theme_timer.timeout.connect(self._theme_step)
        self._transition_timer = QTimer(self)
        self._transition_timer.setSingleShot(True)
        self._transition_timer.timeout.connect(self._run_pending_transition)

        apply_theme(QApplication.instance(), self.settings)
        # Paints frosted glass over every card/material and drives the
        # pointer-following light.  Installed before the widget tree exists so
        # theme rebuilds automatically remain under the same renderer.
        self.glass = GlassAtmosphere(self)
        self._build_ui()
        self.activity = ActivityIndicator(self)
        self.activity.set_motion(self._motion_enabled())
        self.loading_overlay = LoadingOverlay(self)
        self.loading_overlay.hidden.connect(self._on_overlay_hidden)
        self._position_overlays()
        self.show_page("home", refresh=False)
        self.reschedule_collection()
        # First-run convenience: refresh in the background when the cache is stale.
        QTimer.singleShot(1800, self._maybe_auto_collect)

    # ------------------------------------------------------------------ construction
    def _build_ui(self):
        self._create_ui_shell()
        for key, _title, _icon in self.PAGE_META:
            self._install_page(key)
        self._finish_ui()

    def _create_ui_shell(self):
        root = WindowRoot()
        self.window_root = root
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(SHADOW_MARGIN, SHADOW_MARGIN, SHADOW_MARGIN, SHADOW_MARGIN)
        outer.setSpacing(0)
        self._outer_layout = outer
        surface = WindowSurface(root, self._colors(), WINDOW_RADIUS)
        self.window_surface = surface
        surface.installEventFilter(self)
        outer.addWidget(surface)
        sl = QVBoxLayout(surface)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(0)
        self._surface_layout = sl
        self.titlebar = WindowTitleBar(self, surface)
        sl.addWidget(self.titlebar)
        body = QWidget(surface)
        body.setObjectName("AppBody")
        body.setAttribute(Qt.WA_TranslucentBackground, True)
        body.setAutoFillBackground(False)
        self._body = body
        inner = QHBoxLayout(body)
        inner.setContentsMargins(0, 0, 0, 0)
        inner.setSpacing(0)
        self.sidebar = self._build_sidebar()
        inner.addWidget(self.sidebar)
        self.stack = QStackedWidget()
        self.stack.setStyleSheet("QStackedWidget{background:transparent;border:none;}")
        inner.addWidget(self.stack, 1)
        sl.addWidget(body, 1)
        self.particles = ParticleField(
            surface, self._colors(),
            enabled=self._particles_enabled() and self._motion_enabled(),
            left_reserved=SIDEBAR_WIDTH, top_reserved=TITLEBAR_HEIGHT,
        )
        self._refresh_window_chrome()
        self.pages = {}
        self.gallery_page = None
        self.ai_page = None

    def _install_page(self, key: str):
        if key == "home":
            page = HomePage(self)
        elif key == "hot":
            page = HotNewsPage(self)
        elif key == "members":
            page = MembersPage(self)
        elif key == "history":
            page = HistoryMembersPage(self)
        elif key == "cp":
            page = CpTracePage(self)
            page.hotSearchRequested.connect(self.open_hot_search)  # type: ignore[attr-defined]
            page.galleryRequested.connect(self.open_cp_gallery)  # type: ignore[attr-defined]
            page.sourceRequested.connect(self._open_external_url)  # type: ignore[attr-defined]
        elif key == "gallery":
            page = GalleryPage(self)
        elif key == "choice":
            page = MyChoicePage(self)
        elif key == "ai":
            page = AIPage(self)
        else:
            page = SettingsPage(self)
        self.pages[key] = page
        self.stack.addWidget(page)
        return page

    def _finish_ui(self):
        self.gallery_page = self.pages["gallery"]
        self.ai_page = self.pages["ai"]
        settings_page = self.pages["settings"]
        settings_page.appearanceChanged.connect(self._schedule_appearance_apply)  # type: ignore[attr-defined]
        settings_page.dataChanged.connect(self._schedule_data_refresh)  # type: ignore[attr-defined]
        self.toast_widget = Toast(self)
        self.toast_widget.setObjectName("Toast")
        self.toast_widget.raise_()

    def _build_sidebar(self) -> QFrame:
        c = self._colors()
        side = QFrame()
        side.setObjectName("Sidebar")
        side.setFixedWidth(232)
        lay = QVBoxLayout(side)
        lay.setContentsMargins(18, 14, 18, 18)
        lay.setSpacing(5)

        def add_section(text: str):
            sec = QLabel(text)
            sec.setObjectName("SidebarSection")
            lay.addWidget(sec)
            lay.addSpacing(3)

        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        self.nav_buttons = {}
        add_section("工作台")
        for key in ("home", "hot"):
            self._add_nav(side, lay, key, c)
        lay.addSpacing(14)
        add_section("探索与收藏")
        for key in ("members", "history", "cp", "gallery"):
            self._add_nav(side, lay, key, c)
        self._add_nav(side, lay, "choice", c)
        lay.addSpacing(14)
        add_section("智能创作")
        self._add_nav(side, lay, "ai", c)
        lay.addSpacing(14)
        add_section("偏好")
        self._add_nav(side, lay, "settings", c)
        lay.addStretch(1)

        status = QFrame()
        status.setObjectName("SubtleCard")
        status.setStyleSheet("QFrame#SubtleCard { background: rgba(255,255,255,0.06); border: 1px solid rgba(255,255,255,0.09); border-radius: 12px; }")
        sl = QVBoxLayout(status)
        sl.setContentsMargins(12, 10, 12, 10)
        sl.setSpacing(5)
        self.status_label = QLabel("● 本地数据已就绪")
        self.status_label.setObjectName("SidebarStatus")
        self.status_label.setWordWrap(True)
        sl.addWidget(self.status_label)
        self.status_detail = QLabel(f"资讯与成员档案均为本地存储\n数据目录点击「设置 → 关于」查看")
        self.status_detail.setObjectName("SidebarFooter")
        self.status_detail.setWordWrap(True)
        sl.addWidget(self.status_detail)
        lay.addWidget(status)
        lay.addSpacing(8)

        resolved = str(QApplication.instance().property("sibaTheme") or "light")
        self.theme_btn = QPushButton("  切换为深色模式" if resolved == "light" else "  切换为浅色模式")
        self.theme_btn.setObjectName("ThemeMini")
        self.theme_btn.setIcon(icons.icon("moon" if resolved == "light" else "sun", c["sidebarText"], 15))
        self.theme_btn.setCursor(Qt.PointingHandCursor)
        self.theme_btn.clicked.connect(self._quick_toggle_theme)
        lay.addWidget(self.theme_btn)
        ver = QLabel(f"v{__version__}  ·  本地优先 · 数据不上传")
        ver.setObjectName("SidebarFooter")
        ver.setAlignment(Qt.AlignCenter)
        lay.addSpacing(2)
        lay.addWidget(ver)
        return side

    def _add_nav(self, side: QFrame, lay: QVBoxLayout, key: str, c: dict):
        title, icon_name = next((t, i) for k, t, i in self.PAGE_META if k == key)
        b = QPushButton("  " + title)
        b.setObjectName("NavButton")
        b.setCheckable(True)
        b.setCursor(Qt.PointingHandCursor)
        b.setIconSize(QSize(18, 18))
        b.setIcon(icons.icon(icon_name, c["sidebarText"], 18))
        b.setMinimumHeight(42)
        b.clicked.connect(lambda checked=False, k=key: self.show_page(k))
        self.nav_buttons[key] = b
        self.nav_group.addButton(b)
        lay.addWidget(b)

    def _colors(self) -> dict:
        return palette(str(QApplication.instance().property("sibaTheme") or "light"))

    def _update_nav(self):
        c = self._colors()
        for key, title, icon_name in self.PAGE_META:
            b = self.nav_buttons.get(key)
            if b is None:
                continue
            b.blockSignals(True)
            b.setChecked(key == self.current)
            b.blockSignals(False)
            b.setIcon(icons.icon(icon_name, "#FFFFFF" if key == self.current else c["sidebarText"], 18))

    def _update_status(self, text: str | None = None):
        if not hasattr(self, "status_label"):
            return
        if self.collecting:
            self.status_label.setText("● " + (text or "正在同步最新热点…"))
            return
        self.status_label.setText(text or "● 本地数据已就绪")
        try:
            last = int(self.db.get_setting("last_success", "0") or 0)
        except ValueError:
            last = 0
        if last:
            when = datetime.fromtimestamp(last).strftime("%m-%d %H:%M")
            seed = self.db.get_setting("initialized", "0") != "1"
            self.status_detail.setText(("已载入离线快照 · 可先浏览\n联网后可手动同步最新热点" if seed else f"最近成功同步 {when}\n离线也可浏览已缓存内容"))
        else:
            self.status_detail.setText("已载入离线快照 · 可先浏览\n联网后可手动同步最新热点")

    # ------------------------------------------------------------------ navigation
    def _motion_enabled(self) -> bool:
        return str(self.settings.get("motion", "1")).strip().lower() not in ("0", "false", "off", "no")

    def _particles_enabled(self) -> bool:
        return str(self.settings.get("particles", "1")).strip().lower() not in ("0", "false", "off", "no")

    def _refresh_window_chrome(self):
        """Re-tint every piece of custom chrome without rebuilding the window."""
        root = getattr(self, "window_root", None)
        surface = getattr(self, "window_surface", None)
        titlebar = getattr(self, "titlebar", None)
        if root is None or surface is None or titlebar is None:
            return
        c = self._colors()
        hard_max = bool(getattr(self, "_chrome_maximized", False))
        radius = 0 if hard_max else WINDOW_RADIUS
        margin = 0 if hard_max else SHADOW_MARGIN
        root.set_chrome_palette(c)
        root.set_frame_state(margin, radius, hard_max)
        if hasattr(self, "_outer_layout"):
            self._outer_layout.setContentsMargins(margin, margin, margin, margin)
        surface.set_chrome_palette(c)
        surface.set_radius(radius)
        titlebar.set_palette(c, radius)
        glass = getattr(self, "glass", None)
        if glass is not None:
            glass.set_palette(c)
        if hasattr(self, "sidebar"):
            self.sidebar.setStyleSheet(
                f"QFrame#Sidebar{{background:{c['sidebar']};border:none;border-bottom-left-radius:{int(radius)}px;}}"
            )
        particles = getattr(self, "particles", None)
        if particles is not None:
            particles.set_chrome_palette(c)
            particles.setGeometry(surface.rect())
            particles.lower()

    def _apply_window_state(self):
        hard_max = bool(self.isMaximized() or self.isFullScreen())
        if hard_max == bool(getattr(self, "_chrome_maximized", False)) and hasattr(self, "_outer_layout"):
            # State did not change, but the first call still needs to tint the chrome.
            pass
        self._chrome_maximized = hard_max
        self._refresh_window_chrome()
        self._position_overlays()
        self.update()

    def _toggle_maximize(self):
        if self.isMaximized() or self.isFullScreen():
            self.showNormal()
        else:
            self.showMaximized()

    # Win32 non-client hit-test results. Keeping this as a small pure helper
    # makes resize grips and draggable caption areas straightforward to test.
    def _native_hit_test(self, local: QPoint) -> int:
        surface = getattr(self, "window_surface", None)
        if surface is None:
            return 1
        origin = surface.mapTo(self, QPoint(0, 0))
        sr = QRect(origin, surface.size())
        if not sr.contains(local):
            return -1  # HTTRANSPARENT for the painted shadow margin
        x, y = local.x() - origin.x(), local.y() - origin.y()
        w, h = sr.width(), sr.height()
        if not self._chrome_maximized:
            edge, corner = 8, 18
            if x <= edge and y <= corner:
                return 13  # HTTOPLEFT
            if x >= w - edge - 1 and y <= corner:
                return 14  # HTTOPRIGHT
            if x <= corner and y >= h - edge - 1:
                return 16  # HTBOTTOMLEFT
            if x >= w - corner - 1 and y >= h - edge - 1:
                return 17  # HTBOTTOMRIGHT
            if x <= edge:
                return 10  # HTLEFT
            if x >= w - edge - 1:
                return 11  # HTRIGHT
            if y <= edge:
                return 12  # HTTOP
            if y >= h - edge - 1:
                return 15  # HTBOTTOM
        if 0 <= y < TITLEBAR_HEIGHT:
            titlebar = getattr(self, "titlebar", None)
            if titlebar is not None:
                for button in titlebar.controls:
                    br = QRect(button.mapTo(self, QPoint(0, 0)), button.size())
                    if br.contains(local):
                        return 1  # HTCLIENT: caption buttons keep their clicks
            return 2  # HTCAPTION: native drag, double-click maximize and snap
        return 1

    def nativeEvent(self, eventType, message):
        # WM_NCHITTEST (0x0084): let Windows drive move/resize while Qt paints
        # all the visible chrome. Only QCursor's logical position is needed.
        if sys.platform == "win32" and message is not None:
            try:
                msg = wintypes.MSG.from_address(int(message))
                if msg.message == 0x0084:
                    local = self.mapFromGlobal(QCursor.pos())
                    return True, int(self._native_hit_test(local))
            except Exception:
                pass
        return super().nativeEvent(eventType, message)

    @staticmethod
    def _loading_copy(name: str) -> tuple[str, str]:
        copy = {
            "home": ("正在打开「首页概览」", "正在整理今日热点与成员动态…"),
            "hot": ("正在打开「热点聚合」", "正在筛选最新资讯与热度排行…"),
            "members": ("正在打开「成员百科」", "正在载入成员档案与履历…"),
            "history": ("正在打开「历史成员」", "正在翻阅往期档案与公开史料…"),
            "cp": ("正在打开「CP 追溯」", "正在展开关系档案、公开线索与来源…"),
            "gallery": ("正在打开「热点图集」", "正在整理图集与缩略图…"),
            "choice": ("正在打开「我的心选」", "正在汇总你关注的成员、搭档、团队与关键词…"),
            "ai": ("正在打开「AI 创作台」", "正在准备创作工作台与历史稿件…"),
            "settings": ("正在打开「设置」", "正在读取你的外观与偏好设置…"),
        }
        return copy.get(name, ("正在准备页面", "正在整理内容，请稍候…"))

    def show_page(self, name: str, arg=None, refresh: bool = True, animate: bool | None = None):
        if name not in self.pages:
            name = "home"
        if self._applying_theme and hasattr(self, "loading_overlay"):
            # A full-window transition owns the screen until it settles. Remember
            # the latest requested destination and land there when it finishes.
            self._theme_snapshot = (name, arg if name == "settings" else None)
            self.current = name
            self._update_nav()
            return
        if animate is None:
            animate = bool(self.isVisible() and self._motion_enabled() and not self._applying_theme and hasattr(self, "loading_overlay"))
        if not animate:
            self._cancel_pending_transition()
            self._show_page_now(name, arg, refresh)
            return

        # Paint a branded veil on the very next frame, then do the synchronous
        # page construction behind it. A newer click supersedes the queued job.
        self._transition_seq += 1
        token = self._transition_seq
        self._transition_token = token
        self.current = name
        self._update_nav()
        self._position_overlays()
        title, subtitle = self._loading_copy(name)
        glass = getattr(self, "glass", None)
        if glass is not None:
            glass.suspend()
        overlay_token = self.loading_overlay.begin(title, subtitle, mode="page", full=False, colors=self._colors(), animated=True, min_ms=260)
        # Overlay tokens are global (shared with theme transitions); keep the
        # one issued for THIS page request instead of assuming they are equal.
        self._pending_transition = (token, overlay_token, name, arg, bool(refresh))
        self._transition_timer.start(70)

    def _cancel_pending_transition(self):
        self._transition_timer.stop()
        self._pending_transition = None
        self._transition_token = 0
        overlay = getattr(self, "loading_overlay", None)
        if overlay is not None and overlay.isVisible() and not overlay.is_full:
            overlay.finish(overlay.token)

    def _run_pending_transition(self):
        job = self._pending_transition
        self._pending_transition = None
        if job is None:
            return
        token, overlay_token, name, arg, refresh = job
        if token != self._transition_token or name not in self.pages:
            return
        overlay = self.loading_overlay
        if overlay_token != overlay.token or overlay.is_full:
            return
        self._show_page_now(name, arg, refresh)
        overlay.finish(overlay_token)

    def _show_page_now(self, name: str, arg=None, refresh: bool = True):
        if name not in self.pages:
            name = "home"
        self.current = name
        page = self.pages[name]
        self.stack.setCurrentWidget(page)
        if name == "settings":
            if arg:
                try:
                    page.open_section(str(arg))  # type: ignore[attr-defined]
                except Exception:
                    pass
            if refresh:
                try:
                    page.on_collection_finished(self._last_summary)  # type: ignore[attr-defined]
                except Exception:
                    pass
        elif refresh:
            try:
                if name == "home":
                    page.refresh()
                elif name == "hot":
                    member_query = arg.get("search") if isinstance(arg, dict) else ""
                    if member_query:
                        page.search_member(
                            str(member_query),
                            live_query=str(arg.get("live_query") or ""),
                            curated=bool(arg.get("curated")),
                        )
                    else:
                        page.refresh(reset_page=False)
                elif name == "members":
                    page.refresh()  # type: ignore[attr-defined]
                elif name == "history":
                    page.refresh()  # type: ignore[attr-defined]
                elif name == "cp":
                    page.refresh()  # type: ignore[attr-defined]
                elif name == "choice":
                    page.refresh()  # type: ignore[attr-defined]
                elif name == "gallery":
                    page.refresh(reset_page=False)  # type: ignore[attr-defined]
                elif name == "ai":
                    page.refresh()  # type: ignore[attr-defined]
            except Exception:
                # A failed page refresh must never take the whole desktop app down.
                self._log_exception("refresh page " + name)
        if name == "hot" and arg == "pick":
            if hasattr(page, "begin_pick_mode"):
                page.begin_pick_mode()
        self._update_nav()

    def open_hot_search(self, keyword: str, live_query: str = "", curated: bool = False):
        """Jump to the hot feed and start a fresh lookup for this keyword.

        Curated CP cards can supply a contextual public-index phrase and mark
        the lookup as curated; ordinary member/history lookups keep strict
        title-or-uploader matching on the visible keyword.
        """
        keyword = re.sub(r"\s+", " ", str(keyword or "")).strip()
        if not keyword:
            return
        # The hot page consumes the query during _show_page_now, behind the page
        # loading veil when motion is enabled, so the reveal already shows the
        # member's name in the search box and the live-search HUD is running.
        self.show_page("hot", arg={"search": keyword, "live_query": str(live_query or ""), "curated": bool(curated)})

    def _log_exception(self, where: str):
        import traceback
        try:
            from .config import log_path
            with open(log_path(), "a", encoding="utf-8") as f:
                f.write(f"\n[{datetime.now().isoformat(timespec='seconds')}] {where}\n" + traceback.format_exc())
        except Exception:
            traceback.print_exc()

    # ------------------------------------------------------------------ appearance / data refresh
    def _quick_toggle_theme(self):
        current = str(QApplication.instance().property("sibaTheme") or "light")
        self.db.set_setting("theme", "dark" if current == "light" else "light")
        self._schedule_appearance_apply()

    def _schedule_appearance_apply(self):
        if self._applying_theme:
            self._theme_dirty = True
            return
        self._applying_theme = True
        self._theme_dirty = False
        self._cancel_pending_transition()
        QTimer.singleShot(0, self._begin_appearance_transition)

    def _begin_appearance_transition(self):
        if not self._applying_theme or not hasattr(self, "loading_overlay"):
            return
        self._theme_stage_token += 1
        token = self._theme_stage_token
        self._theme_dirty = False
        old_page = self.pages.get(self.current)
        old_section = getattr(old_page, "section", "appearance") if self.current == "settings" else None
        self._theme_snapshot = (self.current, old_section)
        was_motion = self._motion_enabled()
        self.settings = self.db.get_all_settings()
        animated = bool(was_motion or self._motion_enabled())
        self._theme_was_motion = animated
        target_name = resolve_palette_name(self.settings)
        target_colors = palette(target_name)
        title = "正在切换外观"
        if target_name == "dark":
            subtitle = "正在进入深色模式 · 调校每一处色彩与字体…"
        else:
            subtitle = "正在点亮浅色界面 · 更新布局与字体…"
        self._theme_toast_pending = False
        glass = getattr(self, "glass", None)
        if glass is not None:
            glass.suspend()
        self._theme_overlay_token = self.loading_overlay.begin(
            title, subtitle, mode="theme", full=True, colors=target_colors,
            animated=animated, min_ms=420,
        )
        self._position_overlays()
        self.loading_overlay.raise_()
        # Let the new-colour veil fade in for a few frames before the rebuild starts.
        QTimer.singleShot(85 if animated else 0, lambda tok=token: self._theme_rebuild_begin(tok))

    def _theme_rebuild_begin(self, token: int):
        if token != self._theme_stage_token or not self._applying_theme:
            return
        self.activity.set_motion(self._motion_enabled())
        # A live search belongs to the old page; stop it and its HUD before the
        # old widget tree is queued for deletion.
        old_hot = self.pages.get("hot")
        if old_hot is not None and getattr(old_hot, "_live_worker", None) is not None:
            try:
                old_hot.shutdown()  # type: ignore[attr-defined]
            except Exception:
                self._log_exception("shutdown search during theme rebuild")
        self.activity.stop("search")
        old_particles = getattr(self, "particles", None)
        if old_particles is not None:
            try:
                old_particles.stop()
            except Exception:
                pass
        old = self.takeCentralWidget()
        if old is not None:
            old.hide()
            old.deleteLater()
        old_toast = getattr(self, "toast_widget", None)
        if old_toast is not None:
            old_toast.hide()
            old_toast.deleteLater()
            self.toast_widget = None
        old_group = getattr(self, "nav_group", None)
        if old_group is not None:
            old_group.deleteLater()
        # Inline label weights read this property while the new tree is being
        # constructed, so publish the incoming profile before building it.
        QApplication.instance().setProperty(
            "sibaFontWeight", FONT_WEIGHT_BASE[resolve_font_weight(self.settings)]
        )
        self._create_ui_shell()
        self._theme_queue = [key for key, _title, _icon in self.PAGE_META]
        self._position_overlays()
        self.loading_overlay.raise_()
        # Return to the event loop first so deleteLater() really destroys the
        # old tree. Restyling hundreds of doomed widgets was the biggest stall.
        QTimer.singleShot(18 if self._theme_was_motion else 0, lambda tok=token: self._theme_apply_style(tok))

    def _theme_apply_style(self, token: int):
        if token != self._theme_stage_token or not self._applying_theme:
            return
        apply_theme(QApplication.instance(), self.settings)
        self._refresh_window_chrome()
        # The shell is built before the new palette is applied (so stylesheets
        # do not touch the doomed old tree). Refresh the one sidebar control
        # whose caption/icon were chosen from the palette at construction time.
        resolved = str(QApplication.instance().property("sibaTheme") or "light")
        if getattr(self, "theme_btn", None) is not None:
            self.theme_btn.setText("  切换为深色模式" if resolved == "light" else "  切换为浅色模式")
            self.theme_btn.setIcon(icons.icon("moon" if resolved == "light" else "sun", self._colors()["sidebarText"], 15))
        self.setWindowIcon(app_icon())
        self._theme_step()

    def _theme_step(self):
        token = self._theme_stage_token
        if not self._applying_theme or not self._theme_queue:
            if self._applying_theme and token:
                self._finish_theme_rebuild(token)
            return
        key = self._theme_queue.pop(0)
        try:
            self._install_page(key)
        except Exception:
            self._log_exception("theme rebuild " + key)
        if self._theme_queue:
            # Yield to the GUI loop between pages so the ring, breathing logo
            # and travelling highlight keep moving instead of freezing.
            self._theme_timer.start(20 if self._theme_was_motion else 0)
        else:
            self._finish_theme_rebuild(token)

    def _finish_theme_rebuild(self, token: int):
        if token != self._theme_stage_token:
            return
        self._finish_ui()
        current, old_section = self._theme_snapshot
        if current not in self.pages:
            current = "home"
        self._show_page_now(current, old_section if current == "settings" else None, refresh=False)
        self._sync_collect_controls()
        self._update_status()
        self.activity.set_motion(self._motion_enabled())
        self._position_overlays()
        self.loading_overlay.raise_()
        self._applying_theme = False
        self._theme_toast_pending = True
        self.loading_overlay.finish(self._theme_overlay_token)
        if self._theme_dirty:
            self._theme_dirty = False
            self._applying_theme = True
            QTimer.singleShot(0, self._begin_appearance_transition)

    def _on_overlay_hidden(self):
        if self._theme_toast_pending:
            self._theme_toast_pending = False
            self.toast("外观设置已生效", "success")

    def _position_overlays(self):
        overlay = getattr(self, "loading_overlay", None)
        activity = getattr(self, "activity", None)
        if overlay is None or activity is None:
            return
        surface = getattr(self, "window_surface", None)
        particles = getattr(self, "particles", None)
        if particles is not None and surface is not None:
            particles.setGeometry(surface.rect())
        surface_rect = self.rect()
        if surface is not None:
            surface_rect = QRect(surface.mapTo(self, QPoint(0, 0)), surface.size())
        stack = getattr(self, "stack", None)
        if stack is not None and stack.width() > 10 and stack.height() > 10:
            area = QRect(stack.mapTo(self, QPoint(0, 0)), stack.size())
        else:
            area = self.rect().adjusted(232, 0, 0, 0)
        if overlay.is_full:
            overlay.setGeometry(surface_rect)
        else:
            overlay.setGeometry(area)
        if surface is not None and hasattr(overlay, "set_clip_shape"):
            radius = 0.0 if self._chrome_maximized else float(WINDOW_RADIUS)
            shape = QPainterPath()
            shape.addRoundedRect(QRectF(surface_rect), radius, radius)
            overlay.set_clip_shape(shape)
        activity.setGeometry(area)

    def _schedule_data_refresh(self):
        QTimer.singleShot(0, self._refresh_data_pages)

    def _refresh_data_pages(self):
        for key, page in list(self.pages.items()):
            if key in ("settings", "ai"):
                continue
            try:
                if key == "home":
                    page.refresh()
                elif key == "hot":
                    page.refresh(reset_page=False)  # type: ignore[attr-defined]
                elif key == "members":
                    page.refresh()  # type: ignore[attr-defined]
                elif key == "gallery":
                    page.refresh(reset_page=False)  # type: ignore[attr-defined]
                elif key == "choice":
                    page.refresh()  # type: ignore[attr-defined]
            except Exception:
                self._log_exception("data refresh " + key)

    # ------------------------------------------------------------------ dialogs / AI bridge
    def open_news_detail(self, news_id: int):
        dlg = NewsDetailDialog(self.db, int(news_id), self)
        dlg.generateRequested.connect(self.open_ai_dialog)
        dlg.memberRequested.connect(self.open_member_detail)
        dlg.exec()
        # Detail dialog may have toggled favourite? It is read-only; refresh list quietly.
        if self.current == "hot":
            try:
                self.pages["hot"].refresh(reset_page=False)  # type: ignore[attr-defined]
            except Exception:
                pass

    def open_member_detail(self, member_id: int):
        dlg = MemberDetailDialog(self.db, int(member_id), self)
        dlg.editRequested.connect(self._edit_member_by_id)
        dlg.aiRequested.connect(self.open_ai_dialog)
        dlg.newsRequested.connect(self.open_news_detail)
        dlg.galleryRequested.connect(self._gallery_for_member)
        dlg.exec()

    def _gallery_for_member(self, member_id: int):
        page = self.pages.get("gallery")
        if page is not None and hasattr(page, "open_member"):
            try:
                if not page.open_member(int(member_id)):  # type: ignore[attr-defined]
                    return
            except Exception:
                self._log_exception("open gallery for member")
                return
        self.show_page("gallery")

    def open_history_gallery(self, name: str):
        """Jump to the gallery with a fresh name-based lookup for an archived member."""
        keyword = re.sub(r"\s+", " ", str(name or "")).strip()
        if not keyword:
            return
        page = self.pages.get("gallery")
        if page is not None and hasattr(page, "open_history_member"):
            try:
                if not page.open_history_member(keyword):  # type: ignore[attr-defined]
                    return
            except Exception:
                self._log_exception("open gallery for historical member")
                self.toast("打开历史成员图集失败，请稍后重试", "error")
                return
        self.show_page("gallery")

    def open_cp_gallery(self, name: str):
        """Search already-collected public photos for a person shown in CP records."""
        keyword = re.sub(r"\s+", " ", str(name or "")).strip()
        if not keyword:
            return
        page = self.pages.get("gallery")
        if page is not None and hasattr(page, "open_cp_member"):
            try:
                if not page.open_cp_member(keyword):  # type: ignore[attr-defined]
                    return
            except Exception:
                self._log_exception("open gallery for CP member")
                self.toast("打开相关成员图集失败，请稍后重试", "error")
                return
        self.show_page("gallery")

    def _open_external_url(self, url: str):
        if not url:
            return
        if not QDesktopServices.openUrl(QUrl(url)):
            self.toast("无法打开默认浏览器，请检查系统默认应用设置", "warning")

    def notify_follow_changed(self, source: str = ""):
        """Refresh dependent follow indicators after a local watch-list toggle."""
        if source != "choice":
            choice = self.pages.get("choice")
            if choice is not None and hasattr(choice, "refresh"):
                try:
                    choice.refresh()
                except Exception:
                    self._log_exception("refresh my choice")
        if source != "cp":
            cp = self.pages.get("cp")
            if cp is not None and hasattr(cp, "sync_follow_states"):
                try:
                    cp.sync_follow_states()
                except Exception:
                    pass
        if source != "members":
            members = self.pages.get("members")
            if members is not None and hasattr(members, "_render_detail") and self.current == "members":
                try:
                    members._render_detail()
                except Exception:
                    pass

    def _edit_member_by_id(self, member_id: int, _name: str = ""):
        member = self.db.get_member(int(member_id))
        if not member:
            return
        from .pages_core import MemberEditDialog
        dlg = MemberEditDialog(self.db, member, self)
        if dlg.exec() == QDialog.Accepted:
            self.toast("成员资料已更新", "success")
            for key in ("members", "home"):
                try:
                    self.pages[key].refresh()
                except Exception:
                    pass
            if self.current == "members":
                self.open_member_detail(member_id)

    def open_ai_dialog(self, news_ids: list[int], preselect_member_ids: list[int] | None = None):
        self.show_page("ai", refresh=False)
        self.pages["ai"].load_materials([int(x) for x in (news_ids or [])], preselect_member_ids=[int(x) for x in (preselect_member_ids or [])])  # type: ignore[attr-defined]

    def open_ai_materials(self, news_ids: list[int]):
        self.open_ai_dialog(news_ids)

    # ------------------------------------------------------------------ toasts
    def toast(self, message: str, kind: str = "success", duration: int = 3200):
        tw = getattr(self, "toast_widget", None)
        if tw is None:
            return
        icon_name = {"success": "check", "error": "alert", "warning": "alert", "info": "info"}.get(kind, "info")
        tw.show_message(str(message), kind, int(duration))

    # ------------------------------------------------------------------ collection
    def reschedule_collection(self):
        self.auto_timer.stop()
        settings = self.db.get_all_settings()
        if str(settings.get("auto_collect", "1")) != "1":
            return
        try:
            hours = max(1, min(24, int(float(settings.get("interval_hours", "12") or 12))))
        except (TypeError, ValueError):
            hours = 12
        self.auto_timer.start(hours * 3600 * 1000)

    def _maybe_auto_collect(self):
        if self.collecting or os.environ.get("SIBA_NEWS_NO_AUTO_COLLECT") == "1":
            return
        if str(self.db.get_setting("auto_collect", "1")) != "1":
            return
        try:
            last = int(self.db.get_setting("last_refresh", "0") or 0)
        except ValueError:
            last = 0
        try:
            hours = max(1, int(float(self.db.get_setting("interval_hours", "12") or 12)))
        except (TypeError, ValueError):
            hours = 12
        if time.time() - last >= hours * 3600:
            self.start_collect(manual=False)

    def start_collect(self, manual: bool = True):
        if self.collecting:
            if manual:
                self.toast("正在同步最新热点，请稍候完成", "info")
            return
        self.collecting = True
        self._last_summary = None
        self._update_status("正在连接公开数据源…")
        self._sync_collect_controls()
        self.activity.start("collect", "正在同步最新热点", "正在连接公开数据源…")
        worker = CollectWorker(self.db, self)
        self.worker = worker
        worker.progress.connect(lambda info: self._on_collect_progress(dict(info or {})))
        worker.result.connect(self._on_collect_result)
        worker.problem.connect(self._on_collect_problem)
        worker.finished.connect(self._on_collect_finished)
        worker.start()
        if manual:
            self.toast("已开始同步最新热点，采集在后台进行，期间可继续浏览", "info")

    def _sync_collect_controls(self):
        for key in ("home", "hot", "members"):
            page = self.pages.get(key)
            if page is None:
                continue
            try:
                if key == "home":
                    page.refresh_btn.setText("  正在同步…" if self.collecting else "  同步最新热点")
                    page.refresh_btn.setEnabled(not self.collecting)
                elif key == "hot":
                    page._update_collect_state()
                elif key == "members":
                    page.sync_btn.setText("  正在同步…" if self.collecting else "  同步成员与资讯") if hasattr(page, "sync_btn") else None
                    if hasattr(page, "sync_btn"):
                        page.sync_btn.setEnabled(not self.collecting)
            except Exception:
                pass

    def _on_collect_progress(self, info: dict):
        text = str(info.get("text") or "正在同步…")
        self._update_status(text)
        self.activity.update_job("collect", title="正在同步最新热点", detail=text)
        # Keep the settings source panel alive while the worker reports each stage.
        page = self.pages.get("settings")
        if page is not None and hasattr(page, "_render_collection_status"):
            try:
                page._render_collection_status()  # type: ignore[attr-defined]
            except Exception:
                pass

    def _on_collect_result(self, summary: dict):
        self._last_summary = dict(summary or {})

    def _on_collect_problem(self, message: str):
        self._last_summary = {"status": "error", "errors": [message], "new_count": 0, "new_items": []}

    def _on_collect_finished(self):
        worker = self.worker
        self.worker = None
        self.collecting = False
        if worker is not None:
            worker.deleteLater()
        summary = self._last_summary or {"status": "error", "new_count": 0, "errors": ["同步被中断或未返回结果"]}
        self._refresh_data_pages()
        settings_page = self.pages.get("settings")
        if settings_page is not None and hasattr(settings_page, "on_collection_finished"):
            try:
                settings_page.on_collection_finished(summary)  # type: ignore[attr-defined]
            except Exception:
                pass
        self._sync_collect_controls()
        self._update_status()
        self.activity.stop("collect")
        notify = self.db.get_setting("notify_on_finish", "1") == "1"
        status = str(summary.get("status") or "")
        new_count = int(summary.get("new_count") or 0)
        errors = summary.get("errors") or []
        filtered = int(summary.get("filtered_count") or 0)
        if notify and not self._pending_close:
            if new_count > 0:
                extra = f"，过滤 {filtered} 条" if filtered else ""
                kind = "warning" if status in ("partial", "error", "limited") or errors else "success"
                self.toast(f"同步完成：新增 {new_count} 条资讯{extra}" + ("（部分来源暂不可用）" if kind == "warning" else ""), kind, 4200)
            elif errors and status == "error":
                self.toast("本次同步未成功：" + str(errors[-1])[:70], "error", 4600)
            elif errors:
                self.toast(f"本次暂无新增，{len(errors)} 个来源暂时不可用", "warning", 4200)
            elif status == "limited":
                self.toast("资讯来源暂时受限，本次未获取到新内容，请稍后重试", "warning", 4200)
            else:
                self.toast("同步完成：暂无新增资讯，已是最新", "info", 3200)
        if self.current == "settings":
            try:
                self.pages["settings"].on_collection_finished(summary)  # type: ignore[attr-defined]
            except Exception:
                pass
        if self._pending_close:
            self._pending_close = False
            QTimer.singleShot(0, self.close)

    # ------------------------------------------------------------------ events
    def eventFilter(self, obj, event):
        if obj is getattr(self, "window_surface", None) and event.type() == QEvent.Resize:
            particles = getattr(self, "particles", None)
            if particles is not None:
                particles.setGeometry(obj.rect())
            self._position_overlays()
        return super().eventFilter(obj, event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        particles = getattr(self, "particles", None)
        surface = getattr(self, "window_surface", None)
        if particles is not None and surface is not None:
            particles.setGeometry(surface.rect())
        self._position_overlays()
        tw = getattr(self, "toast_widget", None)
        if tw is not None and tw.isVisible():
            tw.reposition()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.WindowStateChange and hasattr(self, "window_surface"):
            self._apply_window_state()

    def closeEvent(self, event):
        if self.collecting and self.worker is not None and self.worker.isRunning():
            self._pending_close = True
            self.worker.cancel()
            self._update_status("正在安全停止同步并退出…")
            self.toast("正在停止后台同步，完成后将自动关闭", "info", 3000)
            event.ignore()
            return
        self.auto_timer.stop()
        particles = getattr(self, "particles", None)
        if particles is not None:
            particles.stop()
        overlay = getattr(self, "loading_overlay", None)
        if overlay is not None:
            overlay.cancel()
        activity = getattr(self, "activity", None)
        if activity is not None:
            activity.clear()
        hot = getattr(self, "pages", {}).get("hot")
        if hot is not None and hasattr(hot, "shutdown"):
            hot.shutdown()
        try:
            self.db.close_thread_connection()
        except Exception:
            pass
        event.accept()
        super().closeEvent(event)
