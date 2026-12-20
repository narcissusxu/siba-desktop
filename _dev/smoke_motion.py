# Dev-only visual smoke for motion states (throw-away profile; no auto network).
import os, sys, time, traceback
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
PROFILE = ROOT / "_dev" / "profile_motion_smoke_v2"
SHOTS = ROOT / "_dev" / "motion_shots"
SHOTS.mkdir(exist_ok=True)
os.environ["SIBA_NEWS_DATA_DIR"] = str(PROFILE)
os.environ["SIBA_NEWS_NO_AUTO_COLLECT"] = "1"
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
from PySide6.QtWidgets import QApplication
from siba_news.db import Database
from siba_news.seed import seed_database
from siba_news.main_window import MainWindow

app = QApplication(sys.argv)
app.setApplicationName("丝芭热点播报")
db = Database()
seed_database(db)
win = MainWindow(db)
win.resize(1440, 900)
win.show()

def pump(ms=350):
    end = time.perf_counter() + ms / 1000.0
    while time.perf_counter() < end:
        app.processEvents()
        time.sleep(0.008)

def shot(name, note=""):
    ok = win.grab().save(str(SHOTS / f"{name}.png"))
    ov = win.loading_overlay
    print(f"SHOT {name} {ok} page={win.current} overlay={ov.isVisible()} mode={ov.mode} veil={ov.veil:.2f} phase={ov.phase:.2f} job={win.activity.current_job()} {note}", flush=True)

try:
    pump(700)
    # 1) Page transition veil, captured while the member page is being built.
    t = time.perf_counter()
    win.show_page("members")
    pump(82)
    shot("01_page_loading_members")
    pump(700)
    shot("02_members_settled", f"rows={len(win.pages['members'].rows)}/{len(win.pages['members']._members)}")

    # 2) Dark theme transition veil (target palette) and settled result.
    t = time.perf_counter()
    win._quick_toggle_theme()
    pump(115)
    shot("03_theme_switching_to_dark", f"applying={win._applying_theme} queue={len(win._theme_queue)}")
    pump(160)
    shot("04_theme_switching_dark_mid")
    while win._applying_theme or win.loading_overlay.isVisible():
        pump(50)
    pump(180)
    shot("05_theme_dark_settled", f"theme={app.property('sibaTheme')} toast={win.toast_widget.isVisible()}")

    # 3) Light theme transition, captured part-way through its rebuild.
    win._quick_toggle_theme()
    pump(220)
    shot("06_theme_switching_to_light", f"applying={win._applying_theme} queue={len(win._theme_queue)}")
    while win._applying_theme or win.loading_overlay.isVisible():
        pump(50)
    pump(180)
    shot("07_theme_light_settled", f"theme={app.property('sibaTheme')}")

    # 4) Background sync HUD and live-search HUD.
    win.activity.start("collect", "正在同步最新热点", "正在解析 B 站实时资讯与封面…")
    pump(320)
    shot("08_hud_collect")
    win.activity.update_job("collect", title="正在同步最新热点", detail="正在抓取 B 站公开搜索 · 第 2 / 4 页…")
    pump(120)
    shot("09_hud_collect_progress")
    win.activity.stop("collect")
    pump(240)
    win.activity.start("search", "正在实时检索 B 站", "关键词「李艺彤」· 正在查找并整理最新视频…")
    pump(320)
    shot("10_hud_search")
    win.activity.stop("search")
    pump(260)
    shot("11_hud_hidden")

    # 5) Rapid navigation settles on the last requested page only.
    win.show_page("hot")
    pump(24)
    win.show_page("gallery")
    pump(24)
    win.show_page("ai")
    pump(900)
    shot("12_rapid_nav_lands_on_ai", f"pending={win._pending_transition}")
    print("OK MOTION DONE")
except Exception:
    traceback.print_exc()
finally:
    win._pending_close = False
    win.close()
    pump(250)
    db.close_thread_connection()
    print("CLOSED")
