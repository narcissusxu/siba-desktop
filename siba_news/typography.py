"""Bundled UI typography and one-time defaults migration.

The app ships its own static Noto Sans SC weights instead of depending on a
variable system font.  With Qt's FreeType rasterizer this gives every page
grayscale, subpixel-fringe-free glyphs and real Regular/Medium/SemiBold/Bold
faces, even on Windows machines that do not have Noto installed.
"""
from __future__ import annotations

import logging
from pathlib import Path

from .config import assets_dir

APP_FONT_FAMILY = "Noto Sans SC"

# CSS/Qt weights used by the design system: 400, 500, 600, 700, 800.
BUNDLED_UI_FONTS = (
    "NotoSansSC-Regular.ttf",
    "NotoSansSC-Medium.ttf",
    "NotoSansSC-SemiBold.ttf",
    "NotoSansSC-Bold.ttf",
    "NotoSansSC-ExtraBold.ttf",
)

# The first entry is the built-in, recommended face.  The remaining choices
# preserve the PRD's ability to pick common local fonts.
FONT_CHOICES = (
    APP_FONT_FAMILY,
    "Microsoft YaHei UI",
    "Microsoft YaHei",
    "DengXian",
    "SimHei",
    "SimSun",
    "KaiTi",
    "Segoe UI",
)

# Revision 2 = bundled static family + grayscale FreeType defaults.
TYPOGRAPHY_REVISION = "2"


def bundled_font_paths(directory: Path | None = None) -> list[Path]:
    base = Path(directory) if directory is not None else assets_dir() / "fonts"
    return [base / name for name in BUNDLED_UI_FONTS]


def register_bundled_fonts(directory: Path | None = None) -> dict:
    """Register the bundled faces with the already-created QApplication."""
    from PySide6.QtGui import QFontDatabase

    loaded: list[str] = []
    missing: list[str] = []
    for path in bundled_font_paths(directory):
        if not path.is_file():
            missing.append(path.name)
            continue
        ident = QFontDatabase.addApplicationFont(str(path))
        if ident < 0:
            missing.append(path.name)
        else:
            loaded.append(path.name)
    result = {
        "loaded": loaded,
        "missing": missing,
        "styles": list(QFontDatabase.styles(APP_FONT_FAMILY)),
    }
    logging.getLogger("siba_news.boot").info(
        "Bundled typography · loaded=%s · missing=%s · styles=%s",
        loaded, missing, result["styles"],
    )
    return result


def resolve_ui_font_family(raw: object) -> str:
    """Keep a supported choice, otherwise fall back to the bundled family."""
    value = str(raw or "").strip()
    return value if value in FONT_CHOICES else APP_FONT_FAMILY


def ensure_typography_defaults(db) -> bool:
    """Move pre-1.0.12 profiles to the bundled font exactly once.

    Later deliberate choices from the local-font list remain untouched.
    """
    try:
        revision = str(db.get_setting("typography_revision", "0") or "0")
        if revision == TYPOGRAPHY_REVISION:
            return False
        db.set_settings({
            "font_family": APP_FONT_FAMILY,
            "typography_revision": TYPOGRAPHY_REVISION,
        })
        logging.getLogger("siba_news.boot").info(
            "Typography defaults migrated · revision %s → %s · family=%s",
            revision, TYPOGRAPHY_REVISION, APP_FONT_FAMILY,
        )
        return True
    except Exception:
        logging.getLogger("siba_news.boot").exception("Typography migration skipped")
        return False
