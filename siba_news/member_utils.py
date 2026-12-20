"""Official SNH48 GROUP member data normalisation and résumé parsing."""
from __future__ import annotations

import json
import re

from .formatting import clean_inline, now_ts, strip_html

DIVISION_NAMES = {
    "SNH": "SNH48", "BEJ": "BEJ48", "GNZ": "GNZ48", "SHY": "SHY48",
    "CKG": "CKG48", "CGT": "CGT48", "IDFT": "IDFT",
}
_WEIBO_UID_RE = re.compile(r"^[1-9][0-9]{5,19}$")


def normalize_weibo_uid(uid) -> str:
    """Return an official numeric Weibo UID, or an empty string.

    The roster uses "0" when a member has no registered account. Only a
    strict positive numeric identifier may become an external profile URL;
    names, partial values and arbitrary strings are never guessed into links.
    """
    value = str(uid if uid is not None else "").strip()
    return value if _WEIBO_UID_RE.fullmatch(value) else ""


def weibo_profile_url(uid) -> str:
    """Build the canonical personal homepage URL from a verified roster UID."""
    value = normalize_weibo_uid(uid)
    return f"https://weibo.com/u/{value}" if value else ""
DIVISION_ORDER = ["SNH48", "GNZ48", "BEJ48", "CKG48", "CGT48", "IDFT", "SHY48", "其他"]
STATUS_LIST = ["全部", "在团", "毕业", "暂休", "未知"]
TEAM_DISPLAY = {"SII": "TEAM SII", "NII": "TEAM NII", "HII": "TEAM HII", "X": "TEAM X", "B": "TEAM B", "E": "TEAM E", "J": "TEAM J", "G": "TEAM G", "NIII": "TEAM NIII", "Z": "TEAM Z", "C": "TEAM C", "K": "TEAM K", "GII": "TEAM GII", "CII": "TEAM CII", "HIII": "TEAM HIII", "SIII": "TEAM SIII"}


def normalize_team(raw: str | None) -> str:
    r = (raw or "").strip()
    if not r:
        return "未分队"
    if r.endswith("预备生") or r in {"预备生", "BEJ48", "CKG48", "SNH48", "GNZ48", "CGT48", "SHY48"}:
        return "预备生"
    if r in {"idft", "IDFT"}:
        return "IDFT"
    return r


def team_display(name: str) -> str:
    if not name:
        return "未分队"
    if name == "预备生":
        return "预备生"
    if name == "荣誉毕业生":
        return "荣誉毕业生"
    if name == "IDFT":
        return "IDFT"
    return TEAM_DISPLAY.get(name, f"TEAM {name}" if name.isalpha() and len(name) <= 4 else name)


def record_type(text: str) -> str:
    if any(k in text for k in ("荣誉毕业生", "毕业公演", "毕业演唱会", "正式毕业", "毕业 ")):
        return "毕业"
    if any(k in text for k in ("暂休", "休止", "暂停活动", "停止活动")):
        return "暂休"
    if "移籍" in text or re.search(r"移籍至", text):
        return "移籍"
    if "兼任" in text or "解除" in text:
        return "兼任"
    if "升格" in text or "加入" in text or "成为" in text and "成员" in text:
        return "加入"
    if "降格" in text:
        return "调整"
    if any(k in text for k in ("总决选", "青春盛典", "TOP", "排名", "名次", "奖", "金曲", "风尚大赏")):
        return "荣誉"
    return "履历"


def parse_experience(raw: str | None) -> list[dict]:
    """Return [{"start","end","team","type","text"}] ordered oldest -> newest."""
    if not raw:
        return []
    text = str(raw).replace("\r", "")
    chunks = re.split(r"(?i)<br\s*/?>|\n+", text)
    items: list[dict] = []
    for idx, chunk in enumerate(chunks):
        plain = clean_inline(chunk)
        if not plain:
            continue
        m = re.match(r"^\s*(\d{4})[.\-/年](\d{1,2})[.\-/月](\d{1,2})日?\s*(.*)$", plain)
        if m:
            try:
                date = f"{int(m.group(1)):04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
            except Exception:
                date = ""
            body = m.group(4).strip()
        else:
            date, body = "", plain
        # Infer team / group name from the entry for the structured history JSON.
        tm = re.search(r"(?:SNH48|GNZ48|BEJ48|CKG48|CGT48|SHY48|IDFT)[\s\-]*(?:TEAM\s*)?([A-Za-z]+|[一二三四五六七八九十]+期生|预备生)", body, re.I)
        team = ""
        if tm:
            token = tm.group(1)
            if token.endswith("预备生"):
                team = "预备生"
            elif re.match(r"^[A-Za-z]+$", token):
                if "期生" in token:
                    team = ""
                else:
                    team = token.upper() if token.upper() not in {"TEAM"} else ""
            else:
                team = ""
        if not team and "预备生" in body:
            team = "预备生"
        items.append({"start": date, "end": "", "team": team, "type": record_type(body), "text": body or plain, "_idx": idx})
    # Official list is usually chronological already. Keep date-less entries at the front in original order.
    items.sort(key=lambda x: (x["start"] == "", x["start"] or "9999", x["_idx"]))
    return [{k: v for k, v in it.items() if k != "_idx"} for it in items]


def derive_status(status_raw, tname: str, experience: str = "") -> str:
    raw = str(status_raw or "").strip()
    if raw == "99":
        if "荣誉毕业生" in (tname or ""):
            return "毕业"
        return "在团"
    if raw == "44":
        exp = experience or ""
        if "荣誉毕业生" in (tname or "") or "正式毕业" in exp or "毕业公演" in exp or "毕业演唱会" in exp or "成为" in exp and "荣誉毕业生" in exp:
            return "毕业"
        if any(k in exp for k in ("暂休", "休止", "停止活动", "暂停活动")):
            return "暂休"
        # The official feed only gives the generic former-member code 44.
        # It is surfaced as 暂休/离团 and can be corrected by manual editing.
        return "暂休"
    if raw == "":
        return "未知"
    return "未知"


def avatar_urls(sid: str, gid: str = "") -> list[str]:
    sid = str(sid or "")
    if not sid or not sid.isdigit():
        return []
    if sid.startswith("7") or str(gid) == "70":
        return [f"https://idft.snh48.com/image/member/zp_{sid}.jpg"]
    return [f"https://www.snh48.com/images/member/zp_{sid}.jpg"]


def gallery_urls(sid: str, gid: str = "", count: int = 4) -> list[str]:
    sid = str(sid or "")
    if not sid.isdigit() or sid.startswith("7"):
        return []
    return [f"https://www.snh48.com/images/member/gs4_{sid}_{i}.jpg" for i in range(1, count + 1)]


def normalize_member(raw: dict) -> dict:
    """Normalise one row of the official allmembers_0.jsonp payload."""
    sid = str(raw.get("sid", "")).strip()
    gname = str(raw.get("gname") or raw.get("gid") or "").strip()
    division = DIVISION_NAMES.get(gname.upper(), gname or "其他")
    raw_team = str(raw.get("tname") or "").strip()
    team = normalize_team(raw_team)
    nickname = clean_inline(raw.get("nickname") or "")
    exp = str(raw.get("experience") or "")
    status = derive_status(raw.get("status"), raw_team, exp)
    aliases = nickname
    # official nickname string sometimes only contains punctuation
    aliases = re.sub(r"^[、，,/｜|\s]+|[、，,/｜|\s]+$", "", aliases)
    return {
        "sid": sid,
        "gid": str(raw.get("gid") or ""),
        "name": clean_inline(raw.get("sname")) or sid,
        "pinyin": clean_inline(raw.get("pinyin")),
        "abbr": clean_inline(raw.get("abbr")),
        "aliases": aliases,
        "nickname": nickname,
        "division": division,
        "team": team,
        "raw_team": raw_team,
        "status": status,
        "status_raw": str(raw.get("status") or ""),
        "join_date": str(raw.get("join_day") or "").strip(),
        "birthday": str(raw.get("birth_day") or "").strip(),
        "height": str(raw.get("height") or "").strip(),
        "star_sign": clean_inline(raw.get("star_sign_12")),
        "birth_place": clean_inline(raw.get("birth_place")),
        "blood_type": str(raw.get("blood_type") or "").strip(),
        "specialty": clean_inline(raw.get("speciality")),
        "hobby": clean_inline(raw.get("hobby")),
        "company": clean_inline(raw.get("company")),
        "catch_phrase": clean_inline(raw.get("catch_phrase")),
        "bio": clean_inline(raw.get("catch_phrase")),
        "weibo_uid": str(raw.get("weibo_uid") or "0").strip(),
        "ranking": str(raw.get("ranking") or "0").strip(),
        "tcolor": str(raw.get("tcolor") or "").strip(),
        "avatar_url": (avatar_urls(sid, str(raw.get("gid") or "")) or [""])[0],
        "raw_experience": exp,
        "history": parse_experience(exp),
        "official_updated_at": now_ts(),
        "source": "SNH48 GROUP 官网公开资料",
    }


def history_to_json(items: list[dict]) -> str:
    return json.dumps(items, ensure_ascii=False)


def history_from_json(raw) -> list[dict]:
    if not raw:
        return []
    try:
        data = json.loads(raw) if isinstance(raw, str) else raw
        return [x for x in data if isinstance(x, dict)] if isinstance(data, list) else []
    except Exception:
        return []


def parse_history_lines(text: str) -> list[dict]:
    """Parse a user friendly editable timeline, one entry per line: YYYY-MM-DD | 类型 | 队伍 | 说明"""
    items = []
    for line in (text or "").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = [p.strip() for p in line.split("|")]
        if len(parts) == 1:
            # also accept '<date> <description>'
            m = re.match(r"^(\d{4}[-./]\d{1,2}[-./]\d{1,2})\s+(.+)$", parts[0])
            if m:
                date = m.group(1).replace(".", "-").replace("/", "-")
                d = parse_experience(f"{m.group(1)} {m.group(2)}")
                if d:
                    items.append(d[0])
            else:
                items.append({"start": "", "end": "", "team": "", "type": record_type(line), "text": line})
            continue
        date = re.sub(r"[./]", "-", parts[0])
        typ = parts[1] if len(parts) > 1 else "履历"
        team = parts[2] if len(parts) > 2 else ""
        body = parts[3] if len(parts) > 3 else ""
        if not body:
            body = " ".join(p for p in [typ, team] if p)
        items.append({"start": date if date else "", "end": "", "team": team, "type": typ or "履历", "text": body})
    items.sort(key=lambda x: (x.get("start", "") == "", x.get("start", "")))
    return items


def history_to_lines(items: list[dict]) -> str:
    lines = []
    for it in items:
        lines.append(" | ".join([it.get("start", "") or "", it.get("type", "") or "履历", it.get("team", "") or "", it.get("text", "") or ""]).rstrip(" |"))
    return "\n".join(lines)


def split_aliases(aliases: str | None) -> list[str]:
    if not aliases:
        return []
    return [a.strip() for a in re.split(r"[、，,/｜|;；\s]+", aliases) if a.strip()]
