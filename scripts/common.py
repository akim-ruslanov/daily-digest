"""Shared configuration, path constants, and helpers for daily-report scripts.

Zero external dependencies (Python 3 stdlib only).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import tempfile
from dataclasses import dataclass, field
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = Path(os.environ.get("DAILY_REPORT_CONFIG", str(ROOT / "config" / "sources.json"))).expanduser()
DATA_DIR = Path(os.environ.get("DAILY_REPORT_DATA_DIR", str(ROOT / "data"))).expanduser()
REPORT_DATA_DIR = DATA_DIR / "reports"
SNAPSHOT_DIR = DATA_DIR / "snapshots"
SITE_DIR = Path(os.environ.get("DAILY_REPORT_SITE_DIR", str(ROOT / "site"))).expanduser()
SITE_REPORTS_DIR = SITE_DIR / "reports"
DEFAULT_PORT = 8790

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
REPORT_STEM_RE = re.compile(r"^(?P<date>\d{4}-\d{2}-\d{2})(?:-(?P<slug>[a-z0-9]+(?:-[a-z0-9]+)*))?$")
_WHITESPACE_RE = re.compile(r"\s+")


@dataclass(frozen=True)
class ReportSettings:
    title: str = "Daily Briefing"
    timezone: str = "UTC"
    max_items_per_section: int = 6
    lookback_hours: int = 36
    dedup_days: int = 7

    @property
    def tzinfo(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)


@dataclass(frozen=True)
class TopicConfig:
    name: str
    focus: str = ""


@dataclass(frozen=True)
class FeedConfig:
    name: str
    url: str
    category: str = "General"
    enabled: bool = True


@dataclass(frozen=True)
class UrlConfig:
    name: str
    url: str
    category: str = "General"
    enabled: bool = True


@dataclass(frozen=True)
class LocalPathConfig:
    name: str
    path: str
    enabled: bool = True


@dataclass(frozen=True)
class StockConfig:
    symbol: str
    name: str
    exchange: str = ""
    stooq_symbol: str = ""
    enabled: bool = True


@dataclass(frozen=True)
class DiscoveryConfig:
    enabled: bool = True
    instructions: str = ""
    preferred_domains: list[str] = field(default_factory=list)
    excluded_domains: list[str] = field(default_factory=list)
    max_discovered_items: int = 8


@dataclass(frozen=True)
class AppConfig:
    report: ReportSettings
    topics: list[TopicConfig]
    feeds: list[FeedConfig]
    urls: list[UrlConfig]
    local_paths: list[LocalPathConfig]
    agent_discovery: DiscoveryConfig
    stocks: list[StockConfig] = field(default_factory=list)


def _require_str(mapping: dict[str, Any], key: str, context: str) -> str:
    value = mapping.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{context}: missing or empty string field '{key}'")
    return value.strip()


def _parse_url_entry(raw: Any, context: str) -> tuple[str, str, str, bool]:
    if isinstance(raw, str):
        url = raw.strip()
        if not url:
            raise ValueError(f"{context}: URL string cannot be empty")
        return url, url, "General", True
    if isinstance(raw, dict):
        url = _require_str(raw, "url", context)
        name = str(raw.get("name") or url).strip()
        category = str(raw.get("category") or "General").strip()
        enabled = bool(raw.get("enabled", True))
        return name, url, category, enabled
    raise ValueError(f"{context}: expected string or object, got {type(raw).__name__}")


def _parse_local_path_entry(raw: Any, context: str) -> LocalPathConfig:
    if isinstance(raw, str):
        path_str = raw.strip()
        if not path_str:
            raise ValueError(f"{context}: path string cannot be empty")
        return LocalPathConfig(name=path_str, path=path_str)
    if isinstance(raw, dict):
        path_str = _require_str(raw, "path", context)
        name = str(raw.get("name") or path_str).strip()
        return LocalPathConfig(name=name, path=path_str, enabled=bool(raw.get("enabled", True)))
    raise ValueError(f"{context}: expected string or object, got {type(raw).__name__}")


def _parse_stock_entry(raw: Any, context: str) -> StockConfig:
    if isinstance(raw, str):
        symbol = raw.strip().upper()
        if not symbol:
            raise ValueError(f"{context}: stock symbol cannot be empty")
        return StockConfig(symbol=symbol, name=symbol)
    if isinstance(raw, dict):
        symbol = _require_str(raw, "symbol", context).upper()
        name = str(raw.get("name") or symbol).strip()
        exchange = str(raw.get("exchange") or "").strip()
        stooq_symbol = str(raw.get("stooq_symbol") or raw.get("stooq") or "").strip().lower()
        return StockConfig(
            symbol=symbol,
            name=name,
            exchange=exchange,
            stooq_symbol=stooq_symbol,
            enabled=bool(raw.get("enabled", True)),
        )
    raise ValueError(f"{context}: expected string or object, got {type(raw).__name__}")


def load_config(path: Path = CONFIG_PATH) -> AppConfig:
    if not path.exists():
        raise FileNotFoundError(f"Config not found: {path}")

    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("Config root must be a JSON object")

    report_raw = raw.get("report") or {}
    report = ReportSettings(
        title=str(report_raw.get("title") or "Daily Briefing").strip(),
        timezone=str(report_raw.get("timezone") or "UTC").strip(),
        max_items_per_section=max(1, int(report_raw.get("max_items_per_section", 6))),
        lookback_hours=max(1, int(report_raw.get("lookback_hours", 36))),
        dedup_days=max(1, int(report_raw.get("dedup_days", 7))),
    )
    # Validate timezone eagerly at config load time.
    _ = report.tzinfo

    sources_raw = raw.get("user_sources") or {}

    topics: list[TopicConfig] = []
    for idx, entry in enumerate(sources_raw.get("topics") or []):
        if isinstance(entry, str) and entry.strip():
            topics.append(TopicConfig(name=entry.strip()))
        elif isinstance(entry, dict):
            topics.append(
                TopicConfig(
                    name=_require_str(entry, "name", f"topics[{idx}]"),
                    focus=str(entry.get("focus") or "").strip(),
                )
            )
        else:
            raise ValueError(f"topics[{idx}]: expected non-empty string or object")

    feeds = [
        FeedConfig(*_parse_url_entry(entry, f"feeds[{idx}]"))
        for idx, entry in enumerate(sources_raw.get("feeds") or [])
    ]
    urls = [
        UrlConfig(*_parse_url_entry(entry, f"urls[{idx}]"))
        for idx, entry in enumerate(sources_raw.get("urls") or [])
    ]
    local_paths = [
        _parse_local_path_entry(entry, f"local_paths[{idx}]")
        for idx, entry in enumerate(sources_raw.get("local_paths") or [])
    ]
    stocks = [
        _parse_stock_entry(entry, f"stocks[{idx}]")
        for idx, entry in enumerate(sources_raw.get("stocks") or [])
    ]

    disc_raw = raw.get("agent_discovery") or {}
    discovery = DiscoveryConfig(
        enabled=bool(disc_raw.get("enabled", True)),
        instructions=str(disc_raw.get("instructions") or "").strip(),
        preferred_domains=[str(d).strip() for d in (disc_raw.get("preferred_domains") or []) if str(d).strip()],
        excluded_domains=[str(d).strip() for d in (disc_raw.get("excluded_domains") or []) if str(d).strip()],
        max_discovered_items=max(0, int(disc_raw.get("max_discovered_items", 8))),
    )

    return AppConfig(
        report=report,
        topics=topics,
        feeds=feeds,
        urls=urls,
        local_paths=local_paths,
        agent_discovery=discovery,
        stocks=stocks,
    )


def now_in_tz(tz_name: str) -> datetime:
    return datetime.now(ZoneInfo(tz_name))


def today_str(tz_name: str) -> str:
    return now_in_tz(tz_name).strftime("%Y-%m-%d")


def validate_iso_date(value: str) -> str:
    if not isinstance(value, str) or not DATE_RE.match(value):
        raise ValueError(f"Invalid ISO date (expected YYYY-MM-DD): {value!r}")
    datetime.strptime(value, "%Y-%m-%d")
    return value


def parse_report_stem(value: str) -> tuple[str, str]:
    """Parse a report filename stem ('YYYY-MM-DD' or 'YYYY-MM-DD-slug') into (date, slug)."""
    if not isinstance(value, str):
        raise ValueError(f"Invalid report filename stem: {value!r}")
    match = REPORT_STEM_RE.match(value)
    if not match:
        raise ValueError(
            f"Invalid report filename stem (expected YYYY-MM-DD or YYYY-MM-DD-slug): {value!r}"
        )
    date_str = validate_iso_date(match.group("date"))
    slug = match.group("slug") or ""
    return date_str, slug


def is_http_url(url: str) -> bool:
    if not isinstance(url, str):
        return False
    parts = urlsplit(url.strip())
    return parts.scheme.lower() in ("http", "https") and bool(parts.netloc)


class _TextExtractor(HTMLParser):
    _SKIP_TAGS = frozenset({"script", "style", "noscript", "template"})
    _BLOCK_TAGS = frozenset(
        {"p", "div", "br", "li", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "td", "th", "blockquote", "section", "article", "hr"}
    )

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self._in_title = False
        self.title_parts: list[str] = []
        self.text_parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        lower = tag.lower()
        if lower in self._SKIP_TAGS:
            self._skip_depth += 1
        elif lower == "title" and self._skip_depth == 0:
            self._in_title = True
        elif lower in self._BLOCK_TAGS and self._skip_depth == 0:
            self.text_parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        lower = tag.lower()
        if lower in self._SKIP_TAGS and self._skip_depth > 0:
            self._skip_depth -= 1
        elif lower == "title":
            self._in_title = False
        elif lower in self._BLOCK_TAGS and self._skip_depth == 0:
            self.text_parts.append(" ")

    def handle_data(self, data: str) -> None:
        if self._skip_depth > 0:
            return
        if self._in_title:
            self.title_parts.append(data)
        else:
            self.text_parts.append(data)


def extract_html_text(raw_html: str, max_chars: int = 0) -> tuple[str, str, bool]:
    """Return (title, cleaned_text, truncated) extracted from HTML."""
    parser = _TextExtractor()
    parser.feed(raw_html)
    parser.close()

    title = _WHITESPACE_RE.sub(" ", "".join(parser.title_parts)).strip()
    text = _WHITESPACE_RE.sub(" ", "".join(parser.text_parts)).strip()
    if max_chars > 0 and len(text) > max_chars:
        return title, text[:max_chars].rstrip() + "...", True
    return title, text, False


def html_to_text(raw: str, max_chars: int = 500) -> str:
    _, text, _ = extract_html_text(raw, max_chars=max_chars)
    return text


def atomic_write_text(path: Path, content: str, encoding: str = "utf-8") -> None:
    """Atomically replace `path` via a sibling temp file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding=encoding) as handle:
            handle.write(content)
            handle.flush()
        os.chmod(tmp_path, 0o644)
        os.replace(tmp_path, path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description="Daily report config utilities.")
    parser.add_argument("--config", type=Path, default=CONFIG_PATH, help="Path to sources.json")
    parser.add_argument(
        "--today",
        action="store_true",
        help="Print today's YYYY-MM-DD date in the configured report timezone",
    )
    args = parser.parse_args()

    cfg = load_config(args.config)
    if args.today:
        print(today_str(cfg.report.timezone))
        return 0

    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
