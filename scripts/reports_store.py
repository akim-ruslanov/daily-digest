#!/usr/bin/env python3
"""Canonical Markdown + legacy JSON report loader, validator, and mtime cache.

Zero external dependencies (Python 3 stdlib only).
"""

from __future__ import annotations

import json
import re
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from common import (
    AppConfig,
    is_http_url,
    load_config,
    now_in_tz,
    parse_report_stem,
    validate_iso_date,
)
from frontmatter import parse_frontmatter
from legacy_json import extract_daily_context, parse_json_report

ReportKind = Literal["daily", "one-off"]
ReportFormat = Literal["markdown", "json"]

_REPORT_KIND_ALIASES: dict[str, ReportKind] = {
    "daily": "daily",
    "one-off": "one-off",
    "one_off": "one-off",
    "oneoff": "one-off",
    "deep-dive": "one-off",
    "walkthrough": "one-off",
}
_DIAGRAM_LANGUAGES: frozenset[str] = frozenset({"mermaid", "diagram"})
_CHART_LANGUAGES: frozenset[str] = frozenset({"vega-lite", "vegalite", "vega", "chart"})
_FENCE_OPEN_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})([A-Za-z0-9_+-]*).*$")
_MD_LINK_RE = re.compile(r"\[([^\]\n]+)\]\((https?://[^)\s]+)\)")
_MD_HEADING_RE = re.compile(r"^(#{2,3})\s+(.+?)\s*$")
_MD_H1_RE = re.compile(r"^#\s+(.+?)\s*$")


def req_str(obj: dict[str, Any], key: str, ctx: str) -> str:
    val = obj.get(key)
    if not isinstance(val, str) or not val.strip():
        raise ValueError(f"{ctx}: '{key}' must be a non-empty string")
    return val.strip()


def opt_str_list(obj: dict[str, Any], key: str, ctx: str) -> list[str]:
    val = obj.get(key, [])
    if val is None:
        return []
    if not isinstance(val, list) or not all(isinstance(x, str) and x.strip() for x in val):
        raise ValueError(f"{ctx}: '{key}' must be a list of non-empty strings")
    return [x.strip() for x in val]


def _format_price(val: Any, ctx: str) -> str:
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        return f"{val:,.2f}"
    if isinstance(val, str) and val.strip():
        return val.strip()
    raise ValueError(f"{ctx}: 'price' must be a number or non-empty string")


def _format_pct(val: Any) -> str:
    if val is None or val == "":
        return ""
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        return f"{val:+.2f}%"
    return str(val).strip()


def parse_markets(raw: dict[str, Any], ctx: str) -> list[dict[str, Any]]:
    raw_markets = raw.get("markets")
    if raw_markets is None:
        return []
    if not isinstance(raw_markets, list):
        raise ValueError(f"{ctx}: 'markets' must be a list")

    markets: list[dict[str, Any]] = []
    for idx, entry in enumerate(raw_markets):
        m_ctx = f"{ctx}: markets[{idx}]"
        if not isinstance(entry, dict):
            raise ValueError(f"{m_ctx}: must be an object")
        symbol = req_str(entry, "symbol", m_ctx).upper()
        raw_url = entry.get("url")
        url: str | None = None
        if raw_url is not None and str(raw_url).strip():
            candidate = str(raw_url).strip()
            if not is_http_url(candidate):
                raise ValueError(f"{m_ctx}: 'url' must be an http(s) URL, got {candidate!r}")
            url = candidate

        markets.append(
            {
                "symbol": symbol,
                "name": str(entry.get("name") or symbol).strip(),
                "price": _format_price(entry.get("price"), m_ctx),
                "currency": str(entry.get("currency") or "").strip().upper(),
                "change_pct": _format_pct(entry.get("change_pct")),
                "five_day_change_pct": _format_pct(entry.get("five_day_change_pct")),
                "note": str(entry.get("note") or "").strip(),
                "url": url,
            }
        )
    return markets


def parse_kind(raw_kind: Any, slug: str, ctx: str) -> ReportKind:
    if raw_kind is None or str(raw_kind).strip() == "":
        return "one-off" if slug else "daily"
    normalized = _REPORT_KIND_ALIASES.get(str(raw_kind).strip().lower())
    if normalized is None:
        raise ValueError(f"{ctx}: 'kind' must be 'daily' or 'one-off', got {raw_kind!r}")
    return normalized


def parse_tags(raw: dict[str, Any], ctx: str) -> list[str]:
    tags: list[str] = []
    seen: set[str] = set()
    for tag in opt_str_list(raw, "tags", ctx):
        clean = tag.lower()
        if clean not in seen:
            seen.add(clean)
            tags.append(clean)
    return tags


@dataclass(frozen=True)
class _MarkdownScan:
    h1_title: str | None
    first_paragraph: str
    has_code_blocks: bool
    has_diagrams: bool
    has_charts: bool
    covered_items: list[dict[str, Any]]
    json_fences: list[tuple[str, str]]


def _scan_markdown(markdown: str) -> _MarkdownScan:
    """Single-pass fence-aware scanner extracting title, summary, capabilities, and links."""
    h1_title: str | None = None
    has_code = False
    has_diagrams = False
    has_charts = False
    covered: list[dict[str, Any]] = []
    seen_links: set[tuple[str, str]] = set()
    json_fences: list[tuple[str, str]] = []

    para_lines: list[str] = []
    first_paragraph = ""

    fence_char = ""
    fence_len = 0
    fence_lang = ""
    fence_buf: list[str] = []

    for line in markdown.splitlines():
        if fence_char:
            stripped = line.lstrip(" ")
            if (
                len(stripped) >= fence_len
                and stripped[0] == fence_char
                and set(stripped.strip()) == {fence_char}
                and len(stripped.strip()) >= fence_len
            ):
                if fence_lang in _CHART_LANGUAGES or fence_lang == "markets":
                    json_fences.append((fence_lang, "\n".join(fence_buf).strip()))
                fence_char = ""
                fence_len = 0
                fence_lang = ""
                fence_buf = []
            elif fence_lang in _CHART_LANGUAGES or fence_lang == "markets":
                fence_buf.append(line)
            continue

        open_match = _FENCE_OPEN_RE.match(line)
        if open_match:
            if para_lines and not first_paragraph:
                first_paragraph = re.sub(r"\s+", " ", " ".join(para_lines)).strip()
            para_lines = []
            marker, lang = open_match.group(1), open_match.group(2).strip().lower()
            fence_char, fence_len, fence_lang = marker[0], len(marker), lang
            fence_buf = []
            if lang in _CHART_LANGUAGES:
                has_charts = True
            elif lang in _DIAGRAM_LANGUAGES:
                has_diagrams = True
            elif lang != "markets":
                has_code = True
            continue

        stripped = line.strip()
        if not stripped:
            if para_lines and not first_paragraph:
                first_paragraph = re.sub(r"\s+", " ", " ".join(para_lines)).strip()
            para_lines = []
            continue

        if h1_title is None:
            h1_match = _MD_H1_RE.match(stripped)
            if h1_match:
                h1_title = h1_match.group(1).strip()
                para_lines = []
                continue

        heading_match = _MD_HEADING_RE.match(stripped)
        if heading_match:
            para_lines = []
            for link in _MD_LINK_RE.finditer(heading_match.group(2)):
                key = (link.group(1).strip(), link.group(2).strip())
                if key not in seen_links:
                    seen_links.add(key)
                    covered.append({"title": key[0], "url": key[1]})
            continue

        if stripped.startswith(("#", "|", ">", "---", "- ", "* ")):
            if para_lines and not first_paragraph:
                first_paragraph = re.sub(r"\s+", " ", " ".join(para_lines)).strip()
            para_lines = []
        elif not first_paragraph:
            para_lines.append(stripped)

        for link in _MD_LINK_RE.finditer(line):
            title_txt, url = link.group(1).strip(), link.group(2).strip()
            if len(title_txt) >= 6:
                key = (title_txt, url)
                if key not in seen_links:
                    seen_links.add(key)
                    covered.append({"title": title_txt, "url": url})

    if para_lines and not first_paragraph:
        first_paragraph = re.sub(r"\s+", " ", " ".join(para_lines)).strip()
    if len(first_paragraph) > 240:
        first_paragraph = first_paragraph[:240].rstrip() + "..."

    return _MarkdownScan(
        h1_title=h1_title,
        first_paragraph=first_paragraph,
        has_code_blocks=has_code,
        has_diagrams=has_diagrams,
        has_charts=has_charts,
        covered_items=covered,
        json_fences=json_fences,
    )


def _validate_json_fences(fences: list[tuple[str, str]], ctx: str) -> None:
    for idx, (lang, payload) in enumerate(fences, start=1):
        if not payload:
            raise ValueError(f"{ctx}: empty ```{lang}``` block #{idx}")
        try:
            parsed = json.loads(payload)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{ctx}: invalid JSON in ```{lang}``` block #{idx}: {exc}") from exc
        if lang in _CHART_LANGUAGES and not isinstance(parsed, dict):
            raise ValueError(f"{ctx}: ```{lang}``` block #{idx} must be a JSON object")
        if lang == "markets" and not isinstance(parsed, list):
            raise ValueError(f"{ctx}: ```markets``` block #{idx} must be a JSON list")


@dataclass(frozen=True)
class StoredReport:
    stem: str
    date: str
    slug: str
    kind: ReportKind
    format: ReportFormat
    title: str
    generated_at: str
    summary: str
    tags: list[str]
    has_code_blocks: bool
    has_diagrams: bool
    has_charts: bool
    executive_summary: list[str]
    markets: list[dict[str, Any]]
    notes: list[str]
    market_status: str = ""
    generated_by: str = ""
    markdown: str | None = None
    sections: list[dict[str, Any]] | None = None
    covered_items: list[dict[str, Any]] | None = None

    @property
    def category_label(self) -> str:
        if self.kind == "daily":
            return "Daily Report"
        return "Code Walkthrough" if (self.has_code_blocks or self.has_diagrams) else "One-Off Report"

    def to_summary_dict(self) -> dict[str, Any]:
        return {
            "stem": self.stem,
            "date": self.date,
            "slug": self.slug,
            "kind": self.kind,
            "format": self.format,
            "title": self.title,
            "generated_at": self.generated_at,
            "summary": self.summary,
            "tags": self.tags,
            "category_label": self.category_label,
            "has_code_blocks": self.has_code_blocks,
            "has_diagrams": self.has_diagrams,
            "has_charts": self.has_charts,
        }

    def to_detail_dict(self) -> dict[str, Any]:
        payload = self.to_summary_dict()
        payload["executive_summary"] = self.executive_summary
        payload["markets"] = self.markets
        payload["notes"] = self.notes
        if self.market_status:
            payload["market_status"] = self.market_status
        if self.generated_by:
            payload["generated_by"] = self.generated_by
        if self.format == "markdown":
            payload["markdown"] = self.markdown or ""
        else:
            payload["sections"] = self.sections or []
        return payload


def parse_markdown_report(
    raw_text: str,
    *,
    expected_date: str,
    default_title_prefix: str,
    tz_name: str,
    slug: str = "",
) -> StoredReport:
    stem = f"{expected_date}-{slug}" if slug else expected_date
    ctx = f"{stem}.md"
    meta, body = parse_frontmatter(raw_text, ctx)

    date = validate_iso_date(str(meta.get("date") or expected_date))
    if date != expected_date:
        raise ValueError(f"{ctx}: 'date' ({date}) does not match filename ({expected_date})")

    scan = _scan_markdown(body)
    _validate_json_fences(scan.json_fences, ctx)
    title_val = meta.get("title")
    title = (
        title_val.strip()
        if isinstance(title_val, str) and title_val.strip()
        else (scan.h1_title or f"{default_title_prefix} — {date}")
    )

    raw_summary = meta.get("summary")
    if isinstance(raw_summary, str) and raw_summary.strip():
        summary = raw_summary.strip()
    elif raw_summary is not None:
        raise ValueError(f"{ctx}: 'summary' must be a non-empty string")
    else:
        summary = scan.first_paragraph or f"{title} ({date})"

    raw_covered = meta.get("covered_items")
    if isinstance(raw_covered, list):
        covered_items = [
            {"title": str(entry.get("title", "")).strip(), "url": entry.get("url")}
            for entry in raw_covered
            if isinstance(entry, dict) and str(entry.get("title", "")).strip()
        ]
    else:
        covered_items = scan.covered_items

    return StoredReport(
        stem=stem,
        date=date,
        slug=slug,
        kind=parse_kind(meta.get("kind"), slug, ctx),
        format="markdown",
        title=title,
        generated_at=str(
            meta.get("generated_at") or now_in_tz(tz_name).strftime("%Y-%m-%d %H:%M %Z")
        ).strip(),
        summary=summary,
        tags=parse_tags(meta, ctx),
        has_code_blocks=scan.has_code_blocks,
        has_diagrams=scan.has_diagrams,
        has_charts=scan.has_charts,
        executive_summary=opt_str_list(meta, "executive_summary", ctx),
        markets=parse_markets(meta, ctx),
        notes=opt_str_list(meta, "notes", ctx),
        market_status=str(meta.get("market_status") or "").strip(),
        generated_by=str(meta.get("generated_by") or "").strip(),
        markdown=body,
        covered_items=covered_items,
    )


def _discover_report_files(data_dir: Path) -> dict[str, Path]:
    """Return `{stem: path}` for all `.json`/`.md` files in `data_dir` (`.md` wins on collision)."""
    if not data_dir.exists():
        return {}
    by_stem: dict[str, Path] = {}
    for ext in (".json", ".md"):
        for path in sorted(data_dir.glob(f"*{ext}")):
            by_stem[path.stem] = path
    return by_stem


def load_all_reports(
    data_dir: Path,
    cfg: AppConfig | None = None,
    *,
    strict: bool = True,
) -> list[StoredReport]:
    """Load all `.md` and `.json` reports from `data_dir` (preferring `.md` on stem collision)."""
    by_stem = _discover_report_files(data_dir)
    if not by_stem:
        return []

    title_prefix = cfg.report.title if cfg else "Daily Briefing"
    tz_name = cfg.report.timezone if cfg else "UTC"

    reports: list[StoredReport] = []
    for stem in sorted(by_stem):
        path = by_stem[stem]
        try:
            expected_date, slug = parse_report_stem(stem)
            text = path.read_text(encoding="utf-8")
            if path.suffix.lower() == ".md":
                report = parse_markdown_report(
                    text,
                    expected_date=expected_date,
                    default_title_prefix=title_prefix,
                    tz_name=tz_name,
                    slug=slug,
                )
            else:
                try:
                    raw = json.loads(text)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"{path.name}: invalid JSON: {exc}") from exc
                report = parse_json_report(
                    raw,
                    expected_date=expected_date,
                    default_title_prefix=title_prefix,
                    tz_name=tz_name,
                    slug=slug,
                )
            reports.append(report)
        except (ValueError, OSError):
            if strict:
                raise
            continue

    reports.sort(key=lambda r: (r.date, r.generated_at, r.stem), reverse=True)
    return reports


def recent_daily_contexts(data_dir: Path, *, limit: int = 7) -> list[dict[str, Any]]:
    """Return deduplication contexts from up to `limit` newest daily reports (newest first)."""
    candidates: list[tuple[str, int, str, dict[str, Any]]] = []
    for stem, path in _discover_report_files(data_dir).items():
        try:
            expected_date, slug = parse_report_stem(stem)
            text = path.read_text(encoding="utf-8")
            mtime = path.stat().st_mtime_ns
        except (ValueError, OSError):
            continue

        if path.suffix.lower() == ".md":
            try:
                report = parse_markdown_report(
                    text,
                    expected_date=expected_date,
                    default_title_prefix="Daily Briefing",
                    tz_name="UTC",
                    slug=slug,
                )
            except ValueError:
                continue
            if report.kind != "daily":
                continue
            ctx = {
                "date": report.date,
                "title": report.title,
                "covered_items": list(report.covered_items or []),
            }
        else:
            try:
                raw = json.loads(text)
            except json.JSONDecodeError:
                continue
            ctx = extract_daily_context(raw, expected_date=expected_date, slug=slug)
            if ctx is None:
                continue

        candidates.append((expected_date, mtime, stem, ctx))

    if not candidates:
        return []
    candidates.sort(key=lambda item: (item[0], item[1], item[2]), reverse=True)
    return [item[3] for item in candidates[: max(1, limit)]]


def latest_daily_context(data_dir: Path) -> dict[str, Any] | None:
    """Return deduplication context (`date`, `title`, `covered_items`) from the newest daily report."""
    recent = recent_daily_contexts(data_dir, limit=1)
    return recent[0] if recent else None


def snapshot_fingerprint(config_path: Path, data_dir: Path) -> tuple[tuple[str, int, int], ...]:
    entries: list[tuple[str, int, int]] = []
    try:
        st = config_path.stat()
        entries.append((f"cfg:{config_path.name}", st.st_mtime_ns, st.st_size))
    except OSError:
        pass
    if data_dir.is_dir():
        for ext in ("*.md", "*.json"):
            for path in sorted(data_dir.glob(ext)):
                try:
                    st = path.stat()
                    entries.append((path.name, st.st_mtime_ns, st.st_size))
                except OSError:
                    continue
    return tuple(entries)


class ReportCache:
    """Thread-safe mtime-cached report store for live `/data:ro` serving."""

    def __init__(self, *, config_path: Path, data_dir: Path) -> None:
        self._config_path = config_path
        self._data_dir = data_dir
        self._lock = threading.Lock()
        self._fingerprint: tuple[tuple[str, int, int], ...] | None = None
        self._cfg: AppConfig | None = None
        self._reports: list[StoredReport] = []
        self._by_stem: dict[str, StoredReport] = {}

    def _refresh_locked(self) -> None:
        fp = snapshot_fingerprint(self._config_path, self._data_dir)
        if fp == self._fingerprint and self._cfg is not None:
            return
        cfg = load_config(self._config_path)
        reports = load_all_reports(self._data_dir, cfg, strict=False)
        self._cfg = cfg
        self._reports = reports
        self._by_stem = {r.stem: r for r in reports}
        self._fingerprint = fp

    def get_snapshot(self) -> tuple[AppConfig, list[StoredReport]]:
        with self._lock:
            self._refresh_locked()
            assert self._cfg is not None
            return self._cfg, list(self._reports)

    def get_report(self, stem: str) -> StoredReport | None:
        with self._lock:
            self._refresh_locked()
            return self._by_stem.get(stem)
