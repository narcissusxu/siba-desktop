# Dev-only regression for v1.0.2 motion + member virtualisation.
import os, sys, time, traceback, argparse
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
ap = argparse.ArgumentParser()
ap.add_argument("--live", action="store_true")
ap.add_argument("--profile", default="profile_motion_func_v2")
args = ap.parse_args()
PROFILE = ROOT / "_dev" / args.profile
os.environ["SIBA_NEWS_DATA_DIR"] = str(PROFILE)
os.environ["SIBA_NEWS_NO_AUTO_COLLECT"] = "1"
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
from PySide6.QtWidgets import QApplication, QPushButton
from siba_news.db import Database
from siba_news.seed import seed_database
from siba_news.main_window import MainWindow

app = QApplication(sys.argv)
app.setApplicationName("丝芭热点播报")
db = Database()
seed_database(db)
db.set_setting("motion", "1")
db.set_setting("theme", "light")
win = MainWindow(db)
assert not win.loading_overlay.isVisible()
win.resize(1440, 900)
win.show()

def pump(ms):
    end = time.perf_counter() + ms / 1000.0
    while time.perf_counter() < end:
        app.processEvents()
        time.sleep(0.008)

def settle(timeout=4.0, page_only=False):
    end = time.perf_counter() + timeout
    while time.perf_counter() < end:
        app.processEvents()
        if page_only:
            if not win.loading_overlay.isVisible() and win._pending_transition is None and not win._transition_timer.isActive():
                return
        elif not win._applying_theme and not win.loading_overlay.isVisible():
            return
        time.sleep(0.008)
    raise AssertionError("transition did not settle")

def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + ((" · " + str(extra)) if extra else ""), flush=True)
    if not cond:
        raise AssertionError(name)

try:
    pump(650)
    check("initial shell settled", win.current == "home" and not win.loading_overlay.isVisible())

    # ---- page transition -------------------------------------------------
    t0 = time.perf_counter()
    win.show_page("members")
    ov = win.loading_overlay
    check("page veil painted immediately", ov.isVisible() and not ov.is_full and ov.mode == "page" and "成员百科" in ov._title)
    check("overlay covers content stack only", ov.geometry().left() == win.stack.mapTo(win, win.stack.rect().topLeft()).x() and ov.width() == win.stack.width(), f"{ov.geometry().getRect()} vs stack {win.stack.geometry().getRect()}")
    pump(50)
    check("pending work still behind veil", win._pending_transition is not None and win.stack.currentWidget() is win.pages["home"])
    settle(page_only=True)
    win.show_page("members") if win.current != "members" else None
    settle(page_only=True)
    check("members page active after fade", win.current == "members" and win.stack.currentWidget() is win.pages["members"] and len(win.pages["members"].rows) == 36)
    print(f"INFO first page transition total {time.perf_counter()-t0:.3f}s")

    # ---- rapid navigation ------------------------------------------------
    win.show_page("hot"); pump(22)
    win.show_page("gallery"); pump(22)
    win.show_page("ai")
    settle(page_only=True)
    check("rapid nav lands on latest request", win.current == "ai" and win.stack.currentWidget() is win.pages["ai"] and win._pending_transition is None)

    # ---- virtualised members --------------------------------------------
    members = win.pages["members"]
    win.show_page("members", refresh=False)
    settle(page_only=True)
    initial = len(members.rows)
    bar = members.list_scroll.verticalScrollBar()
    members._on_list_scroll(max(0, bar.maximum() - 10))
    check("scrolling near bottom appends a batch", len(members.rows) > initial, f"{initial} -> {len(members.rows)}")
    while len(members.rows) < len(members._members):
        members._load_more_members()
    ids = [int(r.member["id"]) for r in members.rows]
    check("all roster rows materialise once, no duplicates", len(ids) == len(members._members) == len(set(ids)) == 753 and members._more_btn is None, len(ids))
    last = members.rows[-1]
    last.clicked.emit()
    check("clicking last virtual row opens its person", int(members.current_member["id"]) == int(last.member["id"]))
    members.refresh()
    check("refresh collapses back to first batch", len(members.rows) == 36 and members._more_btn is not None)
    target_m = members._members[247]
    members.open_member(int(target_m["id"]))
    pump(100)
    check("open_member loads forward to deep target", int(members.current_id) == int(target_m["id"]) and int(target_m["id"]) in members._row_by_id and len(members.rows) >= 248 and len(members.rows) < 753, f"rows={len(members.rows)}")
    check("open_member highlights target row", int(members._row_by_id[int(target_m["id"])].member["id"]) == int(members.current_id))

    # ---- classic theme transition ---------------------------------------
    page_before = win.current
    t0 = time.perf_counter()
    win._quick_toggle_theme()
    pump(100)
    ov = win.loading_overlay
    check("theme veil is full-window target-palette mode", ov.isVisible() and ov.is_full and ov.mode == "theme" and "正在切换外观" in ov._title)
    check("theme veil geometry covers window", ov.geometry() == win.rect() or (ov.width(), ov.height()) == (win.width(), win.height()))
    win.show_page("gallery")  # latest destination requested during rebuild must win
    settle(timeout=6)
    dark_elapsed = time.perf_counter() - t0
    check("theme settles to target palette", str(app.property("sibaTheme")) == "dark" and not win._applying_theme and not win.loading_overlay.isVisible())
    check("sidebar toggle caption/icon follow the new palette", "切换为浅色模式" in win.theme_btn.text(), win.theme_btn.text().strip())
    check("theme rebuild keeps latest destination", win.current == "gallery" and win.stack.currentWidget() is win.pages["gallery"])
    check("new themed members page is virtualised again", len(win.pages["members"].rows) == 36)
    check("theme hides into success toast", getattr(win, "toast_widget", None) is not None and win.toast_widget.isVisible())
    print(f"INFO dark rebuild including fade {dark_elapsed:.3f}s")

    # ---- motion disabled -> immediate, no loading veil -------------------
    db.set_setting("motion", "0")
    win.settings = db.get_all_settings()
    win.activity.set_motion(False)
    win.show_page("home")
    check("motion off switches page without veil", win.current == "home" and win.stack.currentWidget() is win.pages["home"] and not win.loading_overlay.isVisible())
    win._quick_toggle_theme()
    saw_animated_veil = False
    end = time.perf_counter() + 3
    while time.perf_counter() < end:
        app.processEvents()
        if win.loading_overlay.isVisible():
            ov = win.loading_overlay
            if ov._animated or ov._timer.isActive():
                saw_animated_veil = True
        if not win._applying_theme and time.perf_counter() > end - 2.5:
            break
        time.sleep(0.005)
    check("motion off restyles with only a static shield, no animated veil", not saw_animated_veil and str(app.property("sibaTheme")) == "light" and not win._applying_theme)
    check("sidebar toggle caption follows back to light", "切换为深色模式" in win.theme_btn.text(), win.theme_btn.text().strip())
    db.set_setting("motion", "1")
    win.settings = db.get_all_settings()
    win.activity.set_motion(True)

    if args.live:
        # ---- actual Bilibili live-search HUD -----------------------------
        win.show_page("hot")
        settle(page_only=True)
        hot = win.pages["hot"]
        base_count = len(hot.all_items) if hasattr(hot, "all_items") else -1
        hot.search.setText("李艺彤")
        hot._on_search(None)
        job = win.activity.current_job()
        check("live search shows branded HUD immediately", job is not None and job.get("key") == "search" and "李艺彤" in job.get("detail", ""), job)
        hot.search.setText("鞠婧祎")
        hot._on_search(None)
        job = win.activity.current_job()
        check("second keyword updates same HUD to queued copy", job is not None and job.get("key") == "search" and ("随后检索" in job.get("detail", "") or "鞠婧祎" in job.get("detail", "")), job)
        saw_second = False
        end = time.perf_counter() + 28
        while time.perf_counter() < end:
            app.processEvents()
            job = win.activity.current_job()
            if job and job.get("key") == "search" and "正在查找" in job.get("detail", "") and "鞠婧祎" in job.get("detail", ""):
                saw_second = True
            if hot._live_worker is None and job is None:
                break
            time.sleep(0.01)
        check("search HUD follows pending keyword to completion", saw_second and hot._live_worker is None and win.activity.current_job() is None, f"saw_second={saw_second}, rows={len(hot.cards)}")
        print("INFO search final count", getattr(hot, "total_count", "?"), "seed label:", hot.seed_label.text()[:100])

        # ---- actual background collect HUD -------------------------------
        win.show_page("home")
        settle(page_only=True)
        seen_collect = set()
        win.start_collect(manual=True)
        job = win.activity.current_job()
        check("manual sync starts persistent collect HUD", win.collecting and job is not None and job.get("key") == "collect" and "正在同步最新热点" in job.get("title", ""), job)
        end = time.perf_counter() + 110
        while time.perf_counter() < end:
            app.processEvents()
            job = win.activity.current_job()
            if job and job.get("key") == "collect":
                seen_collect.add(job.get("detail", ""))
            if not win.collecting:
                break
            time.sleep(0.012)
        pump(350)
        summary = win._last_summary or {}
        check("collect HUD reports multiple live stages and clears", not win.collecting and win.activity.current_job() is None and len(seen_collect) >= 2, f"stages={len(seen_collect)} status={summary.get('status')} new={summary.get('new_count')}")
        for d in list(seen_collect)[:9]:
            print("  stage:", d)
        print("INFO collect summary", {k: summary.get(k) for k in ("status", "new_count", "fetched_count", "errors")})

    print("ALL MOTION FUNCTIONAL CHECKS PASSED")
except Exception:
    traceback.print_exc()
    raise
finally:
    win._pending_close = False
    win.close()
    pump(300)
    db.close_thread_connection()
