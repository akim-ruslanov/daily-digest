from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import build_site  # noqa: E402
import reports_store  # noqa: E402


def _write_config(path: Path, title: str = "Daily Briefing", tz: str = "America/Denver") -> None:
    path.write_text(
        json.dumps({"report": {"title": title, "timezone": tz}}),
        encoding="utf-8",
    )


SAMPLE_MD_REPORT = """---
date: 2026-12-19
kind: one-off
title: "Rendering Options Deep Dive"
generated_at: "2026-12-19 08:00 MST"
summary: "Unified Markdown report with Vega-Lite charts, Mermaid diagrams, and Shiki code."
tags: ["Architecture", "charts", "architecture"]
executive_summary:
  - "Single Markdown format powers all briefings and walkthroughs."
  - "Vega-Lite handles every chart type declaratively."
markets:
  - symbol: GOOGL
    name: Alphabet
    price: 192.45
    currency: USD
    change_pct: 1.35
    five_day_change_pct: 2.8
    note: "AI cloud momentum"
    url: "https://finance.yahoo.com/quote/GOOGL/"
notes:
  - "All feeds healthy."
---

## Architecture Flow

```mermaid
flowchart LR
  A[Markdown] --> B[React SPA]
```

## Codebase Breakdown

```vega-lite
{"mark": "bar", "data": {"values": [{"x": "A", "y": 10}]}}
```

```python title="scripts/serve.py" start=1 highlight=2
def hello():
    return "world"
```
"""


class TestReportStoreAndValidation(unittest.TestCase):
    def test_parses_markdown_frontmatter_and_detects_visual_capabilities(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            cfg = root / "sources.json"
            data_dir = root / "data" / "reports"
            data_dir.mkdir(parents=True)
            _write_config(cfg)

            (data_dir / "2026-12-19-rendering-options.md").write_text(SAMPLE_MD_REPORT, encoding="utf-8")

            reports = build_site.validate_reports(config_path=cfg, data_dir=data_dir)
            self.assertEqual(len(reports), 1)
            r = reports[0]
            self.assertEqual(r.stem, "2026-12-19-rendering-options")
            self.assertEqual(r.kind, "one-off")
            self.assertEqual(r.tags, ["architecture", "charts"])
            self.assertTrue(r.has_code_blocks)
            self.assertTrue(r.has_diagrams)
            self.assertTrue(r.has_charts)
            self.assertEqual(len(r.markets), 1)
            self.assertEqual(r.markets[0]["symbol"], "GOOGL")
            self.assertEqual(r.markets[0]["change_pct"], "+1.35%")
            self.assertEqual(r.executive_summary[0], "Single Markdown format powers all briefings and walkthroughs.")

    def test_sorts_markdown_reports_newest_first(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            cfg = root / "sources.json"
            data_dir = root / "data" / "reports"
            data_dir.mkdir(parents=True)
            _write_config(cfg)

            (data_dir / "2026-12-05.md").write_text(
                "---\ndate: 2026-12-05\nsummary: \"Earlier briefing.\"\n---\n\n## News\nOld.\n",
                encoding="utf-8",
            )
            (data_dir / "2026-12-06.md").write_text(
                "---\ndate: 2026-12-06\nsummary: \"Newer briefing.\"\n---\n\n## News\nNew.\n",
                encoding="utf-8",
            )

            reports = build_site.validate_reports(config_path=cfg, data_dir=data_dir)
            self.assertEqual([r.stem for r in reports], ["2026-12-06", "2026-12-05"])
            self.assertEqual(reports[0].summary, "Newer briefing.")

    def test_rejects_mismatched_date_or_invalid_market_url(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            cfg = root / "sources.json"
            data_dir = root / "data" / "reports"
            data_dir.mkdir(parents=True)
            _write_config(cfg)

            (data_dir / "2026-12-10.md").write_text(
                "---\ndate: 2026-12-11\nsummary: \"Wrong date\"\n---\nBody\n",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "does not match filename"):
                build_site.validate_reports(config_path=cfg, data_dir=data_dir)

            (data_dir / "2026-12-10.md").write_text(
                "---\ndate: 2026-12-10\nmarkets:\n  - symbol: GOOGL\n    price: 100\n    url: javascript:alert(1)\n---\nBody\n",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "http\\(s\\) URL"):
                build_site.validate_reports(config_path=cfg, data_dir=data_dir)

    def test_markdown_without_frontmatter_falls_back_to_h1_and_first_paragraph(self) -> None:
        parsed = reports_store.parse_markdown_report(
            "# Quick Architecture Note\n\nThis note explains the new pipeline.\n",
            expected_date="2026-12-19",
            default_title_prefix="Daily Briefing",
            tz_name="UTC",
            slug="quick-note",
        )
        self.assertEqual(parsed.title, "Quick Architecture Note")
        self.assertEqual(parsed.kind, "one-off")
        self.assertEqual(parsed.summary, "This note explains the new pipeline.")

    def test_single_pass_fence_scanner_ignores_fenced_links_and_blank_lines(self) -> None:
        md = (
            "````markdown\n"
            "# Fake Title Inside Fence\n\n"
            "[Fake Link](https://ignored.example.com/fake)\n"
            "```python\n"
            "x = 1\n"
            "```\n"
            "````\n\n"
            "Real opening paragraph.\n\n"
            "### [Real Story](https://real.example.com/story)\n"
        )
        parsed = reports_store.parse_markdown_report(
            md,
            expected_date="2026-12-19",
            default_title_prefix="Daily Briefing",
            tz_name="UTC",
        )
        self.assertEqual(parsed.title, "Daily Briefing — 2026-12-19")
        self.assertEqual(parsed.summary, "Real opening paragraph.")
        self.assertTrue(parsed.has_code_blocks)
        self.assertEqual(parsed.covered_items, [{"title": "Real Story", "url": "https://real.example.com/story"}])

    def test_validate_single_staged_file_and_reject_malformed_vega_lite(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            cfg = root / "sources.json"
            _write_config(cfg)

            good_tmp = root / ".2026-12-21.md.tmp"
            good_tmp.write_text(
                "---\ndate: 2026-12-21\nkind: daily\nmarket_status: \"Prior Close\"\n"
                "generated_by: \"gemini_api (gemini-2.5-pro)\"\nsummary: \"Good brief.\"\n---\n\n"
                "```vega-lite\n{\"mark\": \"bar\", \"data\": {\"values\": []}}\n```\n",
                encoding="utf-8",
            )
            validated = build_site.validate_single_report(good_tmp, config_path=cfg, expected_date="2026-12-21")
            self.assertEqual(validated.market_status, "Prior Close")
            self.assertEqual(validated.generated_by, "gemini_api (gemini-2.5-pro)")

            bad_tmp = root / ".2026-12-21.md.tmp"
            bad_tmp.write_text(
                "---\ndate: 2026-12-21\nkind: daily\nsummary: \"Bad chart.\"\n---\n\n"
                "```vega-lite\n{not valid json}\n```\n",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "invalid JSON in ```vega-lite```"):
                build_site.validate_single_report(bad_tmp, config_path=cfg, expected_date="2026-12-21")


if __name__ == "__main__":
    unittest.main()
