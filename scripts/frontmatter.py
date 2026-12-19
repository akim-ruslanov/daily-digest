"""Minimal stdlib YAML-subset and JSON frontmatter parser.

Zero external dependencies (Python 3 stdlib only).

Supports:
  - JSON object frontmatter (`---\\n{...}\\n---`)
  - YAML scalars (strings, ints, floats, booleans, null), inline JSON arrays/objects
  - Block string lists (`- item`) and block lists of flat mappings (e.g. `markets:`)
  - Literal (`|`, `|-`) and folded (`>`, `>-`) multiline blocks
"""

from __future__ import annotations

import json
import re
from typing import Any

_KEY_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_-]*)\s*:\s*(.*)$")
_INT_RE = re.compile(r"^[+-]?\d+$")
_FLOAT_RE = re.compile(r"^[+-]?(?:\d+\.\d*|\.\d+)(?:[eE][+-]?\d+)?$")


def _parse_scalar(raw: str) -> Any:
    val = raw.strip()
    if not val:
        return ""
    if val in ("null", "Null", "NULL", "~"):
        return None
    if val in ("true", "True", "TRUE"):
        return True
    if val in ("false", "False", "FALSE"):
        return False
    if (
        (val.startswith('"') and val.endswith('"'))
        or (val.startswith("[") and val.endswith("]"))
        or (val.startswith("{") and val.endswith("}"))
    ):
        try:
            return json.loads(val)
        except json.JSONDecodeError:
            pass
    if val.startswith("'") and val.endswith("'") and len(val) >= 2:
        return val[1:-1].replace("''", "'")
    if val.startswith('"') and val.endswith('"') and len(val) >= 2:
        return val[1:-1]
    if _INT_RE.match(val):
        return int(val)
    if _FLOAT_RE.match(val):
        return float(val)
    return val


def _strip_comment(line: str) -> str:
    in_single = False
    in_double = False
    escaped = False
    for idx, ch in enumerate(line):
        if escaped:
            escaped = False
            continue
        if ch == "\\" and in_double:
            escaped = True
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == "#" and not in_single and not in_double and (idx == 0 or line[idx - 1].isspace()):
            return line[:idx].rstrip()
    return line.rstrip()


def _parse_multiline(lines: list[str], start: int, *, literal: bool) -> tuple[str, int]:
    buf: list[str] = []
    block_indent: int | None = None
    i = start
    while i < len(lines):
        nxt = lines[i]
        if not nxt.strip():
            buf.append("")
            i += 1
            continue
        indent = len(nxt) - len(nxt.lstrip(" "))
        if indent == 0:
            break
        if block_indent is None:
            block_indent = indent
        buf.append(nxt[min(indent, block_indent) :])
        i += 1
    text = "\n".join(buf).strip() if literal else " ".join(p.strip() for p in buf if p.strip())
    return text, i


def _parse_nested_block(lines: list[str], start: int, key: str, ctx: str) -> tuple[Any, int]:
    items: list[Any] = []
    mapping: dict[str, Any] = {}
    mode: str | None = None
    i = start

    while i < len(lines):
        raw = lines[i]
        clean = _strip_comment(raw)
        if not clean.strip():
            i += 1
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        if indent == 0:
            break
        content = clean.strip()

        if content.startswith("- ") or content == "-":
            if mode == "dict":
                raise ValueError(f"{ctx}: mixed list/mapping under '{key}'")
            mode = "list"
            item_indent = indent
            after_dash = content[1:].strip() if len(content) > 1 else ""
            i += 1

            kv = _KEY_RE.match(after_dash) if after_dash else None
            if kv or not after_dash:
                obj: dict[str, Any] = {kv.group(1): _parse_scalar(kv.group(2))} if kv else {}
                while i < len(lines):
                    sub_raw = lines[i]
                    sub_clean = _strip_comment(sub_raw)
                    if not sub_clean.strip():
                        i += 1
                        continue
                    if len(sub_raw) - len(sub_raw.lstrip(" ")) <= item_indent:
                        break
                    sub_kv = _KEY_RE.match(sub_clean.strip())
                    if not sub_kv:
                        raise ValueError(f"{ctx}: invalid nested object line {i + 1} under '{key}'")
                    obj[sub_kv.group(1)] = _parse_scalar(sub_kv.group(2))
                    i += 1
                items.append(obj)
            else:
                items.append(_parse_scalar(after_dash))
        else:
            if mode == "list":
                raise ValueError(f"{ctx}: mixed list/mapping under '{key}'")
            mode = "dict"
            sub_kv = _KEY_RE.match(content)
            if not sub_kv:
                raise ValueError(f"{ctx}: invalid nested mapping line {i + 1} under '{key}'")
            mapping[sub_kv.group(1)] = _parse_scalar(sub_kv.group(2))
            i += 1

    return (items if mode == "list" else (mapping if mode == "dict" else [])), i


def _parse_yaml_subset(block: str, ctx: str) -> dict[str, Any]:
    stripped = block.strip()
    if not stripped:
        return {}
    if stripped.startswith("{"):
        parsed = json.loads(stripped)
        if not isinstance(parsed, dict):
            raise ValueError(f"{ctx}: JSON frontmatter must be an object")
        return parsed

    lines = block.splitlines()
    data: dict[str, Any] = {}
    i = 0
    while i < len(lines):
        raw_line = lines[i]
        cleaned = _strip_comment(raw_line)
        if not cleaned.strip():
            i += 1
            continue
        if raw_line[0].isspace():
            raise ValueError(f"{ctx}: unexpected indentation in frontmatter line {i + 1}: {raw_line!r}")

        match = _KEY_RE.match(cleaned)
        if not match:
            raise ValueError(f"{ctx}: invalid frontmatter line {i + 1}: {raw_line!r}")

        key, rest = match.group(1), match.group(2).strip()
        i += 1

        if rest in ("|", ">", "|-", ">-"):
            data[key], i = _parse_multiline(lines, i, literal=rest.startswith("|"))
        elif rest != "":
            data[key] = _parse_scalar(rest)
        else:
            data[key], i = _parse_nested_block(lines, i, key, ctx)

    return data


def parse_frontmatter(raw_text: str, ctx: str) -> tuple[dict[str, Any], str]:
    """Split optional YAML/JSON frontmatter (`--- ... ---`) from a Markdown body."""
    normalized = raw_text.replace("\r\n", "\n")
    if not normalized.startswith("---\n") and normalized.strip() != "---":
        return {}, normalized.strip()

    lines = normalized.split("\n")
    end_idx = next((idx for idx in range(1, len(lines)) if lines[idx].strip() == "---"), None)
    if end_idx is None:
        raise ValueError(f"{ctx}: unterminated frontmatter block (missing closing '---')")

    fm_text = "\n".join(lines[1:end_idx])
    body = "\n".join(lines[end_idx + 1 :]).lstrip("\n")
    return _parse_yaml_subset(fm_text, ctx), body
