#!/usr/bin/env python3
"""Fetch user-configured RSS/Atom feeds, URLs, and local paths into a JSON snapshot.

Zero external dependencies (Python 3 stdlib only).
"""

from __future__ import annotations

import argparse
import csv
import email.utils
import io
import json
import subprocess
import sys
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

from common import (
    CONFIG_PATH,
    REPORT_DATA_DIR,
    AppConfig,
    FeedConfig,
    LocalPathConfig,
    StockConfig,
    UrlConfig,
    atomic_write_text,
    extract_html_text,
    html_to_text,
    is_http_url,
    load_config,
    now_in_tz,
)

USER_AGENT = "daily-report-agent/2.0 (+local)"
MARKET_USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
YAHOO_CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range=5d&interval=1d"
YAHOO_QUOTE_URL = "https://finance.yahoo.com/quote/{symbol}/"
STOOQ_CSV_URL = "https://stooq.com/q/d/l/?s={symbol}&d1={start_date}&i=d"
_STOOQ_INDEX_MAP: dict[str, str] = {
    "^GSPTSE": "^tsx",
    "^GSPC": "^spx",
    "^DJI": "^dji",
    "^IXIC": "^ndq",
}
MAX_FEED_BYTES = 2 * 1024 * 1024
MAX_URL_BYTES = 512 * 1024
MAX_MARKET_BYTES = 256 * 1024
MAX_FILE_READ_BYTES = 16 * 1024
MAX_PREVIEW_CHARS = 4000
MAX_SUMMARY_CHARS = 500
MAX_WORKERS = 8


@dataclass(frozen=True)
class FeedItem:
    title: str
    link: str
    summary: str
    published: str
    within_lookback: bool | None


@dataclass(frozen=True)
class FeedResult:
    name: str
    url: str
    category: str
    items: list[FeedItem] = field(default_factory=list)
    error: str | None = None


@dataclass(frozen=True)
class UrlResult:
    name: str
    url: str
    category: str
    title: str = ""
    preview: str = ""
    truncated: bool = False
    error: str | None = None


@dataclass(frozen=True)
class DirEntry:
    name: str
    is_dir: bool
    modified: str


@dataclass(frozen=True)
class LocalPathResult:
    name: str
    path: str
    kind: str | None = None
    preview: str | None = None
    truncated: bool = False
    recent_git_commits: list[str] = field(default_factory=list)
    recent_entries: list[DirEntry] = field(default_factory=list)
    error: str | None = None


@dataclass(frozen=True)
class StockQuote:
    symbol: str
    name: str
    exchange: str = ""
    currency: str = ""
    price: float | None = None
    previous_close: float | None = None
    change: float | None = None
    change_pct: float | None = None
    five_day_change_pct: float | None = None
    market_time: str = ""
    url: str = ""
    source: str = ""
    error: str | None = None


def _strip_ns(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _parse_timestamp(raw: str) -> datetime | None:
    text = raw.strip()
    if not text:
        return None

    # ISO-8601 (handles YYYY-MM-DD, trailing Z, and offsets)
    try:
        iso = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
        dt = datetime.fromisoformat(iso)
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        pass

    # RFC 2822 / RSS pubDate
    try:
        dt = email.utils.parsedate_to_datetime(text)
        if dt is not None:
            return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError, IndexError):
        pass

    return None


def _is_within_lookback(published: str, lookback_hours: int, now_utc: datetime) -> bool | None:
    dt = _parse_timestamp(published)
    if dt is None:
        return None
    return (now_utc - dt.astimezone(timezone.utc)) <= timedelta(hours=lookback_hours)


def _http_get(
    url: str,
    *,
    timeout: int,
    max_bytes: int,
    user_agent: str = USER_AGENT,
) -> tuple[bytes, bool]:
    if not is_http_url(url):
        raise ValueError(f"Unsupported URL scheme (expected http or https): {url}")
    req = urllib.request.Request(url, headers={"User-Agent": user_agent})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read(max_bytes + 1)
    truncated = len(data) > max_bytes
    return (data[:max_bytes] if truncated else data), truncated


def _first_nonempty(mapping: dict[str, str], *keys: str) -> str:
    for key in keys:
        if mapping.get(key):
            return mapping[key]
    return ""


def parse_feed_xml(
    raw: bytes,
    *,
    limit: int = 10,
    lookback_hours: int = 36,
    now_utc: datetime | None = None,
) -> list[FeedItem]:
    ref_now = now_utc or datetime.now(timezone.utc)
    root = ET.fromstring(raw)
    root_name = _strip_ns(root.tag).lower()

    items: list[FeedItem] = []

    if root_name in ("rss", "rdf"):
        nodes = [el for el in root.iter() if _strip_ns(el.tag).lower() == "item"]
        for node in nodes[:limit]:
            fields: dict[str, str] = {}
            for child in node:
                key = _strip_ns(child.tag).lower()
                if key in ("title", "link", "description", "encoded", "summary", "pubdate", "date"):
                    text = (child.text or "").strip()
                    if text and key not in fields:
                        fields[key] = text

            title = html_to_text(fields.get("title", ""), max_chars=240)
            link = fields.get("link", "")
            raw_summary = _first_nonempty(fields, "description", "summary", "encoded")
            summary = html_to_text(raw_summary, max_chars=MAX_SUMMARY_CHARS)
            published = _first_nonempty(fields, "pubdate", "date")

            if title or link:
                items.append(
                    FeedItem(
                        title=title,
                        link=link,
                        summary=summary,
                        published=published,
                        within_lookback=_is_within_lookback(published, lookback_hours, ref_now),
                    )
                )
    elif root_name == "feed":
        nodes = [el for el in root if _strip_ns(el.tag).lower() == "entry"]
        for node in nodes[:limit]:
            fields = {}
            fallback_link = ""
            alternate_link = ""
            for child in node:
                key = _strip_ns(child.tag).lower()
                if key in ("title", "summary", "content", "published", "updated"):
                    text = (child.text or "").strip()
                    if text and key not in fields:
                        fields[key] = text
                elif key == "link":
                    href = (child.attrib.get("href") or (child.text or "")).strip()
                    if not href:
                        continue
                    rel = (child.attrib.get("rel") or "alternate").strip().lower()
                    if not fallback_link:
                        fallback_link = href
                    if rel == "alternate" and not alternate_link:
                        alternate_link = href

            title = html_to_text(fields.get("title", ""), max_chars=240)
            link = alternate_link or fallback_link
            raw_summary = _first_nonempty(fields, "summary", "content")
            summary = html_to_text(raw_summary, max_chars=MAX_SUMMARY_CHARS)
            published = _first_nonempty(fields, "published", "updated")

            if title or link:
                items.append(
                    FeedItem(
                        title=title,
                        link=link,
                        summary=summary,
                        published=published,
                        within_lookback=_is_within_lookback(published, lookback_hours, ref_now),
                    )
                )
    else:
        raise ValueError(f"Unsupported feed root: {root.tag}")

    return items


def fetch_feed(
    feed: FeedConfig,
    *,
    limit: int = 10,
    timeout: int = 15,
    lookback_hours: int = 36,
) -> FeedResult:
    try:
        raw, truncated = _http_get(feed.url, timeout=timeout, max_bytes=MAX_FEED_BYTES)
        if truncated:
            raise ValueError(f"Feed response exceeded {MAX_FEED_BYTES} bytes")
        items = parse_feed_xml(raw, limit=limit, lookback_hours=lookback_hours)
    except (urllib.error.URLError, TimeoutError, OSError, ET.ParseError, ValueError) as exc:
        return FeedResult(name=feed.name, url=feed.url, category=feed.category, error=str(exc))

    return FeedResult(name=feed.name, url=feed.url, category=feed.category, items=items)


def fetch_url(entry: UrlConfig, *, timeout: int = 15) -> UrlResult:
    try:
        raw, byte_truncated = _http_get(entry.url, timeout=timeout, max_bytes=MAX_URL_BYTES)
        text = raw.decode("utf-8", errors="replace")
        title, preview, char_truncated = extract_html_text(text, max_chars=MAX_PREVIEW_CHARS)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        return UrlResult(name=entry.name, url=entry.url, category=entry.category, error=str(exc))

    return UrlResult(
        name=entry.name,
        url=entry.url,
        category=entry.category,
        title=title,
        preview=preview,
        truncated=byte_truncated or char_truncated,
    )


def _recent_git_commits(path: Path, lookback_hours: int) -> list[str]:
    try:
        check = subprocess.run(
            ["git", "-C", str(path), "rev-parse", "--is-inside-work-tree"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if check.returncode != 0 or check.stdout.strip() != "true":
            return []
        log = subprocess.check_output(
            [
                "git",
                "-C",
                str(path),
                "log",
                f"--since={lookback_hours} hours ago",
                "--oneline",
                "-n",
                "20",
            ],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=10,
        ).strip()
        return log.splitlines() if log else []
    except (subprocess.SubprocessError, OSError):
        return []


def inspect_local_path(entry: LocalPathConfig, *, lookback_hours: int = 36) -> LocalPathResult:
    path = Path(entry.path).expanduser().resolve()
    if not path.exists():
        return LocalPathResult(name=entry.name, path=str(path), error="Path does not exist")

    if path.is_file():
        try:
            with path.open("rb") as handle:
                chunk = handle.read(MAX_FILE_READ_BYTES + 1)
            byte_truncated = len(chunk) > MAX_FILE_READ_BYTES
            text = chunk[:MAX_FILE_READ_BYTES].decode("utf-8", errors="replace")
            char_truncated = len(text) > MAX_PREVIEW_CHARS
            return LocalPathResult(
                name=entry.name,
                path=str(path),
                kind="file",
                preview=text[:MAX_PREVIEW_CHARS],
                truncated=byte_truncated or char_truncated,
            )
        except OSError as exc:
            return LocalPathResult(name=entry.name, path=str(path), kind="file", error=str(exc))

    if not path.is_dir():
        return LocalPathResult(name=entry.name, path=str(path), error="Unsupported path type")

    commits = _recent_git_commits(path, lookback_hours)

    entries_with_mtime: list[tuple[float, DirEntry]] = []
    try:
        children = list(path.iterdir())
    except OSError as exc:
        return LocalPathResult(
            name=entry.name,
            path=str(path),
            kind="dir",
            recent_git_commits=commits,
            error=str(exc),
        )

    for child in children:
        if child.name.startswith("."):
            continue
        try:
            st = child.stat()
            is_dir = child.is_dir()
        except OSError:
            continue
        entries_with_mtime.append(
            (
                st.st_mtime,
                DirEntry(
                    name=child.name,
                    is_dir=is_dir,
                    modified=datetime.fromtimestamp(st.st_mtime, tz=timezone.utc).isoformat(),
                ),
            )
        )

    entries_with_mtime.sort(key=lambda pair: pair[0], reverse=True)
    return LocalPathResult(
        name=entry.name,
        path=str(path),
        kind="dir",
        recent_git_commits=commits,
        recent_entries=[item for _, item in entries_with_mtime[:15]],
    )


def load_prior_report_context(data_dir: Path) -> dict[str, Any] | None:
    from reports_store import latest_daily_context

    return latest_daily_context(data_dir)


def load_recent_covered_items(data_dir: Path, *, limit: int = 7) -> list[dict[str, Any]]:
    from reports_store import recent_daily_contexts

    merged: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for ctx in recent_daily_contexts(data_dir, limit=limit):
        date = str(ctx.get("date") or "")
        for item in ctx.get("covered_items") or []:
            title = str(item.get("title") or "").strip()
            url = str(item.get("url") or "").strip()
            key = (url.lower(), title.lower())
            if not (title or url) or key in seen:
                continue
            seen.add(key)
            merged.append({"date": date, "title": title, "url": url or None})
    return merged


def _as_float(value: Any) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    return None


def parse_yahoo_chart(raw: bytes, stock: StockConfig) -> StockQuote:
    quote_url = YAHOO_QUOTE_URL.format(symbol=quote(stock.symbol, safe=""))
    payload = json.loads(raw.decode("utf-8", errors="replace"))
    chart = payload.get("chart")
    if not isinstance(chart, dict):
        raise ValueError("Missing 'chart' object in quote response")

    if chart.get("error"):
        err = chart["error"]
        desc = err.get("description") if isinstance(err, dict) else str(err)
        raise ValueError(f"Quote error: {desc}")

    results = chart.get("result") or []
    if not results or not isinstance(results[0], dict):
        raise ValueError(f"No chart data returned for {stock.symbol}")

    result = results[0]
    meta = result.get("meta") or {}
    indicators = (result.get("indicators") or {}).get("quote") or []
    raw_closes = (indicators[0].get("close") or []) if indicators and isinstance(indicators[0], dict) else []
    closes = [float(c) for c in raw_closes if isinstance(c, (int, float)) and not isinstance(c, bool)]

    price = _as_float(meta.get("regularMarketPrice"))
    if price is None and closes:
        price = closes[-1]

    # For range=5d&interval=1d, chartPreviousClose is the close prior to the 5-day window,
    # while closes[-2] (when available) is the immediately preceding trading session's close.
    previous_close: float | None = None
    if len(closes) >= 2:
        previous_close = closes[-2]
    else:
        previous_close = _as_float(meta.get("previousClose")) or _as_float(meta.get("chartPreviousClose"))

    five_day_base = _as_float(meta.get("chartPreviousClose"))
    if five_day_base is None and closes:
        five_day_base = closes[0]

    change: float | None = None
    change_pct: float | None = None
    if price is not None and previous_close is not None and previous_close != 0:
        change = round(price - previous_close, 4)
        change_pct = round((price - previous_close) / previous_close * 100.0, 2)

    five_day_change_pct: float | None = None
    if price is not None and five_day_base is not None and five_day_base != 0:
        five_day_change_pct = round((price - five_day_base) / five_day_base * 100.0, 2)

    market_ts = _as_float(meta.get("regularMarketTime"))
    market_time = (
        datetime.fromtimestamp(market_ts, tz=timezone.utc).isoformat()
        if market_ts is not None
        else ""
    )

    return StockQuote(
        symbol=stock.symbol,
        name=stock.name,
        exchange=stock.exchange or str(meta.get("exchangeName") or ""),
        currency=str(meta.get("currency") or ""),
        price=round(price, 4) if price is not None else None,
        previous_close=round(previous_close, 4) if previous_close is not None else None,
        change=change,
        change_pct=change_pct,
        five_day_change_pct=five_day_change_pct,
        market_time=market_time,
        url=quote_url,
        source="yahoo",
    )


def _infer_stooq_symbol(stock: StockConfig) -> str:
    if stock.stooq_symbol:
        return stock.stooq_symbol.lower()
    sym = stock.symbol.strip().upper()
    if sym in _STOOQ_INDEX_MAP:
        return _STOOQ_INDEX_MAP[sym]
    if sym.startswith("^"):
        return sym.lower()
    if "." in sym:
        return sym.lower()
    return f"{sym.lower()}.us"


def _infer_currency(stock: StockConfig) -> str:
    ex = stock.exchange.upper()
    sym = stock.symbol.upper()
    if "TSX" in ex or sym.endswith(".TO") or sym == "^GSPTSE":
        return "CAD"
    if any(tok in ex for tok in ("NASDAQ", "NYSE", "AMEX", "US")) or "." not in sym:
        return "USD"
    return ""


def parse_stooq_csv(raw: bytes, stock: StockConfig) -> StockQuote:
    quote_url = YAHOO_QUOTE_URL.format(symbol=quote(stock.symbol, safe=""))
    text = raw.decode("utf-8", errors="replace").strip()
    if not text or "No data" in text:
        raise ValueError(f"No Stooq CSV data returned for {stock.symbol}")

    rows: list[tuple[str, float]] = []
    reader = csv.DictReader(io.StringIO(text))
    for row in reader:
        date_val = (row.get("Date") or "").strip()
        close_raw = (row.get("Close") or "").strip()
        if not date_val or not close_raw:
            continue
        try:
            rows.append((date_val, float(close_raw)))
        except ValueError:
            continue

    if not rows:
        raise ValueError(f"Empty Stooq CSV series for {stock.symbol}")

    rows.sort(key=lambda pair: pair[0])
    last_date, price = rows[-1]
    previous_close = rows[-2][1] if len(rows) >= 2 else None
    five_day_base = rows[-6][1] if len(rows) >= 6 else rows[0][1]

    change: float | None = None
    change_pct: float | None = None
    if previous_close is not None and previous_close != 0:
        change = round(price - previous_close, 4)
        change_pct = round((price - previous_close) / previous_close * 100.0, 2)

    five_day_change_pct: float | None = None
    if five_day_base != 0 and len(rows) >= 2:
        five_day_change_pct = round((price - five_day_base) / five_day_base * 100.0, 2)

    return StockQuote(
        symbol=stock.symbol,
        name=stock.name,
        exchange=stock.exchange,
        currency=_infer_currency(stock),
        price=round(price, 4),
        previous_close=round(previous_close, 4) if previous_close is not None else None,
        change=change,
        change_pct=change_pct,
        five_day_change_pct=five_day_change_pct,
        market_time=last_date,
        url=quote_url,
        source="stooq",
    )


def fetch_stock_stooq(stock: StockConfig, *, timeout: int = 15) -> StockQuote:
    stooq_sym = quote(_infer_stooq_symbol(stock), safe="")
    start_date = (datetime.now(timezone.utc) - timedelta(days=21)).strftime("%Y%m%d")
    url = STOOQ_CSV_URL.format(symbol=stooq_sym, start_date=start_date)
    raw, truncated = _http_get(
        url,
        timeout=timeout,
        max_bytes=MAX_MARKET_BYTES,
        user_agent=USER_AGENT,
    )
    if truncated:
        raise ValueError(f"Stooq response exceeded {MAX_MARKET_BYTES} bytes")
    return parse_stooq_csv(raw, stock)


def fetch_stock(stock: StockConfig, *, timeout: int = 15) -> StockQuote:
    encoded = quote(stock.symbol, safe="")
    url = YAHOO_CHART_URL.format(symbol=encoded)
    quote_url = YAHOO_QUOTE_URL.format(symbol=encoded)
    yahoo_err: str | None = None
    try:
        raw, truncated = _http_get(
            url,
            timeout=timeout,
            max_bytes=MAX_MARKET_BYTES,
            user_agent=MARKET_USER_AGENT,
        )
        if truncated:
            raise ValueError(f"Market response exceeded {MAX_MARKET_BYTES} bytes")
        return parse_yahoo_chart(raw, stock)
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError, ValueError) as exc:
        yahoo_err = str(exc)

    try:
        return fetch_stock_stooq(stock, timeout=timeout)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as stooq_exc:
        return StockQuote(
            symbol=stock.symbol,
            name=stock.name,
            exchange=stock.exchange,
            url=quote_url,
            error=f"yahoo: {yahoo_err}; stooq: {stooq_exc}",
        )


def build_snapshot(cfg: AppConfig, *, data_dir: Path = REPORT_DATA_DIR) -> dict[str, Any]:
    lookback = cfg.report.lookback_hours
    enabled_feeds = [f for f in cfg.feeds if f.enabled]
    enabled_urls = [u for u in cfg.urls if u.enabled]
    enabled_paths = [p for p in cfg.local_paths if p.enabled]
    enabled_stocks = [s for s in cfg.stocks if s.enabled]

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        feed_futs = [pool.submit(fetch_feed, f, lookback_hours=lookback) for f in enabled_feeds]
        url_futs = [pool.submit(fetch_url, u) for u in enabled_urls]
        path_futs = [pool.submit(inspect_local_path, p, lookback_hours=lookback) for p in enabled_paths]
        stock_futs = [pool.submit(fetch_stock, s) for s in enabled_stocks]

        feed_results = [asdict(f.result()) for f in feed_futs]
        url_results = [asdict(f.result()) for f in url_futs]
        path_results = [asdict(f.result()) for f in path_futs]
        stock_results = [asdict(f.result()) for f in stock_futs]

    now_local = now_in_tz(cfg.report.timezone)
    return {
        "fetched_at": now_local.isoformat(),
        "today": now_local.strftime("%Y-%m-%d"),
        "report": asdict(cfg.report),
        "topics": [asdict(t) for t in cfg.topics],
        "stocks": stock_results,
        "feeds": feed_results,
        "urls": url_results,
        "local_paths": path_results,
        "agent_discovery": asdict(cfg.agent_discovery),
        "prior_report": load_prior_report_context(data_dir),
        "recent_covered_items": load_recent_covered_items(data_dir, limit=cfg.report.dedup_days),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch configured daily-report sources into JSON.")
    parser.add_argument("--config", type=Path, default=CONFIG_PATH)
    parser.add_argument("--data-dir", type=Path, default=REPORT_DATA_DIR)
    parser.add_argument("--out", type=Path, default=None, help="Write snapshot JSON atomically to this path")
    args = parser.parse_args()

    try:
        cfg = load_config(args.config)
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
        print(f"Config error: {exc}", file=sys.stderr)
        return 1

    snapshot = build_snapshot(cfg, data_dir=args.data_dir)
    rendered = json.dumps(snapshot, indent=2, ensure_ascii=False)
    if args.out is not None:
        atomic_write_text(args.out, rendered + "\n")
    else:
        print(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
