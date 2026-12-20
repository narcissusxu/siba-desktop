"""Local advertising / marketing filter engine."""
from __future__ import annotations

import re
from dataclasses import dataclass

from .formatting import truncate


@dataclass
class Match:
    rule_id: int
    rule_name: str
    reason: str


class FilterEngine:
    def __init__(self, rules: list[dict], blocked_accounts: list[str] | None = None):
        self.rules = []
        self.blocked = [a.strip().lower() for a in (blocked_accounts or []) if a.strip()]
        self.invalid_rules: list[tuple[str, str]] = []
        for r in rules:
            if not r.get("enabled", 1):
                continue
            pattern = r.get("pattern") or ""
            if not pattern:
                continue
            try:
                if r.get("rule_type") == "regex":
                    compiled = re.compile(pattern, re.IGNORECASE)
                else:
                    compiled = None
            except re.error as e:
                self.invalid_rules.append((r.get("name", ""), str(e)))
                continue
            self.rules.append((r, compiled))

    def check(self, item: dict) -> Match | None:
        title = item.get("title") or ""
        summary = item.get("summary") or ""
        author = (item.get("author") or "").strip().lower()
        if author and any(b == author or (len(b) > 1 and b in author) for b in self.blocked):
            return Match(0, "屏蔽账号", f"来源账号「{author}」在屏蔽名单中")
        for r, compiled in self.rules:
            pattern = r.get("pattern") or ""
            for field_name, text in (("标题", title), ("摘要", summary)):
                if not text:
                    continue
                if compiled is not None:
                    m = compiled.search(text)
                    hit = m.group(0) if m else ""
                else:
                    low = text.lower()
                    idx = low.find(pattern.lower())
                    hit = text[idx:idx + len(pattern)] if idx >= 0 else ""
                if hit:
                    return Match(int(r["id"]), r.get("name", "本地规则"), f"{field_name}命中「{r.get('name', '本地规则')}」：{truncate(hit, 28)}")
        return None

    @staticmethod
    def validate_pattern(rule_type: str, pattern: str) -> str | None:
        if not (pattern or "").strip():
            return "匹配内容不能为空"
        if rule_type == "regex":
            try:
                re.compile(pattern)
            except re.error as e:
                return f"正则表达式无效：{e}"
        return None
