"""Background Qt workers: collection, AI calls and image downloads."""
from __future__ import annotations

import json
import logging
import mimetypes
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QThread, Signal

from .ai_service import AIError, build_news_messages, chat_completion, parse_article, redact_secret
from .collectors import (
    CollectError, HEADERS, MemberMatcher, build_bilibili_queries, build_queries, extract_og_image,
    fetch_bilibili_search, fetch_bing_query, fetch_official_members, is_relevant, prepare_item,
)
from .config import assets_dir, platform_label
from .filter_engine import FilterEngine
from .formatting import now_ts, safe_filename, sha1

log = logging.getLogger(__name__)


class _RateLimiter:
    def __init__(self, per_minute: int):
        self.gap = 60.0 / max(1, per_minute)
        self.lock = threading.Lock()
        self.last = 0.0

    def wait(self):
        with self.lock:
            now = time.monotonic()
            delay = self.last + self.gap - now
            if delay > 0:
                time.sleep(delay)
            self.last = time.monotonic()


class CollectWorker(QThread):
    progress = Signal(dict)
    result = Signal(dict)
    problem = Signal(str)

    def __init__(self, db, parent=None):
        super().__init__(parent)
        self.db = db
        self._cancel = threading.Event()

    def cancel(self):
        self._cancel.set()

    def run(self):
        started = now_ts()
        settings = self.db.get_all_settings()
        summary = {"started_at": started, "status": "ok", "fetched": 0, "new_count": 0, "filtered_count": 0, "duplicate_count": 0, "ignored_count": 0, "photos_added": 0, "members_updated": 0, "member_total": 0, "errors": [], "source_status": {}, "new_items": []}
        try:
            # 1) Official roster first, so member matching is up to date during this run.
            self.progress.emit({"stage": "official", "text": "正在同步官网成员资料…"})
            try:
                rows = fetch_official_members()
                if self._cancel.is_set():
                    return
                res = self.db.upsert_official_members(rows)
                summary["members_updated"] = res.get("added", 0) + res.get("updated", 0)
                summary["member_total"] = len(rows)
                self.db.set_source_status("official", "SNH48 GROUP 官网名册", "ok", f"已获取 {len(rows)} 位成员的公开资料", len(rows))
                summary["source_status"]["official"] = {"state": "ok", "count": len(rows)}
                self.progress.emit({"stage": "members", "text": f"官网名册已同步 · {len(rows)} 条记录"})
            except Exception as e:
                log.warning("official roster sync failed: %s", e)
                msg = str(e) or "官网名册暂时不可用"
                self.db.set_source_status("official", "SNH48 GROUP 官网名册", "error", msg, 0)
                summary["errors"].append("官网名册：" + msg)
                summary["source_status"]["official"] = {"state": "error", "message": msg}

            matcher = MemberMatcher(self.db.get_members(limit=5000))
            engine = FilterEngine(self.db.get_rules(), [a["account"] for a in self.db.get_blocked_accounts()])
            concurrency = max(1, min(4, int(settings.get("concurrency") or 3)))
            limiter = _RateLimiter(int(settings.get("rate_limit") or 36))
            queries = build_queries()
            bili_queries = build_bilibili_queries()
            feed_total = len(queries) + len(bili_queries)
            feed_done = 0
            platform_counts: dict[str, int] = {}
            platform_errors: dict[str, list[str]] = {}
            raw_items: list[dict] = []

            def run_query(spec):
                q, hint = spec
                if self._cancel.is_set():
                    return hint, [], ""
                limiter.wait()
                try:
                    return hint, fetch_bing_query(q, hint), ""
                except Exception as e:
                    return hint, [], str(e)

            # 2) Freshness-first direct Bilibili public video search. Unlike the
            # old Bing site: index (which surfaced years-old pages), this is
            # ordered by publish time and returns actual recent uploads.
            for q in bili_queries:
                if self._cancel.is_set():
                    break
                self.progress.emit({"stage": "feeds", "text": f"正在检索B站最新视频 · {q}", "done": feed_done, "total": feed_total})
                try:
                    bili_items = fetch_bilibili_search(q, page_size=20)
                except Exception as e:
                    bili_items = []
                    platform_errors.setdefault("bilibili", []).append(str(e))
                    log.warning("bilibili search failed for %s: %s", q, e)
                feed_done += 1
                platform_counts["bilibili"] = platform_counts.get("bilibili", 0) + len(bili_items)
                raw_items.extend(bili_items)
                self.progress.emit({"stage": "feeds", "text": f"资讯检索 {feed_done}/{feed_total} · 已获取 {len(raw_items)} 条", "done": feed_done, "total": feed_total})

            self.progress.emit({"stage": "feeds", "text": f"正在检索公开资讯 · {len(queries)} 个关键词", "done": feed_done, "total": feed_total})
            with ThreadPoolExecutor(max_workers=concurrency) as ex:
                futures = [ex.submit(run_query, spec) for spec in queries]
                for fut in as_completed(futures):
                    if self._cancel.is_set():
                        break
                    hint, items, err = fut.result()
                    feed_done += 1
                    platform_counts[hint] = platform_counts.get(hint, 0) + len(items)
                    if err:
                        platform_errors.setdefault(hint, []).append(err)
                    raw_items.extend(items)
                    self.progress.emit({"stage": "feeds", "text": f"资讯检索 {feed_done}/{feed_total} · 已获取 {len(raw_items)} 条", "done": feed_done, "total": feed_total})

            summary["fetched"] = len(raw_items)
            fetched_at = time.time()
            seen_urls, seen_titles = set(), set()
            fresh_for_images = []
            for raw in raw_items:
                if self._cancel.is_set():
                    break
                if not is_relevant(raw):
                    summary["ignored_count"] += 1
                    continue
                item = prepare_item(raw, matcher, fetched_at=fetched_at)
                if item["url_hash"] in seen_urls or item["title_hash"] in seen_titles:
                    summary["duplicate_count"] += 1
                    continue
                seen_urls.add(item["url_hash"])
                seen_titles.add(item["title_hash"])
                if self.db.news_exists(item["url_hash"], item["title_hash"]):
                    summary["duplicate_count"] += 1
                    continue
                match = engine.check(item)
                if match:
                    summary["filtered_count"] += 1
                    exists = self.db.one("SELECT 1 AS x FROM filtered_logs WHERE restored_at=0 AND (url_hash=? OR title_hash=?)", (item["url_hash"], item["title_hash"]))
                    if not exists:
                        self.db.log_filtered(item, match.rule_id, match.rule_name, match.reason)
                    continue
                nid = self.db.insert_news(item, item["relations"])
                if nid:
                    summary["new_count"] += 1
                    summary["new_items"].append({"id": nid, "title": item["title"], "platform": item["platform"]})
                    if not item.get("image_url"):
                        fresh_for_images.append((item, nid))
                    elif item.get("image_url"):
                        self.db.add_photo({"url": item["image_url"], "member_id": item["relations"][0]["member_id"] if item["relations"] else 0, "news_id": nid, "title": item["title"], "source": item.get("author") or item.get("platform_label") or "新闻配图", "source_url": item["url"], "published_at": item["published_at"]})
                        summary["photos_added"] += 1

            # 2) Best-effort OpenGraph image enrichment for a few recent new articles.
            if fresh_for_images and not self._cancel.is_set():
                fresh_for_images.sort(key=lambda x: x[0].get("published_at") or 0, reverse=True)
                picks = fresh_for_images[:4]
                self.progress.emit({"stage": "images", "text": "正在尝试获取文章配图…"})
                with ThreadPoolExecutor(max_workers=min(3, len(picks))) as ex:
                    futs = {ex.submit(extract_og_image, it["url"], 5.5): (it, nid) for it, nid in picks}
                    for fut in as_completed(futs):
                        it, nid = futs[fut]
                        try:
                            img = fut.result()
                        except Exception:
                            img = ""
                        if img and self._cancel.is_set() is False:
                            self.db.execute("UPDATE news SET image_url=? WHERE id=?", (img, nid))
                            pid = self.db.add_photo({"url": img, "member_id": it["relations"][0]["member_id"] if it["relations"] else 0, "news_id": nid, "title": it["title"], "source": it.get("author") or platform_label(it.get("platform")), "source_url": it["url"], "published_at": it["published_at"]})
                            if pid:
                                summary["photos_added"] += 1

            # 3) Persist honest per-platform status. Unavailable platforms are never fabricated.
            hint_meta = {
                # Query results are grouped under the "news" hint; the persisted
                # source row for them is keyed "bing".
                "news": ("必应新闻索引 · 综合资讯", "ok"),
                "bilibili": ("B站 · 公开视频搜索（最新发布）", "ok"),
                "weibo": ("微博 · 公开索引", "limited"),
                "douyin": ("抖音 · 公开索引", "limited"),
                "toutiao": ("今日头条 · 公开索引", "limited"),
            }
            if "news" not in platform_counts:
                platform_counts["news"] = 0
            for hint, (label, empty_state) in hint_meta.items():
                count = platform_counts.get(hint, 0)
                errs = platform_errors.get(hint, [])
                key = "bing" if hint == "news" else hint
                if count > 0:
                    state = "ok"
                    msg = (f"本次实时检索到 {count} 条按发布时间排序的视频候选" if hint == "bilibili"
                           else f"本次索引到 {count} 条候选（需经相关性与本地规则筛选）")
                elif errs:
                    state, msg = ("limited" if key != "bing" else "error"), "；".join(sorted(set(errs)))[:200]
                elif hint == "bilibili":
                    state, msg = "empty", "本次实时搜索未返回视频"
                elif hint != "news":
                    state, msg = empty_state, "本次公开索引未返回结果；平台直采需授权，未绕过访问限制"
                else:
                    state, msg = "empty", "本次未返回新的候选内容"
                self.db.set_source_status(key, label, state, msg, count)
                summary["source_status"][key] = {"state": state, "count": count, "message": msg}

            all_failed = (not platform_counts.get("news")) and bool(platform_errors.get("news")) and summary["source_status"].get("official", {}).get("state") == "error"
            finished = now_ts()
            summary["finished_at"] = finished
            summary["status"] = "error" if all_failed else ("partial" if summary["errors"] or any(v[1] == "error" for v in platform_errors.values()) else "ok")
            self.db.set_settings({"last_refresh": str(finished)})
            if not all_failed:
                self.db.set_setting("last_success", str(finished))
            summary["source_statuses"] = self.db.get_source_statuses()
            self.db.add_collection_log(summary)
            self.progress.emit({"stage": "done", "text": "采集完成"})
            self.result.emit(summary)
        except Exception as e:
            log.exception("Collection worker crashed")
            msg = "采集过程出现异常：" + str(e)[:200]
            summary["status"] = "error"
            summary["finished_at"] = now_ts()
            summary["errors"].append(msg)
            try:
                self.db.add_collection_log(summary)
                self.db.set_setting("last_refresh", str(summary["finished_at"]))
            except Exception:
                pass
            self.problem.emit(msg)


class LiveSearchWorker(QThread):
    """Search Bilibili on demand for the exact phrase typed in Hot News.

    Results are normalized, filtered and stored locally like any other item;
    existing records are never overwritten or deleted, so the next local search
    immediately includes the fresh uploads.
    """

    done = Signal(dict)

    def __init__(self, db, keyword: str, parent=None):
        super().__init__(parent)
        self.db = db
        self.keyword = (keyword or "").strip()[:60]
        self._cancel = threading.Event()

    def cancel(self):
        self._cancel.set()

    def run(self):
        started = time.monotonic()
        summary = {"ok": False, "keyword": self.keyword, "fetched": 0, "added": 0, "duplicates": 0, "filtered": 0}
        try:
            raw_items = fetch_bilibili_search(self.keyword, page_size=20)
            summary["fetched"] = len(raw_items)
            if raw_items and not self._cancel.is_set():
                matcher = MemberMatcher(self.db.get_members(limit=5000))
                engine = FilterEngine(self.db.get_rules(), [a["account"] for a in self.db.get_blocked_accounts()])
                chunks = [c for c in re.split(r"\s+", self.keyword.casefold()) if c]
                fetched_at = time.time()
                for raw in raw_items:
                    if self._cancel.is_set():
                        break
                    # For an explicit user query, require the phrase in the
                    # video title or uploader name. Tag-only matches are often
                    # group compilations unrelated to the searched person.
                    text = f"{raw.get('title', '')} {raw.get('author', '')}".casefold()
                    if not all(c in text for c in chunks):
                        continue
                    item = prepare_item(raw, matcher, fetched_at=fetched_at)
                    if self.db.news_exists(item["url_hash"], item["title_hash"]):
                        summary["duplicates"] += 1
                        continue
                    match = engine.check(item)
                    if match:
                        summary["filtered"] += 1
                        continue
                    nid = self.db.insert_news(item, item["relations"])
                    if nid:
                        summary["added"] += 1
                        if item.get("image_url"):
                            self.db.add_photo({"url": item["image_url"], "member_id": item["relations"][0]["member_id"] if item["relations"] else 0,
                                               "news_id": nid, "title": item["title"], "source": item.get("author") or "B站公开搜索",
                                               "source_url": item["url"], "published_at": item["published_at"]})
            summary["ok"] = True
        except Exception as e:
            log.warning("live Bilibili search failed for %s: %s", self.keyword, e)
            summary["error"] = str(e)[:160]
        summary["elapsed"] = round(time.monotonic() - started, 2)
        if not self._cancel.is_set():
            self.done.emit(summary)


class AITestWorker(QThread):
    done = Signal(dict)

    def __init__(self, base_url: str, api_key: str, model: str, parent=None):
        super().__init__(parent)
        self.base_url, self.api_key, self.model = base_url, api_key, model

    def run(self):
        try:
            res = chat_completion(self.base_url, self.api_key, self.model, [{"role": "user", "content": "请只回复：连接成功"}], temperature=0.0, max_tokens=16, timeout=30)
            self.done.emit({"ok": True, "message": f"连接成功 · 模型 {res.get('model') or self.model} 已响应"})
        except AIError as e:
            self.done.emit({"ok": False, "kind": e.kind, "message": e.message, "detail": redact_secret(e.detail, self.api_key)})
        except Exception as e:
            log.exception("AI test failed")
            self.done.emit({"ok": False, "kind": "unknown", "message": "连接测试失败，请稍后重试。", "detail": redact_secret(str(e), self.api_key)[:200]})


class AIGenerateWorker(QThread):
    done = Signal(dict)

    def __init__(self, db, provider: str, model: str, config: dict, key_plain: str, template: str, member_names: list[str], materials: list[dict], member_map: dict, member_ids: list[int], parent=None):
        super().__init__(parent)
        self.db = db
        self.provider = provider
        self.model = model
        self.config = config
        self.key_plain = key_plain
        self.template = template
        self.member_names = member_names
        self.materials = materials
        self.member_map = member_map
        self.member_ids = member_ids

    def run(self):
        try:
            temp = float(self.config.get("temperature", 0.7))
            max_words = int(self.config.get("max_words", 900))
            messages = build_news_messages(self.template, self.member_names, self.materials, self.member_map)
            max_tokens = max(500, min(6000, int(max_words * 1.9) + 350))
            t0 = time.monotonic()
            res = chat_completion(self.config.get("base_url", ""), self.key_plain, self.model, messages, temperature=temp, max_tokens=max_tokens, timeout=90)
            article = parse_article(res.get("content", ""))
            elapsed = round(time.monotonic() - t0, 1)
            gen_id = self.db.save_generation(article["title"], article["body"], self.provider, res.get("model") or self.model, [int(n["id"]) for n in self.materials], self.member_ids)
            self.done.emit({"ok": True, "id": gen_id, "title": article["title"], "body": article["body"], "provider": self.provider, "model": res.get("model") or self.model, "elapsed": elapsed, "usage": res.get("usage") or {}, "created_at": now_ts()})
        except AIError as e:
            self.done.emit({"ok": False, "kind": e.kind, "message": e.message, "detail": redact_secret(e.detail, self.key_plain)})
        except Exception as e:
            log.exception("AI generation failed")
            self.done.emit({"ok": False, "kind": "unknown", "message": "生成过程出现未知错误，请稍后重试。", "detail": redact_secret(str(e), self.key_plain)[:200]})


class PhotoDownloadWorker(QThread):
    progress = Signal(dict)
    done = Signal(dict)

    def __init__(self, db, photos: list[dict], parent=None):
        super().__init__(parent)
        self.db = db
        self.photos = photos

    def _load_bytes(self, photo: dict) -> tuple[bytes | None, str]:
        cached = photo.get("cached_path") or ""
        if cached.startswith("asset://"):
            p = assets_dir() / cached[len("asset://"):]
            if p.exists():
                return p.read_bytes(), "asset"
            return None, "内置图片文件缺失"
        if cached and os.path.isabs(cached) and Path(cached).exists():
            try:
                return Path(cached).read_bytes(), "file"
            except OSError:
                pass
        from .config import data_dir
        cache = data_dir() / "cache" / "images" / (sha1(photo.get("url") or "") + ".bin")
        if cache.exists():
            try:
                return cache.read_bytes(), "cache"
            except OSError:
                pass
        url = photo.get("url") or ""
        try:
            headers = dict(HEADERS)
            headers["Referer"] = "https://www.bilibili.com/" if any(h in url for h in ("hdslb.com", "bilibili.com")) else url
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = resp.read(16_000_000)
                ctype = resp.headers.get("Content-Type", "")
            if not data:
                return None, "服务器返回空内容"
            return data, ctype
        except urllib.error.HTTPError as e:
            return None, f"HTTP {e.code}"
        except Exception as e:
            return None, f"下载失败（{str(e)[:60]}）"

    @staticmethod
    def _ext(data: bytes, url: str, ctype: str) -> str:
        if data[:3] == b"\xff\xd8\xff":
            return ".jpg"
        if data[:8] == b"\x89PNG\r\n\x1a\n":
            return ".png"
        if data[:6] in (b"GIF87a", b"GIF89a"):
            return ".gif"
        if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            return ".webp"
        path = urllib.parse.urlparse(url).path.lower()
        for ext in (".jpg", ".jpeg", ".png", ".webp", ".gif"):
            if path.endswith(ext):
                return ".jpg" if ext == ".jpeg" else ext
        ctype = (ctype or "").split(";")[0].strip().lower()
        return {"image/png": ".png", "image/webp": ".webp", "image/gif": ".gif", "image/jpeg": ".jpg"}.get(ctype, ".jpg")

    def run(self):
        settings = self.db.get_all_settings()
        root = Path(settings.get("download_dir") or "").expanduser()
        pattern = settings.get("naming_pattern") or "{member}/{date}_{source}_{id}"
        summary = {"saved": 0, "failed": 0, "total": len(self.photos), "files": [], "errors": [], "dir": str(root)}
        try:
            root.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            self.done.emit({**summary, "failed": len(self.photos), "errors": [f"无法创建下载目录：{e}"]})
            return
        for idx, photo in enumerate(self.photos, 1):
            data, tag = self._load_bytes(photo)
            if not data:
                summary["failed"] += 1
                summary["errors"].append(f"{photo.get('title', '图片')[:24]}：{tag}")
                self.progress.emit({"done": idx, "total": len(self.photos)})
                continue
            dt = datetime.fromtimestamp(int(photo.get("published_at") or now_ts()))
            tokens = {
                "{member}": safe_filename(photo.get("member_name") or "未关联成员", 30),
                "{date}": dt.strftime("%Y%m%d"),
                "{source}": safe_filename(photo.get("source") or "未知来源", 24),
                "{id}": str(photo.get("id") or idx),
                "{title}": safe_filename(photo.get("title") or "image", 40),
            }
            rel = pattern
            for k, v in tokens.items():
                rel = rel.replace(k, v)
            rel = rel.replace("\\", "/")
            parts = [safe_filename(p, 60) for p in rel.split("/") if p.strip() not in ("", ".", "..")]
            if not parts:
                parts = [f"image_{photo.get('id') or idx}"]
            ext = self._ext(data, photo.get("url") or "", tag)
            dest = root.joinpath(*parts).with_suffix(ext)
            dest.parent.mkdir(parents=True, exist_ok=True)
            counter = 2
            while dest.exists():
                dest = dest.with_name(f"{dest.stem}_{counter}{dest.suffix}")
                counter += 1
            try:
                dest.write_bytes(data)
                summary["saved"] += 1
                summary["files"].append(str(dest))
            except OSError as e:
                summary["failed"] += 1
                summary["errors"].append(f"写入失败：{e}")
            self.progress.emit({"done": idx, "total": len(self.photos)})
        self.done.emit(summary)
