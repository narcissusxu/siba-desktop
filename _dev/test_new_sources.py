"""Offline regression suite for the v1.0.5 public-source expansion.

Uses the specified sd310 interpreter, real SQLite/Qt workers and deterministic
fixtures. No live network is required here; real-network evidence is stored in
_dev/collect_v105_live_r2.log and the packaged black-box validation report.
"""
from __future__ import annotations

import os
import sys
import tempfile
import time
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
PROFILE = tempfile.mkdtemp(prefix="new_sources_", dir=os.path.join(ROOT, "_dev"))
os.environ["SIBA_NEWS_DATA_DIR"] = PROFILE
os.environ["SIBA_NEWS_NO_AUTO_COLLECT"] = "1"

from PySide6.QtCore import QCoreApplication  # noqa: E402

from siba_news import collectors as col  # noqa: E402
from siba_news import tasks as task_mod  # noqa: E402
from siba_news.config import PLATFORMS, platform_label  # noqa: E402
from siba_news.db import Database  # noqa: E402
from siba_news.seed import seed_database  # noqa: E402

PASSED = []


def check(name, condition, detail=""):
    if not condition:
        raise AssertionError(f"{name} :: {detail}")
    PASSED.append(name)
    print("PASS", name, ("· " + str(detail)) if detail else "")


def run_worker(app, worker, limit=12.0):
    events, results, problems = [], [], []
    worker.progress.connect(events.append)
    worker.result.connect(results.append)
    worker.problem.connect(problems.append)
    started = time.monotonic()
    worker.start()
    while worker.isRunning() and time.monotonic() - started < limit:
        app.processEvents()
        time.sleep(0.01)
    worker.wait(1500)
    app.processEvents()
    return results[-1] if results else {}, events, problems


# ---------------------------------------------------------------- pure parsers
NOW_DT = datetime(2026, 12, 20, 16, 0, 0)
NOW = int(NOW_DT.timestamp())
check("360 time: 刚刚", col.parse_360_time("刚刚", NOW) == NOW)
check("360 time: N 分钟前", col.parse_360_time("5 分钟前", NOW) == NOW - 300)
check("360 time: N 小时前", col.parse_360_time("2小时前", NOW) == NOW - 7200)
check("360 time: absolute", col.parse_360_time("2026年12月17日 10:05", NOW) == int(datetime(2026, 12, 17, 10, 5).timestamp()))
check("360 time: 12-19 month-day rollover", col.parse_360_time("12-19 10:20", NOW) == int(datetime(2026, 12, 19, 10, 20).timestamp()))
check("360 time: future month-day falls into previous year", col.parse_360_time("12-25 10:20", NOW) == int(datetime(2025, 12, 25, 10, 20).timestamp()))
# Yesterday/today depend on the machine's real local date; compare against the same 'now' argument.
rt = time.time()
now_local = datetime.fromtimestamp(rt)
yday = datetime.fromtimestamp(col.parse_360_time("昨天 00:05", rt))
check("360 time: 昨天 HH:MM resolved yesterday", yday.date() == (now_local.date().fromordinal(now_local.date().toordinal() - 1)), yday)
check("360 time: invalid is unknown (0), never treated as fresh", col.parse_360_time("刚刚推荐的一篇文章", NOW) == 0 and col.parse_360_time("很久以前", NOW) == 0 and col.parse_360_time("", NOW) == 0)

NEWS_HTML = """
<html><body><ul class="result">
<li class="res-list" data-from="news" data-url="https://www.chinanews.com.cn/cul/2026/12-17/demo.shtml">
  <h3 class="res-title"><a href="https://www.so.com/link/demo">年末冲刺活力拉满！SNH48多线舞台尽显实力</a></h3>
  <p class="summary">近日，SNH48 多线舞台演出引发关注，成员们排练与演出的幕后故事受到讨论。</p>
  <cite class="sitename">中国娱乐网</cite><span class="time">2小时前</span>
  <img class="g-img" src="//p0.ssl.qhimgs1.com/dmfd/200_150_/demo.jpg">
  <ul><li>图集占位</li></ul>
</li>
<li class="res-list" data-from="ad" data-url="https://ads.example.com/x"><h3 class="res-title"><a>广告伪装新闻</a></h3><p class="summary">购买推荐</p><span class="time">刚刚</span></li>
<li class="res-list" data-from="news" data-url="https://news.example.com/no-time"><h3 class="res-title"><a>SNH48 没有明确时间不应冒充最新</a></h3><p class="summary">正文</p><cite class="sitename">测试媒体</cite></li>
</ul></body></html>
"""
raw360 = col.parse_news360(NEWS_HTML, query="SNH48", fetched_at=NOW)
check("360 News: only dated genuine news item survives", len(raw360) == 1, raw360)
n360 = raw360[0]
check("360 News: normalized fields", n360["platform"] == "news360" and n360["collector"] == "news360" and n360["author"] == "中国娱乐网" and n360["source_name"] == "360资讯 · 检索「SNH48」" and "SNH48" in n360["title"], n360)
check("360 News: relative time converted", n360["published_at"] == NOW - 7200)
check("360 News: thumbnail upgraded", n360["image_url"] == "https://p0.ssl.qhimgs1.com/dmfd/492_328_/demo.jpg", n360["image_url"])
check("360 News: nested li does not truncate outer item", "幕后故事" in n360["summary"])

XHS_URL = "https://www.xiaohongshu.com/explore/6a8e0569000000002903596d"
XHS_HTML = f"""
<html><body><ul class="result">
<li class="res-list"><h3 class="res-title"><a data-mdurl="{XHS_URL}?xsec_source=pc_search&amp;xsec_token=fixturetoken">塞纳河历年年度偶像 - 小红书</a></h3>
<p class="res-desc">2026年10月03日 - 不说名次只看脸!塞纳河历年年度偶像的公式照审美变化也太大了叭ߓ�。 早期真的很有日系地下偶像那味儿。</p></li>
<li class="res-list"><h3 class="res-title"><a data-mdurl="{XHS_URL}?xsec_source=pc_search&amp;xsec_token=duplicate">重复笔记 - 小红书</a></h3><p class="res-desc">2026年10月03日 - 重复</p></li>
<li class="res-list"><h3 class="res-title"><a data-mdurl="https://notxiaohongshu.com/explore/6a8e0569000000002903596d">仿冒域名 - 小红书</a></h3><p class="res-desc">2026年10月03日 - 不应接受</p></li>
<li class="res-list"><h3 class="res-title"><a data-mdurl="https://www.xiaohongshu.com/user/profile/6a8e0569000000002903596d">用户主页不是笔记 - 小红书</a></h3><p class="res-desc">2026年10月03日 - 不应接受</p></li>
<li class="res-list"><h3 class="res-title"><a data-mdurl="https://www.xiaohongshu.com/explore/6a8e0569000000002903596e">SNH48 没有发布日期的结果 - 小红书</a></h3><p class="res-desc">只是一段没有时间的描述</p></li>
</ul></body></html>
"""
raw_xhs = col.parse_xiaohongshu_index(XHS_HTML, fetched_at=NOW)
check("XHS index: strict official note URL + date + dedupe", len(raw_xhs) == 1, raw_xhs)
n_xhs = raw_xhs[0]
check("XHS index: normalized fields", n_xhs["platform"] == "xiaohongshu" and n_xhs["collector"] == "xiaohongshu" and n_xhs["source_name"] == "小红书 · 360公开索引" and n_xhs["author"] == "小红书笔记" and n_xhs["title"] == "塞纳河历年年度偶像", n_xhs)
check("XHS index: date parsed from snippet and leading date removed", n_xhs["published_at"] == int(datetime(2026, 10, 3).timestamp()) and not n_xhs["summary"].startswith("2026"), n_xhs["summary"])
check("XHS index: mojibake stripped without harming Chinese", "ߓ" not in n_xhs["summary"] and "�" not in n_xhs["summary"] and "审美变化也太大了叭。" in n_xhs["summary"], n_xhs["summary"])
check("XHS index: link remains public note URL", n_xhs["url"].startswith(XHS_URL) and "fixturetoken" in n_xhs["url"], n_xhs["url"])

for bad in ("http://www.xiaohongshu.com/explore/6a8e0569000000002903596d", "https://notxiaohongshu.com/explore/6a8e0569000000002903596d", "https://www.xiaohongshu.com/user/profile/6a8e0569000000002903596d", "https://www.xiaohongshu.com/search_result?keyword=SNH48", "https://www.xiaohongshu.com/explore/not-a-note", "https://www.xiaohongshu.com/explore/6a8e0569000000002903596d/../../evil"):
    check("XHS URL rejects " + bad[:58], col._xhs_note_url(bad) == "")

orig_http_get = col.http_get
try:
    col.http_get = lambda *a, **k: (NEWS_HTML.encode("utf-8"), "text/html; charset=utf-8")
    check("fetch_news360 uses normalized public parser", len(col.fetch_news360("SNH48")) == 1)
    col.http_get = lambda *a, **k: ("<html><title>访问异常页面</title><body>访问异常，请稍后再试</body></html>".encode("utf-8"), "text/html")
    try:
        col.fetch_news360("SNH48")
        check("fetch_news360 recognizes throttle page", False)
    except col.SourceLimited as e:
        check("fetch_news360 reports throttling honestly", "限制访问" in str(e), str(e))
    try:
        col.fetch_xiaohongshu_index()
        check("fetch_xiaohongshu_index recognizes throttle page", False)
    except col.SourceLimited as e:
        check("fetch_xiaohongshu_index degrades to limited, not fabricated notes", "稍后重试" in str(e), str(e))
finally:
    col.http_get = orig_http_get

near = int(time.time()) - 60
base_item = {"title": "SNH48 成员最新舞台资讯与排练花絮", "summary": "这是一段足够长的资讯摘要，用于验证不同来源在同一时效下的热度权重，不包含任何广告或推广信息。", "published_at": near}
h_bili = col.score_heat({**base_item, "platform": "bilibili"}, [], near)
h_xhs = col.score_heat({**base_item, "platform": "xiaohongshu"}, [], near)
h_360 = col.score_heat({**base_item, "platform": "news360"}, [], near)
h_news = col.score_heat({**base_item, "platform": "news"}, [], near)
check("heat weights favor fresh structured sources", h_bili > h_xhs > h_360 > h_news, (h_bili, h_xhs, h_360, h_news))
check("source labels/colors registered", platform_label("news360") == "360资讯" and platform_label("xiaohongshu") == "小红书" and ("news360", "360资讯", "#D9682C") in PLATFORMS and ("xiaohongshu", "小红书", "#FF2442") in PLATFORMS)


# ---------------------------------------------------------- database + worker
app = QCoreApplication.instance() or QCoreApplication([])
db = Database()
first_seed = seed_database(db)
check("bundled seed still intact", db.one("SELECT COUNT(*) n FROM members")["n"] == 771 and db.one("SELECT COUNT(*) n FROM news")["n"] == 54 and first_seed["seeded"], first_seed)
statuses = db.get_source_statuses()
base_byp = {r["platform"]: r["n"] for r in db.query("SELECT platform, COUNT(*) n FROM news GROUP BY platform")}
check("four active source rows only", [x["source"] for x in statuses] == ["bing", "bilibili", "xiaohongshu", "official"], [x["source"] for x in statuses])
check("Bing slot visibly replaced by 360", statuses[0]["label"] == "360资讯 · 公开搜索（替代原必应通道）")
check("Xiaohongshu label is honest about public index", "公开索引" in statuses[2]["label"] and "非全站搜索" in statuses[2]["label"])

legacy = Database(os.path.join(PROFILE, "legacy_migration.db"))
seed_database(legacy)
legacy.set_source_status("bing", "必应新闻索引", "error", "RSS 解析失败: syntax error: line 1, column 0", 0)
seed_database(legacy)
migrated = {x["source"]: x for x in legacy.get_source_statuses()}["bing"]
check("existing Bing error migrates without user action", migrated["label"] == "360资讯 · 公开搜索（替代原必应通道）" and migrated["state"] == "idle" and "已替换" in migrated["message"], migrated)
check("legacy source rows are retained, not deleted", legacy.one("SELECT COUNT(*) n FROM source_status WHERE source IN ('douyin','toutiao','weibo')")["n"] == 3)

queries_news = [q for q, _category in col.build_queries()]
queries_bili = col.build_bilibili_queries()
check("query sets available", len(queries_news) >= 1 and len(queries_bili) >= 1, (len(queries_news), len(queries_bili)))
order = []
state = {"limited": False}


def fake_official():
    return []


def fake_bili(q, page_size=20):
    order.append(("bilibili", q))
    if state["limited"]:
        return []
    i = queries_bili.index(q)
    return [{"title": f"SNH48 {q} 最新舞台视频花絮", "url": f"https://www.bilibili.com/video/BV1fixture{i:04d}", "summary": "SNH48 成员最新舞台演出与花絮视频，公开测试夹具。", "raw_description": "fixture", "published_at": int(time.time()) - 120, "author": "测试UP主", "platform": "bilibili", "platform_hint": "bilibili", "source_name": f"B站公开搜索 · 检索「{q}」", "query": q, "image_url": "", "fetched_at": int(time.time()), "engagement": {}, "collector": "bilibili"}]


def fake_360(q):
    order.append(("news360", q))
    if state["limited"] or q == queries_news[0]:
        raise col.SourceLimited("360资讯暂时限制访问，请稍后重试")
    i = queries_news.index(q)
    return [{"title": f"SNH48 {q} 最新舞台演出资讯", "url": f"https://www.chinanews.com.cn/fixture/news360-{i}.shtml", "summary": "SNH48 近期舞台演出与成员动态，公开资讯摘要用于来源回归测试，内容充分且不含推广信息。", "raw_description": "fixture", "published_at": int(time.time()) - 300, "author": "中国娱乐网", "platform": "news360", "platform_hint": "news360", "source_name": f"360资讯 · 检索「{q}」", "query": q, "image_url": "", "fetched_at": int(time.time()), "engagement": {}, "collector": "news360"}]


def fake_xhs():
    order.append(("xiaohongshu", "index"))
    if state["limited"]:
        raise col.SourceLimited("360网页索引暂时限制访问，小红书公开索引稍后重试")
    return [{"title": "SNH48 成员舞台造型公开笔记", "url": "https://www.xiaohongshu.com/explore/6a8e0569000000002903596d", "summary": "SNH48 成员舞台造型与公演返图分享，公开笔记索引摘要。", "raw_description": "fixture", "published_at": int(time.time()) - 600, "author": "小红书笔记", "platform": "xiaohongshu", "platform_hint": "xiaohongshu", "source_name": "小红书 · 360公开索引", "query": col.XHS_INDEX_QUERY, "image_url": "", "fetched_at": int(time.time()), "engagement": {}, "collector": "xiaohongshu"}]


class DummyLimiter:
    def __init__(self, per_minute):
        self.gap = 0

    def wait(self):
        return None


orig = (task_mod.fetch_official_members, task_mod.fetch_bilibili_search, task_mod.fetch_news360, task_mod.fetch_xiaohongshu_index, task_mod.extract_og_image, task_mod._RateLimiter)
task_mod.fetch_official_members = fake_official
task_mod.fetch_bilibili_search = fake_bili
task_mod.fetch_news360 = fake_360
task_mod.fetch_xiaohongshu_index = fake_xhs
task_mod.extract_og_image = lambda *a, **k: ""
task_mod._RateLimiter = DummyLimiter
try:
    result, events, problems = run_worker(app, task_mod.CollectWorker(db))
    check("worker completes without crash", bool(result) and not problems and result["status"] == "ok", problems)
    expected = len(queries_bili) + len(queries_news) - 1 + 1
    check("worker ingests all three feed families", result["new_count"] == expected and result["fetched"] == expected and result["ignored_count"] == 0 and result["filtered_count"] == 0, {k: result.get(k) for k in ("new_count", "fetched", "ignored_count", "filtered_count")})
    counts = {}
    for row in result["new_items"]:
        counts[row["platform"]] = counts.get(row["platform"], 0) + 1
    check("new items include Bilibili, 360 News, Xiaohongshu", counts == {"bilibili": len(queries_bili), "news360": len(queries_news) - 1, "xiaohongshu": 1}, counts)
    kinds = [x[0] for x in order]
    first_360 = kinds.index("news360")
    xhs_at = kinds.index("xiaohongshu")
    check("Xiaohongshu best-effort lookup runs before 360 News burst", xhs_at < first_360 and kinds[:xhs_at].count("bilibili") == len(queries_bili), kinds)
    ss = result["source_status"]
    check("360 replaces Bing with honest partial-throttle message", ss["bing"]["state"] == "ok" and ss["bing"]["count"] == len(queries_news) - 1 and "另有 1 个关键词暂时受限" in ss["bing"]["message"], ss["bing"])
    check("Xiaohongshu status is explicit and successful", ss["xiaohongshu"]["state"] == "ok" and ss["xiaohongshu"]["count"] == 1 and "非全站搜索" in ss["xiaohongshu"]["message"], ss["xiaohongshu"])
    rows = db.query("SELECT platform, COUNT(*) n FROM news GROUP BY platform")
    byp = {r["platform"]: r["n"] for r in rows}
    delta = {k: byp.get(k, 0) - base_byp.get(k, 0) for k in set(byp) | set(base_byp)}
    check("news persisted with new platform keys", delta.get("news360") == len(queries_news) - 1 and delta.get("xiaohongshu") == 1 and delta.get("bilibili") == len(queries_bili), {"stored": byp, "added": delta})
    texts = [str(e.get("text", "")) for e in events]
    check("progress announces Xiaohongshu before 360 batch", any("正在查找小红书" in t for t in texts) and any("正在检索 360" in t for t in texts) and next(i for i, t in enumerate(texts) if "正在查找小红书" in t) < next(i for i, t in enumerate(texts) if "正在检索 360" in t))

    # All feeds temporarily limited: never label that a successful no-op or error.
    state["limited"] = True
    dbl = Database(os.path.join(PROFILE, "all_limited.db"))
    seed_database(dbl)
    lim_result, lim_events, lim_problems = run_worker(app, task_mod.CollectWorker(dbl))
    check("all-feeds-throttled run reports limited, not success/error", lim_result.get("status") == "limited" and lim_result.get("new_count") == 0 and lim_result["source_status"]["bing"]["state"] == "limited" and lim_result["source_status"]["xiaohongshu"]["state"] == "limited", lim_result.get("status"))
    check("limited labels stored for UI", {x["source"]: x["state"] for x in dbl.get_source_statuses()}["bing"] == "limited" and {x["source"]: x["state"] for x in dbl.get_source_statuses()}["xiaohongshu"] == "limited")
finally:
    (task_mod.fetch_official_members, task_mod.fetch_bilibili_search, task_mod.fetch_news360, task_mod.fetch_xiaohongshu_index, task_mod.extract_og_image, task_mod._RateLimiter) = orig

print(f"\nSUMMARY {len(PASSED)}/{len(PASSED)} passed; profile={PROFILE}")
print("ALL NEW SOURCE CHECKS PASSED")
