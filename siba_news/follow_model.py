"""My Choice: local-only watch list and related-content resolution.

Nothing here performs network requests or writes outside the local SQLite
database.  Every related item is resolved from data the app already owns.
"""
from __future__ import annotations

from .cp_catalog import CpEntry, load_cp_catalog

TEAM_PLACEHOLDERS = {"预备生", "荣誉毕业生", "未入列", "IDFT", "Ft", ""}
DIVISION_ORDER = ("SNH48", "GNZ48", "BEJ48", "CKG48", "CGT48", "SHY48")


def team_label(division: str, team: str) -> str:
    return f"{division} · Team {team}"


def team_options(db) -> list[dict]:
    """Real teams that currently have at least one member in the local roster."""
    rows = db.query(
        """SELECT division, team, COUNT(*) AS active_count
           FROM members
           WHERE merged_into=0 AND status='在团' AND division<>'' AND team<>''
           GROUP BY division, team"""
    )
    out = [dict(r) for r in rows if str(r.get("team") or "") not in TEAM_PLACEHOLDERS and str(r.get("division") or "") != "IDFT"]
    order = {name: i for i, name in enumerate(DIVISION_ORDER)}
    out.sort(key=lambda r: (order.get(r["division"], 99), r["team"]))
    for row in out:
        row["ref"] = f"{row['division']}::{row['team']}"
        row["label"] = team_label(row["division"], row["team"])
    return out


def cp_entry_map() -> dict[str, CpEntry]:
    return {entry.id: entry for entry in load_cp_catalog().entries}


def follow_meta(db, kind: str, ref: str, label: str = "", stored: dict | None = None) -> dict:
    """Return fresh display metadata for a saved follow."""
    meta = dict(stored or {})
    if kind == "member":
        try:
            member = db.get_member(int(ref))
        except (TypeError, ValueError):
            member = None
        if member:
            meta["label"] = member.get("name") or label
            parts = [str(member.get("division") or ""), str(member.get("team") or "") or str(member.get("status") or "")]
            meta["subtitle"] = " · ".join(x for x in parts if x)
            meta["avatar_url"] = member.get("avatar_url") or ""
        else:
            meta.setdefault("subtitle", "成员档案")
    elif kind == "cp":
        entry = cp_entry_map().get(ref)
        if entry:
            meta["label"] = entry.name
            meta["subtitle"] = "官方活动记录" if entry.category == "official" else "粉丝文化称谓"
            meta["subtitle"] += f" · {' × '.join(entry.member_names)}"
            meta["aliases"] = list(entry.aliases)
    elif kind == "team":
        if "::" in ref:
            division, team = ref.split("::", 1)
            meta["label"] = team_label(division, team)
            count = int(db.scalar("SELECT COUNT(*) FROM members WHERE merged_into=0 AND status='在团' AND division=? AND team=?", (division, team), 0))
            meta["subtitle"] = f"在团成员 {count} 位"
    elif kind == "keyword":
        meta["label"] = label or ref
        meta["subtitle"] = "关键词关注"
    meta.setdefault("label", label or ref)
    return meta


def _merge_news(store: dict[int, dict], rows: list[dict], match_label: str):
    for row in rows:
        nid = int(row["id"])
        if nid not in store:
            item = dict(row)
            item["_matches"] = []
            store[nid] = item
        if match_label not in store[nid]["_matches"]:
            store[nid]["_matches"].append(match_label)


def _merge_photos(store: dict[int, dict], rows: list[dict], match_label: str):
    for row in rows:
        pid = int(row["id"])
        if pid not in store:
            item = dict(row)
            item["_matches"] = []
            store[pid] = item
        if match_label not in store[pid]["_matches"]:
            store[pid]["_matches"].append(match_label)


def collect_related(db, follows: list[dict] | None = None, max_news: int = 60, max_photos: int = 24) -> dict:
    """Aggregate cached news and photos related to any saved follow.

    Member: canonical news attribution + member photos.
    CP: both members' news/photos plus direct CP-name/alias mentions.
    Team: news attributed to members of that roster team + their photos.
    Keyword: title/summary/author/source/member-alias matches + photo search.
    """
    follows = list(db.list_follows() if follows is None else follows)
    news_store: dict[int, dict] = {}
    photo_store: dict[int, dict] = {}
    people: dict[int, dict] = {}
    catalog = cp_entry_map()

    def add_member_rows(rows: list[dict]):
        for m in rows:
            people[int(m["id"])] = m

    for follow in follows:
        kind, ref, label = str(follow.get("kind") or ""), str(follow.get("ref") or ""), str(follow.get("label") or "")
        meta = follow.get("meta") or {}
        if kind == "member":
            try:
                mid = int(ref)
            except (TypeError, ValueError):
                continue
            member = db.get_member(mid)
            if member:
                add_member_rows([member])
                _merge_news(news_store, db.query_news({"member_id": mid, "sort": "time"}, limit=max_news), label)
                _merge_photos(photo_store, db.query_photos(member_id=mid, limit=max_photos), label)
        elif kind == "cp":
            entry = catalog.get(ref)
            if entry is None:
                continue
            marks = ",".join("?" for _ in entry.member_names)
            rows = db.query(f"SELECT * FROM members WHERE merged_into=0 AND name IN ({marks})", list(entry.member_names)) if entry.member_names else []
            add_member_rows(rows)
            for mid in [int(r["id"]) for r in rows]:
                _merge_news(news_store, db.query_news({"member_id": mid, "sort": "time"}, limit=20), label)
                _merge_photos(photo_store, db.query_photos(member_id=mid, limit=8), label)
            terms = []
            for term in (entry.name, *entry.aliases):
                term = str(term or "").strip()
                if len(term) >= 2 and term.lower() not in {x.lower() for x in terms}:
                    terms.append(term)
            for term in terms:
                _merge_news(news_store, db.query_news({"search": term, "sort": "time"}, limit=12), label)
                _merge_photos(photo_store, db.query_photos(search=term, limit=6), label)
        elif kind == "team":
            if "::" not in ref:
                continue
            division, team = ref.split("::", 1)
            rows = db.query("SELECT * FROM members WHERE merged_into=0 AND division=? AND team=? ORDER BY status='在团' DESC, id", (division, team))
            add_member_rows(rows)
            _merge_news(news_store, db.query_news({"division": division, "team": team, "sort": "time"}, limit=max_news), label)
            photo_rows = db.query(
                """SELECT p.*, m.name AS member_name, m.division AS member_division, m.team AS member_team
                   FROM photos p JOIN members m ON m.id=p.member_id
                   WHERE p.is_duplicate=0 AND m.merged_into=0 AND m.division=? AND m.team=?
                   ORDER BY CASE WHEN p.source LIKE '%官方%' THEN 1 ELSE 0 END, p.published_at DESC, p.id DESC LIMIT ?""",
                (division, team, max_photos),
            )
            _merge_photos(photo_store, photo_rows, label)
        elif kind == "keyword":
            keyword = str(label or ref).strip()
            if not keyword:
                continue
            _merge_news(news_store, db.query_news({"search": keyword, "sort": "time"}, limit=max_news), label)
            _merge_photos(photo_store, db.query_photos(search=keyword, limit=max_photos), label)

    news = list(news_store.values())
    news.sort(key=lambda r: (float(r.get("heat") or 0), int(r.get("published_at") or 0), int(r.get("id") or 0)), reverse=True)
    photos = list(photo_store.values())
    photos.sort(key=lambda r: (1 if "官方" in str(r.get("source") or "") else 0, int(r.get("published_at") or 0), int(r.get("id") or 0)), reverse=True)
    return {"news": news, "photos": photos, "people": people, "cp": catalog}
