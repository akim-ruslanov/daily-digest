#!/usr/bin/env python3
"""Validate all Markdown (.md) and legacy JSON (.json) reports in data/reports/.

Reports are rendered live by the React/Vite SPA served by scripts/serve.py.
This script validates frontmatter, dates, URLs, and schema invariants for agent
workflows and CI.

Zero external dependencies (Python 3 stdlib only).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from common import CONFIG_PATH, REPORT_DATA_DIR, load_config
from reports_store import StoredReport, load_all_reports


def validate_reports(
    config_path: Path = CONFIG_PATH,
    data_dir: Path = REPORT_DATA_DIR,
) -> list[StoredReport]:
    cfg = load_config(config_path)
    return load_all_reports(data_dir, cfg, strict=True)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Validate Markdown (.md) and legacy JSON (.json) reports in data/reports/."
    )
    parser.add_argument("--config", type=Path, default=CONFIG_PATH)
    parser.add_argument("--data-dir", type=Path, default=REPORT_DATA_DIR)
    args = parser.parse_args()

    try:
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
