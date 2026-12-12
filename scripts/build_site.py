#!/usr/bin/env python3
"""Validate structured JSON reports in data/reports/ and render the static HTML site.

Generates:
  - site/reports/YYYY-MM-DD.html
  - site/index.html
  - site/latest.html

Zero external dependencies (Python 3 stdlib only).
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from common import (
    CONFIG_PATH,
    REPORT_DATA_DIR,
    SITE_DIR,
    AppConfig,
    atomic_write_text,
    is_http_url,
    load_config,
    now_in_tz,
    parse_report_stem,
    validate_iso_date,
)

SourceType = Literal["user", "agent"]
ReportKind = Literal["daily", "one-off"]
AnnotationKind = Literal["info", "tip", "important", "warn"]
DiagramKind = Literal["mermaid", "ascii"]
_BADGE_MAP: dict[SourceType, tuple[str, str]] = {
    "user": ("badge-user", "User Source"),
    "agent": ("badge-agent", "Agent Discovered"),
}
_REPORT_KIND_ALIASES: dict[str, ReportKind] = {
    "daily": "daily",
    "one-off": "one-off",
    "one_off": "one-off",
    "oneoff": "one-off",
    "deep-dive": "one-off",
    "walkthrough": "one-off",
}
_ANNOTATION_KINDS: frozenset[str] = frozenset({"info", "tip", "important", "warn"})
_DIAGRAM_LANGUAGES: frozenset[str] = frozenset({"mermaid", "diagram"})
_MERMAID_START_RE = re.compile(
    r"^\s*(?:%%[^\n]*\n\s*)*(?:flowchart|graph|sequenceDiagram|stateDiagram(?:-v2)?|classDiagram|erDiagram|gantt|pie|gitGraph|mindmap|timeline|xychart-beta)\b"
)

_PY_TOKEN_RE = re.compile(
    r"(?P<comment>#[^\n]*)"
    r"|(?P<string>(?:[fFrRbBuU]{0,2})(?:\"\"\"[^\n]*?\"\"\"|'''[^\n]*?'''|\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'))"
    r"|(?P<decorator>@[A-Za-z_][A-Za-z0-9_.]*)"
    r"|(?P<keyword>\b(?:and|as|assert|async|await|break|class|continue|def|del|elif|else|except|False|finally|for|from|global|if|import|in|is|lambda|None|nonlocal|not|or|pass|raise|return|True|try|while|with|yield)\b)"
    r"|(?P<number>\b\d+(?:\.\d+)?\b)"
)
_TS_TOKEN_RE = re.compile(
    r"(?P<comment>//[^\n]*|/\*.*?\*/)"
    r"|(?P<string>\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`)"
    r"|(?P<decorator>@[A-Za-z_][A-Za-z0-9_.]*)"
    r"|(?P<keyword>\b(?:as|async|await|break|case|catch|class|const|continue|default|delete|else|enum|export|extends|false|finally|for|from|function|if|implements|import|in|instanceof|interface|let|new|null|of|private|protected|public|readonly|return|static|super|switch|this|throw|true|try|type|typeof|undefined|var|void|while|yield)\b)"
    r"|(?P<number>\b\d+(?:\.\d+)?\b)"
)
_SHELL_TOKEN_RE = re.compile(
    r"(?P<comment>#[^\n]*)"
    r"|(?P<string>\"(?:\\.|[^\"\\])*\"|'[^']*')"
    r"|(?P<keyword>\b(?:FROM|ENV|WORKDIR|RUN|COPY|CMD|ENTRYPOINT|EXPOSE|VOLUME|USER|HEALTHCHECK|if|then|elif|else|fi|for|in|do|done|export)\b)"
    r"|(?P<number>\b\d+(?:\.\d+)?\b)"
)
_YAML_TOKEN_RE = re.compile(
    r"(?P<comment>#[^\n]*)"
    r"|(?P<string>\"(?:\\.|[^\"\\])*\"|'[^']*')"
    r"|(?P<decorator>^\[[^\]]+\])"
    r"|(?P<keyword>^[ \t-]*[A-Za-z0-9_.-]+(?=\s*[:=]))"
    r"|(?P<number>\b\d+(?:\.\d+)?\b)"
)


@dataclass(frozen=True)
class DiagramComment:
    text: str
    label: str = ""
    kind: AnnotationKind = "info"


@dataclass(frozen=True)
class DiagramBlock:
    title: str
    source: str
    kind: DiagramKind = "mermaid"
    comments: list[DiagramComment] = field(default_factory=list)


@dataclass(frozen=True)
class CodeAnnotation:
    line: int
    text: str
    end_line: int | None = None
    label: str = ""
    kind: AnnotationKind = "info"

    @property
    def effective_end(self) -> int:
        return self.end_line if self.end_line is not None else self.line


@dataclass(frozen=True)
class CodeBlock:
    file: str
    code: str
    language: str = ""
    start_line: int = 1
    annotations: list[CodeAnnotation] = field(default_factory=list)


@dataclass(frozen=True)
class ReportItem:
    title: str
    summary: str
    source_type: SourceType
    source_name: str
    url: str | None = None
    published: str = ""
    bullets: list[str] = field(default_factory=list)
    diagrams: list[DiagramBlock] = field(default_factory=list)
    code_blocks: list[CodeBlock] = field(default_factory=list)


@dataclass(frozen=True)
class ReportSection:
    name: str
    items: list[ReportItem]


@dataclass(frozen=True)
class MarketMovement:
    symbol: str
    name: str
    price: str
    currency: str = ""
    change_pct: str = ""
    five_day_change_pct: str = ""
    note: str = ""
    url: str | None = None


@dataclass(frozen=True)
class Report:
    date: str
    title: str
    generated_at: str
    summary: str
    executive_summary: list[str]
    sections: list[ReportSection]
    markets: list[MarketMovement] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    slug: str = ""
    kind: ReportKind = "daily"
    tags: list[str] = field(default_factory=list)

    @property
    def stem(self) -> str:
        return f"{self.date}-{self.slug}" if self.slug else self.date

    @property
    def filename(self) -> str:
        return f"{self.stem}.html"

    @property
    def href(self) -> str:
        return f"reports/{self.filename}"

    @property
    def has_code_blocks(self) -> bool:
        return any(
            item.code_blocks or item.diagrams
            for section in self.sections
            for item in section.items
        )

    @property
    def category_label(self) -> str:
        if self.kind == "daily":
            return "Daily Report"
        return "Code Walkthrough" if self.has_code_blocks else "One-Off Report"

    @property
    def category_badge_class(self) -> str:
        if self.kind == "daily":
            return "badge-daily"
        return "badge-walkthrough" if self.has_code_blocks else "badge-one-off"


def _req_str(obj: dict[str, Any], key: str, ctx: str) -> str:
    val = obj.get(key)
    if not isinstance(val, str) or not val.strip():
        raise ValueError(f"{ctx}: '{key}' must be a non-empty string")
    return val.strip()


def _opt_str_list(obj: dict[str, Any], key: str, ctx: str) -> list[str]:
    val = obj.get(key, [])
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


def _delta_class(pct_text: str) -> str:
    cleaned = pct_text.strip().rstrip("%").replace(",", "")
    try:
        num = float(cleaned)
    except ValueError:
        return "delta-flat"
    if num > 0:
        return "delta-up"
    if num < 0:
        return "delta-down"
    return "delta-flat"


def _parse_markets(raw: dict[str, Any], ctx: str) -> list[MarketMovement]:
    raw_markets = raw.get("markets", [])
    if not isinstance(raw_markets, list):
        raise ValueError(f"{ctx}: 'markets' must be a list")

    markets: list[MarketMovement] = []
    for idx, entry in enumerate(raw_markets):
        m_ctx = f"{ctx}: markets[{idx}]"
        if not isinstance(entry, dict):
            raise ValueError(f"{m_ctx}: must be an object")
        symbol = _req_str(entry, "symbol", m_ctx).upper()
        name = str(entry.get("name") or symbol).strip()
        price = _format_price(entry.get("price"), m_ctx)
        currency = str(entry.get("currency") or "").strip().upper()
        change_pct = _format_pct(entry.get("change_pct"))
        five_day_pct = _format_pct(entry.get("five_day_change_pct"))
        note = str(entry.get("note") or "").strip()

        raw_url = entry.get("url")
        url: str | None = None
        if raw_url is not None and str(raw_url).strip():
            candidate = str(raw_url).strip()
            if not is_http_url(candidate):
                raise ValueError(f"{m_ctx}: 'url' must be an http(s) URL, got {candidate!r}")
            url = candidate

        markets.append(
            MarketMovement(
                symbol=symbol,
                name=name,
                price=price,
                currency=currency,
                change_pct=change_pct,
                five_day_change_pct=five_day_pct,
                note=note,
                url=url,
            )
        )
    return markets


def _parse_code_blocks(raw_item: dict[str, Any], ctx: str) -> list[CodeBlock]:
    raw_blocks = raw_item.get("code_blocks", [])
    if raw_blocks is None:
        return []
    if not isinstance(raw_blocks, list):
        raise ValueError(f"{ctx}: 'code_blocks' must be a list")

    blocks: list[CodeBlock] = []
    for b_idx, raw_block in enumerate(raw_blocks):
        b_ctx = f"{ctx}.code_blocks[{b_idx}]"
        if not isinstance(raw_block, dict):
            raise ValueError(f"{b_ctx}: must be an object")

        file_path = _req_str(raw_block, "file", b_ctx)
        raw_code = raw_block.get("code")
        if not isinstance(raw_code, str) or not raw_code.strip():
            raise ValueError(f"{b_ctx}: 'code' must be a non-empty string")
        code = raw_code.rstrip("\n")

        language = str(raw_block.get("language") or "").strip().lower()
        raw_start = raw_block.get("start_line", 1)
        if isinstance(raw_start, bool) or not isinstance(raw_start, int) or raw_start < 1:
            raise ValueError(f"{b_ctx}: 'start_line' must be a positive integer")

        raw_anns = raw_block.get("annotations", [])
        if raw_anns is None:
            raw_anns = []
        if not isinstance(raw_anns, list):
            raise ValueError(f"{b_ctx}: 'annotations' must be a list")

        annotations: list[CodeAnnotation] = []
        for a_idx, raw_ann in enumerate(raw_anns):
            a_ctx = f"{b_ctx}.annotations[{a_idx}]"
            if not isinstance(raw_ann, dict):
                raise ValueError(f"{a_ctx}: must be an object")
            line = raw_ann.get("line")
            if isinstance(line, bool) or not isinstance(line, int) or line < 1:
                raise ValueError(f"{a_ctx}: 'line' must be a positive integer")
            end_line = raw_ann.get("end_line")
            if end_line is not None:
                if isinstance(end_line, bool) or not isinstance(end_line, int) or end_line < line:
                    raise ValueError(f"{a_ctx}: 'end_line' must be an integer >= 'line'")
            kind = str(raw_ann.get("kind") or "info").strip().lower()
            if kind not in _ANNOTATION_KINDS:
                raise ValueError(f"{a_ctx}: 'kind' must be one of {sorted(_ANNOTATION_KINDS)}, got {kind!r}")
            annotations.append(
                CodeAnnotation(
                    line=line,
                    end_line=end_line,
                    label=str(raw_ann.get("label") or "").strip(),
                    kind=kind,  # type: ignore[arg-type]
                    text=_req_str(raw_ann, "text", a_ctx),
                )
            )

        blocks.append(
            CodeBlock(
                file=file_path,
                code=code,
                language=language,
                start_line=raw_start,
                annotations=annotations,
            )
        )
    return blocks


def _infer_diagram_kind(source: str, raw_kind: str = "") -> DiagramKind:
    cleaned = raw_kind.strip().lower()
    if cleaned == "mermaid":
        return "mermaid"
    if cleaned in ("ascii", "diagram", "text"):
        return "mermaid" if _MERMAID_START_RE.match(source) else "ascii"
    if cleaned:
        raise ValueError(f"Unsupported diagram kind (expected 'mermaid' or 'ascii'): {raw_kind!r}")
    return "mermaid" if _MERMAID_START_RE.match(source) else "ascii"


def _parse_diagrams(raw_item: dict[str, Any], ctx: str) -> list[DiagramBlock]:
    raw_diagrams = raw_item.get("diagrams", [])
    if raw_diagrams is None:
        return []
    if not isinstance(raw_diagrams, list):
        raise ValueError(f"{ctx}: 'diagrams' must be a list")

    diagrams: list[DiagramBlock] = []
    for d_idx, raw_diag in enumerate(raw_diagrams):
        d_ctx = f"{ctx}.diagrams[{d_idx}]"
        if not isinstance(raw_diag, dict):
            raise ValueError(f"{d_ctx}: must be an object")

        title = _req_str(raw_diag, "title", d_ctx)
        raw_source = raw_diag.get("source")
        if not isinstance(raw_source, str) or not raw_source.strip():
            raise ValueError(f"{d_ctx}: 'source' must be a non-empty string")
        source = raw_source.strip("\n")
        kind = _infer_diagram_kind(source, str(raw_diag.get("kind") or ""))

        raw_comments = raw_diag.get("comments", raw_diag.get("annotations", []))
        if raw_comments is None:
            raw_comments = []
        if not isinstance(raw_comments, list):
            raise ValueError(f"{d_ctx}: 'comments' must be a list")

        comments: list[DiagramComment] = []
        for c_idx, raw_c in enumerate(raw_comments):
            c_ctx = f"{d_ctx}.comments[{c_idx}]"
            if not isinstance(raw_c, dict):
                raise ValueError(f"{c_ctx}: must be an object")
            c_kind = str(raw_c.get("kind") or "info").strip().lower()
            if c_kind not in _ANNOTATION_KINDS:
                raise ValueError(f"{c_ctx}: 'kind' must be one of {sorted(_ANNOTATION_KINDS)}, got {c_kind!r}")
            comments.append(
                DiagramComment(
                    label=str(raw_c.get("label") or "").strip(),
                    kind=c_kind,  # type: ignore[arg-type]
                    text=_req_str(raw_c, "text", c_ctx),
                )
            )
        diagrams.append(DiagramBlock(title=title, source=source, kind=kind, comments=comments))
    return diagrams


def _code_block_to_diagram(block: CodeBlock) -> DiagramBlock:
    """Convert a legacy code_block with language='diagram'|'mermaid' into a DiagramBlock."""
    clean_title = Path(block.file).stem.replace("-", " ").replace("_", " ").strip().title() or block.file
    kind = _infer_diagram_kind(block.code, block.language)
    comments = [
        DiagramComment(label=ann.label, kind=ann.kind, text=ann.text)
        for ann in block.annotations
    ]
    return DiagramBlock(title=clean_title, source=block.code, kind=kind, comments=comments)


def _render_diagram_block(diagram: DiagramBlock, anchor_id: str) -> str:
    kind_label = "Mermaid Diagram" if diagram.kind == "mermaid" else "Architecture Diagram"
    comment_count = len(diagram.comments)
    comment_badge = (
        f'<span class="diagram-pill diagram-pill-ptr">{comment_count} comment{"s" if comment_count != 1 else ""}</span>'
        if comment_count
        else ""
    )

    if diagram.kind == "mermaid":
        canvas_inner = f'<pre class="mermaid">{html.escape(diagram.source)}</pre>'
    else:
        canvas_inner = f'<pre class="diagram-ascii">{html.escape(diagram.source)}</pre>'

    comments_html = ""
    if diagram.comments:
        cards: list[str] = []
        for idx, c in enumerate(diagram.comments, start=1):
            label_html = (
                f'<span class="dc-label">{html.escape(c.label)}</span>'
                if c.label
                else ""
            )
            cards.append(
                f"""              <div class="diagram-comment-card dc-{c.kind}">
                <div class="dc-head">
                  <span class="dc-pin">{idx}</span>
                  {label_html}
                </div>
                <div class="dc-text">{_format_inline_text(c.text)}</div>
              </div>"""
            )
        cards_joined = "\n".join(cards)
        comments_html = f"""
          <div class="diagram-comments">
            <div class="diagram-comments-title">Walkthrough Comments</div>
            <div class="diagram-comments-grid">
{cards_joined}
            </div>
          </div>"""

    return f"""        <figure class="diagram-window" id="{html.escape(anchor_id)}">
          <div class="diagram-header">
            <div class="diagram-title-wrap">
              <span class="diagram-icon" aria-hidden="true">&#9672;</span>
              <figcaption class="diagram-title">{html.escape(diagram.title)}</figcaption>
            </div>
            <div class="diagram-meta">
              <span class="diagram-pill">{kind_label}</span>
              {comment_badge}
            </div>
          </div>
          <div class="diagram-canvas diagram-canvas-{diagram.kind}">
            {canvas_inner}
          </div>{comments_html}
        </figure>"""


def _highlight_code_line(line: str, language: str) -> str:
    """Safely escape and apply lightweight token highlighting to one line of code."""
    if not line:
        return " "
    lang = language.lower()
    if lang in ("py", "python"):
        pattern = _PY_TOKEN_RE
    elif lang in ("ts", "tsx", "typescript", "js", "jsx", "javascript"):
        pattern = _TS_TOKEN_RE
    elif lang in ("sh", "bash", "shell", "dockerfile", "docker"):
        pattern = _SHELL_TOKEN_RE
    elif lang in ("yaml", "yml", "ini", "systemd", "toml", "env"):
        pattern = _YAML_TOKEN_RE
    else:
        return html.escape(line)

    parts: list[str] = []
    pos = 0
    for match in pattern.finditer(line):
        start, end = match.span()
        if start > pos:
            parts.append(html.escape(line[pos:start]))
        kind = match.lastgroup or ""
        token_html = html.escape(match.group(0))
        parts.append(f'<span class="tok-{kind}">{token_html}</span>')
        pos = end
    if pos < len(line):
        parts.append(html.escape(line[pos:]))
    return "".join(parts)


_INLINE_CODE_RE = re.compile(r"`([^`\n]+)`")
_INLINE_BOLD_RE = re.compile(r"\*\*([^\n*]+?)\*\*")


def _format_inline_text(text: str) -> str:
    """Safely escape prose and render inline `code` spans (and **bold** outside code)."""
    parts: list[str] = []
    pos = 0
    for match in _INLINE_CODE_RE.finditer(text):
        start, end = match.span()
        if start > pos:
            escaped_chunk = html.escape(text[pos:start])
            escaped_chunk = _INLINE_BOLD_RE.sub(r"<strong>\1</strong>", escaped_chunk)
            parts.append(escaped_chunk)
        parts.append(f"<code>{html.escape(match.group(1))}</code>")
        pos = end
    if pos < len(text):
        escaped_chunk = html.escape(text[pos:])
        escaped_chunk = _INLINE_BOLD_RE.sub(r"<strong>\1</strong>", escaped_chunk)
        parts.append(escaped_chunk)
    return "".join(parts)


def _render_annotation_row(ann: CodeAnnotation, index: int) -> str:
    line_ref = f"L{ann.line}" if ann.effective_end == ann.line else f"L{ann.line}&ndash;{ann.effective_end}"
    label_html = (
        f'<span class="ann-label">{html.escape(ann.label)}</span>'
        if ann.label
        else ""
    )
    return (
        f'          <tr class="ann-row ann-{ann.kind}">\n'
        f'            <td class="code-gutter ann-gutter" aria-hidden="true">&#8627;</td>\n'
        f'            <td class="ann-cell">\n'
        f'              <div class="ann-card ann-card-{ann.kind}">\n'
        f'                <span class="ann-pin">{index}</span>\n'
        f'                <span class="ann-lines">{line_ref}</span>\n'
        f'                {label_html}\n'
        f'                <span class="ann-text">{_format_inline_text(ann.text)}</span>\n'
        f"              </div>\n"
        f"            </td>\n"
        f"          </tr>"
    )


def _render_code_block(block: CodeBlock, anchor_id: str) -> str:
    lines = block.code.splitlines()
    last_line = block.start_line + len(lines) - 1
    range_text = f"L{block.start_line}&ndash;L{last_line}" if len(lines) > 1 else f"L{block.start_line}"

    # Track highlighted lines and annotations anchored after each line
    line_kind: dict[int, AnnotationKind] = {}
    line_pins: dict[int, list[int]] = {}
    after_line: dict[int, list[tuple[int, CodeAnnotation]]] = {}
    dangling: list[tuple[int, CodeAnnotation]] = []

    for idx, ann in enumerate(block.annotations, start=1):
        for ln in range(ann.line, ann.effective_end + 1):
            line_kind.setdefault(ln, ann.kind)
        line_pins.setdefault(ann.line, []).append(idx)
        if block.start_line <= ann.effective_end <= last_line:
            after_line.setdefault(ann.effective_end, []).append((idx, ann))
        else:
            dangling.append((idx, ann))

    rows: list[str] = []
    for offset, raw_line in enumerate(lines):
        lineno = block.start_line + offset
        kind = line_kind.get(lineno)
        row_cls = f"code-row is-annotated is-ann-{kind}" if kind else "code-row"
        pins = line_pins.get(lineno, [])
        pin_html = "".join(f'<span class="gutter-pin">{p}</span>' for p in pins)
        highlighted = _highlight_code_line(raw_line, block.language)
        rows.append(
            f'          <tr class="{row_cls}">\n'
            f'            <td class="code-gutter">{pin_html}<span class="line-num">{lineno}</span></td>\n'
            f'            <td class="code-text"><code>{highlighted}</code></td>\n'
            f"          </tr>"
        )
        for ann_idx, ann in after_line.get(lineno, []):
            rows.append(_render_annotation_row(ann, ann_idx))

    for ann_idx, ann in dangling:
        rows.append(_render_annotation_row(ann, ann_idx))

    lang_badge = (
        f'<span class="ide-pill">{html.escape(block.language)}</span>'
        if block.language
        else ""
    )
    ptr_count = len(block.annotations)
    ptr_badge = (
        f'<span class="ide-pill ide-pill-ptr">{ptr_count} pointer{"s" if ptr_count != 1 else ""}</span>'
        if ptr_count
        else ""
    )
    rows_html = "\n".join(rows)
    return f"""        <div class="ide-window" id="{html.escape(anchor_id)}">
          <div class="ide-header">
            <div class="ide-file">
              <span class="ide-dots" aria-hidden="true"><span></span><span></span><span></span></span>
              <span class="ide-filename">{html.escape(block.file)}</span>
            </div>
            <div class="ide-meta">
              <span class="ide-pill">{range_text}</span>
              {lang_badge}
              {ptr_badge}
            </div>
          </div>
          <div class="ide-body">
            <table class="code-table">
              <tbody>
{rows_html}
              </tbody>
            </table>
          </div>
        </div>"""


def parse_report_data(
    raw: Any,
    expected_date: str,
    default_title_prefix: str,
    tz_name: str,
    slug: str = "",
) -> Report:
    stem = f"{expected_date}-{slug}" if slug else expected_date
    ctx = f"{stem}.json"
    if not isinstance(raw, dict):
        raise ValueError(f"{ctx}: root must be a JSON object")

    date = validate_iso_date(str(raw.get("date") or expected_date))
    if date != expected_date:
        raise ValueError(f"{ctx}: 'date' ({date}) does not match filename ({expected_date})")

    title = str(raw.get("title") or f"{default_title_prefix} — {date}").strip()
    generated_at = str(
        raw.get("generated_at") or now_in_tz(tz_name).strftime("%Y-%m-%d %H:%M %Z")
    ).strip()
    summary = _req_str(raw, "summary", ctx)
    executive_summary = _opt_str_list(raw, "executive_summary", ctx)
    markets = _parse_markets(raw, ctx)
    notes = _opt_str_list(raw, "notes", ctx)

    raw_kind = raw.get("kind")
    if raw_kind is None or str(raw_kind).strip() == "":
        kind: ReportKind = "one-off" if slug else "daily"
    else:
        normalized = _REPORT_KIND_ALIASES.get(str(raw_kind).strip().lower())
        if normalized is None:
            raise ValueError(f"{ctx}: 'kind' must be 'daily' or 'one-off', got {raw_kind!r}")
        kind = normalized

    raw_tags = _opt_str_list(raw, "tags", ctx)
    tags: list[str] = []
    seen_tags: set[str] = set()
    for t in raw_tags:
        clean_tag = t.lower()
        if clean_tag not in seen_tags:
            seen_tags.add(clean_tag)
            tags.append(clean_tag)

    raw_sections = raw.get("sections")
    if not isinstance(raw_sections, list):
        raise ValueError(f"{ctx}: 'sections' must be a list")

    sections: list[ReportSection] = []
    for s_idx, raw_sec in enumerate(raw_sections):
        s_ctx = f"{ctx}: sections[{s_idx}]"
        if not isinstance(raw_sec, dict):
            raise ValueError(f"{s_ctx}: must be an object")
        sec_name = _req_str(raw_sec, "name", s_ctx)
        raw_items = raw_sec.get("items")
        if not isinstance(raw_items, list):
            raise ValueError(f"{s_ctx}: 'items' must be a list")

        items: list[ReportItem] = []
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

            items.append(
                ReportItem(
                    title=_req_str(raw_item, "title", i_ctx),
                    summary=_req_str(raw_item, "summary", i_ctx),
                    source_type=source_type,
                    source_name=_req_str(raw_item, "source_name", i_ctx),
                    url=url,
                    published=str(raw_item.get("published") or "").strip(),
                    bullets=_opt_str_list(raw_item, "bullets", i_ctx),
                    diagrams=_parse_diagrams(raw_item, i_ctx),
                    code_blocks=_parse_code_blocks(raw_item, i_ctx),
                )
            )
        sections.append(ReportSection(name=sec_name, items=items))

    return Report(
        date=date,
        title=title,
        generated_at=generated_at,
        summary=summary,
        executive_summary=executive_summary,
        sections=sections,
        markets=markets,
        notes=notes,
        slug=slug,
        kind=kind,
        tags=tags,
    )


def load_reports(data_dir: Path, cfg: AppConfig) -> list[Report]:
    if not data_dir.exists():
        return []

    reports: list[Report] = []
    for path in sorted(data_dir.glob("*.json")):
        expected_date, slug = parse_report_stem(path.stem)
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path.name}: invalid JSON: {exc}") from exc
        reports.append(
            parse_report_data(
                raw,
                expected_date=expected_date,
                default_title_prefix=cfg.report.title,
                tz_name=cfg.report.timezone,
                slug=slug,
            )
        )

    reports.sort(key=lambda r: (r.date, r.generated_at, r.stem), reverse=True)
    return reports


def _render_tags_html(tags: list[str]) -> str:
    if not tags:
        return ""
    pills = "".join(f'<span class="tag-pill">{html.escape(tag)}</span>' for tag in tags)
    return f'<div class="tag-list">{pills}</div>'


def _render_category_nav(*, active: str, daily_count: int, one_off_count: int, prefix: str = "") -> str:
    tabs = [
        ("overview", f"{prefix}index.html", "Overview", None),
        ("daily", f"{prefix}daily.html", "Daily Reports", daily_count),
        ("one-off", f"{prefix}one-offs.html", "One-Off Reports", one_off_count),
    ]
    links: list[str] = []
    for key, href, label, count in tabs:
        cls = "nav-tab is-active" if key == active else "nav-tab"
        count_html = f' <span class="nav-count">{count}</span>' if count is not None else ""
        links.append(f'<a class="{cls}" href="{html.escape(href)}">{html.escape(label)}{count_html}</a>')
    return '<div class="site-nav">' + " ".join(links) + "</div>"


def _render_archive_items(reports: list[Report], *, show_kind_badge: bool = True) -> str:
    if not reports:
        return '      <p class="meta">No reports in this category yet.</p>'
    rows: list[str] = []
    for r in reports:
        badge_html = (
            f' <span class="badge {r.category_badge_class}">{html.escape(r.category_label)}</span>'
            if show_kind_badge
            else ""
        )
        tags_html = _render_tags_html(r.tags)
        tags_block = f"\n        {tags_html}" if tags_html else ""
        rows.append(
            f"""      <li>
        <div class="archive-head">
          <span class="archive-date">{html.escape(r.date)}</span>{badge_html}
        </div>
        <strong><a href="{html.escape(r.href)}">{html.escape(r.title)}</a></strong>
        <span class="meta">{_format_inline_text(r.summary)}</span>{tags_block}
      </li>"""
        )
    return '      <ul class="archive-list">\n' + "\n".join(rows) + "\n      </ul>"


def _render_page(
    *,
    title: str,
    stylesheet_href: str,
    header_title: str,
    header_meta: str,
    body_html: str,
    header_badges_html: str = "",
    nav_html: str = "",
    extra_meta_html: str = "",
    extra_scripts_html: str = "",
    body_class: str = "",
    footer_html: str = "Hosted locally &middot; Generated by <code>agy</code>",
) -> str:
    safe_title = html.escape(title)
    safe_h1 = html.escape(header_title)
    safe_meta = html.escape(header_meta)
    safe_css = html.escape(stylesheet_href)
    badges_block = f"\n        {header_badges_html}" if header_badges_html else ""
    nav_block = f"\n      <nav>\n        {nav_html}\n      </nav>" if nav_html else ""
    extra_meta = f"\n{extra_meta_html}" if extra_meta_html else ""
    scripts_block = f"\n{extra_scripts_html}" if extra_scripts_html else ""
    body_attr = f' class="{html.escape(body_class)}"' if body_class else ""

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{safe_title}</title>{extra_meta}
  <link rel="stylesheet" href="{safe_css}">
</head>
<body{body_attr}>
  <div class="container">
    <header class="site-header">
      <div>
        <h1>{safe_h1}</h1>
        <div class="meta">{safe_meta}</div>{badges_block}
      </div>{nav_block}
    </header>
{body_html}
    <footer>
      {footer_html}
    </footer>
  </div>{scripts_block}
</body>
</html>
"""


def render_report(report: Report) -> str:
    extra_meta = (
        f'  <meta name="report-date" content="{html.escape(report.date)}">\n'
        f'  <meta name="report-kind" content="{html.escape(report.kind)}">\n'
        f'  <meta name="report-summary" content="{html.escape(report.summary)}">'
    )

    blocks: list[str] = []

    if report.executive_summary:
        bullets = "\n".join(f"        <li>{_format_inline_text(point)}</li>" for point in report.executive_summary)
        blocks.append(
            f"""    <section class="summary-box">
      <h2>Executive Summary</h2>
      <ul>
{bullets}
      </ul>
    </section>"""
        )

    if report.markets:
        rows: list[str] = []
        for m in report.markets:
            safe_sym = html.escape(m.symbol)
            if m.url:
                sym_html = (
                    f'<a href="{html.escape(m.url)}" target="_blank" '
                    f'rel="noopener noreferrer"><strong>{safe_sym}</strong></a>'
                )
            else:
                sym_html = f"<strong>{safe_sym}</strong>"

            name_html = (
                f'<div class="meta">{html.escape(m.name)}</div>'
                if m.name and m.name != m.symbol
                else ""
            )
            price_html = html.escape(f"{m.price} {m.currency}".strip())
            day_html = (
                f'<span class="delta {_delta_class(m.change_pct)}">{html.escape(m.change_pct)}</span>'
                if m.change_pct
                else '<span class="meta">&mdash;</span>'
            )
            five_day_html = (
                f'<span class="delta {_delta_class(m.five_day_change_pct)}">{html.escape(m.five_day_change_pct)}</span>'
                if m.five_day_change_pct
                else '<span class="meta">&mdash;</span>'
            )
            note_html = html.escape(m.note) if m.note else '<span class="meta">&mdash;</span>'

            rows.append(
                f"""          <tr>
            <td>{sym_html}{name_html}</td>
            <td class="num">{price_html}</td>
            <td class="num">{day_html}</td>
            <td class="num">{five_day_html}</td>
            <td>{note_html}</td>
          </tr>"""
            )
        rows_html = "\n".join(rows)
        blocks.append(
            f"""    <section class="topic-section">
      <h2>Market Movements</h2>
      <div class="table-wrap">
        <table class="market-table">
          <thead>
            <tr>
              <th>Instrument</th>
              <th class="num">Price</th>
              <th class="num">1D</th>
              <th class="num">5D</th>
              <th>Note</th>
            </tr>
          </thead>
          <tbody>
{rows_html}
          </tbody>
        </table>
      </div>
    </section>"""
        )

    file_links: list[tuple[str, str, str, bool]] = []
    block_counter = 0
    has_mermaid = False
    rendered_sections: list[str] = []

    for section in report.sections:
        cards: list[str] = []
        for item in section.items:
            badge_cls, badge_label = _BADGE_MAP[item.source_type]
            safe_title = html.escape(item.title)
            if item.url:
                heading = (
                    f'<a href="{html.escape(item.url)}" target="_blank" '
                    f'rel="noopener noreferrer">{safe_title}</a>'
                )
            else:
                heading = safe_title

            meta_parts = [f"Source: {html.escape(item.source_name)}"]
            if item.published:
                meta_parts.append(f"Published {html.escape(item.published)}")
            meta_line = " &middot; ".join(meta_parts)

            bullets_html = ""
            if item.bullets:
                bullet_lis = "\n".join(f"          <li>{_format_inline_text(b)}</li>" for b in item.bullets)
                bullets_html = f'\n        <ul class="item-bullets">\n{bullet_lis}\n        </ul>'

            visual_blocks: list[str] = []
            for diag in item.diagrams:
                block_counter += 1
                anchor_id = f"diagram-{block_counter}"
                if diag.kind == "mermaid":
                    has_mermaid = True
                file_links.append((anchor_id, diag.title, "diagram", True))
                visual_blocks.append(_render_diagram_block(diag, anchor_id))

            for cb in item.code_blocks:
                block_counter += 1
                if cb.language.lower() in _DIAGRAM_LANGUAGES:
                    diag = _code_block_to_diagram(cb)
                    anchor_id = f"diagram-{block_counter}"
                    if diag.kind == "mermaid":
                        has_mermaid = True
                    file_links.append((anchor_id, diag.title, "diagram", True))
                    visual_blocks.append(_render_diagram_block(diag, anchor_id))
                else:
                    anchor_id = f"code-block-{block_counter}"
                    line_count = len(cb.code.splitlines())
                    end_ln = cb.start_line + line_count - 1
                    range_lbl = f"L{cb.start_line}-{end_ln}" if line_count > 1 else f"L{cb.start_line}"
                    file_links.append((anchor_id, cb.file, range_lbl, False))
                    visual_blocks.append(_render_code_block(cb, anchor_id))

            code_blocks_html = ("\n" + "\n".join(visual_blocks)) if visual_blocks else ""

            card_cls = "card card-code" if visual_blocks else "card"
            cards.append(
                f"""      <article class="{card_cls}">
        <div class="card-header">
          <h3>{heading}</h3>
          <span class="badge {badge_cls}">{badge_label}</span>
        </div>
        <p>{_format_inline_text(item.summary)}</p>{bullets_html}{code_blocks_html}
        <div class="meta">{meta_line}</div>
      </article>"""
            )

        cards_html = "\n\n".join(cards) if cards else '      <p class="meta">No new items in this section.</p>'
        rendered_sections.append(
            f"""    <section class="topic-section">
      <h2>{html.escape(section.name)}</h2>
{cards_html}
    </section>"""
        )

    if file_links:
        pills: list[str] = []
        for aid, fname, rng, is_diag in file_links:
            pill_cls = "file-pill file-pill-diagram" if is_diag else "file-pill"
            icon_html = '<span class="file-pill-icon" aria-hidden="true">&#9672;</span>' if is_diag else ""
            pills.append(
                f'        <a class="{pill_cls}" href="#{html.escape(aid)}">'
                f'{icon_html}<span class="file-pill-name">{html.escape(fname)}</span>'
                f'<span class="file-pill-range">{html.escape(rng)}</span></a>'
            )
        has_diag_links = any(is_diag for _, _, _, is_diag in file_links)
        explorer_title = (
            "Walkthrough Explorer &middot; Jump to Diagram or File"
            if has_diag_links
            else "Code Explorer &middot; Jump to File"
        )
        pills_html = "\n".join(pills)
        blocks.append(
            f"""    <nav class="code-explorer" aria-label="Code Walkthrough Files">
      <div class="code-explorer-title">{explorer_title}</div>
      <div class="file-pill-list">
{pills_html}
      </div>
    </nav>"""
        )

    blocks.extend(rendered_sections)

    if report.notes:
        note_items = "\n".join(f"        <li>{_format_inline_text(note)}</li>" for note in report.notes)
        blocks.append(
            f"""    <section class="topic-section">
      <h2>Source Status &amp; Notes</h2>
      <ul>
{note_items}
      </ul>
    </section>"""
        )

    header_badges = (
        f'<div class="header-badges">'
        f'<span class="badge {report.category_badge_class}">{html.escape(report.category_label)}</span>'
        f"{_render_tags_html(report.tags)}"
        f"</div>"
    )
    back_target = "../daily.html" if report.kind == "daily" else "../one-offs.html"
    back_label = "Daily Reports" if report.kind == "daily" else "One-Off Reports"
    nav_html = (
        '<div class="site-nav">'
        '<a class="nav-tab" href="../index.html">&larr; Overview</a> '
        f'<a class="nav-tab is-active" href="{back_target}">{back_label}</a>'
        "</div>"
    )
    mermaid_script = (
        """  <script type="module">
    import mermaid from 'https://cdn.jsdelivr.net/npm/mermaid@11/dist/mermaid.esm.min.mjs';
    const isDark = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches;
    mermaid.initialize({
      startOnLoad: true,
      theme: isDark ? 'dark' : 'neutral',
      securityLevel: 'strict',
      flowchart: { htmlLabels: true, curve: 'basis' },
      sequence: { useMaxWidth: true, showSequenceNumbers: true }
    });
  </script>"""
        if has_mermaid
        else ""
    )

    return _render_page(
        title=report.title,
        stylesheet_href="../assets/style.css",
        header_title=report.title,
        header_meta=f"Generated {report.generated_at}",
        header_badges_html=header_badges,
        nav_html=nav_html,
        extra_meta_html=extra_meta,
        extra_scripts_html=mermaid_script,
        body_html="\n\n".join(blocks) + "\n",
        body_class="has-code-walkthrough" if file_links else "",
        footer_html="Generated by <code>agy</code> daily-report agent.",
    )


def render_index(reports: list[Report], cfg: AppConfig) -> str:
    updated = now_in_tz(cfg.report.timezone).strftime("%Y-%m-%d %H:%M %Z")
    daily_reports = [r for r in reports if r.kind == "daily"]
    one_off_reports = [r for r in reports if r.kind == "one-off"]

    if reports:
        spotlight_cards: list[str] = []
        if daily_reports:
            latest_daily = daily_reports[0]
            spotlight_cards.append(
                f"""      <section class="summary-box spotlight-card spotlight-daily">
        <div class="spotlight-kicker">Latest Daily Report &middot; {html.escape(latest_daily.date)}</div>
        <p class="spotlight-title"><a href="{html.escape(latest_daily.href)}"><strong>{html.escape(latest_daily.title)}</strong></a></p>
        <p>{_format_inline_text(latest_daily.summary)}</p>
      </section>"""
            )
        else:
            spotlight_cards.append(
                """      <section class="summary-box spotlight-card spotlight-daily">
        <div class="spotlight-kicker">Latest Daily Report</div>
        <p class="meta">No daily briefings yet. Run <code>./scripts/run_report.sh</code> to generate one.</p>
      </section>"""
            )

        if one_off_reports:
            latest_one_off = one_off_reports[0]
            tags_html = _render_tags_html(latest_one_off.tags)
            tags_block = f"\n        {tags_html}" if tags_html else ""
            spotlight_cards.append(
                f"""      <section class="summary-box spotlight-card spotlight-one-off">
        <div class="spotlight-kicker">Latest {html.escape(latest_one_off.category_label)} &middot; {html.escape(latest_one_off.date)}</div>
        <p class="spotlight-title"><a href="{html.escape(latest_one_off.href)}"><strong>{html.escape(latest_one_off.title)}</strong></a></p>
        <p>{_format_inline_text(latest_one_off.summary)}</p>{tags_block}
      </section>"""
            )

        grid_cls = "spotlight-grid" if len(spotlight_cards) > 1 else "spotlight-grid is-single"
        spotlight_block = f'    <div class="{grid_cls}">\n' + "\n".join(spotlight_cards) + "\n    </div>"

        daily_section = f"""    <section class="topic-section" id="daily-reports">
      <div class="section-head">
        <h2>Daily Reports <span class="section-count">{len(daily_reports)}</span></h2>
        <a class="section-link" href="daily.html">View all daily &rarr;</a>
      </div>
{_render_archive_items(daily_reports, show_kind_badge=False)}
    </section>"""

        one_off_section = f"""    <section class="topic-section" id="one-off-reports">
      <div class="section-head">
        <h2>One-Off Reports &amp; Walkthroughs <span class="section-count">{len(one_off_reports)}</span></h2>
        <a class="section-link" href="one-offs.html">View all one-offs &rarr;</a>
      </div>
{_render_archive_items(one_off_reports, show_kind_badge=True)}
    </section>"""

        body_html = f"{spotlight_block}\n\n{daily_section}\n\n{one_off_section}\n"
    else:
        body_html = """    <section class="summary-box">
      <h2>No Reports Yet</h2>
      <p>Run <code>./scripts/run_report.sh</code> to generate your first daily report.</p>
    </section>

    <section class="topic-section">
      <h2>Archive</h2>
      <p class="meta">Generated HTML reports will appear here automatically.</p>
    </section>
"""

    nav_html = _render_category_nav(
        active="overview",
        daily_count=len(daily_reports),
        one_off_count=len(one_off_reports),
    )
    meta_summary = (
        f"{len(daily_reports)} daily · {len(one_off_reports)} one-off · Updated {updated}"
        if reports
        else f"0 report(s) · Updated {updated}"
    )
    return _render_page(
        title=cfg.report.title,
        stylesheet_href="assets/style.css",
        header_title=cfg.report.title,
        header_meta=meta_summary,
        nav_html=nav_html,
        body_html=body_html,
    )


def render_category_page(
    reports: list[Report],
    cfg: AppConfig,
    *,
    kind: ReportKind,
    daily_count: int,
    one_off_count: int,
) -> str:
    updated = now_in_tz(cfg.report.timezone).strftime("%Y-%m-%d %H:%M %Z")
    filtered = [r for r in reports if r.kind == kind]
    is_daily = kind == "daily"
    heading = "Daily Reports" if is_daily else "One-Off Reports & Walkthroughs"
    subtitle = (
        "Scheduled daily market, tech, and infrastructure briefings."
        if is_daily
        else "Ad-hoc code walkthroughs, architecture reviews, and deep dives."
    )
    empty_hint = (
        "Run <code>./scripts/run_report.sh</code> to generate today's daily report."
        if is_daily
        else "Save a slugged JSON file like <code>data/reports/YYYY-MM-DD-topic.json</code> with <code>\"kind\": \"one-off\"</code>."
    )
    archive_html = (
        _render_archive_items(filtered, show_kind_badge=not is_daily)
        if filtered
        else f'      <p class="meta">No reports yet. {empty_hint}</p>'
    )
    body_html = f"""    <section class="topic-section">
      <p class="meta category-intro">{html.escape(subtitle)}</p>
{archive_html}
    </section>
"""
    nav_html = _render_category_nav(
        active="daily" if is_daily else "one-off",
        daily_count=daily_count,
        one_off_count=one_off_count,
    )
    return _render_page(
        title=f"{heading} — {cfg.report.title}",
        stylesheet_href="assets/style.css",
        header_title=heading,
        header_meta=f"{len(filtered)} report(s) · Updated {updated}",
        nav_html=nav_html,
        body_html=body_html,
    )


def render_latest_redirect(target_href: str) -> str:
    safe_href = html.escape(target_href)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta http-equiv="refresh" content="0; url={safe_href}">
  <title>Latest Daily Report</title>
</head>
<body>
  <p>Redirecting to <a href="{safe_href}">latest report</a>...</p>
</body>
</html>
"""


def build_site(
    config_path: Path = CONFIG_PATH,
    data_dir: Path = REPORT_DATA_DIR,
    site_dir: Path = SITE_DIR,
) -> list[Report]:
    cfg = load_config(config_path)
    # Validate all JSON reports before modifying any files under site/.
    reports = load_reports(data_dir, cfg)

    site_reports_dir = site_dir / "reports"
    site_reports_dir.mkdir(parents=True, exist_ok=True)

    expected_filenames = {r.filename for r in reports}
    for report in reports:
        atomic_write_text(site_reports_dir / report.filename, render_report(report))

    for existing in site_reports_dir.glob("*.html"):
        if existing.name not in expected_filenames:
            existing.unlink()

    daily_reports = [r for r in reports if r.kind == "daily"]
    one_off_reports = [r for r in reports if r.kind == "one-off"]

    atomic_write_text(
        site_dir / "daily.html",
        render_category_page(
            reports,
            cfg,
            kind="daily",
            daily_count=len(daily_reports),
            one_off_count=len(one_off_reports),
        ),
    )
    atomic_write_text(
        site_dir / "one-offs.html",
        render_category_page(
            reports,
            cfg,
            kind="one-off",
            daily_count=len(daily_reports),
            one_off_count=len(one_off_reports),
        ),
    )
    atomic_write_text(site_dir / "index.html", render_index(reports, cfg))
    latest_target = daily_reports[0].href if daily_reports else (reports[0].href if reports else "index.html")
    atomic_write_text(site_dir / "latest.html", render_latest_redirect(latest_target))
    return reports


def main() -> int:
    parser = argparse.ArgumentParser(description="Build static HTML daily-report site from JSON data.")
    parser.add_argument("--config", type=Path, default=CONFIG_PATH)
    parser.add_argument("--data-dir", type=Path, default=REPORT_DATA_DIR)
    parser.add_argument("--site-dir", type=Path, default=SITE_DIR)
    args = parser.parse_args()

    try:
        reports = build_site(config_path=args.config, data_dir=args.data_dir, site_dir=args.site_dir)
    except (FileNotFoundError, ValueError) as exc:
        print(f"Build failed: {exc}", file=sys.stderr)
        return 1

    print(f"Built {len(reports)} report(s) -> {args.site_dir / 'index.html'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
