"""Public, non-authenticated collectors: official roster, news index and Bilibili."""
from __future__ import annotations

import hashlib
import html
import http.cookiejar
import json
import math
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime
from email.utils import parsedate_to_datetime

from .config import platform_label
from .formatting import clean_inline, normalize_title, normalize_url, now_ts, sha1, strip_html, truncate
from .member_utils import avatar_urls, split_aliases

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36 SibaNewsDesk/1.0"
HEADERS = {"User-Agent": UA, "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.6"}
OFFICIAL_MEMBERS_URL = "https://h5.48.cn/resource/json/allmembers_0.jsonp?callback=get_members_success"
BING_RSS = "https://www.bing.com/news/search?q={q}&format=rss"
BILIBILI_HOME = "https://www.bilibili.com/"
BILIBILI_NAV = "https://api.bilibili.com/x/web-interface/nav"
BILIBILI_SEARCH = "https://api.bilibili.com/x/web-interface/wbi/search/type"
# Official Bilibili WBI mixin-key permutation table.
WBI_MIXIN_TABLE = (
    46, 47, 18, 2, 53, 8, 23, 32, 15, 50, 10, 31, 58, 3, 45, 35,
    27, 43, 5, 49, 33, 9, 42, 19, 29, 28, 14, 39, 12, 38, 41, 13,
    37, 48, 7, 16, 24, 55, 40, 61, 26, 17, 0, 1, 60, 51, 30, 4,
    22, 25, 54, 21, 56, 59, 6, 63, 57, 62, 11, 36, 20, 34, 44, 52,
)


class CollectError(Exception):
    pass


def http_get(url: str, timeout: float = 18, max_bytes: int = 4_000_000) -> tuple[bytes, str]:
    req = urllib.request.Request(url, headers=HEADERS)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read(max_bytes + 1)
            if len(raw) > max_bytes:
                raw = raw[:max_bytes]
            ctype = resp.headers.get("Content-Type", "")
            return raw, ctype
    except urllib.error.HTTPError as e:
        raise CollectError(f"HTTP {e.code}") from e
    except urllib.error.URLError as e:
        raise CollectError(f"网络不可达或超时（{getattr(e, 'reason', e)}）") from e
    except TimeoutError as e:
        raise CollectError("请求超时") from e


def fetch_official_members(timeout: float = 25) -> list[dict]:
    raw, _ = http_get(OFFICIAL_MEMBERS_URL, timeout=timeout, max_bytes=8_000_000)
    text = raw.decode("utf-8", "replace").strip()
    start, end = text.find("("), text.rfind(")")
    if start < 0 or end <= start:
        raise CollectError("官方名册返回格式异常")
    try:
        obj = json.loads(text[start + 1:end])
        rows = obj.get("rows")
        if not isinstance(rows, list):
            raise CollectError("官方名册缺少 rows")
        return rows
    except json.JSONDecodeError as e:
        raise CollectError("官方名册 JSON 解析失败") from e


def domain_platform(url: str) -> str:
    try:
        host = (urllib.parse.urlparse(url).hostname or "").lower()
    except Exception:
        host = ""
    if "bilibili.com" in host or host == "b23.tv":
        return "bilibili"
    if "douyin.com" in host or "iesdouyin.com" in host:
        return "douyin"
    if "toutiao.com" in host or "toutiaocdn.com" in host or "toutiaoimg.com" in host:
        return "toutiao"
    if "weibo.com" in host or "weibo.cn" in host:
        return "weibo"
    return "news"


def decode_bing_link(link: str) -> str:
    link = html.unescape(link or "").strip()
    try:
        p = urllib.parse.urlparse(link)
        if "bing.com" in (p.netloc or "").lower():
            qs = urllib.parse.parse_qs(p.query)
            if "url" in qs and qs["url"]:
                return html.unescape(qs["url"][0])
    except Exception:
        pass
    return link


def parse_rss(xml_text: str, query: str = "", platform_hint: str = "") -> list[dict]:
    """Parse an RSS 2.0/News feed. Kept pure & fixture-testable."""
    items: list[dict] = []
    try:
        root = ET.fromstring(xml_text.encode("utf-8") if isinstance(xml_text, str) else xml_text)
    except ET.ParseError as e:
        raise CollectError(f"RSS 解析失败：{e}") from e
    for node in root.iter():
        if node.tag.split("}")[-1].lower() != "item":
            continue
        fields: dict[str, str] = {}
        media: list[str] = []
        for ch in list(node):
            tag = ch.tag.split("}")[-1].lower()
            if tag in {"title", "link", "description", "pubdate", "source", "author", "guid", "comments"}:
                fields.setdefault(tag, (ch.text or "").strip())
            elif tag in {"content", "thumbnail", "enclosure"}:
                u = ch.attrib.get("url") or ""
                if u and (tag != "content" or (ch.attrib.get("type") or "").startswith("image") or (ch.attrib.get("medium") or "") == "image"):
                    media.append(u)
            if ch.tag.endswith("}Source"):
                fields["source"] = (ch.text or "").strip()
        title = clean_inline(fields.get("title", ""))
        raw_link = fields.get("link", "") or html.unescape(fields.get("guid", ""))
        link = normalize_url(decode_bing_link(raw_link))
        if not title or not link.startswith(("http://", "https://")):
            continue
        description = truncate(clean_inline(fields.get("description", "")), 180)
        try:
            pub = parsedate_to_datetime(fields.get("pubdate", ""))
            pub_ts = int(pub.timestamp())
        except Exception:
            pub_ts = now_ts()
        platform = platform_hint if platform_hint and platform_hint != "news" else domain_platform(link)
        outlet = clean_inline(fields.get("source", ""))
        if not outlet:
            try:
                outlet = (urllib.parse.urlparse(link).hostname or "").removeprefix("www.")
            except Exception:
                outlet = ""
        image = normalize_url(media[0]) if media else ""
        items.append({
            "title": title,
            "url": link,
            "summary": description,
            "raw_description": fields.get("description", ""),
            "published_at": pub_ts,
            "author": outlet,
            "platform": platform,
            "platform_hint": platform_hint,
            "source_name": f"必应新闻索引 · 检索「{query}」" if query else "必应新闻索引",
            "query": query,
            "image_url": image,
            "fetched_at": now_ts(),
            "engagement": {},
        })
    return items


RELEVANCE_RE = re.compile(r"(?i)(snh48|gnz48|bej48|ckg48|cgt48|shy48|snh\s?group|snh\s?48|丝芭|塞纳河|48group|48\s?group|鞠婧祎|李艺彤|袁一琦|许杨玉琢|郑丹妮|王奕|周诗雨|沈梦瑶|段艺璇|柏欣妤|杨冰怡|黄宣绮|王睿琦|由淼|曾艾佳|谭思慧)")


def is_relevant(item: dict) -> bool:
    text = f"{item.get('title', '')} {item.get('summary', '')} {item.get('tags', '')}"
    return bool(RELEVANCE_RE.search(text))


def build_queries(year: int | None = None) -> list[tuple[str, str]]:
    year = year or datetime.now().year
    return [
        ("丝芭传媒", "news"),
        (f"SNH48 {year}", "news"),
        ("SNH48 公演", "news"),
        ("SNH48 总选", "news"),
        ("SNH48 新歌", "news"),
        ("GNZ48", "news"),
        ("BEJ48", "news"),
        ("CKG48", "news"),
        ("CGT48", "news"),
    ]


def build_bilibili_queries() -> list[str]:
    """Freshness-first public Bilibili video searches used on every sync."""
    return ["SNH48", "SNH48 公演", "SNH48 总选", "GNZ48", "BEJ48", "CKG48", "CGT48", "丝芭传媒"]


def _wbi_mixin_key(img_url: str, sub_url: str) -> str:
    def key_part(value: str) -> str:
        return str(value or "").rsplit("/", 1)[-1].split(".", 1)[0]
    raw = key_part(img_url) + key_part(sub_url)
    if len(raw) < 64:
        raise CollectError("B站搜索签名参数异常")
    return "".join(raw[i] for i in WBI_MIXIN_TABLE if i < len(raw))[:32]


class BilibiliClient:
    """Anonymous, public Bilibili video search ordered by publish time.

    Bilibili's web search endpoint requires a browser cookie plus WBI request
    signing. The cookie is the ordinary anonymous visitor id issued by the home
    page (no login, no credential); a persistent HTTP cookie jar is therefore
    sufficient. Requests are serialized to stay polite to the public endpoint.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._opener = None
        self._mixin_key = ""
        self._key_time = 0.0

    def _headers(self, referer: str = BILIBILI_HOME) -> dict:
        return {"User-Agent": HEADERS["User-Agent"], "Accept-Language": HEADERS["Accept-Language"],
                "Referer": referer, "Accept": "application/json, text/plain, */*"}

    def _get(self, url: str, referer: str = BILIBILI_HOME, timeout: float = 18) -> str:
        req = urllib.request.Request(url, headers=self._headers(referer))
        try:
            with self._opener.open(req, timeout=timeout) as resp:
                return resp.read(4_000_000).decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            raise CollectError(f"B站 HTTP {e.code}") from e
        except urllib.error.URLError as e:
            raise CollectError(f"B站网络不可达或超时（{getattr(e, 'reason', e)}）") from e
        except TimeoutError as e:
            raise CollectError("B站请求超时") from e

    def _ensure_session(self):
        if self._opener is None:
            self._opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
            self._get(BILIBILI_HOME)
        if not self._mixin_key or time.time() - self._key_time > 6 * 3600:
            try:
                obj = json.loads(self._get(BILIBILI_NAV))
                wbi = ((obj.get("data") or {}).get("wbi_img") or {})
                self._mixin_key = _wbi_mixin_key(wbi.get("img_url") or "", wbi.get("sub_url") or "")
                self._key_time = time.time()
            except (ValueError, KeyError) as e:
                raise CollectError("B站搜索签名参数解析失败") from e

    def _query(self, keyword: str, page: int, page_size: int, timeout: float) -> dict:
        params = {"search_type": "video", "keyword": keyword, "page": page, "page_size": page_size,
                  "order": "pubdate", "platform": "pc", "web_location": "1430654", "wts": int(time.time())}
        clean = {k: re.sub(r"[!'()*]", "", str(v)) for k, v in sorted(params.items())}
        clean["w_rid"] = hashlib.md5((urllib.parse.urlencode(clean) + self._mixin_key).encode("utf-8")).hexdigest()
        url = BILIBILI_SEARCH + "?" + urllib.parse.urlencode(clean)
        text = self._get(url, "https://search.bilibili.com/all?keyword=" + urllib.parse.quote(keyword), timeout)
        try:
            obj = json.loads(text)
        except ValueError as e:
            raise CollectError("B站搜索返回内容无法解析") from e
        if obj.get("code") != 0:
            raise CollectError(f"B站搜索暂不可用（{obj.get('message') or obj.get('code')}）")
        return obj.get("data") or {}

    def search(self, keyword: str, page_size: int = 20, timeout: float = 18) -> list[dict]:
        keyword = (keyword or "").strip()[:60]
        if not keyword:
            return []
        with self._lock:
            last_err = None
            for attempt in range(2):
                try:
                    self._ensure_session()
                    data = self._query(keyword, 1, max(1, min(50, int(page_size))), timeout)
                    return parse_bilibili_search(data, keyword)
                except CollectError as e:
                    last_err = e
                    # A rotated signing key or expired anonymous cookie is worth
                    # exactly one clean-session retry; network errors are not.
                    if attempt == 0 and ("签名" in str(e) or "暂不可用" in str(e)):
                        self._opener = None
                        self._mixin_key = ""
                        continue
                    break
            raise last_err or CollectError("B站搜索暂不可用")


_bilibili_client = BilibiliClient()


def parse_bilibili_search(data: dict, keyword: str) -> list[dict]:
    """Convert Bilibili video search rows into the app's raw news-item shape."""
    items: list[dict] = []
    now = int(time.time())
    for row in data.get("result") or []:
        if not isinstance(row, dict) or str(row.get("type") or "video") != "video":
            continue
        title = clean_inline(str(row.get("title") or ""))
        bvid = str(row.get("bvid") or "").strip()
        link = f"https://www.bilibili.com/video/{bvid}" if bvid else str(row.get("arcurl") or "")
        if not title or not link.startswith(("http://", "https://")):
            continue
        author = clean_inline(str(row.get("author") or ""))
        tags = str(row.get("tag") or "").strip()
        tag_text = " · ".join(t.strip() for t in re.split(r"[,，]", tags) if t.strip())[:120]
        desc = clean_inline(str(row.get("description") or ""))
        if desc in {"", "-"}:
            desc = ""
        extra = " · ".join(x for x in [clean_inline(str(row.get("typename") or "")), f"UP主 {author}" if author else "", f"标签 {tag_text}" if tag_text else ""] if x)
        summary = " · ".join(x for x in [desc, extra] if x)
        image = str(row.get("pic") or "").strip()
        if image.startswith("//"):
            image = "https:" + image
        try:
            published = int(row.get("pubdate") or now)
        except (TypeError, ValueError):
            published = now
        engagement = {}
        for src, dst in (("play", "view"), ("like", "like"), ("video_review", "comment")):
            try:
                engagement[dst] = max(0, int(row.get(src) or 0))
            except (TypeError, ValueError):
                pass
        items.append({"title": title, "url": normalize_url(link), "summary": summary[:600], "raw_description": desc,
                      "published_at": published, "author": author, "platform": "bilibili", "platform_hint": "bilibili",
                      "source_name": f"B站公开搜索 · 检索「{keyword}」", "query": keyword, "image_url": normalize_url(image) if image else "",
                      "fetched_at": now, "engagement": engagement, "tags": tags, "collector": "bilibili",
                      "duration": str(row.get("duration") or ""), "typename": str(row.get("typename") or "")})
    return items


def fetch_bilibili_search(keyword: str, page_size: int = 20, timeout: float = 18) -> list[dict]:
    return _bilibili_client.search(keyword, page_size=page_size, timeout=timeout)


def fetch_bing_query(query: str, platform_hint: str = "news", timeout: float = 18) -> list[dict]:
    url = BING_RSS.format(q=urllib.parse.quote_plus(query))
    raw, _ = http_get(url, timeout=timeout, max_bytes=3_000_000)
    text = raw.decode("utf-8", "replace")
    items = parse_rss(text, query=query, platform_hint=platform_hint)
    for it in items:
        # Site-limited feeds define the target platform even if a redirect slipped through.
        if platform_hint and platform_hint != "news":
            it["platform"] = platform_hint
    return items


def extract_og_image(article_url: str, timeout: float = 6) -> str:
    """Best-effort fetch of an article's OpenGraph image; never raises."""
    if not article_url or "bing.com/news/apiclick" in article_url:
        return ""
    try:
        raw, ctype = http_get(article_url, timeout=timeout, max_bytes=450_000)
        if ctype and not any(x in ctype.lower() for x in ("html", "text", "xml")):
            return ""
        text = raw.decode("utf-8", "replace")
        patterns = [
            r'<meta[^>]+(?:property|name)=["\'](?:og:image(?::secure_url)?|twitter:image)["\'][^>]+content=["\']([^"\']+)["\']',
            r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name)=["\'](?:og:image(?::secure_url)?|twitter:image)["\']',
        ]
        for pat in patterns:
            m = re.search(pat, text, re.I)
            if m:
                img = html.unescape(m.group(1)).strip()
                if img.startswith("//"):
                    img = "https:" + img
                elif img.startswith("/"):
                    img = urllib.parse.urljoin(article_url, img)
                if img.startswith("http"):
                    return normalize_url(img)
    except Exception:
        return ""
    return ""


class MemberMatcher:
    def __init__(self, members: list[dict]):
        self.members = members
        self.by_name: dict[str, list[dict]] = {}
        self.aliases: list[tuple[str, dict]] = []
        for m in members:
            name = (m.get("name") or "").strip()
            if len(name) >= 2:
                self.by_name.setdefault(name, []).append(m)
            official_nick = (m.get("nickname") or "").strip()
            for a in split_aliases(m.get("aliases") if m.get("aliases") is not None else official_nick):
                if len(a) >= 2 and a != name and not re.fullmatch(r"[a-zA-Z0-9]{1,3}", a) and a not in {"SNH48", "GNZ48", "BEJ48"}:
                    self.aliases.append((a, m))
        # Longest names first to avoid matching inside a longer stage name twice.
        self.names_sorted = sorted(self.by_name.keys(), key=len, reverse=True)
        self.aliases.sort(key=lambda x: len(x[0]), reverse=True)

    def match(self, item: dict) -> list[dict]:
        text = f"{item.get('title', '')} {item.get('summary', '')}"
        low = text.lower()
        rel: dict[int, dict] = {}
        for name in self.names_sorted:
            if name in text:
                ms = self.by_name[name]
                amb = len(ms) > 1
                for m in ms:
                    rel[m["id"]] = {"member_id": m["id"], "confidence": 0.62 if amb else 0.94, "method": "同名待确认" if amb else "姓名匹配", "ambiguous": amb}
        if any(t in low for t in ("snh", "gnz", "bej", "ckg", "cgt", "丝芭", "塞纳河", "48")):
            for alias, m in self.aliases:
                if m["id"] in rel:
                    continue
                if alias in text:
                    rel[m["id"]] = {"member_id": m["id"], "confidence": 0.66, "method": "昵称匹配", "ambiguous": False}
        return sorted(rel.values(), key=lambda r: (-r["confidence"], r["member_id"]))


def score_heat(item: dict, relations: list[dict], fetched_at: float | None = None) -> float:
    now = fetched_at or time.time()
    pub = float(item.get("published_at") or now)
    age_h = max(0.0, (now - pub) / 3600.0)
    freshness = 58.0 * math.exp(-age_h / 52.0)
    # An old item should not ride on a generic query merely because it was just indexed.
    if age_h > 24 * 180:
        freshness *= 0.08
    if age_h > 24 * 365:
        freshness *= 0.25
    platform_weight = {"bilibili": 4.0, "weibo": 3.5, "toutiao": 3.5, "douyin": 4.0}.get(item.get("platform"), 3.0)
    # Related-member boosts fade for archive material, so old stage records cannot outrank today's reporting.
    member_score = min(14.0, sum(3.5 if not r.get("ambiguous") else 1.5 for r in relations)) * math.exp(-age_h / (24 * 150))
    eng = item.get("engagement") or {}
    engagement = 0.0
    for k, cap, mult in (("hot", 20.0, 0.5), ("comment", 12.0, 0.8), ("view", 16.0, 0.2), ("like", 14.0, 1.2)):
        try:
            v = float(eng.get(k) or 0)
            if v > 0:
                engagement += min(cap, math.log1p(v) * mult)
        except Exception:
            pass
    title = item.get("title") or ""
    quality = 0.0
    if len(title) >= 8:
        quality += 2.0
    if len(item.get("summary") or "") >= 30:
        quality += 2.0
    return round(min(100.0, 8.0 + freshness + platform_weight + member_score + engagement + quality), 2)


def prepare_item(raw: dict, matcher: MemberMatcher, fetched_at: float | None = None) -> dict:
    ts = fetched_at or time.time()
    item = dict(raw)
    item["title"] = clean_inline(item.get("title") or "")
    item["summary"] = truncate(clean_inline(item.get("summary") or ""), 210)
    item["url"] = normalize_url(item.get("url") or "")
    item["url_hash"] = sha1(item["url"])
    item["title_hash"] = sha1(normalize_title(item["title"]))
    item.setdefault("published_at", int(ts))
    item["fetched_at"] = int(item.get("fetched_at") or ts)
    item.setdefault("author", "")
    item.setdefault("platform", domain_platform(item["url"]))
    item.setdefault("source_name", "")
    item.setdefault("image_url", "")
    item.setdefault("engagement", {})
    item["platform_label"] = platform_label(item["platform"])
    rels = matcher.match(item)
    item["relations"] = rels
    item["heat"] = score_heat(item, rels, ts)
    return item


def extract_author_from_official_member(row: dict) -> str:
    return clean_inline(row.get("nickname") or "")
