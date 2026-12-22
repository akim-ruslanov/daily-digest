#!/usr/bin/env python3
"""Stage 2: Synthesize a daily Markdown briefing from a pre-fetched snapshot JSON.

Decoupled from source fetching and web rendering. Swap backends via `--backend`
(`agy_cli`, `gemini_api`, `openai_compat`) or `DAILY_REPORT_BACKEND`.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

from common import ROOT, atomic_write_text
from llm_backends import GenerationResult, create_backend, extract_markdown

TEMPLATE_PATH = ROOT / "templates" / "report.example.md"

SYSTEM_PROMPT = """\
You are the editor of a concise, high-signal daily morning briefing designed to be read in 3–4 minutes.

Output Contract:
1. Return ONLY a valid GitHub-Flavored Markdown document starting immediately with YAML frontmatter (`---` ... `---`). Do not wrap the output in outer code fences or add commentary before/after.
2. Required YAML frontmatter fields:
   - `date`: exact `"YYYY-MM-DD"` matching `today` in the snapshot.
   - `kind`: `daily`
   - `title`: `"<report.title> — YYYY-MM-DD"`
   - `generated_at`: human-readable local timestamp from `fetched_at` (e.g. `"2026-12-21 07:32 MST"`).
   - `market_status`: optional short market-session label when stocks are present (e.g. `"Prior Close"`, `"Midday"`, `"Weekend · Prior Close"`).
   - `summary`: crisp 1-sentence standfirst summarizing the top morning signal.
   - `tags`: 2–5 short lowercase topic tags.
   - `executive_summary`: 3–5 punchy bullets, each leading with a bold topic phrase (e.g. `"**Markets:** ..."`).
   - `markets`: list of tracked stocks/indices from `stocks` (`symbol`, `name`, `price`, `currency`, `change_pct`, `five_day_change_pct`, `note`, `url`). Omit if no stocks are configured.
   - `notes`: list of brief, honest editorial/coverage notes (mention any failed fetches, fallbacks used, and how many user vs. discovered items were included).
3. Body structure:
   - If anything requires immediate action today (e.g. critical security advisory/CVE, earnings/ex-div date), place ONE concise `> [!WARNING]` or `> [!IMPORTANT]` callout at the very top of the body.
   - If `markets` has 2+ instruments with numeric `five_day_change_pct`, include ONE clean `vega-lite` bar chart comparing 5-day % performance under `## Market Context` (ensure valid JSON). Do not add redundant charts.
   - Group stories under `## <Topic Name>` headings ordered to match `topics` in the snapshot.
   - Cap each section at `report.max_items_per_section` high-signal items. For each item use:
     ### [Item Title](https://source-url) — `User Source`
     *Source Name · YYYY-MM-DD*
     2–3 tight sentences explaining what happened and why it matters to that topic's `focus`.
   - Use `` `User Source` `` for items from configured `stocks`, `feeds`, `urls`, or `local_paths`, and `` `Agent Discovered` `` for self-discovered items. Every external item MUST have a clickable `http(s)` URL.
   - Check `recent_covered_items` and `prior_report.covered_items` for deduplication: do not repeat previously covered stories unless there is a meaningful new development.
   - Never fabricate prices, URLs, or quotes. If a source failed and cannot be verified, state it clearly in `notes`.
"""


def build_user_prompt(
    snapshot: dict[str, Any],
    *,
    template_text: str = "",
    previous_draft: str = "",
    repair_error: str = "",
) -> str:
    compact_snapshot = json.dumps(snapshot, indent=2, ensure_ascii=False)
    parts = [
        f"Generate the daily briefing for {snapshot.get('today', '')} from this pre-fetched snapshot.",
    ]
    if template_text:
        parts.append("Reference Markdown structure:\n```markdown\n" + template_text.strip() + "\n```")
    parts.append("Snapshot JSON:\n```json\n" + compact_snapshot + "\n```")

    if previous_draft and repair_error:
        parts.append(
            "Your previous draft failed validation with this exact error:\n"
            f"{repair_error}\n\n"
            "Fix the error and return the complete, corrected Markdown document only.\n"
            "Previous draft:\n```markdown\n" + previous_draft.strip() + "\n```"
        )
    return "\n\n".join(parts)


def stamp_generated_by(markdown: str, generated_by: str) -> str:
    """Insert `generated_by` into YAML frontmatter if not already present."""
    if not generated_by or not markdown.startswith("---\n"):
        return markdown
    end_idx = markdown.find("\n---\n", 4)
    if end_idx == -1:
        return markdown
    fm = markdown[4:end_idx]
    if any(line.lstrip().startswith("generated_by:") for line in fm.splitlines()):
        return markdown
    escaped = json.dumps(generated_by)
    return f"---\n{fm}\ngenerated_by: {escaped}{markdown[end_idx:]}"


def generate_brief(
    snapshot: dict[str, Any],
    *,
    backend_name: str,
    model: str = "",
    base_url: str = "",
    api_key_env: str = "",
    allow_web_search: bool = True,
    timeout: int = 300,
    template_path: Path | None = TEMPLATE_PATH,
    previous_draft: str = "",
    repair_error: str = "",
) -> tuple[str, GenerationResult]:
    template_text = ""
    if template_path and template_path.is_file():
        template_text = template_path.read_text(encoding="utf-8")

    backend = create_backend(
        backend_name,
        model=model,
        base_url=base_url,
        api_key_env=api_key_env,
    )
    user_prompt = build_user_prompt(
        snapshot,
        template_text=template_text,
        previous_draft=previous_draft,
        repair_error=repair_error,
    )
    result = backend.generate(
        SYSTEM_PROMPT,
        user_prompt,
        allow_web_search=allow_web_search,
        timeout=timeout,
    )
    markdown = extract_markdown(result.text)
    label = f"{result.backend} ({result.model})" if result.model and result.model != "default" else result.backend
    markdown = stamp_generated_by(markdown, label)
    return markdown, result


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Synthesize a daily Markdown briefing from a snapshot JSON file."
    )
    parser.add_argument("--snapshot", type=Path, required=True, help="Input snapshot JSON from fetch_sources.py")
    parser.add_argument("--out", type=Path, default=None, help="Output Markdown path (prints to stdout if omitted)")
    parser.add_argument(
        "--backend",
        default=os.environ.get("DAILY_REPORT_BACKEND", "agy_cli"),
        help="Synthesis backend: agy_cli, gemini_api, or openai_compat (default: DAILY_REPORT_BACKEND or agy_cli)",
    )
    parser.add_argument("--model", default=os.environ.get("DAILY_REPORT_MODEL", ""), help="Override backend model")
    parser.add_argument("--base-url", default=os.environ.get("DAILY_REPORT_BASE_URL", ""), help="Override REST base URL")
    parser.add_argument(
        "--api-key-env",
        default=os.environ.get("DAILY_REPORT_API_KEY_ENV", ""),
        help="Env var holding API key (e.g. GEMINI_API_KEY, OPENAI_API_KEY, OPENROUTER_API_KEY)",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=int(os.environ.get("DAILY_REPORT_TIMEOUT", "600")),
        help="Generation timeout in seconds",
    )
    parser.add_argument(
        "--no-web-search",
        action="store_true",
        help="Disable backend web search/grounding (synthesize strictly from snapshot)",
    )
    parser.add_argument("--previous-draft", type=Path, default=None, help="Previous invalid draft for 1-shot repair")
    parser.add_argument("--repair-error", default="", help="Validation error message for 1-shot repair")
    args = parser.parse_args()

    try:
        snapshot = json.loads(args.snapshot.read_text(encoding="utf-8"))
        if not isinstance(snapshot, dict):
            raise ValueError("Snapshot JSON must be an object")
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"Snapshot error: {exc}", file=sys.stderr)
        return 1

    prev_draft = ""
    if args.previous_draft and args.previous_draft.is_file():
        prev_draft = args.previous_draft.read_text(encoding="utf-8")

    discovery_enabled = bool((snapshot.get("agent_discovery") or {}).get("enabled", True))
    has_fetch_errors = any(
        entry.get("error")
        for key in ("stocks", "feeds", "urls")
        for entry in (snapshot.get(key) or [])
        if isinstance(entry, dict)
    )
    allow_search = (not args.no_web_search) and (discovery_enabled or has_fetch_errors or bool(snapshot.get("stocks")))

    try:
        markdown, result = generate_brief(
            snapshot,
            backend_name=args.backend,
            model=args.model,
            base_url=args.base_url,
            api_key_env=args.api_key_env,
            allow_web_search=allow_search,
            timeout=args.timeout,
            previous_draft=prev_draft,
            repair_error=args.repair_error,
        )
    except Exception as exc:
        print(f"Generation failed ({args.backend}): {exc}", file=sys.stderr)
        return 1

    if args.out is not None:
        atomic_write_text(args.out, markdown)
        print(f"Draft written to {args.out} via {result.backend} ({result.model})", file=sys.stderr)
    else:
        print(markdown, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
