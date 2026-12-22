"""丝芭偶像热点播报 · 桌面应用入口。

运行环境：D:\\code\\miniforge\\pac\\envs\\sd310\\python.exe (Python 3.10 + PySide6)。
打包后为单个免安装 exe，首次启动会把离线快照写入本机用户数据目录。
"""
from __future__ import annotations

import logging
import os
import sys
import traceback
from logging.handlers import RotatingFileHandler
from pathlib import Path


def _bootstrap():
    # Ensure sibling package imports work when launched from any working directory.
    here = Path(__file__).resolve().parent
    if str(here) not in sys.path:
        sys.path.insert(0, str(here))
    return here


def _configure_logging():
    try:
        from siba_news.config import log_path
        handler = RotatingFileHandler(log_path(), maxBytes=1_000_000, backupCount=2, encoding="utf-8")
        logging.basicConfig(level=logging.INFO, handlers=[handler], format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    except Exception:
        logging.basicConfig(level=logging.INFO)


def _prefer_clean_font_rendering() -> str:
    """Use grayscale vector AA for the bundled static font family.

    FreeType renders the shipped Noto Sans SC faces with smooth, rounded
    grayscale edges: no ClearType colour fringes and no pixel-grid jaggies.
    Call before importing or creating QApplication; an explicitly configured
    Qt platform still wins.
    """
    if sys.platform == "win32" and not os.environ.get("QT_QPA_PLATFORM"):
        os.environ["QT_QPA_PLATFORM"] = "windows:fontengine=freetype"
    return os.environ.get("QT_QPA_PLATFORM", "")


# Kept as a harmless alias for older diagnostics that imported the private name.
_prefer_native_windows_rendering = _prefer_clean_font_rendering


def _install_excepthook():
    def hook(exc_type, exc, tb):
        text = "".join(traceback.format_exception(exc_type, exc, tb))
        logging.getLogger("siba_news.crash").error("Unhandled exception:\n%s", text)
        if not issubclass(exc_type, KeyboardInterrupt):
            try:
                from PySide6.QtWidgets import QApplication, QMessageBox
                from siba_news.config import log_path
                if QApplication.instance() is not None:
                    QMessageBox.critical(None, "丝芭热点播报", "应用遇到了一点问题，但你的本地数据是安全的。\n\n" + str(exc)[:240] + f"\n\n诊断日志：{log_path()}")
            except Exception:
                pass
        sys.__excepthook__(exc_type, exc, tb)
    sys.excepthook = hook


def run() -> int:
    _bootstrap()
    _configure_logging()
    _install_excepthook()

    _prefer_clean_font_rendering()

    # Windows taskbar identity (must happen before any window is created).
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("SibaNewsDesk.HotNewsDesktop.1")
        except Exception:
            pass

    from PySide6.QtCore import Qt
    from PySide6.QtGui import QFont, QGuiApplication
    from PySide6.QtWidgets import QApplication

    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    logging.getLogger("siba_news.boot").info(
        "Qt initialized · rasterizer_platform=%s · Qt=%s",
        os.environ.get("QT_QPA_PLATFORM", "default"), __import__("PySide6").__version__,
    )
    app.setApplicationName("丝芭热点播报")
    app.setApplicationDisplayName("丝芭偶像热点播报")
    app.setOrganizationName("SibaNewsDesk")
    app.setDesktopFileName("SibaNewsDesk")
    from siba_news.typography import (
        APP_FONT_FAMILY, ensure_typography_defaults, register_bundled_fonts,
    )
    register_bundled_fonts()
    app.setFont(QFont(APP_FONT_FAMILY, 10))

    from siba_news.config import data_dir
    from siba_news.db import Database
    from siba_news.main_window import MainWindow, app_icon
    from siba_news.seed import seed_database
    from siba_news.window_chrome import SHADOW_MARGIN

    app.setWindowIcon(app_icon())
    logging.getLogger("siba_news.boot").info("Starting Siba News Desk · data=%s · frozen=%s", data_dir(), bool(getattr(sys, "frozen", False)))
    db = Database()
    ensure_typography_defaults(db)
    try:
        seed_database(db)
    except Exception:
        logging.getLogger("siba_news.boot").exception("Seed failed; app will still start with whatever data exists")
    window = MainWindow(db)
    # Fit comfortably on smaller laptops, while opening at the designed 1440×900 canvas on large screens.
    try:
        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            w = min(1440, max(1000, avail.width() - 56))
            h = min(900, max(680, avail.height() - 72))
            outer_w, outer_h = w + SHADOW_MARGIN * 2, h + SHADOW_MARGIN * 2
            window.resize(outer_w, outer_h)
            window.move(
                avail.x() + max(0, (avail.width() - outer_w) // 2),
                avail.y() + max(0, (avail.height() - outer_h) // 2),
            )
    except Exception:
        pass
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(run())
