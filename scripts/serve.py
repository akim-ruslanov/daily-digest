#!/usr/bin/env python3
"""Lightweight local HTTP server for hosting generated daily HTML reports."""

from __future__ import annotations

import argparse
import functools
import signal
import sys
import threading
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import BinaryIO
from urllib.parse import unquote, urlsplit

from common import SITE_DIR


class StaticSiteHandler(SimpleHTTPRequestHandler):
    """Static file handler with no-cache headers, no directory listings, and no dotfiles."""

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        super().end_headers()

    def _has_hidden_segment(self) -> bool:
        clean_path = unquote(urlsplit(self.path).path)
        return any(segment.startswith(".") for segment in clean_path.split("/") if segment)

    def send_head(self) -> BinaryIO | None:
        if self._has_hidden_segment():
            self.send_error(HTTPStatus.NOT_FOUND, "File not found")
            return None
        return super().send_head()

    def list_directory(self, path: str) -> None:
        self.send_error(HTTPStatus.FORBIDDEN, "Directory listing disabled")
        return None


def create_server(host: str, port: int, site_dir: Path = SITE_DIR) -> ThreadingHTTPServer:
    if not site_dir.is_dir():
        raise FileNotFoundError(f"Site directory not found: {site_dir}")
    handler = functools.partial(StaticSiteHandler, directory=str(site_dir))
    return ThreadingHTTPServer((host, port), handler)


def main() -> int:
    parser = argparse.ArgumentParser(description="Serve daily HTML reports locally.")
    parser.add_argument("--host", default="127.0.0.1", help="Bind address (use 0.0.0.0 for LAN)")
    parser.add_argument("--port", type=int, default=8787, help="Port to listen on (default: 8787)")
    parser.add_argument("--dir", type=Path, default=SITE_DIR, help="Directory to serve")
    args = parser.parse_args()

    try:
        server = create_server(args.host, args.port, site_dir=args.dir)
    except FileNotFoundError as exc:
        print(str(exc), file=sys.stderr)
        return 1

    def _handle_sigterm(_signum: int, _frame: object) -> None:
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, _handle_sigterm)

    print(f"Serving {args.dir} at http://{args.host}:{args.port}/", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
