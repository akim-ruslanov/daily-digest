#!/usr/bin/env python3
"""Fetch user-configured RSS/Atom feeds, URLs, and local paths into a JSON snapshot.

Zero external dependencies (Python 3 stdlib only).
"""

from __future__ import annotations

import json
import subprocess
import sys
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config" / "sources.json"
USER_AGENT = "daily-report-agent/1.0 (+local)"


def _strip_ns(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def fetch_feed(url: str, limit: int = 10, timeout: int = 15) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return {"url": url, "error": str(exc), "items": []}

    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        return {"url": url, "error": f"XML parse error: {exc}", "items": []}

    items: list[dict] = []
    root_name = _strip_ns(root.tag).lower()

    if root_name == "rss" or root_name == "rdf":
        nodes = [el for el in root.iter() if _strip_ns(el.tag).lower() == "item"]
        for node in nodes[:limit]:
            entry: dict[str, str] = {}
            for child in node:
                key = _strip_ns(child.tag).lower()
                if key in ("title", "link", "description", "pubdate", "date"):
                    entry[key] = (child.text or "").strip()
            if entry:
                items.append(entry)
    elif root_name == "feed":
        nodes = [el for el in root if _strip_ns(el.tag).lower() == "entry"]
        for node in nodes[:limit]:
            entry = {}
            for child in node:
                key = _strip_ns(child.tag).lower()
                if key in ("title", "summary", "updated", "published"):
                    entry[key] = (child.text or "").strip()
                elif key == "link" and "link" not in entry:
                    href = child.attrib.get("href") or (child.text or "").strip()
                    if href:
                        entry["link"] = href
            if entry:
                items.append(entry)
    else:
        return {"url": url, "error": f"Unsupported feed root: {root.tag}", "items": []}

    return {"url": url, "error": None, "items": items}


def inspect_local_path(raw_path: str) -> dict:
    path = Path(raw_path).expanduser().resolve()
    if not path.exists():
        return {"path": str(path), "error": "Path does not exist"}

    info: dict = {"path": str(path), "type": "dir" if path.is_dir() else "file"}

    if path.is_file():
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
            info["preview"] = text[:4000]
            info["truncated"] = len(text) > 4000
        except OSError as exc:
            info["error"] = str(exc)
        return info

    # Directory: check if it's a git repo and list recently modified files
    if (path / ".git").exists():
        try:
            log = subprocess.check_output(
                ["git", "-C", str(path), "log", "--since=48 hours ago", "--oneline", "-n", "20"],
                text=True,
                stderr=subprocess.DEVNULL,
                timeout=10,
            ).strip()
            info["recent_git_commits"] = log.splitlines() if log else []
        except (subprocess.SubprocessError, OSError):
            info["recent_git_commits"] = []

    files = sorted(
        (p for p in path.iterdir() if not p.name.startswith(".")),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )[:15]
    info["recent_entries"] = [
        {
            "name": p.name,
            "is_dir": p.is_dir(),
            "modified": datetime.fromtimestamp(p.stat().st_mtime, tz=timezone.utc).isoformat(),
        }
        for p in files
    ]
    return info


def main() -> int:
    if not CONFIG_PATH.exists():
        print(f"Config not found: {CONFIG_PATH}", file=sys.stderr)
        return 1

    cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    user_sources = cfg.get("user_sources", {})

    snapshot = {
        "fetched_at_utc": datetime.now(timezone.utc).isoformat(),
        "report": cfg.get("report", {}),
        "topics": user_sources.get("topics", []),
        "urls": user_sources.get("urls", []),
        "feeds": [],
        "local_paths": [],
        "agent_discovery": cfg.get("agent_discovery", {}),
    }

    for feed in user_sources.get("feeds", []):
        url = feed["url"] if isinstance(feed, dict) else str(feed)
        name = feed.get("name", url) if isinstance(feed, dict) else url
        category = feed.get("category", "General") if isinstance(feed, dict) else "General"
        result = fetch_feed(url)
        result["name"] = name
        result["category"] = category
        snapshot["feeds"].append(result)

    for entry in user_sources.get("local_paths", []):
        raw_path = entry["path"] if isinstance(entry, dict) else str(entry)
        label = entry.get("name", raw_path) if isinstance(entry, dict) else raw_path
        result = inspect_local_path(raw_path)
        result["name"] = label
        snapshot["local_paths"].append(result)

    print(json.dumps(snapshot, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
