"""Offline archive of publicly documented members from past rosters.

The archive is intentionally separate from :class:`MembersPage`: those records
come from the current official roster and power live news attribution, while
this page is a curated, versioned historical reading experience.
"""
from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import (
    QApplication, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton,
    QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

from . import icons
from .config import assets_dir
from .image_cache import AvatarWidget
from .motion import SnapshotCrossfade
from .pages_core import ClickableFrame, page_header
from .theme import palette
from .widgets import EmptyState, IconChip, SearchBox, clear_layout, hline, label, tag


DIVISION_ORDER = ("SNH48", "GNZ48", "BEJ48", "CKG48", "SHY48", "CGT48")
CATEGORY_ORDER = ("明星殿堂", "往期正式成员", "往期预备生", "往期预备及非正式成员")
MISSING = "信息暂缺"


def theme_colors() -> dict:
    return palette(QApplication.instance().property("sibaTheme") or "light")


def _history_portrait(avatar: AvatarWidget, record: dict):
    """Use only a verified, bundled Wikimedia portrait; otherwise draw initials."""
    name = str(record.get("name") or "")
    filename = str(record.get("avatar_file") or "")
    if filename:
        # avatar_file is a basename generated from the member's romanised name.
        from pathlib import Path
        path = assets_dir() / "history_avatars" / Path(filename).name
        if path.is_file():
            pixmap = QPixmap(str(path))
            if not pixmap.isNull():
                avatar.set_pixmap(pixmap)
                return
    avatar.set_member({"name": name, "sid": ""})


def _short_category(record: dict) -> str:
    value = str(record.get("category_label") or "")
    if value == "往期预备及非正式成员":
        return "预备/非正式"
    if value == "往期正式成员":
        return "正式成员"
    return value or "往期成员"


def _format_fetched(value: str) -> str:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).strftime("%Y-%m-%d")
    except (TypeError, ValueError):
        return str(value or "")[:10]


class HistoryMemberRow(ClickableFrame):
    def __init__(self, record: dict, c: dict, active: bool = False, parent=None):
        super().__init__("MemberRow", parent)
        self.record = record
        self.c = c
        self._apply_style(active)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(10)
        avatar = AvatarWidget(42)
        _history_portrait(avatar, record)
        lay.addWidget(avatar)
        col = QVBoxLayout()
        col.setSpacing(2)
        name_row = QHBoxLayout()
        name_row.setSpacing(5)
        name_row.addWidget(label(record["name"], "", size=14, weight=700))
        name_row.addStretch(1)
        col.addLayout(name_row)
        placement = str(record.get("division") or "团体")
        if record.get("team"):
            placement += f" · {record['team']}"
        elif record.get("join_period"):
            placement += f" · {record['join_period']}"
        col.addWidget(label(placement, "Faint", size=11))
        lay.addLayout(col, 1)
        tone = {"hall": "gold", "formal": "violet"}.get(str(record.get("category") or ""), "outline")
        lay.addWidget(tag(_short_category(record), tone), 0, Qt.AlignVCenter)

    def _apply_style(self, active: bool):
        c = self.c
        background = c["accentSoft"] if active else "transparent"
        border = c["accent"] if active else "transparent"
        self.setStyleSheet(
            f"QFrame#MemberRow{{background:{background};border:1px solid {border};border-radius:12px;}}"
            f"QFrame#MemberRow:hover{{background:{c['accentSoft']};border-color:{c['accent']};}}"
        )

    def set_active(self, active: bool):
        self._apply_style(active)


class HistoryMembersPage(QWidget):
    def __init__(self, shell, parent=None):
        super().__init__(parent)
        self.shell = shell
        self.db = shell.db
        self.c = theme_colors()
        self.rows: list[HistoryMemberRow] = []
        self._records: list[dict] = []
        self._row_by_id: dict[int, HistoryMemberRow] = {}
        self._more_btn: QPushButton | None = None
        self._row_batch_size = 36
        self.current_id: int | None = None
        self.current_record: dict | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 18)
        root.setSpacing(12)
        right = QHBoxLayout()
        right.setSpacing(8)
        right.addWidget(tag("离线史料 · 公开来源可追溯", "violet"))
        self.header = page_header("历史成员", "")
        self.header.layout().addLayout(right)
        root.addWidget(self.header)

        split = QHBoxLayout()
        split.setSpacing(14)
        root.addLayout(split, 1)

        # ---------------------------------------------------------- left: index
        left = QFrame()
        left.setObjectName("Card")
        left.setFixedWidth(358)
        ll = QVBoxLayout(left)
        ll.setContentsMargins(12, 12, 12, 10)
        ll.setSpacing(8)
        self.search = SearchBox("搜索姓名、拼音、期别或队伍…")
        self.search.setAccessibleName("搜索历史成员")
        self.search.searchChanged.connect(self._on_search)
        ll.addWidget(self.search)
        combo_row = QHBoxLayout()
        combo_row.setSpacing(7)
        self.div_combo = QComboBox()
        self.cat_combo = QComboBox()
        for combo in (self.div_combo, self.cat_combo):
            combo.setMinimumHeight(34)
            combo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.div_combo.setAccessibleName("按所属团体筛选历史成员")
        self.cat_combo.setAccessibleName("按成员类别筛选历史成员")
        self.div_combo.currentIndexChanged.connect(self._on_filter)
        self.cat_combo.currentIndexChanged.connect(self._on_filter)
        combo_row.addWidget(self.div_combo, 1)
        combo_row.addWidget(self.cat_combo, 1)
        ll.addLayout(combo_row)
        self.count_label = label("", "Faint")
        self.count_label.setWordWrap(True)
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

        # --------------------------------------------------------- right: dossier
        self.detail = QFrame()
        self.detail.setObjectName("Card")
        self.detail_layout = QVBoxLayout(self.detail)
        self.detail_layout.setContentsMargins(0, 0, 0, 0)
        self.content_fade = SnapshotCrossfade(self.detail)
        split.addWidget(self.detail, 1)

        self._populate_filters()
        self.refresh()

    # --------------------------------------------------------------- filters
    def _populate_filters(self):
        stats = self.db.history_stats()
        total = int(stats.get("total") or 0)
        for combo, first in ((self.div_combo, "全部团体"), (self.cat_combo, "全部类别")):
            combo.blockSignals(True)
            combo.clear()
            combo.addItem(f"{first}（{total}）", "")
        for division in DIVISION_ORDER:
            count = int(stats["divisions"].get(division, 0))
            if count:
                self.div_combo.addItem(f"{division}（{count}）", division)
        for category in CATEGORY_ORDER:
            count = int(stats["categories"].get(category, 0))
            if count:
                self.cat_combo.addItem(f"{category}（{count}）", category)
        self.div_combo.blockSignals(False)
        self.cat_combo.blockSignals(False)

    def _on_filter(self, *_):
        self.refresh()

    def _on_search(self, *_):
        self.refresh()

    def _reset_filters(self):
        for combo in (self.div_combo, self.cat_combo):
            combo.blockSignals(True)
            combo.setCurrentIndex(0)
            combo.blockSignals(False)
        self.search.set_keyword("")

    def refresh(self):
        self.content_fade.clear()
        stats = self.db.history_stats()
        total = int(stats.get("total") or 0)
        portraits = int(stats.get("portraits") or 0)
        biographies = int(stats.get("biographies") or 0)
        subtitle = (
            f"{total} 位往期成员 · {portraits} 份核验肖像 · {biographies} 篇人物简介。"
            "独立于现役名册的离线史料，未收录字段标「信息暂缺」。"
        )
        self.header.subtitle_label.setText(subtitle)  # type: ignore[attr-defined]
        division = str(self.div_combo.currentData() or "")
        category = str(self.cat_combo.currentData() or "")
        query = self.search.text().strip()
        records = self.db.query_history_members(division=division, category=category, search=query, limit=5000)
        self._records = records
        self.rows = []
        self._row_by_id = {}
        self._more_btn = None
        clear_layout(self.list_col)
        if total == 0:
            self.count_label.setText("历史成员资料尚未载入")
            self.list_col.addWidget(EmptyState("暂无历史成员资料", "请重新启动应用，系统会自动载入随应用提供的离线历史档案。", "history"))
            self.list_col.addStretch(1)
            self._render_detail()
            return
        is_filtered = bool(division or category or query)
        if is_filtered:
            self.count_label.setText(f"筛选结果 {len(records)} 位 / 共 {total} 位")
        else:
            self.count_label.setText(f"共 {total} 位 · 肖像 {portraits} 位 · 简介 {biographies} 篇 · 离线可查")
        if not records:
            self.list_col.addWidget(EmptyState("没有匹配的历史成员", "试试姓名、拼音、团体、期别或队伍，也可以减少筛选条件。", "search"))
            self.list_col.addStretch(1)
            self.current_id = None
        else:
            visible_ids = {int(item["id"]) for item in records}
        if records and (not self.current_id or int(self.current_id) not in visible_ids):
            # Open on the richest matching dossier rather than an empty-looking
            # recently removed row. The unfiltered list keeps newest exits first.
            candidates = records if is_filtered else self.db.query_history_members(limit=5000)
            def completeness(item: dict) -> tuple:
                filled = sum(bool(str(item.get(key) or "").strip()) for key in (
                    "birthday", "birth_place", "team", "ranking", "remark", "intro",
                ))
                return (
                    bool(item.get("avatar_file")), filled, len(str(item.get("intro") or "")),
                    len(item.get("trajectory") or []), len(item.get("sources") or []),
                )
            if candidates:
                self.current_id = int(max(candidates, key=completeness)["id"])
        if records:
            self._append_rows(self._row_batch_size, add_stretch=True)
        self._render_detail()

    # --------------------------------------------------------------- virtual list
    def _append_rows(self, count: int, add_stretch: bool = False):
        if len(self.rows) >= len(self._records):
            return
        start = len(self.rows)
        end = min(len(self._records), start + max(1, int(count)))
        button_index = self.list_col.indexOf(self._more_btn) if self._more_btn is not None else -1
        for record in self._records[start:end]:
            row = HistoryMemberRow(record, self.c, active=int(record["id"]) == self.current_id)
            row.clicked.connect(lambda mid=int(record["id"]): self._select_member(mid))
            self.rows.append(row)
            self._row_by_id[int(record["id"])] = row
            if button_index >= 0:
                self.list_col.insertWidget(button_index, row)
                button_index += 1
            else:
                self.list_col.addWidget(row)
        remaining = len(self._records) - len(self.rows)
        if remaining > 0:
            if self._more_btn is None:
                self._more_btn = QPushButton("")
                self._more_btn.setObjectName("SecondaryButton")
                self._more_btn.setCursor(Qt.PointingHandCursor)
                self._more_btn.clicked.connect(self._load_more)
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

    def _load_more(self):
        self._append_rows(self._row_batch_size)

    def _on_list_scroll(self, value: int):
        if self._more_btn is None:
            return
        bar = self.list_scroll.verticalScrollBar()
        if bar.maximum() > 0 and value >= bar.maximum() - 96:
            self._load_more()

    def _select_member(self, member_id: int):
        member_id = int(member_id)
        changed = self.current_id is not None and int(self.current_id) != member_id
        old_frame = self.content_fade.capture() if changed else None
        self.current_id = member_id
        for row in self.rows:
            row.set_active(int(row.record["id"]) == self.current_id)
        self._render_detail()
        if old_frame is not None:
            self.content_fade.reveal(old_frame)

    # --------------------------------------------------------------- dossier
    def _render_detail(self):
        clear_layout(self.detail_layout)
        record = self.db.get_history_member(self.current_id) if self.current_id else None
        if not record:
            self.current_record = None
            self.detail_layout.addWidget(EmptyState("选择一位历史成员", "从左侧名册选择成员，查看公开档案、成员历程与资料来源。", "history"))
            return
        self.current_record = record
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        host = QWidget()
        hl = QVBoxLayout(host)
        hl.setContentsMargins(22, 20, 22, 18)
        hl.setSpacing(11)

        hl.addWidget(self._build_hero(record))
        # One-click research shortcuts, available even when an old record has
        # few surviving fields. Hot search queries by verified name; the
        # gallery clears stale filters and searches public photos by name.
        actions = QHBoxLayout()
        actions.setSpacing(8)
        member_name = str(record.get("name") or "").strip()
        self.hot_search_btn = QPushButton("前往热点聚合检索")
        self.hot_search_btn.setObjectName("SecondaryButton")
        self.hot_search_btn.setProperty("historyAction", "hot")
        self.hot_search_btn.setIcon(icons.icon("search", self.c["accentText"], 14))
        self.hot_search_btn.setCursor(Qt.PointingHandCursor)
        self.hot_search_btn.setToolTip(f"跳转到热点聚合，以「{member_name}」为关键词检索相关资讯")
        self.hot_search_btn.clicked.connect(
            lambda checked=False, keyword=member_name: self._search_hot_for_member(keyword)
        )
        actions.addWidget(self.hot_search_btn)
        self.gallery_btn = QPushButton("前往热点图集")
        self.gallery_btn.setObjectName("SecondaryButton")
        self.gallery_btn.setProperty("historyAction", "gallery")
        self.gallery_btn.setIcon(icons.icon("image", self.c["accentText"], 14))
        self.gallery_btn.setCursor(Qt.PointingHandCursor)
        self.gallery_btn.setToolTip(f"跳转到热点图集，按「{member_name}」检索已收录的公开图片")
        self.gallery_btn.clicked.connect(
            lambda checked=False, name=member_name: self._open_gallery_for_member(name)
        )
        actions.addWidget(self.gallery_btn)
        actions.addStretch(1)
        hl.addLayout(actions)
        hl.addLayout(self._section_title("基础档案", "公开资料整理 · 未收录标「信息暂缺」"))
        hl.addLayout(self._build_facts(record))
        hl.addLayout(self._section_title("人物简介", "经核验的公开来源原文摘录"))
        hl.addWidget(self._build_intro(record))
        trajectory = [item for item in (record.get("trajectory") or []) if isinstance(item, dict)]
        hint = (
            f"共 {len(trajectory)} 段公开记录 · 同名成员跨团、跨队经历已合并"
            if len(trajectory) > 1
            else "公开记录的成员阶段 · 包含期别、队伍与退出信息"
        )
        hl.addLayout(self._section_title("成员履历", hint))
        hl.addWidget(self._build_trajectory(trajectory))
        hl.addLayout(self._section_title("资料来源与说明", "可追溯至公开页面与修订版本"))
        hl.addWidget(self._build_sources(record))
        hl.addStretch(1)
        scroll.setWidget(host)
        self.detail_layout.addWidget(scroll)
        scroll.verticalScrollBar().setValue(0)

    def _search_hot_for_member(self, name: str):
        keyword = " ".join(str(name or "").split())
        if keyword:
            self.shell.open_hot_search(keyword)

    def _open_gallery_for_member(self, name: str):
        keyword = " ".join(str(name or "").split())
        if keyword:
            self.shell.open_history_gallery(keyword)

    def _section_title(self, title: str, hint: str = "") -> QHBoxLayout:
        row = QHBoxLayout()
        row.setContentsMargins(0, 2, 0, 0)
        row.setSpacing(8)
        row.addWidget(label(title, "SectionTitle"))
        if hint:
            hint_label = label(hint, "Faint", size=12)
            hint_label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
            row.addWidget(hint_label, 1, Qt.AlignBottom)
        else:
            row.addStretch(1)
        return row

    def _build_hero(self, record: dict) -> QFrame:
        c = self.c
        hero = QFrame()
        hero.setObjectName("HistoryHero")
        hero.setStyleSheet(
            "QFrame#HistoryHero{"
            f"background: qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 {c['heroFrom']},stop:0.56 {c['heroMid']},stop:1 {c['heroTo']});"
            "border:1px solid rgba(255,255,255,0.22);border-radius:18px;}"
        )
        row = QHBoxLayout(hero)
        row.setContentsMargins(20, 17, 20, 17)
        row.setSpacing(16)
        avatar = AvatarWidget(94)
        _history_portrait(avatar, record)
        row.addWidget(avatar, 0, Qt.AlignVCenter)
        info = QVBoxLayout()
        info.setSpacing(4)
        title_row = QHBoxLayout()
        title_row.setSpacing(9)
        title_row.addWidget(label(record["name"], "", size=27, weight=850, color="#FFFFFF"))
        badge = QLabel(str(record.get("category_label") or "往期成员"))
        badge.setStyleSheet(
            "background:rgba(255,255,255,0.15);color:#FFFFFF;border:1px solid rgba(255,255,255,0.26);"
            "border-radius:10px;padding:3px 9px;font-size:11px;font-weight:600;"
        )
        title_row.addWidget(badge, 0, Qt.AlignVCenter)
        title_row.addStretch(1)
        info.addLayout(title_row)
        identity = str(record.get("pinyin") or "").strip()
        if record.get("name_source") and record.get("name_source") != record.get("name"):
            identity += ("  ·  " if identity else "") + f"名录用字：{record['name_source']}"
        if identity:
            info.addWidget(label(identity, "", size=12.5, color=c["heroMuted"], wrap=True))
        placement = "  ·  ".join(
            value for value in (record.get("division"), record.get("team") or "队伍信息暂缺", record.get("join_period")) if value
        )
        info.addWidget(label(placement, "", size=14, weight=650, color="#FFFFFF", wrap=True))
        exit_text = record.get("exit_date_text") or record.get("exit_date") or MISSING
        event = str(record.get("exit_event") or "退出时间").replace("时间", "")
        info.addWidget(label(f"{event}  ·  {exit_text}", "", size=12.5, color=c["heroMuted"]))
        row.addLayout(info, 1)
        return hero

    def _build_facts(self, record: dict) -> QGridLayout:
        c = self.c
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(9)
        fields = [
            ("成员类别", record.get("category_label"), "star"),
            ("所属团体", record.get("division"), "users"),
            ("加入期别", record.get("join_period"), "calendar"),
            ("最终队伍", record.get("team"), "shield"),
            ("生日", record.get("birthday"), "calendar"),
            ("出生地", record.get("birth_place"), "home"),
            (str(record.get("exit_event") or "退出时间"), record.get("exit_date_text") or record.get("exit_date"), "clock"),
            ("公开排名", record.get("ranking"), "flame"),
            ("公开备注", record.get("remark"), "info"),
        ]
        for idx, (title, value, icon_name) in enumerate(fields):
            present = bool(str(value or "").strip())
            card = QFrame()
            card.setObjectName("SubtleCard")
            card.setProperty("historyField", title)
            card.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
            box = QHBoxLayout(card)
            box.setContentsMargins(7, 9, 7, 9)
            box.setSpacing(6)
            box.addWidget(IconChip(icon_name, "accent" if present else "gold", 28), 0, Qt.AlignTop)
            col = QVBoxLayout()
            col.setSpacing(1)
            col.addWidget(label(title, "Faint", size=11))
            val = label(str(value) if present else MISSING, "", size=12.5, weight=650 if present else None, color=c["text"] if present else c["muted"], wrap=True)
            val.setProperty("historyValue", "present" if present else "missing")
            col.addWidget(val)
            box.addLayout(col, 1)
            grid.addWidget(card, idx // 3, idx % 3)
        for col in range(3):
            grid.setColumnStretch(col, 1)
        return grid

    def _build_intro(self, record: dict) -> QFrame:
        c = self.c
        box = QFrame()
        box.setObjectName("SubtleCard")
        lay = QVBoxLayout(box)
        lay.setContentsMargins(14, 11, 14, 11)
        lay.setSpacing(6)
        intro = str(record.get("intro") or "").strip()
        if intro:
            quote_row = QHBoxLayout()
            quote_row.setSpacing(8)
            mark = QLabel("“")
            mark.setStyleSheet(f"color:{c['accentText']};font-size:25px;font-weight:700;")
            quote_row.addWidget(mark, 0, Qt.AlignTop)
            body = label(intro, "", wrap=True, color=c["text2"], size=14)
            body.setTextInteractionFlags(Qt.TextSelectableByMouse)
            quote_row.addWidget(body, 1)
            lay.addLayout(quote_row)
            bio = record.get("bio_source") or {}
            attribution = "摘录自中文维基百科" + (f"《{bio['title']}》" if bio.get("title") else "")
            if bio.get("revision"):
                attribution += f" · 修订版本 {bio['revision']}"
            attribution += " · 原文遵循 CC BY-SA 4.0 许可"
            attribution_label = label(attribution, "Faint", size=11, wrap=True)
            attribution_label.setProperty("historyBioAttribution", "1")
            lay.addWidget(attribution_label)
        else:
            row = QHBoxLayout()
            row.setSpacing(10)
            row.addWidget(IconChip("info", "gold", 34), 0, Qt.AlignTop)
            col = QVBoxLayout()
            col.setSpacing(2)
            col.addWidget(label(f"人物简介 · {MISSING}", "", size=14, weight=700))
            col.addWidget(label("公开来源未收录详细简介，这里不作推测或补写；可通过基础档案、成员履历与来源链接了解已公开的信息。", "Muted", wrap=True, size=12.5))
            row.addLayout(col, 1)
            lay.addLayout(row)
        return box

    def _build_trajectory(self, trajectory: list[dict]) -> QFrame:
        c = self.c
        box = QFrame()
        box.setObjectName("SubtleCard")
        lay = QVBoxLayout(box)
        lay.setContentsMargins(12, 5, 12, 5)
        lay.setSpacing(0)
        if not trajectory:
            lay.setContentsMargins(14, 12, 14, 12)
            lay.addWidget(label(f"成员履历 · {MISSING}", "Muted", wrap=True))
            return box
        for index, item in enumerate(trajectory):
            row_widget = QWidget()
            row_widget.setProperty("historyStage", str(index + 1))
            row = QHBoxLayout(row_widget)
            row.setContentsMargins(4, 9, 4, 9)
            row.setSpacing(12)
            date_col = QVBoxLayout()
            date_col.setSpacing(2)
            date_label = label(str(item.get("exit_date_text") or item.get("exit_date") or "时间暂缺"), "", size=12.5, weight=700, color=c["accentText"])
            date_label.setFixedWidth(128)
            date_col.addWidget(date_label)
            event_text = str(item.get("exit_event") or "退出记录")
            sub_event = event_text if ("时间" in event_text or "记录" in event_text) else event_text
            date_col.addWidget(label(sub_event, "Faint", size=11))
            row.addLayout(date_col)
            divider = QFrame()
            divider.setFixedWidth(1)
            divider.setStyleSheet(f"background:{c['border']};")
            row.addWidget(divider)
            col = QVBoxLayout()
            col.setSpacing(3)
            division = str(item.get("division") or "团体暂缺")
            team = str(item.get("team") or "队伍信息暂缺")
            col.addWidget(label(f"{division}  ·  {team}", "", size=14, weight=700, wrap=True))
            sub_parts = [f"加入期别：{item.get('join_period') or MISSING}"]
            sub_parts.append(f"事件：{event_text}")
            col.addWidget(label("  ·  ".join(sub_parts), "Muted", size=12, wrap=True))
            if item.get("remark"):
                col.addWidget(label(f"公开备注：{item['remark']}", "Muted", size=12, wrap=True))
            row.addLayout(col, 1)
            lay.addWidget(row_widget)
            if index < len(trajectory) - 1:
                lay.addWidget(hline())
        return box

    def _open_url(self, url: str) -> bool:
        if not url:
            return False
        ok = bool(QDesktopServices.openUrl(QUrl(url)))
        if not ok:
            self.shell.toast("无法打开默认浏览器，请检查系统默认应用设置", "warning")
        return ok

    def _build_sources(self, record: dict) -> QFrame:
        c = self.c
        box = QFrame()
        box.setObjectName("SubtleCard")
        lay = QVBoxLayout(box)
        lay.setContentsMargins(14, 11, 14, 11)
        lay.setSpacing(7)
        sources = [item for item in (record.get("sources") or []) if isinstance(item, dict)]
        if not sources:
            lay.addWidget(label(f"公开来源 · {MISSING}", "Muted", wrap=True))
        for index, source in enumerate(sources):
            row = QHBoxLayout()
            row.setSpacing(8)
            col = QVBoxLayout()
            col.setSpacing(1)
            title = str(source.get("title") or "公开资料")
            section = str(source.get("section") or "")
            col.addWidget(label(f"中文维基百科 · {title}" + (f" · 「{section}」" if section else ""), "", size=12.5, weight=650, color=c["text2"], wrap=True))
            meta = []
            if source.get("revision"):
                meta.append(f"修订版本 {source['revision']}")
            if source.get("fetched_at"):
                meta.append(f"快照获取于 {_format_fetched(str(source['fetched_at']))}")
            if meta:
                col.addWidget(label("  ·  ".join(meta), "Faint", size=11, wrap=True))
            row.addLayout(col, 1)
            open_btn = QPushButton("打开来源")
            open_btn.setObjectName("LinkButton")
            open_btn.setIcon(icons.icon("external", c["link"], 13))
            open_btn.setCursor(Qt.PointingHandCursor)
            url = str(source.get("url") or "")
            open_btn.setEnabled(bool(url))
            open_btn.setToolTip(url)
            open_btn.clicked.connect(lambda checked=False, target=url: self._open_url(target))
            row.addWidget(open_btn, 0, Qt.AlignVCenter)
            lay.addLayout(row)
            if index < len(sources) - 1:
                lay.addWidget(hline())
        lay.addWidget(hline())
        if record.get("avatar_file"):
            credit = "Wikimedia Commons"
            if record.get("avatar_credit"):
                credit += f" · 作者 {record['avatar_credit']}"
            if record.get("avatar_license"):
                credit += f" · 许可 {record['avatar_license']}"
            lay.addWidget(label("肖像：" + credit + "。仅用于公开资料存档展示，版权归原作者所有。", "Faint", size=11, wrap=True))
        else:
            lay.addWidget(label("肖像说明：暂未找到可核验的公开肖像，当前以姓名首字展示，并非官方公式照。", "Faint", size=11, wrap=True))
        notice = self.db.get_setting("history_snapshot_notice", "")
        if notice:
            lay.addWidget(label(notice, "Faint", size=11, wrap=True))
        generated = str(self.db.get_setting("history_snapshot_generated_at", "") or "")[:10]
        if generated:
            lay.addWidget(label(f"离线资料快照：{generated}。历史资料仅供学习、研究与收藏交流，最新情况请以官方及权威来源为准。", "Faint", size=11, wrap=True))
        return box
