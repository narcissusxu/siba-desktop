"""Overview, hot-news feed and member encyclopedia pages."""
from __future__ import annotations

import json
import re
from datetime import datetime

from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget)

from . import icons
from .config import FONT_SCALES, RANGE_LABEL, SORT_LABEL, STATUS_LIST, platform_label
from .dialog_chrome import FramelessDialog
from .dialogs import AIHistoryDialog, NewsDetailDialog
from .formatting import fmt_datetime, relative_time, truncate
from .image_cache import AvatarWidget, ImageLabel
from .member_utils import normalize_weibo_uid, weibo_profile_url
from .motion import SnapshotCrossfade
from .tasks import LiveSearchWorker
from .theme import palette, scaled_weight
from .widgets import (Banner, ChipButton, EmptyState, IconChip, NewsCard, PageJumpControl, SearchBox, SegmentedControl, StatCard, ToggleSwitch, clear_layout, hline, icon_button, label, tag)


def theme_colors() -> dict:
    return palette(QApplication.instance().property("sibaTheme") or "light")


TONE_BY_PLATFORM = {"bilibili": "accent", "news360": "gold", "xiaohongshu": "danger", "douyin": "violet", "weibo": "gold", "toutiao": "danger", "news": "teal", "bing": "teal"}


class ClickableFrame(QFrame):
    clicked = Signal()

    def __init__(self, object_name: str = "Card", parent=None):
        super().__init__(parent)
        self.setObjectName(object_name)
        self.setCursor(Qt.PointingHandCursor)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(event)


def page_header(title: str, subtitle: str, right_layout: QHBoxLayout | None = None) -> QWidget:
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(10)
    col = QVBoxLayout()
    col.setSpacing(2)
    col.addWidget(label(title, "PageTitle"))
    sub = label(subtitle, "Muted", wrap=True)
    col.addWidget(sub)
    lay.addLayout(col, 1)
    if right_layout is not None:
        lay.addLayout(right_layout)
    w.subtitle_label = sub  # type: ignore[attr-defined]
    return w


def section_header(title: str, more_text: str = "", callback=None, hint: str = "") -> QWidget:
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(8)
    h.addWidget(label(title, "SectionTitle"))
    if hint:
        h.addWidget(label(hint, "Faint"))
    h.addStretch(1)
    if more_text:
        b = QPushButton(more_text + "  →")
        b.setObjectName("LinkButton")
        b.setCursor(Qt.PointingHandCursor)
        if callback:
            b.clicked.connect(callback)
        h.addWidget(b)
    return w


def _refresh_btn(c: dict, text: str = "同步最新热点") -> QPushButton:
    b = QPushButton("  " + text)
    b.setObjectName("PrimaryButton")
    b.setIcon(icons.icon("refresh", c["onAccent"], 16))
    b.setCursor(Qt.PointingHandCursor)
    return b


# ============================================================================ Home
class TopStoryCard(ClickableFrame):
    def __init__(self, news: dict, members: list[dict], c: dict, rank: int, parent=None):
        super().__init__("Card", parent)
        self.news = news
        self.setMinimumHeight(238)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        img = ImageLabel(placeholder=news.get("title") or "热点", radius=14)
        img.setFixedHeight(118)
        img.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        img.set_image(news.get("image_url") or "", news.get("image_path") or "", news.get("title") or "")
        lay.addWidget(img)
        body = QVBoxLayout()
        body.setContentsMargins(13, 10, 13, 12)
        body.setSpacing(6)
        row = QHBoxLayout()
        row.setSpacing(5)
        row.addWidget(tag(news.get("platform_label") or platform_label(news.get("platform")), TONE_BY_PLATFORM.get(news.get("platform"), "info")))
        row.addStretch(1)
        heat_row = QHBoxLayout()
        heat_row.setSpacing(3)
        hi = QLabel()
        hi.setPixmap(icons.pixmap("flame", c["accentText"], 13))
        heat_row.addWidget(hi)
        heat_row.addWidget(label(f"{float(news.get('heat') or 0):.1f}", "", color=c["accentText"], size=12, weight=700))
        row.addLayout(heat_row)
        body.addLayout(row)
        t = label(truncate(news.get("title") or "", 30), "", wrap=True, size=15, weight=700)
        t.setMinimumHeight(48)
        body.addWidget(t)
        foot = QHBoxLayout()
        foot.setSpacing(4)
        when = relative_time(news.get("published_at"))
        author = news.get("author") or "综合资讯"
        foot.addWidget(label(f"{when} · {truncate(author, 9)}", "Faint", size=11))
        foot.addStretch(1)
        arrow = QLabel()
        arrow.setPixmap(icons.pixmap("chevron-right", c["accentText"], 15))
        foot.addWidget(arrow)
        body.addLayout(foot)
        body.addStretch(1)
        lay.addLayout(body, 1)


class NewsListRow(ClickableFrame):
    def __init__(self, news: dict, members: list[dict], c: dict, parent=None):
        super().__init__("SubtleCard", parent)
        self.news = news
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 9, 12, 9)
        lay.setSpacing(11)
        self.tone = TONE_BY_PLATFORM.get(news.get("platform"), "info")
        lay.addWidget(tag(news.get("platform_label") or platform_label(news.get("platform")), self.tone), 0, Qt.AlignVCenter)
        col = QVBoxLayout()
        col.setSpacing(3)
        title = truncate(news.get("title") or "（无标题）", 37)
        col.addWidget(label(title, "", size=14, weight=650))
        names = [m["name"] for m in members if not m.get("ambiguous")][:3]
        extra = ""
        if names:
            extra = "  ·  " + " / ".join(names) + (" 等" if len(members) > 3 else "")
        if news.get("has_ambiguous"):
            extra += "  ·  有同名待确认"
        col.addWidget(label(relative_time(news.get("published_at")) + extra, "Faint", size=11))
        lay.addLayout(col, 1)
        hc = QVBoxLayout()
        hc.setSpacing(0)
        heat = label(f"{float(news.get('heat') or 0):.1f}", "", color=c["accentText"], size=14, weight=800)
        heat.setAlignment(Qt.AlignRight)
        hc.addWidget(heat)
        cap = label("热度", "Faint", size=10)
        cap.setAlignment(Qt.AlignRight)
        hc.addWidget(cap)
        lay.addLayout(hc)


class HomePage(QWidget):
    def __init__(self, shell, parent=None):
        super().__init__(parent)
        self.shell = shell
        self.db = shell.db
        self.c = theme_colors()
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 20)
        root.setSpacing(14)
        self.header = page_header("首页概览", "这里是你关心的丝芭热点脉搏。")
        h = self.header.layout()
        self.date_chip = QFrame()
        self.date_chip.setObjectName("SubtleCard")
        dl = QHBoxLayout(self.date_chip)
        dl.setContentsMargins(11, 7, 11, 7)
        dl.setSpacing(6)
        ic = QLabel()
        ic.setPixmap(icons.pixmap("calendar", self.c["muted"], 15))
        dl.addWidget(ic)
        dl.addWidget(label(datetime.now().strftime("%m月%d日"), "Muted", weight=600))
        h.addWidget(self.date_chip)
        self.refresh_btn = _refresh_btn(self.c)
        self.refresh_btn.clicked.connect(self.shell.start_collect)
        h.addWidget(self.refresh_btn)
        root.addWidget(self.header)

        self.stats_row = QHBoxLayout()
        self.stats_row.setSpacing(12)
        root.addLayout(self.stats_row)
        body = QHBoxLayout()
        body.setSpacing(16)
        root.addLayout(body, 1)

        # ------------------------------ left
        left = QVBoxLayout()
        left.setSpacing(10)
        left.addWidget(section_header("今日热点", "查看全部", lambda: self.shell.show_page("hot"), "按站内热度排序"))
        self.stories_row = QHBoxLayout()
        self.stories_row.setSpacing(12)
        left.addLayout(self.stories_row)
        left.addSpacing(2)
        left.addWidget(section_header("最新资讯", "更多资讯", lambda: self.shell.show_page("hot"), "按发布时间排序"))
        self.latest_col = QVBoxLayout()
        self.latest_col.setSpacing(7)
        left.addLayout(self.latest_col)
        left.addStretch(1)
        body.addLayout(left, 1)

        # ------------------------------ right
        right = QVBoxLayout()
        right.setSpacing(12)
        self.members_card = QFrame()
        self.members_card.setObjectName("Card")
        self.members_card.setFixedWidth(306)
        ml = QVBoxLayout(self.members_card)
        ml.setContentsMargins(16, 14, 16, 14)
        ml.setSpacing(9)
        mh = QHBoxLayout()
        mh.addWidget(label("热议成员", "SectionTitle"))
        mh.addStretch(1)
        more = QPushButton("成员图鉴  →")
        more.setObjectName("LinkButton")
        more.setCursor(Qt.PointingHandCursor)
        more.clicked.connect(lambda: self.shell.show_page("members"))
        mh.addWidget(more)
        ml.addLayout(mh)
        self.members_col = QVBoxLayout()
        self.members_col.setSpacing(9)
        ml.addLayout(self.members_col)
        ml.addStretch(1)
        right.addWidget(self.members_card)

        quick = QFrame()
        self.quick_card = quick
        quick.setObjectName("Card")
        quick.setFixedWidth(306)
        ql = QVBoxLayout(quick)
        ql.setContentsMargins(16, 14, 16, 14)
        ql.setSpacing(9)
        ql.addWidget(label("快捷入口", "SectionTitle"))
        grid = QGridLayout()
        grid.setSpacing(8)
        for i, (icon_name, title, desc, key, tone) in enumerate([
            ("sparkles", "AI 转写", "热点成稿", "ai", "accent"),
            ("users", "成员图鉴", "档案与动态", "members", "teal"),
            ("image", "热点图集", "收藏与下载", "gallery", "violet"),
            ("news", "热点聚合", "全平台资讯", "hot", "gold"),
        ]):
            tile = ClickableFrame("SubtleCard")
            tl = QHBoxLayout(tile)
            tl.setContentsMargins(9, 8, 9, 8)
            tl.setSpacing(8)
            tl.addWidget(IconChip(icon_name, tone, 32))
            tcol = QVBoxLayout()
            tcol.setSpacing(0)
            tcol.addWidget(label(title, "", size=13, weight=700))
            tcol.addWidget(label(desc, "Faint", size=11))
            tl.addLayout(tcol, 1)
            tile.clicked.connect(lambda k=key: self.shell.show_page(k))
            grid.addWidget(tile, i // 2, i % 2)
        ql.addLayout(grid)
        right.addWidget(quick)
        right.addStretch(1)
        body.addLayout(right)
        self._responsive_profile = {}
        self._home_resize_queued = False
        self.refresh()

    def _layout_profile(self) -> dict:
        """Home-only content density derived from the page's actual canvas."""
        w = max(int(self.width()), 1200)
        h = max(int(self.height()), 836)
        if w >= 2000:
            stories, members, right_w, base_rows = 6, 8, 360, 8
        elif w >= 1600:
            stories, members, right_w, base_rows = 4, 7, 326, 6
        elif w >= 1400:
            stories, members, right_w, base_rows = 4, 5, 306, 4
        else:
            stories, members, right_w, base_rows = 3, 5, 306, 3
        # Taller canvases (including a maximised 2560×1440 desktop) receive
        # extra recent-news rows. The initial 1440×900 canvas stays at 3/4.
        height_rows = 3 + max(0, (h - 836) // 58)
        rows = min(14, max(base_rows, height_rows))
        return {"width": w, "height": h, "stories": stories, "members": members, "right_width": right_w, "latest": rows}

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if not hasattr(self, "latest_col") or self._home_resize_queued:
            return
        if self._layout_profile() != self._responsive_profile:
            self._home_resize_queued = True
            QTimer.singleShot(0, self._apply_responsive_refresh)

    def _apply_responsive_refresh(self):
        self._home_resize_queued = False
        if self._layout_profile() != self._responsive_profile:
            self.refresh()

    def refresh(self):
        profile = self._layout_profile()
        self._responsive_profile = dict(profile)
        self.members_card.setFixedWidth(int(profile["right_width"]))
        self.quick_card.setFixedWidth(int(profile["right_width"]))
        now = datetime.now()
        hour = now.hour
        greet = "早上好" if 5 <= hour < 11 else ("中午好" if 11 <= hour < 13 else ("下午好" if 13 <= hour < 18 else "晚上好"))
        self.header.subtitle_label.setText(f"{greet}，今天也在认真追光。这里是你关心的丝芭热点脉搏。")  # type: ignore[attr-defined]
        self.date_chip.layout().itemAt(1).widget().setText(f"{now.month}月{now.day}日 · 周{'一二三四五六日'[now.weekday()]}")
        if self.shell.collecting:
            self.refresh_btn.setText("  正在同步…")
            self.refresh_btn.setEnabled(False)
        else:
            self.refresh_btn.setText("  同步最新热点")
            self.refresh_btn.setEnabled(True)
        stats = self.db.news_stats()
        clear_layout(self.stats_row)
        for title, value, hint, ic, tone in [
            ("资讯总量", str(stats["total"]), f"今日新增 {stats['today']} 条", "news", "accent"),
            ("关联成员", str(stats["members"]), "来自已收录资讯", "users", "teal"),
            ("内容来源", str(stats["sources"]), "综合 / 社交 / 视频", "grid", "violet"),
            ("已过滤", str(stats["filtered"]), "营销与低质内容", "filter", "gold"),
        ]:
            self.stats_row.addWidget(StatCard(title, value, hint, ic, tone), 1)

        clear_layout(self.stories_row)
        top = self.db.query_news({"sort": "heat"}, limit=int(profile["stories"]))
        mmap = self.db.news_members_map([int(n["id"]) for n in top])
        if top:
            for n in top:
                card = TopStoryCard(n, mmap.get(int(n["id"]), []), self.c, 0)
                card.clicked.connect(lambda nid=int(n["id"]): self.shell.open_news_detail(nid))
                self.stories_row.addWidget(card, 1)
        else:
            self.stories_row.addWidget(EmptyState("还没有资讯", "点击右上角「同步最新热点」开始采集。", "news"))
        clear_layout(self.latest_col)
        latest = self.db.query_news({"sort": "time"}, limit=int(profile["latest"]))
        mmap2 = self.db.news_members_map([int(n["id"]) for n in latest])
        if latest:
            for n in latest:
                row = NewsListRow(n, mmap2.get(int(n["id"]), []), self.c)
                row.clicked.connect(lambda nid=int(n["id"]): self.shell.open_news_detail(nid))
                self.latest_col.addWidget(row)
        else:
            self.latest_col.addWidget(label("暂无最新资讯。", "Muted"))

        clear_layout(self.members_col)
        hot_members = self.db.query(
            """SELECT m.*, COUNT(DISTINCT nm.news_id) AS news_count, COALESCE(SUM(DISTINCT n.id),0) AS x,
                      COALESCE(SUM(n.heat),0) AS total_heat
               FROM members m JOIN news_members nm ON nm.member_id=m.id JOIN news n ON n.id=nm.news_id
               GROUP BY m.id ORDER BY total_heat DESC, news_count DESC LIMIT ?""",
            (int(profile["members"]),),
        )
        if not hot_members:
            self.members_col.addWidget(label("暂无关联成员数据。", "Muted", wrap=True))
        max_heat = max([float(m.get("total_heat") or 0) for m in hot_members] + [1.0])
        for idx, m in enumerate(hot_members):
            row = ClickableFrame("MemberMini")
            row.setStyleSheet("QFrame#MemberMini{background:transparent;border-radius:10px;} QFrame#MemberMini:hover{background:%s;}" % self.c["cardAlt"])
            rl = QHBoxLayout(row)
            rl.setContentsMargins(4, 4, 4, 4)
            rl.setSpacing(9)
            av = AvatarWidget(38)
            av.set_member(m)
            rl.addWidget(av)
            col = QVBoxLayout()
            col.setSpacing(4)
            tr = QHBoxLayout()
            tr.setSpacing(6)
            tr.addWidget(label(m["name"], "", size=13, weight=700))
            tr.addWidget(label(f"{m.get('division', '')} · {m.get('team', '')}".strip(" ·"), "Faint", size=11))
            tr.addStretch(1)
            tr.addWidget(label(f"{float(m.get('total_heat') or 0):.0f}", "", color=self.c["accentText"], size=12, weight=700))
            col.addLayout(tr)
            bar_bg = QFrame()
            bar_bg.setFixedHeight(5)
            bar_bg.setStyleSheet(f"background:{self.c['cardAlt']};border-radius:2px;")
            bl = QHBoxLayout(bar_bg)
            bl.setContentsMargins(0, 0, 0, 0)
            fill = QFrame()
            fill.setStyleSheet(f"background:{self.c['accent']};border-radius:2px;")
            fill.setFixedHeight(5)
            val = max(0.08, float(m.get("total_heat") or 0) / max_heat)
            bl.addWidget(fill, max(1, int(val * 100)))
            bl.addStretch(max(1, int((1 - val) * 100)))
            col.addWidget(bar_bg)
            rl.addLayout(col, 1)
            row.clicked.connect(lambda mid=int(m["id"]): self.shell.open_member_detail(mid))
            self.members_col.addWidget(row)


# ============================================================================ Hot news
class HotNewsPage(QWidget):
    def __init__(self, shell, parent=None):
        super().__init__(parent)
        self.shell = shell
        self.db = shell.db
        self.c = theme_colors()
        self.page = 0
        self.page_size = 12
        self.cards: list[NewsCard] = []
        self.pick_mode = False
        self.picked_ids: set[int] = set()
        self._loading_ui = False
        self._live_worker = None
        self._live_keyword = ""
        self._pending_live_keyword = ""
        self._pending_live_request: tuple[str, str, bool] | None = None
        self._live_lookup_keyword = ""
        self._live_curated = False
        self._live_note = ""
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 18)
        root.setSpacing(12)
        right = QHBoxLayout()
        right.setSpacing(8)
        self.pick_btn = QPushButton("  AI 多选")
        self.pick_btn.setObjectName("SecondaryButton")
        self.pick_btn.setCheckable(True)
        self.pick_btn.setCursor(Qt.PointingHandCursor)
        self.pick_btn.setIcon(icons.icon("sparkles", self.c["accentText"], 16))
        self.pick_btn.setToolTip("勾选多条资讯，交给 AI 一次生成多角度内容")
        self.pick_btn.clicked.connect(lambda checked=False: self.set_pick_mode(bool(checked)))
        right.addWidget(self.pick_btn)
        self.refresh_btn = _refresh_btn(self.c)
        self.refresh_btn.clicked.connect(self.shell.start_collect)
        right.addWidget(self.refresh_btn)
        self.header = page_header("热点聚合", "全网丝芭相关资讯，一站浏览、筛选与收藏。")
        self.header.layout().addLayout(right)
        root.addWidget(self.header)

        # search + sort
        top = QHBoxLayout()
        top.setSpacing(8)
        self.search = SearchBox("搜索标题、摘要、来源或成员…")
        self.search.setMinimumWidth(300)
        self.search.searchChanged.connect(self._on_search)
        top.addWidget(self.search, 1)
        self.seg_sort = SegmentedControl([("heat", "热度优先"), ("time", "最新发布")], self.db.get_setting("default_sort", "heat"))
        self.seg_sort.changed.connect(self._on_sort)
        top.addWidget(self.seg_sort)
        root.addLayout(top)

        # platform + time + favourite
        chips = QHBoxLayout()
        chips.setSpacing(6)
        chips.addWidget(label("来源", "Faint"))
        self.platform_buttons: dict[str, QPushButton] = {}
        for key, text, color in [("all", "全部", "accent"), ("news360", "360资讯", "gold"), ("xiaohongshu", "小红书", "danger"), ("bilibili", "B站", "accent"), ("news", "综合资讯", "teal")]:
            b = ChipButton(text, key)
            b.setChecked(key == "all")
            b.clicked.connect(lambda checked=False, k=key: self._set_platform(k))
            self.platform_buttons[key] = b
            chips.addWidget(b)
        chips.addSpacing(8)
        chips.addStretch(1)
        self.time_buttons: dict[str, QPushButton] = {}
        self.default_range = self.db.get_setting("default_range", "all")
        if self.default_range not in ("all", "7d", "3d", "today"):
            self.default_range = "all"
        for key in ("all", "7d", "3d", "today"):
            b = ChipButton(RANGE_LABEL[key], key)
            b.setChecked(key == self.default_range)
            b.clicked.connect(lambda checked=False, k=key: self._set_time(k))
            self.time_buttons[key] = b
            chips.addWidget(b)
        self.fav_toggle = ToggleSwitch(False)
        self.fav_toggle.toggled.connect(self._on_filter_changed)
        chips.addSpacing(6)
        chips.addWidget(label("只看收藏", "Muted"))
        chips.addWidget(self.fav_toggle)
        root.addLayout(chips)

        info = QHBoxLayout()
        self.result_label = label("", "Muted")
        info.addWidget(self.result_label)
        info.addStretch(1)
        self.seed_label = label("", "Faint")
        info.addWidget(self.seed_label)
        root.addLayout(info)

        self.banner = Banner("", "info")
        self.banner.hide()
        root.addWidget(self.banner)

        # Multi-select bar for the AI studio. Hidden until the user turns on pick mode.
        self.pick_bar = QFrame()
        self.pick_bar.setObjectName("PickBar")
        pl = QHBoxLayout(self.pick_bar)
        pl.setContentsMargins(14, 9, 10, 9)
        pl.setSpacing(8)
        pi = QLabel()
        pi.setPixmap(icons.pixmap("sparkles", self.c["accentText"], 17))
        pl.addWidget(pi)
        self.pick_title = QLabel("选材模式")
        self.pick_title.setObjectName("PickBarTitle")
        pl.addWidget(self.pick_title)
        self.pick_hint = QLabel("点击资讯卡片即可勾选 / 取消，可跨页、跨筛选累积素材，最多 12 条")
        self.pick_hint.setObjectName("PickBarHint")
        pl.addWidget(self.pick_hint)
        pl.addStretch(1)
        self.pick_all_btn = QPushButton("全选本页")
        self.pick_all_btn.setObjectName("LinkButton")
        self.pick_all_btn.setCursor(Qt.PointingHandCursor)
        self.pick_all_btn.clicked.connect(self._pick_whole_page)
        pl.addWidget(self.pick_all_btn)
        self.pick_clear_btn = QPushButton("清空")
        self.pick_clear_btn.setObjectName("LinkButton")
        self.pick_clear_btn.setCursor(Qt.PointingHandCursor)
        self.pick_clear_btn.clicked.connect(self._clear_picked)
        pl.addWidget(self.pick_clear_btn)
        self.pick_cancel_btn = QPushButton("退出多选")
        self.pick_cancel_btn.setObjectName("GhostButton")
        self.pick_cancel_btn.setCursor(Qt.PointingHandCursor)
        self.pick_cancel_btn.clicked.connect(self._cancel_pick)
        pl.addWidget(self.pick_cancel_btn)
        self.pick_send_btn = QPushButton("交给 AI 生成  →")
        self.pick_send_btn.setObjectName("PrimaryButton")
        self.pick_send_btn.setCursor(Qt.PointingHandCursor)
        self.pick_send_btn.clicked.connect(self._send_picked)
        pl.addWidget(self.pick_send_btn)
        self.pick_bar.hide()
        root.addWidget(self.pick_bar)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.host = QWidget()
        self.grid = QGridLayout(self.host)
        self.grid.setContentsMargins(0, 0, 6, 4)
        self.grid.setHorizontalSpacing(14)
        self.grid.setVerticalSpacing(14)
        self.grid.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self._cols = 3
        self._min_card_width = 390
        self._font_px = 14
        self._layout_vw = 0
        self._col_timer = QTimer(self)
        self._col_timer.setSingleShot(True)
        self._col_timer.setInterval(45)
        self._col_timer.timeout.connect(self._sync_columns)
        self.scroll.setWidget(self.host)
        root.addWidget(self.scroll, 1)

        foot = QHBoxLayout()
        foot.addStretch(1)
        self.prev_btn = QPushButton("←  上一页")
        self.prev_btn.setObjectName("SecondaryButton")
        self.prev_btn.setCursor(Qt.PointingHandCursor)
        self.prev_btn.clicked.connect(self._prev)
        self.next_btn = QPushButton("下一页  →")
        self.next_btn.setObjectName("SecondaryButton")
        self.next_btn.setCursor(Qt.PointingHandCursor)
        self.next_btn.clicked.connect(self._next)
        self.page_label = label("", "Muted")
        foot.addWidget(self.prev_btn)
        foot.addWidget(self.page_label)
        foot.addWidget(self.next_btn)
        self.page_jump = PageJumpControl()
        self.page_jump.jumpRequested.connect(self._jump_to_page)
        foot.addWidget(self.page_jump)
        foot.addStretch(1)
        root.addLayout(foot)
        self.refresh(reset_page=False)

    def _columns_for_width(self, viewport_width: int) -> int:
        # Cards are deliberately roomy: a thumbnail plus text needs breathing space.
        # Two columns is the sweet spot at 1440–1600px windows; three columns appear
        # on wide monitors. Larger font settings raise both thresholds.
        delta = max(-2, min(4, self._font_px - 14))
        if viewport_width >= 1460 + delta * 45:
            return 3
        if viewport_width >= 900 + delta * 30:
            return 2
        return 1

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if not hasattr(self, "grid") or not hasattr(self, "scroll"):
            return
        # Viewport width is still settling while a resize is being dispatched;
        # debounce so column decisions use the final geometry.
        self._col_timer.start()

    def _sync_columns(self):
        if not hasattr(self, "scroll"):
            return
        vw = self.scroll.viewport().width()
        new_cols = self._columns_for_width(vw)
        if new_cols != self._cols or (self._layout_vw and abs(vw - self._layout_vw) > 4):
            self._cols = new_cols
            self.refresh()

    def _filters(self) -> dict:
        checked = [k for k, b in self.platform_buttons.items() if b.isChecked() and k != "all"]
        f = {"sort": self.seg_sort.value(), "range": next((k for k, b in self.time_buttons.items() if b.isChecked()), "all"), "search": self.search.text().strip(), "favorites_only": bool(self.fav_toggle.isChecked())}
        if checked and len(checked) < 5:
            f["platforms"] = checked
        return f

    def _on_search(self, _):
        self.page = 0
        self._live_note = ""
        self.refresh()
        self._request_live_search(self.search.text().strip())

    def search_member(self, name: str, live_query: str = "", curated: bool = False):
        """Open a clean, immediate news lookup for a member's canonical name.

        This is the bridge used by the member profile.  A previous source,
        time-range or favourites filter must not hide fresh search results, so
        start from the complete feed, then search locally and live on Bilibili.
        Curated CP cards may supply a separate contextual live query; the
        visible/local keyword stays unchanged.
        """
        keyword = re.sub(r"\s+", " ", str(name or "")).strip()
        if not keyword:
            return
        lookup_keyword = re.sub(r"\s+", " ", str(live_query or "")).strip() or keyword
        trusted = bool(curated)
        # Setting checked state does not emit clicked, so these filter changes
        # are applied in the single refresh below.
        for key, button in self.platform_buttons.items():
            button.setChecked(key == "all")
        for key, button in self.time_buttons.items():
            button.setChecked(key == "all")
        if self.fav_toggle.isChecked():
            self.fav_toggle.setChecked(False)
        running_same = (
            self._live_worker is not None
            and self._live_worker.isRunning()
            and self._live_keyword == keyword
            and self._live_lookup_keyword == lookup_keyword
            and self._live_curated == trusted
        )
        self.page = 0
        if not running_same:
            self._live_note = ""
        self.search.set_keyword(keyword)
        self.refresh()
        self.scroll.verticalScrollBar().setValue(0)
        self._request_live_search(keyword, live_query=lookup_keyword, curated=trusted)

    # --------------------------------------------------- on-demand live Bilibili search
    def _search_activity(self):
        host = self.window()
        return getattr(host, "activity", None) if host is not None and host is not self else None

    def _start_search_activity(self, keyword: str):
        activity = self._search_activity()
        if activity is None:
            return
        activity.start(
            "search",
            "正在实时检索 B 站",
            f"关键词「{keyword}」· 正在查找并整理最新视频…",
        )

    def _update_search_activity(self, detail: str):
        activity = self._search_activity()
        if activity is not None:
            activity.update_job("search", title="正在实时检索 B 站", detail=detail)

    def _stop_search_activity(self):
        activity = self._search_activity()
        if activity is not None:
            activity.stop("search")

    def _request_live_search(self, keyword: str, live_query: str = "", curated: bool = False):
        """After a search pause, ask Bilibili directly for recent videos.

        Runs asynchronously and only adds genuinely new public results. The
        existing local matches stay visible while the network request is in flight.
        """
        keyword = (keyword or "").strip()
        lookup_keyword = (live_query or "").strip() or keyword
        trusted = bool(curated)
        if len(keyword) < 2 or len(keyword) > 40:
            # Clearing/shortening the query makes any older in-flight response stale.
            self._pending_live_request = None
            self._stop_search_activity()
            return
        if self._live_worker is not None and self._live_worker.isRunning():
            same_request = (
                keyword == self._live_keyword
                and lookup_keyword == self._live_lookup_keyword
                and trusted == self._live_curated
            )
            self._pending_live_request = None if same_request else (keyword, lookup_keyword, trusted)
            if not same_request:
                self._live_note = f"正在向 B 站实时检索「{keyword}」的最新视频…"
                self.seed_label.setText(self._live_note)
                self._update_search_activity(f"正在完成上一关键词，随后检索「{keyword}」…")
            return
        self._start_live_search(keyword, lookup_keyword, trusted)

    def _start_live_search(self, keyword: str, live_query: str = "", curated: bool = False):
        self._pending_live_request = None
        self._live_keyword = keyword
        self._live_lookup_keyword = (live_query or "").strip() or keyword
        self._live_curated = bool(curated)
        worker = LiveSearchWorker(self.db, keyword, self, live_query=self._live_lookup_keyword, curated=self._live_curated)
        self._live_worker = worker
        worker.done.connect(self._on_live_search_done)
        self._live_note = f"正在向 B 站实时检索「{keyword}」的最新视频…"
        self.seed_label.setText(self._live_note)
        self._start_search_activity(keyword)
        worker.start()

    def _on_live_search_done(self, result: dict):
        worker = self.sender()
        if worker is self._live_worker:
            self._live_worker = None
        if worker is not None:
            worker.wait(1500)
            worker.deleteLater()
        pending = self._pending_live_request
        current_request = (self._live_keyword, self._live_lookup_keyword, self._live_curated)
        if pending and pending != current_request:
            self._start_live_search(*pending)
            return
        self._pending_live_request = None
        keyword = str(result.get("keyword") or "")
        if self.search.text().strip() != keyword:
            self._stop_search_activity()
            return
        if result.get("ok"):
            added, fetched = int(result.get("added") or 0), int(result.get("fetched") or 0)
            duplicates = int(result.get("duplicates") or 0)
            irrelevant = int(result.get("irrelevant") or 0)
            filtered = int(result.get("filtered") or 0)
            if added > 0:
                note = f"B站实时检索已补充 {added} 条最新视频"
            elif fetched > 0:
                if duplicates == fetched:
                    note = f"B站实时检索返回 {fetched} 条，均已在本地收录"
                elif irrelevant == fetched:
                    note = f"B站实时检索返回 {fetched} 条，标题或UP主未包含完整关键词，未纳入本次检索"
                elif irrelevant > 0:
                    note = f"B站实时检索返回 {fetched} 条，其中 {irrelevant} 条未通过关键词匹配，未新增可展示视频"
                elif filtered > 0:
                    note = f"B站实时检索返回 {fetched} 条，其中 {filtered} 条被本地过滤规则忽略，未新增可展示视频"
                else:
                    note = f"B站实时检索返回 {fetched} 条，未新增可展示视频（可能已收录或未通过本地过滤）"
            else:
                note = "B站实时检索暂未找到匹配视频，可稍后重试"
        else:
            note = "B站实时检索暂不可用，当前显示本地已收录内容"
        self._live_note = note + " · 点击「同步最新热点」可更新全站资讯"
        self.refresh()
        if self.pick_mode:
            self._refresh_pick_bar()
        self._stop_search_activity()

    def shutdown(self):
        """Stop an in-flight live search cleanly before the window is destroyed."""
        self._stop_search_activity()
        worker = self._live_worker
        self._pending_live_request = None
        if worker is not None:
            worker.cancel()
            worker.wait(30000)
            self._live_worker = None

    def _on_sort(self, _):
        self.page = 0
        self.refresh()

    def _set_platform(self, key: str):
        if key == "all":
            for b in self.platform_buttons.values():
                b.setChecked(b.key == "all")
        else:
            self.platform_buttons["all"].setChecked(False)
            b = self.platform_buttons[key]
            # exclusive single-platform selection keeps the filter predictable
            for k, other in self.platform_buttons.items():
                if k != "all":
                    other.setChecked(k == key)
        self._on_filter_changed()

    def _set_time(self, key: str):
        for k, b in self.time_buttons.items():
            b.setChecked(k == key)
        self._on_filter_changed()

    def _on_filter_changed(self, *_):
        self.page = 0
        self.refresh()

    def _prev(self):
        if self.page > 0:
            self.page -= 1
            self.refresh()
            self.scroll.verticalScrollBar().setValue(0)

    def _next(self):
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
        f = self._filters()
        self.total = self.db.count_news(f)
        pages = max(1, (self.total + self.page_size - 1) // self.page_size)
        if self.page >= pages:
            self.page = pages - 1
        rows = self.db.query_news(f, limit=self.page_size, offset=self.page * self.page_size)
        mmap = self.db.news_members_map([int(n["id"]) for n in rows])
        self._loading_ui = True
        clear_layout(self.grid)
        self.cards = []
        if not rows:
            empty = EmptyState("没有找到匹配的资讯", "试试更换关键词、来源或时间范围；若刚同步过，也可能是新内容都被过滤规则拦截了。", "search", description_width=600)
            self.grid.addWidget(empty, 0, 0, 1, self._cols)
        else:
            cards = []
            raw_size = str(self.db.get_setting("font_size", "standard") or "standard")
            font_px = FONT_SCALES.get(raw_size, 14)
            try:
                # A numeric font size stored by an older build is already in pixels.
                if raw_size not in FONT_SCALES:
                    font_px = max(12, min(18, int(float(raw_size))))
            except ValueError:
                font_px = 14
            # QLabel's unconstrained minimumSizeHint is much wider than the width a
            # word-wrapped card actually lays out at. Estimate from the font scale so
            # the column count stays stable across resizes.
            self._min_card_width = 390 + (font_px - 14) * 24
            self._font_px = font_px
            vw = max(320, self.scroll.viewport().width())
            self._cols = self._columns_for_width(vw)
            self._layout_vw = self.scroll.viewport().width()
            usable = max(240, vw - 6 - 14 * (self._cols - 1))
            col_width = usable // self._cols
            for idx, n in enumerate(rows):
                card = NewsCard(n, mmap.get(int(n["id"]), []), self.c)
                card.setFixedWidth(col_width)
                card.clicked.connect(self._on_card_clicked)
                card.favoriteClicked.connect(self._on_favorite)
                card.linkRequested.connect(self._open_external)
                card.copyRequested.connect(self._copy_external)
                cards.append(card)
            # Content-sized compact cards. Measure each card's real wrapped
            # height, then give every card in the same row an explicit fixed
            # height (equal footer baselines) without stretching sparse result
            # rows to fill the viewport. Different rows can be independently tall.
            measured: list[int] = []
            for card in cards:
                card.ensurePolished()
                natural = card.sizeHint().height()
                wrapped = card.layout().heightForWidth(col_width)
                if wrapped and wrapped > 0:
                    natural = max(natural, int(wrapped))
                measured.append(max(150, int(natural)))
            for row_start in range(0, len(cards), self._cols):
                row_cards = cards[row_start:row_start + self._cols]
                row_height = max(measured[row_start:row_start + self._cols]) + 4
                for card in row_cards:
                    card.setFixedHeight(row_height)
            self.host.layout().invalidate()
            self.host.updateGeometry()
            for idx, card in enumerate(cards):
                self.cards.append(card)
                self.grid.addWidget(card, idx // self._cols, idx % self._cols)
                self._style_card(card)
        for col in range(4):
            self.grid.setColumnStretch(col, 1 if col < self._cols else 0)
        self.result_label.setText(f"共 {self.total} 条资讯" + ("  ·  已按收藏筛选" if f["favorites_only"] else ""))
        self.seed_label.setText(self._live_note or "数据来自公开渠道索引 · 已套用本地过滤规则")
        self.page_label.setText(f"第 {self.page + 1} / {pages} 页")
        self.prev_btn.setEnabled(self.page > 0)
        self.next_btn.setEnabled(self.page + 1 < pages)
        self.page_jump.set_pagination(self.page + 1, pages)
        self._update_collect_state()
        if self.pick_mode:
            self._refresh_pick_bar()
        self._loading_ui = False
        # Scrollbars can appear a moment after the new rows are laid out, slightly
        # changing the viewport width without resizing this page. Re-measure once
        # the event loop has settled so card widths use the final viewport.
        self._col_timer.start(90)

    # ------------------------------------------------------------------ multi-select
    def _on_card_clicked(self, news_id: int):
        if self.pick_mode:
            self._toggle_pick(news_id)
        else:
            self.shell.open_news_detail(news_id)

    def _style_card(self, card: NewsCard):
        news_id = int(card.news["id"])
        picked = self.pick_mode and news_id in self.picked_ids
        if self.pick_mode:
            card.read_btn.setText("已选中 · 点击取消" if picked else "选中这条素材")
            card.setCursor(Qt.PointingHandCursor)
        else:
            card.read_btn.setText("查看详情与 AI 转写")
        if picked:
            card.setProperty("picked", True)
            card.setStyleSheet(f"QFrame#NewsCard {{ border: 2px solid {self.c['accent']}; background: {self.c['accentSoft']}; }}")
        else:
            card.setProperty("picked", False)
            card.setStyleSheet("")
        card.style().unpolish(card)
        card.style().polish(card)
        card.update()

    def _refresh_pick_bar(self):
        n = len(self.picked_ids)
        self.pick_send_btn.setText(f"交给 AI 生成（{n} 条）  →")
        self.pick_send_btn.setEnabled(0 < n <= 12)
        self.pick_clear_btn.setEnabled(n > 0)
        if n > 12:
            self.pick_title.setText(f"已选 {n} 条 · 超出上限")
            self.pick_send_btn.setText(f"最多可选 12 条（请移除 {n - 12} 条）")
        else:
            self.pick_title.setText(f"已选 {n} 条素材" if n else "选材模式")

    def set_pick_mode(self, enabled: bool):
        self.pick_mode = bool(enabled)
        if not self.pick_mode:
            self.picked_ids.clear()
        self.pick_btn.blockSignals(True)
        self.pick_btn.setChecked(self.pick_mode)
        self.pick_btn.blockSignals(False)
        self.pick_btn.setText("  退出多选" if self.pick_mode else "  AI 多选")
        self.pick_bar.setVisible(self.pick_mode)
        for card in self.cards:
            self._style_card(card)
        self._refresh_pick_bar()

    def begin_pick_mode(self):
        """Entry point used by Home / AI Studio shortcuts."""
        if not self.pick_mode:
            self.pick_mode = True
            self.pick_btn.blockSignals(True)
            self.pick_btn.setChecked(True)
            self.pick_btn.blockSignals(False)
            self.pick_btn.setText("  退出多选")
            self.pick_bar.show()
            for card in self.cards:
                self._style_card(card)
            self._refresh_pick_bar()

    def _toggle_pick(self, news_id: int):
        news_id = int(news_id)
        if news_id in self.picked_ids:
            self.picked_ids.discard(news_id)
        else:
            self.picked_ids.add(news_id)
        for card in self.cards:
            if int(card.news["id"]) == news_id:
                self._style_card(card)
        self._refresh_pick_bar()

    def _pick_whole_page(self):
        ids = [int(card.news["id"]) for card in self.cards]
        if not ids:
            return
        if all(i in self.picked_ids for i in ids):
            self.picked_ids.difference_update(ids)
        else:
            self.picked_ids.update(ids)
        for card in self.cards:
            self._style_card(card)
        self._refresh_pick_bar()

    def _clear_picked(self):
        self.picked_ids.clear()
        for card in self.cards:
            self._style_card(card)
        self._refresh_pick_bar()

    def _cancel_pick(self):
        self.set_pick_mode(False)

    def _send_picked(self):
        ids = sorted(self.picked_ids)
        if not ids:
            self.shell.toast("请先选择至少一条资讯", "info")
            return
        if len(ids) > 12:
            self.shell.toast("一次最多交给 AI 12 条素材，请先移除多余的条目", "warning")
            return
        self.set_pick_mode(False)
        self.shell.open_ai_materials(ids)

    def _update_collect_state(self):
        if self._loading_ui:
            return
        if self.shell.collecting:
            self.refresh_btn.setText("  正在同步…")
            self.refresh_btn.setEnabled(False)
        else:
            self.refresh_btn.setText("  同步最新热点")
            self.refresh_btn.setEnabled(True)

    def _on_favorite(self, news_id: int, state: bool):
        # NewsCard toggles optimistically and emits the desired state; reconcile with DB.
        current = bool(self.db.one("SELECT 1 AS x FROM favorites WHERE news_id=?", (news_id,)))
        if current == state:
            return
        actual = self.db.toggle_favorite(news_id)
        if actual != state:
            # Very unlikely race; reload to show the real state.
            self.refresh()
        self.shell.toast("已加入收藏" if actual else "已取消收藏", "success")
        if self.fav_toggle.isChecked() and not actual:
            self.refresh()

    def _open_external(self, url: str):
        if url:
            QDesktopServices.openUrl(QUrl(url))

    def _copy_external(self, text: str, message: str):
        QApplication.clipboard().setText(text or "")
        self.shell.toast(message, "success")


# ============================================================================ Member edit
class MemberEditDialog(FramelessDialog):
    def __init__(self, db, member: dict, parent=None):
        super().__init__(parent)
        self.db = db
        self.member = member
        self.c = theme_colors()
        self.setWindowTitle("编辑成员资料")
        self.setModal(True)
        # Content dimensions (the frameless base adds the transparent shadow
        # margin).  The two-column form needs enough room for long specialties
        # and catchphrases without forcing horizontal scrolling inside inputs.
        self.resize(720, 680)
        self.setMinimumWidth(680)
        root = QVBoxLayout(self.surface)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(12)
        head = QHBoxLayout()
        titles = QVBoxLayout()
        titles.setSpacing(2)
        titles.addWidget(label("编辑成员资料", "", size=21, weight=800))
        titles.addWidget(label("人工修改的内容会标记为已校正，后续官网同步不会覆盖这些字段。", "Muted", wrap=True))
        head.addLayout(titles, 1)
        close = icon_button("x", "关闭", self.c["muted"], 34, 18)
        close.clicked.connect(self.reject)
        head.addWidget(close, 0, Qt.AlignTop)
        root.addLayout(head)
        self.banner = Banner("", "danger")
        self.banner.hide()
        root.addWidget(self.banner)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        host = QWidget()
        form = QGridLayout(host)
        form.setContentsMargins(0, 0, 8, 0)
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(10)
        self.fields: dict[str, QWidget] = {}

        def add_line(key: str, label_text: str, row: int, col: int, value: str = "", placeholder: str = ""):
            form.addWidget(label(label_text, "Muted"), row, col)
            e = QLineEdit(value or "")
            e.setPlaceholderText(placeholder)
            e.setMinimumHeight(36)
            e.textChanged.connect(self._mark_dirty)
            self.fields[key] = e
            form.addWidget(e, row, col + 1)

        add_line("name", "姓名 *", 0, 0, member.get("name") or "")
        add_line("pinyin", "拼音", 0, 2, member.get("pinyin") or "", "如 luo yi")
        add_line("nickname", "昵称", 1, 0, member.get("nickname") or "")
        add_line("aliases", "别名 / 搜索词", 1, 2, member.get("aliases") or "", "多个用逗号分隔")
        form.addWidget(label("所属团体", "Muted"), 2, 0)
        div = QComboBox()
        div.setEditable(True)
        div.setMinimumHeight(36)
        div.addItems(self.db.divisions() or [member.get("division") or "SNH48"])
        div.setCurrentText(member.get("division") or "")
        div.currentTextChanged.connect(self._mark_dirty)
        self.fields["division"] = div
        form.addWidget(div, 2, 1)
        form.addWidget(label("所属队伍", "Muted"), 2, 2)
        team = QComboBox()
        team.setEditable(True)
        team.setMinimumHeight(36)
        team.addItems(self.db.teams(member.get("division") or None) or [member.get("team") or ""])
        team.setCurrentText(member.get("team") or "")
        team.currentTextChanged.connect(self._mark_dirty)
        self.fields["team"] = team
        form.addWidget(team, 2, 3)
        form.addWidget(label("状态", "Muted"), 3, 0)
        st = QComboBox()
        st.setMinimumHeight(36)
        st.addItems(["在团", "毕业", "暂休", "未知"])
        st.setCurrentText(member.get("status") if member.get("status") in ("在团", "毕业", "暂休", "未知") else "未知")
        st.currentTextChanged.connect(self._mark_dirty)
        self.fields["status"] = st
        form.addWidget(st, 3, 1)
        add_line("join_date", "加入时间", 3, 2, member.get("join_date") or "", "如 2023-01")
        add_line("birthday", "生日", 4, 0, member.get("birthday") or "", "如 2002-05-20")
        add_line("birth_place", "出生地", 4, 2, member.get("birth_place") or "")
        add_line("height", "身高", 5, 0, str(member.get("height") or ""))
        add_line("specialty", "特长", 5, 2, member.get("specialty") or "")
        add_line("hobby", "爱好", 6, 0, member.get("hobby") or "")
        add_line("catch_phrase", "口头禅 / 应援语", 6, 2, member.get("catch_phrase") or "")
        form.addWidget(label("个人简介", "Muted"), 7, 0, Qt.AlignTop)
        bio = QPlainTextEdit(member.get("bio") or "")
        bio.setPlaceholderText("成员公开资料中的简介，或人工补充的客观介绍。")
        bio.setFixedHeight(110)
        bio.textChanged.connect(self._mark_dirty)
        self.fields["bio"] = bio
        form.addWidget(bio, 7, 1, 1, 3)
        form.setColumnStretch(1, 1)
        form.setColumnStretch(3, 1)
        form.setRowStretch(8, 1)
        scroll.setWidget(host)
        root.addWidget(scroll, 1)

        foot = QHBoxLayout()
        self.source_label = label("资料为公开资料整理，仅供资讯辅助与人工核对。", "Faint", wrap=True)
        foot.addWidget(self.source_label, 1)
        cancel = QPushButton("取消")
        cancel.setObjectName("SecondaryButton")
        cancel.setCursor(Qt.PointingHandCursor)
        cancel.clicked.connect(self.reject)
        foot.addWidget(cancel)
        save = QPushButton("保存修改")
        save.setObjectName("PrimaryButton")
        save.setCursor(Qt.PointingHandCursor)
        save.clicked.connect(self._save)
        foot.addWidget(save)
        root.addLayout(foot)
        self._dirty = False

    def _mark_dirty(self, *_):
        self._dirty = True

    def _val(self, key: str) -> str:
        w = self.fields[key]
        if isinstance(w, QPlainTextEdit):
            return w.toPlainText().strip()
        if isinstance(w, QComboBox):
            return w.currentText().strip()
        return w.text().strip()

    def _save(self):
        changes = {k: self._val(k) for k in self.fields}
        if not changes["name"]:
            self.banner.set_message("姓名不能为空。", "danger")
            return
        if len(changes["name"]) > 40:
            self.banner.set_message("姓名过长，请控制在 40 个字符以内。", "danger")
            return
        # Only persist fields that actually changed, so the manual lock applies precisely.
        diff = {k: v for k, v in changes.items() if v != str(self.member.get(k) or "").strip()}
        if not diff:
            self.accept()
            return
        try:
            ok = self.db.update_member_manual(int(self.member["id"]), diff)
        except Exception as e:  # keep dialog open if persistence fails
            self.banner.set_message(f"保存失败：{e}", "danger")
            return
        if ok:
            self._saved = diff
            self.accept()
        else:
            self.banner.set_message("没有可保存的修改。", "danger")


# ============================================================================ Members page
class MemberListRow(ClickableFrame):
    def __init__(self, member: dict, c: dict, active: bool = False, parent=None):
        super().__init__("MemberRow", parent)
        self.member = member
        self.c = c
        self._apply_style(active)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(10)
        av = AvatarWidget(42)
        av.set_member(member)
        lay.addWidget(av)
        col = QVBoxLayout()
        col.setSpacing(2)
        r1 = QHBoxLayout()
        r1.setSpacing(6)
        r1.addWidget(label(member["name"], "", size=14, weight=700))
        if member.get("nickname") and member.get("nickname") != member.get("name"):
            r1.addWidget(label(truncate(member.get("nickname") or "", 10), "Faint", size=11))
        r1.addStretch(1)
        col.addLayout(r1)
        sub = f"{member.get('division', '')} · {member.get('team', '')}".strip(" ·")
        try:
            merged_n = len(json.loads(member.get("merged_sids") or "[]"))
        except Exception:
            merged_n = 0
        if merged_n:
            sub += "  ·  多队经历"
        col.addWidget(label(sub or "团体 / 队伍未知", "Faint", size=11))
        lay.addLayout(col, 1)
        st = member.get("status") or "未知"
        tone = "success" if st == "在团" else ("violet" if st == "毕业" else ("warn" if st == "暂休" else "outline"))
        lay.addWidget(tag(st, tone), 0, Qt.AlignVCenter)

    def _apply_style(self, active: bool):
        c = self.c
        bg = c["accentSoft"] if active else "transparent"
        border = c["accent"] if active else "transparent"
        self.setStyleSheet(f"QFrame#MemberRow{{background:{bg};border:1px solid {border};border-radius:12px;}} QFrame#MemberRow:hover{{background:{c['accentSoft'] if not active else c['accentSoft']};border-color:{c['accent']};}}")

    def set_active(self, active: bool):
        self._apply_style(active)


class MembersPage(QWidget):
    def __init__(self, shell, parent=None):
        super().__init__(parent)
        self.shell = shell
        self.db = shell.db
        self.c = theme_colors()
        self.rows: list[MemberListRow] = []
        self._members: list[dict] = []
        self._row_by_id: dict[int, MemberListRow] = {}
        self._more_btn: QPushButton | None = None
        self._row_batch_size = 36
        self.current_id: int | None = None
        self.current_member: dict | None = None
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 18)
        root.setSpacing(12)
        right = QHBoxLayout()
        right.setSpacing(8)
        self.sync_btn = _refresh_btn(self.c, "同步官网名册")
        self.sync_btn.clicked.connect(self.shell.start_collect)
        right.addWidget(self.sync_btn)
        self.header = page_header("成员图鉴", "认识每一位追光的人。资料来自官网公开名册，支持人工校正。")
        self.header.layout().addLayout(right)
        root.addWidget(self.header)

        split = QHBoxLayout()
        split.setSpacing(14)
        root.addLayout(split, 1)

        # ----------------------- left list
        left = QFrame()
        left.setObjectName("Card")
        left.setFixedWidth(358)
        ll = QVBoxLayout(left)
        ll.setContentsMargins(12, 12, 12, 10)
        ll.setSpacing(8)
        self.search = SearchBox("搜索姓名、拼音或别名…")
        self.search.searchChanged.connect(self._on_search)
        ll.addWidget(self.search)
        combo_row = QHBoxLayout()
        combo_row.setSpacing(7)
        self.div_combo = QComboBox()
        self.div_combo.setMinimumHeight(34)
        self.team_combo = QComboBox()
        self.team_combo.setMinimumHeight(34)
        self.div_combo.currentTextChanged.connect(self._on_division)
        self.team_combo.currentTextChanged.connect(self._on_filter)
        combo_row.addWidget(self.div_combo, 1)
        combo_row.addWidget(self.team_combo, 1)
        ll.addLayout(combo_row)
        self.status_seg = SegmentedControl([(s, s) for s in STATUS_LIST], "全部")
        self.status_seg.changed.connect(self._on_filter)
        ll.addWidget(self.status_seg)
        self.count_label = label("", "Faint")
        ll.addWidget(self.count_label)
        self.list_scroll = QScrollArea()
        self.list_scroll.setWidgetResizable(True)
        self.list_scroll.setFrameShape(QFrame.NoFrame)
        self.list_host = QWidget()
        self.list_col = QVBoxLayout(self.list_host)
        self.list_col.setContentsMargins(0, 2, 5, 2)
        self.list_col.setSpacing(4)
        self.list_col.setAlignment(Qt.AlignTop)
        self.list_scroll.setWidget(self.list_host)
        self.list_scroll.verticalScrollBar().valueChanged.connect(self._on_list_scroll)
        ll.addWidget(self.list_scroll, 1)
        split.addWidget(left)

        # ----------------------- right detail
        self.detail = QFrame()
        self.detail.setObjectName("Card")
        self.detail_layout = QVBoxLayout(self.detail)
        self.detail_layout.setContentsMargins(0, 0, 0, 0)
        self.content_fade = SnapshotCrossfade(self.detail)
        split.addWidget(self.detail, 1)

        self._init_filters()
        self.refresh()

    def _init_filters(self):
        self.div_combo.blockSignals(True)
        self.div_combo.clear()
        self.div_combo.addItem("全部团体", "")
        for d in self.db.divisions():
            self.div_combo.addItem(d, d)
        self.div_combo.blockSignals(False)
        self._populate_teams()

    def _populate_teams(self):
        div = self.div_combo.currentData() or ""
        self.team_combo.blockSignals(True)
        self.team_combo.clear()
        self.team_combo.addItem("全部队伍", "")
        for t in self.db.teams(div or None):
            self.team_combo.addItem(t, t)
        self.team_combo.blockSignals(False)

    def _on_division(self, *_):
        self._populate_teams()
        self.refresh()

    def _on_search(self, *_):
        self.refresh()

    def _on_filter(self, *_):
        self.refresh()

    def _reset_filters(self):
        self.div_combo.blockSignals(True)
        self.search.blockSignals(True)
        self.search.setText("")
        self.search.blockSignals(False)
        self.div_combo.setCurrentIndex(0)
        self.div_combo.blockSignals(False)
        self._populate_teams()
        self.status_seg.set_value("全部", emit=False)

    def refresh(self):
        self.content_fade.clear()
        if self.shell.collecting:
            self.sync_btn.setText("  正在同步…")
            self.sync_btn.setEnabled(False)
        else:
            self.sync_btn.setText("  同步官网名册")
            self.sync_btn.setEnabled(True)
        status = self.status_seg.value()
        div = self.div_combo.currentData() or ""
        team = self.team_combo.currentData() or ""
        self._div, self._team, self._status = div, team, status
        total_members = self.db.count_members()
        sc = self.db.member_status_counts()
        active = sc.get("在团", 0)
        self.header.subtitle_label.setText(f"认识每一位追光的人。已收录 {total_members} 位成员（在团 {active} 位），资料来自官网公开名册，支持人工校正。")  # type: ignore[attr-defined]
        self.rows = []
        self._members = []
        self._row_by_id = {}
        self._more_btn = None
        clear_layout(self.list_col)
        if not self.current_id:
            first = self.db.get_members(limit=1)
            if first:
                self.current_id = int(first[0]["id"])
        members = self.db.get_members(status=status, division=div, team=team, search=self.search.text().strip(), limit=5000)
        self._members = members
        matched = len(members)
        self.count_label.setText(f"筛选结果 {matched} 位" + (f" / 共 {total_members} 位" if (status != "全部" or div or team or self.search.text().strip()) else ""))
        if not members:
            self.list_col.addWidget(EmptyState("没有匹配的成员", "调整搜索关键词或筛选条件试试。", "users"))
            self.list_col.addStretch(1)
        else:
            # Materialise only the first screenful. The roster can hold 750+
            # portrait rows; building every avatar up-front made tab switches
            # and theme changes freeze for well over a second.
            self._append_member_rows(self._row_batch_size, add_stretch=True)
        self._render_detail()

    def _append_member_rows(self, count: int, add_stretch: bool = False):
        if len(self.rows) >= len(self._members):
            return
        start = len(self.rows)
        end = min(len(self._members), start + max(1, int(count)))
        button = self._more_btn
        insert_at = self.list_col.indexOf(button) if button is not None else -1
        for m in self._members[start:end]:
            row = MemberListRow(m, self.c, active=int(m["id"]) == self.current_id)
            row.clicked.connect(lambda mid=int(m["id"]): self._select_member(mid))
            self.rows.append(row)
            self._row_by_id[int(m["id"])] = row
            if insert_at >= 0:
                self.list_col.insertWidget(insert_at, row)
                insert_at += 1
            else:
                self.list_col.addWidget(row)
        remaining = len(self._members) - len(self.rows)
        if remaining > 0:
            if self._more_btn is None:
                self._more_btn = QPushButton("")
                self._more_btn.setObjectName("SecondaryButton")
                self._more_btn.setCursor(Qt.PointingHandCursor)
                self._more_btn.clicked.connect(self._load_more_members)
                self.list_col.addWidget(self._more_btn)
            self._more_btn.setText(f"继续显示其余 {remaining} 位成员")
            if add_stretch:
                self.list_col.addStretch(1)
        elif self._more_btn is not None:
            self.list_col.removeWidget(self._more_btn)
            self._more_btn.hide()
            self._more_btn.setParent(None)
            self._more_btn.deleteLater()
            self._more_btn = None

    def _load_more_members(self):
        self._append_member_rows(self._row_batch_size)

    def _on_list_scroll(self, value: int):
        if self._more_btn is None:
            return
        bar = self.list_scroll.verticalScrollBar()
        if bar.maximum() > 0 and value >= bar.maximum() - 96:
            self._load_more_members()

    def _select_member(self, mid: int):
        mid = int(mid)
        changed = self.current_id is not None and int(self.current_id) != mid
        old_frame = self.content_fade.capture() if changed else None
        self.current_id = mid
        for r in self.rows:
            r.set_active(int(r.member["id"]) == self.current_id)
        self._render_detail()
        if old_frame is not None:
            self.content_fade.reveal(old_frame)

    def open_member(self, member_id: int):
        self.current_id = int(member_id)
        member = self.db.get_member(self.current_id)
        if not member:
            self.shell.toast("未找到该成员档案", "error")
            return
        # Make sure the selected member is visible under the current filters.
        visible_ids = [int(m["id"]) for m in self._members]
        if self.current_id not in visible_ids:
            self._reset_filters()
        self.refresh()
        # Load forward to the requested person if they sit beyond the first
        # virtualised batch, then bring their highlighted row into view.
        ids = [int(m["id"]) for m in self._members]
        if self.current_id in ids and self.current_id not in self._row_by_id:
            target_index = ids.index(self.current_id)
            self._append_member_rows(target_index + 1 - len(self.rows))
        row = self._row_by_id.get(self.current_id)
        if row is not None:
            QTimer.singleShot(0, lambda r=row: self.list_scroll.ensureWidgetVisible(r, 0, 70))
        else:
            self.list_scroll.verticalScrollBar().setValue(0)

    def _render_detail(self):
        clear_layout(self.detail_layout)
        m = self.db.get_member(self.current_id) if self.current_id else None
        if not m:
            self.detail_layout.addWidget(EmptyState("选择一位成员", "从左侧列表选择成员，查看档案、相关资讯与图集。", "user"))
            return
        self.current_member = m
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        host = QWidget()
        hl = QVBoxLayout(host)
        hl.setContentsMargins(22, 20, 22, 18)
        hl.setSpacing(13)

        # ---------------- header
        top = QHBoxLayout()
        top.setSpacing(15)
        av = AvatarWidget(96)
        av.set_member(m)
        top.addWidget(av, 0, Qt.AlignTop)
        info = QVBoxLayout()
        info.setSpacing(6)
        nr = QHBoxLayout()
        nr.setSpacing(8)
        nr.addWidget(label(m["name"], "", size=26, weight=850))
        st = m.get("status") or "未知"
        tone = "success" if st == "在团" else ("violet" if st == "毕业" else ("warn" if st == "暂休" else "outline"))
        nr.addWidget(tag(st, tone), 0, Qt.AlignVCenter)
        if m.get("merged_sids"):
            nr.addWidget(tag(f"多队经历 · 已合并 {len(m['merged_sids'])} 条记录", "gold"), 0, Qt.AlignVCenter)
        # Only the numeric UID published in the official roster becomes a
        # link. Missing/placeholder values stay visibly unavailable and are
        # never guessed from the member's name.
        weibo_uid = normalize_weibo_uid(m.get("weibo_uid"))
        weibo_url = weibo_profile_url(weibo_uid)
        if weibo_url:
            weibo_link = QPushButton("微博主页")
            weibo_link.setObjectName("LinkButton")
            weibo_link.setProperty("weiboLink", "available")
            weibo_link.setProperty("profileUrl", weibo_url)
            weibo_link.setIcon(icons.icon("external", self.c["accentText"], 14))
            weibo_link.setCursor(Qt.PointingHandCursor)
            weibo_link.setToolTip(f"打开 {m['name']} 的微博主页（官网公开资料登记的 UID：{weibo_uid}）")
            weibo_link.setAccessibleName(f"{m['name']}的微博主页")
            weibo_link.clicked.connect(
                lambda checked=False, uid=weibo_uid: self._open_weibo_for_member(uid)
            )
            nr.addWidget(weibo_link, 0, Qt.AlignVCenter)
        else:
            unavailable = label("微博主页 · 暂未找到", "Faint", size=12)
            unavailable.setProperty("weiboLink", "unavailable")
            unavailable.setToolTip("官网公开资料未登记该成员的微博 UID，因此不生成推测链接。")
            nr.addWidget(unavailable, 0, Qt.AlignVCenter)
        nr.addStretch(1)
        info.addLayout(nr)
        # A person may have several official postings (for example a home
        # team and a concurrent team). They are one profile now, so show all
        # placements together instead of only the canonical posting.
        placements: list[str] = []
        affs = sorted(
            m.get("affiliations") or [],
            key=lambda a: (int(a.get("id") or 0) != int(m["id"]), int(a.get("id") or 0)),
        )
        for aff in affs:
            place = " · ".join(x for x in [str(aff.get("division") or "").strip(), str(aff.get("team") or "").strip()] if x)
            if place and place not in placements:
                placements.append(place)
        sub = "  ｜  ".join(placements) or f"{m.get('division') or '团体未知'} · {m.get('team') or '队伍未知'}"
        if m.get("pinyin"):
            sub += f"  ·  {m['pinyin']}"
        info.addWidget(label(sub, "Muted", wrap=True))
        tagrow = QHBoxLayout()
        tagrow.setSpacing(6)
        if m.get("nickname"):
            tagrow.addWidget(tag("昵称 " + truncate(m.get("nickname"), 14), "accent"))
        if m.get("join_date"):
            tagrow.addWidget(tag("加入 " + m.get("join_date"), "outline"))
        if m.get("birthday"):
            tagrow.addWidget(tag("生日 " + m.get("birthday"), "outline"))
        if m.get("height"):
            tagrow.addWidget(tag("身高 " + str(m.get("height")), "outline"))
        tagrow.addStretch(1)
        info.addLayout(tagrow)
        if m.get("aliases"):
            info.addWidget(label("别名 / 搜索词：" + m.get("aliases"), "Faint", wrap=True))
        top.addLayout(info, 1)
        btns = QVBoxLayout()
        btns.setSpacing(7)
        followed = bool(self.db.is_followed("member", str(m["id"]))) if hasattr(self.db, "is_followed") else False
        follow = QPushButton("  已心选" if followed else "  加入心选")
        follow.setObjectName("ChipButton")
        follow.setCheckable(True)
        follow.setChecked(followed)
        follow.setIcon(icons.icon("heart", self.c["accentText"] if followed else self.c["muted"], 14))
        follow.setCursor(Qt.PointingHandCursor)
        follow.setAccessibleName(("取消心选：" if followed else "加入心选：") + str(m["name"]))
        follow.setToolTip("把这位成员加入「我的心选」，仅保存在本机")
        follow.clicked.connect(lambda checked=False, mid=int(m["id"]): self._toggle_member_follow(mid))
        self.follow_button = follow
        btns.addWidget(follow)
        edit = QPushButton("  编辑资料")
        edit.setObjectName("SecondaryButton")
        edit.setIcon(icons.icon("edit", self.c["text"], 15))
        edit.setCursor(Qt.PointingHandCursor)
        edit.clicked.connect(self._edit_member)
        btns.addWidget(edit)
        ai = QPushButton("  AI 写新闻稿")
        ai.setObjectName("PrimaryButton")
        ai.setIcon(icons.icon("sparkles", self.c["onAccent"], 16))
        ai.setCursor(Qt.PointingHandCursor)
        ai.clicked.connect(self._ai_for_member)
        btns.addWidget(ai)
        top.addLayout(btns)
        hl.addLayout(top)

        # ---------------- bio
        bio_text = (m.get("bio") or "").strip()
        if bio_text:
            quote = QFrame()
            quote.setObjectName("SubtleCard")
            ql = QHBoxLayout(quote)
            ql.setContentsMargins(13, 11, 13, 11)
            ql.setSpacing(9)
            qmark = QLabel("“")
            qmark.setStyleSheet(f"color:{self.c['accentText']};font-size:26px;font-weight:{scaled_weight(800)};")
            ql.addWidget(qmark, 0, Qt.AlignTop)
            bt = label(bio_text, "", wrap=True, color=self.c["text2"], size=14)
            bt.setTextInteractionFlags(Qt.TextSelectableByMouse)
            ql.addWidget(bt, 1)
            hl.addWidget(quote)
        else:
            note = label("暂无公开简介，可点击「编辑资料」补充。", "Faint", wrap=True)
            hl.addWidget(note)

        # ---------------- stats
        stats = self.db.one(
            """SELECT COUNT(DISTINCT nm.news_id) AS news_count, COALESCE(SUM(n.heat),0) AS heat
               FROM news_members nm JOIN news n ON n.id=nm.news_id WHERE nm.member_id=?""", (int(m["id"]),)
        ) or {}
        photo_count = self.db.count_photos(member_id=int(m["id"]))
        confirmed = int(self.db.scalar("SELECT COUNT(*) FROM news_members WHERE member_id=? AND ambiguous=0", (int(m["id"]),), 0))
        srow = QHBoxLayout()
        srow.setSpacing(9)
        for title, val, ic, tone in [("关联资讯", f"{int(stats.get('news_count') or 0)} 篇", "news", "accent"), ("累计热度", f"{float(stats.get('heat') or 0):.1f}", "flame", "gold"), ("成员图集", f"{photo_count} 张", "image", "violet")]:
            card = QFrame()
            card.setObjectName("SubtleCard")
            cl = QHBoxLayout(card)
            cl.setContentsMargins(11, 9, 11, 9)
            cl.setSpacing(8)
            cl.addWidget(IconChip(ic, tone, 34))
            col = QVBoxLayout()
            col.setSpacing(0)
            col.addWidget(label(title, "Faint", size=11))
            col.addWidget(label(val, "", size=16, weight=800))
            cl.addLayout(col, 1)
            srow.addWidget(card, 1)
        hl.addLayout(srow)
        if confirmed < int(stats.get("news_count") or 0):
            hl.addWidget(label(f"其中 {int(stats.get('news_count') or 0) - confirmed} 篇为同名或昵称推测的待确认关联，仅供参考。", "Faint", wrap=True))

        # ---------------- merged career timeline
        # Official roster rows for different teams can be separate snapshots
        # of the same person. get_member() has already merged them; render the
        # combined history here so no second profile is needed to see it.
        history = m.get("history") or []
        merged_n = len(m.get("merged_sids") or [])
        entries: list[tuple[str, str, str, str]] = []
        for ev in history:
            if not isinstance(ev, dict):
                continue
            start = str(ev.get("start") or "").strip()
            end = str(ev.get("end") or "").strip()
            # Official history entries are dated milestones, not open-ended
            # tenures: only show an end date when the source actually has one.
            when = start + (f" → {end}" if end else "")
            kind = str(ev.get("type") or "经历").strip()
            text_val = re.sub(r"<[^>]+>", "", str(ev.get("text") or "")).replace("\n", " ").strip()
            entries.append((when, kind, str(ev.get("team") or "").strip(), text_val))
        if entries or merged_n:
            th = QHBoxLayout()
            th.setSpacing(8)
            th.addWidget(label("履历时间线", "SectionTitle"))
            note = f"共 {len(entries)} 段经历 · 在团 / 队伍变动 / 荣誉记录"
            if merged_n:
                note += f" · 已将 {merged_n} 条多队档案合并到本页"
            th.addWidget(label(note, "Faint", size=12), 0, Qt.AlignBottom)
            th.addStretch(1)
            hl.addLayout(th)
            timeline = QFrame()
            timeline.setObjectName("SubtleCard")
            tl = QVBoxLayout(timeline)
            tl.setContentsMargins(10, 4, 10, 4)
            tl.setSpacing(0)
            tone_by_kind = {"加入": "teal", "升格": "teal", "兼任": "violet", "调整": "warn", "荣誉": "gold", "毕业": "outline"}
            for idx, (when, kind, _team, text_val) in enumerate(entries):
                erow = QWidget()
                el = QHBoxLayout(erow)
                el.setContentsMargins(4, 7, 4, 7)
                el.setSpacing(9)
                date_label = label(when or "经历", "", size=12, weight=700, color=self.c["accentText"])
                date_label.setFixedWidth(138)
                el.addWidget(date_label, 0, Qt.AlignTop)
                kind_label = tag(kind, tone_by_kind.get(kind, "outline"))
                kind_label.setFixedWidth(48)
                kind_label.setAlignment(Qt.AlignCenter)
                el.addWidget(kind_label, 0, Qt.AlignTop)
                body_text = label(text_val or "阶段记录", "", size=13, wrap=True)
                body_text.setTextInteractionFlags(Qt.TextSelectableByMouse)
                el.addWidget(body_text, 1)
                tl.addWidget(erow)
                if idx < len(entries) - 1:
                    tl.addWidget(hline())
            hl.addWidget(timeline)

        # ---------------- related news
        sh = QHBoxLayout()
        sh.setSpacing(10)
        sh.addWidget(label("近期相关资讯", "SectionTitle"))
        member_name = str(m.get("name") or "").strip()
        search_hot_btn = QPushButton("前往热点聚合检索")
        search_hot_btn.setObjectName("SecondaryButton")
        search_hot_btn.setIcon(icons.icon("search", self.c["accentText"], 14))
        search_hot_btn.setCursor(Qt.PointingHandCursor)
        search_hot_btn.setToolTip(f"跳转到热点聚合，以「{member_name}」为关键词检索最新资讯")
        search_hot_btn.clicked.connect(
            lambda checked=False, keyword=member_name: self._search_hot_for_member(keyword)
        )
        sh.addWidget(search_hot_btn, 0, Qt.AlignVCenter)
        sh.addStretch(1)
        hl.addLayout(sh)
        news = self.db.query_news({"member_id": int(m["id"]), "sort": "time"}, limit=5)
        if news:
            mmap = self.db.news_members_map([int(n["id"]) for n in news])
            for n in news:
                row = NewsListRow(n, mmap.get(int(n["id"]), []), self.c)
                row.clicked.connect(lambda nid=int(n["id"]): self.shell.open_news_detail(nid))
                hl.addWidget(row)
        else:
            empty = QFrame()
            empty.setObjectName("SubtleCard")
            el = QVBoxLayout(empty)
            el.setContentsMargins(14, 14, 14, 14)
            el.addWidget(label("暂时没有与她相关的已收录资讯。同步最新热点后，这里会自动更新。", "Muted", wrap=True))
            hl.addWidget(empty)

        # ---------------- photos strip
        photos = self.db.query_photos(member_id=int(m["id"]), limit=4)
        if photos:
            ph = QHBoxLayout()
            ph.addWidget(label("图集瞬间", "SectionTitle"))
            ph.addStretch(1)
            allp = QPushButton("查看全部  →")
            allp.setObjectName("LinkButton")
            allp.setCursor(Qt.PointingHandCursor)
            mid = int(m["id"])
            allp.clicked.connect(lambda: self._open_gallery_for(mid))
            ph.addWidget(allp)
            hl.addLayout(ph)
            prow = QHBoxLayout()
            prow.setSpacing(9)
            for p in photos:
                im = ImageLabel(placeholder=m["name"], radius=12)
                im.setFixedSize(128, 88)
                im.set_image(p.get("url") or "", p.get("cached_path") or "", p.get("title") or m["name"])
                im.setCursor(Qt.PointingHandCursor)
                pid = int(p["id"])
                im.mouseReleaseEvent = lambda ev, photo_id=pid: self._preview_photo(photo_id)  # type: ignore[method-assign]
                prow.addWidget(im)
            prow.addStretch(1)
            hl.addLayout(prow)

        hl.addStretch(1)
        scroll.setWidget(host)
        self.detail_layout.addWidget(scroll)

    def _toggle_member_follow(self, member_id: int):
        if not hasattr(self.db, "toggle_follow"):
            return
        m = self.db.get_member(int(member_id))
        if not m:
            return
        now = self.db.toggle_follow("member", str(member_id), str(m["name"]), {"subtitle": " · ".join(x for x in [str(m.get("division") or ""), str(m.get("team") or "")] if x)})
        old_frame = self.content_fade.capture()
        self._render_detail()
        self.content_fade.reveal(old_frame)
        if hasattr(self.shell, "toast"):
            self.shell.toast(f"{'已把「' + str(m['name']) + '」加入心选' if now else '已从心选移除「' + str(m['name']) + '」'}", "success" if now else "info")
        if hasattr(self.shell, "notify_follow_changed"):
            self.shell.notify_follow_changed("members")

    def _edit_member(self):
        m = self.current_member
        if not m:
            return
        dlg = MemberEditDialog(self.db, m, self)
        if dlg.exec() == QDialog.Accepted:
            self.refresh()
            self.shell.toast("成员资料已更新", "success")

    def _ai_for_member(self):
        m = self.current_member
        if not m:
            return
        recent = self.db.query_news({"member_id": int(m["id"]), "sort": "time"}, limit=6)
        if not recent:
            self.shell.toast("暂未找到与她相关的资讯，请先同步最新热点", "info")
            return
        self.shell.open_ai_dialog([int(n["id"]) for n in recent], preselect_member_ids=[int(m["id"])])

    def _open_gallery_for(self, member_id: int):
        page = getattr(self.shell, "gallery_page", None)
        if page is not None:
            try:
                if not page.open_member(member_id):
                    return
            except Exception:
                self.shell._log_exception("open gallery for member")
                self.shell.toast("打开成员图集失败，请稍后重试", "error")
                return
        self.shell.show_page("gallery")

    def _search_hot_for_member(self, name: str):
        keyword = re.sub(r"\s+", " ", str(name or "")).strip()
        if not keyword:
            return
        self.shell.open_hot_search(keyword)

    def _open_weibo_for_member(self, uid: str) -> bool:
        """Open only a profile built from the member's official numeric UID."""
        url = weibo_profile_url(uid)
        if not url:
            return False
        opened = bool(QDesktopServices.openUrl(QUrl(url)))
        if not opened:
            self.shell.toast("无法打开默认浏览器，请检查系统默认应用设置", "warning")
        return opened

    def _preview_photo(self, photo_id: int):
        from .pages_more import ImagePreviewDialog
        dlg = ImagePreviewDialog(self.db, photo_id, self)
        dlg.exec()
