"""Thread-safe local SQLite store for the desktop application."""
from __future__ import annotations

import json
import re
import sqlite3
import threading
from typing import Any, Iterable

from .config import DEFAULT_RULES, DEFAULT_SETTINGS, PLATFORM_LABEL, data_dir
from .formatting import now_ts, sha1
from .member_utils import history_from_json, history_to_json, normalize_weibo_uid

SCHEMA = """
CREATE TABLE IF NOT EXISTS divisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL,
    sort INTEGER DEFAULT 99
);
CREATE TABLE IF NOT EXISTS teams (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    division TEXT NOT NULL,
    name TEXT NOT NULL,
    UNIQUE(division, name)
);
CREATE TABLE IF NOT EXISTS members (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sid TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    pinyin TEXT DEFAULT '',
    abbr TEXT DEFAULT '',
    aliases TEXT DEFAULT '',
    nickname TEXT DEFAULT '',
    division TEXT DEFAULT '',
    team TEXT DEFAULT '',
    raw_team TEXT DEFAULT '',
    status TEXT DEFAULT '未知',
    status_raw TEXT DEFAULT '',
    join_date TEXT DEFAULT '',
    birthday TEXT DEFAULT '',
    height TEXT DEFAULT '',
    star_sign TEXT DEFAULT '',
    birth_place TEXT DEFAULT '',
    blood_type TEXT DEFAULT '',
    specialty TEXT DEFAULT '',
    hobby TEXT DEFAULT '',
    company TEXT DEFAULT '',
    catch_phrase TEXT DEFAULT '',
    bio TEXT DEFAULT '',
    weibo_uid TEXT DEFAULT '0',
    ranking TEXT DEFAULT '0',
    avatar_url TEXT DEFAULT '',
    raw_experience TEXT DEFAULT '',
    history_json TEXT DEFAULT '[]',
    manual_fields TEXT DEFAULT '{}',
    raw_json TEXT DEFAULT '{}',
    source TEXT DEFAULT '',
    is_manual INTEGER DEFAULT 0,
    merged_into INTEGER DEFAULT 0,
    merged_sids TEXT DEFAULT '[]',
    created_at INTEGER DEFAULT 0,
    updated_at INTEGER DEFAULT 0
);
-- Curated, read-only archive of publicly documented members who have left
-- the current official rosters.  This is deliberately separate from
-- ``members``: it must never be used for live-news matching, photo credits or
-- the official member count.
CREATE TABLE IF NOT EXISTS history_members (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL,
    name_source TEXT DEFAULT '',
    pinyin TEXT DEFAULT '',
    pinyin_key TEXT DEFAULT '',
    division TEXT DEFAULT '',
    category TEXT DEFAULT '',
    category_label TEXT DEFAULT '',
    roster_section TEXT DEFAULT '',
    team TEXT DEFAULT '',
    join_period TEXT DEFAULT '',
    birthday TEXT DEFAULT '',
    birth_place TEXT DEFAULT '',
    exit_date TEXT DEFAULT '',
    exit_event TEXT DEFAULT '',
    exit_date_text TEXT DEFAULT '',
    ranking TEXT DEFAULT '',
    remark TEXT DEFAULT '',
    intro TEXT DEFAULT '',
    bio_source_json TEXT DEFAULT '{}',
    trajectory_json TEXT DEFAULT '[]',
    sources_json TEXT DEFAULT '[]',
    avatar_file TEXT DEFAULT '',
    avatar_source_url TEXT DEFAULT '',
    avatar_image_url TEXT DEFAULT '',
    avatar_credit TEXT DEFAULT '',
    avatar_license TEXT DEFAULT '',
    avatar_license_url TEXT DEFAULT '',
    avatar_description_url TEXT DEFAULT '',
    updated_at INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_history_division ON history_members(division);
CREATE INDEX IF NOT EXISTS idx_history_category ON history_members(category);
CREATE TABLE IF NOT EXISTS news (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    url TEXT NOT NULL,
    url_hash TEXT UNIQUE NOT NULL,
    title_hash TEXT UNIQUE NOT NULL,
    title TEXT NOT NULL,
    summary TEXT DEFAULT '',
    author TEXT DEFAULT '',
    platform TEXT DEFAULT 'news',
    source_name TEXT DEFAULT '',
    published_at INTEGER DEFAULT 0,
    fetched_at INTEGER DEFAULT 0,
    image_url TEXT DEFAULT '',
    engagement_json TEXT DEFAULT '{}',
    heat REAL DEFAULT 0,
    is_seed INTEGER DEFAULT 0,
    created_at INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS news_members (
    news_id INTEGER NOT NULL,
    member_id INTEGER NOT NULL,
    confidence REAL DEFAULT 0.5,
    method TEXT DEFAULT 'name',
    ambiguous INTEGER DEFAULT 0,
    PRIMARY KEY(news_id, member_id)
);
CREATE TABLE IF NOT EXISTS favorites (
    news_id INTEGER PRIMARY KEY,
    created_at INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS photos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    url TEXT NOT NULL,
    url_hash TEXT UNIQUE NOT NULL,
    member_id INTEGER DEFAULT 0,
    news_id INTEGER DEFAULT 0,
    title TEXT DEFAULT '',
    source TEXT DEFAULT '',
    source_url TEXT DEFAULT '',
    published_at INTEGER DEFAULT 0,
    cached_path TEXT DEFAULT '',
    phash TEXT DEFAULT '',
    is_duplicate INTEGER DEFAULT 0,
    is_seed INTEGER DEFAULT 0,
    created_at INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS filter_rules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    rule_type TEXT NOT NULL DEFAULT 'keyword',
    pattern TEXT NOT NULL,
    enabled INTEGER DEFAULT 1,
    note TEXT DEFAULT '',
    is_builtin INTEGER DEFAULT 0,
    created_at INTEGER DEFAULT 0,
    updated_at INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS filtered_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    url_hash TEXT DEFAULT '',
    title_hash TEXT DEFAULT '',
    payload_json TEXT NOT NULL,
    rule_id INTEGER DEFAULT 0,
    rule_name TEXT DEFAULT '',
    reason TEXT DEFAULT '',
    filtered_at INTEGER DEFAULT 0,
    restored_at INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS blocked_accounts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    account TEXT UNIQUE NOT NULL,
    created_at INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS ai_configs (
    provider TEXT PRIMARY KEY,
    label TEXT DEFAULT '',
    base_url TEXT DEFAULT '',
    model TEXT DEFAULT '',
    key_enc TEXT DEFAULT '',
    temperature REAL DEFAULT 0.7,
    max_words INTEGER DEFAULT 900,
    tested INTEGER DEFAULT 0,
    updated_at INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS ai_generations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT DEFAULT '',
    body TEXT DEFAULT '',
    provider TEXT DEFAULT '',
    model TEXT DEFAULT '',
    news_ids TEXT DEFAULT '[]',
    member_ids TEXT DEFAULT '[]',
    created_at INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS my_follows (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    ref TEXT NOT NULL,
    label TEXT DEFAULT '',
    meta_json TEXT DEFAULT '{}',
    created_at INTEGER DEFAULT 0,
    UNIQUE(kind, ref)
);
CREATE INDEX IF NOT EXISTS idx_my_follows_kind ON my_follows(kind, created_at);
CREATE TABLE IF NOT EXISTS source_status (
    source TEXT PRIMARY KEY,
    label TEXT DEFAULT '',
    state TEXT DEFAULT 'idle',
    message TEXT DEFAULT '',
    last_count INTEGER DEFAULT 0,
    updated_at INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS collection_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at INTEGER DEFAULT 0,
    finished_at INTEGER DEFAULT 0,
    status TEXT DEFAULT '',
    fetched INTEGER DEFAULT 0,
    new_count INTEGER DEFAULT 0,
    filtered_count INTEGER DEFAULT 0,
    duplicate_count INTEGER DEFAULT 0,
    message TEXT DEFAULT ''
);
"""


def _dict(row) -> dict | None:
    return dict(row) if row is not None else None


class Database:
    def __init__(self, path=None):
        self.path = str(path or (data_dir() / "siba_news.db"))
        self._lock = threading.RLock()
        self._local = threading.local()
        self.init_schema()

    # ------------------------------------------------------------------ basics
    def conn(self) -> sqlite3.Connection:
        c = getattr(self._local, "conn", None)
        if c is None:
            c = sqlite3.connect(self.path, timeout=30)
            c.row_factory = sqlite3.Row
            c.execute("PRAGMA journal_mode=WAL")
            c.execute("PRAGMA synchronous=NORMAL")
            c.execute("PRAGMA foreign_keys=ON")
            self._local.conn = c
        return c

    def close_thread_connection(self):
        c = getattr(self._local, "conn", None)
        if c is not None:
            c.close()
            self._local.conn = None

    def init_schema(self):
        with self._lock:
            c = self.conn()
            c.executescript(SCHEMA)
            # tolerant schema upgrade if a very early build lacked avatar_url
            cols = {r[1] for r in c.execute("PRAGMA table_info(members)").fetchall()}
            if "avatar_url" not in cols:
                # An early development schema accidentally contained a broken column
                # declaration; SQLite stored it as a column named "avat". Migrate both forms.
                for bad_name in ("avat ur_url", "avat"):
                    if bad_name in cols:
                        try:
                            c.execute(f'ALTER TABLE members RENAME COLUMN "{bad_name}" TO avatar_url')
                        except sqlite3.Error:
                            pass
                        break
            for col, ddl in (("merged_into", "INTEGER DEFAULT 0"), ("merged_sids", "TEXT DEFAULT '[]'")):
                if col not in cols:
                    c.execute(f"ALTER TABLE members ADD COLUMN {col} {ddl}")
            # History archive was introduced after v1.0.12; tolerate archives
            # created by interim builds before the biography provenance column.
            history_cols = {r[1] for r in c.execute("PRAGMA table_info(history_members)").fetchall()}
            if history_cols and "bio_source_json" not in history_cols:
                c.execute("ALTER TABLE history_members ADD COLUMN bio_source_json TEXT DEFAULT '{}'")
            # Older profiles can contain two official roster rows for the same
            # person (a home team plus a concurrent 兼任 posting), as well as
            # unrelated people who happen to share a name. Reconcile once at
            # startup so existing relations and photos follow the surviving id.
            self._reconcile_member_identities(c)
            c.commit()

    def execute(self, sql: str, params: Iterable = ()) -> int:
        with self._lock:
            c = self.conn()
            cur = c.execute(sql, tuple(params))
            c.commit()
            return cur.lastrowid

    def executemany(self, sql: str, seq: Iterable) -> None:
        with self._lock:
            c = self.conn()
            c.executemany(sql, seq)
            c.commit()

    def query(self, sql: str, params: Iterable = ()) -> list[dict]:
        cur = self.conn().execute(sql, tuple(params))
        return [dict(r) for r in cur.fetchall()]

    def one(self, sql: str, params: Iterable = ()) -> dict | None:
        return _dict(self.conn().execute(sql, tuple(params)).fetchone())

    def scalar(self, sql: str, params: Iterable = (), default=0):
        row = self.conn().execute(sql, tuple(params)).fetchone()
        if row is None or row[0] is None:
            return default
        return row[0]

    # ---------------------------------------------------------------- settings
    def seed_defaults(self):
        with self._lock:
            c = self.conn()
            for k, v in DEFAULT_SETTINGS.items():
                c.execute("INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)", (k, str(v)))
            if c.execute("SELECT COUNT(*) FROM filter_rules").fetchone()[0] == 0:
                ts = now_ts()
                for name, typ, pat, note, enabled in DEFAULT_RULES:
                    c.execute(
                        "INSERT INTO filter_rules(name,rule_type,pattern,enabled,note,is_builtin,created_at,updated_at) VALUES(?,?,?,?,?,1,?,?)",
                        (name, typ, pat, enabled, note, ts, ts),
                    )
            for key, label in (("douyin", "抖音"), ("bilibili", "B站"), ("toutiao", "今日头条"), ("weibo", "微博"), ("bing", "360资讯 · 公开搜索（替代原必应通道）"), ("xiaohongshu", "小红书 · 公开索引（非全站搜索）"), ("official", "SNH48 GROUP 官网")):
                c.execute("INSERT OR IGNORE INTO source_status(source,label,state,message,updated_at) VALUES(?,?,?,?,?)", (key, label, "idle", "尚未采集", 0))
            # Seamless in-place migration of the old Bing RSS status. Nothing
            # is deleted: the retired channel's row becomes the 360 source row
            # and is refreshed honestly on the next synchronisation.
            c.execute(
                "UPDATE source_status SET label=?, state='idle', message=?, updated_at=? "
                "WHERE source='bing' AND (label LIKE '必应%' OR state='error')",
                ("360资讯 · 公开搜索（替代原必应通道）", "原必应 RSS 通道已替换为 360 资讯公开搜索，同步后显示实测状态", now_ts()),
            )
            c.commit()

    def get_all_settings(self) -> dict:
        out = dict(DEFAULT_SETTINGS)
        for r in self.query("SELECT key,value FROM settings"):
            out[r["key"]] = r["value"]
        return out

    def get_setting(self, key: str, default: str = "") -> str:
        row = self.one("SELECT value FROM settings WHERE key=?", (key,))
        return row["value"] if row else default

    def set_setting(self, key: str, value: Any):
        self.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, str(value)))

    def set_settings(self, mapping: dict):
        with self._lock:
            c = self.conn()
            for k, v in mapping.items():
                c.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (k, str(v)))
            c.commit()

    # ------------------------------------------------------------ 我的心选 (local only)
    FOLLOW_KINDS = ("member", "cp", "team", "keyword")

    def list_follows(self, kind: str | None = None) -> list[dict]:
        """Return saved follows, keeping the four categories in insertion order."""
        if kind is not None and kind not in self.FOLLOW_KINDS:
            return []
        sql = "SELECT id, kind, ref, label, meta_json, created_at FROM my_follows"
        params: tuple = ()
        if kind is not None:
            sql += " WHERE kind=?"
            params = (kind,)
        sql += " ORDER BY created_at ASC, id ASC"
        rows = self.query(sql, params)
        for row in rows:
            try:
                meta = json.loads(row.get("meta_json") or "{}")
            except (TypeError, ValueError):
                meta = {}
            row["meta"] = meta if isinstance(meta, dict) else {}
        return rows

    def follow_keys(self) -> set[tuple[str, str]]:
        return {(str(r["kind"]), str(r["ref"])) for r in self.list_follows()}

    def is_followed(self, kind: str, ref: str) -> bool:
        return bool(self.one("SELECT 1 AS x FROM my_follows WHERE kind=? AND ref=?", (kind, str(ref))))

    def add_follow(self, kind: str, ref: str, label: str = "", meta: dict | None = None) -> bool:
        """Add or refresh one follow. Never creates duplicates; returns True when saved."""
        kind, ref = str(kind or ""), str(ref or "").strip()
        label = str(label or "").strip() or ref
        if kind not in self.FOLLOW_KINDS or not ref or not label:
            return False
        payload = json.dumps(meta or {}, ensure_ascii=False, separators=(",", ":"))
        self.execute(
            """INSERT INTO my_follows(kind,ref,label,meta_json,created_at) VALUES(?,?,?,?,?)
               ON CONFLICT(kind,ref) DO UPDATE SET label=excluded.label, meta_json=excluded.meta_json""",
            (kind, ref, label, payload, now_ts()),
        )
        return True

    def remove_follow(self, kind: str, ref: str) -> bool:
        with self._lock:
            c = self.conn()
            cur = c.execute("DELETE FROM my_follows WHERE kind=? AND ref=?", (str(kind), str(ref)))
            c.commit()
            return cur.rowcount > 0

    def toggle_follow(self, kind: str, ref: str, label: str = "", meta: dict | None = None) -> bool:
        """Return the new state: True if the item is now in 我的心选."""
        if self.is_followed(kind, ref):
            self.remove_follow(kind, ref)
            return False
        return self.add_follow(kind, ref, label, meta)

    # ------------------------------------------------- historical members archive
    # This archive is an offline, curated public-data index for people who are
    # no longer on the official roster. Keep it fully independent from the
    # live ``members`` tables: those power news attribution, galleries and
    # official sync counts.
    _HISTORY_FIELDS = (
        "name", "name_source", "pinyin", "pinyin_key", "division", "category",
        "category_label", "roster_section", "team", "join_period", "birthday",
        "birth_place", "exit_date", "exit_event", "exit_date_text", "ranking", "remark",
        "intro", "bio_source_json", "trajectory_json", "sources_json", "avatar_file",
        "avatar_source_url", "avatar_image_url", "avatar_credit",
        "avatar_license", "avatar_license_url", "avatar_description_url",
    )

    def seed_history_members(self, payload: dict) -> dict:
        """Import/update the bundled archive without touching live member data."""
        records = list(payload.get("records") or [])
        if not records:
            return {"added": 0, "updated": 0, "total": int(self.scalar("SELECT COUNT(*) FROM history_members", default=0))}
        fingerprint = sha1(json.dumps(records, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
        with self._lock:
            before = int(self.scalar("SELECT COUNT(*) FROM history_members", default=0))
            if self.get_setting("history_seed_hash", "") == fingerprint and before == len(records):
                return {"added": 0, "updated": 0, "total": before}
            c = self.conn()
            ts = now_ts()
            cols = ", ".join(self._HISTORY_FIELDS)
            marks = ", ".join("?" for _ in self._HISTORY_FIELDS)
            updates = ", ".join(f"{name}=excluded.{name}" for name in self._HISTORY_FIELDS if name != "name")
            for rec in records:
                values: list[Any] = []
                for name in self._HISTORY_FIELDS:
                    if name == "bio_source_json":
                        value = json.dumps(rec.get("bio_source") or {}, ensure_ascii=False)
                    elif name == "trajectory_json":
                        value: Any = json.dumps(rec.get("trajectory") or [], ensure_ascii=False)
                    elif name == "sources_json":
                        value = json.dumps(rec.get("sources") or [], ensure_ascii=False)
                    else:
                        value = str(rec.get(name) or "")
                    values.append(value)
                c.execute(
                    f"INSERT INTO history_members({cols},updated_at) VALUES({marks},?) "
                    f"ON CONFLICT(name) DO UPDATE SET {updates},updated_at=excluded.updated_at",
                    (*values, ts),
                )
            meta = {
                "history_seed_hash": fingerprint,
                "history_snapshot_title": str(payload.get("title") or ""),
                "history_snapshot_generated_at": str(payload.get("generated_at") or ""),
                "history_snapshot_notice": str(payload.get("notice") or ""),
                "history_snapshot_sources": json.dumps(payload.get("sources") or [], ensure_ascii=False),
                "history_snapshot_total": str(len(records)),
            }
            for k, v in meta.items():
                c.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (k, v))
            c.commit()
            after = int(self.scalar("SELECT COUNT(*) FROM history_members", default=0))
        return {"added": max(0, after - before), "updated": len(records), "total": after}

    @staticmethod
    def _history_like(term: str) -> str:
        return "%" + str(term).replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"

    def _history_where(self, division: str = "", category: str = "", search: str = "") -> tuple[str, list[Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if division:
            clauses.append("division=?")
            params.append(division)
        if category:
            # The public archive distinguishes 往期预备生 from
            # 往期预备及非正式成员, both of which share the coarse trainee key.
            clauses.append("category_label=?")
            params.append(category)
        text_fields = (
            "name", "name_source", "pinyin", "pinyin_key", "division", "category_label",
            "roster_section", "team", "join_period", "birthday", "birth_place", "exit_date",
            "exit_date_text", "exit_event", "ranking", "remark", "intro",
        )
        # Every whitespace-separated term must match at least one field. This
        # makes combined queries such as “SNH48 二期” or “sun rui” work.
        for raw in re.split(r"\s+", str(search or "").strip()):
            term = raw.strip()
            if not term:
                continue
            like = self._history_like(term)
            alternatives = [f"COALESCE({field},'') LIKE ? ESCAPE '\\'" for field in text_fields]
            params.extend([like] * len(text_fields))
            compact = re.sub(r"\s+", "", term).lower()
            if compact and compact != term.lower():
                alternatives.append("LOWER(COALESCE(pinyin_key,'')) LIKE ? ESCAPE '\\'")
                params.append(self._history_like(compact))
            clauses.append("(" + " OR ".join(alternatives) + ")")
        return (" WHERE " + " AND ".join(clauses)) if clauses else "", params

    def query_history_members(self, division: str = "", category: str = "", search: str = "", limit: int = 5000, offset: int = 0) -> list[dict]:
        where, params = self._history_where(division, category, search)
        rows = self.query(
            f"SELECT * FROM history_members{where} ORDER BY id ASC LIMIT ? OFFSET ?",
            (*params, max(1, int(limit)), max(0, int(offset))),
        )
        for row in rows:
            for source, target in (("bio_source_json", "bio_source"), ("trajectory_json", "trajectory"), ("sources_json", "sources")):
                try:
                    is_dict = target == "bio_source"
                    value = json.loads(row.get(source) or ("{}" if is_dict else "[]"))
                    row[target] = value if isinstance(value, dict if is_dict else list) else ({} if is_dict else [])
                except (TypeError, ValueError):
                    row[target] = {} if target == "bio_source" else []
        return rows

    def count_history_members(self, division: str = "", category: str = "", search: str = "") -> int:
        where, params = self._history_where(division, category, search)
        return int(self.scalar(f"SELECT COUNT(*) FROM history_members{where}", params, 0))

    def get_history_member(self, member_id: int) -> dict | None:
        row = self.one("SELECT * FROM history_members WHERE id=?", (int(member_id),))
        if not row:
            return None
        for source, target in (("bio_source_json", "bio_source"), ("trajectory_json", "trajectory"), ("sources_json", "sources")):
            try:
                is_dict = target == "bio_source"
                value = json.loads(row.get(source) or ("{}" if is_dict else "[]"))
                row[target] = value if isinstance(value, dict if is_dict else list) else ({} if is_dict else [])
            except (TypeError, ValueError):
                row[target] = {} if target == "bio_source" else []
        return row

    def history_stats(self) -> dict:
        total = int(self.scalar("SELECT COUNT(*) FROM history_members", default=0))
        portraits = int(self.scalar("SELECT COUNT(*) FROM history_members WHERE COALESCE(avatar_file,'')<>''", default=0))
        biographies = int(self.scalar("SELECT COUNT(*) FROM history_members WHERE COALESCE(intro,'')<>'' AND COALESCE(bio_source_json,'{}')<>'{}'", default=0))
        divisions = {r["division"]: int(r["n"]) for r in self.query("SELECT division, COUNT(*) AS n FROM history_members GROUP BY division")}
        categories = {r["category_label"]: int(r["n"]) for r in self.query("SELECT category_label, COUNT(*) AS n FROM history_members GROUP BY category_label")}
        return {"total": total, "portraits": portraits, "biographies": biographies, "divisions": divisions, "categories": categories}

    # ----------------------------------------------------------------- members
    def divisions(self) -> list[str]:
        return [r["name"] for r in self.query("SELECT name FROM divisions ORDER BY sort, id")]

    def teams(self, division: str | None = None) -> list[str]:
        if division:
            return [r["name"] for r in self.query("SELECT name FROM teams WHERE division=? ORDER BY name", (division,))]
        return [r["name"] for r in self.query("SELECT DISTINCT name FROM teams ORDER BY name")]

    def _ensure_division_team(self, c: sqlite3.Connection, division: str, team: str):
        from .member_utils import DIVISION_ORDER
        if division:
            sort = DIVISION_ORDER.index(division) if division in DIVISION_ORDER else 90
            c.execute("INSERT OR IGNORE INTO divisions(name,sort) VALUES(?,?)", (division, sort))
        if division and team:
            c.execute("INSERT OR IGNORE INTO teams(division,name) VALUES(?,?)", (division, team))

    @staticmethod
    def _member_identity_key(row: dict):
        """A conservative identity key for official roster rows.

        Roster rows use a distinct sid per team posting. A concurrent 兼任
        posting repeats the same name, birthday and join date; distinct people
        with the same name in the official data differ on those fields and
        must remain separate. Missing fields therefore never trigger a merge.
        """
        name = re.sub(r"\s+", "", str(row.get("name") or "")).casefold()
        birthday = re.sub(r"\D", "", str(row.get("birthday") or "")).lstrip("0")
        joined = re.sub(r"\D", "", str(row.get("join_date") or ""))
        if not name or not birthday or not joined:
            return None
        return name, birthday, joined

    @staticmethod
    def _canonical_pick_key(row: dict):
        status = str(row.get("status") or "")
        rank = {"在团": 0, "毕业": 1, "荣誉毕业生": 1, "暂休": 2}.get(status, 3)
        division = str(row.get("division") or "").upper()
        return (rank, division == "IDFT", division == "SNH48", int(row.get("id") or 0))

    def _reconcile_member_identities(self, c: sqlite3.Connection) -> dict:
        """Collapse repeated official postings of one person onto a canonical row.

        Raw roster rows stay in the table (so future official syncs can update
        each sid) but duplicate postings point at the surviving profile. News
        relations and photos are repointed so every list, statistic and gallery
        exposes each person only once.
        """
        rows = [dict(r) for r in c.execute("SELECT * FROM members WHERE is_manual=0 ORDER BY id").fetchall()]
        groups: dict[tuple, list[dict]] = {}
        for row in rows:
            key = self._member_identity_key(row)
            groups.setdefault(key if key is not None else ("__unique__", int(row["id"])), []).append(row)
        merged_people = 0
        for grp in groups.values():
            grp.sort(key=self._canonical_pick_key)
            canonical = grp[0]
            canon_id = int(canonical["id"])
            duplicates = grp[1:]
            with_sids = json.dumps([str(r["sid"]) for r in duplicates], ensure_ascii=False)
            c.execute("UPDATE members SET merged_into=0, merged_sids=? WHERE id=?", (with_sids, canon_id))
            for d in duplicates:
                c.execute("UPDATE members SET merged_into=?, merged_sids='[]' WHERE id=?", (canon_id, int(d["id"])))
            if not duplicates:
                continue
            merged_people += 1
            dup_ids = [int(d["id"]) for d in duplicates]
            marks = ",".join("?" for _ in dup_ids)
            # Move news relationships, dropping a duplicate relation if the news
            # item was already linked to the canonical profile.
            c.execute(f"UPDATE OR IGNORE news_members SET member_id=? WHERE member_id IN ({marks})", [canon_id] + dup_ids)
            c.execute(f"DELETE FROM news_members WHERE member_id IN ({marks})", dup_ids)
            # The canonical official portrait survives; the secondary posting's
            # identical-role roster portrait is hidden rather than shown twice.
            for row in grp:
                avatar = str(row.get("avatar_url") or "").strip()
                if avatar:
                    c.execute(
                        "UPDATE photos SET is_duplicate=? WHERE member_id=? AND url=?",
                        (0 if int(row["id"]) == canon_id else 1, int(row["id"]), avatar),
                    )
            c.execute(f"UPDATE photos SET member_id=? WHERE member_id IN ({marks})", [canon_id] + dup_ids)
        return {"merged_people": merged_people}

    def _canonical_member_id(self, c: sqlite3.Connection, member_id: int) -> int:
        current = int(member_id or 0)
        seen = set()
        while current and current not in seen:
            seen.add(current)
            row = c.execute("SELECT id,merged_into FROM members WHERE id=?", (current,)).fetchone()
            if row is None:
                return current
            target = int(row["merged_into"] or 0)
            if not target:
                return int(row["id"])
            current = target
        return current

    def upsert_official_members(self, rows: list[dict], fetched_at: int | None = None) -> dict:
        """Merge official records without overwriting manually supplemented fields."""
        ts = fetched_at or now_ts()
        added = updated = 0
        fields = ["name", "pinyin", "abbr", "nickname", "division", "team", "raw_team", "status_raw", "join_date", "birthday", "height", "star_sign", "birth_place", "blood_type", "specialty", "hobby", "company", "catch_phrase", "weibo_uid", "ranking", "raw_experience", "avatar_url"]
        with self._lock:
            c = self.conn()
            for raw in rows:
                sid = str(raw.get("sid") or "").strip()
                if not sid:
                    continue
                normalized = raw if "name" in raw and "sid" in raw and "status" in raw and "division" in raw else None
                if normalized is None:
                    from .member_utils import normalize_member
                    normalized = normalize_member(raw)
                existing = _dict(c.execute("SELECT * FROM members WHERE sid=?", (sid,)).fetchone())
                self._ensure_division_team(c, normalized.get("division") or "", normalized.get("team") or "")
                if existing is None:
                    c.execute(
                        """INSERT INTO members(sid,name,pinyin,abbr,aliases,nickname,division,team,raw_team,status,status_raw,join_date,birthday,height,star_sign,birth_place,blood_type,specialty,hobby,company,catch_phrase,bio,weibo_uid,ranking,avatar_url,raw_experience,history_json,raw_json,source,is_manual,created_at,updated_at)
                           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (sid, normalized.get("name") or sid, normalized.get("pinyin", ""), normalized.get("abbr", ""), normalized.get("aliases", ""), normalized.get("nickname", ""), normalized.get("division", ""), normalized.get("team", ""), normalized.get("raw_team", ""), normalized.get("status", "未知"), normalized.get("status_raw", ""), normalized.get("join_date", ""), normalized.get("birthday", ""), normalized.get("height", ""), normalized.get("star_sign", ""), normalized.get("birth_place", ""), normalized.get("blood_type", ""), normalized.get("specialty", ""), normalized.get("hobby", ""), normalized.get("company", ""), normalized.get("catch_phrase", ""), normalized.get("bio", ""), normalized.get("weibo_uid", "0"), normalized.get("ranking", "0"), normalized.get("avatar_url", ""), normalized.get("raw_experience", ""), history_to_json(normalized.get("history") or []), json.dumps(raw, ensure_ascii=False), normalized.get("source") or "SNH48 GROUP 官网公开资料", 0, ts, ts),
                    )
                    added += 1
                    continue
                manual = json.loads(existing.get("manual_fields") or "{}")
                sets, vals = [], []
                for f in fields:
                    if f in manual:
                        continue
                    sets.append(f"{f}=?")
                    vals.append(normalized.get(f, ""))
                if normalized.get("status_raw") and "status" not in manual:
                    sets.append("status=?")
                    vals.append(normalized.get("status", existing.get("status") or "未知"))
                if "history_json" not in manual:
                    sets.append("history_json=?")
                    vals.append(history_to_json(normalized.get("history") or []))
                sets.extend(["raw_json=?", "source=?", "updated_at=?"])
                vals.extend([json.dumps(raw, ensure_ascii=False), existing.get("source") if manual else "SNH48 GROUP 官网公开资料", ts, sid])
                c.execute(f"UPDATE members SET {', '.join(sets)} WHERE sid=?", vals)
                updated += 1
            reconciled = self._reconcile_member_identities(c)
            c.commit()
        return {"added": added, "updated": updated, **reconciled}

    def get_members(self, status: str = "全部", division: str = "", team: str = "", search: str = "", limit: int = 80, offset: int = 0) -> list[dict]:
        where, params = ["m.merged_into=0"], []
        if status and status != "全部":
            where.append("EXISTS(SELECT 1 FROM members mf WHERE (mf.id=m.id OR mf.merged_into=m.id) AND mf.status=?)")
            params.append(status)
        if division:
            where.append("EXISTS(SELECT 1 FROM members mf WHERE (mf.id=m.id OR mf.merged_into=m.id) AND mf.division=?)")
            params.append(division)
        if team:
            where.append("EXISTS(SELECT 1 FROM members mf WHERE (mf.id=m.id OR mf.merged_into=m.id) AND mf.team=?)")
            params.append(team)
        if search:
            like = f"%{search.strip()}%"
            where.append("(m.name LIKE ? OR m.pinyin LIKE ? OR m.aliases LIKE ? OR m.nickname LIKE ? OR m.abbr LIKE ? OR m.team LIKE ?)")
            params.extend([like] * 6)
        sql = f"""SELECT m.*, EXISTS(SELECT 1 FROM favorites f JOIN news_members nm ON nm.news_id=f.news_id WHERE nm.member_id=m.id) AS has_favorite FROM members m WHERE {' AND '.join(where)}
                  ORDER BY CASE m.status WHEN '在团' THEN 0 WHEN '毕业' THEN 1 WHEN '暂休' THEN 2 ELSE 3 END,
                  CASE WHEN COALESCE(m.ranking,'0') IN ('0','') THEN 1 ELSE 0 END, CAST(COALESCE(NULLIF(m.ranking,'0'),'999') AS INTEGER) ASC, m.pinyin COLLATE NOCASE ASC, m.id ASC
                  LIMIT ? OFFSET ?"""
        return self.query(sql, params + [limit, offset])

    def count_members(self, status: str = "全部", division: str = "", team: str = "", search: str = "") -> int:
        where, params = ["merged_into=0"], []
        if status and status != "全部":
            where.append("EXISTS(SELECT 1 FROM members mf WHERE (mf.id=members.id OR mf.merged_into=members.id) AND mf.status=?)")
            params.append(status)
        if division:
            where.append("EXISTS(SELECT 1 FROM members mf WHERE (mf.id=members.id OR mf.merged_into=members.id) AND mf.division=?)")
            params.append(division)
        if team:
            where.append("EXISTS(SELECT 1 FROM members mf WHERE (mf.id=members.id OR mf.merged_into=members.id) AND mf.team=?)")
            params.append(team)
        if search:
            like = f"%{search.strip()}%"
            where.append("(name LIKE ? OR pinyin LIKE ? OR aliases LIKE ? OR nickname LIKE ? OR abbr LIKE ? OR team LIKE ?)")
            params.extend([like] * 6)
        return int(self.scalar(f"SELECT COUNT(*) FROM members WHERE {' AND '.join(where)}", params, 0))

    def member_status_counts(self) -> dict:
        rows = self.query("SELECT status, COUNT(*) AS c FROM members WHERE merged_into=0 GROUP BY status")
        return {r["status"]: r["c"] for r in rows}

    def get_member(self, member_id: int) -> dict | None:
        with self._lock:
            c = self.conn()
            canon_id = self._canonical_member_id(c, int(member_id or 0))
            row = _dict(c.execute("SELECT * FROM members WHERE id=?", (canon_id,)).fetchone())
            if not row:
                return None
            group_rows = [dict(r) for r in c.execute("SELECT * FROM members WHERE id=? OR merged_into=? ORDER BY id", (canon_id, canon_id)).fetchall()]
        # A merged posting may be the row carrying the official Weibo UID.
        # Prefer any validated UID from this person's group over the canonical
        # row's placeholder "0"; never infer an account from a name.
        if not normalize_weibo_uid(row.get("weibo_uid")):
            for peer in group_rows:
                uid = normalize_weibo_uid(peer.get("weibo_uid"))
                if uid:
                    row["weibo_uid"] = uid
                    break
        try:
            row["merged_sids"] = json.loads(row.get("merged_sids") or "[]")
        except Exception:
            row["merged_sids"] = []
        row["affiliations"] = [
            {"id": int(r["id"]), "sid": r.get("sid") or "", "division": r.get("division") or "", "team": r.get("team") or "", "status": r.get("status") or "", "avatar_url": r.get("avatar_url") or ""}
            for r in group_rows
        ]
        # Official postings are snapshots of the same career. Start from the
        # richest timeline and append any genuinely new event from another
        # posting (matched loosely to absorb punctuation/spacing differences).
        from difflib import SequenceMatcher
        histories = [(len(history_from_json(r.get("history_json"))), int(r["id"]) == canon_id, history_from_json(r.get("history_json"))) for r in group_rows]
        histories.sort(key=lambda x: (-x[0], not x[1]))
        base = histories[0][2] if histories else []
        merged = [dict(e) for e in base]
        norm = lambda s: re.sub(r"[\s·,，。;；:：（）()\-]", "", str(s or "")).casefold()
        for _, _, events in histories[1:]:
            for ev in events:
                if not isinstance(ev, dict):
                    continue
                candidate = str(ev.get("text") or "")
                duplicate = False
                for existing in merged:
                    if str(existing.get("start") or "") == str(ev.get("start") or "") and str(existing.get("type") or "") == str(ev.get("type") or ""):
                        a, b = norm(existing.get("text")), norm(candidate)
                        if a == b or SequenceMatcher(None, a, b).ratio() >= 0.82:
                            duplicate = True
                            break
                if not duplicate:
                    merged.append(dict(ev))
        # Keep the official chronology stable inside equal dates.
        merged.sort(key=lambda ev: str(ev.get("start") or "9999-99-99"))
        row["history"] = merged
        row["history_total"] = len(merged)
        row["manual_fields"] = json.loads(row.get("manual_fields") or "{}")
        return row

    def get_member_by_sid(self, sid: str) -> dict | None:
        row = self.one("SELECT * FROM members WHERE sid=?", (str(sid),))
        return row

    def get_members_by_ids(self, ids: list[int]) -> list[dict]:
        if not ids:
            return []
        with self._lock:
            c = self.conn()
            canonical_ids = list(dict.fromkeys(self._canonical_member_id(c, int(i)) for i in ids))
        marks = ",".join("?" for _ in canonical_ids)
        rows = self.query(f"SELECT * FROM members WHERE id IN ({marks})", canonical_ids)
        order = {int(i): n for n, i in enumerate(canonical_ids)}
        rows.sort(key=lambda r: order.get(r["id"], 0))
        return rows

    def update_member_manual(self, member_id: int, changes: dict) -> bool:
        member_id = self._canonical_member_id(self.conn(), int(member_id))
        allowed = {"aliases", "nickname", "status", "division", "team", "birthday", "join_date", "height", "star_sign", "birth_place", "blood_type", "specialty", "hobby", "catch_phrase", "bio", "pinyin", "name", "history_json"}
        member = self.one("SELECT * FROM members WHERE id=?", (member_id,))
        if not member:
            return False
        manual = json.loads(member.get("manual_fields") or "{}")
        sets, vals = [], []
        for k, v in changes.items():
            if k not in allowed:
                continue
            if k == "history_json":
                manual["history_json"] = True
            else:
                manual[k] = True
            sets.append(f"{k}=?")
            vals.append(v)
        if not sets:
            return False
        with self._lock:
            c = self.conn()
            self._ensure_division_team(c, changes.get("division", member.get("division")), changes.get("team", member.get("team")))
            sets.extend(["manual_fields=?", "source=?", "updated_at=?"])
            vals.extend([json.dumps(manual, ensure_ascii=False), "官网公开资料 + 人工补录" if not member.get("is_manual") else "人工补录", now_ts(), member_id])
            c.execute(f"UPDATE members SET {', '.join(sets)} WHERE id=?", vals)
            c.commit()
        return True

    def add_manual_member(self, data: dict) -> int:
        ts = now_ts()
        sid = data.get("sid") or f"manual_{ts}_{int.from_bytes(os_urandom(2), 'big')}"
        history = data.get("history") or []
        with self._lock:
            c = self.conn()
            self._ensure_division_team(c, data.get("division", "其他"), data.get("team", "未分队"))
            cur = c.execute(
                """INSERT INTO members(sid,name,pinyin,abbr,aliases,nickname,division,team,raw_team,status,status_raw,join_date,birthday,height,star_sign,birth_place,blood_type,specialty,hobby,company,catch_phrase,bio,weibo_uid,ranking,avatar_url,raw_experience,history_json,manual_fields,raw_json,source,is_manual,created_at,updated_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (sid, data.get("name") or "未命名成员", data.get("pinyin", ""), data.get("abbr", ""), data.get("aliases", ""), data.get("aliases", ""), data.get("division", "其他"), data.get("team", "未分队"), data.get("team", ""), data.get("status", "未知"), "manual", data.get("join_date", ""), data.get("birthday", ""), data.get("height", ""), data.get("star_sign", ""), data.get("birth_place", ""), data.get("blood_type", ""), data.get("specialty", ""), data.get("hobby", ""), data.get("company", ""), data.get("catch_phrase", ""), data.get("bio", ""), "0", "0", "", "", history_to_json(history), "{}", "{}", "人工补录", 1, ts, ts),
            )
            c.commit()
            return int(cur.lastrowid)

    # ------------------------------------------------------------------- rules
    def get_rules(self) -> list[dict]:
        return self.query("SELECT * FROM filter_rules ORDER BY enabled DESC, id ASC")

    def save_rule(self, rule: dict, rule_id: int | None = None) -> int:
        ts = now_ts()
        name = (rule.get("name") or "").strip() or "未命名规则"
        typ = rule.get("rule_type") or "keyword"
        pattern = rule.get("pattern") or ""
        enabled = 1 if rule.get("enabled", True) else 0
        note = rule.get("note") or ""
        if rule_id:
            self.execute("UPDATE filter_rules SET name=?,rule_type=?,pattern=?,enabled=?,note=?,updated_at=? WHERE id=?", (name, typ, pattern, enabled, note, ts, rule_id))
            return int(rule_id)
        return self.execute("INSERT INTO filter_rules(name,rule_type,pattern,enabled,note,is_builtin,created_at,updated_at) VALUES(?,?,?,?,?,0,?,?)", (name, typ, pattern, enabled, note, ts, ts))

    def toggle_rule(self, rule_id: int, enabled: bool):
        self.execute("UPDATE filter_rules SET enabled=?,updated_at=? WHERE id=?", (1 if enabled else 0, now_ts(), rule_id))

    def delete_rule(self, rule_id: int):
        self.execute("DELETE FROM filter_rules WHERE id=?", (rule_id,))

    def get_blocked_accounts(self) -> list[dict]:
        return self.query("SELECT * FROM blocked_accounts ORDER BY id DESC")

    def add_blocked_account(self, account: str):
        account = (account or "").strip()
        if account:
            self.execute("INSERT OR IGNORE INTO blocked_accounts(account,created_at) VALUES(?,?)", (account, now_ts()))

    def remove_blocked_account(self, account_id: int):
        self.execute("DELETE FROM blocked_accounts WHERE id=?", (account_id,))

    def log_filtered(self, item: dict, rule_id: int, rule_name: str, reason: str):
        self.execute(
            "INSERT INTO filtered_logs(url_hash,title_hash,payload_json,rule_id,rule_name,reason,filtered_at) VALUES(?,?,?,?,?,?,?)",
            (item.get("url_hash", ""), item.get("title_hash", ""), json.dumps(item, ensure_ascii=False), rule_id, rule_name, reason, now_ts()),
        )

    def get_filtered_logs(self, only_active: bool = True, limit: int = 300) -> list[dict]:
        where = "WHERE restored_at=0" if only_active else ""
        rows = self.query(f"SELECT * FROM filtered_logs {where} ORDER BY filtered_at DESC, id DESC LIMIT ?", (limit,))
        for r in rows:
            try:
                r["item"] = json.loads(r["payload_json"])
            except Exception:
                r["item"] = {}
        return rows

    def count_filtered(self) -> int:
        return int(self.scalar("SELECT COUNT(*) FROM filtered_logs WHERE restored_at=0"))

    # -------------------------------------------------------------------- news
    def news_exists(self, url_hash: str, title_hash: str) -> bool:
        return self.conn().execute("SELECT 1 FROM news WHERE url_hash=? OR title_hash=?", (url_hash, title_hash)).fetchone() is not None

    def insert_news(self, item: dict, relations: list[dict] | None = None, photos: list[dict] | None = None) -> int | None:
        ts = now_ts()
        with self._lock:
            c = self.conn()
            if c.execute("SELECT 1 FROM news WHERE url_hash=? OR title_hash=?", (item["url_hash"], item["title_hash"])).fetchone():
                return None
            cur = c.execute(
                """INSERT INTO news(url,url_hash,title_hash,title,summary,author,platform,source_name,published_at,fetched_at,image_url,engagement_json,heat,is_seed,created_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (item["url"], item["url_hash"], item["title_hash"], item["title"], item.get("summary", ""), item.get("author", ""), item.get("platform", "news"), item.get("source_name", ""), int(item.get("published_at") or ts), int(item.get("fetched_at") or ts), item.get("image_url", ""), json.dumps(item.get("engagement") or {}, ensure_ascii=False), float(item.get("heat") or 0), 1 if item.get("is_seed") else 0, ts),
            )
            nid = int(cur.lastrowid)
            for rel in relations or []:
                c.execute("INSERT OR REPLACE INTO news_members(news_id,member_id,confidence,method,ambiguous) VALUES(?,?,?,?,?)", (nid, rel["member_id"], rel.get("confidence", 0.6), rel.get("method", "name"), 1 if rel.get("ambiguous") else 0))
            for photo in photos or []:
                self._insert_photo(c, photo, nid)
            c.commit()
            return nid

    def _insert_photo(self, c: sqlite3.Connection, photo: dict, news_id: int = 0) -> int | None:
        url = (photo.get("url") or "").strip()
        if not url or url.startswith("data:"):
            return None
        uh = photo.get("url_hash") or sha1(url)
        if c.execute("SELECT 1 FROM photos WHERE url_hash=?", (uh,)).fetchone():
            return None
        cur = c.execute(
            """INSERT INTO photos(url,url_hash,member_id,news_id,title,source,source_url,published_at,cached_path,phash,is_seed,created_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
            (url, uh, int(photo.get("member_id") or 0), int(news_id or photo.get("news_id") or 0), photo.get("title", ""), photo.get("source", ""), photo.get("source_url", ""), int(photo.get("published_at") or 0), photo.get("cached_path", ""), photo.get("phash", ""), 1 if photo.get("is_seed") else 0, now_ts()),
        )
        return int(cur.lastrowid)

    def add_photo(self, photo: dict) -> int | None:
        with self._lock:
            c = self.conn()
            pid = self._insert_photo(c, photo, photo.get("news_id") or 0)
            c.commit()
            return pid

    def _news_filters(self, f: dict) -> tuple[str, list]:
        where, params = ["1=1"], []
        ranges = {"today": 0, "3d": 3, "7d": 7}
        rng = f.get("range") or "all"
        if rng in ranges:
            from datetime import datetime, timedelta
            now = datetime.now()
            if rng == "today":
                start = now.replace(hour=0, minute=0, second=0, microsecond=0)
            else:
                start = now - timedelta(days=ranges[rng])
            where.append("n.published_at>=?")
            params.append(int(start.timestamp()))
        platforms = f.get("platforms")
        if platforms is not None:
            if not platforms:
                where.append("1=0")
            else:
                where.append("n.platform IN (%s)" % ",".join("?" for _ in platforms))
                params.extend(platforms)
        member_conditions = []
        member_params = []
        if f.get("member_id"):
            member_conditions.append("nm.member_id=?")
            member_params.append(self._canonical_member_id(self.conn(), int(f["member_id"])))
        if f.get("division"):
            member_conditions.append("m.division=?")
            member_params.append(f["division"])
        if f.get("team"):
            member_conditions.append("m.team=?")
            member_params.append(f["team"])
        if f.get("status") and f["status"] != "全部":
            member_conditions.append("m.status=?")
            member_params.append(f["status"])
        if f.get("confirmed_only"):
            member_conditions.append("nm.ambiguous=0")
        if member_conditions:
            where.append("EXISTS (SELECT 1 FROM news_members nm JOIN members m ON m.id=nm.member_id WHERE nm.news_id=n.id AND %s)" % " AND ".join(member_conditions))
            params.extend(member_params)
        if f.get("favorites_only"):
            where.append("EXISTS (SELECT 1 FROM favorites f WHERE f.news_id=n.id)")
        q = (f.get("search") or "").strip()
        if q:
            like = f"%{q}%"
            where.append("(n.title LIKE ? OR n.summary LIKE ? OR n.author LIKE ? OR n.source_name LIKE ? OR EXISTS (SELECT 1 FROM news_members nm2 JOIN members m2 ON m2.id=nm2.member_id WHERE nm2.news_id=n.id AND (m2.name LIKE ? OR m2.aliases LIKE ?)))")
            params.extend([like] * 6)
        return " AND ".join(where), params

    def query_news(self, f: dict | None = None, limit: int = 15, offset: int = 0) -> list[dict]:
        f = f or {}
        where, params = self._news_filters(f)
        order = "n.published_at DESC, n.id DESC" if (f.get("sort") or "heat") == "time" else "n.heat DESC, n.published_at DESC, n.id DESC"
        sql = f"SELECT n.*, EXISTS(SELECT 1 FROM favorites fv WHERE fv.news_id=n.id) AS is_favorite, EXISTS(SELECT 1 FROM news_members nm3 WHERE nm3.news_id=n.id AND nm3.ambiguous=1) AS has_ambiguous FROM news n WHERE {where} ORDER BY {order} LIMIT ? OFFSET ?"
        return self.query(sql, params + [limit, offset])

    def count_news(self, f: dict | None = None) -> int:
        where, params = self._news_filters(f or {})
        return int(self.scalar(f"SELECT COUNT(*) FROM news n WHERE {where}", params, 0))

    def news_stats(self) -> dict:
        from datetime import datetime
        start = int(datetime.now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp())
        return {
            "total": int(self.scalar("SELECT COUNT(*) FROM news", default=0)),
            "today": int(self.scalar("SELECT COUNT(*) FROM news WHERE published_at>=?", (start,), 0)),
            "members": int(self.scalar("SELECT COUNT(DISTINCT member_id) FROM news_members", default=0)),
            "sources": int(self.scalar("SELECT COUNT(DISTINCT platform) FROM news", default=0)),
            "filtered": self.count_filtered(),
            "photos": int(self.scalar("SELECT COUNT(*) FROM photos WHERE is_duplicate=0", default=0)),
        }

    def news_by_ids(self, ids: list[int]) -> list[dict]:
        if not ids:
            return []
        marks = ",".join("?" for _ in ids)
        rows = self.query(f"SELECT n.*, EXISTS(SELECT 1 FROM favorites fv WHERE fv.news_id=n.id) AS is_favorite FROM news n WHERE n.id IN ({marks})", ids)
        order = {int(x): i for i, x in enumerate(ids)}
        rows.sort(key=lambda r: order.get(r["id"], 0))
        return rows

    def news_members_map(self, news_ids: list[int]) -> dict[int, list[dict]]:
        out: dict[int, list[dict]] = {int(i): [] for i in news_ids}
        if not news_ids:
            return out
        marks = ",".join("?" for _ in news_ids)
        rows = self.query(
            f"""SELECT nm.news_id, nm.confidence, nm.method, nm.ambiguous, m.id AS member_id, m.name, m.division, m.team, m.status, m.avatar_url, m.sid
                FROM news_members nm JOIN members m ON m.id=nm.member_id WHERE nm.news_id IN ({marks}) ORDER BY nm.ambiguous ASC, nm.confidence DESC, m.name""",
            news_ids,
        )
        for r in rows:
            out[int(r["news_id"])].append(r)
        return out

    def toggle_favorite(self, news_id: int) -> bool:
        if self.one("SELECT 1 AS x FROM favorites WHERE news_id=?", (news_id,)):
            self.execute("DELETE FROM favorites WHERE news_id=?", (news_id,))
            return False
        self.execute("INSERT INTO favorites(news_id,created_at) VALUES(?,?)", (news_id, now_ts()))
        return True

    def daily_counts(self) -> int:
        return int(self.scalar("SELECT COUNT(*) FROM news WHERE fetched_at>=?", (now_ts() - 86400,), 0))

    # ------------------------------------------------------------------ photos
    def query_photos(self, member_id: int = 0, source: str = "", search: str = "", limit: int = 30, offset: int = 0) -> list[dict]:
        where, params = ["p.is_duplicate=0"], []
        if member_id:
            where.append("p.member_id=?")
            params.append(self._canonical_member_id(self.conn(), int(member_id)))
        if source:
            if source == "official":
                where.append("p.source LIKE '%官方%'")
            else:
                where.append("p.source LIKE ?")
                params.append(f"%{source}%")
        if search:
            like = f"%{search.strip()}%"
            where.append("(p.title LIKE ? OR p.source LIKE ? OR m.name LIKE ? OR m.aliases LIKE ?)")
            params.extend([like] * 4)
        sql = f"""SELECT p.*, COALESCE(m.name,'') AS member_name, COALESCE(m.division,'') AS member_division, COALESCE(m.team,'') AS member_team
                  FROM photos p LEFT JOIN members m ON m.id=p.member_id WHERE {' AND '.join(where)}
                  ORDER BY CASE WHEN p.source LIKE '%官方%' THEN 1 ELSE 0 END, p.published_at DESC, p.id DESC LIMIT ? OFFSET ?"""
        return self.query(sql, params + [limit, offset])

    def count_photos(self, member_id: int = 0, source: str = "", search: str = "") -> int:
        where, params = ["p.is_duplicate=0"], []
        if member_id:
            where.append("p.member_id=?")
            params.append(self._canonical_member_id(self.conn(), int(member_id)))
        if source:
            if source == "official":
                where.append("p.source LIKE '%官方%'")
            else:
                where.append("p.source LIKE ?")
                params.append(f"%{source}%")
        if search:
            like = f"%{search.strip()}%"
            where.append("(p.title LIKE ? OR p.source LIKE ? OR m.name LIKE ? OR m.aliases LIKE ?)")
            params.extend([like] * 4)
        return int(self.scalar(f"SELECT COUNT(*) FROM photos p LEFT JOIN members m ON m.id=p.member_id WHERE {' AND '.join(where)}", params, 0))

    def get_photo(self, photo_id: int) -> dict | None:
        return self.one("SELECT p.*, COALESCE(m.name,'') AS member_name, COALESCE(m.division,'') AS member_division, COALESCE(m.team,'') AS member_team FROM photos p LEFT JOIN members m ON m.id=p.member_id WHERE p.id=?", (photo_id,))

    def photo_by_url(self, url_hash: str) -> dict | None:
        return self.one("SELECT * FROM photos WHERE url_hash=?", (url_hash,))

    def update_photo_cache(self, photo_id: int, cached_path: str):
        self.execute("UPDATE photos SET cached_path=? WHERE id=?", (cached_path, photo_id))

    def dedup_photo_by_phash(self, photo_id: int, phash: str):
        if not phash:
            return
        rows = self.query("SELECT id, phash FROM photos WHERE phash<>'' AND id<>? AND is_duplicate=0", (photo_id,))
        for r in rows:
            if hamming(r["phash"], phash) <= 4:
                self.execute("UPDATE photos SET is_duplicate=1 WHERE id=?", (photo_id,))
                return

    def photo_sources(self) -> list[str]:
        return [r["source"] for r in self.query("SELECT DISTINCT source FROM photos WHERE is_duplicate=0 AND source<>'' ORDER BY source")]

    def cache_files(self) -> list[str]:
        return [r["cached_path"] for r in self.query("SELECT cached_path FROM photos WHERE cached_path<>'' AND cached_path NOT LIKE 'asset://%'")]

    def clear_photo_external_cache_refs(self):
        self.execute("UPDATE photos SET cached_path='' WHERE cached_path NOT LIKE 'asset://%'")

    # ------------------------------------------------------------ source state
    def set_source_status(self, source: str, label: str, state: str, message: str, count: int = 0):
        self.execute("INSERT INTO source_status(source,label,state,message,last_count,updated_at) VALUES(?,?,?,?,?,?) ON CONFLICT(source) DO UPDATE SET label=excluded.label,state=excluded.state,message=excluded.message,last_count=excluded.last_count,updated_at=excluded.updated_at", (source, label, state, message[:500], count, now_ts()))

    def get_source_statuses(self) -> list[dict]:
        # Only channels that can actually run are shown. Older placeholder rows
        # for direct Douyin/Toutiao/Weibo crawling stay untouched in SQLite for
        # history, but are not presented as active data sources.
        return self.query(
            "SELECT * FROM source_status WHERE source IN ('bilibili','bing','xiaohongshu','official') "
            "ORDER BY CASE source WHEN 'bing' THEN 0 WHEN 'bilibili' THEN 1 WHEN 'xiaohongshu' THEN 2 ELSE 3 END"
        )

    def add_collection_log(self, log: dict) -> int:
        return self.execute("INSERT INTO collection_logs(started_at,finished_at,status,fetched,new_count,filtered_count,duplicate_count,message) VALUES(?,?,?,?,?,?,?,?)", (log.get("started_at", 0), log.get("finished_at", 0), log.get("status", ""), log.get("fetched", 0), log.get("new_count", 0), log.get("filtered_count", 0), log.get("duplicate_count", 0), (log.get("message") or "")[:1000]))

    def recent_collections(self, limit: int = 10) -> list[dict]:
        return self.query("SELECT * FROM collection_logs ORDER BY id DESC LIMIT ?", (limit,))

    # --------------------------------------------------------------- AI config
    def get_ai_config(self, provider: str) -> dict | None:
        return self.one("SELECT * FROM ai_configs WHERE provider=?", (provider,))

    def get_all_ai_configs(self) -> dict:
        return {r["provider"]: r for r in self.query("SELECT * FROM ai_configs")}

    def save_ai_config(self, provider: str, label: str, base_url: str, model: str, key_enc: str, temperature: float, max_words: int, tested: bool):
        self.execute(
            """INSERT INTO ai_configs(provider,label,base_url,model,key_enc,temperature,max_words,tested,updated_at) VALUES(?,?,?,?,?,?,?,?,?)
               ON CONFLICT(provider) DO UPDATE SET label=excluded.label,base_url=excluded.base_url,model=excluded.model,key_enc=excluded.key_enc,temperature=excluded.temperature,max_words=excluded.max_words,tested=excluded.tested,updated_at=excluded.updated_at""",
            (provider, label, base_url, model, key_enc, temperature, max_words, 1 if tested else 0, now_ts()),
        )

    def save_generation(self, title: str, body: str, provider: str, model: str, news_ids: list[int], member_ids: list[int]) -> int:
        return self.execute("INSERT INTO ai_generations(title,body,provider,model,news_ids,member_ids,created_at) VALUES(?,?,?,?,?,?,?)", (title, body, provider, model, json.dumps(news_ids), json.dumps(member_ids), now_ts()))

    def recent_generations(self, limit: int = 20) -> list[dict]:
        return self.query("SELECT * FROM ai_generations ORDER BY id DESC LIMIT ?", (limit,))


def hamming(a: str, b: str) -> int:
    try:
        return (int(a, 16) ^ int(b, 16)).bit_count()
    except Exception:
        return 999


def os_urandom(n: int) -> bytes:
    import os
    return os.urandom(n)
