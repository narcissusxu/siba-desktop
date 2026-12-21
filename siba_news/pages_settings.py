"""Settings: appearance, collection, content rules, AI, downloads and about."""
from __future__ import annotations

import hashlib
import os
import platform
import sys
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFrame,
    QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton,
    QScrollArea, QSizePolicy, QSpinBox, QStackedWidget, QVBoxLayout, QWidget,
)

from . import icons
from .ai_service import resolve_provider_config
from .config import (
    APP_VERSION, DEFAULT_PROMPT, FONT_SCALES, FONT_SCALE_LABEL, PROVIDER_PRESETS,
    RANGE_LABEL, SORT_LABEL, data_dir, log_path, platform_label,
)
from .filter_engine import FilterEngine
from .dialog_chrome import FramelessDialog
from .formatting import fmt_datetime, now_ts, relative_time, safe_filename, truncate
from .image_cache import store
from .pages_core import TONE_BY_PLATFORM, page_header, theme_colors
from .security import decrypt_secret, encrypt_secret, is_encrypted
from .tasks import AITestWorker
from .theme import FONT_WEIGHT_BASE, FONT_WEIGHT_LABEL, resolve_font_weight, scaled_weight
from .widgets import Banner, ChipButton, SegmentedControl, ToggleSwitch, clear_layout, hline, icon_button, label, set_tag, tag


FONT_CHOICES = ["Microsoft YaHei UI", "Microsoft YaHei", "Noto Sans SC", "DengXian", "SimHei", "SimSun", "KaiTi", "Segoe UI"]
AI_PROVIDERS = [("deepseek", "DeepSeek"), ("zhipu", "智谱 GLM"), ("custom", "自定义 · OpenAI 兼容")]


def _edit(text: str = "", placeholder: str = "") -> QLineEdit:
    e = QLineEdit(text or "")
    e.setPlaceholderText(placeholder)
    e.setMinimumHeight(38)
    return e


def _action_btn(text: str, icon_name: str, primary: bool = False, c: dict | None = None) -> QPushButton:
    c = c or theme_colors()
    b = QPushButton("  " + text)
    b.setObjectName("PrimaryButton" if primary else "SecondaryButton")
    b.setIcon(icons.icon(icon_name, c["onAccent"] if primary else c["text2"], 16))
    b.setIconSize(QSize(16, 16))
    b.setCursor(Qt.PointingHandCursor)
    b.setMinimumHeight(36)
    return b


def _heading(title: str, subtitle: str = "") -> QWidget:
    w = QWidget()
    h = QVBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 2)
    h.setSpacing(4)
    h.addWidget(label(title, "", size=21, weight=800))
    if subtitle:
        h.addWidget(label(subtitle, "Muted", wrap=True))
    return w


def _card(parent_layout: QVBoxLayout, title: str = "", desc: str = "") -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    frame.setObjectName("Card")
    lay = QVBoxLayout(frame)
    lay.setContentsMargins(18, 15, 18, 16)
    lay.setSpacing(10)
    if title:
        lay.addWidget(label(title, "SectionTitle"))
    if desc:
        lay.addWidget(label(desc, "Muted", wrap=True))
    parent_layout.addWidget(frame)
    return frame, lay


def _pref_cell(title: str, desc: str, control: QWidget, wrap: bool = True) -> QWidget:
    row = QWidget()
    h = QHBoxLayout(row)
    h.setContentsMargins(0, 2, 0, 2)
    h.setSpacing(14)
    col = QVBoxLayout()
    col.setSpacing(2)
    col.addWidget(label(title, "", size=14, weight=600))
    if desc:
        d = label(desc, "Muted", wrap=wrap, size=12)
        col.addWidget(d)
    h.addLayout(col, 1)
    h.addWidget(control, 0, Qt.AlignVCenter)
    return row


def _row(layout: QVBoxLayout | QHBoxLayout, title: str, desc: str, control: QWidget, wrap: bool = True):
    layout.addWidget(_pref_cell(title, desc, control, wrap))


def _combo(items: list[tuple[str, str]], current: str = "") -> QComboBox:
    cb = QComboBox()
    for value, text in items:
        cb.addItem(text, value)
    idx = cb.findData(current)
    if idx >= 0:
        cb.setCurrentIndex(idx)
    cb.setMinimumHeight(36)
    return cb


def _scroll_panel(inner: QWidget) -> QScrollArea:
    sc = QScrollArea()
    sc.setWidgetResizable(True)
    sc.setFrameShape(QFrame.NoFrame)
    sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    sc.setWidget(inner)
    return sc


class RuleEditDialog(FramelessDialog):
    def __init__(self, db, rule: dict | None = None, parent=None):
        super().__init__(parent)
        self.db = db
        self.rule = rule or {}
        self.c = theme_colors()
        self.setWindowTitle("编辑过滤规则" if rule else "新增过滤规则")
        self.setModal(True)
        self.resize(660, 540)
        root = QVBoxLayout(self.surface)
        root.setContentsMargins(24, 20, 24, 18)
        root.setSpacing(10)
        head = QHBoxLayout()
        titles = QVBoxLayout()
        titles.setSpacing(3)
        titles.addWidget(label("编辑过滤规则" if rule else "新增过滤规则", "", size=20, weight=800))
        titles.addWidget(label("规则只作用于本机的资讯采集与转写，不修改任何平台上的原始内容。", "Muted", wrap=True, size=12))
        head.addLayout(titles, 1)
        close = icon_button("x", "关闭", self.c["muted"], 34, 18)
        close.clicked.connect(self.reject)
        head.addWidget(close, 0, Qt.AlignTop)
        root.addLayout(head)
        root.addWidget(label("规则名称", "", weight=600))
        self.name_edit = _edit(self.rule.get("name") or "", "例如：不采集未证实的传闻")
        root.addWidget(self.name_edit)
        root.addWidget(label("规则类型", "", weight=600))
        self.type_combo = _combo([("keyword", "关键词 · 包含即命中（不区分大小写）"), ("regex", "正则表达式 · 适合复杂模式")], self.rule.get("rule_type") or "keyword")
        self.type_combo.setMinimumHeight(38)
        root.addWidget(self.type_combo)
        root.addWidget(label("匹配内容", "", weight=600))
        self.pattern_edit = QPlainTextEdit()
        self.pattern_edit.setPlaceholderText("输入关键词，或 Python 风格正则表达式；标题、摘要或作者中出现即会被过滤。")
        self.pattern_edit.setFixedHeight(112)
        self.pattern_edit.setPlainText(self.rule.get("pattern") or "")
        root.addWidget(self.pattern_edit)
        root.addWidget(label("备注（可选）", "", weight=600))
        self.note_edit = _edit(self.rule.get("note") or "", "为什么添加这条规则，方便日后维护")
        root.addWidget(self.note_edit)
        erow = QHBoxLayout()
        erow.addWidget(label("启用这条规则", "", weight=600))
        erow.addStretch(1)
        self.enabled_switch = ToggleSwitch(bool(self.rule.get("enabled", 1)) if rule else True)
        erow.addWidget(self.enabled_switch)
        root.addLayout(erow)
        self.banner = Banner("", "danger")
        self.banner.hide()
        root.addWidget(self.banner)
        root.addStretch(1)
        btns = QHBoxLayout()
        btns.addStretch(1)
        cancel = _action_btn("取消", "x", False, self.c)
        cancel.clicked.connect(self.reject)
        btns.addWidget(cancel)
        save = _action_btn("保存规则", "check", True, self.c)
        save.clicked.connect(self._save)
        btns.addWidget(save)
        root.addLayout(btns)

    def _save(self):
        name = self.name_edit.text().strip()
        typ = self.type_combo.currentData() or "keyword"
        pattern = self.pattern_edit.toPlainText().strip()
        if not name:
            self.banner.set_message("请填写规则名称。", "danger")
            self.banner.show()
            return
        err = FilterEngine.validate_pattern(typ, pattern)
        if err:
            self.banner.set_message(err, "danger")
            self.banner.show()
            return
        self.db.save_rule({"name": name[:80], "rule_type": typ, "pattern": pattern, "enabled": self.enabled_switch.isChecked(), "note": self.note_edit.text().strip()[:240]}, self.rule.get("id") if self.rule else None)
        self.accept()


class SettingsPage(QWidget):
    appearanceChanged = Signal()
    dataChanged = Signal()

    SECTION_ALIASES = {
        "appearance": "appearance", "外观": "appearance", "theme": "appearance",
        "collect": "collect", "collection": "collect", "采集": "collect",
        "content": "content", "rules": "content", "内容": "content",
        "ai": "ai", "AI": "ai", "prompt": "ai", "ai_config": "ai",
        "download": "download", "storage": "download", "下载": "download",
        "about": "about", "关于": "about",
    }

    def __init__(self, shell, parent=None):
        super().__init__(parent)
        self.shell = shell
        self.db = shell.db
        self.c = theme_colors()
        self.settings = self.db.get_all_settings()
        self._theme = self.settings.get("theme") if self.settings.get("theme") in ("light", "dark", "system") else "light"
        raw_size = str(self.settings.get("font_size") or "standard")
        self._font_size = raw_size if raw_size in FONT_SCALES else next((k for k, v in FONT_SCALES.items() if str(v) == raw_size), "standard")
        self._font_weight = resolve_font_weight(self.settings)
        self._ai_provider = "deepseek"
        self._ai_worker: AITestWorker | None = None
        self._ai_testing = False
        self._ai_key_enc = ""
        self._nav_buttons: dict[str, QPushButton] = {}
        self._panels: dict[str, QWidget] = {}
        self.section = "appearance"
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 18)
        root.setSpacing(12)
        root.addWidget(page_header("设置", "外观、采集、过滤、AI 与下载偏好均保存在本机，随时可以调整。"))
        body = QHBoxLayout()
        body.setSpacing(14)
        nav_frame = QFrame()
        nav_frame.setObjectName("Card")
        nav_frame.setFixedWidth(202)
        nv = QVBoxLayout(nav_frame)
        nv.setContentsMargins(9, 12, 9, 12)
        nv.setSpacing(4)
        nav_items = [
            ("appearance", "外观与主题", "sun"), ("collect", "数据采集", "refresh"),
            ("content", "内容与过滤", "shield"), ("ai", "AI 配置", "sparkles"),
            ("download", "下载与缓存", "download"), ("about", "关于应用", "info"),
        ]
        for key, text, icon_name in nav_items:
            b = QPushButton("  " + text)
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setMinimumHeight(42)
            b.setIconSize(QSize(17, 17))
            b.clicked.connect(lambda checked=False, k=key: self.open_section(k))
            nv.addWidget(b)
            self._nav_buttons[key] = b
        nv.addStretch(1)
        info = label(f"SibaNewsDesk\n版本 {APP_VERSION}\n本地优先 · 数据仅存本机", "Faint", wrap=True, size=11)
        info.setContentsMargins(8, 6, 8, 4)
        nv.addWidget(info)
        body.addWidget(nav_frame)
        self.stack = QStackedWidget()
        self._build_panels()
        body.addWidget(self.stack, 1)
        root.addLayout(body, 1)
        self.open_section("appearance")

    def _build_panels(self):
        builders = {
            "appearance": self._build_appearance, "collect": self._build_collect,
            "content": self._build_content, "ai": self._build_ai,
            "download": self._build_download, "about": self._build_about,
        }
        for key, builder in builders.items():
            panel = builder()
            # Keep the scroll wrapper in the lookup table: setCurrentWidget must
            # receive the page that was actually added to the stack.
            scroll = _scroll_panel(panel)
            self._panels[key] = scroll
            self.stack.addWidget(scroll)

    # ------------------------------------------------------------------ navigation
    def open_section(self, section: str = "appearance"):
        key = self.SECTION_ALIASES.get(section, "appearance")
        self.section = key
        for k, b in self._nav_buttons.items():
            b.setChecked(k == key)
            col = self.c["accentText"] if k == key else self.c["text2"]
            bg = self.c["accentSoft"] if k == key else "transparent"
            border = self.c["accent"] if k == key else "transparent"
            b.setIcon(icons.icon(dict(appearance="sun", collect="refresh", content="shield", ai="sparkles", download="download", about="info")[k], col, 17))
            b.setStyleSheet(f"QPushButton{{text-align:left;padding:10px 12px;border-radius:10px;border:1px solid {border};background:{bg};color:{col};font-weight:700;}} QPushButton:hover{{background:{self.c['accentSoft2'] if k != key else self.c['accentSoft']};color:{self.c['text']};}}")
        self.stack.setCurrentWidget(self._panels[key])
        if key == "collect":
            self._render_collection_status()
        elif key == "content":
            self._render_rules()
            self._render_filtered()
            self._render_blocked()
        elif key == "download":
            self._update_cache_info()
        elif key == "ai":
            self._load_ai_fields(self._ai_provider)
        elif key == "appearance":
            self._refresh_theme_tiles()

    # ------------------------------------------------------------------ appearance
    def _build_appearance(self) -> QWidget:
        panel = QWidget()
        root = QVBoxLayout(panel)
        root.setContentsMargins(0, 0, 8, 8)
        root.setSpacing(12)
        root.addWidget(_heading("外观与主题", "选择一个看着舒服的界面；更改立即生效并自动保存。"))
        _, lay = _card(root, "主题", "白天适合明亮环境，黑夜降低屏幕亮度，跟随系统会随 Windows 应用颜色自动切换。")
        tiles = QHBoxLayout()
        tiles.setSpacing(10)
        self._theme_tiles: dict[str, QPushButton] = {}
        for key, title, desc in [
            ("light", "白天模式", "明亮清爽的浅色界面"),
            ("dark", "黑夜模式", "低亮度深色界面"),
            ("system", "跟随系统", "随 Windows 深浅色切换"),
        ]:
            b = QPushButton(f"{title}\n{desc}")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setMinimumHeight(88)
            b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            b.clicked.connect(lambda checked=False, k=key: self._pick_theme(k))
            tiles.addWidget(b, 1)
            self._theme_tiles[key] = b
        lay.addLayout(tiles)
        self._refresh_theme_tiles()

        _, lay = _card(root, "字体与字号")
        self.font_combo = QComboBox()
        self.font_combo.setEditable(False)
        self.font_combo.addItems(FONT_CHOICES)
        saved_family = self.settings.get("font_family") or FONT_CHOICES[0]
        if self.font_combo.findText(saved_family) < 0:
            self.font_combo.addItem(saved_family)
        self.font_combo.setCurrentText(saved_family)
        self.font_combo.setMinimumWidth(226)
        self.font_combo.setMinimumHeight(36)
        self.font_combo.currentTextChanged.connect(lambda _: self._save_appearance())
        self.size_seg = SegmentedControl([(k, FONT_SCALE_LABEL[k]) for k in ("small", "standard", "large", "xlarge")], self._font_size)
        self.size_seg.setMinimumWidth(300)
        self.size_seg.changed.connect(self._pick_font_size)
        # Pair related preferences on one line to keep the appearance panel
        # compact even with the extra weight and particle controls.
        font_row = QWidget()
        fr = QHBoxLayout(font_row)
        fr.setContentsMargins(0, 0, 0, 0)
        fr.setSpacing(22)
        fr.addWidget(_pref_cell("界面字体", "优先使用本机已安装的中文字体，未安装时自动回退。", self.font_combo), 1)
        fr.addWidget(_pref_cell("字号", "同时调整正文、标题与统计数字的大小。", self.size_seg), 1)
        lay.addWidget(font_row)
        self.weight_seg = SegmentedControl(
            [(k, FONT_WEIGHT_LABEL[k]) for k in ("light", "standard", "semibold", "bold")],
            self._font_weight,
        )
        self.weight_seg.setMinimumWidth(300)
        self.weight_seg.setToolTip("整体调整字体粗细；标题与正文之间的层级关系会保持不变")
        self.weight_seg.changed.connect(self._pick_font_weight)
        _row(lay, "字体字重", "整体调整笔画粗细：纤细更轻盈，半粗与粗体更醒目，标题层级自动保留。", self.weight_seg)

        toggles = QWidget()
        th = QHBoxLayout(toggles)
        th.setContentsMargins(0, 0, 0, 0)
        th.setSpacing(22)
        self.motion_switch = ToggleSwitch(bool(int(self.settings.get("motion", "1") or 1)))
        self.motion_switch.setToolTip("关闭后，按钮高亮、页面切换与加载光效将不再播放动画")
        self.motion_switch.toggled.connect(lambda _: self._save_appearance())
        th.addWidget(_pref_cell("界面动效", "开启页面过渡、加载动画与按钮高亮等轻量效果。", self.motion_switch), 1)
        raw_particles = str(self.settings.get("particles", "1")).strip().lower()
        self.particles_switch = ToggleSwitch(raw_particles not in ("0", "false", "off", "no"))
        self.particles_switch.setToolTip("关闭后立即隐藏内容底层的柔光粒子，并停止粒子动画")
        self.particles_switch.toggled.connect(lambda _: self._save_appearance())
        th.addWidget(_pref_cell("背景粒子", "在内容底层漂浮的柔光粒子；关闭后立即隐藏并暂停动画。", self.particles_switch), 1)
        lay.addWidget(toggles)

        _, lay = _card(root, "实时预览")
        preview = QFrame()
        preview.setObjectName("SubtleCard")
        pl = QVBoxLayout(preview)
        pl.setContentsMargins(14, 12, 14, 12)
        pl.setSpacing(5)
        pl.addWidget(label("丝芭偶像热点播报", "", size=17, weight=800))
        pl.addWidget(label("一缕舞台灯光，一份值得核对的资讯。在下方预览字体、颜色与层级效果。", "Muted", wrap=True))
        tags = QHBoxLayout()
        tags.addWidget(tag("热点聚合", "accent"))
        tags.addWidget(tag("成员百科", "violet"))
        tags.addWidget(tag("AI 新闻稿", "gold"))
        tags.addStretch(1)
        pl.addLayout(tags)
        lay.addWidget(preview)
        foot = QHBoxLayout()
        foot.addWidget(label("外观偏好自动保存，无需手动点击应用。", "Faint"))
        foot.addStretch(1)
        apply_btn = _action_btn("应用并保存外观", "check", True, self.c)
        apply_btn.clicked.connect(lambda: (self._save_appearance(), self.shell.toast("外观设置已保存", "success")))
        foot.addWidget(apply_btn)
        lay.addLayout(foot)
        root.addStretch(1)
        return panel

    def _refresh_theme_tiles(self):
        if not hasattr(self, "_theme_tiles"):
            return
        icon_map = {"light": "sun", "dark": "moon", "system": "settings"}
        for key, b in self._theme_tiles.items():
            active = key == self._theme
            b.setChecked(active)
            col = self.c["accentText"] if active else self.c["text"]
            b.setIcon(icons.icon(icon_map[key], col if active else self.c["text2"], 22))
            b.setIconSize(QSize(22, 22))
            b.setStyleSheet(
                f"QPushButton{{text-align:left;padding:14px 14px;border-radius:12px;background:{self.c['accentSoft'] if active else self.c['cardAlt']};color:{col};border:2px solid {self.c['accent'] if active else self.c['border']};font-weight:700;line-height:1.4;}} QPushButton:hover{{border-color:{self.c['accent']};}}"
            )

    def _pick_theme(self, key: str):
        self._theme = key
        self._refresh_theme_tiles()
        self._save_appearance()

    def _pick_font_size(self, key: str):
        self._font_size = key
        self._save_appearance()

    def _pick_font_weight(self, key: str):
        if key in FONT_WEIGHT_BASE:
            self._font_weight = key
            self._save_appearance()

    def _save_appearance(self):
        if not hasattr(self, "font_combo") or not hasattr(self, "motion_switch") or not hasattr(self, "particles_switch"):
            return
        values = {
            "theme": self._theme,
            "font_family": self.font_combo.currentText().strip() or "Microsoft YaHei UI",
            "font_size": self._font_size,
            "font_weight": self._font_weight,
            "motion": "1" if self.motion_switch.isChecked() else "0",
            "particles": "1" if self.particles_switch.isChecked() else "0",
        }
        self.db.set_settings(values)
        self.settings.update(values)
        self.appearanceChanged.emit()

    # ------------------------------------------------------------------ collection
    def _build_collect(self) -> QWidget:
        panel = QWidget()
        root = QVBoxLayout(panel)
        root.setContentsMargins(0, 0, 8, 8)
        root.setSpacing(12)
        root.addWidget(_heading("数据采集", "当前来源：B站公开搜索、360资讯公开搜索、小红书公开索引与官网名册；不登录、不绕过访问限制。"))
        _, lay = _card(root, "自动采集")
        self.collect_auto = ToggleSwitch(self.settings.get("auto_collect", "1") == "1")
        _row(lay, "后台定时采集", "应用运行时按间隔自动同步；应用未打开时不会在后台驻留。", self.collect_auto)
        self.interval_combo = _combo([(str(v), f"每 {v} 小时") for v in (1, 3, 6, 12, 24)], self.settings.get("interval_hours", "12"))
        self.interval_combo.setFixedWidth(140)
        _row(lay, "采集间隔", "间隔越短越及时，也可能增加遇到平台限流的概率。", self.interval_combo)
        self.notify_switch = ToggleSwitch(self.settings.get("notify_on_finish", "1") == "1")
        _row(lay, "完成后提示", "手动或自动采集结束时，在应用内提示新增数量；不打扰系统通知中心。", self.notify_switch)
        _, lay = _card(root, "请求节奏")
        self.concurrency_spin = QSpinBox()
        self.concurrency_spin.setRange(1, 4)
        self.concurrency_spin.setValue(max(1, min(4, int(self.settings.get("concurrency", "3") or 3))))
        self.concurrency_spin.setSuffix(" 路")
        self.concurrency_spin.setFixedWidth(104)
        _row(lay, "并发路数", "同时请求的数据源数量。遇到较多限流时建议降到 1–2 路。", self.concurrency_spin)
        self.rate_spin = QSpinBox()
        self.rate_spin.setRange(6, 120)
        self.rate_spin.setValue(max(6, min(120, int(self.settings.get("rate_limit", "36") or 36))))
        self.rate_spin.setSuffix(" 次/分钟")
        self.rate_spin.setFixedWidth(124)
        _row(lay, "全局限速", "控制每分钟最多发出的采集请求数，给平台留出余量，避免激进抓取。", self.rate_spin)
        save = _action_btn("保存采集设置", "check", True, self.c)
        save.clicked.connect(self._save_collect)
        lay.addWidget(save, 0, Qt.AlignRight)

        _, lay = _card(root, "数据源状态")
        self.collect_banner = Banner("", "info")
        self.collect_banner.hide()
        lay.addWidget(self.collect_banner)
        self.source_host = QVBoxLayout()
        self.source_host.setSpacing(6)
        lay.addLayout(self.source_host)
        foot = QHBoxLayout()
        foot.addWidget(label("最近一次采集与同步结果", "Muted"))
        foot.addStretch(1)
        sync = _action_btn("立即同步最新热点", "refresh", True, self.c)
        sync.clicked.connect(lambda: self.shell.start_collect(manual=True))
        foot.addWidget(sync)
        lay.addLayout(foot)
        self.log_host = QVBoxLayout()
        self.log_host.setSpacing(6)
        lay.addLayout(self.log_host)
        root.addStretch(1)
        return panel

    def _save_collect(self):
        values = {
            "auto_collect": "1" if self.collect_auto.isChecked() else "0",
            "interval_hours": str(self.interval_combo.currentData() or "12"),
            "concurrency": str(self.concurrency_spin.value()),
            "rate_limit": str(self.rate_spin.value()),
            "notify_on_finish": "1" if self.notify_switch.isChecked() else "0",
        }
        self.db.set_settings(values)
        self.settings.update(values)
        self.shell.reschedule_collection()
        self.shell.toast("采集设置已保存", "success")

    def _render_collection_status(self):
        if not hasattr(self, "source_host"):
            return
        clear_layout(self.source_host)
        clear_layout(self.log_host)
        statuses = self.db.get_source_statuses()
        if not statuses:
            self.source_host.addWidget(label("还没有采集记录。点击「立即同步最新热点」查看各数据源状态；内置示例资讯已可直接浏览。", "Muted", wrap=True, size=12))
        else:
            state_map = {"ok": ("正常", "success"), "limited": ("限流 / 受限", "gold"), "error": ("异常", "danger"), "empty": ("暂无更新", "accent"), "blocked": ("需要验证", "gold")}
            for st in statuses:
                row = QHBoxLayout()
                row.setSpacing(8)
                row.addWidget(label(st.get("label") or st.get("source") or "数据源", "", size=13, weight=600))
                t, tone = state_map.get(st.get("state") or "", (st.get("state") or "待采集", "teal"))
                row.addWidget(tag(t, tone))
                row.addStretch(1)
                if st.get("message"):
                    msg = label(truncate(st.get("message") or "", 42), "Muted", size=12)
                    msg.setToolTip(st.get("message") or "")
                    row.addWidget(msg)
                row.addWidget(label(fmt_datetime(st.get("updated_at")) if st.get("updated_at") else "", "Faint", size=11))
                wrap = QWidget()
                wrap.setLayout(row)
                row.setContentsMargins(0, 2, 0, 2)
                self.source_host.addWidget(wrap)
        logs = self.db.recent_collections(limit=6)
        if not logs:
            self.log_host.addWidget(label("暂无采集历史。", "Faint", size=12))
        else:
            for item in logs:
                row = QHBoxLayout()
                row.setSpacing(8)
                status = str(item.get("status") or "")
                t, tone = {"ok": ("成功", "success"), "partial": ("部分成功", "gold"), "error": ("失败", "danger"), "limited": ("受限", "gold")}.get(status, (status or "完成", "teal"))
                row.addWidget(tag(t, tone))
                summary = f"抓取 {int(item.get('fetched') or 0)} 条  ·  新增 {int(item.get('new_count') or 0)} 条  ·  过滤 {int(item.get('filtered_count') or 0)} 条  ·  重复 {int(item.get('duplicate_count') or 0)} 条"
                row.addWidget(label(summary, "Muted", size=12))
                row.addStretch(1)
                row.addWidget(label(fmt_datetime(item.get("finished_at") or item.get("started_at")), "Faint", size=11))
                wrap = QWidget()
                wrap.setLayout(row)
                row.setContentsMargins(0, 2, 0, 2)
                wrap.setToolTip(item.get("message") or "")
                self.log_host.addWidget(wrap)

    def on_collection_finished(self, result: dict | None = None):
        if hasattr(self, "source_host") and self.section == "collect":
            self._render_collection_status()

    # ------------------------------------------------------------------ content and filters
    def _build_content(self) -> QWidget:
        panel = QWidget()
        root = QVBoxLayout(panel)
        root.setContentsMargins(0, 0, 8, 8)
        root.setSpacing(12)
        root.addWidget(_heading("内容与过滤", "默认浏览偏好、采集前的本地过滤规则，以及被过滤内容的恢复入口。"))
        _, lay = _card(root, "默认浏览偏好")
        self.sort_seg = SegmentedControl([("heat", SORT_LABEL["heat"]), ("time", SORT_LABEL["time"])], self.settings.get("default_sort", "heat"))
        self.sort_seg.setMinimumWidth(236)
        _row(lay, "热点默认排序", "进入热点聚合时采用的排序方式，也可在页面顶部临时切换。", self.sort_seg)
        self.range_seg = SegmentedControl([(k, RANGE_LABEL[k]) for k in ("all", "7d", "3d", "today")], self.settings.get("default_range", "all"))
        self.range_seg.setMinimumWidth(320)
        _row(lay, "热点默认时间范围", "只看近期内容，或浏览全部已收录资讯。", self.range_seg)
        self.copy_seg = SegmentedControl([("plain", "纯文本"), ("markdown", "Markdown")], self.settings.get("default_copy", "plain"))
        self.copy_seg.setMinimumWidth(210)
        _row(lay, "AI 稿件首选复制格式", "决定 AI 新闻稿结果区的默认复制方式；两种格式始终都会提供。", self.copy_seg)
        prefs_save = _action_btn("保存浏览偏好", "check", True, self.c)
        prefs_save.clicked.connect(self._save_browse)
        lay.addWidget(prefs_save, 0, Qt.AlignRight)

        frame, lay = _card(root, "本地过滤规则")
        self.rules_summary = label("", "Muted", wrap=True)
        lay.addWidget(self.rules_summary)
        add = _action_btn("新增规则", "plus", False, self.c)
        add.clicked.connect(self._add_rule)
        lay.addWidget(add, 0, Qt.AlignLeft)
        self.rules_host = QVBoxLayout()
        self.rules_host.setSpacing(7)
        lay.addLayout(self.rules_host)

        frame, lay = _card(root, "被过滤内容")
        self.filtered_summary = label("", "Muted", wrap=True)
        lay.addWidget(self.filtered_summary)
        self.filtered_host = QVBoxLayout()
        self.filtered_host.setSpacing(7)
        lay.addLayout(self.filtered_host)

        frame, lay = _card(root, "屏蔽账号")
        lay.addWidget(label("标题、摘要或作者中包含以下账号名时，对应资讯会被过滤并记录到上方日志。", "Muted", wrap=True))
        add_row = QHBoxLayout()
        self.blocked_input = _edit("", "输入账号名或来源作者…")
        self.blocked_input.returnPressed.connect(self._add_blocked)
        add_row.addWidget(self.blocked_input, 1)
        add_btn = _action_btn("添加并启用", "plus", True, self.c)
        add_btn.clicked.connect(self._add_blocked)
        add_row.addWidget(add_btn)
        lay.addLayout(add_row)
        self.blocked_host = QVBoxLayout()
        self.blocked_host.setSpacing(5)
        lay.addLayout(self.blocked_host)
        root.addStretch(1)
        return panel

    def _save_browse(self):
        values = {"default_sort": self.sort_seg.value(), "default_range": self.range_seg.value(), "default_copy": self.copy_seg.value()}
        self.db.set_settings(values)
        self.settings.update(values)
        self.dataChanged.emit()
        self.shell.toast("浏览偏好已保存", "success")

    def _render_rules(self):
        if not hasattr(self, "rules_host"):
            return
        clear_layout(self.rules_host)
        rules = self.db.get_rules()
        enabled = sum(1 for r in rules if int(r.get("enabled") or 0))
        self.rules_summary.setText(f"共 {len(rules)} 条规则，其中 {enabled} 条已启用。采集新资讯时按顺序检查；修改与开关立即生效。")
        if not rules:
            self.rules_host.addWidget(label("还没有过滤规则，新采集的资讯不会被本地过滤。", "Faint"))
            return
        for r in rules:
            rid = int(r["id"])
            box = QFrame()
            box.setObjectName("SubtleCard")
            h = QHBoxLayout(box)
            h.setContentsMargins(10, 8, 8, 8)
            h.setSpacing(8)
            sw = ToggleSwitch(bool(r.get("enabled")))
            sw.setToolTip("启用 / 停用这条规则")
            sw.toggled.connect(lambda checked, i=rid, n=r.get("name"): self._toggle_rule(i, checked, n))
            h.addWidget(sw, 0, Qt.AlignTop)
            col = QVBoxLayout()
            col.setSpacing(3)
            top = QHBoxLayout()
            top.setSpacing(6)
            top.addWidget(label(r.get("name") or "未命名规则", "", size=13, weight=700))
            top.addWidget(tag("正则" if r.get("rule_type") == "regex" else "关键词", "violet" if r.get("rule_type") == "regex" else "accent"))
            if r.get("is_builtin"):
                top.addWidget(tag("内置", "teal"))
            top.addStretch(1)
            col.addLayout(top)
            pat = label(truncate(str(r.get("pattern") or ""), 68), "", wrap=False)
            pat.setToolTip(str(r.get("pattern") or ""))
            pat.setTextInteractionFlags(Qt.TextSelectableByMouse)
            col.addWidget(pat)
            note_parts = [str(r.get("note") or "")] if r.get("note") else []
            if r.get("hit_count") is not None:
                note_parts.append(f"命中 {int(r.get('hit_count') or 0)} 次")
            if note_parts:
                col.addWidget(label(" · ".join(note_parts), "Faint", wrap=True, size=11))
            h.addLayout(col, 1)
            edit_b = icon_button("edit", "编辑规则", self.c["muted"], 32, 16)
            edit_b.clicked.connect(lambda checked=False, rule=dict(r): self._edit_rule(rule))
            h.addWidget(edit_b, 0, Qt.AlignTop)
            del_b = icon_button("trash", "删除规则", self.c["danger"], 32, 16)
            del_b.clicked.connect(lambda checked=False, rule=dict(r): self._delete_rule(rule))
            h.addWidget(del_b, 0, Qt.AlignTop)
            self.rules_host.addWidget(box)

    def _toggle_rule(self, rid: int, checked: bool, name: str = ""):
        self.db.toggle_rule(rid, checked)
        self.shell.toast(("已启用：" if checked else "已停用：") + (name or "规则"), "info")

    def _add_rule(self):
        dialog = RuleEditDialog(self.db, None, self)
        if dialog.exec() == QDialog.Accepted:
            self._render_rules()
            self.shell.toast("过滤规则已添加", "success")

    def _edit_rule(self, rule: dict):
        dialog = RuleEditDialog(self.db, rule, self)
        if dialog.exec() == QDialog.Accepted:
            self._render_rules()
            self.shell.toast("过滤规则已更新", "success")

    def _delete_rule(self, rule: dict):
        reply = QMessageBox.question(
            self, "删除过滤规则", f"确定删除规则「{rule.get('name') or '未命名规则'}」吗？\n\n删除后不再按此规则过滤新采集的资讯，已有热点不会受到影响。",
            QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel,
        )
        if reply != QMessageBox.Yes:
            return
        self.db.delete_rule(int(rule["id"]))
        self._render_rules()
        self.shell.toast("过滤规则已删除", "info")

    def _render_filtered(self):
        if not hasattr(self, "filtered_host"):
            return
        clear_layout(self.filtered_host)
        logs = self.db.get_filtered_logs(True, limit=60)
        total = self.db.count_filtered()
        self.filtered_summary.setText(f"当前有 {total} 条内容被本地规则拦截。你可以查看原因，并把误拦截的内容恢复采用；已恢复的内容不会再次出现在这里。")
        if not logs:
            self.filtered_host.addWidget(label("没有被过滤的内容，规则运行良好。", "Faint"))
            return
        for log in logs:
            item = log.get("item") or {}
            box = QFrame()
            box.setObjectName("SubtleCard")
            h = QHBoxLayout(box)
            h.setContentsMargins(10, 8, 8, 8)
            h.setSpacing(8)
            col = QVBoxLayout()
            col.setSpacing(3)
            title = label(truncate(str(item.get("title") or "（无标题内容）"), 58), "", size=13, weight=600)
            title.setToolTip(str(item.get("title") or ""))
            col.addWidget(title)
            reason = label(str(log.get("reason") or ("命中规则：" + str(log.get("rule_name") or "本地规则"))), "", wrap=True, size=12, color=self.c["muted"])
            col.addWidget(reason)
            meta = HStackMeta(log, item)
            col.addWidget(meta)
            h.addLayout(col, 1)
            restore = QPushButton("恢复采用")
            restore.setObjectName("SecondaryButton")
            restore.setCursor(Qt.PointingHandCursor)
            restore.setToolTip("把这条内容重新加入热点聚合")
            restore.clicked.connect(lambda checked=False, lg=dict(log): self._restore_filtered(lg))
            h.addWidget(restore, 0, Qt.AlignVCenter)
            self.filtered_host.addWidget(box)

    def _restore_filtered(self, log: dict):
        item = log.get("item") or {}
        if not item.get("url") or not item.get("title"):
            self.shell.toast("这条记录缺少原文信息，无法恢复", "error")
            return
        relations = item.get("relations") or []
        photos = []
        if item.get("image_url"):
            photos.append({"url": item["image_url"], "title": item["title"], "source": item.get("author") or item.get("source_name") or "新闻配图", "source_url": item["url"], "published_at": item.get("published_at", 0)})
        try:
            item = dict(item)
            item.setdefault("url_hash", hashlib.sha1(str(item["url"]).encode("utf-8")).hexdigest())
            item.setdefault("title_hash", hashlib.sha1(str(item["title"]).encode("utf-8")).hexdigest())
            nid = self.db.insert_news(item, relations, photos)
            self.db.execute("UPDATE filtered_logs SET restored_at=? WHERE id=?", (now_ts(), int(log["id"])))
        except Exception as e:
            self.shell.toast(f"恢复失败：{e}", "error")
            return
        self._render_filtered()
        self.dataChanged.emit()
        if nid:
            self.shell.toast("已恢复采用，并加入热点聚合", "success")
        else:
            self.shell.toast("该资讯已存在于热点聚合，已从待处理列表移除", "info")

    def _render_blocked(self):
        if not hasattr(self, "blocked_host"):
            return
        clear_layout(self.blocked_host)
        rows = self.db.get_blocked_accounts()
        if not rows:
            self.blocked_host.addWidget(label("尚未屏蔽任何账号。", "Faint"))
            return
        for r in rows:
            wrap = QFrame()
            wrap.setObjectName("SubtleCard")
            h = QHBoxLayout(wrap)
            h.setContentsMargins(10, 5, 5, 5)
            h.setSpacing(6)
            h.addWidget(icons_pixmap_label("user", self.c["muted"]))
            h.addWidget(label(r.get("account") or "", "", size=13))
            h.addStretch(1)
            rm = icon_button("trash", "移除屏蔽", self.c["danger"], 30, 15)
            rm.clicked.connect(lambda checked=False, i=int(r["id"]), a=r.get("account") or "": self._remove_blocked(i, a))
            h.addWidget(rm)
            self.blocked_host.addWidget(wrap)

    def _add_blocked(self):
        account = self.blocked_input.text().strip()
        if not account:
            self.shell.toast("请输入要屏蔽的账号名", "info")
            return
        self.db.add_blocked_account(account[:100])
        self.blocked_input.clear()
        self._render_blocked()
        self.dataChanged.emit()
        self.shell.toast(f"已屏蔽账号：{account[:100]}", "success")

    def _remove_blocked(self, account_id: int, account: str):
        reply = QMessageBox.question(self, "移除屏蔽账号", f"确定不再屏蔽账号「{account}」吗？\n\n移除后，之后采集到该账号的公开资讯将不再被自动过滤。", QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel)
        if reply != QMessageBox.Yes:
            return
        self.db.remove_blocked_account(account_id)
        self._render_blocked()
        self.dataChanged.emit()
        self.shell.toast("已移除屏蔽账号", "info")

    # ------------------------------------------------------------------ AI
    def _build_ai(self) -> QWidget:
        panel = QWidget()
        root = QVBoxLayout(panel)
        root.setContentsMargins(0, 0, 8, 8)
        root.setSpacing(12)
        root.addWidget(_heading("AI 配置", "接入你自己的大模型服务生成新闻稿。API Key 仅保存在本机，由 Windows DPAPI 加密。"))
        _, lay = _card(root, "选择模型服务商", "切换服务商不会丢失各自已保存的配置；保存或通过连接测试后设为当前使用。")
        seg = QHBoxLayout()
        seg.setSpacing(8)
        self._ai_chips: dict[str, QPushButton] = {}
        for key, text in AI_PROVIDERS:
            b = ChipButton(text, key)
            b.setMinimumHeight(34)
            b.clicked.connect(lambda checked=False, k=key: self._select_ai_provider(k))
            seg.addWidget(b)
            self._ai_chips[key] = b
        seg.addStretch(1)
        lay.addLayout(seg)
        _, lay = _card(root, "连接参数")
        self.ai_provider_hint = label("", "Muted", wrap=True, size=12)
        lay.addWidget(self.ai_provider_hint)
        lay.addWidget(label("Base URL", "", size=13, weight=600))
        self.ai_base = _edit("", "例如 https://api.deepseek.com/v1")
        lay.addWidget(self.ai_base)
        lay.addWidget(label("模型名称", "", size=13, weight=600))
        self.ai_model = _edit("", "例如 deepseek-chat")
        lay.addWidget(self.ai_model)
        lay.addWidget(label("API Key", "", size=13, weight=600))
        self.ai_key = _edit("", "请输入服务商控制台创建的 API Key")
        self.ai_key.setEchoMode(QLineEdit.Password)
        self.ai_key.setClearButtonEnabled(False)
        self._ai_eye = self.ai_key.addAction(icons.icon("eye", self.c["muted"], 17), QLineEdit.TrailingPosition)
        self._ai_eye.triggered.connect(self._toggle_ai_key_visibility)
        lay.addWidget(self.ai_key)
        self.ai_key.setContextMenuPolicy(Qt.NoContextMenu)
        lay.addWidget(label("留空表示沿用本机已安全保存的 Key；输入新值将替换旧 Key。保存后不会回显明文。", "Faint", wrap=True, size=11))
        row = QHBoxLayout()
        tcol = QVBoxLayout()
        tcol.addWidget(label("生成温度", "", size=13, weight=600))
        tcol.addWidget(label("0–1.5，默认 0.7", "Faint", size=11))
        row.addLayout(tcol, 1)
        self.ai_temp = QDoubleSpinBox()
        self.ai_temp.setRange(0.0, 1.5)
        self.ai_temp.setSingleStep(0.05)
        self.ai_temp.setDecimals(2)
        self.ai_temp.setFixedWidth(108)
        row.addWidget(self.ai_temp)
        wcol = QVBoxLayout()
        wcol.addWidget(label("默认目标篇幅", "", size=13, weight=600))
        wcol.addWidget(label("300–3500 字", "Faint", size=11))
        row.addSpacing(16)
        row.addLayout(wcol, 1)
        self.ai_words = QSpinBox()
        self.ai_words.setRange(300, 3500)
        self.ai_words.setSingleStep(50)
        self.ai_words.setSuffix(" 字")
        self.ai_words.setFixedWidth(118)
        row.addWidget(self.ai_words)
        lay.addLayout(row)
        self.ai_status_tag = tag("未配置", "outline")
        ar = QHBoxLayout()
        ar.addWidget(label("当前状态", "Muted"))
        ar.addStretch(1)
        ar.addWidget(self.ai_status_tag)
        lay.addLayout(ar)
        self.ai_banner = Banner("", "info")
        self.ai_banner.hide()
        lay.addWidget(self.ai_banner)
        br = QHBoxLayout()
        self.ai_test_btn = _action_btn("测试连接", "wifi", False, self.c)
        self.ai_test_btn.clicked.connect(self._test_ai)
        self.ai_save_btn = _action_btn("保存配置", "check", True, self.c)
        self.ai_save_btn.clicked.connect(lambda: self._save_ai(tested=False, notify=True))
        br.addStretch(1)
        br.addWidget(self.ai_test_btn)
        br.addWidget(self.ai_save_btn)
        lay.addLayout(br)

        _, lay = _card(root, "写作提示词", "这段模板会交给模型作为写作指令。可用 {max_words}、{temperature} 等占位符，具体素材和已确认成员由应用附加。")
        self.prompt_edit = QPlainTextEdit()
        self.prompt_edit.setMinimumHeight(218)
        self.prompt_edit.setPlainText(self.settings.get("prompt") or DEFAULT_PROMPT)
        self.prompt_edit.textChanged.connect(self._update_prompt_count)
        lay.addWidget(self.prompt_edit)
        pc = QHBoxLayout()
        self.prompt_count = label("", "Faint")
        pc.addWidget(self.prompt_count)
        pc.addStretch(1)
        reset = _action_btn("恢复默认模板", "refresh", False, self.c)
        reset.clicked.connect(self._reset_prompt)
        save_prompt = _action_btn("保存提示词", "check", True, self.c)
        save_prompt.clicked.connect(self._save_prompt)
        pc.addWidget(reset)
        pc.addWidget(save_prompt)
        lay.addLayout(pc)
        self._update_prompt_count()
        root.addStretch(1)
        self._select_ai_provider(self.settings.get("active_provider") if self.settings.get("active_provider") in dict(AI_PROVIDERS) else "deepseek")
        return panel

    def _select_ai_provider(self, provider: str):
        if self._ai_testing:
            return
        if provider not in dict(AI_PROVIDERS):
            provider = "deepseek"
        self._ai_provider = provider
        for k, b in self._ai_chips.items():
            b.setChecked(k == provider)
        self._load_ai_fields(provider)
        hints = {
            "deepseek": "DeepSeek 开放平台：OpenAI 兼容接口，使用 deepseek-chat 等对话模型。",
            "zhipu": "智谱开放平台：OpenAI 兼容接口，使用 glm-4-flash 等对话模型；模型名以控制台为准。",
            "custom": "自定义：适用于任何 OpenAI Chat Completions 兼容端点，请向服务商确认 Base URL 与模型名称。",
        }
        self.ai_provider_hint.setText(hints.get(provider, ""))

    def _load_ai_fields(self, provider: str):
        if not hasattr(self, "ai_base"):
            return
        saved = self.db.get_ai_config(provider)
        cfg = resolve_provider_config(provider, saved)
        self.ai_base.setText(cfg.get("base_url") or "")
        self.ai_model.setText(cfg.get("model") or "")
        self.ai_key.clear()
        self.ai_key.setEchoMode(QLineEdit.Password)
        self.ai_temp.setValue(float(cfg.get("temperature") or 0.7))
        self.ai_words.setValue(int(cfg.get("max_words") or 900))
        self._ai_key_enc = str(cfg.get("key_enc") or "")
        self.ai_key.setPlaceholderText("已安全保存 · 留空表示保持不变" if self._ai_key_enc else "请输入服务商控制台创建的 API Key")
        self.ai_banner.hide()
        if saved:
            set_tag(self.ai_status_tag, "已测试" if cfg.get("tested") else "已保存 · 未测试", "success" if cfg.get("tested") else "gold")
        elif cfg.get("base_url") and cfg.get("model"):
            set_tag(self.ai_status_tag, "未配置", "outline")
        else:
            set_tag(self.ai_status_tag, "未配置", "outline")

    def _toggle_ai_key_visibility(self):
        vis = self.ai_key.echoMode() == QLineEdit.Normal
        self.ai_key.setEchoMode(QLineEdit.Password if vis else QLineEdit.Normal)
        self._ai_eye.setIcon(icons.icon("eye" if vis else "eye-off", self.c["muted"], 17))

    def _validate_ai_fields(self) -> tuple[str, str, str] | None:
        base = self.ai_base.text().strip().rstrip("/")
        model = self.ai_model.text().strip()
        key_input = self.ai_key.text().strip()
        # _load_ai_fields keeps _ai_key_enc in sync with the currently selected provider.
        if key_input:
            # A new plaintext key typed by the user.
            key = key_input
        else:
            # Leaving the box blank keeps the saved key. Decrypt it here so the
            # worker receives the real Bearer token and saving re-encrypts plaintext
            # (never encrypts the stored ciphertext a second time).
            key = decrypt_secret(self._ai_key_enc) if self._ai_key_enc else ""
            if self._ai_key_enc and not key:
                self._show_ai_banner("已保存的 API Key 无法解密，请重新输入后再保存。", "danger")
                return None
        if not base:
            self._show_ai_banner("请填写 Base URL。", "danger")
            return None
        if not base.lower().startswith(("https://", "http://")):
            self._show_ai_banner("Base URL 需要以 https:// 或 http:// 开头。", "danger")
            return None
        if not model:
            self._show_ai_banner("请填写模型名称。", "danger")
            return None
        if not key:
            self._show_ai_banner("请填写 API Key；如果此前已保存，可留空保持不变。", "danger")
            return None
        return base, model, key

    def _show_ai_banner(self, text: str, kind: str = "info", detail: str = ""):
        self.ai_banner.set_message(text, kind)
        self.ai_banner.setToolTip(("服务端详情：" + detail) if detail else "")
        self.ai_banner.show()

    def _save_ai(self, tested: bool = False, notify: bool = True) -> bool:
        if self._ai_testing:
            return False
        fields = self._validate_ai_fields()
        if not fields:
            return False
        base, model, key = fields
        cipher = encrypt_secret(key)
        if not cipher:
            self._show_ai_banner("API Key 无法加密保存，请检查当前 Windows 用户环境。", "danger")
            return False
        provider = self._ai_provider
        label_name = dict(AI_PROVIDERS)[provider]
        self.db.save_ai_config(provider, label_name, base, model, cipher, float(self.ai_temp.value()), int(self.ai_words.value()), tested)
        self.db.set_settings({"active_provider": provider, "ai_temperature": f"{self.ai_temp.value():.2f}", "ai_max_words": str(self.ai_words.value())})
        self._ai_key_enc = cipher
        self.ai_key.clear()
        self.ai_key.setEchoMode(QLineEdit.Password)
        self.ai_key.setPlaceholderText("已安全保存 · 留空表示保持不变")
        set_tag(self.ai_status_tag, "已测试" if tested else "已保存 · 未测试", "success" if tested else "gold")
        if notify:
            self._show_ai_banner("AI 配置已保存并设为当前使用。建议点击「测试连接」验证端点与模型是否可用。", "success")
            self.shell.toast("AI 配置已保存", "success")
        return True

    def _set_ai_busy(self, busy: bool):
        self._ai_testing = busy
        for w in [self.ai_base, self.ai_model, self.ai_key, self.ai_temp, self.ai_words, self.ai_test_btn, self.ai_save_btn]:
            w.setEnabled(not busy)
        for b in self._ai_chips.values():
            b.setEnabled(not busy)
        self.ai_test_btn.setText("  正在测试连接…" if busy else "  测试连接")

    def _test_ai(self):
        if self._ai_testing:
            return
        fields = self._validate_ai_fields()
        if not fields:
            return
        base, model, key = fields
        self._show_ai_banner("正在连接模型服务并请求一次最小响应，请稍候…", "info")
        self._set_ai_busy(True)
        self._ai_worker = AITestWorker(base, key, model, self)
        self._ai_worker.done.connect(self._on_ai_test_done)
        self._ai_worker.start()

    def _on_ai_test_done(self, result: dict):
        self._set_ai_busy(False)
        if not self.isVisible():
            return
        if result.get("ok"):
            if self._save_ai(tested=True, notify=False):
                self._show_ai_banner(f"{result.get('message') or '连接成功'}。配置已保存并设为当前使用。", "success")
                self.shell.toast("AI 连接测试成功，配置已保存", "success")
            return
        self._show_ai_banner(f"{result.get('message') or '连接测试失败，请稍后重试。'}", "danger", str(result.get("detail") or ""))
        set_tag(self.ai_status_tag, "连接测试失败", "danger")

    def _update_prompt_count(self):
        if hasattr(self, "prompt_count"):
            text = self.prompt_edit.toPlainText()
            self.prompt_count.setText(f"{len(text)} 字符 · {len(text.splitlines())} 行")

    def _reset_prompt(self):
        reply = QMessageBox.question(self, "恢复默认模板", "将编辑框内容恢复为默认写作提示词吗？\n\n点击「保存提示词」后才会写入本机设置。", QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel)
        if reply == QMessageBox.Yes:
            self.prompt_edit.setPlainText(DEFAULT_PROMPT)

    def _save_prompt(self):
        text = self.prompt_edit.toPlainText().strip()
        if not text:
            self._show_ai_banner("写作提示词不能为空。", "danger")
            return
        self.db.set_setting("prompt", text)
        self.settings["prompt"] = text
        self._show_ai_banner("写作提示词已保存，下次生成新闻稿时生效。", "success")
        self.shell.toast("写作提示词已保存", "success")

    # ------------------------------------------------------------------ download and cache
    def _build_download(self) -> QWidget:
        panel = QWidget()
        root = QVBoxLayout(panel)
        root.setContentsMargins(0, 0, 8, 8)
        root.setSpacing(12)
        root.addWidget(_heading("下载与缓存", "设置图片与稿件的默认保存位置、文件命名方式，并管理本机图片缓存。"))
        _, lay = _card(root, "下载位置")
        drow = QHBoxLayout()
        self.download_edit = _edit(self.settings.get("download_dir") or "", "选择保存图片与稿件的文件夹")
        drow.addWidget(self.download_edit, 1)
        browse = _action_btn("选择文件夹", "folder", False, self.c)
        browse.clicked.connect(self._browse_download_dir)
        drow.addWidget(browse)
        lay.addLayout(drow)
        lay.addWidget(label("AI 稿件的「导出 .md」默认也打开此目录。下载原图时文件保存在该目录下按成员划分的子文件夹。", "Muted", wrap=True, size=12))
        lay.addWidget(label("文件命名模板", "", size=13, weight=600))
        self.naming_edit = _edit(self.settings.get("naming_pattern") or "{member}/{date}_{source}_{id}", "例如 {member}/{date}_{source}_{id}")
        self.naming_edit.textChanged.connect(self._update_naming_preview)
        lay.addWidget(self.naming_edit)
        lay.addWidget(label("可用占位符：{member} 成员名（未关联时为「未关联成员」） · {date} 日期 YYYYMMDD · {source} 来源 · {id} 图片编号。用 / 可创建子文件夹，非法文件名字符会自动替换。", "Faint", wrap=True, size=11))
        self.naming_preview = label("", "", wrap=True, size=12, color=self.c["muted"])
        lay.addWidget(self.naming_preview)
        save = _action_btn("保存下载设置", "check", True, self.c)
        save.clicked.connect(self._save_download)
        lay.addWidget(save, 0, Qt.AlignRight)

        _, lay = _card(root, "本机图片缓存")
        lay.addWidget(label("浏览图集和热点配图时，应用会把公开图片缓存在本机数据目录，以便下次快速显示。清理缓存不会删除你已下载到下载目录的图片，也不会删除示例数据。", "Muted", wrap=True))
        self.cache_info = label("", "", wrap=True, size=13)
        lay.addWidget(self.cache_info)
        self.cache_path_label = label("", "Faint", wrap=True, size=11)
        self.cache_path_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(self.cache_path_label)
        cr = QHBoxLayout()
        open_cache = _action_btn("打开缓存目录", "folder", False, self.c)
        open_cache.clicked.connect(lambda: self._open_dir(data_dir() / "cache"))
        self.clear_cache_btn = _action_btn("清理图片缓存", "trash", False, self.c)
        self.clear_cache_btn.clicked.connect(self._clear_cache)
        cr.addWidget(open_cache)
        cr.addStretch(1)
        cr.addWidget(self.clear_cache_btn)
        lay.addLayout(cr)

        _, lay = _card(root, "数据与日志目录")
        lay.addWidget(label(f"数据目录：{data_dir()}", "Muted", wrap=True, size=12))
        lay.addWidget(label(f"日志文件：{log_path()}", "Muted", wrap=True, size=12))
        dr = QHBoxLayout()
        open_data = _action_btn("打开数据目录", "folder", False, self.c)
        open_data.clicked.connect(lambda: self._open_dir(data_dir()))
        dr.addWidget(open_data)
        dr.addStretch(1)
        lay.addLayout(dr)
        root.addStretch(1)
        self._update_naming_preview()
        self._update_cache_info()
        return panel

    def _browse_download_dir(self):
        start = self.download_edit.text().strip() or str(Path.home() / "Downloads")
        chosen = QFileDialog.getExistingDirectory(self, "选择下载保存位置", start)
        if chosen:
            self.download_edit.setText(chosen)

    def _naming_pattern(self) -> str:
        return self.naming_edit.text().strip() or "{member}/{date}_{source}_{id}"

    def _format_naming(self, pattern: str, sample: dict) -> str:
        out = pattern
        for key, value in sample.items():
            out = out.replace("{" + key + "}", str(value))
        parts = []
        for part in out.replace("\\", "/").split("/"):
            clean = safe_filename(part, 110).strip(" .")
            if clean:
                parts.append(clean)
        return "/".join(parts) or "image"

    def _update_naming_preview(self):
        if not hasattr(self, "naming_preview"):
            return
        sample = {"member": "示例成员", "date": datetime.now().strftime("%Y%m%d"), "source": "官方公式照", "id": "0001"}
        preview = self._format_naming(self._naming_pattern(), sample)
        folder = self.download_edit.text().strip() or str(Path.home() / "Downloads")
        self.naming_preview.setText(f"命名预览：{folder}\\{preview.replace('/', chr(92))}.jpg")

    def _save_download(self):
        directory = self.download_edit.text().strip()
        if not directory:
            self.shell.toast("请填写下载保存位置", "error")
            return
        try:
            Path(directory).expanduser().mkdir(parents=True, exist_ok=True)
        except OSError as e:
            self.shell.toast(f"下载目录不可用：{e}", "error")
            return
        pattern = self._naming_pattern()
        values = {"download_dir": str(Path(directory).expanduser()), "naming_pattern": pattern}
        self.db.set_settings(values)
        self.settings.update(values)
        self._update_naming_preview()
        self.shell.toast("下载设置已保存", "success")

    def _cache_stats(self) -> tuple[int, int, Path]:
        cache_dir = data_dir() / "cache"
        count = 0
        size = 0
        if cache_dir.exists():
            for base, _, files in os.walk(cache_dir):
                for fn in files:
                    try:
                        p = Path(base) / fn
                        size += p.stat().st_size
                        count += 1
                    except OSError:
                        continue
        return count, size, cache_dir

    @staticmethod
    def _human_size(size: int) -> str:
        value = float(size)
        for unit in ("B", "KB", "MB", "GB"):
            if value < 1024 or unit == "GB":
                return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
            value /= 1024
        return f"{value:.1f} GB"

    def _update_cache_info(self):
        if not hasattr(self, "cache_info"):
            return
        count, size, cache_dir = self._cache_stats()
        self.cache_info.setText(f"当前缓存 {count} 个文件，占用 {self._human_size(size)}。缓存仅保存在这台电脑上。")
        self.cache_path_label.setText(str(cache_dir))
        self.clear_cache_btn.setEnabled(count > 0)

    def _clear_cache(self):
        count, size, cache_dir = self._cache_stats()
        if count == 0:
            self.shell.toast("缓存已经是空的", "info")
            return
        reply = QMessageBox.question(self, "清理图片缓存", f"确定清理 {count} 个缓存文件（{self._human_size(size)}）吗？\n\n只清理缓存目录中的临时文件，不会删除你主动下载的图片、数据库、规则或 AI 配置。下次浏览时会按需重新下载。", QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel)
        if reply != QMessageBox.Yes:
            return
        removed = 0
        if cache_dir.exists() and cache_dir.resolve() == (data_dir() / "cache").resolve():
            for base, _, files in os.walk(cache_dir):
                for fn in files:
                    try:
                        (Path(base) / fn).unlink()
                        removed += 1
                    except OSError:
                        continue
        self.db.clear_photo_external_cache_refs()
        store().mem.clear()
        self._update_cache_info()
        self.dataChanged.emit()
        self.shell.toast(f"已清理 {removed} 个缓存文件", "success")

    def _open_dir(self, directory: Path):
        try:
            directory.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            self.shell.toast(f"无法打开目录：{e}", "error")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(directory)))

    # ------------------------------------------------------------------ about
    def _build_about(self) -> QWidget:
        import PySide6

        panel = QWidget()
        root = QVBoxLayout(panel)
        root.setContentsMargins(0, 0, 8, 8)
        root.setSpacing(12)
        root.addWidget(_heading("关于应用", "一款面向丝芭偶像粉丝的本地优先桌面资讯工具。"))
        hero = QFrame()
        hero.setObjectName("Card")
        hl = QHBoxLayout(hero)
        hl.setContentsMargins(20, 18, 20, 18)
        hl.setSpacing(15)
        logo_label = QLabel()
        logo_label.setFixedSize(64, 64)
        logo_label.setAlignment(Qt.AlignCenter)
        logo_label.setStyleSheet("background:%s;border-radius:18px;" % self.c["accentSoft"])
        from .config import assets_dir
        logo_path = assets_dir() / "logo.png"
        if logo_path.exists():
            pm = icons.QPixmap(str(logo_path)).scaled(48, 48, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            logo_label.setPixmap(pm)
        else:
            logo_label.setPixmap(icons.pixmap("sparkles", self.c["accent"], 32))
        hl.addWidget(logo_label)
        col = QVBoxLayout()
        col.setSpacing(4)
        col.addWidget(label("丝芭偶像热点播报", "", size=22, weight=800))
        col.addWidget(label(f"SibaNewsDesk  ·  v{APP_VERSION}", "Muted", size=12))
        col.addWidget(label("热点聚合 · 成员百科 · 丝芭图集 · AI 新闻稿", "", wrap=True, size=13, color=self.c["accentText"]))
        hl.addLayout(col, 1)
        root.addWidget(hero)

        _, lay = _card(root, "本地优先，清爽追星")
        for icon_name, title, desc in [
            ("rss", "公开资讯聚合", "汇总多个公开渠道的热点，按成员、平台与时间筛选，支持收藏与一键复制。"),
            ("users", "成员百科", "按分队、队伍、状态浏览成员资料；官方资料与粉丝补充信息分开标记，来源可追溯。"),
            ("sparkles", "AI 新闻稿", "把你选中的素材和已确认成员交给自己的大模型，整理为可核对的新闻稿并保留历史版本。"),
            ("shield", "本机数据", "收藏、规则、API Key 与历史稿件保存在本机；API Key 使用 Windows DPAPI 加密，不上传到其他服务器。"),
        ]:
            row = QHBoxLayout()
            row.setSpacing(10)
            row.addWidget(icons_pixmap_label(icon_name, self.c["accent"]), 0, Qt.AlignTop)
            col = QVBoxLayout()
            col.setSpacing(1)
            col.addWidget(label(title, "", size=13, weight=700))
            col.addWidget(label(desc, "Muted", wrap=True, size=12))
            row.addLayout(col, 1)
            lay.addLayout(row)

        _, lay = _card(root, "合规与内容声明")
        for para in [
            "本应用是非官方粉丝工具，与上海丝芭文化传媒集团有限公司及各成员无关，不代表官方立场。",
            "仅从公开页面获取公开资讯索引与官方公开名单，不登录账号、不绕过付费或权限限制、不抓取非公开信息。平台页面结构变化或限流时，相关来源可能暂时不可用，应用会如实标注状态。",
            "成员资料中的「官方」与「粉丝补充 / 待确认」分别标记；涉及毕业、暂休、队伍调整等信息请以官方公告为准。",
            "热点、图片与成员内容的版权归原平台及创作者所有。请尊重版权，不将下载图片用于商业传播或侵权用途。",
            "AI 生成内容由你配置的第三方模型生成，可能存在错误、遗漏或与事实不符的表述，发布前必须人工核实。",
        ]:
            lay.addWidget(label("• " + para, "Muted", wrap=True, size=12))

        _, lay = _card(root, "运行信息")
        info_rows = [
            ("版本", APP_VERSION), ("运行环境", f"{platform.system()} {platform.release()}  ·  Python {platform.python_version()}"),
            ("界面框架", f"PySide6 {PySide6.__version__}  ·  Qt {PySide6.QtCore.qVersion()}"), ("数据目录", str(data_dir())), ("日志文件", str(log_path())),
        ]
        for k, v in info_rows:
            row = QHBoxLayout()
            row.addWidget(label(k, "Muted"))
            row.addStretch(1)
            val = label(v, "", wrap=True, size=12)
            val.setTextInteractionFlags(Qt.TextSelectableByMouse)
            row.addWidget(val)
            lay.addLayout(row)

        _, lay = _card(root, "反馈与排查")
        lay.addWidget(label("遇到问题时，复制下方诊断信息并打开日志目录，把最近的错误片段一并提供给维护者，可以更快定位。诊断信息不包含 API Key、Cookie 或完整稿件内容。", "Muted", wrap=True, size=12))
        br = QHBoxLayout()
        copy_btn = _action_btn("复制诊断信息", "copy", True, self.c)
        copy_btn.clicked.connect(self._copy_diagnostics)
        log_btn = _action_btn("打开日志目录", "folder", False, self.c)
        log_btn.clicked.connect(lambda: self._open_dir(log_path().parent))
        br.addWidget(copy_btn)
        br.addWidget(log_btn)
        br.addStretch(1)
        lay.addLayout(br)
        root.addStretch(1)
        return panel

    def _copy_diagnostics(self):
        import PySide6
        import sqlite3
        lines = [
            f"SibaNewsDesk {APP_VERSION}", f"OS: {platform.platform()}", f"Python: {platform.python_version()}",
            f"PySide6: {PySide6.__version__} / Qt {PySide6.QtCore.qVersion()}", f"Packaged: {bool(getattr(sys, 'frozen', False))}",
            f"Data dir: {data_dir()}", f"Log file: {log_path()}",
        ]
        try:
            lines.append(f"Database: news={self.db.count_news({})}, photos={self.db.count_photos()}, members={self.db.count_members()}, rules={len(self.db.get_rules())}, filtered_active={self.db.count_filtered()}")
            last = self.db.recent_generations(1)
            if last:
                lines.append(f"Last AI generation: {fmt_datetime(last[0].get('created_at'))} / {last[0].get('provider')} / {last[0].get('model')}")
        except Exception as e:
            lines.append(f"DB diagnostics error: {type(e).__name__}")
        try:
            if log_path().exists():
                with log_path().open("rb") as f:
                    f.seek(0, os.SEEK_END)
                    f.seek(max(0, f.tell() - 8000))
                    tail = f.read().decode("utf-8", "replace").splitlines()
                errs = [ln for ln in tail if any(x in ln for x in (" ERROR ", " CRITICAL ", "Traceback", "WARNING "))]
                if errs:
                    lines.append("Recent log warnings/errors:")
                    lines.extend(errs[-8:])
        except OSError:
            pass
        QApplication.clipboard().setText("\n".join(lines))
        self.shell.toast("诊断信息已复制到剪贴板", "success")


def icons_pixmap_label(icon_name: str, color: str, size: int = 18) -> QLabel:
    lb = QLabel()
    lb.setPixmap(icons.pixmap(icon_name, color, size))
    lb.setFixedSize(size + 2, size + 2)
    return lb


def HStackMeta(log: dict, item: dict) -> QWidget:
    """Small muted metadata row for a filtered-log card."""
    c = theme_colors()
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(6)
    platform_key = str(item.get("platform") or "news")
    h.addWidget(tag(item.get("platform_label") or platform_label(platform_key), TONE_BY_PLATFORM.get(platform_key, "teal")))
    if item.get("author"):
        h.addWidget(label(truncate(str(item.get("author")), 20), "Faint", size=11))
    h.addWidget(label(fmt_datetime(log.get("filtered_at")) if log.get("filtered_at") else "刚刚", "Faint", size=11))
    h.addStretch(1)
    return w
