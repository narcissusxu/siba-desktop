"""Design tokens and stylesheet. Berry x charcoal, light and dark."""
from __future__ import annotations

import re
from string import Template

LIGHT = {
    "name": "light", "bg": "#F6F1F3", "bg2": "#EFE7EA", "sidebar": "#211820", "sidebarHover": "#332530",
    "sidebarActive": "#442737", "sidebarText": "#D9C8D1", "sidebarMuted": "#94808D",
    "card": "#FFFFFF", "cardAlt": "#FAF6F8", "input": "#FCF9FA", "border": "#EDE2E7", "borderStrong": "#DCCAD2",
    # Larger contrast for small copy: the previous muted/faint tones fell below
    # 4:1 on white and looked smeared at native 12–14 px sizes.
    "text": "#24161D", "text2": "#49343F", "muted": "#6F5B66", "faint": "#93808C",
    "accent": "#D6336C", "accentHover": "#BE285D", "accentSoft": "#FDE8EF", "accentSoft2": "#FBD3E1",
    "accentText": "#B12859", "onAccent": "#FFFFFF", "gold": "#C58A2D", "goldSoft": "#FBF1DD", "success": "#16855B", "successSoft": "#E1F5EC",
    "warning": "#B56A12", "warningSoft": "#FFF0D9", "danger": "#C53A45", "dangerSoft": "#FCE6E8", "info": "#4B63C7", "infoSoft": "#E9EDFC",
    "violet": "#7C4DCC", "violetSoft": "#F0E9FC", "teal": "#0F8B8D", "tealSoft": "#E0F5F4",
    "scroll": "#DCCDD4", "scrollHover": "#C4AEBA", "shadow": "#2A1C24", "overlay": "#1B1118",
    "heroFrom": "#2C1828", "heroMid": "#6F2448", "heroTo": "#C94375", "heroText": "#FFFFFF", "heroMuted": "#F3D5E0",
    "chipBg": "#F3EAEE", "link": "#C22C62",
}
DARK = {
    "name": "dark", "bg": "#141015", "bg2": "#1A141B", "sidebar": "#0F0B10", "sidebarHover": "#251C26",
    "sidebarActive": "#3B2030", "sidebarText": "#D9C8D1", "sidebarMuted": "#8E7B88",
    "card": "#1E1820", "cardAlt": "#261E28", "input": "#171219", "border": "#332835", "borderStrong": "#4A394C",
    "text": "#F5ECF0", "text2": "#D6C5CF", "muted": "#B39FAC", "faint": "#8E7A88",
    "accent": "#FF6B9E", "accentHover": "#FF88B1", "accentSoft": "#3A2030", "accentSoft2": "#4A263A",
    "accentText": "#FF8EB4", "onAccent": "#2A0E1A", "gold": "#E8B25C", "goldSoft": "#3A2D1E", "success": "#4BD19A", "successSoft": "#17342A",
    "warning": "#F0AE55", "warningSoft": "#3A2B18", "danger": "#FF7A84", "dangerSoft": "#3C2026", "info": "#91A7FF", "infoSoft": "#232A46",
    "violet": "#B69BFF", "violetSoft": "#2B2343", "teal": "#5DD6D2", "tealSoft": "#163435",
    "scroll": "#4B3A4C", "scrollHover": "#69526A", "shadow": "#000000", "overlay": "#0A070B",
    "heroFrom": "#2B1A39", "heroMid": "#65274F", "heroTo": "#C44B80", "heroText": "#FFFFFF", "heroMuted": "#F3D5E0",
    "chipBg": "#2C2230", "link": "#FF8EB4",
}
PALETTES = {"light": LIGHT, "dark": DARK}

# A user-facing typographic weight, expressed as the body-copy base weight.
# Headings keep their relative extra weight (clamped to Qt's 100..900 scale),
# so the whole hierarchy gets lighter or heavier together.
FONT_WEIGHT_BASE = {"light": 300, "standard": 400, "semibold": 600, "bold": 700}
FONT_WEIGHT_LABEL = {"light": "纤细", "standard": "标准", "semibold": "半粗", "bold": "粗体"}


def palette(name: str = "light") -> dict:
    return PALETTES.get(name, LIGHT).copy()


def scale_weight_value(weight: int, base: int = 400) -> int:
    """Shift a theme design weight by the user's chosen base weight."""
    shifted = int(base) + (int(weight) - 400)
    shifted = max(100, min(900, shifted))
    return int(round(shifted / 100.0) * 100)


def resolve_font_weight(settings: dict) -> str:
    raw = str(settings.get("font_weight") or "standard").strip().lower()
    if raw in FONT_WEIGHT_BASE:
        return raw
    try:
        numeric = int(float(raw))
    except (TypeError, ValueError):
        return "standard"
    return min(FONT_WEIGHT_BASE, key=lambda key: abs(FONT_WEIGHT_BASE[key] - numeric))


def scaled_weight(weight: int, base: int | None = None) -> int:
    """Scale an inline label weight using the active application preference."""
    if base is None:
        try:
            from PySide6.QtWidgets import QApplication
            app = QApplication.instance()
            base = int(app.property("sibaFontWeight") or 400) if app is not None else 400
        except Exception:
            base = 400
    return scale_weight_value(int(weight), int(base or 400))


def _css(c: dict, fs: int, family: str, base_weight: int = 400) -> str:
    from .typography import APP_FONT_FAMILY
    f = family.replace('"', "")
    t = Template(r"""
* { outline: 0; }
QWidget { color: $text; font-family: "$family", "$bundled", "Microsoft YaHei UI", "Microsoft YaHei", sans-serif; font-size: ${fs}px; }
QMainWindow, QWidget#AppRoot, QWidget#WindowSurface, QWidget#AppBody, QWidget#ParticleField { background: transparent; border: none; }
QToolTip { background: $sidebar; color: #FFFFFF; border: 1px solid $sidebarHover; padding: 6px 9px; border-radius: 6px; }
QFrame#Sidebar { background: $sidebar; border: none; }
QWidget#TitleBrand { background: transparent; }
QLabel#TitleBrandName { color: #FFFFFF; font-size: 16px; font-weight: 800; letter-spacing: 0.3px; background: transparent; }
QLabel#TitleBrandSub { color: $sidebarMuted; font-size: 9px; font-weight: 600; letter-spacing: 1.8px; background: transparent; }
QLabel#BrandTitle { color: #FFFFFF; font-size: 19px; font-weight: 800; letter-spacing: 0.5px; }
QLabel#BrandSub { color: $sidebarMuted; font-size: 10px; font-weight: 600; letter-spacing: 2px; }
QLabel#SidebarSection { color: $sidebarMuted; font-size: 10px; font-weight: 700; letter-spacing: 1.5px; padding-left: 14px; }
QLabel#SidebarFooter { color: $sidebarMuted; font-size: 11px; }
QLabel#SidebarStatus { color: $sidebarText; font-size: 11px; }
QPushButton#NavButton { background: transparent; color: $sidebarText; border: none; border-radius: 11px; text-align: left; padding: 11px 14px; font-size: ${fs}px; font-weight: 500; }
QPushButton#NavButton:hover { background: $sidebarHover; color: #FFFFFF; }
QPushButton#NavButton:checked { background: $sidebarActive; color: #FFFFFF; font-weight: 700; }
QLabel#NavCount { background: rgba(255,255,255,0.10); color: #FFFFFF; border-radius: 9px; padding: 1px 8px; font-size: 11px; font-weight: 700; }
QLabel#NavCount[hot="true"] { background: $accent; color: #FFFFFF; }
QFrame#SidebarLine { background: #3A2D37; max-height: 1px; min-height: 1px; border: none; }
QPushButton#ThemeMini { background: $sidebarHover; color: $sidebarText; border: none; border-radius: 9px; padding: 7px 10px; font-size: 12px; }
QPushButton#ThemeMini:hover { color: #FFFFFF; background: $sidebarActive; }

QScrollArea { background: transparent; border: none; }
QScrollArea > QWidget > QWidget { background: transparent; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: $scroll; border-radius: 4px; min-height: 36px; }
QScrollBar::handle:vertical:hover { background: $scrollHover; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 2px; }
QScrollBar::handle:horizontal { background: $scroll; border-radius: 4px; min-width: 36px; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal { background: transparent; }

QLabel#PageTitle { font-size: ${title}px; font-weight: 800; color: $text; letter-spacing: 0.2px; }
QLabel#PageSubtitle { color: $muted; font-size: ${fs}px; }
QLabel#SectionTitle { font-size: ${h3}px; font-weight: 700; color: $text; }
QLabel#CardTitle { font-size: ${fsplus2}px; font-weight: 700; color: $text; }
QLabel#Muted { color: $muted; }
QLabel#Faint { color: $faint; }
QLabel#DangerText { color: $danger; }
QLabel#SuccessText { color: $success; }
QLabel#Eyebrow { color: $accentText; font-size: 11px; font-weight: 800; letter-spacing: 1.4px; }
QLabel#HeroTitle { color: #FFFFFF; font-size: 25px; font-weight: 800; }
QLabel#HeroSub { color: $heroMuted; font-size: ${fs}px; }
QLabel#HeroMeta { color: $heroMuted; font-size: 11px; font-weight: 600; letter-spacing: 0.5px; }
QLabel#HeroStatValue { color: #FFFFFF; font-size: 24px; font-weight: 800; }
QLabel#HeroStatLabel { color: $heroMuted; font-size: 11px; }

QFrame#Card { background: $card; border: 1px solid $border; border-radius: 16px; }
QFrame#NewsCard { background: $card; border: 1px solid $border; border-radius: 16px; }
QFrame#NewsCard:hover { border: 1px solid $accent; background: $card; }
QFrame#SubtleCard { background: $cardAlt; border: 1px solid $border; border-radius: 12px; }
QFrame#Topbar { background: transparent; border: none; }
QFrame#HeroCard { background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 $heroFrom, stop:0.55 $heroMid, stop:1 $heroTo); border: none; border-radius: 20px; }
QFrame#StatCard { background: $card; border: 1px solid $border; border-radius: 16px; }
QLabel#StatValue { font-size: ${stat}px; font-weight: 800; color: $text; }
QLabel#StatLabel { font-size: 12px; color: $muted; }
QLabel#StatHint { font-size: 11px; color: $accentText; font-weight: 600; }
QLabel#IconChip { border-radius: 11px; background: $accentSoft; color: $accentText; }
QLabel#IconChip[tone="violet"] { background: $violetSoft; color: $violet; }
QLabel#IconChip[tone="gold"] { background: $goldSoft; color: $gold; }
QLabel#IconChip[tone="success"] { background: $successSoft; color: $success; }
QLabel#IconChip[tone="teal"] { background: $tealSoft; color: $teal; }
QLabel#IconChip[tone="danger"] { background: $dangerSoft; color: $danger; }
QLabel#IconChip[tone="info"] { background: $infoSoft; color: $info; }

QPushButton { border: none; }
QPushButton#PrimaryButton { background: $accent; color: $onAccent; border-radius: 10px; padding: 9px 16px; font-weight: 700; font-size: ${fs}px; }
QPushButton#PrimaryButton:hover { background: $accentHover; }
QPushButton#PrimaryButton:pressed { background: $accentHover; }
QPushButton#PrimaryButton:disabled { background: $borderStrong; color: $muted; }
QPushButton#SecondaryButton { background: $card; color: $text; border: 1px solid $borderStrong; border-radius: 10px; padding: 8px 14px; font-weight: 600; }
QPushButton#SecondaryButton:hover { background: $cardAlt; border-color: $accent; color: $accentText; }
QPushButton#SecondaryButton:disabled { color: $faint; border-color: $border; }
QPushButton#GhostButton { background: transparent; color: $muted; border-radius: 9px; padding: 7px 10px; font-weight: 500; }
QPushButton#GhostButton:hover { background: $cardAlt; color: $text; }
QPushButton#DangerButton { background: $dangerSoft; color: $danger; border-radius: 9px; padding: 7px 12px; font-weight: 600; }
QPushButton#DangerButton:hover { background: $danger; color: #FFFFFF; }
QPushButton#OutlineDanger { background: transparent; color: $danger; border: 1px solid $border; border-radius: 9px; padding: 7px 12px; }
QPushButton#OutlineDanger:hover { border-color: $danger; background: $dangerSoft; }
QPushButton#LinkButton { background: transparent; color: $link; padding: 3px 2px; font-weight: 600; text-align: left; }
QPushButton#LinkButton:hover { color: $accentHover; }
QPushButton#ToolButton { background: transparent; border-radius: 9px; padding: 6px; }
QPushButton#ToolButton:hover { background: $cardAlt; }
QPushButton#HeroPrimary { background: #FFFFFF; color: #8E2049; border-radius: 10px; padding: 9px 16px; font-weight: 700; }
QPushButton#HeroPrimary:hover { background: #FFF0F5; }
QPushButton#HeroGhost { background: rgba(255,255,255,0.10); color: #FFFFFF; border: 1px solid rgba(255,255,255,0.34); border-radius: 10px; padding: 8px 15px; font-weight: 600; }
QPushButton#HeroGhost:hover { background: rgba(255,255,255,0.20); }
QPushButton#ChipButton { background: $card; color: $muted; border: 1px solid $border; border-radius: 15px; padding: 6px 13px; font-size: 12px; font-weight: 600; }
QPushButton#ChipButton:hover { border-color: $borderStrong; color: $text; }
QPushButton#ChipButton:checked { background: $accentSoft; color: $accentText; border-color: $accent; }
QPushButton#ChipButton:disabled { color: $faint; }
QPushButton#CategoryChip { background: transparent; color: $muted; border-radius: 9px; padding: 8px 12px; text-align: left; font-weight: 500; }
QPushButton#CategoryChip:hover { background: $cardAlt; color: $text; }
QPushButton#CategoryChip:checked { background: $accentSoft; color: $accentText; font-weight: 700; }
QPushButton#TableRowButton { background: transparent; border-radius: 8px; padding: 6px 8px; color: $text; text-align: left; }
QPushButton#TableRowButton:hover { background: $cardAlt; }

QLineEdit, QTextEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QComboBox { background: $input; color: $text; border: 1px solid $border; border-radius: 10px; padding: 8px 10px; selection-background-color: $accent; selection-color: #FFFFFF; }
QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus { border-color: $accent; }
QLineEdit:disabled, QTextEdit:disabled, QPlainTextEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QComboBox:disabled { color: $faint; background: $cardAlt; }
QLineEdit::placeholder { color: $faint; }
QComboBox { padding-right: 28px; }
QComboBox::drop-down { border: none; width: 28px; }
QComboBox QAbstractItemView { background: $card; color: $text; border: 1px solid $borderStrong; border-radius: 8px; padding: 5px; selection-background-color: $accentSoft; selection-color: $accentText; outline: 0; }
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button { width: 16px; border: none; background: transparent; }
QAbstractItemView { background: $card; color: $text; border: 1px solid $borderStrong; border-radius: 10px; selection-background-color: $accentSoft; selection-color: $accentText; outline: 0; }
QListWidget { background: transparent; border: none; outline: 0; }
QListWidget::item { border-radius: 10px; padding: 8px; margin: 2px 0; color: $text; }
QListWidget::item:hover { background: $cardAlt; }
QListWidget::item:selected { background: $accentSoft; color: $accentText; }
QProgressBar { background: $cardAlt; border: none; border-radius: 4px; height: 7px; text-align: center; color: transparent; }
QProgressBar::chunk { background: $accent; border-radius: 4px; }
QMenu { background: $card; color: $text; border: 1px solid $borderStrong; border-radius: 10px; padding: 6px; }
QMenu::item { padding: 7px 20px; border-radius: 6px; }
QMenu::item:selected { background: $accentSoft; color: $accentText; }
QMenu::separator { height: 1px; background: $border; margin: 5px 8px; }
QDialog { background: $bg; }
QFrame#DialogCard { background: $card; border: 1px solid $border; border-radius: 18px; }
QFrame#Toast { background: $sidebar; border: 1px solid $sidebarActive; border-radius: 12px; }
QLabel#ToastText { color: #FFFFFF; font-weight: 600; }
QFrame#Divider { background: $border; border: none; max-height: 1px; min-height: 1px; }
QFrame#VerticalDivider { background: $border; border: none; max-width: 1px; min-width: 1px; }
QLabel#Tag { background: $chipBg; color: $text2; border-radius: 8px; padding: 3px 8px; font-size: 11px; font-weight: 600; }
QLabel#Tag[tone="accent"] { background: $accentSoft; color: $accentText; }
QLabel#Tag[tone="gold"] { background: $goldSoft; color: $gold; }
QLabel#Tag[tone="success"] { background: $successSoft; color: $success; }
QLabel#Tag[tone="violet"] { background: $violetSoft; color: $violet; }
QLabel#Tag[tone="danger"] { background: $dangerSoft; color: $danger; }
QLabel#Tag[tone="teal"] { background: $tealSoft; color: $teal; }
QLabel#Tag[tone="info"] { background: $infoSoft; color: $info; }
QLabel#Tag[tone="outline"] { background: transparent; border: 1px solid $borderStrong; color: $muted; }
QLabel#SourceDot { color: $faint; }
QLabel#PreviewTitle { font-size: 23px; font-weight: 800; color: $text; }
QLabel#ArticleH2 { font-size: ${h3}px; font-weight: 700; color: $text; }
QLabel#Mono { font-family: "Cascadia Mono", "Consolas", monospace; }
QFrame#SourceRow { background: $cardAlt; border: 1px solid $border; border-radius: 11px; }
QFrame#SoftBanner { background: $accentSoft; border: none; border-radius: 11px; }
QLabel#SoftBannerText { color: $accentText; font-size: 12px; }
QFrame#PickBar { background: $accentSoft; border: 1px solid $accent; border-radius: 12px; }
QLabel#PickBarTitle { color: $accentText; font-size: ${fs}px; font-weight: 700; }
QLabel#PickBarHint { color: $muted; font-size: 12px; }
QFrame#WarnBanner { background: $warningSoft; border: none; border-radius: 11px; }
QLabel#WarnBannerText { color: $warning; font-size: 12px; }
QFrame#SuccessBanner { background: $successSoft; border: none; border-radius: 11px; }
QLabel#SuccessBannerText { color: $success; font-size: 12px; }
QFrame#DangerBanner { background: $dangerSoft; border: none; border-radius: 11px; }
QLabel#DangerBannerText { color: $danger; font-size: 12px; }
QFrame#Segmented { background: $cardAlt; border: 1px solid $border; border-radius: 11px; }
QPushButton#SegButton { background: transparent; color: $muted; border-radius: 8px; padding: 6px 13px; font-weight: 600; font-size: 12px; }
QPushButton#SegButton:hover { color: $text; }
QPushButton#SegButton:checked { background: $card; color: $accentText; border: 1px solid $border; }
QFrame#EmptyState { background: transparent; }
QLabel#EmptyTitle { color: $text2; font-size: ${fsplus2}px; font-weight: 700; }
QLabel#BigNumber { color: $accentText; font-size: 30px; font-weight: 800; }
""")
    rendered = t.substitute(c, family=f, bundled=APP_FONT_FAMILY, fs=fs, title=fs + 13, h3=fs + 4, fsplus2=fs + 1, stat=fs + 14)
    if int(base_weight) != 400:
        rendered = re.sub(
            r"font-weight:\s*(\d+)",
            lambda match: f"font-weight:{scale_weight_value(int(match.group(1)), int(base_weight))}",
            rendered,
        )
    return rendered


def build_stylesheet(palette_name: str = "light", font_size: int = 14, family: str = "Microsoft YaHei UI",
                     font_weight: str = "standard") -> str:
    c = palette(palette_name)
    base = FONT_WEIGHT_BASE[resolve_font_weight({"font_weight": font_weight})]
    return _css(c, int(font_size), family, base)


def resolve_palette_name(settings: dict) -> str:
    """Return the concrete light/dark palette the settings resolve to right now."""
    name = settings.get("theme", "light")
    if name in PALETTES:
        return str(name)
    # "system": follow the live Windows colour scheme instead of falling back silently.
    try:
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QGuiApplication
        scheme = QGuiApplication.styleHints().colorScheme()
        return "dark" if scheme == Qt.ColorScheme.Dark else "light"
    except Exception:
        return "light"


def apply_theme(app, settings: dict):
    name = resolve_palette_name(settings)
    raw_fs = settings.get("font_size") or "standard"
    if isinstance(raw_fs, str) and raw_fs in ("small", "standard", "large", "xlarge"):
        fs = {"small": 12, "standard": 14, "large": 16, "xlarge": 18}[raw_fs]
    else:
        try:
            fs = int(raw_fs)
        except (TypeError, ValueError):
            fs = 14
    from .typography import APP_FONT_FAMILY, resolve_ui_font_family
    family = resolve_ui_font_family(settings.get("font_family"))
    weight_profile = resolve_font_weight(settings)
    base_weight = FONT_WEIGHT_BASE[weight_profile]
    # Re-selecting the same base style on every theme toggle forces Qt to
    # unpolish and rebuild every widget style; only select it on first use.
    if str(app.style().objectName() or "").lower() != "fusion":
        app.setStyle("Fusion")
    app.setProperty("sibaFontWeight", base_weight)
    app.setProperty("sibaFontWeightProfile", weight_profile)
    # Local UI transitions (dialog fades, member dossier dissolve) follow the
    # same accessibility-friendly motion preference as page/theme animations.
    app.setProperty(
        "sibaMotion",
        str(settings.get("motion", "1")).strip().lower() not in ("0", "false", "off", "no"),
    )
    # Plain body labels do not carry inline weights; set the application's
    # default font weight so a lighter/heavier profile affects them too.
    from PySide6.QtGui import QFont
    base_font = QFont(app.font())
    base_font.setFamily(family)
    base_font.setWeight(QFont.Weight(base_weight))
    app.setFont(base_font)
    app.setStyleSheet(build_stylesheet(name, fs, family, weight_profile))
    app.setProperty("sibaTheme", name)
    c = palette(name)
    p = app.palette()
    from PySide6.QtGui import QColor, QPalette
    p.setColor(QPalette.Window, QColor(c["bg"]))
    p.setColor(QPalette.WindowText, QColor(c["text"]))
    p.setColor(QPalette.Base, QColor(c["input"]))
    p.setColor(QPalette.AlternateBase, QColor(c["cardAlt"]))
    p.setColor(QPalette.Text, QColor(c["text"]))
    p.setColor(QPalette.Button, QColor(c["card"]))
    p.setColor(QPalette.ButtonText, QColor(c["text"]))
    p.setColor(QPalette.Highlight, QColor(c["accent"]))
    p.setColor(QPalette.HighlightedText, QColor("#FFFFFF"))
    p.setColor(QPalette.ToolTipBase, QColor(c["sidebar"]))
    p.setColor(QPalette.ToolTipText, QColor("#FFFFFF"))
    p.setColor(QPalette.PlaceholderText, QColor(c["faint"]))
    app.setPalette(p)
