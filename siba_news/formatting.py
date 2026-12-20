"""Pure helpers shared by collectors, database and the UI."""
from __future__ import annotations

import hashlib
import html
import re
import time
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime


def now_ts() -> int:
    return int(time.time())


def sha1(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8", "ignore")).hexdigest()


def strip_html(raw: str | None) -> str:
    if not raw:
        return ""
    text = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", str(raw))
    text = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</li>", "\n", text)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)
    text = text.replace("\u200b", "").replace("\xa0", " ")
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n", text)
    return text.strip()


def clean_inline(raw: str | None) -> str:
    return re.sub(r"\s+", " ", strip_html(raw)).strip()


def normalize_title(title: str) -> str:
    t = clean_inline(title).lower()
    t = re.sub(r"[\s\W_]+", "", t, flags=re.UNICODE)
    return t


def normalize_url(url: str) -> str:
    u = html.unescape((url or "").strip())
    # Scheme and host are case-insensitive; normalize them so duplicates that only
    # differ in host casing hash to the same value.
    m = re.match(r"^(https?)://([^/?#]+)(.*)$", u, flags=re.I | re.S)
    if m:
        scheme = "https" if m.group(1).lower() == "http" else "https"
        u = f"{scheme}://{m.group(2).lower()}{m.group(3)}"
    # strip common tracking parameters only; keep meaningful ids
    if "?" in u:
        base, query = u.split("?", 1)
        keep = []
        for part in query.split("&"):
            key = part.split("=", 1)[0].lower()
            if key.startswith("utm_") or key in {"spm", "from", "share_source", "share_medium", "share_plat", "is_story_h5", "vd_source"}:
                continue
            keep.append(part)
        u = base + ("?" + "&".join(keep) if keep else "")
    return u


def parse_datetime(value) -> int:
    """Parse RSS/ISO/CN date or epoch to a unix timestamp. Fallback now."""
    if value is None or value == "":
        return now_ts()
    if isinstance(value, (int, float)):
        v = float(value)
        return int(v / 1000) if v > 1e12 else int(v)
    s = str(value).strip()
    if s.isdigit():
        v = int(s)
        return int(v / 1000) if v > 1e12 else v
    try:
        dt = parsedate_to_datetime(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=None)
        return int(dt.timestamp())
    except Exception:
        pass
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M:%S.%f", "%Y-%m-%d %H:%M", "%Y-%m-%d", "%Y/%m/%d %H:%M:%S", "%Y/%m/%d %H:%M", "%Y/%m/%d"):
        try:
            return int(datetime.strptime(s[:len(fmt) + 6].strip(), fmt).timestamp())
        except Exception:
            try:
                return int(datetime.strptime(s, fmt).timestamp())
            except Exception:
                continue
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is not None:
            return int(dt.timestamp())
        return int(dt.timestamp())
    except Exception:
        return now_ts()


def dt_local(ts) -> datetime:
    try:
        return datetime.fromtimestamp(int(ts))
    except Exception:
        return datetime.now()


def fmt_datetime(ts, with_time: bool = True) -> str:
    if not ts:
        return "—"
    d = dt_local(ts)
    return d.strftime("%Y-%m-%d %H:%M" if with_time else "%Y-%m-%d")


def fmt_short_date(ts) -> str:
    if not ts:
        return "—"
    d = dt_local(ts)
    return d.strftime("%m月%d日 %H:%M")


def relative_time(ts) -> str:
    if not ts:
        return "时间未知"
    try:
        then = dt_local(ts)
    except Exception:
        return "时间未知"
    now = datetime.now()
    delta = (now - then).total_seconds()
    if delta < 0:
        # Clock skew or a feed item stamped slightly in the future.
        if delta > -3600:
            return "刚刚"
        return then.strftime("%Y-%m-%d")
    if delta < 60:
        return "刚刚"
    if delta < 3600:
        return f"{int(delta // 60)}分钟前"
    if delta < 86400 and then.date() == now.date():
        return f"{int(delta // 3600)}小时前"
    if delta < 172800:
        return f"昨天 {then.strftime('%H:%M')}"
    if delta < 86400 * 7:
        return f"{int(delta // 86400)}天前"
    if then.year == now.year:
        return then.strftime("%m月%d日")
    return then.strftime("%Y-%m-%d")


def truncate(text: str, length: int) -> str:
    text = (text or "").strip()
    return text if len(text) <= length else text[: max(1, length - 1)].rstrip() + "…"


def mask_key(key: str) -> str:
    if not key:
        return "（未设置）"
    if len(key) <= 8:
        return "•" * len(key)
    return f"{key[:3]}{'•' * 6}{key[-2:]}"


def safe_filename(name: str, max_len: int = 80) -> str:
    name = re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", name or "").strip(" .")
    name = re.sub(r"\s+", " ", name)
    return (name[:max_len] or "image").strip(" .") or "image"


def now_text() -> str:
    return datetime.now().strftime("%Y年%m月%d日 %H:%M")
