from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import common  # noqa: E402
import fetch_sources  # noqa: E402


class TestFetchSources(unittest.TestCase):
    def test_parse_rss_and_rdf_normalize_to_same_shape(self) -> None:
        now = datetime(2026, 12, 5, 18, 0, tzinfo=timezone.utc)
        rdf_xml = b"""<?xml version="1.0" encoding="utf-8"?>
        <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"
                 xmlns:dc="http://purl.org/dc/elements/1.1/"
                 xmlns="http://purl.org/rss/1.0/">
          <item>
            <title>DSA-9999-1 openssl</title>
            <link>https://www.debian.org/security/2026/dsa-9999</link>
            <description>&lt;p&gt;Security update for &lt;b&gt;openssl&lt;/b&gt;.&lt;/p&gt;</description>
            <dc:date>2026-12-05T12:00:00Z</dc:date>
          </item>
          <item>
            <title>DSA-9990-1 oldpkg</title>
            <link>https://www.debian.org/security/2026/dsa-9990</link>
            <description>Old advisory</description>
            <dc:date>2026-11-01T12:00:00Z</dc:date>
          </item>
        </rdf:RDF>
        """
        items = fetch_sources.parse_feed_xml(rdf_xml, lookback_hours=36, now_utc=now)
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0].title, "DSA-9999-1 openssl")
        self.assertEqual(items[0].summary, "Security update for openssl.")
        self.assertTrue(items[0].within_lookback)
        self.assertFalse(items[1].within_lookback)

    def test_parse_atom_prefers_alternate_link_over_self(self) -> None:
        now = datetime(2026, 12, 5, 18, 0, tzinfo=timezone.utc)
        atom_xml = b"""<?xml version="1.0" encoding="utf-8"?>
        <feed xmlns="http://www.w3.org/2005/Atom">
          <entry>
            <title>Release 2.0</title>
            <link rel="self" href="https://example.com/feed/entry/1" />
            <link rel="alternate" href="https://example.com/posts/release-2" />
            <updated>2026-12-05T10:00:00Z</updated>
            <summary>&lt;div&gt;Highlights &amp; fixes&lt;/div&gt;</summary>
          </entry>
        </feed>
        """
        items = fetch_sources.parse_feed_xml(atom_xml, lookback_hours=36, now_utc=now)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].link, "https://example.com/posts/release-2")
        self.assertEqual(items[0].summary, "Highlights & fixes")
        self.assertTrue(items[0].within_lookback)

    def test_fetch_feed_blocks_file_scheme(self) -> None:
        res = fetch_sources.fetch_feed(common.FeedConfig(name="Bad", url="file:///etc/passwd"))
        self.assertIsNotNone(res.error)
        self.assertIn("Unsupported URL scheme", res.error or "")
        self.assertEqual(res.items, [])

    def test_inspect_local_path_handles_broken_symlink_and_large_file(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            big_file = root / "big.txt"
            big_file.write_text("A" * 20_000, encoding="utf-8")

            file_res = fetch_sources.inspect_local_path(common.LocalPathConfig(name="Big", path=str(big_file)))
            self.assertEqual(file_res.kind, "file")
            self.assertTrue(file_res.truncated)
            self.assertEqual(len(file_res.preview or ""), fetch_sources.MAX_PREVIEW_CHARS)

            (root / "good.md").write_text("hello", encoding="utf-8")
            (root / "broken_link").symlink_to(root / "does_not_exist")

            dir_res = fetch_sources.inspect_local_path(common.LocalPathConfig(name="Dir", path=str(root)))
            self.assertIsNone(dir_res.error)
            self.assertEqual(dir_res.kind, "dir")
            names = {entry.name for entry in dir_res.recent_entries}
            self.assertIn("good.md", names)
            self.assertNotIn("broken_link", names)

    def test_inspect_local_path_reads_git_commits_in_subdirectory(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo, check=True)
            subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, check=True)
            sub = repo / "nested"
            sub.mkdir()
            (sub / "note.md").write_text("hi", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=repo, check=True)
            subprocess.run(["git", "commit", "-q", "-m", "Add nested note"], cwd=repo, check=True)

            res = fetch_sources.inspect_local_path(
                common.LocalPathConfig(name="Sub", path=str(sub)),
                lookback_hours=36,
            )
            self.assertTrue(any("Add nested note" in c for c in res.recent_git_commits))

    def test_load_prior_report_context(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            data_dir = Path(td)
            (data_dir / "2026-12-04.json").write_text(
                json.dumps(
                    {
                        "date": "2026-12-04",
                        "title": "Brief — 2026-12-04",
                        "sections": [
                            {
                                "name": "AI",
                                "items": [{"title": "Story 1", "url": "https://example.com/1"}],
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            (data_dir / "2026-12-03.json").write_text(
                json.dumps({"date": "2026-12-03", "title": "Older", "sections": []}),
                encoding="utf-8",
            )
            # Newer one-off reports should not override the prior daily report for deduplication
            (data_dir / "2026-12-08-personal-agent.json").write_text(
                json.dumps(
                    {
                        "date": "2026-12-08",
                        "kind": "one-off",
                        "title": "Code Walkthrough",
                        "sections": [{"name": "Code", "items": [{"title": "Walkthrough", "url": None}]}],
                    }
                ),
                encoding="utf-8",
            )
            prior = fetch_sources.load_prior_report_context(data_dir)
            self.assertIsNotNone(prior)
            assert prior is not None
            self.assertEqual(prior["date"], "2026-12-04")
            self.assertEqual(prior["covered_items"], [{"title": "Story 1", "url": "https://example.com/1"}])

            # Newer Markdown daily report supersedes JSON and extracts markdown links for deduplication
            (data_dir / "2026-12-09.md").write_text(
                "---\ndate: 2026-12-09\nkind: daily\ntitle: \"Daily Briefing — 2026-12-09\"\n---\n\n"
                "## AI\n### [New Release Notes](https://example.org/release)\nGreat update.\n",
                encoding="utf-8",
            )
            prior_md = fetch_sources.load_prior_report_context(data_dir)
            self.assertIsNotNone(prior_md)
            assert prior_md is not None
            self.assertEqual(prior_md["date"], "2026-12-09")
            self.assertEqual(
                prior_md["covered_items"],
                [{"title": "New Release Notes", "url": "https://example.org/release"}],
            )

    def test_parse_yahoo_chart_calculates_1d_and_5d_moves(self) -> None:
        raw = json.dumps(
            {
                "chart": {
                    "result": [
                        {
                            "meta": {
                                "currency": "CAD",
                                "symbol": "^GSPTSE",
                                "exchangeName": "TOR",
                                "regularMarketPrice": 25500.0,
                                "chartPreviousClose": 25000.0,
                                "regularMarketTime": 1764964800,
                            },
                            "indicators": {
                                "quote": [
                                    {"close": [25100.0, None, 25250.0, 25500.0]}
                                ]
                            },
                        }
                    ],
                    "error": None,
                }
            }
        ).encode("utf-8")
        quote = fetch_sources.parse_yahoo_chart(
            raw,
            common.StockConfig(symbol="^GSPTSE", name="S&P/TSX Composite Index", exchange="TSX"),
        )
        self.assertEqual(quote.symbol, "^GSPTSE")
        self.assertEqual(quote.currency, "CAD")
        self.assertEqual(quote.price, 25500.0)
        self.assertEqual(quote.previous_close, 25250.0)
        self.assertEqual(quote.change, 250.0)
        self.assertEqual(quote.change_pct, 0.99)
        self.assertEqual(quote.five_day_change_pct, 2.0)
        self.assertEqual(quote.url, "https://finance.yahoo.com/quote/%5EGSPTSE/")

    def test_build_snapshot_runs_concurrently_and_preserves_order(self) -> None:
        cfg = common.AppConfig(
            report=common.ReportSettings(title="Test", timezone="America/Denver", lookback_hours=24),
            topics=[common.TopicConfig(name="Linux")],
            feeds=[
                common.FeedConfig(name="F1", url="https://example.com/1"),
                common.FeedConfig(name="F2", url="https://example.com/2"),
            ],
            urls=[common.UrlConfig(name="U1", url="https://example.com/page")],
            local_paths=[],
            agent_discovery=common.DiscoveryConfig(),
            stocks=[
                common.StockConfig(symbol="GOOGL", name="Alphabet"),
                common.StockConfig(symbol="XEQT.TO", name="iShares Core Equity ETF", exchange="TSX"),
            ],
        )
        with (
            mock.patch.object(
                fetch_sources,
                "fetch_feed",
                side_effect=lambda f, **kw: fetch_sources.FeedResult(name=f.name, url=f.url, category=f.category),
            ),
            mock.patch.object(
                fetch_sources,
                "fetch_url",
                side_effect=lambda u, **kw: fetch_sources.UrlResult(
                    name=u.name, url=u.url, category=u.category, title="Page", preview="Body"
                ),
            ),
            mock.patch.object(
                fetch_sources,
                "fetch_stock",
                side_effect=lambda s, **kw: fetch_sources.StockQuote(
                    symbol=s.symbol, name=s.name, exchange=s.exchange, price=100.0, change_pct=1.25
                ),
            ),
        ):
            snap = fetch_sources.build_snapshot(cfg, data_dir=Path("/nonexistent-dir"))

        self.assertEqual([f["name"] for f in snap["feeds"]], ["F1", "F2"])
        self.assertEqual([s["symbol"] for s in snap["stocks"]], ["GOOGL", "XEQT.TO"])
        self.assertEqual(snap["urls"][0]["title"], "Page")
        self.assertIsNone(snap["prior_report"])
        self.assertEqual(snap["recent_covered_items"], [])

    def test_stooq_csv_fallback_and_disabled_source_filtering(self) -> None:
        csv_bytes = (
            b"Date,Open,High,Low,Close,Volume\n"
            b"2026-12-14,100,101,99,100.0,1000\n"
            b"2026-12-15,100,102,100,101.0,1000\n"
            b"2026-12-16,101,103,101,102.0,1000\n"
            b"2026-12-17,102,104,102,103.0,1000\n"
            b"2026-12-18,103,105,103,104.0,1000\n"
            b"2026-12-21,104,106,104,105.0,1000\n"
        )
        stock = common.StockConfig(symbol="GOOGL", name="Alphabet", exchange="NASDAQ")
        quote = fetch_sources.parse_stooq_csv(csv_bytes, stock)
        self.assertEqual(quote.source, "stooq")
        self.assertEqual(quote.currency, "USD")
        self.assertEqual(quote.price, 105.0)
        self.assertEqual(quote.previous_close, 104.0)
        self.assertEqual(quote.change_pct, 0.96)
        self.assertEqual(quote.five_day_change_pct, 5.0)

        with (
            mock.patch.object(fetch_sources, "_http_get", side_effect=OSError("HTTP 429")),
            mock.patch.object(fetch_sources, "fetch_stock_stooq", return_value=quote),
        ):
            fallback = fetch_sources.fetch_stock(stock)
        self.assertEqual(fallback.source, "stooq")
        self.assertIsNone(fallback.error)

        cfg = common.AppConfig(
            report=common.ReportSettings(title="Test", timezone="UTC", dedup_days=7),
            topics=[],
            feeds=[
                common.FeedConfig(name="Active", url="https://example.com/a", enabled=True),
                common.FeedConfig(name="Paused", url="https://example.com/b", enabled=False),
            ],
            urls=[],
            local_paths=[],
            agent_discovery=common.DiscoveryConfig(),
            stocks=[
                common.StockConfig(symbol="GOOGL", name="Alphabet", enabled=True),
                common.StockConfig(symbol="OLD", name="Paused Stock", enabled=False),
            ],
        )
        with (
            mock.patch.object(
                fetch_sources,
                "fetch_feed",
                side_effect=lambda f, **kw: fetch_sources.FeedResult(name=f.name, url=f.url, category=f.category),
            ),
            mock.patch.object(fetch_sources, "fetch_stock", return_value=quote),
        ):
            snap = fetch_sources.build_snapshot(cfg, data_dir=Path("/nonexistent-dir"))
        self.assertEqual([f["name"] for f in snap["feeds"]], ["Active"])
        self.assertEqual([s["symbol"] for s in snap["stocks"]], ["GOOGL"])

    def test_recent_covered_items_merges_multiple_daily_reports(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            data_dir = Path(td)
            (data_dir / "2026-12-19.md").write_text(
                "---\ndate: 2026-12-19\nkind: daily\n---\n\n## AI\n### [Story A](https://example.com/a)\n",
                encoding="utf-8",
            )
            (data_dir / "2026-12-20.md").write_text(
                "---\ndate: 2026-12-20\nkind: daily\n---\n\n## AI\n"
                "### [Story A](https://example.com/a)\n### [Story B](https://example.com/b)\n",
                encoding="utf-8",
            )
            items = fetch_sources.load_recent_covered_items(data_dir, limit=7)
            urls = [item["url"] for item in items]
            self.assertEqual(urls, ["https://example.com/a", "https://example.com/b"])


if __name__ == "__main__":
    unittest.main()
