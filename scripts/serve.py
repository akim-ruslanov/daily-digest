#!/usr/bin/env python3
"""Lightweight HTTP server for the daily-report SPA and live /api/reports JSON API.

Supports:
  - GET /health               -> {"ok": true, "reports": <count>}
  - GET /api/reports          -> live mtime-cached list of .md and .json reports
  - GET /api/reports/<stem>   -> full report payload (markdown body or legacy JSON)
  - Static SPA assets from site/ with history fallback for deep links

Zero external dependencies (Python 3 stdlib only).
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

from common import CONFIG_PATH, DEFAULT_PORT, REPORT_DATA_DIR, SITE_DIR, now_in_tz, parse_report_stem
from reports_store import ReportCache

_SPA_FALLBACK_ROUTES = frozenset({"/daily", "/one-offs", "/latest", "/daily.html", "/one-offs.html", "/latest.html"})


class ReportAppHandler(SimpleHTTPRequestHandler):
    """Serves the compiled SPA from `site/` plus live `/api/*` endpoints backed by `ReportCache`."""

    report_cache: ReportCache

    def end_headers(self) -> None:
        if self._clean_path().startswith("/assets/"):
            self.send_header("Cache-Control", "public, max-age=31536000, immutable")
        else:
            self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        super().end_headers()

    def _clean_path(self) -> str:
        return unquote(urlsplit(self.path).path)

    def _has_hidden_segment(self) -> bool:
        return any(segment.startswith(".") for segment in self._clean_path().split("/") if segment)

    def _send_json(self, status: HTTPStatus, data: object, *, send_body: bool = True) -> None:
        payload = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        if send_body:
            self.wfile.write(payload)

    def _serve_health(self, *, send_body: bool) -> None:
        try:
            _, reports = self.report_cache.get_snapshot()
            count = len(reports)
        except (FileNotFoundError, ValueError, OSError):
            count = 0
        self._send_json(HTTPStatus.OK, {"ok": True, "reports": count}, send_body=send_body)

    def _serve_reports_list(self, *, send_body: bool) -> None:
        try:
            cfg, reports = self.report_cache.get_snapshot()
        except (FileNotFoundError, ValueError, OSError) as exc:
            self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)}, send_body=send_body)
            return

        daily_reports = [r for r in reports if r.kind == "daily"]
        one_off_reports = [r for r in reports if r.kind == "one-off"]
        latest_stem = daily_reports[0].stem if daily_reports else (reports[0].stem if reports else None)

        self._send_json(
            HTTPStatus.OK,
            {
                "config": {"title": cfg.report.title, "timezone": cfg.report.timezone},
                "updated_at": now_in_tz(cfg.report.timezone).strftime("%Y-%m-%d %H:%M %Z"),
                "counts": {
                    "total": len(reports),
                    "daily": len(daily_reports),
                    "one_off": len(one_off_reports),
                },
                "latest_stem": latest_stem,
                "reports": [r.to_summary_dict() for r in reports],
            },
            send_body=send_body,
        )

    def _serve_report_detail(self, raw_stem: str, *, send_body: bool) -> None:
        stem = raw_stem[:-5] if raw_stem.endswith(".html") else raw_stem
        try:
            parse_report_stem(stem)
        except ValueError:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": f"Invalid report identifier: {raw_stem}"}, send_body=send_body)
            return

        try:
            report = self.report_cache.get_report(stem)
        except (FileNotFoundError, ValueError, OSError) as exc:
            self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)}, send_body=send_body)
            return

        if report is None:
            self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Report not found: {stem}"}, send_body=send_body)
            return

        self._send_json(HTTPStatus.OK, report.to_detail_dict(), send_body=send_body)

    def _is_spa_route(self, clean_path: str) -> bool:
        if clean_path in _SPA_FALLBACK_ROUTES:
            return True
        # Only match single-segment /reports/<stem> (and legacy /reports/<stem>.html)
        if clean_path.startswith("/reports/") and clean_path.count("/") == 2 and not clean_path.endswith("/"):
            return True
        return False

    def _handle_request(self, *, send_body: bool) -> None:
        clean = self._clean_path()
        if clean == "/health":
            self._serve_health(send_body=send_body)
            return
        if clean == "/api/reports":
            self._serve_reports_list(send_body=send_body)
            return
        if clean.startswith("/api/reports/"):
            raw_stem = clean[len("/api/reports/") :].strip("/")
            if "/" in raw_stem or not raw_stem:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid report path"}, send_body=send_body)
                return
            self._serve_report_detail(raw_stem, send_body=send_body)
            return

        if send_body:
            super().do_GET()
        else:
            super().do_HEAD()

    def do_GET(self) -> None:
        self._handle_request(send_body=True)

    def do_HEAD(self) -> None:
        self._handle_request(send_body=False)

    def send_head(self) -> BinaryIO | None:
        if self._has_hidden_segment():
            self.send_error(HTTPStatus.NOT_FOUND, "File not found")
            return None

        clean = self._clean_path()
        target_path = Path(self.translate_path(self.path))
        if not target_path.exists() and self._is_spa_route(clean):
            index_path = Path(self.directory) / "index.html"
            if index_path.is_file():
                self.path = "/index.html"
                return super().send_head()

        return super().send_head()

    def list_directory(self, path: str) -> None:
        self.send_error(HTTPStatus.FORBIDDEN, "Directory listing disabled")
        return None


def create_server(
    host: str,
    port: int,
    *,
    site_dir: Path = SITE_DIR,
    config_path: Path = CONFIG_PATH,
    data_dir: Path = REPORT_DATA_DIR,
) -> ThreadingHTTPServer:
    if not site_dir.is_dir():
        raise FileNotFoundError(f"Site directory not found: {site_dir}")

    cache = ReportCache(config_path=config_path, data_dir=data_dir)

    class BoundHandler(ReportAppHandler):
        report_cache = cache

    handler = functools.partial(BoundHandler, directory=str(site_dir))
    return ThreadingHTTPServer((host, port), handler)


def main() -> int:
    default_host = os.environ.get("HOST", "127.0.0.1")
    default_port = int(os.environ.get("PORT", str(DEFAULT_PORT)))

    parser = argparse.ArgumentParser(description="Serve daily-report SPA and live /api/reports API.")
    parser.add_argument("--host", default=default_host, help="Bind address (use 0.0.0.0 for Docker/LAN)")
    parser.add_argument("--port", type=int, default=default_port, help=f"Port to listen on (default: {default_port})")
    parser.add_argument("--dir", type=Path, default=SITE_DIR, help="Built SPA directory to serve")
    parser.add_argument("--config", type=Path, default=CONFIG_PATH, help="Path to sources.json")
    parser.add_argument("--data-dir", type=Path, default=REPORT_DATA_DIR, help="Report directory (.md and .json)")
    parser.add_argument(
        "--watch",
        action="store_true",
        help="Accepted for compatibility; /api/reports already serves live updates from --data-dir.",
    )
    parser.add_argument(
        "--watch-interval",
        type=float,
        default=10.0,
        help="Deprecated compatibility flag (live reads are instant).",
    )
    args = parser.parse_args()

    try:
        server = create_server(
            args.host,
            args.port,
            site_dir=args.dir,
            config_path=args.config,
            data_dir=args.data_dir,
        )
    except FileNotFoundError as exc:
        print(str(exc), file=sys.stderr)
        return 1

    def _handle_sigterm(_signum: int, _frame: object) -> None:
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, _handle_sigterm)

    print(
        f"Serving SPA from {args.dir} with live reports from {args.data_dir} at http://{args.host}:{args.port}/",
        flush=True,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
