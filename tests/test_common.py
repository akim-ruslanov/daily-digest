from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import common  # noqa: E402


class TestCommon(unittest.TestCase):
    def test_load_config_parses_shorthand_and_objects(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cfg_path = Path(td) / "sources.json"
            cfg_path.write_text(
                json.dumps(
                    {
                        "report": {
                            "title": "Morning Brief",
                            "timezone": "America/Denver",
                            "max_items_per_section": 4,
                            "lookback_hours": 24,
                        },
                        "user_sources": {
                            "topics": ["Systems", {"name": "AI", "focus": "Agents"}],
                            "feeds": [
                                "https://example.com/rss.xml",
                                {"name": "DSA", "url": "https://www.debian.org/security/dsa", "category": "Linux"},
                            ],
                            "urls": ["https://example.org/changelog"],
                            "local_paths": ["/tmp/notes", {"name": "Repo", "path": "/tmp/repo"}],
                            "stocks": [
                                "googl",
                                {"symbol": "xeqt.to", "name": "iShares Core Equity ETF", "exchange": "TSX"},
                            ],
                        },
                        "agent_discovery": {"enabled": False, "max_discovered_items": 3},
                    }
                ),
                encoding="utf-8",
            )
            cfg = common.load_config(cfg_path)
            self.assertEqual(cfg.report.title, "Morning Brief")
            self.assertEqual(cfg.report.timezone, "America/Denver")
            self.assertEqual(cfg.report.lookback_hours, 24)
            self.assertEqual(len(cfg.topics), 2)
            self.assertEqual(cfg.feeds[0].name, "https://example.com/rss.xml")
            self.assertEqual(cfg.feeds[1].category, "Linux")
            self.assertEqual(cfg.urls[0].url, "https://example.org/changelog")
            self.assertEqual(cfg.local_paths[1].name, "Repo")
            self.assertEqual(cfg.stocks[0].symbol, "GOOGL")
            self.assertEqual(cfg.stocks[1].symbol, "XEQT.TO")
            self.assertEqual(cfg.stocks[1].exchange, "TSX")
            self.assertFalse(cfg.agent_discovery.enabled)

    def test_load_config_rejects_missing_feed_url(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cfg_path = Path(td) / "sources.json"
            cfg_path.write_text(
                json.dumps({"user_sources": {"feeds": [{"name": "Broken"}]}}),
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                common.load_config(cfg_path)

    def test_validate_iso_date(self) -> None:
        self.assertEqual(common.validate_iso_date("2026-12-05"), "2026-12-05")
        for bad in ("2026-2-5", "2026-02-30", "draft", "../2026-12-05"):
            with self.assertRaises(ValueError):
                common.validate_iso_date(bad)

    def test_parse_report_stem(self) -> None:
        self.assertEqual(common.parse_report_stem("2026-12-08"), ("2026-12-08", ""))
        self.assertEqual(
            common.parse_report_stem("2026-12-08-cursor-plugins"),
            ("2026-12-08", "cursor-plugins"),
        )
        for bad in (
            "2026-02-30-slug",
            "2026-12-08-",
            "2026-12-08-Bad_Slug",
            "2026-12-08--double",
            "../2026-12-08-slug",
        ):
            with self.assertRaises(ValueError):
                common.parse_report_stem(bad)

    def test_is_http_url(self) -> None:
        self.assertTrue(common.is_http_url("https://example.com/path?a=1"))
        self.assertTrue(common.is_http_url("http://localhost:8080/"))
        for bad in ("javascript:alert(1)", "file:///etc/passwd", "data:text/html,hi", "example.com", ""):
            self.assertFalse(common.is_http_url(bad))

    def test_extract_html_text_strips_scripts_and_truncates(self) -> None:
        raw = (
            "<html><head><title>Today's &amp; Tomorrow's News</title>"
            "<style>body{color:red}</style><script>alert('x')</script></head>"
            "<body><h1>Hello</h1><p>World   &mdash;   content here.</p></body></html>"
        )
        title, text, truncated = common.extract_html_text(raw, max_chars=20)
        self.assertEqual(title, "Today's & Tomorrow's News")
        self.assertNotIn("alert", text)
        self.assertNotIn("color:red", text)
        self.assertTrue(truncated)
        self.assertTrue(text.endswith("..."))

    def test_atomic_write_text_replaces_content(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            target = Path(td) / "sub" / "file.html"
            common.atomic_write_text(target, "v1")
            self.assertEqual(target.read_text(encoding="utf-8"), "v1")
            common.atomic_write_text(target, "v2")
            self.assertEqual(target.read_text(encoding="utf-8"), "v2")
            self.assertEqual(list(target.parent.iterdir()), [target])


if __name__ == "__main__":
    unittest.main()
