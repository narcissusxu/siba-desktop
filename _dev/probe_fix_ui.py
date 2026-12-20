"""Visual and live-search regression on a copy of the real user database."""
import os
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(r"D:\code\pythonPlace\pro17SibaNews")
SRC = Path(os.environ["LOCALAPPDATA"]) / "SibaNewsDesk" / "siba_news.db"
PROFILE = ROOT / "_dev" / "profile_user_fix_test2"
PROFILE.mkdir(parents=True, exist_ok=True)
if not (PROFILE / "siba_news.db").exists():
    shutil.copy2(SRC, PROFILE / "siba_news.db")
os.environ["SIBA_NEWS_DATA_DIR"] = str(PROFILE)
os.environ["SIBA_NEWS_NO_AUTO_COLLECT"] = "1"
sys.path.insert(0, str(ROOT))
from PySide6.QtWidgets import QApplication
from siba_news.db import Database
from siba_news.main_window import MainWindow

app = QApplication([])


def pump(seconds):
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.015)


w = MainWindow(Database())
w.resize(1440, 900)
w.show()
w.show_page("hot")
pump(1.2)
p = w.pages["hot"]


def report(tag):
    print(tag, "total", p.total, "title", w.windowTitle())
    print("  cols", p._cols, "viewport", p.scroll.viewport().width(), "host", p.host.width(), p.host.height(), "maxV", p.scroll.verticalScrollBar().maximum(), "maxH", p.scroll.horizontalScrollBar().maximum(), "seed", p.seed_label.text())
    for i, c in enumerate(p.cards):
        r = c.read_btn
        pos = r.mapTo(c, r.rect().topLeft())
        print("  card", i, "id", c.news["id"], "h", c.height(), "footerBottom", pos.y() + r.height(), "img", bool(c.news.get("image_url")), "title", str(c.news.get("title"))[:28], "date", time.strftime("%Y-%m-%d", time.localtime(int(c.news.get("published_at") or 0))))


report("BEFORE")
w.grab().save(str(ROOT / "_dev" / "shots" / "fix_before_search.png"))

t0 = time.time()
p.search.setText("李艺彤")
# SearchBox emits after its own debounce, then the worker performs a live request.
deadline = t0 + 20
seen_running = False
while time.time() < deadline:
    pump(0.08)
    worker = p._live_worker
    if worker is not None and worker.isRunning():
        seen_running = True
    if seen_running and p._live_worker is None and "实时检索" in p.seed_label.text():
        break
print("WAITED", round(time.time() - t0, 2), "seen_running", seen_running)
pump(0.5)
report("AFTER_SEARCH")
w.grab().save(str(ROOT / "_dev" / "shots" / "fix_after_search.png"))
print("DB_TOTAL", p.db.one("SELECT COUNT(*) AS c FROM news")["c"], "BILI", p.db.one("SELECT COUNT(*) AS c FROM news WHERE source_name LIKE '%B站公开搜索%'")["c"])
w.close()
pump(0.3)
print("DONE")
