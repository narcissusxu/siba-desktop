"""First-run initialization from a real, bundled official/news snapshot."""
from __future__ import annotations

import json
import logging
from pathlib import Path

from .collectors import MemberMatcher, prepare_item
from .config import assets_dir
from .filter_engine import FilterEngine
from .formatting import now_ts

log = logging.getLogger(__name__)


def seed_database(db) -> dict:
    db.seed_defaults()
    summary = {"seeded": False, "members": 0, "news": 0, "photos": 0, "filtered": 0, "history_members": 0}
    # The historical archive is a versioned, read-only offline snapshot. It is
    # reconciled even for an already-initialised profile (including profiles
    # upgraded from versions before this section existed) without touching any
    # user-collected data or official member rows.
    history_file = assets_dir() / "seed" / "history_members.json"
    if history_file.exists():
        try:
            payload = json.loads(history_file.read_text(encoding="utf-8"))
            summary["history_members"] = db.seed_history_members(payload).get("total", 0)
        except Exception:
            log.exception("Failed to seed historical member archive")
    if db.get_setting("initialized", "0") == "1":
        return summary
    adir = assets_dir() / "seed"
    members_file = adir / "members_snapshot.json"
    if members_file.exists():
        try:
            payload = json.loads(members_file.read_text(encoding="utf-8"))
            rows = payload.get("members", payload if isinstance(payload, list) else [])
            if rows:
                res = db.upsert_official_members(rows)
                summary["members"] = res.get("added", 0)
            built_at = str(payload.get("built_at", "")) if isinstance(payload, dict) else ""
            if built_at:
                db.set_setting("seed_built_at", built_at)
            # Bundle the official avatars that were downloaded at build time.
            avatars_dir = assets_dir() / "avatars"
            ts = now_ts()
            for row in rows:
                sid = str(row.get("sid") or "")
                if not sid:
                    continue
                asset = avatars_dir / f"{sid}.jpg"
                if not asset.exists():
                    continue
                m = db.get_member_by_sid(sid)
                # A concurrent posting of an already represented member shares
                # the same public profile; only the canonical portrait is bundled.
                if not m or int(m.get("merged_into") or 0):
                    continue
                gid = str(row.get("gid") or "")
                base = "https://idft.snh48.com/member-detail.html?id=" if gid == "70" else "https://www.snh48.com/member_details.html?sid="
                pid = db.add_photo({
                    "url": row.get("avatar_url") or (f"https://idft.snh48.com/image/member/zp_{sid}.jpg" if gid == "70" else f"https://www.snh48.com/images/member/zp_{sid}.jpg"),
                    "member_id": m["id"],
                    "title": f"{m['name']} · 官方公式照",
                    "source": "SNH48 GROUP 官网公式照",
                    "source_url": base + sid,
                    "published_at": ts,
                    "cached_path": f"asset://avatars/{sid}.jpg",
                    "is_seed": 1,
                })
                if pid:
                    summary["photos"] += 1
        except Exception:
            log.exception("Failed to seed member snapshot")
    news_file = adir / "news_snapshot.json"
    if news_file.exists():
        try:
            payload = json.loads(news_file.read_text(encoding="utf-8"))
            raw_items = payload.get("items", payload if isinstance(payload, list) else [])
            fetched_at = int(payload.get("fetched_at") or now_ts())
            matcher = MemberMatcher(db.get_members(limit=5000))
            engine = FilterEngine(db.get_rules(), [a["account"] for a in db.get_blocked_accounts()])
            for raw in raw_items:
                item = prepare_item(raw, matcher, fetched_at=fetched_at)
                if not item["url"] or not item["title_hash"]:
                    continue
                match = engine.check(item)
                if match:
                    item["url_hash"], item["title_hash"] = item.get("url_hash", ""), item.get("title_hash", "")
                    db.log_filtered(item, match.rule_id, match.rule_name, match.reason)
                    summary["filtered"] += 1
                    continue
                photos = []
                if item.get("image_url"):
                    photos.append({
                        "url": item["image_url"],
                        "member_id": item["relations"][0]["member_id"] if item["relations"] else 0,
                        "title": item["title"],
                        "source": item.get("author") or item.get("platform_label") or "新闻配图",
                        "source_url": item["url"],
                        "published_at": item["published_at"],
                        "is_seed": 1,
                    })
                nid = db.insert_news({**item, "is_seed": 1}, item["relations"], photos)
                if nid:
                    summary["news"] += 1
                    if photos:
                        summary["photos"] += 1
        except Exception:
            log.exception("Failed to seed news snapshot")
    db.set_settings({"initialized": "1", "last_refresh": db.get_setting("last_refresh", "0")})
    summary["seeded"] = True
    return summary
