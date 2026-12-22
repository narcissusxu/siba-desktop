"""Public, non-authenticated collectors: official roster, public news/note indexes and Bilibili."""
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
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser

from .config import platform_label
from .formatting import clean_inline, normalize_title, normalize_url, now_ts, sha1, strip_html, truncate
from .member_utils import avatar_urls, split_aliases

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36 SibaNewsDesk/1.0"
HEADERS = {"User-Agent": UA, "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.6"}
OFFICIAL_MEMBERS_URL = "https://h5.48.cn/resource/json/allmembers_0.jsonp?callback=get_members_success"
BING_RSS = "https://www.bing.com/news/search?q={q}&format=rss"
NEWS360_SEARCH = "https://news.so.com/ns?q={q}&rank=pdate&src=srp&pn=1"
SO360_WEB_SEARCH = "https://www.so.com/s?q={q}"
# One conservative public-index query. Xiaohongshu has no anonymous full-search API;
# this discovers a few public notes without logging in or bypassing any restriction.
XHS_INDEX_QUERY = "site:xiaohongshu.com SNH48"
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


class SourceLimited(CollectError):
    """The upstream public index served a rate-limit / access-warning page."""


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
            # A success envelope with an empty result list can be a transient
            # search-session artifact rather than a genuine zero-hit query.
            # This is observable on short, curated CP phrases: the same public
            # query succeeds immediately with a fresh anonymous visitor
            # session.  Retry empty envelopes only, discarding that anonymous
            # session between attempts; never invent results or bypass any
            # access control.  Errors still follow the signing-key retry rule.
            max_attempts = 3
            for attempt in range(max_attempts):
                try:
                    self._ensure_session()
                    data = self._query(keyword, 1, max(1, min(50, int(page_size))), timeout)
                    items = parse_bilibili_search(data, keyword)
                    if items or attempt == max_attempts - 1:
                        return items
                    self._opener = None
                    self._mixin_key = ""
                    self._key_time = 0.0
                    time.sleep(0.35 * (attempt + 1))
                except CollectError as e:
                    last_err = e
                    # A rotated signing key or expired anonymous cookie is worth
                    # one clean-session retry; network errors are not.
                    if attempt == 0 and ("签名" in str(e) or "暂不可用" in str(e)):
                        self._opener = None
                        self._mixin_key = ""
                        self._key_time = 0.0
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
    """Legacy Bing RSS adapter kept for API compatibility only.

    Bing News started redirecting this endpoint to web results. The collector
    worker no longer calls it: real reporting now comes from 360 News and Bilibili.
    """
    url = BING_RSS.format(q=urllib.parse.quote_plus(query))
    raw, _ = http_get(url, timeout=timeout, max_bytes=3_000_000)
    text = raw.decode("utf-8", "replace")
    items = parse_rss(text, query=query, platform_hint=platform_hint)
    for it in items:
        # Site-limited feeds define the target platform even if a redirect slipped through.
        if platform_hint and platform_hint != "news":
            it["platform"] = platform_hint
    return items


# ---------------------------------------------------------------- 360 public indexes
class _So360ListParser(HTMLParser):
    """Small, dependency-free parser for so.com result lists (news and web).

    It keeps only fields needed by the app.  For a news ``li.res-list`` the
    canonical URL is ``data-url``; for the general web index it is the
    ``data-mdurl`` attribute on the title anchor.  Nested ``li`` elements are
    counted so image galleries cannot end an item early.
    """

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.items: list[dict] = []
        self._item: dict | None = None
        self._depth = 0
        self._in_h3 = False
        self._cap: dict | None = None

    def _begin(self, name: str, tag: str):
        if self._cap is None:
            self._cap = {"name": name, "tag": tag, "parts": []}

    def _end(self):
        if self._cap is None or self._item is None:
            self._cap = None
            return
        name, text = self._cap["name"], "".join(self._cap["parts"])
        self._item["fields"].setdefault(name, text)
        self._cap = None

    def handle_starttag(self, tag, attrs):
        attrs = {str(k).lower(): (v or "") for k, v in attrs}
        classes = set(attrs.get("class", "").split())
        tag = tag.lower()
        if tag == "li":
            if self._item is not None:
                self._depth += 1
            elif "res-list" in classes:
                self._item = {"attrs": attrs, "fields": {}, "image": "", "anchor_title": ""}
                self._depth = 1
            return
        if self._item is None:
            return
        if tag == "a":
            if attrs.get("data-mdurl") and not self._item["attrs"].get("data-mdurl"):
                self._item["attrs"]["data-mdurl"] = attrs["data-mdurl"]
            if attrs.get("title") and not self._item["anchor_title"]:
                self._item["anchor_title"] = attrs["title"]
            if self._in_h3:
                self._begin("title_text", "h3")
        elif tag == "h3" and "res-title" in classes:
            self._in_h3 = True
            self._begin("title_text", "h3")
        elif tag == "p":
            if "summary" in classes or "res-comm-con" in classes:
                self._begin("summary", "p")
            elif "res-desc" in classes:
                self._begin("res_desc", "p")
        elif tag == "cite" and "sitename" in classes:
            self._begin("sitename", "cite")
        elif tag == "span" and "time" in classes:
            self._begin("time", "span")
        elif tag == "img" and not self._item["image"]:
            src = attrs.get("src") or attrs.get("data-src") or ""
            if src.startswith("//"):
                src = "https:" + src
            if src.startswith(("http://", "https://")) and (
                "g-img" in classes or "g-figure" in attrs.get("class", "").lower()
            ):
                self._item["image"] = src

    def handle_data(self, data):
        if self._cap is not None and self._item is not None:
            self._cap["parts"].append(data)

    def handle_endtag(self, tag):
        tag = tag.lower()
        if self._item is None:
            return
        if self._cap is not None and tag == self._cap["tag"]:
            self._end()
        if tag == "h3":
            self._in_h3 = False
        elif tag == "li":
            self._depth -= 1
            if self._depth <= 0:
                self.items.append(self._item)
                self._item = None
                self._depth = 0
                self._in_h3 = False
                self._cap = None


def parse_so360_list(page_html: str) -> list[dict]:
    """Pure parser shared by 360 News and its general web index."""
    parser = _So360ListParser()
    try:
        parser.feed(str(page_html or ""))
        parser.close()
    except Exception as e:
        raise CollectError(f"360 公开索引 HTML 解析失败：{e}") from e
    return parser.items


def _looks_like_so360_block(page_html: str) -> bool:
    head = str(page_html or "")[:12000]
    if "访问异常页面" in head or "访问异常" in head and "so.com" in head:
        return True
    # The throttled page is a tiny standalone warning document, unlike result pages.
    return len(head) < 3000 and "<li" not in head and ("异常" in head or "验证" in head)


def _upgrade_360_thumb(url: str) -> str:
    url = normalize_url(url or "")
    if not url:
        return ""
    # 360 serves the same cached thumbnail at several fixed renditions.
    return re.sub(r"/dmfd/\d+_\d+_/", "/dmfd/492_328_/", url, count=1)


def parse_360_time(text: str, now: float | None = None) -> int:
    """Resolve 360's absolute/relative Chinese timestamps to a unix timestamp.

    Unknown or empty values return 0 instead of pretending the article is new.
    """
    raw = re.sub(r"\s+", " ", clean_inline(text or "")).strip()
    if not raw:
        return 0
    now_ts_value = float(now if now is not None else time.time())
    now_dt = datetime.fromtimestamp(now_ts_value)
    if raw in {"刚刚", "刚才", "此刻"}:
        return int(now_ts_value)
    m = re.search(r"(\d+)\s*(秒|分钟|小时|天|周)前", raw)
    if m:
        n = int(m.group(1))
        unit = {"秒": 1, "分钟": 60, "小时": 3600, "天": 86400, "周": 604800}[m.group(2)]
        return int(now_ts_value - n * unit)
    if raw.startswith("昨天") or raw.startswith("前天"):
        day_offset = 1 if raw.startswith("昨天") else 2
        hm = re.search(r"(\d{1,2}):(\d{2})", raw)
        if hm:
            dt = (now_dt - timedelta(days=day_offset)).replace(
                hour=min(23, int(hm.group(1))), minute=min(59, int(hm.group(2))), second=0, microsecond=0
            )
            return int(dt.timestamp())
        return int(now_ts_value - day_offset * 86400)
    hm_today = re.search(r"(?:今天|今日)\s*(\d{1,2}):(\d{2})", raw)
    if hm_today:
        dt = now_dt.replace(hour=min(23, int(hm_today.group(1))), minute=min(59, int(hm_today.group(2))), second=0, microsecond=0)
        return int(dt.timestamp())
    m = re.search(r"(\d{4})\s*[年\-/.]\s*(\d{1,2})\s*[月\-/.]\s*(\d{1,2})\s*日?(?:\s*(\d{1,2}):(\d{2}))?", raw)
    if not m:
        m2 = re.search(r"(?<!\d)(\d{1,2})[-/](\d{1,2})\s+(\d{1,2}):(\d{2})", raw)
        if m2:
            try:
                dt = datetime(now_dt.year, int(m2.group(1)), int(m2.group(2)), int(m2.group(3)), int(m2.group(4)))
            except ValueError:
                return 0
            if dt.timestamp() > now_ts_value + 86400:
                try:
                    dt = dt.replace(year=dt.year - 1)
                except ValueError:
                    return 0
            return int(dt.timestamp())
        return 0
    try:
        dt = datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4) or 0), int(m.group(5) or 0))
    except ValueError:
        return 0
    return int(dt.timestamp())


def parse_news360(page_html: str, query: str = "", fetched_at: float | None = None) -> list[dict]:
    """Parse 360 News results into the app's raw news-item shape."""
    now = now_ts() if fetched_at is None else int(fetched_at)
    items: list[dict] = []
    for row in parse_so360_list(page_html):
        attrs, fields = row["attrs"], row["fields"]
        if attrs.get("data-from", "").lower() != "news":
            continue
        link = normalize_url(attrs.get("data-url") or "")
        if not link.startswith(("http://", "https://")):
            continue
        title = clean_inline(fields.get("title_text") or row.get("anchor_title") or "")
        if not title:
            continue
        published = parse_360_time(fields.get("time") or "", now)
        if published <= 0:
            continue
        summary = truncate(clean_inline(fields.get("summary") or ""), 180)
        outlet = clean_inline(fields.get("sitename") or "")
        if not outlet:
            try:
                outlet = (urllib.parse.urlparse(link).hostname or "").removeprefix("www.")
            except Exception:
                outlet = ""
        items.append({
            "title": title,
            "url": link,
            "summary": summary,
            "raw_description": summary,
            "published_at": published,
            "author": outlet,
            "platform": "news360",
            "platform_hint": "news360",
            "source_name": f"360资讯 · 检索「{query}」" if query else "360资讯",
            "query": query,
            "image_url": _upgrade_360_thumb(row.get("image") or ""),
            "fetched_at": now,
            "engagement": {},
            "collector": "news360",
        })
    return items


def fetch_news360(query: str, timeout: float = 18) -> list[dict]:
    url = NEWS360_SEARCH.format(q=urllib.parse.quote_plus(query))
    raw, ctype = http_get(url, timeout=timeout, max_bytes=3_000_000)
    text = raw.decode("utf-8", "replace")
    if _looks_like_so360_block(text):
        raise SourceLimited("360资讯暂时限制访问，请稍后重试")
    if ctype and not any(x in ctype.lower() for x in ("html", "text", "xml")):
        raise CollectError("360资讯返回了非网页内容")
    return parse_news360(text, query=query)


def _xhs_note_url(url: str) -> str:
    """Accept only public note pages; profiles, searches and off-site URLs are dropped."""
    try:
        p = urllib.parse.urlparse(url)
        host = (p.hostname or "").lower()
        if p.scheme != "https" or host not in {"www.xiaohongshu.com", "xiaohongshu.com"}:
            return ""
        if not re.fullmatch(r"/(?:explore|discovery/item)/[0-9a-fA-F]{16,32}/?", p.path or ""):
            return ""
        return normalize_url(url)
    except Exception:
        return ""


def parse_xiaohongshu_index(page_html: str, fetched_at: float | None = None) -> list[dict]:
    """Extract public Xiaohongshu note links discovered by 360's general web index."""
    now = now_ts() if fetched_at is None else int(fetched_at)
    items: list[dict] = []
    seen: set[str] = set()
    for row in parse_so360_list(page_html):
        attrs, fields = row["attrs"], row["fields"]
        link = _xhs_note_url(attrs.get("data-mdurl") or "")
        # Different searches issue different xsec_token values for the same
        # public note. Deduplicate by the note path, not by those parameters.
        note_key = link.split("?", 1)[0].rstrip("/")
        if not link or note_key in seen:
            continue
        description = clean_inline(fields.get("res_desc") or fields.get("summary") or "")
        published = parse_360_time(description, now)
        if published <= 0:
            continue
        title = clean_inline(fields.get("title_text") or row.get("anchor_title") or "")
        title = re.sub(r"\s*[-–—|]\s*小红书\s*$", "", title).strip()
        if not title:
            continue
        # Remove the leading "2026年10月3日 -" timestamp from the search snippet.
        snippet = re.sub(
            r"^\s*(?:\d{4}\s*[年\-/.]\s*\d{1,2}\s*[月\-/.]\s*\d{1,2}\s*日?|\d+\s*[秒分小时天周]前|昨天|前天)\s*(?:[-–—·]\s*)?",
            "", description.strip(),
        ).strip()
        # Search snippets can carry replacement glyphs / stray emoji fragments
        # from the upstream encoding. Never surface mojibake in news cards.
        snippet = re.sub(r"[\ufffd\u0600-\u06ff\u0780-\u07ff\ufe0f\u200d]", "", snippet)
        snippet = re.sub(r"\s+", " ", snippet).strip()
        if not snippet:
            snippet = title
        seen.add(note_key)
        items.append({
            "title": title,
            "url": link,
            "summary": truncate(snippet, 180),
            "raw_description": snippet,
            "published_at": published,
            "author": "小红书笔记",
            "platform": "xiaohongshu",
            "platform_hint": "xiaohongshu",
            "source_name": "小红书 · 360公开索引",
            "query": XHS_INDEX_QUERY,
            "image_url": "",
            "fetched_at": now,
            "engagement": {},
            "collector": "xiaohongshu",
        })
    return items


def fetch_xiaohongshu_index(query: str = XHS_INDEX_QUERY, timeout: float = 18) -> list[dict]:
    """Best-effort public discovery of Xiaohongshu notes; never logs in or evades limits."""
    url = SO360_WEB_SEARCH.format(q=urllib.parse.quote_plus(query))
    raw, ctype = http_get(url, timeout=timeout, max_bytes=3_000_000)
    text = raw.decode("utf-8", "replace")
    if _looks_like_so360_block(text):
        raise SourceLimited("360网页索引暂时限制访问，小红书公开索引稍后重试")
    if ctype and not any(x in ctype.lower() for x in ("html", "text", "xml")):
        raise CollectError("360网页索引返回了非网页内容")
    return parse_xiaohongshu_index(text)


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
    platform_weight = {"bilibili": 4.0, "xiaohongshu": 3.8, "news360": 3.5, "weibo": 3.5, "toutiao": 3.5, "douyin": 4.0}.get(item.get("platform"), 3.0)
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
