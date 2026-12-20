# -*- coding: utf-8 -*-
"""Visual + data verification for member dedupe (uses an isolated profile)."""
from __future__ import annotations
import json
import os
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
PROFILE = ROOT / "_dev" / "profile_member_fix_verify"
os.environ["SIBA_NEWS_DATA_DIR"] = str(PROFILE)
os.environ["SIBA_NEWS_NO_AUTO_COLLECT"] = "1"
sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication, QLabel
from siba_news.db import Database
from siba_news.seed import seed_database
from siba_news.main_window import MainWindow

app = QApplication([])
db = Database()
print("SEED", seed_database(db))
# Match the reported dark / larger text setup.
db.set_settings({"theme": "dark", "font_size": "large"})
win = MainWindow(db)
win.resize(1440, 900)
win.show()


def pump(sec: float):
    end = time.time() + sec
    while time.time() < end:
        app.processEvents()
        time.sleep(0.015)


pump(0.8)
win.show_page("members")
pump(0.8)
page = win.pages["members"]
print("HEADER", page.header.subtitle_label.text())
print("ALL rows", len(page.rows), "count label", page.count_label.text())
for needle in ("朱怡欣", "杨冰怡", "张琼予"):
    page.search.blockSignals(True)
    page.search.setText(needle)
    page.search.blockSignals(False)
    page.refresh()
    pump(0.35)
    info = []
    for row in page.rows:
        m = row.member
        info.append({"id": m["id"], "name": m["name"], "sid": m["sid"], "division": m["division"], "team": m["team"], "merged_into": m.get("merged_into"), "merged_sids": m.get("merged_sids")})
    print("SEARCH", needle, "rows", len(info), json.dumps(info, ensure_ascii=False), "|", page.count_label.text())
    if needle == "朱怡欣":
        page.list_scroll.verticalScrollBar().setValue(0)
        # Pick the single search result explicitly.
        if page.rows:
            page._select_member(int(page.rows[0].member["id"]))
            pump(0.8)
            m = page.current_member
            print("DETAIL id", m["id"], "sid", m["sid"], "affiliations", json.dumps(m.get("affiliations"), ensure_ascii=False))
            print("DETAIL merged_sids", m.get("merged_sids"), "history", len(m.get("history") or []), "history_total", m.get("history_total"))
            for i, ev in enumerate(m.get("history") or []):
                print(f"  {i+1:02d} {ev.get('start')} [{ev.get('type')}] {ev.get('text')}")
            labels = [w.text() for w in page.detail.findChildren(QLabel)]
            print("TIMELINE in UI", any("履历时间线" in t for t in labels), any("多队档案合并到本页" in t for t in labels), any("兼任SNH48" in t for t in labels))
            print("TEAMS in UI", any("GNZ48 · Z" in t and "SNH48 · NII" in t for t in labels))
            win.grab().save(str(ROOT / "_dev" / "shots" / "member_dedupe_right.png"))
            page.detail.grab().save(str(ROOT / "_dev" / "shots" / "member_dedupe_detail.png"))
            # Scroll the detail pane down to validate the merged history rendering.
            bars = page.detail.findChildren(type(page.list_scroll.verticalScrollBar()))
            if bars:
                bars[0].setValue(260)
                pump(0.5)
                win.grab().save(str(ROOT / "_dev" / "shots" / "member_dedupe_timeline.png"))
            print("DETAIL scrollbars", [(b.minimum(), b.maximum(), b.pageStep()) for b in bars])
# Check photo count for canonical member does not double-count duplicates.
print("PHOTO COUNT 朱怡欣", db.count_photos(member_id=404))
print("DB total rows", int(db.scalar("SELECT COUNT(*) FROM members", (), 0)), "visible", int(db.scalar("SELECT COUNT(*) FROM members WHERE merged_into=0", (), 0)))
print("OLD ID resolves to", (db.get_member(32) or {}).get("id"))
print("BY SID 10320 resolves to", (db.get_member_by_sid("10320") or {}).get("id"))
win.close()
pump(0.5)
print("DONE OK")
