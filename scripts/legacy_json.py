"""Isolated parser for legacy structured JSON reports (data/reports/*.json).

Quarantined from the canonical Markdown report store so backwards-compatibility
parsing stays cleanly separated and easy to retire in the future.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING, Any

from common import is_http_url, now_in_tz, validate_iso_date

if TYPE_CHECKING:
    from reports_store import StoredReport

_ANNOTATION_KINDS: frozenset[str] = frozenset({"info", "tip", "important", "warn"})
_DIAGRAM_LANGUAGES: frozenset[str] = frozenset({"mermaid", "diagram"})
_MERMAID_START_RE = re.compile(
    r"^\s*(?:%%[^\n]*\n\s*)*(?:flowchart|graph|sequenceDiagram|stateDiagram(?:-v2)?|classDiagram|erDiagram|gantt|pie|gitGraph|mindmap|timeline|xychart-beta)\b"
)


def _infer_diagram_kind(source: str, raw_kind: str = "") -> str:
    cleaned = raw_kind.strip().lower()
    if cleaned == "mermaid":
        return "mermaid"
    if cleaned in ("ascii", "diagram", "text"):
        return "mermaid" if _MERMAID_START_RE.match(source) else "ascii"
    if cleaned:
        raise ValueError(f"Unsupported diagram kind (expected 'mermaid' or 'ascii'): {raw_kind!r}")
    return "mermaid" if _MERMAID_START_RE.match(source) else "ascii"


def _parse_annotation_kind(raw: Any, ctx: str) -> str:
    kind = str(raw or "info").strip().lower()
    if kind not in _ANNOTATION_KINDS:
        raise ValueError(f"{ctx}: 'kind' must be one of {sorted(_ANNOTATION_KINDS)}, got {kind!r}")
    return kind


def _parse_code_blocks(raw_item: dict[str, Any], ctx: str, req_str: Any) -> list[dict[str, Any]]:
    raw_blocks = raw_item.get("code_blocks") or []
    if not isinstance(raw_blocks, list):
        raise ValueError(f"{ctx}: 'code_blocks' must be a list")

    blocks: list[dict[str, Any]] = []
    for b_idx, raw_block in enumerate(raw_blocks):
        b_ctx = f"{ctx}.code_blocks[{b_idx}]"
        if not isinstance(raw_block, dict):
            raise ValueError(f"{b_ctx}: must be an object")
        file_path = req_str(raw_block, "file", b_ctx)
        raw_code = raw_block.get("code")
        if not isinstance(raw_code, str) or not raw_code.strip():
            raise ValueError(f"{b_ctx}: 'code' must be a non-empty string")
        start_line = raw_block.get("start_line", 1)
        if isinstance(start_line, bool) or not isinstance(start_line, int) or start_line < 1:
            raise ValueError(f"{b_ctx}: 'start_line' must be a positive integer")

        raw_anns = raw_block.get("annotations") or []
        if not isinstance(raw_anns, list):
            raise ValueError(f"{b_ctx}: 'annotations' must be a list")

        annotations: list[dict[str, Any]] = []
        for a_idx, raw_ann in enumerate(raw_anns):
            a_ctx = f"{b_ctx}.annotations[{a_idx}]"
            if not isinstance(raw_ann, dict):
                raise ValueError(f"{a_ctx}: must be an object")
            line = raw_ann.get("line")
            if isinstance(line, bool) or not isinstance(line, int) or line < 1:
                raise ValueError(f"{a_ctx}: 'line' must be a positive integer")
            end_line = raw_ann.get("end_line")
            if end_line is not None and (isinstance(end_line, bool) or not isinstance(end_line, int) or end_line < line):
                raise ValueError(f"{a_ctx}: 'end_line' must be an integer >= 'line'")
            annotations.append(
                {
                    "line": line,
                    "end_line": end_line,
                    "label": str(raw_ann.get("label") or "").strip(),
                    "kind": _parse_annotation_kind(raw_ann.get("kind"), a_ctx),
                    "text": req_str(raw_ann, "text", a_ctx),
                }
            )

        blocks.append(
            {
                "file": file_path,
                "code": raw_code.rstrip("\n"),
                "language": str(raw_block.get("language") or "").strip().lower(),
                "start_line": start_line,
                "annotations": annotations,
            }
        )
    return blocks


def _parse_diagrams(raw_item: dict[str, Any], ctx: str, req_str: Any) -> list[dict[str, Any]]:
    raw_diagrams = raw_item.get("diagrams") or []
    if not isinstance(raw_diagrams, list):
        raise ValueError(f"{ctx}: 'diagrams' must be a list")

    diagrams: list[dict[str, Any]] = []
    for d_idx, raw_diag in enumerate(raw_diagrams):
        d_ctx = f"{ctx}.diagrams[{d_idx}]"
        if not isinstance(raw_diag, dict):
            raise ValueError(f"{d_ctx}: must be an object")
        title = req_str(raw_diag, "title", d_ctx)
        raw_source = raw_diag.get("source")
        if not isinstance(raw_source, str) or not raw_source.strip():
            raise ValueError(f"{d_ctx}: 'source' must be a non-empty string")
        source = raw_source.strip("\n")

        raw_comments = raw_diag.get("comments", raw_diag.get("annotations")) or []
        if not isinstance(raw_comments, list):
            raise ValueError(f"{d_ctx}: 'comments' must be a list")

        comments: list[dict[str, Any]] = []
        for c_idx, raw_c in enumerate(raw_comments):
            c_ctx = f"{d_ctx}.comments[{c_idx}]"
            if not isinstance(raw_c, dict):
                raise ValueError(f"{c_ctx}: must be an object")
            comments.append(
                {
                    "label": str(raw_c.get("label") or "").strip(),
                    "kind": _parse_annotation_kind(raw_c.get("kind"), c_ctx),
                    "text": req_str(raw_c, "text", c_ctx),
                }
            )
        diagrams.append(
            {
                "title": title,
                "source": source,
                "kind": _infer_diagram_kind(source, str(raw_diag.get("kind") or "")),
                "comments": comments,
            }
        )
    return diagrams


def extract_daily_context(raw: Any, *, expected_date: str, slug: str) -> dict[str, Any] | None:
    """Extract deduplication context from a legacy JSON daily report (tolerant of partial drafts)."""
    if not isinstance(raw, dict):
        return None
    raw_kind = str(raw.get("kind") or "").strip().lower()
    effective_kind = raw_kind if raw_kind else ("one-off" if slug else "daily")
    if effective_kind != "daily":
        return None
    covered_items = [
        {"title": item.get("title", ""), "url": item.get("url")}
        for section in (raw.get("sections") or [])
        if isinstance(section, dict)
        for item in (section.get("items") or [])
        if isinstance(item, dict) and item.get("title")
    ]
    return {
        "date": str(raw.get("date") or expected_date),
        "title": str(raw.get("title") or ""),
        "covered_items": covered_items,
    }


def parse_json_report(
    raw: Any,
    *,
    expected_date: str,
    default_title_prefix: str,
    tz_name: str,
    slug: str = "",
) -> StoredReport:
    from reports_store import (
        StoredReport,
        opt_str_list,
        parse_kind,
        parse_markets,
        parse_tags,
        req_str,
    )

    stem = f"{expected_date}-{slug}" if slug else expected_date
    ctx = f"{stem}.json"
    if not isinstance(raw, dict):
        raise ValueError(f"{ctx}: root must be a JSON object")

    date = validate_iso_date(str(raw.get("date") or expected_date))
    if date != expected_date:
        raise ValueError(f"{ctx}: 'date' ({date}) does not match filename ({expected_date})")

    raw_sections = raw.get("sections")
    if not isinstance(raw_sections, list):
        raise ValueError(f"{ctx}: 'sections' must be a list")

    sections: list[dict[str, Any]] = []
    covered_items: list[dict[str, Any]] = []
    has_code_blocks = False
    has_diagrams = False

    for s_idx, raw_sec in enumerate(raw_sections):
        s_ctx = f"{ctx}: sections[{s_idx}]"
        if not isinstance(raw_sec, dict):
            raise ValueError(f"{s_ctx}: must be an object")
        sec_name = req_str(raw_sec, "name", s_ctx)
        raw_items = raw_sec.get("items")
        if not isinstance(raw_items, list):
            raise ValueError(f"{s_ctx}: 'items' must be a list")

        items: list[dict[str, Any]] = []
        for i_idx, raw_item in enumerate(raw_items):
            i_ctx = f"{s_ctx}.items[{i_idx}]"
            if not isinstance(raw_item, dict):
                raise ValueError(f"{i_ctx}: must be an object")

            source_type = raw_item.get("source_type")
            if source_type not in ("user", "agent"):
                raise ValueError(f"{i_ctx}: 'source_type' must be 'user' or 'agent'")

            raw_url = raw_item.get("url")
            url: str | None = None
            if raw_url is not None and str(raw_url).strip():
                candidate = str(raw_url).strip()
                if not is_http_url(candidate):
                    raise ValueError(f"{i_ctx}: 'url' must be an http(s) URL, got {candidate!r}")
                url = candidate

            item_title = req_str(raw_item, "title", i_ctx)
            diagrams = _parse_diagrams(raw_item, i_ctx, req_str)
            normalized_code: list[dict[str, Any]] = []
            for cb in _parse_code_blocks(raw_item, i_ctx, req_str):
                if cb["language"] in _DIAGRAM_LANGUAGES:
                    clean_title = (
                        Path(cb["file"]).stem.replace("-", " ").replace("_", " ").strip().title()
                        or cb["file"]
                    )
                    diagrams.append(
                        {
                            "title": clean_title,
                            "source": cb["code"],
                            "kind": _infer_diagram_kind(cb["code"], cb["language"]),
                            "comments": [
                                {"label": ann["label"], "kind": ann["kind"], "text": ann["text"]}
                                for ann in cb["annotations"]
                            ],
                        }
                    )
                else:
                    normalized_code.append(cb)

            has_diagrams = has_diagrams or bool(diagrams)
            has_code_blocks = has_code_blocks or bool(normalized_code)
            covered_items.append({"title": item_title, "url": url})
            items.append(
                {
                    "title": item_title,
                    "summary": req_str(raw_item, "summary", i_ctx),
                    "source_type": source_type,
                    "source_name": req_str(raw_item, "source_name", i_ctx),
                    "url": url,
                    "published": str(raw_item.get("published") or "").strip(),
                    "bullets": opt_str_list(raw_item, "bullets", i_ctx),
                    "diagrams": diagrams,
                    "code_blocks": normalized_code,
                }
            )
        sections.append({"name": sec_name, "items": items})

    return StoredReport(
        stem=stem,
        date=date,
        slug=slug,
        kind=parse_kind(raw.get("kind"), slug, ctx),
        format="json",
        title=str(raw.get("title") or f"{default_title_prefix} — {date}").strip(),
        generated_at=str(
            raw.get("generated_at") or now_in_tz(tz_name).strftime("%Y-%m-%d %H:%M %Z")
        ).strip(),
        summary=req_str(raw, "summary", ctx),
        tags=parse_tags(raw, ctx),
        has_code_blocks=has_code_blocks,
        has_diagrams=has_diagrams,
        has_charts=False,
        executive_summary=opt_str_list(raw, "executive_summary", ctx),
        markets=parse_markets(raw, ctx),
        notes=opt_str_list(raw, "notes", ctx),
        sections=sections,
        covered_items=covered_items,
    )
