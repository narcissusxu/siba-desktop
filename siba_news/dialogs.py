"""Modal dialogs: news brief, AI newsroom, generation history."""
from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtCore import Qt, QUrl, QSize, Signal
from PySide6.QtGui import QDesktopServices, QFont, QTextOption
from PySide6.QtWidgets import (QApplication, QDialog, QDoubleSpinBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QPlainTextEdit, QProgressBar, QPushButton, QScrollArea, QSizePolicy, QSpinBox, QStackedLayout, QTextBrowser, QVBoxLayout, QWidget)

from . import APP_NAME, icons
from .ai_service import markdown_to_plain, resolve_provider_config, word_count
from .config import FONT_SCALES, platform_label
from .dialog_chrome import FramelessDialog
from .formatting import fmt_datetime, relative_time, safe_filename, truncate
from .image_cache import AvatarWidget, ImageLabel
from .security import decrypt_secret
from .tasks import AIGenerateWorker
from .theme import palette, scaled_weight
from .widgets import Banner, ChipButton, EmptyState, IconChip, ToggleSwitch, clear_layout, hline, icon_button, label, tag


def _theme() -> dict:
    return palette(QApplication.instance().property("sibaTheme") or "light")


class NewsDetailDialog(FramelessDialog):
    generateRequested = Signal(list, list)
    memberRequested = Signal(int)

    def __init__(self, db, news_id: int, parent=None):
        super().__init__(parent)
        self.db = db
        self.news_id = int(news_id)
        self.news = self.db.one("SELECT n.*, EXISTS(SELECT 1 FROM favorites fv WHERE fv.news_id=n.id) AS is_favorite FROM news n WHERE n.id=?", (news_id,)) or {}
        self.members = self.db.news_members_map([news_id]).get(news_id, [])
        self.c = _theme()
        self.setWindowTitle("资讯详情")
        self.setModal(True)
        self.resize(880, 760)
        self.setMinimumSize(680, 560)
        root = QVBoxLayout(self.surface)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(12)

        top = QHBoxLayout()
        self.tone = {"bilibili": "accent", "douyin": "violet", "weibo": "gold", "toutiao": "danger", "news": "teal"}.get(self.news.get("platform"), "info")
        top.addWidget(tag(self.news.get("platform_label") or platform_label(self.news.get("platform")), self.tone))
        if self.news.get("is_favorite"):
            top.addWidget(tag("已收藏", "accent"))
        if self.news.get("is_seed"):
            top.addWidget(tag("离线快照", "outline"))
        top.addStretch(1)
        close = icon_button("x", "关闭", self.c["muted"], 34, 18)
        close.clicked.connect(self.accept)
        top.addWidget(close)
        root.addLayout(top)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        body = QWidget()
        bl = QVBoxLayout(body)
        bl.setContentsMargins(0, 0, 8, 0)
        bl.setSpacing(13)
        title = label(self.news.get("title") or "（无标题）", "", wrap=True, size=23, weight=800)
        title.setTextInteractionFlags(Qt.TextSelectableByMouse)
        bl.addWidget(title)
        author = self.news.get("author") or "来源未注明"
        meta = label(f"{author}  ·  {fmt_datetime(self.news.get('published_at'))}  ·  站内热度 {float(self.news.get('heat') or 0):.1f}", "Muted", wrap=True)
        bl.addWidget(meta)
        if self.news.get("image_url"):
            img = ImageLabel(placeholder=self.news.get("title") or "资讯配图", radius=14)
            img.setFixedHeight(235)
            img.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            img.set_image(self.news.get("image_url") or "", "", self.news.get("title") or "")
            bl.addWidget(img)
        if self.news.get("has_ambiguous"):
            bl.addWidget(Banner("关联成员中存在同名或昵称推测结果，名称标有「?」的项尚未确认。AI 转写默认不会勾选待确认项。", "warn"))
        sec1 = label("素材摘要", "SectionTitle")
        bl.addWidget(sec1)
        summ = QFrame()
        summ.setObjectName("SubtleCard")
        sl = QVBoxLayout(summ)
        sl.setContentsMargins(15, 13, 15, 13)
        stext = self.news.get("summary") or "采集源仅提供了标题，没有提供摘要正文。请点击下方「打开原文」查看完整报道。"
        slb = label(stext, "", wrap=True, color=self.c["text2"], size=14)
        slb.setTextInteractionFlags(Qt.TextSelectableByMouse)
        sl.addWidget(slb)
        bl.addWidget(summ)
        source_note = self.news.get("source_name") or "公开新闻索引"
        bl.addWidget(label(f"采集来源：{source_note}", "Faint", wrap=True))

        sec2 = QHBoxLayout()
        sec2.addWidget(label("关联成员", "SectionTitle"))
        sec2.addWidget(tag(str(len(self.members)), "outline"))
        sec2.addStretch(1)
        sec2.addWidget(label("自动识别 · 可人工核对", "Faint"))
        bl.addLayout(sec2)
        if self.members:
            for m in self.members:
                row = QFrame()
                row.setObjectName("SubtleCard")
                rl = QHBoxLayout(row)
                rl.setContentsMargins(12, 9, 12, 9)
                rl.setSpacing(10)
                av = AvatarWidget(36)
                av.set_member(m)
                rl.addWidget(av)
                nm = label(m["name"], weight=700)
                rl.addWidget(nm)
                rl.addWidget(tag(f"{m.get('division', '')} {m.get('team', '')}".strip() or "部门未知", "outline"))
                if m.get("status") and m.get("status") != "未知":
                    rl.addWidget(tag(m.get("status"), "success" if m.get("status") == "在团" else ("violet" if m.get("status") == "毕业" else "outline")))
                rl.addStretch(1)
                amb = bool(m.get("ambiguous"))
                conf = label(("同名待确认" if amb else m.get("method") or "已确认") + f" · {int(float(m.get('confidence') or 0) * 100)}%", "", color=self.c["warning"] if amb else self.c["muted"], size=12)
                conf.setToolTip("自动匹配结果仅供辅助，请结合原文核对；昵称匹配置信度较低。")
                rl.addWidget(conf)
                view = QPushButton("成员档案")
                view.setObjectName("SecondaryButton")
                view.setCursor(Qt.PointingHandCursor)
                mids = int(m["member_id"])
                view.clicked.connect(lambda checked=False, mid=mids: self._open_member(mid))
                rl.addWidget(view)
                bl.addWidget(row)
        else:
            bl.addWidget(label("未识别到明确关联的在册成员。这不影响素材收藏与综合新闻转写。", "Muted", wrap=True))
        bl.addStretch(1)
        scroll.setWidget(body)
        root.addWidget(scroll, 1)

        self.feedback = QLabel("")
        self.feedback.setObjectName("SuccessText")
        self.feedback.hide()
        root.addWidget(self.feedback)
        bar = QHBoxLayout()
        bar.setSpacing(8)
        open_btn = QPushButton("  打开原文")
        open_btn.setObjectName("SecondaryButton")
        open_btn.setIcon(icons.icon("external", self.c["text"], 16))
        open_btn.setCursor(Qt.PointingHandCursor)
        open_btn.clicked.connect(self._open_original)
        bar.addWidget(open_btn)
        cp_sum = QPushButton("复制摘要")
        cp_sum.setObjectName("SecondaryButton")
        cp_sum.setCursor(Qt.PointingHandCursor)
        cp_sum.clicked.connect(self._copy_summary)
        bar.addWidget(cp_sum)
        cp_link = QPushButton("复制链接")
        cp_link.setObjectName("SecondaryButton")
        cp_link.setCursor(Qt.PointingHandCursor)
        cp_link.clicked.connect(self._copy_link)
        bar.addWidget(cp_link)
        bar.addStretch(1)
        ai = QPushButton("  AI 转写新闻稿")
        ai.setObjectName("PrimaryButton")
        ai.setIcon(icons.icon("sparkles", self.c["onAccent"], 17))
        ai.setCursor(Qt.PointingHandCursor)
        ai.clicked.connect(self._request_generate)
        bar.addWidget(ai)
        root.addLayout(bar)

    def _flash(self, text: str, ok: bool = True):
        self.feedback.setObjectName("SuccessText" if ok else "DangerText")
        self.feedback.style().unpolish(self.feedback)
        self.feedback.style().polish(self.feedback)
        self.feedback.setText(text)
        self.feedback.show()

    def _open_original(self):
        url = self.news.get("url") or ""
        if url:
            QDesktopServices.openUrl(QUrl(url))

    def _copy_summary(self):
        QApplication.clipboard().setText(self.news.get("summary") or self.news.get("title") or "")
        self._flash("摘要已复制到剪贴板")

    def _copy_link(self):
        QApplication.clipboard().setText(self.news.get("url") or "")
        self._flash("原文链接已复制到剪贴板")

    def _request_generate(self):
        # Emit (news material ids, preselected member ids) so the AI studio turns
        # this exact article into material instead of only selecting people.
        mids = [int(m["member_id"]) for m in self.members if not m.get("ambiguous")]
        self.generateRequested.emit([int(self.news["id"])], mids)
        self.accept()

    def _open_member(self, mid: int):
        self.memberRequested.emit(mid)
        self.accept()


class AIHistoryDialog(FramelessDialog):
    def __init__(self, db, parent=None):
        super().__init__(parent)
        self.db = db
        self.c = _theme()
        self.rows = db.recent_generations(60)
        self.setWindowTitle("历史稿件")
        self.setModal(True)
        self.resize(940, 700)
        self.setMinimumSize(720, 520)
        root = QVBoxLayout(self.surface)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(12)
        head = QHBoxLayout()
        titles = QVBoxLayout()
        titles.setSpacing(2)
        titles.addWidget(label("历史稿件", "PageTitle"))
        titles.addWidget(label("AI 生成结果仅保存在这台电脑，可随时复制或导出。", "Muted"))
        head.addLayout(titles)
        head.addStretch(1)
        close = icon_button("x", "关闭", self.c["muted"], 34, 18)
        close.clicked.connect(self.accept)
        head.addWidget(close)
        root.addLayout(head)
        if not self.rows:
            root.addWidget(EmptyState("还没有历史稿件", "在资讯详情或 AI 转写页选择素材，生成第一篇新闻稿。", "sparkles"))
            return
        split = QHBoxLayout()
        split.setSpacing(14)
        left = QFrame()
        left.setObjectName("Card")
        left.setFixedWidth(280)
        ll = QVBoxLayout(left)
        ll.setContentsMargins(8, 8, 8, 8)
        self.list = __import__("PySide6.QtWidgets", fromlist=["QListWidget"]).QListWidget()
        self.list.setSpacing(2)
        ll.addWidget(self.list)
        split.addWidget(left)
        right = QFrame()
        right.setObjectName("Card")
        rl = QVBoxLayout(right)
        rl.setContentsMargins(20, 16, 20, 16)
        rl.setSpacing(8)
        self.meta = label("", "Muted")
        rl.addWidget(self.meta)
        self.title = label("", "", wrap=True, size=21, weight=800)
        rl.addWidget(self.title)
        rl.addWidget(hline())
        self.view = self._browser()
        rl.addWidget(self.view, 1)
        btns = QHBoxLayout()
        cp = QPushButton("复制纯文本")
        cp.setObjectName("SecondaryButton")
        cp.setCursor(Qt.PointingHandCursor)
        cp.clicked.connect(self._copy_plain)
        btns.addWidget(cp)
        cmd = QPushButton("复制 Markdown")
        cmd.setObjectName("SecondaryButton")
        cmd.setCursor(Qt.PointingHandCursor)
        cmd.clicked.connect(self._copy_md)
        btns.addWidget(cmd)
        btns.addStretch(1)
        self.status = label("", "SuccessText")
        btns.addWidget(self.status)
        rl.addLayout(btns)
        split.addWidget(right, 1)
        root.addLayout(split, 1)
        for row in self.rows:
            from PySide6.QtWidgets import QListWidgetItem
            it = QListWidgetItem(f"{truncate(row.get('title') or '未命名稿件', 21)}\n{fmt_datetime(row.get('created_at'))} · {row.get('model') or row.get('provider')}")
            it.setData(Qt.UserRole, row["id"])
            self.list.addItem(it)
        self.list.currentItemChanged.connect(self._show)
        self.list.setCurrentRow(0)

    def _browser(self):
        b = QTextBrowser()
        b.setOpenExternalLinks(True)
        b.setFrameShape(QFrame.NoFrame)
        b.setStyleSheet("QTextBrowser{background:transparent;border:none;padding:0;}")
        b.document().setDocumentMargin(0)
        return b

    def _current(self) -> dict | None:
        it = self.list.currentItem() if hasattr(self, "list") else None
        if not it:
            return None
        rid = it.data(Qt.UserRole)
        return next((r for r in self.rows if r["id"] == rid), None)

    def _show(self, *_):
        row = self._current()
        if not row:
            return
        self.title.setText(row.get("title") or "")
        self.meta.setText(f"{fmt_datetime(row.get('created_at'))}  ·  {row.get('provider')} / {row.get('model')}  ·  {word_count(row.get('body') or '')} 字")
        self.view.setMarkdown(row.get("body") or "")
        self.status.setText("")

    def _copy_plain(self):
        row = self._current()
        if row:
            QApplication.clipboard().setText(f"{row['title']}\n\n{markdown_to_plain(row['body'])}")
            self.status.setText("已复制纯文本")

    def _copy_md(self):
        row = self._current()
        if row:
            QApplication.clipboard().setText(f"# {row['title']}\n\n{row['body']}")
            self.status.setText("已复制 Markdown")


class AIGenerateDialog(FramelessDialog):
    settingsRequested = Signal()

    def __init__(self, db, news_ids: list[int], preselect_member_ids: list[int] | None = None, parent=None):
        super().__init__(parent)
        self.db = db
        self.c = _theme()
        self.news_list = db.news_by_ids([int(i) for i in news_ids])
        all_ids = [int(n["id"]) for n in self.news_list]
        self.member_map_all = db.news_members_map(all_ids)
        self.worker: AIGenerateWorker | None = None
        self.result: dict | None = None
        self.running = False
        self._template_override = None
        self.settings = db.get_all_settings()
        self.provider = self.settings.get("active_provider") or "deepseek"
        self.cfg = resolve_provider_config(self.provider, db.get_ai_config(self.provider))
        self.key_plain = decrypt_secret(self.cfg.get("key_enc"))
        self.setWindowTitle("AI 新闻转写")
        self.setModal(True)
        self.resize(1040, 790)
        self.setMinimumSize(900, 660)
        root = QVBoxLayout(self.surface)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(12)

        head = QHBoxLayout()
        chip = IconChip("sparkles", "accent", 44)
        head.addWidget(chip)
        tt = QVBoxLayout()
        tt.setSpacing(1)
        tt.addWidget(label("AI 新闻转写", "PageTitle"))
        tt.addWidget(label("基于已选素材与已确认成员生成结构化新闻稿 · 生成内容请核对后发布", "Muted"))
        head.addLayout(tt)
        head.addStretch(1)
        hist = QPushButton("历史稿件")
        hist.setObjectName("SecondaryButton")
        hist.setCursor(Qt.PointingHandCursor)
        hist.clicked.connect(lambda: AIHistoryDialog(self.db, self).exec())
        head.addWidget(hist)
        close = icon_button("x", "关闭", self.c["muted"], 34, 18)
        close.clicked.connect(self.reject)
        head.addWidget(close)
        root.addLayout(head)

        self.cfg_banner = Banner("", "warn")
        self.cfg_ready = bool(self.key_plain and self.cfg.get("base_url") and self.cfg.get("model"))
        if not self.cfg_ready:
            self.cfg_banner.set_message("尚未完成 AI 配置（需要 API Key、Base URL 与模型名称）。请先前往「设置 → AI 配置」保存并测试连接。", "warn")
        root.addWidget(self.cfg_banner)

        content = QHBoxLayout()
        content.setSpacing(14)

        # ---------------- left: controls
        left = QFrame()
        left.setObjectName("Card")
        left.setFixedWidth(352)
        ll = QVBoxLayout(left)
        ll.setContentsMargins(16, 14, 12, 14)
        ll.setSpacing(9)
        lscroll = QScrollArea()
        lscroll.setWidgetResizable(True)
        lscroll.setFrameShape(QFrame.NoFrame)
        lbody = QWidget()
        lb = QVBoxLayout(lbody)
        lb.setContentsMargins(0, 0, 6, 0)
        lb.setSpacing(8)

        # members
        mh = QHBoxLayout()
        mh.addWidget(label("报道对象", "SectionTitle"))
        mh.addStretch(1)
        self.member_count = label("", "Faint")
        mh.addWidget(self.member_count)
        lb.addLayout(mh)
        lb.addWidget(label("默认只勾选可确认的成员；同名或昵称推测项需人工确认后再选。", "Muted", wrap=True, size=12))
        candidates: dict[int, dict] = {}
        for n in self.news_list:
            for m in self.member_map_all.get(int(n["id"]), []):
                candidates.setdefault(int(m["member_id"]), m)
        self.member_buttons: dict[int, QPushButton] = {}
        preselect = [int(x) for x in (preselect_member_ids or [])]
        if not candidates:
            lb.addWidget(label("所选素材暂未识别到具体成员，将作为综合资讯转写。", "Muted", wrap=True, size=12))
        else:
            mscroll = QScrollArea()
            mscroll.setWidgetResizable(True)
            mscroll.setFrameShape(QFrame.NoFrame)
            mscroll.setMaximumHeight(178 if len(candidates) > 4 else max(44, len(candidates) * 39))
            mhost = QWidget()
            ml = QVBoxLayout(mhost)
            ml.setContentsMargins(0, 0, 4, 0)
            ml.setSpacing(5)
            for mid, m in candidates.items():
                btn = ChipButton(f"{m['name']}  ·  {m['division']} {m['team']}".strip())
                btn.setCheckable(True)
                amb = bool(m.get("ambiguous"))
                if preselect:
                    checked = mid in preselect
                else:
                    checked = not amb
                btn.setChecked(checked)
                btn.setToolTip("同名或昵称推测，尚未确认；勾选即表示你已人工确认" if amb else f"已确认关联：{m['name']}（{m.get('status', '')}）")
                if amb:
                    btn.setText(f"{m['name']}  ·  待确认")
                btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
                btn.toggled.connect(self._update_counts)
                ml.addWidget(btn)
                self.member_buttons[mid] = btn
            ml.addStretch(1)
            mscroll.setWidget(mhost)
            lb.addWidget(mscroll)
        lb.addSpacing(4)

        # materials
        mth = QHBoxLayout()
        mth.addWidget(label("转写素材", "SectionTitle"))
        mth.addStretch(1)
        self.material_count = label("", "Faint")
        mth.addWidget(self.material_count)
        lb.addLayout(mth)
        self.material_rows: list[tuple[int, ToggleSwitch]] = []
        if not self.news_list:
            lb.addWidget(label("没有可用的素材，请关闭窗口后重新选择。", "Muted", wrap=True))
        for n in self.news_list:
            row = QFrame()
            row.setObjectName("SubtleCard")
            rl = QHBoxLayout(row)
            rl.setContentsMargins(9, 8, 9, 8)
            rl.setSpacing(9)
            sw = ToggleSwitch(True)
            sw.toggled.connect(self._update_counts)
            rl.addWidget(sw, 0, Qt.AlignTop)
            col = QVBoxLayout()
            col.setSpacing(3)
            t = label(truncate(n.get("title") or "", 47), wrap=True, size=12, weight=600)
            col.addWidget(t)
            tone = {"bilibili": "accent", "douyin": "violet", "weibo": "gold", "toutiao": "danger"}.get(n.get("platform"), "teal")
            mrow = QHBoxLayout()
            mrow.setSpacing(5)
            mrow.addWidget(tag(n.get("platform_label") or "资讯", tone))
            mrow.addWidget(label(relative_time(n.get("published_at")), "Faint", size=11))
            mrow.addStretch(1)
            col.addLayout(mrow)
            rl.addLayout(col, 1)
            lb.addWidget(row)
            self.material_rows.append((int(n["id"]), sw))
        lb.addSpacing(4)

        # parameters
        lb.addWidget(label("本次生成参数", "SectionTitle"))
        pc = QFrame()
        pc.setObjectName("SubtleCard")
        pl = QVBoxLayout(pc)
        pl.setContentsMargins(12, 10, 12, 10)
        pl.setSpacing(8)
        pm = QHBoxLayout()
        pm.addWidget(label("服务商 / 模型", "Muted"))
        pm.addStretch(1)
        pm.addWidget(tag(f"{self.cfg['label']} · {self.cfg['model'] or '未设置'}", "accent"))
        pl.addLayout(pm)
        tr = QHBoxLayout()
        tr.addWidget(label("创作温度", "Muted"))
        tr.addStretch(1)
        self.temp_spin = QDoubleSpinBox()
        self.temp_spin.setRange(0.0, 1.5)
        self.temp_spin.setSingleStep(0.05)
        self.temp_spin.setDecimals(2)
        self.temp_spin.setValue(float(self.cfg.get("temperature") or 0.7))
        self.temp_spin.setFixedWidth(92)
        self.temp_spin.setToolTip("越低越贴近素材原文，越高表达越灵活")
        tr.addWidget(self.temp_spin)
        pl.addLayout(tr)
        wr = QHBoxLayout()
        wr.addWidget(label("目标篇幅", "Muted"))
        wr.addStretch(1)
        self.words_spin = QSpinBox()
        self.words_spin.setRange(300, 3500)
        self.words_spin.setSingleStep(50)
        self.words_spin.setValue(int(self.cfg.get("max_words") or 900))
        self.words_spin.setSuffix(" 字")
        self.words_spin.setFixedWidth(100)
        wr.addWidget(self.words_spin)
        pl.addLayout(wr)
        lb.addWidget(pc)
        self.prompt_toggle = QPushButton("自定义本次写作提示词")
        self.prompt_toggle.setObjectName("LinkButton")
        self.prompt_toggle.setCursor(Qt.PointingHandCursor)
        self.prompt_toggle.clicked.connect(self._toggle_prompt)
        lb.addWidget(self.prompt_toggle)
        self.prompt_edit = QPlainTextEdit()
        self.prompt_edit.setPlaceholderText("留空则使用设置中的默认提示词")
        self.prompt_edit.setFixedHeight(126)
        self.prompt_edit.setVisible(False)
        lb.addWidget(self.prompt_edit)
        lb.addStretch(1)
        lscroll.setWidget(lbody)
        ll.addWidget(lscroll)
        content.addWidget(left)

        # ---------------- right: result
        right = QFrame()
        right.setObjectName("Card")
        rl = QVBoxLayout(right)
        rl.setContentsMargins(18, 15, 18, 15)
        rl.setSpacing(10)
        rh = QHBoxLayout()
        rh.addWidget(label("实时生成", "SectionTitle"))
        rh.addStretch(1)
        self.status_label = label("准备就绪", "Muted")
        rh.addWidget(self.status_label)
        rl.addLayout(rh)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(5)
        self.progress.hide()
        rl.addWidget(self.progress)
        self.banner = Banner("", "danger")
        self.banner.hide()
        rl.addWidget(self.banner)

        self.stack = QStackedLayout()
        self.idle = self._build_idle()
        self.result_view = self._build_result_view()
        self.stack.addWidget(self.idle)
        self.stack.addWidget(self.result_view)
        rl.addLayout(self.stack, 1)

        self.actions = QHBoxLayout()
        self.actions.setSpacing(8)
        self.generate_btn = QPushButton("  开始生成")
        self.generate_btn.setObjectName("PrimaryButton")
        self.generate_btn.setIcon(icons.icon("sparkles", self.c["onAccent"], 17))
        self.generate_btn.setCursor(Qt.PointingHandCursor)
        self.generate_btn.setMinimumHeight(40)
        self.generate_btn.clicked.connect(self._start_generate)
        self.generate_btn.setEnabled(self.cfg_ready and bool(self.news_list))
        self.actions.addStretch(1)
        self.actions.addWidget(self.generate_btn)
        rl.addLayout(self.actions)
        content.addWidget(right, 1)
        root.addLayout(content, 1)
        self._update_counts()

    # ---------------------------------------------------------------- builders
    def _build_idle(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(10, 20, 10, 20)
        lay.setSpacing(12)
        lay.addStretch(1)
        chip = IconChip("sparkles", "accent", 64)
        lay.addWidget(chip, 0, Qt.AlignHCenter)
        t = label("把热点，写成一篇好稿", "", size=20, weight=800)
        t.setAlignment(Qt.AlignCenter)
        lay.addWidget(t)
        d = label("左侧选择报道对象与素材，点击「开始生成」。\nAI 只会收到本次勾选的素材标题、摘要与来源链接。\n生成结果自动保存在本机历史稿件中。", "Muted", wrap=True)
        d.setAlignment(Qt.AlignCenter)
        lay.addWidget(d)
        box = QFrame()
        box.setObjectName("SubtleCard")
        bl = QVBoxLayout(box)
        bl.setContentsMargins(15, 12, 15, 12)
        bl.setSpacing(6)
        bl.addWidget(label("写作原则", "SectionTitle"))
        for txt in ("以素材中的可核实事实为依据，不虚构引语、数据或行程", "传闻与已确认事实分开表述，不把推测写成定论", "输出标题 + Markdown 正文，可直接复制到公众号或资讯后台"):
            row = QHBoxLayout()
            ic = QLabel()
            ic.setPixmap(icons.pixmap("check", self.c["success"], 14))
            row.addWidget(ic, 0, Qt.AlignTop)
            lb = label(txt, "Muted", wrap=True, size=12)
            row.addWidget(lb, 1)
            bl.addLayout(row)
        lay.addWidget(box)
        lay.addStretch(1)
        return w

    def _build_result_view(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self.result_meta = label("", "Muted", wrap=True)
        lay.addWidget(self.result_meta)
        self.title_scroll = QScrollArea()
        self.title_scroll.setWidgetResizable(True)
        self.title_scroll.setFrameShape(QFrame.NoFrame)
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
        opt = QTextOption()
        opt.setWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        self.preview_body.document().setDefaultTextOption(opt)
        hl.addWidget(self.preview_body, 1)
        self.title_scroll.setWidget(host)
        lay.addWidget(self.title_scroll, 1)
        return w

    # ------------------------------------------------------------------ events
    def _toggle_prompt(self):
        vis = not self.prompt_edit.isVisible()
        self.prompt_edit.setVisible(vis)
        if vis and not self.prompt_edit.toPlainText().strip():
            self.prompt_edit.setPlainText(self.settings.get("prompt") or "")
        self.prompt_toggle.setText("收起写作提示词" if vis else "自定义本次写作提示词")

    def _update_counts(self, *_):
        selected_members = [mid for mid, b in self.member_buttons.items() if b.isChecked()]
        self.member_count.setText(f"已选 {len(selected_members)} 人")
        selected_materials = [nid for nid, sw in self.material_rows if sw.isChecked()]
        self.material_count.setText(f"{len(selected_materials)} / {len(self.material_rows)} 条")
        if not self.running:
            self.generate_btn.setEnabled(self.cfg_ready and bool(selected_materials))

    def _selected_member_ids(self) -> list[int]:
        return [mid for mid, b in self.member_buttons.items() if b.isChecked()]

    def _selected_material_ids(self) -> list[int]:
        return [nid for nid, sw in self.material_rows if sw.isChecked()]

    def _start_generate(self):
        if self.running:
            return
        mids = self._selected_member_ids()
        nids = self._selected_material_ids()
        if not nids:
            self.banner.set_message("请至少保留一条转写素材。", "warn")
            return
        if not self.cfg_ready:
            self.banner.set_message("尚未完成 AI 配置，请先前往设置保存 API Key、Base URL 与模型。", "warn")
            return
        if self.worker is not None and self.worker.isRunning():
            return
        # latest provider config from DB in case it changed
        self.cfg = resolve_provider_config(self.provider, self.db.get_ai_config(self.provider))
        self.key_plain = decrypt_secret(self.cfg.get("key_enc"))
        if not self.key_plain:
            self.cfg_ready = False
            self.banner.set_message("未能读取本机保存的 API Key（可能已失效）。请重新前往设置填写并保存。", "warn")
            self.generate_btn.setEnabled(False)
            return
        selected_news = [n for n in self.news_list if int(n["id"]) in nids]
        self.member_map_selected = {int(n["id"]): [m for m in self.member_map_all.get(int(n["id"]), []) if int(m["member_id"]) in mids] for n in selected_news}
        members = self.db.get_members_by_ids(mids)
        member_names = [m["name"] for m in members]
        template = self.prompt_edit.toPlainText().strip() or self.settings.get("prompt") or ""
        local_cfg = dict(self.cfg)
        local_cfg["temperature"] = float(self.temp_spin.value())
        local_cfg["max_words"] = int(self.words_spin.value())
        self.running = True
        self.result = None
        self.banner.hide()
        self.banner.set_message("", "danger")
        self.stack.setCurrentWidget(self.idle)
        self.progress.show()
        self.status_label.setText("AI 正在阅读素材并撰写…")
        self.status_label.setObjectName("SuccessText")
        self.generate_btn.setEnabled(False)
        self.generate_btn.setText("  正在生成…")
        self._set_controls_enabled(False)
        self.worker = AIGenerateWorker(self.db, self.provider, self.cfg.get("model") or "", local_cfg, self.key_plain, template, member_names, selected_news, self.member_map_selected, mids, self)
        self.worker.done.connect(self._on_done)
        self.worker.finished.connect(self._on_worker_finished)
        self.worker.start()

    def _set_controls_enabled(self, enabled: bool):
        self.temp_spin.setEnabled(enabled)
        self.words_spin.setEnabled(enabled)
        self.prompt_toggle.setEnabled(enabled)
        self.prompt_edit.setEnabled(enabled)
        for b in self.member_buttons.values():
            b.setEnabled(enabled)
        for _, sw in self.material_rows:
            sw.setEnabled(enabled)

    def _on_done(self, result: dict):
        self.running = False
        self.progress.hide()
        self._set_controls_enabled(True)
        self.generate_btn.setText("  重新生成")
        self.generate_btn.setEnabled(bool(self._selected_material_ids()) and self.cfg_ready)
        if not result.get("ok"):
            self.result = None
            self.status_label.setText("生成失败")
            self.status_label.setObjectName("DangerText")
            self.status_label.style().unpolish(self.status_label)
            self.status_label.style().polish(self.status_label)
            self.banner.set_message(result.get("message") or "生成失败，请稍后重试。", "danger")
            if result.get("detail"):
                self.banner.setToolTip("服务端详情：" + str(result.get("detail")))
            self.stack.setCurrentWidget(self.idle)
            self.banner.show()
            if result.get("kind") in ("auth", "config", "endpoint", "model"):
                if not hasattr(self, "go_settings"):
                    self.go_settings = QPushButton("前往 AI 配置")
                    self.go_settings.setObjectName("SecondaryButton")
                    self.go_settings.setCursor(Qt.PointingHandCursor)
                    self.go_settings.clicked.connect(self._go_settings)
                    self.actions.insertWidget(0, self.go_settings)
                self.go_settings.show()
            elif hasattr(self, "go_settings"):
                self.go_settings.hide()
            return
        self.result = result
        if hasattr(self, "go_settings"):
            self.go_settings.hide()
        self.status_label.setText("生成完成")
        self.status_label.setObjectName("SuccessText")
        self.status_label.style().unpolish(self.status_label)
        self.status_label.style().polish(self.status_label)
        body = result.get("body") or ""
        wc = word_count(body)
        self.result_meta.setText(f"{result.get('provider')} / {result.get('model')}  ·  耗时 {result.get('elapsed', 0)} 秒  ·  约 {wc} 字  ·  {fmt_datetime(result.get('created_at'))}")
        self.preview_title.setText(result.get("title") or "")
        self.preview_body.setMarkdown(body)
        self.stack.setCurrentWidget(self.result_view)
        self.title_scroll.verticalScrollBar().setValue(0)
        self._rebuild_result_actions()

    def _on_worker_finished(self):
        self._update_counts()

    def _clear_result_actions(self):
        while self.actions.count():
            item = self.actions.takeAt(0)
            w = item.widget()
            if w is not None:
                if w is self.generate_btn:
                    self.actions.addWidget(self.generate_btn)
                else:
                    w.deleteLater()

    def _rebuild_result_actions(self):
        # remove only secondary action buttons, keep generate button at the end
        for b in self.findChildren(QPushButton):
            if b.objectName() == "ResultAction":
                b.deleteLater()
        self._add_result_action("复制纯文本", "copy", self._copy_plain, primary=True)
        self._add_result_action("复制 Markdown", "copy", self._copy_markdown)
        self._add_result_action("导出 .md", "download", self._save_markdown)
        self._add_result_action("历史", "clock", lambda: AIHistoryDialog(self.db, self).exec())

    def _add_result_action(self, text: str, icon_name: str, slot, primary: bool = False):
        b = QPushButton("  " + text)
        b.setObjectName("ResultAction")
        b.setProperty("primaryStyle", primary)
        b.setIcon(icons.icon(icon_name, self.c["onAccent"] if primary else self.c["text"], 16))
        b.setIconSize(QSize(16, 16))
        b.setCursor(Qt.PointingHandCursor)
        if primary:
            b.setStyleSheet(f"QPushButton{{background:{self.c['accent']};color:{self.c['onAccent']};border-radius:10px;padding:8px 14px;font-weight:{scaled_weight(700)};}} QPushButton:hover{{background:{self.c['accentHover']};}}")
        else:
            b.setStyleSheet(f"QPushButton{{background:{self.c['card']};color:{self.c['text']};border:1px solid {self.c['borderStrong']};border-radius:10px;padding:7px 12px;font-weight:{scaled_weight(600)};}} QPushButton:hover{{border-color:{self.c['accent']};color:{self.c['accentText']};}}")
        b.clicked.connect(slot)
        idx = self.actions.indexOf(self.generate_btn)
        self.actions.insertWidget(max(0, idx), b)

    def _go_settings(self):
        self.settingsRequested.emit()
        self.accept()

    def _copy_plain(self):
        if self.result:
            QApplication.clipboard().setText(f"{self.result['title']}\n\n{markdown_to_plain(self.result['body'])}")
            self.status_label.setText("已复制纯文本")
            self.status_label.setObjectName("SuccessText")
            self.status_label.style().unpolish(self.status_label)
            self.status_label.style().polish(self.status_label)

    def _copy_markdown(self):
        if self.result:
            QApplication.clipboard().setText(f"# {self.result['title']}\n\n{self.result['body']}")
            self.status_label.setText("已复制 Markdown")
            self.status_label.setObjectName("SuccessText")
            self.status_label.style().unpolish(self.status_label)
            self.status_label.style().polish(self.status_label)

    def _save_markdown(self):
        if not self.result:
            return
        default_dir = Path(self.settings.get("download_dir") or str(Path.home() / "Downloads")).expanduser()
        default_dir.mkdir(parents=True, exist_ok=True)
        from datetime import datetime
        stamp = datetime.fromtimestamp(int(self.result.get('created_at') or 0)).strftime("%Y%m%d_%H%M") if self.result.get('created_at') else "draft"
        default_path = default_dir / f"{safe_filename(self.result['title'], 48)}_{stamp}.md"
        path, _ = QFileDialog.getSaveFileName(self, "导出新闻稿为 Markdown", str(default_path), "Markdown 文件 (*.md);;文本文件 (*.txt)")
        if not path:
            return
        try:
            Path(path).write_text(f"# {self.result['title']}\n\n{self.result['body']}\n", encoding="utf-8")
            self.banner.set_message(f"已保存到：{path}", "success")
            self.banner.show()
        except OSError as e:
            self.banner.set_message(f"保存失败：{e}", "danger")
            self.banner.show()

    def reject(self):
        if self.running:
            if hasattr(self, "banner"):
                self.banner.set_message("正在生成中，请等待本次生成完成后再关闭窗口。", "warn")
                self.banner.show()
            return
        super().reject()

    def closeEvent(self, event):
        if self.running:
            event.ignore()
            return
        super().closeEvent(event)
