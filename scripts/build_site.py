#!/usr/bin/env python3
"""Validate Markdown (.md) and legacy JSON (.json) reports.

Reports are rendered live by the React/Vite SPA served by scripts/serve.py.
This script validates frontmatter, dates, URLs, Vega-Lite/markets JSON fences,
and schema invariants for agent workflows, staged drafts, and CI.

Zero external dependencies (Python 3 stdlib only).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from common import CONFIG_PATH, REPORT_DATA_DIR, load_config, parse_report_stem, validate_iso_date
from legacy_json import parse_json_report
from reports_store import StoredReport, load_all_reports, parse_markdown_report


def validate_reports(
    config_path: Path = CONFIG_PATH,
    data_dir: Path = REPORT_DATA_DIR,
) -> list[StoredReport]:
    cfg = load_config(config_path)
    return load_all_reports(data_dir, cfg, strict=True)


def validate_single_report(
    report_path: Path,
    *,
    config_path: Path = CONFIG_PATH,
    expected_date: str | None = None,
    slug: str = "",
) -> StoredReport:
    """Validate a single report file (including staged `.tmp` files before atomic publish)."""
    cfg = load_config(config_path)
    if not report_path.is_file():
        raise FileNotFoundError(f"Report file not found: {report_path}")

    if expected_date is not None:
        resolved_date = validate_iso_date(expected_date)
        resolved_slug = slug
    else:
        resolved_date, resolved_slug = parse_report_stem(report_path.stem)

    text = report_path.read_text(encoding="utf-8")
    if report_path.suffix.lower() == ".json":
        try:
            raw = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{report_path.name}: invalid JSON: {exc}") from exc
        return parse_json_report(
            raw,
            expected_date=resolved_date,
            default_title_prefix=cfg.report.title,
            tz_name=cfg.report.timezone,
            slug=resolved_slug,
        )

    return parse_markdown_report(
        text,
        expected_date=resolved_date,
        default_title_prefix=cfg.report.title,
        tz_name=cfg.report.timezone,
        slug=resolved_slug,
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Validate Markdown (.md) and legacy JSON (.json) reports."
    )
    parser.add_argument("--config", type=Path, default=CONFIG_PATH)
    parser.add_argument("--data-dir", type=Path, default=REPORT_DATA_DIR)
    parser.add_argument(
        "--file",
        type=Path,
        default=None,
        help="Validate a single report file (e.g. a staged .tmp draft) instead of the whole directory",
    )
    parser.add_argument(
        "--expected-date",
        default=None,
        help="Expected YYYY-MM-DD date when validating a staged filename with --file",
    )
    args = parser.parse_args()

    try:
        if args.file is not None:
            report = validate_single_report(
                args.file,
                config_path=args.config,
                expected_date=args.expected_date,
            )
            print(f"Validated {args.file} ({report.format}, {report.kind}, {report.date})")
            return 0

        reports = validate_reports(config_path=args.config, data_dir=args.data_dir)
    except (FileNotFoundError, ValueError) as exc:
        print(f"Validation failed: {exc}", file=sys.stderr)
        return 1

    md_count = sum(1 for r in reports if r.format == "markdown")
    json_count = sum(1 for r in reports if r.format == "json")
    print(f"Validated {len(reports)} report(s) ({md_count} markdown, {json_count} json) in {args.data_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
