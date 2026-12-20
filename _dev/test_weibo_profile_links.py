# Dev-only regression: official-roster Weibo homepage links in member details (v1.0.4).
import os, sys, time, traceback, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
PROFILE = Path(tempfile.mkdtemp(prefix="profile_weibo_links_", dir=str(ROOT / "_dev")))
os.environ["SIBA_NEWS_DATA_DIR"] = str(PROFILE)
os.environ["SIBA_NEWS_NO_AUTO_COLLECT"] = "1"
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QScrollArea
from siba_news.db import Database
from siba_news.seed import seed_database
from siba_news.member_utils import normalize_weibo_uid, weibo_profile_url
from siba_news.main_window import MainWindow, MemberDetailDialog
import siba_news.pages_core as pages_core
import siba_news.main_window as main_window

SHOTS = ROOT / "_dev" / "weibo_shots"
SHOTS.mkdir(exist_ok=True)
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

def wait_for(predicate, timeout=7.0):
    end = time.perf_counter() + timeout
    while time.perf_counter() < end:
        app.processEvents()
        if predicate():
            return True
        time.sleep(0.008)
    return False

def visible_texts(widget):
    return [x.text() for x in widget.findChildren(QLabel) if x.isVisibleTo(widget)]

def find_button(page, text):
    return [b for b in page.detail.findChildren(QPushButton) if b.text() == text and b.isVisibleTo(page)]

try:
    # 1. URL construction is strict: only the official numeric UID may form a link.
    valid = {
        "7871066928": "https://weibo.com/u/7871066928",
        "6224125612": "https://weibo.com/u/6224125612",
        " 5491331848 ": "https://weibo.com/u/5491331848",
        7871066928: "https://weibo.com/u/7871066928",
    }
    for raw, expected in valid.items():
        check(f"valid official UID -> canonical Weibo URL [{raw!r}]", weibo_profile_url(raw) == expected and normalize_weibo_uid(raw) == str(raw).strip(), weibo_profile_url(raw))
    for raw in (None, "", "   ", "0", 0, "000000", "0123456789", "abc", "刁昕妤", "https://weibo.com/u/7871066928", "7871066928/evil", "12345", "123456789012345678901", "٧٨٧١٠٦٦٩٢٨", "７８７１０６６９２８"):
        check(f"never fabricate URL from invalid UID [{raw!r}]", normalize_weibo_uid(raw) == "" and weibo_profile_url(raw) == "")
    check("official UID URL uses fixed https weibo.com/u/ route", weibo_profile_url("7871066928").startswith("https://weibo.com/u/"))

    # 2. Seeded official data: real UIDs become links; placeholders stay absent.
    stats = db.one("SELECT COUNT(*) total, SUM(CASE WHEN weibo_uid GLOB '[1-9]*' AND length(CAST(weibo_uid AS TEXT)) BETWEEN 6 AND 20 THEN 1 ELSE 0 END) valid FROM members WHERE COALESCE(merged_into,0)=0")
    check("seeded canonical roster has official UIDs", stats["total"] == 753 and stats["valid"] > 400, stats)
    present = db.one("SELECT id,name,weibo_uid FROM members WHERE COALESCE(merged_into,0)=0 AND name=? LIMIT 1", ("刁昕妤",))
    check("刁昕妤 exists with official UID 7871066928", present and str(present["weibo_uid"]) == "7871066928", present)
    missing = db.one("SELECT id,name,weibo_uid,status FROM members WHERE COALESCE(merged_into,0)=0 AND name=? LIMIT 1", ("曹可甜",))
    check("曹可甜 is a real canonical member with placeholder UID 0", missing and str(missing["weibo_uid"]) == "0", missing)
    absent = db.get_member(int(missing["id"]))
    check("DB returns placeholder UID but no fabricated URL", normalize_weibo_uid(absent["weibo_uid"]) == "" and weibo_profile_url(absent["weibo_uid"]) == "")

    # 3. Main member detail: available link immediately beside the member name.
    pump(500)
    win.show_page("members", animate=False)
    members = win.pages["members"]
    opened = []
    toasts = []
    real_toast = win.toast
    def capture_toast(message, kind="success", duration=3200):
        toasts.append((message, kind))
        return real_toast(message, kind, duration)
    win.toast = capture_toast
    class FakeDesktop:
        result = True
        @staticmethod
        def openUrl(url):
            opened.append(url.toString())
            return FakeDesktop.result
    real_desktop = pages_core.QDesktopServices
    pages_core.QDesktopServices = FakeDesktop
    members.open_member(int(present["id"]))
    pump(180)
    links = find_button(members, "微博主页")
    check("valid member shows one clickable 微博主页 link", len(links) == 1, len(links))
    link = links[0]
    check("link URL is exact official profile https://weibo.com/u/7871066928", link.property("profileUrl") == "https://weibo.com/u/7871066928", link.property("profileUrl"))
    check("link is styled as an inline link with external icon", link.objectName() == "LinkButton" and not link.icon().isNull() and link.property("weiboLink") == "available")
    check("link tooltip states official UID and accessible name includes member", "7871066928" in link.toolTip() and link.accessibleName() == "刁昕妤的微博主页", link.toolTip())
    name_labels = [l for l in members.detail.findChildren(QLabel) if l.text() == "刁昕妤" and l.isVisibleTo(members)]
    check("detail name label found once", len(name_labels) == 1, len(name_labels))
    nb = name_labels[0].mapTo(members, name_labels[0].rect().bottomRight())
    lb = link.mapTo(members, link.rect().topLeft())
    check("link is positioned to the right of the name and vertically aligned", lb.x() > nb.x() and abs((lb.y() + link.height() / 2) - (nb.y() - name_labels[0].height() / 2)) <= 3, f"nameRight={nb.x()},{nb.y()} link={lb.x()},{lb.y()} h={link.height()}")
    link.click()
    check("clicking opens exactly the official homepage via default browser routing", opened == ["https://weibo.com/u/7871066928"], opened)
    pump(100)
    win.grab().save(str(SHOTS / "01_valid_weibo_link_light.png"))

    # Failure to launch the browser is surfaced, not silently reported as opened.
    opened.clear()
    FakeDesktop.result = False
    link.click()
    check("failed browser launch is reported through warning toast", opened == ["https://weibo.com/u/7871066928"] and toasts and "无法打开默认浏览器" in toasts[-1][0] and toasts[-1][1] == "warning", toasts)
    FakeDesktop.result = True
    check("warning toast dismisses naturally", wait_for(lambda: not win.toast_widget.isVisible(), 5.0))

    # 4. Missing official UID: visible unavailable copy, no clickable/anchor link.
    members.open_member(int(missing["id"]))
    pump(180)
    check("missing-UID member shows no clickable 微博主页 button", len(find_button(members, "微博主页")) == 0)
    texts = visible_texts(members.detail)
    check("missing-UID member explicitly shows 暂未找到 next to the name", texts.count("微博主页 · 暂未找到") == 1, [t for t in texts if "暂未找到" in t])
    unavail = [l for l in members.detail.findChildren(QLabel) if l.text() == "微博主页 · 暂未找到" and l.isVisibleTo(members)][0]
    check("unavailable label explains official roster has no UID and has no URL role", unavail.property("weiboLink") == "unavailable" and "未登记" in unavail.toolTip() and not unavail.toolTip().startswith("http"), unavail.toolTip())
    win.grab().save(str(SHOTS / "02_missing_weibo_light.png"))

    # 5. Malformed stored values can never become clickable links.
    raw_before = db.one("SELECT weibo_uid FROM members WHERE id=?", (int(present["id"]),))["weibo_uid"]
    db.execute("UPDATE members SET weibo_uid=? WHERE id=?", ("javascript:alert(1)//weibo", int(present["id"])))
    members.open_member(int(present["id"]))
    pump(120)
    check("tampered non-numeric UID renders unavailable, never a link", len(find_button(members, "微博主页")) == 0 and visible_texts(members.detail).count("微博主页 · 暂未找到") == 1)
    db.execute("UPDATE members SET weibo_uid=? WHERE id=?", (raw_before, int(present["id"])))

    # 6. A valid UID on a merged posting is inherited without any guessing.
    zhu = db.one("SELECT id,name,weibo_uid FROM members WHERE COALESCE(merged_into,0)=0 AND name=? LIMIT 1", ("朱怡欣",))
    peer = db.one("SELECT id,weibo_uid,merged_into FROM members WHERE merged_into=? ORDER BY id LIMIT 1", (int(zhu["id"]),))
    check("朱怡欣 has a merged peer stored in the same person group", zhu and peer and str(zhu["weibo_uid"]) != "0", (zhu, peer))
    orig_c, orig_p = zhu["weibo_uid"], peer["weibo_uid"]
    db.execute("UPDATE members SET weibo_uid='0' WHERE id=?", (int(zhu["id"]),))
    db.execute("UPDATE members SET weibo_uid=? WHERE id=?", (orig_c, int(peer["id"])))
    inherited = db.get_member(int(zhu["id"]))
    check("canonical detail inherits validated UID from merged posting", str(inherited.get("weibo_uid")) == str(orig_c) and weibo_profile_url(inherited.get("weibo_uid")).endswith(str(orig_c)), inherited.get("weibo_uid"))
    db.execute("UPDATE members SET weibo_uid=? WHERE id=?", (orig_c, int(zhu["id"])))
    db.execute("UPDATE members SET weibo_uid=? WHERE id=?", (orig_p, int(peer["id"])))

    # 7. Legacy member dialog (from news detail) uses the same strict rule.
    fake_main = FakeDesktop
    real_main_desktop = main_window.QDesktopServices
    main_window.QDesktopServices = fake_main
    dlg = MemberDetailDialog(db, int(present["id"]), win)
    hero_link = dlg.findChild(QPushButton, "HeroWeiboLink")
    check("legacy hero dialog also shows official Weibo link", hero_link is not None and hero_link.text() == "微博主页" and "7871066928" in hero_link.toolTip())
    opened.clear()
    hero_link.click()
    check("legacy hero link opens same official URL", opened == ["https://weibo.com/u/7871066928"], opened)
    dlg.close()
    dlg2 = MemberDetailDialog(db, int(missing["id"]), win)
    check("legacy hero dialog shows 暂未找到 and no link for missing UID", dlg2.findChild(QPushButton, "HeroWeiboLink") is None and any(l.text() == "微博主页 · 暂未找到" for l in dlg2.findChildren(QLabel)))
    dlg2.close()
    main_window.QDesktopServices = real_main_desktop
    pages_core.QDesktopServices = real_desktop

    # 8. Dark theme rebuild keeps link behavior and style; narrow width remains legible.
    win._quick_toggle_theme()
    check("dark theme rebuild settles", wait_for(lambda: not win._applying_theme and not win.loading_overlay.isVisible(), 7.0))
    pump(260)
    members = win.pages["members"]
    members.open_member(int(zhu["id"]))
    pump(180)
    links_dark = find_button(members, "微博主页")
    check("dark rebuilt detail retains official link for 朱怡欣", len(links_dark) == 1 and links_dark[0].property("profileUrl") == f"https://weibo.com/u/{orig_c}", links_dark[0].property("profileUrl") if links_dark else None)
    pump(100)
    win.grab().save(str(SHOTS / "03_valid_weibo_link_dark.png"))
    win.resize(1180, 800)
    pump(250)
    members.open_member(int(present["id"]))
    pump(180)
    narrow_link = find_button(members, "微博主页")
    check("narrow window still shows official link without losing it", len(narrow_link) == 1 and narrow_link[0].isVisible())
    win.grab().save(str(SHOTS / "04_valid_weibo_link_narrow_dark.png"))
    print("ALL WEIBO PROFILE LINK CHECKS PASSED")
except Exception:
    traceback.print_exc()
    raise
finally:
    win._pending_close = False
    win.close()
    pump(450)
    db.close_thread_connection()
