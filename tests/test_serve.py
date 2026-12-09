from __future__ import annotations

import json
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import serve  # noqa: E402


class TestServe(unittest.TestCase):
    def test_serves_static_files_health_blocks_listings_and_dotfiles(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            site_dir = Path(td)
            (site_dir / "index.html").write_text("<h1>OK</h1>", encoding="utf-8")
            reports_dir = site_dir / "reports"
            reports_dir.mkdir()
            (reports_dir / ".gitkeep").write_text("", encoding="utf-8")
            (reports_dir / "2026-12-05.html").write_text("<h1>Report</h1>", encoding="utf-8")

            server = serve.create_server("127.0.0.1", 0, site_dir=site_dir)
            port = server.server_address[1]
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                base = f"http://127.0.0.1:{port}"
                with urllib.request.urlopen(f"{base}/health") as resp:
                    self.assertEqual(resp.status, 200)
                    body = json.loads(resp.read().decode("utf-8"))
                    self.assertEqual(body, {"ok": True, "reports": 1})

                head_req = urllib.request.Request(f"{base}/health", method="HEAD")
                with urllib.request.urlopen(head_req) as resp:
                    self.assertEqual(resp.status, 200)
                    self.assertEqual(resp.read(), b"")

                with urllib.request.urlopen(f"{base}/") as resp:
                    self.assertEqual(resp.status, 200)
                    self.assertEqual(resp.headers.get("Cache-Control"), "no-cache")
                    self.assertEqual(resp.headers.get("X-Content-Type-Options"), "nosniff")
                    self.assertIn(b"<h1>OK</h1>", resp.read())

                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(f"{base}/reports/")
                self.assertEqual(ctx.exception.code, 403)

                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(f"{base}/reports/.gitkeep")
                self.assertEqual(ctx.exception.code, 404)
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=5)

    def test_watcher_builds_initially_and_rebuilds_on_new_report_json(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            cfg = root / "sources.json"
            data_dir = root / "data" / "reports"
            site_dir = root / "site"
            data_dir.mkdir(parents=True)
            cfg.write_text(json.dumps({"report": {"title": "Daily Briefing", "timezone": "UTC"}}), encoding="utf-8")

            stop = threading.Event()
            watcher = serve.start_watcher(
                config_path=cfg,
                data_dir=data_dir,
                site_dir=site_dir,
                interval=0.1,
                stop_event=stop,
            )
            try:
                self.assertTrue((site_dir / "index.html").exists())
                self.assertIn("No Reports Yet", (site_dir / "index.html").read_text(encoding="utf-8"))

                # Drop a new report JSON and confirm auto-rebuild picks it up.
                (data_dir / "2026-12-06.json").write_text(
                    json.dumps(
                        {
                            "date": "2026-12-06",
                            "summary": "Fresh morning briefing.",
                            "executive_summary": ["Item 1"],
                            "sections": [],
                        }
                    ),
                    encoding="utf-8",
                )

                deadline = time.monotonic() + 3.0
                while time.monotonic() < deadline:
                    if (
                        (site_dir / "reports" / "2026-12-06.html").exists()
                        and "Fresh morning briefing." in (site_dir / "index.html").read_text(encoding="utf-8")
                    ):
                        break
                    time.sleep(0.05)

                self.assertTrue((site_dir / "reports" / "2026-12-06.html").exists())
                self.assertIn("Fresh morning briefing.", (site_dir / "index.html").read_text(encoding="utf-8"))
                self.assertIn("Fresh morning briefing.", (site_dir / "daily.html").read_text(encoding="utf-8"))
            finally:
                stop.set()
                watcher.join(timeout=2)


if __name__ == "__main__":
    unittest.main()
