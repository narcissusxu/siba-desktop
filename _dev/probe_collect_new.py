"""End-to-end real CollectWorker check in an isolated profile (no existing data touched)."""
import os
import sys
import time
from pathlib import Path

ROOT = Path(r"D:\code\pythonPlace\pro17SibaNews")
PROFILE = ROOT / "_dev" / "profile_collect_new"
PROFILE.mkdir(parents=True, exist_ok=True)
os.environ["SIBA_NEWS_DATA_DIR"] = str(PROFILE)
os.environ["SIBA_NEWS_NO_AUTO_COLLECT"] = "1"
sys.path.insert(0, str(ROOT))
from PySide6.QtCore import QCoreApplication, QTimer
from siba_news.db import Database
from siba_news.tasks import CollectWorker

app = QCoreApplication([])
db = Database()
print("before", db.one("SELECT COUNT(*) AS c FROM news"), flush=True)
w = CollectWorker(db)
result = {}
progress = []


def on_progress(p):
    if not progress or progress[-1] != p.get("text"):
        progress.append(p.get("text"))
        print("PROGRESS", p, flush=True)


def on_result(r):
    result.update(r)
    app.quit()


w.progress.connect(on_progress)
w.result.connect(on_result)
w.start()
QTimer.singleShot(110000, app.quit)
app.exec()
if w.isRunning():
    w.cancel()
    w.wait(5000)
print("FINISHED", bool(result), "elapsed_job", round(time.time(), 1), flush=True)
if result:
    print("RESULT", {k: result.get(k) for k in ("status", "fetched", "new_count", "filtered_count", "duplicate_count", "photos_added", "errors")}, flush=True)
    print("STATUSES", result.get("source_status"), flush=True)
    print("NEW_HEAD", result.get("new_items", [])[:8], flush=True)
    for r in db.query("SELECT id, platform, author, published_at, title, source_name, heat FROM news WHERE source_name LIKE '%B站公开搜索%' ORDER BY published_at DESC LIMIT 12"):
        print("BILI", r["id"], r["author"], time.strftime("%Y-%m-%d %H:%M", time.localtime(int(r["published_at"] or 0))), round(float(r["heat"]), 1), r["title"][:34], "|", r["source_name"])
    print("AFTER_TOTAL", db.one("SELECT COUNT(*) AS c FROM news"), flush=True)
