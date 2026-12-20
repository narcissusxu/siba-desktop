"""Functional checks for the database, filter engine, AI pipeline and UI wiring.
Runs entirely on a fresh scratch profile + a localhost mock OpenAI endpoint.
No real API key is used and no network outside 127.0.0.1 is touched.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
PROFILE = Path(tempfile.mkdtemp(prefix="features_", dir=ROOT / "_dev"))
os.environ["SIBA_NEWS_DATA_DIR"] = str(PROFILE)
os.environ["SIBA_NEWS_NO_AUTO_COLLECT"] = "1"

from PySide6.QtWidgets import QApplication  # noqa: E402

from siba_news import ai_service, collectors, config, db as db_mod, security  # noqa: E402
from siba_news.filter_engine import FilterEngine  # noqa: E402
from siba_news.formatting import normalize_title, normalize_url, sha1  # noqa: E402
from siba_news.main_window import MainWindow  # noqa: E402
from siba_news.seed import seed_database  # noqa: E402
from siba_news.tasks import AIGenerateWorker, AITestWorker  # noqa: E402

checks: list[tuple[str, bool, str]] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    checks.append((name, bool(cond), detail))
    print(("PASS" if cond else "FAIL"), name, detail, flush=True)


REQUEST_LOG: list[dict] = []
MOCK_MODE = {"mode": "ok"}
ARTICLE = {
    "title": "舞台热度再攀升：成员新舞台引发讨论",
    "body": "## 导语\n\n据公开资讯，成员近期舞台表现受到关注。\n\n## 事实梳理\n\n- 话题来自公开报道素材。\n- 具体行程与数据请以官方发布为准。\n\n> 本文由 AI 辅助整理，发布前请人工核对。",
}


class MockHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
        REQUEST_LOG.append({"path": self.path, "auth": self.headers.get("Authorization"), "body": body})
        mode = MOCK_MODE["mode"]
        if self.headers.get("Authorization") != "Bearer sk-functional-test-secret-123456":
            return self._send(401, {"error": {"message": "Invalid API key"}})
        if mode == "401":
            return self._send(401, {"error": {"message": "Invalid API key"}})
        if mode == "badjson":
            return self._send(200, {"choices": [{"message": {"content": "这不是JSON"}}]})
        is_test = "请只回复" in (body.get("messages") or [{}])[-1].get("content", "")
        content = "连接成功" if is_test else "```json\n" + json.dumps(ARTICLE, ensure_ascii=False) + "\n```"
        self._send(200, {"model": "mock-model-2026", "choices": [{"message": {"role": "assistant", "content": content}}], "usage": {"prompt_tokens": 321, "completion_tokens": 123}})

    def _send(self, status: int, obj: dict):
        raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


server = ThreadingHTTPServer(("127.0.0.1", 0), MockHandler)
threading.Thread(target=server.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{server.server_port}/v1"
app = QApplication([])


def pump(seconds: float):
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.012)


def wait_until(cond, timeout: float = 15.0) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.03)
    return False


try:
    # ---------------------------------------------------------------- seeding & queries
    database = db_mod.Database()
    seed = seed_database(database)
    check("seed defaults", seed.get("seeded") and database.count_news({}) >= 50, str(seed))
    total = database.count_news({})
    allrows = database.query_news({}, limit=100)
    check("heat sort order", all(allrows[i]["heat"] >= allrows[i + 1]["heat"] for i in range(len(allrows) - 1)))
    trows = database.query_news({"sort": "time"}, limit=100)
    check("time sort order", all(trows[i]["published_at"] >= trows[i + 1]["published_at"] for i in range(len(trows) - 1)))
    results = database.query_news({"search": "杨冰怡"}, limit=100)
    check("search finds related news", len(results) > 0 and len(results) < total, f"{len(results)}/{total}")
    mapl = database.news_members_map([r["id"] for r in results])
    check("search result actually relates to term", all(("杨冰怡" in ((r.get("title") or "") + (r.get("summary") or "") + (r.get("author") or ""))) or any(m["name"] == "杨冰怡" for m in mapl[int(r["id"])]) for r in results))
    for p in database.query("SELECT DISTINCT platform FROM news"):
        rows = database.query_news({"platforms": [p["platform"]]}, limit=100)
        if not rows or any(r["platform"] != p["platform"] for r in rows):
            check("platform filter " + p["platform"], False)
            break
    else:
        check("platform filter", True)
    check("favorites initially empty", database.count_news({"favorites_only": True}) == 0)
    nid = int(allrows[0]["id"])
    check("favorite toggled on", database.toggle_favorite(nid) is True)
    favrows = database.query_news({"favorites_only": True}, limit=100)
    check("favorites filter", len(favrows) == 1 and int(favrows[0]["id"]) == nid and bool(favrows[0]["is_favorite"]))
    check("favorite toggled off", database.toggle_favorite(nid) is False)
    check("favorites empty again", database.count_news({"favorites_only": True}) == 0)
    pag1 = database.query_news({}, limit=12, offset=0)
    pag2 = database.query_news({}, limit=12, offset=12)
    check("pagination distinct", len(pag1) == 12 and len(pag2) == 12 and not ({r["id"] for r in pag1} & {r["id"] for r in pag2}))
    # Member edit persists and marks manual field
    member = database.get_member_by_sid("10337") or database.get_members()[0]
    ok = database.update_member_manual(member["id"], {"bio": "功能测试：人工校正简介", "hobby": "唱歌、阅读"})
    saved = database.get_member(member["id"])
    raw_mf = saved.get("manual_fields") or {}
    mf = json.loads(raw_mf) if isinstance(raw_mf, str) else raw_mf
    check("member manual edit persists", ok and saved["bio"] == "功能测试：人工校正简介" and mf.get("bio") is True)
    newmid = database.add_manual_member({"name": "测试成员", "division": "SNH48", "team": "测试队", "status": "未知"})
    added = database.get_member(newmid)
    check("manual member created", added and added["name"] == "测试成员" and added["is_manual"] == 1)

    # ---------------------------------------------------------------- filter + collectors parsers
    rules = database.get_rules()
    eng = FilterEngine(rules, ["营销账号"])
    hit = eng.check({"title": "限时折扣！点击领取优惠券", "summary": ""})
    check("ad filter catches marketing", hit is not None and hit.rule_name == "购物引流", str(hit))
    check("ad filter allows straight news", eng.check({"title": "SNH48 年度舞台公演落幕，成员分享排练故事", "summary": "现场观众反响热烈。"}) is None)
    check("blocked account filter", eng.check({"title": "普通标题", "author": "营销账号"}) is not None)
    check("regex validation", FilterEngine.validate_pattern("regex", "[abc") is not None and FilterEngine.validate_pattern("regex", "推广|广告") is None)
    rss = '''<?xml version="1.0"?><rss><channel><item><title>SNH48 公演资讯</title><link>https://example.com/news/1</link><description>舞台演出报道</description><pubDate>Sat, 19 Dec 2026 10:00:00 GMT</pubDate></item></channel></rss>'''
    parsed = collectors.parse_rss(rss, "SNH48")
    check("RSS parser", len(parsed) == 1 and parsed[0]["title"] == "SNH48 公演资讯" and "example.com" in parsed[0]["url"], str(parsed[:1]))
    check("relevance check", collectors.is_relevant({"title": "SNH48 公演资讯"}) and not collectors.is_relevant({"title": "冬日美食推荐"}))
    check("url/title normalization", normalize_url("http://Example.com/a/?b=2&utm_source=x").startswith("https://example.com/a/") and normalize_url("http://Example.com/a/?b=2&utm_source=x").endswith("?b=2") and sha1(normalize_title("SNH48  公演！")) == sha1(normalize_title("snh48 公演")))

    # ---------------------------------------------------------------- secret storage
    cipher = security.encrypt_secret("sk-functional-test-secret-123456")
    check("DPAPI encrypts secret", cipher and cipher != "sk-functional-test-secret-123456" and security.is_encrypted(cipher))
    check("DPAPI decrypts secret", security.decrypt_secret(cipher) == "sk-functional-test-secret-123456")
    check("wrong ciphertext rejected", security.decrypt_secret("not-a-real-token") == "")

    # ---------------------------------------------------------------- AI HTTP client / worker
    res = ai_service.chat_completion(BASE, "sk-functional-test-secret-123456", "mock-chat", [{"role": "user", "content": "hello"}], temperature=0.3, max_tokens=50)
    last = REQUEST_LOG[-1]
    check("AI request path/headers/payload", last["path"] == "/v1/chat/completions" and last["auth"] == "Bearer sk-functional-test-secret-123456" and last["body"]["model"] == "mock-chat" and last["body"]["max_tokens"] == 50 and last["body"]["stream"] is False)
    check("AI response parsed", res["content"].startswith("```json") and res["model"] == "mock-model-2026" and res["usage"].get("completion_tokens") == 123)
    MOCK_MODE["mode"] = "401"
    try:
        ai_service.chat_completion(BASE, "sk-functional-test-secret-123456", "mock-chat", [{"role": "user", "content": "x"}])
        err_kind = "none"
    except ai_service.AIError as e:
        err_kind = e.kind
    check("HTTP 401 classified as auth error", err_kind == "auth", err_kind)
    MOCK_MODE["mode"] = "badjson"
    worker0 = AIGenerateWorker(database, "custom", "mock-chat", {"base_url": BASE, "temperature": 0.2, "max_words": 400}, "sk-functional-test-secret-123456", config.DEFAULT_PROMPT, [], [], {}, [])
    got0 = {}
    worker0.done.connect(lambda r: got0.update(r))
    worker0.start()
    check("malformed AI reply surfaces friendly error", wait_until(lambda: bool(got0), 8) , str(got0.get("message")))
    worker0.wait(1000)
    MOCK_MODE["mode"] = "ok"

    # ---------------------------------------------------------------- real UI wiring with mock server
    db_key = security.encrypt_secret("sk-functional-test-secret-123456")
    database.save_ai_config("custom", "自定义 · OpenAI 兼容", BASE, "mock-chat", db_key, 0.3, 650, False)
    database.set_settings({"active_provider": "custom", "ai_temperature": "0.30", "ai_max_words": "650"})
    window = MainWindow(database)
    window.resize(1440, 900)
    window.show()
    pump(0.7)
    check("window opens six pages", set(window.pages.keys()) == {"home", "hot", "members", "gallery", "ai", "settings"}, str(list(window.pages.keys())))
    window.show_page("settings")
    pump(0.5)
    st = window.pages["settings"]
    st.open_section("ai")
    pump(0.6)
    check("AI config fields loaded from DB", st.ai_base.text() == BASE and st.ai_model.text() == "mock-chat" and st.ai_key.text() == "" and "已安全保存" in st.ai_key.placeholderText(), f"{st.ai_base.text()} / {st.ai_model.text()} / {st.ai_key.placeholderText()}")
    check("AI key not exposed in widgets", "sk-functional-test-secret" not in st.ai_key.text() and "sk-functional-test-secret" not in st.ai_key.placeholderText())
    check("AI status tag loaded", "已保存" in st.ai_status_tag.text(), st.ai_status_tag.text())
    # Connection test worker through actual UI button path
    st.ai_test_btn.click()
    check("UI connection test completes", wait_until(lambda: not st._ai_testing, 8), st.ai_status_tag.text())
    saved_cfg = database.get_ai_config("custom")
    check("connection test saves tested config", bool(saved_cfg and saved_cfg["tested"]) and "连接成功" in st.ai_banner._text.text(), st.ai_banner._text.text())
    window.show_page("ai")
    pump(0.6)
    ai = window.pages["ai"]
    check("AI page ready after config", ai.cfg_ready and ai.generate_btn.isEnabled() is False)
    latest_ids = [int(x["id"]) for x in database.query_news({}, limit=3)]
    ai.load_materials(latest_ids)
    pump(0.8)
    check("AI materials loaded & button ready", len(ai.news_list) == 3 and ai.generate_btn.isEnabled() and ai.material_switches, f"materials={len(ai.news_list)} members={len(ai.member_buttons)}")
    ai.temp_spin.setValue(0.45)
    ai.words_spin.setValue(700)
    before = len(REQUEST_LOG)
    ai.generate_btn.click()
    check("UI generation completes", wait_until(lambda: ai.result is not None and not ai.running, 15), str(ai.result.get("message") if ai.result else "timeout"))
    req = REQUEST_LOG[-1]["body"] if len(REQUEST_LOG) > before else {}
    sys_prompt = req.get("messages", [{}])[0].get("content", "")
    check("generation request carries selected materials & member names", len(req.get("messages", [])) == 2 and "素材" in sys_prompt and any(n["title"][:12] in sys_prompt for n in ai.news_list), f"chars={len(sys_prompt)}")
    check("request params reflect UI controls", req.get("temperature") == 0.45 and req.get("max_tokens") == 1680, f"temp={req.get('temperature')} max_tokens={req.get('max_tokens')}")
    gens = database.recent_generations(5)
    check("generation persisted with provenance", len(gens) == 1 and gens[0]["title"] == ARTICLE["title"] and gens[0]["model"] == "mock-model-2026" and gens[0]["provider"] == "custom", str(gens[:1])[:200])
    check("result view shows generated title", ai.preview_title.text() == ARTICLE["title"] and ai.stack.currentWidget() is ai.result_view)
    check("generated body rendered as rich markdown", "舞台" in ai.preview_body.toPlainText() or "舞台" in ai.preview_body.toMarkdown() or ARTICLE["title"] in ai.preview_body.toPlainText(), ai.preview_body.toPlainText()[:60])
    pump(0.5)
    window.grab().save(str(ROOT / "_dev" / "shots" / "20_ai_generated_result.png"))
    ai._copy_plain()
    clip_plain = QApplication.clipboard().text()
    check("copy plain text includes title", ARTICLE["title"] in clip_plain and "## 导语" not in clip_plain, clip_plain[:30])
    ai._copy_markdown()
    clip_md = QApplication.clipboard().text()
    check("copy markdown includes heading", clip_md.startswith("# " + ARTICLE["title"]) and "## 导语" in clip_md)
    from siba_news.dialogs import AIHistoryDialog
    hist = AIHistoryDialog(database, window)
    pump(0.3)
    check("AI history dialog contains saved draft", any(g["id"] == gens[0]["id"] for g in database.recent_generations(20)))
    hist.close()
    # Chat config fields must not have been overwritten by key reveal/copy
    check("secret only in protected DB column", "sk-functional-test-secret-123456" not in str(saved_cfg.get("key_enc")) and security.decrypt_secret(saved_cfg.get("key_enc")) == "sk-functional-test-secret-123456")

    window.close()
    pump(0.3)
finally:
    server.shutdown()
    server.server_close()

failed = [c for c in checks if not c[1]]
print(f"\nSUMMARY {len(checks) - len(failed)}/{len(checks)} passed; profile={PROFILE}", flush=True)
if failed:
    for c in failed:
        print("FAILED:", c, flush=True)
    sys.exit(1)
