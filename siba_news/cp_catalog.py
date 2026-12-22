"""Curated, offline "CP 追溯" archive: loading, validation and search.

The catalogue is deliberately editorial rather than exhaustive.  It never
guesses a relationship: every entry has a visible category, explanatory copy,
and the public references used to curate it.
"""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from .config import assets_dir

SCHEMA = "siba-cp-curated/1"
CATEGORY_LABELS = {"official": "官方活动", "fan": "粉丝称谓"}
VALID_TONES = ("rose", "violet", "ocean", "amber")
VALID_ROSTERS = ("official", "history")


class CpCatalogError(ValueError):
    """The bundled editorial catalogue failed an integrity check."""


def normalize_cp_text(value: Any) -> str:
    text = unicodedata.normalize("NFKC", str(value or "")).casefold()
    return re.sub(r"[\s·・•×,，、/\\_\-—–()（）\[\]【】]+", "", text)


@dataclass(frozen=True)
class CpMember:
    name: str
    roster: str
    portrait: str
    meta: str
    sid: str = ""


@dataclass(frozen=True)
class CpHighlight:
    tag: str
    text: str


@dataclass(frozen=True)
class CpSource:
    title: str
    url: str


@dataclass(frozen=True)
class CpEntry:
    id: str
    name: str
    aliases: tuple[str, ...]
    category: str
    badge: str
    tone: str
    members: tuple[CpMember, CpMember]
    summary: str
    highlights: tuple[CpHighlight, ...]
    sources: tuple[CpSource, ...]
    hot_query: str
    live_query: str = ""

    @property
    def category_label(self) -> str:
        return CATEGORY_LABELS[self.category]

    @property
    def member_names(self) -> tuple[str, str]:
        return self.members[0].name, self.members[1].name

    @property
    def search_terms(self) -> tuple[str, ...]:
        return (self.name, *self.aliases, *(m.name for m in self.members))


@dataclass(frozen=True)
class CpCatalog:
    title: str
    edition: str
    generated_at: str
    notice: str
    license_note: str
    entries: tuple[CpEntry, ...]
    by_id: dict[str, CpEntry] = field(repr=False)
    portrait_root: Path = field(repr=False)

    def __len__(self) -> int:
        return len(self.entries)

    def category_counts(self) -> dict[str, int]:
        return {key: sum(1 for e in self.entries if e.category == key) for key in CATEGORY_LABELS}

    def portrait_path(self, member: CpMember) -> Path:
        return self.portrait_root / member.portrait


def _text(record: dict, key: str, where: str) -> str:
    value = record.get(key)
    if not isinstance(value, str) or not value.strip():
        raise CpCatalogError(f"{where}: “{key}” must be a non-empty string")
    return value.strip()


def _safe_filename(value: str) -> bool:
    return bool(re.fullmatch(r"[A-Za-z0-9_.-]+", value)) and ".." not in value


def load_cp_catalog(assets_root: Path | None = None) -> CpCatalog:
    root = Path(assets_root) if assets_root is not None else assets_dir()
    data_path = root / "seed" / "cp_curated.json"
    try:
        data = json.loads(data_path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise CpCatalogError(f"unable to read bundled CP catalogue: {exc}") from exc
    if not isinstance(data, dict) or data.get("schema") != SCHEMA:
        raise CpCatalogError("unsupported CP catalogue schema")
    portrait_root = root / "cp_portraits"
    manifest_path = portrait_root / "SOURCES.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest_files = manifest["files"]
        if not isinstance(manifest_files, dict):
            raise TypeError("files must be an object")
    except Exception as exc:
        raise CpCatalogError(f"unable to read CP portrait manifest: {exc}") from exc

    raw_entries = data.get("entries")
    if not isinstance(raw_entries, list) or not raw_entries:
        raise CpCatalogError("CP catalogue has no entries")
    entries: list[CpEntry] = []
    ids: set[str] = set()
    names: set[str] = set()
    alias_owners: dict[str, str] = {}
    pairs: dict[frozenset[str], str] = {}
    for index, raw in enumerate(raw_entries):
        where = f"entry[{index}]"
        if not isinstance(raw, dict):
            raise CpCatalogError(f"{where}: expected object")
        cid = _text(raw, "id", where)
        if not re.fullmatch(r"[a-z0-9_-]+", cid) or cid in ids:
            raise CpCatalogError(f"{where}: invalid or duplicate id {cid!r}")
        name = _text(raw, "name", where)
        norm_name = normalize_cp_text(name)
        if not norm_name or norm_name in names or norm_name in alias_owners:
            raise CpCatalogError(f"{where}: duplicate or conflicting name {name!r}")
        category = _text(raw, "category", where)
        tone = _text(raw, "tone", where)
        badge = _text(raw, "badge", where)
        summary = _text(raw, "summary", where)
        hot_query = str(raw.get("hot_query") or name).strip()
        live_query = str(raw.get("live_query") or hot_query).strip()
        if category not in CATEGORY_LABELS:
            raise CpCatalogError(f"{where}: invalid category {category!r}")
        if tone not in VALID_TONES:
            raise CpCatalogError(f"{where}: invalid tone {tone!r}")
        aliases_raw = raw.get("aliases", [])
        if not isinstance(aliases_raw, list):
            raise CpCatalogError(f"{where}: aliases must be a list")
        aliases: list[str] = []
        for alias in aliases_raw:
            if not isinstance(alias, str) or not alias.strip():
                raise CpCatalogError(f"{where}: empty alias")
            alias = alias.strip()
            norm_alias = normalize_cp_text(alias)
            if not norm_alias or norm_alias == norm_name:
                continue
            if norm_alias in names or norm_alias in alias_owners:
                raise CpCatalogError(f"{where}: alias {alias!r} conflicts with another entry")
            alias_owners[norm_alias] = cid
            aliases.append(alias)
        members_raw = raw.get("members")
        if not isinstance(members_raw, list) or len(members_raw) != 2:
            raise CpCatalogError(f"{where}: exactly two members are required")
        members: list[CpMember] = []
        for member_raw in members_raw:
            if not isinstance(member_raw, dict):
                raise CpCatalogError(f"{where}: malformed member")
            roster = _text(member_raw, "roster", where)
            if roster not in VALID_ROSTERS:
                raise CpCatalogError(f"{where}: invalid roster {roster!r}")
            portrait = _text(member_raw, "portrait", where)
            if not _safe_filename(portrait) or portrait not in manifest_files:
                raise CpCatalogError(f"{where}: portrait {portrait!r} is absent from the verified manifest")
            if manifest_files[portrait].get("member") != _text(member_raw, "name", where):
                raise CpCatalogError(f"{where}: portrait attribution does not match {member_raw.get('name')!r}")
            portrait_file = portrait_root / portrait
            if not portrait_file.is_file() or portrait_file.stat().st_size < 1500:
                raise CpCatalogError(f"{where}: portrait file missing or invalid: {portrait}")
            sid = str(member_raw.get("sid") or "").strip()
            if roster == "official" and not sid.isdigit():
                raise CpCatalogError(f"{where}: official member needs a numeric sid")
            members.append(CpMember(_text(member_raw, "name", where), roster, portrait, _text(member_raw, "meta", where), sid))
        pair = frozenset(m.name for m in members)
        if len(pair) != 2 or pair in pairs:
            raise CpCatalogError(f"{where}: same pair already exists as {pairs.get(pair)!r}")
        highlights_raw = raw.get("highlights")
        sources_raw = raw.get("sources")
        if not isinstance(highlights_raw, list) or not highlights_raw or not isinstance(sources_raw, list) or not sources_raw:
            raise CpCatalogError(f"{where}: highlights and sources must be non-empty lists")
        highlights = tuple(CpHighlight(_text(x, "tag", where), _text(x, "text", where)) for x in highlights_raw if isinstance(x, dict))
        if len(highlights) != len(highlights_raw):
            raise CpCatalogError(f"{where}: malformed highlight")
        sources: list[CpSource] = []
        for source in sources_raw:
            if not isinstance(source, dict):
                raise CpCatalogError(f"{where}: malformed source")
            url = _text(source, "url", where)
            if urlparse(url).scheme not in ("http", "https") or not urlparse(url).netloc:
                raise CpCatalogError(f"{where}: invalid source URL {url!r}")
            sources.append(CpSource(_text(source, "title", where), url))
        ids.add(cid)
        names.add(norm_name)
        pairs[pair] = cid
        entries.append(CpEntry(cid, name, tuple(aliases), category, badge, tone, (members[0], members[1]), summary, highlights, tuple(sources), hot_query, live_query))
    return CpCatalog(
        _text(data, "title", "catalogue"), _text(data, "edition", "catalogue"), _text(data, "generated_at", "catalogue"),
        _text(data, "notice", "catalogue"), _text(data, "license_note", "catalogue"),
        tuple(entries), {e.id: e for e in entries}, portrait_root,
    )


def filter_cp_entries(catalog: CpCatalog, query: str = "", category: str = "all") -> list[CpEntry]:
    needle = normalize_cp_text(query)
    wanted = category if category in CATEGORY_LABELS else "all"
    result: list[CpEntry] = []
    for entry in catalog.entries:
        if wanted != "all" and entry.category != wanted:
            continue
        if needle:
            haystack = [normalize_cp_text(term) for term in entry.search_terms]
            if not any(needle in term for term in haystack):
                continue
        result.append(entry)
    return result
