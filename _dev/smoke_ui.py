# Dev-only automated smoke: builds a throw-away profile and captures every page.
import os, sys, time, traceback
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
PROFILE = ROOT / "_dev" / "profile_ui_smoke_v6"
SHOTS = ROOT / "_dev" / "shots"
SHOTS.mkdir(exist_ok=True)
os.environ["SIBA_NEWS_DATA_DIR"] = str(PROFILE)
os.environ["SIBA_NEWS_NO_AUTO_COLLECT"] = "1"
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication
from siba_news.db import Database
from siba_news.seed import seed_database
from siba_news.main_window import MainWindow, MemberDetailDialog, app_icon

app = QApplication(sys.argv)
app.setApplicationName("丝芭热点播报")
t0 = time.perf_counter()
db = Database()
summary = seed_database(db)
print("SEED", summary, "in", round(time.perf_counter()-t0, 2), "s")
t1 = time.perf_counter()
win = MainWindow(db)
win.resize(1440, 900)
win.show()
print("WINDOW created in", round(time.perf_counter()-t1, 2), "s")

def pump(ms=350):
    end = time.perf_counter() + ms / 1000.0
    while time.perf_counter() < end:
        app.processEvents()
        time.sleep(0.012)

pump(1200)
def shot(name):
    pump(450)
    ok = win.grab().save(str(SHOTS / f"{name}.png"))
    print("SHOT", name, ok, "page", win.current)

try:
    shot("01_home_light")
    for i, key in enumerate(["hot", "members", "gallery", "ai", "settings"], 2):
        win.show_page(key)
        pump(650)
        shot(f"{i:02d}_{key}_light")
    # AI multi-select flow
    win.show_page("hot")
    pump(500)
    page = win.pages["hot"]
    page.begin_pick_mode()
    pump(200)
    ids = [int(c.news["id"]) for c in page.cards[:3]]
    for nid in ids:
        page._toggle_pick(nid)
    shot("07_hot_pick")
    print("PICKED", len(page.picked_ids), "cards", len(page.cards))
    page._send_picked()
    pump(700)
    shot("08_ai_with_materials")
    print("AI materials", len(win.pages["ai"].selected_ids), "current", win.current)
    # Favourites path / quick theme
    win.show_page("home")
    pump(250)
    win._quick_toggle_theme()
    pump(1100)
    shot("09_home_dark")
    win.show_page("hot")
    pump(500)
    shot("10_hot_dark")
    win.show_page("settings", "ai")
    pump(500)
    shot("11_settings_ai_dark")
    win._quick_toggle_theme()
    pump(1000)
    # Member detail dialog (non-modal show for capture)
    win.show_page("members")
    pump(500)
    m = db.query("SELECT id,name FROM members ORDER BY id LIMIT 1")[0]
    dlg = MemberDetailDialog(db, int(m["id"]), win)
    dlg.show()
    pump(700)
    dlg.grab().save(str(SHOTS / "12_member_detail.png"))
    print("MEMBER", m["name"], dlg.size().width(), dlg.size().height())
    dlg.close()
    pump(200)
    print("OK DONE")
except Exception:
    traceback.print_exc()
finally:
    win._pending_close = False
    db.close_thread_connection()
    win.close()
    pump(300)
    print("CLOSED")
