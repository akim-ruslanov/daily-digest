from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import build_site  # noqa: E402


def _write_config(path: Path, title: str = "Daily Briefing", tz: str = "America/Denver") -> None:
    path.write_text(
        json.dumps({"report": {"title": title, "timezone": tz}}),
        encoding="utf-8",
    )


def _sample_report(date: str, summary: str = "Today's highlights & <security> updates.") -> dict:
    return {
        "date": date,
        "summary": summary,
        "executive_summary": ["Key point with 'quotes' & <tags>."],
        "markets": [
            {
                "symbol": "GOOGL",
                "name": "Alphabet",
                "price": 192.45,
                "currency": "USD",
                "change_pct": 1.35,
                "five_day_change_pct": -0.4,
                "note": "AI cloud momentum",
                "url": "https://finance.yahoo.com/quote/GOOGL/",
            },
            {
                "symbol": "XEQT.TO",
                "name": "iShares Core Equity ETF",
                "price": 34.2,
                "currency": "CAD",
                "change_pct": -0.25,
                "five_day_change_pct": 0.9,
                "note": "Broad TSX & global pullback",
            },
        ],
        "sections": [
            {
                "name": "Linux & Self-Hosting",
                "items": [
                    {
                        "title": "DSA-1234 <kernel>",
                        "url": "https://www.debian.org/security/2026/dsa-1234",
                        "source_type": "user",
                        "source_name": "Debian Security Advisories",
                        "published": date,
                        "summary": "Kernel security update.",
                    },
                    {
                        "title": "Local notes check",
                        "url": None,
                        "source_type": "agent",
                        "source_name": "/home/mika/notes",
                        "summary": "Reviewed recent updates.",
                    },
                ],
            }
        ],
        "notes": ["Feed X timed out."],
    }


class TestBuildSite(unittest.TestCase):
    def test_build_renders_reports_escaping_apostrophes_and_html(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            cfg = root / "sources.json"
            data_dir = root / "data" / "reports"
            site_dir = root / "site"
            data_dir.mkdir(parents=True)
            _write_config(cfg, title="Mika's Briefing")

            (data_dir / "2026-12-04.json").write_text(
                json.dumps(_sample_report("2026-12-04", "Yesterday's news.")), encoding="utf-8"
            )
            (data_dir / "2026-12-05.json").write_text(
                json.dumps(_sample_report("2026-12-05")), encoding="utf-8"
            )

            reports = build_site.build_site(config_path=cfg, data_dir=data_dir, site_dir=site_dir)
            self.assertEqual([r.date for r in reports], ["2026-12-05", "2026-12-04"])

            report_html = (site_dir / "reports" / "2026-12-05.html").read_text(encoding="utf-8")
            self.assertIn("Today&#x27;s highlights &amp; &lt;security&gt; updates.", report_html)
            self.assertIn("DSA-1234 &lt;kernel&gt;", report_html)
            self.assertIn("Market Movements", report_html)
            self.assertIn("192.45 USD", report_html)
            self.assertIn('class="delta delta-up">+1.35%</span>', report_html)
            self.assertIn('class="delta delta-down">-0.25%</span>', report_html)
            self.assertIn('class="badge badge-user">User Source</span>', report_html)
            self.assertIn('class="badge badge-agent">Agent Discovered</span>', report_html)
            self.assertIn("Source Status &amp; Notes", report_html)

            index_html = (site_dir / "index.html").read_text(encoding="utf-8")
            self.assertIn("Mika&#x27;s Briefing", index_html)
            self.assertIn("Today&#x27;s highlights &amp; &lt;security&gt; updates.", index_html)

            latest_html = (site_dir / "latest.html").read_text(encoding="utf-8")
            self.assertIn("url=reports/2026-12-05.html", latest_html)

    def test_empty_archive_removes_orphan_html_and_redirects_latest_to_index(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            cfg = root / "sources.json"
            data_dir = root / "data" / "reports"
            site_dir = root / "site"
            data_dir.mkdir(parents=True)
            _write_config(cfg)

            (data_dir / "2026-12-05.json").write_text(json.dumps(_sample_report("2026-12-05")), encoding="utf-8")
            build_site.build_site(config_path=cfg, data_dir=data_dir, site_dir=site_dir)
            self.assertTrue((site_dir / "reports" / "2026-12-05.html").exists())

            # Remove all report JSONs and rebuild
            (data_dir / "2026-12-05.json").unlink()
            reports = build_site.build_site(config_path=cfg, data_dir=data_dir, site_dir=site_dir)
            self.assertEqual(reports, [])
            self.assertFalse((site_dir / "reports" / "2026-12-05.html").exists())
            latest_html = (site_dir / "latest.html").read_text(encoding="utf-8")
            self.assertIn("url=index.html", latest_html)

    def test_rejects_unsafe_url_and_mismatched_date_without_modifying_site(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            cfg = root / "sources.json"
            data_dir = root / "data" / "reports"
            site_dir = root / "site"
            data_dir.mkdir(parents=True)
            _write_config(cfg)

            bad = _sample_report("2026-12-05")
            bad["sections"][0]["items"][0]["url"] = "javascript:alert(1)"
            (data_dir / "2026-12-05.json").write_text(json.dumps(bad), encoding="utf-8")

            with self.assertRaises(ValueError):
                build_site.build_site(config_path=cfg, data_dir=data_dir, site_dir=site_dir)
            self.assertFalse((site_dir / "index.html").exists())

            mismatch = _sample_report("2026-12-04")
            (data_dir / "2026-12-05.json").write_text(json.dumps(mismatch), encoding="utf-8")
            with self.assertRaises(ValueError):
                build_site.build_site(config_path=cfg, data_dir=data_dir, site_dir=site_dir)

    def test_supports_multiple_slugged_reports_on_same_date(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            cfg = root / "sources.json"
            data_dir = root / "data" / "reports"
            site_dir = root / "site"
            data_dir.mkdir(parents=True)
            _write_config(cfg)

            first = _sample_report("2026-12-08", "Morning daily briefing.")
            first["title"] = "Daily Briefing — 2026-12-08"
            first["generated_at"] = "2026-12-08 09:00 MST"

            second = _sample_report("2026-12-08", "Evening Cursor plugins report.")
            second["title"] = "Cursor Plugins Skills"
            second["generated_at"] = "2026-12-08 23:10 MST"
            second["tags"] = ["cursor", "plugins"]

            (data_dir / "2026-12-08.json").write_text(json.dumps(first), encoding="utf-8")
            (data_dir / "2026-12-08-cursor-plugins.json").write_text(json.dumps(second), encoding="utf-8")

            reports = build_site.build_site(config_path=cfg, data_dir=data_dir, site_dir=site_dir)
            self.assertEqual([r.filename for r in reports], ["2026-12-08-cursor-plugins.html", "2026-12-08.html"])
            self.assertEqual([r.kind for r in reports], ["one-off", "daily"])
            self.assertTrue((site_dir / "reports" / "2026-12-08.html").exists())
            self.assertTrue((site_dir / "reports" / "2026-12-08-cursor-plugins.html").exists())

            # latest.html stays pointed at the newest daily report rather than getting hijacked by a one-off
            latest_html = (site_dir / "latest.html").read_text(encoding="utf-8")
            self.assertIn("url=reports/2026-12-08.html", latest_html)

            # Separate category pages cleanly isolate daily vs one-off reports
            daily_html = (site_dir / "daily.html").read_text(encoding="utf-8")
            self.assertIn("Daily Briefing — 2026-12-08", daily_html)
            self.assertNotIn("Cursor Plugins Skills", daily_html)

            one_offs_html = (site_dir / "one-offs.html").read_text(encoding="utf-8")
            self.assertIn("Cursor Plugins Skills", one_offs_html)
            self.assertIn("One-Off Report", one_offs_html)
            self.assertIn("cursor", one_offs_html)
            self.assertNotIn("Daily Briefing — 2026-12-08", one_offs_html)

            index_html = (site_dir / "index.html").read_text(encoding="utf-8")
            self.assertIn("Latest Daily Report", index_html)
            self.assertIn("Latest One-Off Report", index_html)
            self.assertIn("One-Off Reports &amp; Walkthroughs", index_html)

    def test_renders_ide_code_blocks_annotations_and_escapes_html(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            cfg = root / "sources.json"
            data_dir = root / "data" / "reports"
            site_dir = root / "site"
            data_dir.mkdir(parents=True)
            _write_config(cfg)

            report = _sample_report("2026-12-08", "IDE code walkthrough.")
            report["executive_summary"] = [
                "Runs `agy -p <prompt>` via `llm.py` with **zero** daemons."
            ]
            report["sections"][0]["items"][0]["bullets"] = ["Key bullet with <tag> & `code`."]
            report["sections"][0]["items"][0]["code_blocks"] = [
                {
                    "file": "src/app.py",
                    "language": "python",
                    "start_line": 10,
                    "code": "def greet(name: str) -> str:\n    # safe <script> comment\n    return f'hi {name}'",
                    "annotations": [
                        {
                            "line": 10,
                            "end_line": 12,
                            "label": "Entry",
                            "kind": "tip",
                            "text": "Returns a formatted greeting via `greet()` & escapes <html/>.",
                        }
                    ],
                }
            ]
            (data_dir / "2026-12-08.json").write_text(json.dumps(report), encoding="utf-8")

            build_site.build_site(config_path=cfg, data_dir=data_dir, site_dir=site_dir)
            rendered = (site_dir / "reports" / "2026-12-08.html").read_text(encoding="utf-8")
            self.assertIn('class="has-code-walkthrough"', rendered)
            self.assertIn("Code Explorer", rendered)
            self.assertIn("Runs <code>agy -p &lt;prompt&gt;</code> via <code>llm.py</code> with <strong>zero</strong> daemons.", rendered)
            self.assertIn("src/app.py", rendered)
            self.assertIn("L10&ndash;L12", rendered)
            self.assertIn("tok-keyword", rendered)
            self.assertIn("safe &lt;script&gt; comment", rendered)
            self.assertNotIn("<script>", rendered)
            self.assertIn("ann-card-tip", rendered)
            self.assertIn("via <code>greet()</code> &amp; escapes &lt;html/&gt;.", rendered)
            self.assertIn("Key bullet with &lt;tag&gt; &amp; <code>code</code>.", rendered)

    def test_rejects_invalid_code_block_annotation(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            cfg = root / "sources.json"
            data_dir = root / "data" / "reports"
            site_dir = root / "site"
            data_dir.mkdir(parents=True)
            _write_config(cfg)

            bad = _sample_report("2026-12-08")
            bad["sections"][0]["items"][0]["code_blocks"] = [
                {
                    "file": "src/app.py",
                    "start_line": 5,
                    "code": "x = 1",
                    "annotations": [{"line": 5, "end_line": 4, "text": "invalid range"}],
                }
            ]
            (data_dir / "2026-12-08.json").write_text(json.dumps(bad), encoding="utf-8")
            with self.assertRaises(ValueError):
                build_site.build_site(config_path=cfg, data_dir=data_dir, site_dir=site_dir)

    def test_code_walkthrough_badge_and_invalid_kind_rejection(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            cfg = root / "sources.json"
            data_dir = root / "data" / "reports"
            site_dir = root / "site"
            data_dir.mkdir(parents=True)
            _write_config(cfg)

            wt = _sample_report("2026-12-09", "Walkthrough summary.")
            wt["kind"] = "one-off"
            wt["sections"][0]["items"][0]["code_blocks"] = [
                {"file": "src/main.py", "language": "python", "start_line": 1, "code": "print('ok')"}
            ]
            (data_dir / "2026-12-09-walkthrough.json").write_text(json.dumps(wt), encoding="utf-8")

            build_site.build_site(config_path=cfg, data_dir=data_dir, site_dir=site_dir)
            one_offs_html = (site_dir / "one-offs.html").read_text(encoding="utf-8")
            self.assertIn("Code Walkthrough", one_offs_html)

            bad = _sample_report("2026-12-09")
            bad["kind"] = "unknown-category"
            (data_dir / "2026-12-09-walkthrough.json").write_text(json.dumps(bad), encoding="utf-8")
            with self.assertRaises(ValueError):
                build_site.build_site(config_path=cfg, data_dir=data_dir, site_dir=site_dir)

    def test_renders_mermaid_and_ascii_diagrams_with_comments_not_as_code(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            cfg = root / "sources.json"
            data_dir = root / "data" / "reports"
            site_dir = root / "site"
            data_dir.mkdir(parents=True)
            _write_config(cfg)

            report = _sample_report("2026-12-12", "Architecture diagrams & TS code.")
            report["kind"] = "one-off"
            report["sections"][0]["items"][0]["diagrams"] = [
                {
                    "title": "Layered Flow",
                    "kind": "mermaid",
                    "source": 'flowchart TD\n  A["UI <safe>"] --> B["Server"]',
                    "comments": [
                        {
                            "label": "Layer 1",
                            "kind": "important",
                            "text": "Talks to `src/server/` over HTTP.",
                        }
                    ],
                }
            ]
            report["sections"][0]["items"][0]["code_blocks"] = [
                {
                    "file": "architecture/legacy-box.diagram",
                    "language": "diagram",
                    "start_line": 1,
                    "code": "+----+    +----+\n| UI | -> | DB |\n+----+    +----+",
                    "annotations": [
                        {
                            "line": 2,
                            "label": "Flow",
                            "kind": "tip",
                            "text": "Legacy ASCII diagram stays intact.",
                        }
                    ],
                },
                {
                    "file": "src/provider.ts",
                    "language": "typescript",
                    "start_line": 1,
                    "code": "export function hello(): string { return 'ok'; }",
                },
            ]
            (data_dir / "2026-12-12-arch.json").write_text(json.dumps(report), encoding="utf-8")

            build_site.build_site(config_path=cfg, data_dir=data_dir, site_dir=site_dir)
            rendered = (site_dir / "reports" / "2026-12-12-arch.html").read_text(encoding="utf-8")
            self.assertEqual(rendered.count('<figure class="diagram-window"'), 2)
            self.assertEqual(rendered.count('<div class="ide-window"'), 1)
            self.assertIn('<pre class="mermaid">flowchart TD', rendered)
            self.assertIn("UI &lt;safe&gt;", rendered)
            self.assertIn('<pre class="diagram-ascii">+----+', rendered)
            self.assertIn("diagram-comment-card dc-important", rendered)
            self.assertIn("Talks to <code>src/server/</code> over HTTP.", rendered)
            self.assertIn("Legacy ASCII diagram stays intact.", rendered)
            self.assertIn("mermaid.esm.min.mjs", rendered)
            self.assertIn('<span class="tok-keyword">export</span>', rendered)

            # Standard reports without Mermaid do not include the Mermaid script
            plain = _sample_report("2026-12-11")
            (data_dir / "2026-12-11.json").write_text(json.dumps(plain), encoding="utf-8")
            build_site.build_site(config_path=cfg, data_dir=data_dir, site_dir=site_dir)
            plain_html = (site_dir / "reports" / "2026-12-11.html").read_text(encoding="utf-8")
            self.assertNotIn("mermaid.esm.min.mjs", plain_html)


if __name__ == "__main__":
    unittest.main()
