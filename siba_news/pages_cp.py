"""CP 追溯：一份可追溯来源的、非官方的粉丝文化关系档案。

This page deliberately stays read-only.  The first edition contains a small,
hand-curated catalogue; it is not an exhaustive pairing database and it never
infers facts about private relationships.  Official activity records and
fandom names are kept visibly separate.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QFrame, QGridLayout, QHBoxLayout, QLabel,
    QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

from . import icons
from .config import assets_dir
from .cp_catalog import CpCatalog, CpCatalogError, CpEntry, CpMember, filter_cp_entries, load_cp_catalog
from .image_cache import AvatarWidget
from .pages_core import ClickableFrame, page_header
from .theme import palette
from .widgets import ChipButton, EmptyState, IconChip, SearchBox, clear_layout, label, tag


TONE_CHIP = {"rose": "accent", "violet": "violet", "ocean": "teal", "amber": "gold"}
CATEGORY_LABEL = {"official": "官方活动记录", "fan": "粉丝文化称谓"}


def theme_colors() -> dict:
    return palette(QApplication.instance().property("sibaTheme") or "light")


class _KeyboardClickFrame(ClickableFrame):
    """Clickable surface that also works from the keyboard."""

    def __init__(self, object_name: str, parent=None):
        super().__init__(object_name, parent)
        self.setFocusPolicy(Qt.StrongFocus)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.clicked.emit()
            event.accept()
            return
        super().keyPressEvent(event)


class CpMemberCard(_KeyboardClickFrame):
    """One-person mini card: opens the gallery search, never pretends to be a photo."""

    def __init__(self, member: CpMember, tone: str, c: dict, parent=None):
        super().__init__("SubtleCard", parent)
        self.member = member
        self.tone = tone
        self.setProperty("cpKind", "person")
        self.setProperty("cpTone", tone)
        self.setAccessibleName(f"查看{member.name}的相关图集")
        self.setToolTip(f"前往热点图集，按「{member.name}」检索已收藏的公开图集")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        row = QHBoxLayout(self)
        row.setContentsMargins(9, 8, 8, 8)
        row.setSpacing(8)
        self.avatar = AvatarWidget(44)
        path = assets_dir() / "cp_portraits" / member.portrait
        if path.is_file():
            pixmap = QPixmap(str(path))
            if not pixmap.isNull():
                self.avatar.set_pixmap(pixmap)
        if self.avatar._pm is None:
            self.avatar.set_member({"name": member.name, "sid": ""})
        row.addWidget(self.avatar, 0, Qt.AlignVCenter)
        col = QVBoxLayout()
        col.setSpacing(0)
        col.addWidget(label(member.name, "", wrap=False, size=15, weight=750, color=c["text"]))
        col.addWidget(label(member.meta, "", wrap=True, size=10.5, color=c["muted"]))
        row.addLayout(col, 1)
        row.addWidget(label("›", "", wrap=False, size=19, weight=700, color=c["accentText"]), 0, Qt.AlignVCenter)


class CpCard(QFrame):
    """A single editorial CP card.  Three independently addressable actions."""

    hotRequested = Signal(str, str, bool)
    galleryRequested = Signal(str)
    sourceRequested = Signal(str)
    followRequested = Signal(str)

    def __init__(self, entry: CpEntry, c: dict, parent=None, followed: bool = False):
        super().__init__(parent)
        self.entry = entry
        self.c = c
        self.person_cards: list[CpMemberCard] = []
        self.source_buttons: list[QPushButton] = []
        self.setObjectName("Card")
        self.setProperty("cpKind", "combination")
        self.setProperty("cpTone", entry.tone)
        self.setAccessibleName(f"{entry.name}：{CATEGORY_LABEL.get(entry.category, entry.category)}")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        chip_tone = TONE_CHIP.get(entry.tone, "accent")
        tone_color = {
            "accent": c["accentText"], "violet": c["violet"], "teal": c["teal"], "gold": c["gold"],
        }.get(chip_tone, c["accentText"])
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 13)
        lay.setSpacing(9)

        # -------------------------------------------------------------- header
        head = QHBoxLayout()
        head.setSpacing(10)
        self.heart_chip = IconChip("heart", chip_tone, 36)
        head.addWidget(self.heart_chip, 0, Qt.AlignTop)
        names = QVBoxLayout()
        names.setSpacing(1)
        names.setAlignment(Qt.AlignTop)
        # Keep the title on one line in a 36px optical band, the exact height
        # of the heart chip. Without this band QLabel's wrapped size hint
        # alternates between one and two line heights depending on whether an
        # alias follows, so some titles sat a few pixels lower than others.
        title = label(entry.name, "", wrap=False, size=22, weight=820, color=c["text"])
        title.setFixedHeight(36)
        title.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.title_label = title
        names.addWidget(title, 0, Qt.AlignTop)
        self.alias_label = None
        if entry.aliases:
            alias = label("又称 " + " / ".join(entry.aliases), "", wrap=True, size=10.5, color=c["muted"])
            self.alias_label = alias
            names.addWidget(alias, 0, Qt.AlignTop)
        head.addLayout(names, 1)
        badges = QVBoxLayout()
        badges.setSpacing(5)
        category_tone = "accent" if entry.category == "official" else "violet"
        self.category_tag = tag(CATEGORY_LABEL.get(entry.category, entry.category), category_tone)
        self.category_tag.setAccessibleName(f"资料类别：{self.category_tag.text()}")
        badges.addWidget(self.category_tag, 0, Qt.AlignRight)
        self.badge = tag(entry.badge, "outline")
        self.badge.setAccessibleName(f"档案标签：{entry.badge}")
        badges.addWidget(self.badge, 0, Qt.AlignRight)
        head.addLayout(badges)
        lay.addLayout(head)

        # ------------------------------------------------------------- members
        people = QHBoxLayout()
        people.setSpacing(6)
        first, second = entry.members
        for index, member in enumerate((first, second)):
            person = CpMemberCard(member, entry.tone, c)
            person.clicked.connect(lambda name=member.name: self.galleryRequested.emit(name))
            self.person_cards.append(person)
            people.addWidget(person, 1)
            if index == 0:
                heart = QLabel()
                heart.setAlignment(Qt.AlignCenter)
                heart.setFixedWidth(24)
                heart.setPixmap(icons.pixmap("heart", tone_color, 15))
                heart.setAccessibleName("关系连接符")
                people.addWidget(heart, 0, Qt.AlignVCenter)
        lay.addLayout(people)

        # ---------------------------------------------------------- editorial copy
        self.summary_label = label(entry.summary, "", wrap=True, size=13, color=c["text2"])
        self.summary_label.setAccessibleName(f"{entry.name}关系简介")
        lay.addWidget(self.summary_label)
        self.highlight_labels: list[QLabel] = []
        for mark in entry.highlights:
            row = QHBoxLayout()
            row.setSpacing(7)
            mark_tag = tag(mark.tag, "gold" if entry.category == "official" else "violet")
            mark_tag.setFixedWidth(62)
            mark_tag.setAlignment(Qt.AlignCenter)
            row.addWidget(mark_tag, 0, Qt.AlignTop)
            text = label(mark.text, "", wrap=True, size=12, color=c["muted"])
            row.addWidget(text, 1)
            lay.addLayout(row)
            self.highlight_labels.append(text)

        # With a shared card height, keep the provenance/action block anchored
        # to the same bottom baseline. Shorter dossiers breathe in this gap,
        # while taller ones naturally consume it.
        lay.addStretch(1)

        # --------------------------------------------------------------- sources
        divider = QFrame()
        divider.setObjectName("Divider")
        divider.setFixedHeight(1)
        lay.addWidget(divider)
        self.open_buttons: list[QPushButton] = []
        self.hot_button = QPushButton("  实时检索热点")
        self.hot_button.setObjectName("LinkButton")
        self.hot_button.setIcon(icons.icon("search", c["link"], 13))
        self.hot_button.setCursor(Qt.PointingHandCursor)
        self.hot_button.setToolTip(f"前往热点聚合，以「{entry.hot_query}」实时检索相关资讯")
        self.hot_button.clicked.connect(
            lambda checked=False, q=entry.hot_query, live=entry.live_query: self.hotRequested.emit(q, live, True)
        )
        actions = QHBoxLayout()
        actions.setContentsMargins(0, 0, 0, 0)
        actions.setSpacing(8)
        actions.addWidget(self.hot_button, 0, Qt.AlignLeft)
        actions.addStretch(1)
        self.follow_button = QPushButton("  加入心选")
        self.follow_button.setObjectName("ChipButton")
        self.follow_button.setCheckable(True)
        self.follow_button.setCursor(Qt.PointingHandCursor)
        self.follow_button.setToolTip("把这份 CP 档案加入「我的心选」，仅保存在本机")
        self.follow_button.clicked.connect(lambda checked=False, cid=entry.id: self.followRequested.emit(cid))
        actions.addWidget(self.follow_button, 0, Qt.AlignRight | Qt.AlignVCenter)
        self.set_followed(followed)
        lay.addLayout(actions)
        for source in entry.sources:
            btn = QPushButton("  " + source.title)
            btn.setObjectName("LinkButton")
            btn.setIcon(icons.icon("external", c["link"], 12))
            btn.setCursor(Qt.PointingHandCursor)
            btn.setToolTip(f"{source.title}\n{source.url}")
            btn.setAccessibleName(f"打开参考来源：{source.title}")
            btn.setStyleSheet("font-size:12px;padding:2px 0px;")
            btn.clicked.connect(lambda checked=False, url=source.url: self.sourceRequested.emit(url))
            self.open_buttons.append(btn)
            lay.addWidget(btn, 0, Qt.AlignLeft)

    def set_followed(self, followed: bool):
        self.followed = bool(followed)
        self.follow_button.blockSignals(True)
        self.follow_button.setChecked(self.followed)
        self.follow_button.setText("  已心选" if self.followed else "  加入心选")
        self.follow_button.setIcon(icons.icon("heart", self.c["accentText"] if self.followed else self.c["muted"], 13))
        self.follow_button.setAccessibleName(("取消心选：" if self.followed else "加入心选：") + self.entry.name)
        self.follow_button.blockSignals(False)


class CpTracePage(QWidget):
    """Searchable gallery of the bundled, versioned CP field guide."""

    hotSearchRequested = Signal(str, str, bool)
    galleryRequested = Signal(str)
    sourceRequested = Signal(str)

    def __init__(self, shell, parent=None):
        super().__init__(parent)
        self.shell = shell
        self.db = getattr(shell, "db", None)
        self.c = theme_colors()
        self.cards: list[CpCard] = []
        self.visible_entries: list[CpEntry] = []
        self._cols = 0
        self._filter = "all"
        self.catalog: CpCatalog | None = None
        self._layout_width = -1
        self._layout_viewport = -1
        self.catalog_error = ""
        try:
            self.catalog = load_cp_catalog()
        except CpCatalogError as exc:
            self.catalog_error = str(exc)

        total = len(self.catalog.entries) if self.catalog else 0
        official = sum(1 for e in self.catalog.entries if e.category == "official") if self.catalog else 0
        fan = total - official
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 18)
        root.setSpacing(11)
        right = QHBoxLayout()
        right.setSpacing(8)
        right.addWidget(tag("非官方名录 · 粉丝文化向", "violet"))
        self.header = page_header(
            "CP 追溯",
            f"从公开活动与社区讨论整理的关系称谓档案 · 当前收录 {total} 组。让舞台记忆有迹可循，也让每一种称谓有据可查。",
        )
        self.header.layout().addLayout(right)
        root.addWidget(self.header)

        # ------------------------------------------------------------ controls
        controls = QHBoxLayout()
        controls.setSpacing(8)
        self.search = SearchBox("搜索 CP 名、别名或成员姓名…")
        self.search.setAccessibleName("搜索 CP 档案")
        self.search.setMinimumWidth(260)
        self.search.setMaximumWidth(410)
        self.search.searchChanged.connect(self._on_search)
        controls.addWidget(self.search, 1)
        self.filter_group = QButtonGroup(self)
        self.filter_group.setExclusive(True)
        self.filter_buttons: dict[str, ChipButton] = {}
        for key, text in (("all", f"全部 {total}"), ("official", f"官方活动 {official}"), ("fan", f"粉丝称谓 {fan}")):
            chip = ChipButton(text, key)
            chip.setAccessibleName(f"筛选：{text}")
            chip.setChecked(key == "all")
            chip.clicked.connect(lambda checked=False, value=key: self._set_filter(value))
            self.filter_group.addButton(chip)
            self.filter_buttons[key] = chip
            controls.addWidget(chip)
        controls.addStretch(1)
        self.count_label = label("", "Muted")
        controls.addWidget(self.count_label)
        root.addLayout(controls)

        # ------------------------------------------------------------ notice
        notice = QFrame()
        notice.setObjectName("SubtleCard")
        notice.setProperty("cpKind", "notice")
        nl = QHBoxLayout(notice)
        nl.setContentsMargins(12, 8, 12, 8)
        nl.setSpacing(9)
        nl.addWidget(IconChip("info", "gold", 28), 0, Qt.AlignTop)
        notice_text = self.catalog.notice if self.catalog else self.catalog_error or "CP 追溯资料暂不可用"
        self.notice_label = label(notice_text, "", wrap=True, size=12, color=self.c["muted"])
        nl.addWidget(self.notice_label, 1)
        root.addWidget(notice)

        # --------------------------------------------------------------- grid
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.host = QWidget()
        self.grid = QGridLayout(self.host)
        self.grid.setContentsMargins(0, 1, 4, 4)
        self.grid.setHorizontalSpacing(14)
        self.grid.setVerticalSpacing(14)
        self.grid.setAlignment(Qt.AlignTop)
        self.scroll.setWidget(self.host)
        root.addWidget(self.scroll, 1)
        self._layout_timer = QTimer(self)
        self._layout_timer.setSingleShot(True)
        self._layout_timer.setInterval(70)
        self._layout_timer.timeout.connect(self._sync_card_geometry)

        footer = QHBoxLayout()
        footer.setSpacing(8)
        footer.addWidget(label("人工策展", "", size=11, weight=700, color=self.c["accentText"]))
        footer.addWidget(label("· 每张卡片附来源链接；称谓与关系描述仅供文化考据，请以官方与当事人公开信息为准。", "Faint", size=11, wrap=True), 1)
        footer.addWidget(label("离线可查 · 不采集个人隐私", "Faint", size=11))
        root.addLayout(footer)

        self.refresh()

    # ------------------------------------------------------------- behaviour
    def _columns_for_width(self, width: int) -> int:
        # Paired portraits need room to breathe.  Keeping card widths fairly
        # consistent across desktop sizes also avoids cramped member names.
        if width < 1120:
            return 1
        if width < 1500:
            return 2
        if width < 2140:
            return 3
        return 4

    def _set_filter(self, key: str):
        self._filter = key if key in ("all", "official", "fan") else "all"
        self._apply_filters()

    def _on_search(self, _text: str = ""):
        self.scroll.verticalScrollBar().setValue(0)
        self._apply_filters()

    def refresh(self):
        """Re-apply current filter; content is bundled so no network is needed."""
        if not hasattr(self, "scroll"):
            return
        self._apply_filters()

    def reset_filters(self):
        self.search.set_keyword("")
        self._filter = "all"
        self.filter_buttons["all"].setChecked(True)
        self._apply_filters()

    def _apply_filters(self):
        if self.catalog is None:
            self.visible_entries = []
            self.count_label.setText("档案暂不可用")
            self._render_grid()
            return
        entries = filter_cp_entries(self.catalog, self.search.text(), self._filter)
        self.visible_entries = entries
        total = len(self.catalog.entries)
        if self._filter == "all" and not self.search.text().strip():
            self.count_label.setText(f"共 {total} 组档案 · 离线可查")
        else:
            self.count_label.setText(f"筛选结果 {len(entries)} / {total} 组")
        self._render_grid()

    def _render_grid(self):
        clear_layout(self.grid)
        self.cards = []
        width = self.width() if self.width() > 200 else 1208
        cols = self._columns_for_width(width)
        self._cols = cols
        for col in range(4):
            self.grid.setColumnStretch(col, 1 if col < cols else 0)
        if not self.visible_entries:
            title = "CP 档案暂时无法读取" if self.catalog is None else "没有找到匹配的 CP 档案"
            description = (
                self.catalog_error or "请重新安装完整应用以恢复内置策展资料。"
                if self.catalog is None
                else "试试 CP 名、别名或成员姓名，也可以切换上方资料类别。本页档案只包含已核验来源的公开内容。"
            )
            empty = EmptyState(title, description, "heart", description_width=560)
            self.grid.addWidget(empty, 0, 0, 1, cols, Qt.AlignHCenter | Qt.AlignTop)
            self._layout_width = width
            self._layout_viewport = self.scroll.viewport().width()
            return
        # Measure at the exact width each card will receive. The deferred timer
        # remeasures once the scrollbar settles and after resizes that keep the
        # same column count.
        viewport_w = self.scroll.viewport().width()
        if viewport_w < 300:
            usable_w = max(320, width - 66)
        else:
            # Reserve the vertical scrollbar's width when the archive is long
            # enough to scroll, so the measurement matches the grid width.
            usable_w = viewport_w - 10
        usable = max(240, usable_w - 4 - 14 * (cols - 1))
        col_width = max(240, usable // cols)
        measured: list[int] = []
        for idx, entry in enumerate(self.visible_entries):
            followed = False
            if self.db is not None and hasattr(self.db, "is_followed"):
                followed = self.db.is_followed("cp", entry.id)
            card = CpCard(entry, self.c, followed=followed)
            card.hotRequested.connect(self._request_hot)
            card.galleryRequested.connect(self._request_gallery)
            card.sourceRequested.connect(self._open_source)
            card.followRequested.connect(self._toggle_follow)
            self.cards.append(card)
            card.ensurePolished()
            natural = card.sizeHint().height()
            wrapped = card.layout().heightForWidth(col_width)
            if wrapped and wrapped > 0:
                natural = max(natural, int(wrapped))
            measured.append(max(200, int(natural)))
        # One shared height for the entire visible archive, not merely one row.
        # Action links sit on a common bottom baseline across every card.
        uniform_h = max(measured) + 4 if measured else 0
        for idx, card in enumerate(self.cards):
            card.setFixedHeight(uniform_h)
            self.grid.addWidget(card, idx // cols, idx % cols, Qt.AlignTop)
        self.host.layout().invalidate()
        self.host.updateGeometry()
        self._layout_width = width
        self._layout_viewport = self.scroll.viewport().width()
        self._layout_timer.start()

    def _request_hot(self, query: str, live_query: str, curated: bool):
        self.hotSearchRequested.emit(query, live_query, curated)

    def _request_gallery(self, name: str):
        self.galleryRequested.emit(name)

    def _open_source(self, url: str):
        self.sourceRequested.emit(url)

    def _toggle_follow(self, entry_id: str):
        if self.db is None or self.catalog is None:
            return
        entry = next((e for e in self.catalog.entries if e.id == entry_id), None)
        if entry is None:
            return
        now = self.db.toggle_follow("cp", entry.id, entry.name, {"subtitle": CATEGORY_LABEL.get(entry.category, entry.category)})
        for card in self.cards:
            if card.entry.id == entry.id:
                card.set_followed(now)
        if hasattr(self.shell, "toast"):
            self.shell.toast(f"{'已把「' + entry.name + '」加入心选' if now else '已从心选移除「' + entry.name + '」'}", "success" if now else "info")
        if hasattr(self.shell, "notify_follow_changed"):
            self.shell.notify_follow_changed("cp")

    def sync_follow_states(self):
        if self.db is None or not hasattr(self, "cards"):
            return
        for card in self.cards:
            card.set_followed(self.db.is_followed("cp", card.entry.id))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.catalog is not None and hasattr(self, "grid"):
            cols = self._columns_for_width(self.width())
            if cols != self._cols or self.width() != self._layout_width:
                self._layout_timer.start()

    def _sync_card_geometry(self):
        """Re-render when the usable width changes, even within one column count."""
        if self.catalog is None or not hasattr(self, "grid"):
            return
        cols = self._columns_for_width(self.width())
        viewport_w = self.scroll.viewport().width()
        if cols != self._cols or self.width() != self._layout_width or viewport_w != self._layout_viewport:
            self._render_grid()
