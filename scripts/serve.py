#!/usr/bin/env python3
"""Lightweight local HTTP server for hosting generated daily HTML reports.

Supports:
  - GET /health JSON endpoint for Docker/Coolify healthchecks
  - Optional --watch mode to auto-rebuild static HTML whenever data/reports/*.json changes
"""

from __future__ import annotations

import argparse
import functools
import json
import os
import signal
import sys
import threading
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import BinaryIO
from urllib.parse import unquote, urlsplit

from build_site import build_site
from common import CONFIG_PATH, DEFAULT_PORT, REPORT_DATA_DIR, SITE_DIR


class StaticSiteHandler(SimpleHTTPRequestHandler):
    """Static file handler with /health, no-cache headers, no listings, and no dotfiles."""

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        super().end_headers()

    def _clean_path(self) -> str:
        return unquote(urlsplit(self.path).path)

    def _has_hidden_segment(self) -> bool:
        return any(segment.startswith(".") for segment in self._clean_path().split("/") if segment)

    def _serve_health(self, *, send_body: bool) -> None:
        reports_dir = Path(self.directory) / "reports"
        count = sum(1 for _ in reports_dir.glob("*.html")) if reports_dir.is_dir() else 0
        payload = json.dumps({"ok": True, "reports": count}).encode("utf-8")
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        if send_body:
            self.wfile.write(payload)

    def do_GET(self) -> None:
        if self._clean_path() == "/health":
            self._serve_health(send_body=True)
            return
        super().do_GET()

    def do_HEAD(self) -> None:
        if self._clean_path() == "/health":
            self._serve_health(send_body=False)
            return
        super().do_HEAD()

    def send_head(self) -> BinaryIO | None:
        if self._has_hidden_segment():
            self.send_error(HTTPStatus.NOT_FOUND, "File not found")
            return None
        return super().send_head()

    def list_directory(self, path: str) -> None:
        self.send_error(HTTPStatus.FORBIDDEN, "Directory listing disabled")
        return None


def _snapshot_fingerprint(config_path: Path, data_dir: Path) -> tuple[tuple[str, int, int], ...]:
    entries: list[tuple[str, int, int]] = []
    for path in (config_path,):
        try:
            st = path.stat()
            entries.append((f"cfg:{path.name}", st.st_mtime_ns, st.st_size))
        except OSError:
            pass
    if data_dir.is_dir():
        for path in sorted(data_dir.glob("*.json")):
            try:
                st = path.stat()
                entries.append((path.name, st.st_mtime_ns, st.st_size))
            except OSError:
                continue
    return tuple(entries)


def start_watcher(
    *,
    config_path: Path,
    data_dir: Path,
    site_dir: Path,
    interval: float,
    stop_event: threading.Event,
) -> threading.Thread:
    """Build immediately, then poll `data_dir` and rebuild atomically on changes."""
    last_fp = _snapshot_fingerprint(config_path, data_dir)
    reports = build_site(config_path=config_path, data_dir=data_dir, site_dir=site_dir)
    print(f"Initial site build complete ({len(reports)} report(s)).", flush=True)

    def _loop() -> None:
        nonlocal last_fp
        while not stop_event.wait(interval):
            fp = _snapshot_fingerprint(config_path, data_dir)
            if fp == last_fp:
                continue
            try:
                rebuilt = build_site(config_path=config_path, data_dir=data_dir, site_dir=site_dir)
                last_fp = fp
                print(f"Rebuilt site ({len(rebuilt)} report(s)).", flush=True)
            except (FileNotFoundError, ValueError, OSError) as exc:
                print(f"Auto-rebuild skipped due to error: {exc}", file=sys.stderr, flush=True)

    thread = threading.Thread(target=_loop, name="site-watcher", daemon=True)
    thread.start()
    return thread


def create_server(host: str, port: int, site_dir: Path = SITE_DIR) -> ThreadingHTTPServer:
    if not site_dir.is_dir():
        raise FileNotFoundError(f"Site directory not found: {site_dir}")
    handler = functools.partial(StaticSiteHandler, directory=str(site_dir))
    return ThreadingHTTPServer((host, port), handler)


def main() -> int:
    default_host = os.environ.get("HOST", "127.0.0.1")
    default_port = int(os.environ.get("PORT", str(DEFAULT_PORT)))

    parser = argparse.ArgumentParser(description="Serve daily HTML reports locally.")
    parser.add_argument("--host", default=default_host, help="Bind address (use 0.0.0.0 for Docker/LAN)")
    parser.add_argument("--port", type=int, default=default_port, help=f"Port to listen on (default: {default_port})")
    parser.add_argument("--dir", type=Path, default=SITE_DIR, help="Site directory to serve")
    parser.add_argument("--config", type=Path, default=CONFIG_PATH, help="Path to sources.json (used with --watch)")
    parser.add_argument("--data-dir", type=Path, default=REPORT_DATA_DIR, help="JSON report directory (used with --watch)")
    parser.add_argument(
        "--watch",
        action="store_true",
        help="Build site on startup and automatically rebuild when JSON reports change",
    )
    parser.add_argument(
        "--watch-interval",
        type=float,
        default=10.0,
        help="Seconds between data directory polls in --watch mode (default: 10)",
    )
    args = parser.parse_args()

    stop_event = threading.Event()
    watcher: threading.Thread | None = None
    if args.watch:
        try:
            watcher = start_watcher(
                config_path=args.config,
                data_dir=args.data_dir,
                site_dir=args.dir,
                interval=max(0.5, args.watch_interval),
                stop_event=stop_event,
            )
        except (FileNotFoundError, ValueError, OSError) as exc:
            print(f"Startup build failed: {exc}", file=sys.stderr)
            return 1

    try:
        server = create_server(args.host, args.port, site_dir=args.dir)
    except FileNotFoundError as exc:
        stop_event.set()
        print(str(exc), file=sys.stderr)
        return 1

    def _handle_sigterm(_signum: int, _frame: object) -> None:
        stop_event.set()
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, _handle_sigterm)

    print(f"Serving {args.dir} at http://{args.host}:{args.port}/", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down.")
    finally:
        stop_event.set()
        server.server_close()
        if watcher is not None:
            watcher.join(timeout=2)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
