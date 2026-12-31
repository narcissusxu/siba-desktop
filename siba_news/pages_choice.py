"""我的心选：local-only watch list and the related-content desk."""
from __future__ import annotations

import re

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

from . import icons
from .config import platform_label
from .cp_catalog import CpCatalogError, load_cp_catalog
from .dialog_chrome import FramelessDialog
from .follow_model import collect_related, follow_meta, team_options
from .formatting import relative_time, truncate
from .image_cache import AvatarWidget, ImageLabel
from .pages_core import ClickableFrame, TONE_BY_PLATFORM, page_header, theme_colors
from .widgets import EmptyState, IconChip, SearchBox, clear_layout, icon_button, label, tag


KIND_INFO = {
    "member": ("成员", "users", "teal"),
    "cp": ("CP", "heart", "accent"),
    "team": ("团队", "shield", "violet"),
    "keyword": ("关键词", "tag", "gold"),
}


class _PickerRow(ClickableFrame):
    chosen = Signal()

    def __init__(self, kind: str, label_text: str, subtitle: str, c: dict, followed: bool, member: dict | None = None, parent=None):
        super().__init__("SubtleCard", parent)
        self.setAccessibleName(label_text)
        row = QHBoxLayout(self)
        row.setContentsMargins(10, 8, 10, 8)
        row.setSpacing(10)
        if kind == "member":
            av = AvatarWidget(38)
            av.set_member(member or {"name": label_text, "avatar_url": ""})
            row.addWidget(av)
        else:
            _, icon_name, tone = KIND_INFO.get(kind, KIND_INFO["keyword"])
            row.addWidget(IconChip(icon_name, tone, 34))
        col = QVBoxLayout()
        col.setSpacing(1)
        col.addWidget(label(label_text, "", size=13.5, weight=700, color=c["text"]))
        col.addWidget(label(subtitle or "", "Faint", size=11))
        row.addLayout(col, 1)
        self.action = QPushButton(" 已心选" if followed else " 加入心选")
        self.action.setObjectName("ChipButton")
        self.action.setIcon(icons.icon("check" if followed else "plus", c["accentText"] if followed else c["muted"], 13))
        self.action.setEnabled(not followed)
        self.action.setCursor(Qt.PointingHandCursor)
        self.action.clicked.connect(self.chosen.emit)
        row.addWidget(self.action)
        self.clicked.connect(lambda: (not followed) and self.chosen.emit())


class FollowPickerDialog(FramelessDialog):
    """Searchable chooser for members, CP dossiers or real roster teams."""

    followChosen = Signal(str, str, str, object)

    def __init__(self, db, kind: str, parent=None):
        super().__init__(parent)
        self.db = db
        self.kind = kind if kind in ("member", "cp", "team") else "member"
        self.c = theme_colors()
        names = {"member": ("选择成员", "从成员百科中挑选一位，关注后可在这里查看相关资讯与图集。"),
                 "cp": ("选择 CP", "从 31 组可追溯的 CP 档案中挑选。卡片页也可以直接加入心选。"),
                 "team": ("选择团队", "按当前在团名册中的真实队伍关注；不混入预备生、荣誉毕业生等类别。")}
        title, desc = names[self.kind]
        self.setWindowTitle(title)
        self.setModal(True)
        self.resize(570, 610)
        self.setMinimumSize(500, 480)
        root = QVBoxLayout(self.surface)
        root.setContentsMargins(22, 18, 22, 16)
        root.setSpacing(10)
        head = QHBoxLayout()
        head.addWidget(label(title, "SectionTitle"), 1)
        close = icon_button("x", "关闭 (Esc)", self.c["muted"], 34, 18)
        close.clicked.connect(self.reject)
        head.addWidget(close)
        root.addLayout(head)
        root.addWidget(label(desc, "Muted", wrap=True))
        self.search = SearchBox("搜索姓名、队伍或关键词…")
        self.search.searchChanged.connect(self._reload)
        root.addWidget(self.search)
        self.count_label = label("", "Faint")
        root.addWidget(self.count_label)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        self.host = QWidget()
        self.rows_col = QVBoxLayout(self.host)
        self.rows_col.setContentsMargins(0, 2, 6, 2)
        self.rows_col.setSpacing(7)
        self.rows_col.setAlignment(Qt.AlignTop)
        scroll.setWidget(self.host)
        root.addWidget(scroll, 1)
        self._reload()

    def _candidates(self, query: str) -> list[tuple[str, str, str, dict, dict | None]]:
        q = query.strip().casefold()
        out: list[tuple[str, str, str, dict, dict | None]] = []
        if self.kind == "member":
            for m in self.db.get_members(search=query.strip(), limit=120):
                text = " ".join(str(m.get(k) or "") for k in ("name", "pinyin", "abbr", "aliases", "nickname", "division", "team", "status"))
                if q and q not in text.casefold():
                    continue
                sub = " · ".join(x for x in [str(m.get("division") or ""), str(m.get("team") or ""), str(m.get("status") or "")] if x)
                out.append((str(m["id"]), str(m["name"]), sub, {"subtitle": sub}, m))
        elif self.kind == "cp":
            try:
                entries = load_cp_catalog().entries
            except CpCatalogError:
                entries = []
            for e in entries:
                text = " ".join([e.name, *e.aliases, *e.member_names, e.badge])
                if q and q not in text.casefold():
                    continue
                sub = ("官方活动记录" if e.category == "official" else "粉丝文化称谓") + f" · {' × '.join(e.member_names)}"
                out.append((e.id, e.name, sub, {}, None))
        else:
            for t in team_options(self.db):
                text = f"{t['label']} {t['division']} {t['team']}"
                if q and q not in text.casefold():
                    continue
                sub = f"在团成员 {int(t['active_count'])} 位"
                out.append((t["ref"], t["label"], sub, {"division": t["division"], "team": t["team"], "subtitle": sub}, None))
        return out

    def _reload(self, *_):
        clear_layout(self.rows_col)
        rows = self._candidates(self.search.text())
        self.count_label.setText(f"可选 {len(rows)} 项" + (" · 输入关键词继续筛选" if self.kind == "member" and len(rows) >= 120 else ""))
        if not rows:
            self.rows_col.addWidget(EmptyState("没有找到可选项", "换一个姓名、队伍或关键词试试。", "search", description_width=360))
            return
        followed = self.db.follow_keys()
        for ref, name, sub, meta, member in rows:
            row = _PickerRow(self.kind, name, sub, self.c, (self.kind, ref) in followed, member)
            row.chosen.connect(lambda k=self.kind, r=ref, n=name, m=meta: self._choose(k, r, n, m))
            self.rows_col.addWidget(row)

    def _choose(self, kind: str, ref: str, name: str, meta: dict):
        self.followChosen.emit(kind, ref, name, meta)
        self.accept()


class KeywordFollowDialog(FramelessDialog):
    keywordChosen = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.c = theme_colors()
        self.setWindowTitle("添加关键词")
        self.setModal(True)
        self.resize(470, 250)
        root = QVBoxLayout(self.surface)
        root.setContentsMargins(22, 18, 22, 16)
        root.setSpacing(10)
        head = QHBoxLayout()
        head.addWidget(label("关注一个关键词", "SectionTitle"), 1)
        close = icon_button("x", "关闭 (Esc)", self.c["muted"], 34, 18)
        close.clicked.connect(self.reject)
        head.addWidget(close)
        root.addLayout(head)
        root.addWidget(label("与关键词相关的本地资讯、标题、成员别名和图集，会汇总到「我的心选」。", "Muted", wrap=True))
        self.input = QLineEdit()
        self.input.setPlaceholderText("例如：总选、最佳拍档、公演…")
        self.input.setMaxLength(32)
        self.input.setAccessibleName("心选关键词")
        self.input.returnPressed.connect(self._submit)
        root.addWidget(self.input)
        self.error = label("", "", size=12, color=self.c["danger"])
        root.addWidget(self.error)
        root.addStretch(1)
        foot = QHBoxLayout()
        foot.addStretch(1)
        cancel = QPushButton("取消")
        cancel.setObjectName("SecondaryButton")
        cancel.clicked.connect(self.reject)
        foot.addWidget(cancel)
        ok = QPushButton("  加入心选")
        ok.setObjectName("PrimaryButton")
        ok.setIcon(icons.icon("plus", self.c["onAccent"], 14))
        ok.clicked.connect(self._submit)
        foot.addWidget(ok)
        root.addLayout(foot)

    def _submit(self):
        value = re.sub(r"\s+", " ", self.input.text()).strip()
        if not value:
            self.error.setText("请输入想关注的关键词")
            self.input.setFocus()
            return
        if len(value) > 32:
            self.error.setText("关键词请控制在 32 个字符以内")
            return
        self.keywordChosen.emit(value)
        self.accept()


class FollowColumn(QFrame):
    """One of four independent watch-list columns."""

    addRequested = Signal(str)
    removeRequested = Signal(str, str)

    def __init__(self, kind: str, follows: list[dict], c: dict, db, parent=None):
        super().__init__(parent)
        self.kind = kind
        self.c = c
        self.db = db
        self.items = follows
        title, icon_name, tone = KIND_INFO[kind]
        self.setObjectName("Card")
        self.setProperty("choiceKind", kind)
        self.setAccessibleName(f"我的心选 · {title}")
        self.setMinimumHeight(242)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(13, 11, 11, 10)
        lay.setSpacing(8)
        head = QHBoxLayout()
        head.setSpacing(7)
        head.addWidget(IconChip(icon_name, tone, 30))
        head.addWidget(label(title if kind != "keyword" else "关键词", "", size=15, weight=780, color=c["text"]))
        count = tag(str(len(follows)), "accent" if kind in ("member", "cp") else tone)
        count.setAccessibleName(f"{title}关注数量 {len(follows)}")
        head.addWidget(count)
        head.addStretch(1)
        add = QPushButton("  添加")
        add.setObjectName("LinkButton")
        add.setIcon(icons.icon("plus", c["link"], 13))
        add.setAccessibleName(f"添加{title}关注")
        add.setCursor(Qt.PointingHandCursor)
        add.clicked.connect(lambda: self.addRequested.emit(self.kind))
        self.add_button = add
        head.addWidget(add)
        lay.addLayout(head)
        if not follows:
            hint = {"member": "关注喜欢的成员\n新动态不再错过", "cp": "把常看的搭档加入心选\n从卡片页也能一键关注", "team": "关注一支队伍\n看看成员们的近期动态", "keyword": "关注一个话题词\n让相关资讯主动浮现"}[kind]
            empty = label(hint, "Faint", wrap=True, size=12)
            empty.setAlignment(Qt.AlignCenter)
            lay.addWidget(empty, 1)
            return
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("QScrollArea{background:transparent;border:none;}")
        host = QWidget()
        col = QVBoxLayout(host)
        col.setContentsMargins(0, 1, 4, 1)
        col.setSpacing(5)
        col.setAlignment(Qt.AlignTop)
        scroll.setWidget(host)
        catalog = None
        if kind == "cp":
            try:
                catalog = {e.id: e for e in load_cp_catalog().entries}
            except CpCatalogError:
                catalog = {}
        for follow in follows:
            ref, saved_label = str(follow["ref"]), str(follow.get("label") or "")
            meta = follow_meta(db, kind, ref, saved_label, follow.get("meta"))
            if kind == "cp" and catalog is not None and ref in catalog:
                e = catalog[ref]
                meta["label"], meta["subtitle"] = e.name, ("官方活动记录" if e.category == "official" else "粉丝文化称谓") + f" · {' × '.join(e.member_names)}"
            row = QFrame()
            row.setObjectName("SubtleCard")
            row.setAccessibleName(f"已关注{meta.get('label', saved_label)}")
            rl = QHBoxLayout(row)
            rl.setContentsMargins(7, 6, 4, 6)
            rl.setSpacing(7)
            if kind == "member":
                m = db.get_member(int(ref)) if ref.isdigit() else None
                av = AvatarWidget(30)
                av.set_member(m or {"name": meta.get("label", saved_label), "avatar_url": meta.get("avatar_url", "")})
                rl.addWidget(av)
            else:
                rl.addWidget(IconChip(icon_name, tone, 28))
            col_text = QVBoxLayout()
            col_text.setSpacing(0)
            title_text = truncate(str(meta.get("label", saved_label)), 24)
            col_text.addWidget(label(title_text, "", size=12.5, weight=700, color=c["text"]))
            subtitle = truncate(str(meta.get("subtitle") or ""), 22)
            if subtitle:
                col_text.addWidget(label(subtitle, "Faint", size=10.5))
            rl.addLayout(col_text, 1)
            remove = icon_button("x", f"移除关注：{meta.get('label', saved_label)}", c["muted"], 26, 13)
            remove.setAccessibleName(f"移除关注{meta.get('label', saved_label)}")
            remove.clicked.connect(lambda checked=False, r=ref: self.removeRequested.emit(self.kind, r))
            rl.addWidget(remove)
            col.addWidget(row)
        lay.addWidget(scroll, 1)


class _RelatedNewsRow(ClickableFrame):
    def __init__(self, news: dict, members: list[dict], c: dict, parent=None):
        super().__init__("SubtleCard", parent)
        self.news = news
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 9, 12, 9)
        lay.setSpacing(10)
        lay.addWidget(tag(news.get("platform_label") or platform_label(news.get("platform")), TONE_BY_PLATFORM.get(news.get("platform"), "info")), 0, Qt.AlignVCenter)
        col = QVBoxLayout()
        col.setSpacing(3)
        col.addWidget(label(truncate(news.get("title") or "（无标题）", 46), "", size=14, weight=650, color=c["text"]))
        names = [m["name"] for m in members if not m.get("ambiguous")][:3]
        bits = [relative_time(news.get("published_at"))]
        if names:
            bits.append(" / ".join(names) + (" 等" if len(members) > 3 else ""))
        bits.append("来自心选：" + " / ".join(news.get("_matches") or []))
        col.addWidget(label("  ·  ".join(bits), "Faint", size=11))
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


class _RelatedPhotoTile(ClickableFrame):
    def __init__(self, photo: dict, c: dict, parent=None):
        super().__init__("SubtleCard", parent)
        self.photo = photo
        self.setAccessibleName(f"相关图集：{photo.get('title') or '未命名图片'}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(9, 9, 9, 9)
        lay.setSpacing(5)
        img = ImageLabel(photo.get("title") or photo.get("member_name") or "心选图集", 10)
        img.setFixedHeight(118)
        img.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        img.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        img.set_image(photo.get("url") or "", photo.get("cached_path") or "", photo.get("title") or "", 500)
        lay.addWidget(img)
        t = label(truncate(photo.get("title") or "未命名图片", 22), "", size=12.5, weight=700, color=c["text"])
        t.setToolTip(photo.get("title") or "")
        lay.addWidget(t)
        meta = label(f"{photo.get('member_name') or '相关图集'}  ·  {' / '.join(photo.get('_matches') or [])}", "Faint", size=10.5)
        meta.setToolTip(meta.text())
        lay.addWidget(meta)


class MyChoicePage(QWidget):
    """Four distinct follow columns + an aggregated local related-content feed."""

    def __init__(self, shell, parent=None):
        super().__init__(parent)
        self.shell = shell
        self.db = shell.db
        self.c = theme_colors()
        self.columns: dict[str, FollowColumn] = {}
        self.follows: list[dict] = []
        self.related: dict = {"news": [], "photos": [], "people": {}, "cp": {}}
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 18)
        root.setSpacing(12)
        right = QHBoxLayout()
        right.addWidget(tag("本地保存 · 不采集隐私", "violet"))
        self.header = page_header("我的心选", "把喜欢的成员、搭档、团队与关键词，收进只属于你的追光清单。")
        self.header.layout().addLayout(right)
        root.addWidget(self.header)
        self.board = QHBoxLayout()
        self.board.setSpacing(12)
        root.addLayout(self.board)
        self.content_scroll = QScrollArea()
        self.content_scroll.setWidgetResizable(True)
        self.content_scroll.setFrameShape(QFrame.NoFrame)
        self.content_host = QWidget()
        self.content_layout = QVBoxLayout(self.content_host)
        self.content_layout.setContentsMargins(0, 2, 6, 4)
        self.content_layout.setSpacing(10)
        self.content_scroll.setWidget(self.content_host)
        root.addWidget(self.content_scroll, 1)
        self.refresh()

    def refresh(self):
        self.follows = self.db.list_follows()
        self.related = collect_related(self.db, self.follows)
        by_kind = {k: [f for f in self.follows if f["kind"] == k] for k in KIND_INFO}
        clear_layout(self.board)
        self.columns = {}
        for kind in ("member", "cp", "team", "keyword"):
            col = FollowColumn(kind, by_kind[kind], self.c, self.db)
            col.addRequested.connect(self._open_add_dialog)
            col.removeRequested.connect(self._remove_follow)
            self.columns[kind] = col
            self.board.addWidget(col, 1)
        total = len(self.follows)
        if total:
            counts = "、".join(f"{KIND_INFO[k][0]} {len(by_kind[k])}" for k in ("member", "cp", "team", "keyword") if by_kind[k])
            self.header.subtitle_label.setText(f"正在关注 {total} 项：{counts}。所有心选与相关动态均保存在这台电脑。")
        else:
            self.header.subtitle_label.setText("把喜欢的成员、搭档、团队与关键词，收进只属于你的追光清单。")
        self._render_related()

    def _render_related(self):
        clear_layout(self.content_layout)
        if not self.follows:
            empty = EmptyState("还没有心选", "点击上方任意一列的「添加」开始关注；在成员百科和 CP 追溯中也能直接加入心选。相关内容只从本机已收录的数据中汇总。", "star", description_width=610)
            self.content_layout.addWidget(empty)
            self.content_layout.addStretch(1)
            return
        news, photos = self.related.get("news") or [], self.related.get("photos") or []
        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(label("心选动态", "SectionTitle"))
        head.addWidget(label(f"本地汇总 {len(news)} 条相关资讯 · {len(photos)} 张相关图集", "Faint", size=12), 0, Qt.AlignBottom)
        head.addStretch(1)
        more = QPushButton("前往热点聚合  →")
        more.setObjectName("LinkButton")
        more.setCursor(Qt.PointingHandCursor)
        more.clicked.connect(lambda: self.shell.show_page("hot"))
        head.addWidget(more)
        self.content_layout.addLayout(head)
        if not news and not photos:
            self.content_layout.addWidget(EmptyState("暂时没有相关本地内容", "你的心选已保存。相关资讯或公开图集被收录后，会自动出现在这里。", "star", description_width=560))
            self.content_layout.addStretch(1)
            return
        mmap = self.db.news_members_map([int(n["id"]) for n in news[:8]])
        for n in news[:8]:
            row = _RelatedNewsRow(n, mmap.get(int(n["id"]), []), self.c)
            row.clicked.connect(lambda nid=int(n["id"]): self.shell.open_news_detail(nid))
            self.content_layout.addWidget(row)
        if len(news) > 8:
            self.content_layout.addWidget(label(f"另有 {len(news) - 8} 条相关资讯未在此展开；前往「热点聚合」可继续浏览全部本地收录。", "Faint", size=11, wrap=True))
        if photos:
            ph = QHBoxLayout()
            ph.setSpacing(8)
            ph.addWidget(label("相关图集", "SectionTitle"))
            ph.addWidget(label(f"共 {len(photos)} 张 · 点击查看该成员的已收录图集", "Faint", size=12), 0, Qt.AlignBottom)
            ph.addStretch(1)
            self.content_layout.addLayout(ph)
            grid = QHBoxLayout()
            grid.setSpacing(10)
            for photo in photos[:4]:
                tile = _RelatedPhotoTile(photo, self.c)
                tile.clicked.connect(lambda p=photo: self._open_photo(p))
                grid.addWidget(tile, 1)
            for _ in range(4 - min(4, len(photos))):
                grid.addStretch(1)
            self.content_layout.addLayout(grid)
        self.content_layout.addStretch(1)

    def _open_add_dialog(self, kind: str):
        if kind == "keyword":
            dlg = KeywordFollowDialog(self)
            dlg.keywordChosen.connect(self._add_keyword)
            dlg.exec()
            return
        dlg = FollowPickerDialog(self.db, kind, self)
        dlg.followChosen.connect(self._add_follow)
        dlg.exec()

    def _add_keyword(self, keyword: str):
        keyword = re.sub(r"\s+", " ", str(keyword or "")).strip()
        if not keyword:
            return
        existed = self.db.is_followed("keyword", keyword.casefold())
        if not existed:
            self.db.add_follow("keyword", keyword.casefold(), keyword, {"subtitle": "关键词关注"})
            if hasattr(self.shell, "toast"):
                self.shell.toast(f"已把「{keyword}」加入心选", "success")
        self.refresh()

    def _add_follow(self, kind: str, ref: str, name: str, meta):
        existed = self.db.is_followed(kind, ref)
        if not existed:
            self.db.add_follow(kind, ref, name, dict(meta or {}))
            if hasattr(self.shell, "toast"):
                self.shell.toast(f"已把「{name}」加入心选", "success")
        self.refresh()
        if hasattr(self.shell, "notify_follow_changed"):
            self.shell.notify_follow_changed("choice")

    def _remove_follow(self, kind: str, ref: str):
        before = next((f for f in self.follows if f["kind"] == kind and f["ref"] == ref), None)
        if self.db.remove_follow(kind, ref):
            self.refresh()
            if hasattr(self.shell, "notify_follow_changed"):
                self.shell.notify_follow_changed("choice")
            if before is not None and hasattr(self.shell, "toast"):
                self.shell.toast(f"已从心选移除「{before.get('label', ref)}」", "info")

    def _open_photo(self, photo: dict):
        name = str(photo.get("member_name") or "").strip()
        if name and hasattr(self.shell, "open_cp_gallery"):
            self.shell.open_cp_gallery(name)
        else:
            self.shell.show_page("gallery")
