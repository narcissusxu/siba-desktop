# Dev-only UI regression: member profile -> hot feed live lookup (v1.0.3).
import os, sys, time, traceback, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
PROFILE = Path(tempfile.mkdtemp(prefix="profile_member_jump_", dir=str(ROOT / "_dev")))
os.environ["SIBA_NEWS_DATA_DIR"] = str(PROFILE)
os.environ["SIBA_NEWS_NO_AUTO_COLLECT"] = "1"
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QScrollArea
from siba_news.db import Database
from siba_news.seed import seed_database
from siba_news.main_window import MainWindow
import siba_news.pages_core as pages_core

SHOTS = ROOT / "_dev" / "jump_shots"
SHOTS.mkdir(exist_ok=True)

class FakeLiveWorker(QThread):
    done = Signal(dict)
    instances = 0
    def __init__(self, db, keyword, parent=None):
        super().__init__(parent)
        self.keyword = keyword
        FakeLiveWorker.instances += 1
    def run(self):
        self.msleep(1150)
        self.done.emit({"ok": True, "keyword": self.keyword, "added": 2, "fetched": 20})
pages_core.LiveSearchWorker = FakeLiveWorker

app = QApplication(sys.argv)
app.setApplicationName("丝芭热点播报")
db = Database()
seed_database(db)
db.set_setting("motion", "1")
db.set_setting("theme", "light")
win = MainWindow(db)
win.resize(1440, 900)
win.show()

def pump(ms):
    end = time.perf_counter() + ms / 1000.0
    while time.perf_counter() < end:
        app.processEvents()
        time.sleep(0.008)

def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + ((" · " + str(extra)) if extra else ""), flush=True)
    if not cond:
        raise AssertionError(name)

def wait_for(predicate, timeout=5.0):
    end = time.perf_counter() + timeout
    while time.perf_counter() < end:
        app.processEvents()
        if predicate():
            return True
        time.sleep(0.008)
    return False

def visible_buttons(page, text):
    return [b for b in page.findChildren(QPushButton) if b.text() == text and b.isVisibleTo(page)]

try:
    pump(650)
    win.show_page("members", animate=False)
    members = win.pages["members"]
    hot = win.pages["hot"]
    zhu = db.one("SELECT id FROM members WHERE name=? AND COALESCE(merged_into,0)=0 LIMIT 1", ("朱怡欣",))
    check("canonical member 朱怡欣 exists", zhu is not None)
    members.open_member(int(zhu["id"]))
    pump(150)
    buttons = visible_buttons(members, "前往热点聚合检索")
    check("member detail has exactly one requested button", len(buttons) == 1, len(buttons))
    btn = buttons[0]
    titles = [l for l in members.findChildren(QLabel) if l.text() == "近期相关资讯" and l.isVisibleTo(members)]
    check("related-news heading exists with button", len(titles) == 1)
    title = titles[0]
    bc = btn.mapTo(members, btn.rect().center())
    tc = title.mapTo(members, title.rect().center())
    tr = title.mapTo(members, title.rect().bottomRight())
    check("button sits in the heading row beside the title", abs(bc.y() - tc.y()) <= 3 and btn.mapTo(members, btn.rect().topLeft()).x() > tr.x(), f"button={bc.x()},{bc.y()} title={tc.x()},{tc.y()} titleRight={tr.x()}")
    check("button has search icon and helpful text", not btn.icon().isNull() and "朱怡欣" in btn.toolTip(), btn.toolTip())
    detail_scroll = members.detail.findChild(QScrollArea)
    detail_scroll.verticalScrollBar().setValue(detail_scroll.verticalScrollBar().maximum())
    pump(120)
    win.grab().save(str(SHOTS / "01_member_detail_button.png"))

    # Filters chosen earlier by the user must not hide the requested lookup.
    hot._set_platform("news")
    hot.fav_toggle.setChecked(True)
    pump(80)
    check("restrictive filters prepared for reset", hot.fav_toggle.isChecked() and hot.platform_buttons["news"].isChecked() and not hot.platform_buttons["all"].isChecked())

    btn.click()
    ov = win.loading_overlay
    check("click jumps nav selection to hot immediately", win.current == "hot")
    check("same branded loading veil precedes the lookup page", ov.isVisible() and ov.mode == "page" and "热点聚合" in ov._title and win._pending_transition is not None)
    pump(105)
    check("page transition materialised behind veil", win.stack.currentWidget() is hot and hot.search.text() == "朱怡欣", hot.search.text())
    check("filters reset to complete feed", hot.platform_buttons["all"].isChecked() and hot.time_buttons["all"].isChecked() and not hot.fav_toggle.isChecked())
    check("live lookup started once for canonical member name", FakeLiveWorker.instances == 1 and hot._live_worker is not None and hot._live_keyword == "朱怡欣", FakeLiveWorker.instances)
    check("search HUD targets 朱怡欣", win.activity.current_job() is not None and win.activity.current_job().get("key") == "search" and "朱怡欣" in win.activity.current_job().get("detail", ""), win.activity.current_job())
    win.grab().save(str(SHOTS / "02_jump_loading_overlay.png"))

    check("page veil settles before fake live answer", wait_for(lambda: not ov.isVisible(), 2.0) and hot._live_worker is not None)
    pump(180)
    check("search HUD remains visible while network work is in flight", win.activity.isVisible() and win.activity.current_job() is not None and win.activity.current_job().get("key") == "search")
    win.grab().save(str(SHOTS / "03_member_search_hud.png"))
    check("SearchBox debounce did not start a duplicate request", FakeLiveWorker.instances == 1, FakeLiveWorker.instances)

    check("worker completes naturally", wait_for(lambda: hot._live_worker is None and not win.activity.isVisible(), 4.0))
    pump(120)
    check("result note names live keyword additions", "补充 2 条" in hot.seed_label.text() and "朱怡欣" in hot.search.text(), hot.seed_label.text())
    check("HUD dismissed after lookup", win.activity.current_job() is None and FakeLiveWorker.instances == 1)
    win.grab().save(str(SHOTS / "04_member_search_result_note.png"))

    # Any linked member (including one with existing news) gets the action.
    linked = db.one("SELECT m.id, m.name FROM members m JOIN news_members nm ON nm.member_id=m.id WHERE COALESCE(m.merged_into,0)=0 LIMIT 1")
    check("found member with existing related news", linked is not None)
    win.show_page("members", animate=False)
    members.open_member(int(linked["id"]))
    pump(120)
    check("button also appears for member with related news", len(visible_buttons(members, "前往热点聚合检索")) == 1, linked["name"])

    # The action lives in the rebuilt detail tree after an appearance change.
    win._quick_toggle_theme()
    check("theme rebuild settles", wait_for(lambda: not win._applying_theme and not win.loading_overlay.isVisible(), 7.0))
    pump(250)
    members = win.pages["members"]
    hot = win.pages["hot"]
    members.open_member(int(zhu["id"]))
    pump(150)
    check("button survives dark theme rebuild", len(visible_buttons(members, "前往热点聚合检索")) == 1)
    detail_scroll = members.detail.findChild(QScrollArea)
    detail_scroll.verticalScrollBar().setValue(detail_scroll.verticalScrollBar().maximum())
    pump(120)
    win.grab().save(str(SHOTS / "05_member_detail_button_dark.png"))
    visible_buttons(members, "前往热点聚合检索")[0].click()
    pump(105)
    check("dark rebuilt button launches lookup and HUD", win.stack.currentWidget() is hot and hot.search.text() == "朱怡欣" and win.activity.current_job() is not None and "朱怡欣" in win.activity.current_job().get("detail", ""))
    win.grab().save(str(SHOTS / "06_dark_jump_loading_overlay.png"))
    check("dark flow settles", wait_for(lambda: not win.loading_overlay.isVisible() and hot._live_worker is None and not win.activity.isVisible(), 4.0))
    win.grab().save(str(SHOTS / "07_dark_search_result_note.png"))
    print("ALL MEMBER -> HOT SEARCH UI CHECKS PASSED")
except Exception:
    traceback.print_exc()
    raise
finally:
    win._pending_close = False
    win.close()
    pump(450)
    db.close_thread_connection()
