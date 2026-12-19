from __future__ import annotations

import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import serve  # noqa: E402


class TestServe(unittest.TestCase):
    def test_serves_spa_api_health_live_hot_drop_and_security_guards(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            cfg = root / "sources.json"
            data_dir = root / "data" / "reports"
            site_dir = root / "site"
            data_dir.mkdir(parents=True)
            (site_dir / "assets").mkdir(parents=True)

            cfg.write_text(
                json.dumps({"report": {"title": "Daily Briefing", "timezone": "UTC"}}),
                encoding="utf-8",
            )
            (site_dir / "index.html").write_text("<title>Daily Briefing</title><div id='root'></div>", encoding="utf-8")
            (site_dir / "assets" / "app.js").write_text("console.log('ok');", encoding="utf-8")
            (site_dir / ".secret").write_text("hidden", encoding="utf-8")

            server = serve.create_server(
                "127.0.0.1",
                0,
                site_dir=site_dir,
                config_path=cfg,
                data_dir=data_dir,
            )
            port = server.server_address[1]
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                base = f"http://127.0.0.1:{port}"

                # Health starts at 0 reports
                with urllib.request.urlopen(f"{base}/health") as resp:
                    self.assertEqual(resp.status, 200)
                    self.assertEqual(json.loads(resp.read().decode("utf-8")), {"ok": True, "reports": 0})

                head_req = urllib.request.Request(f"{base}/health", method="HEAD")
                with urllib.request.urlopen(head_req) as resp:
                    self.assertEqual(resp.status, 200)
                    self.assertEqual(resp.read(), b"")

                # Static root + cache headers
                with urllib.request.urlopen(f"{base}/") as resp:
                    self.assertEqual(resp.status, 200)
                    self.assertEqual(resp.headers.get("Cache-Control"), "no-cache")
                    self.assertEqual(resp.headers.get("X-Content-Type-Options"), "nosniff")
                    self.assertIn(b"Daily Briefing", resp.read())

                # Hashed assets get immutable cache headers
                with urllib.request.urlopen(f"{base}/assets/app.js") as resp:
                    self.assertEqual(resp.status, 200)
                    self.assertIn("immutable", resp.headers.get("Cache-Control", ""))

                # SPA deep links fall back to index.html (both clean and legacy .html URLs)
                for route in ("/daily", "/one-offs", "/latest", "/reports/2026-12-19", "/reports/2026-12-19.html"):
                    with urllib.request.urlopen(f"{base}{route}") as resp:
                        self.assertEqual(resp.status, 200)
                        self.assertIn(b"<div id='root'>", resp.read())

                # Nested unknown paths under /reports/ do not trigger SPA fallback
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(f"{base}/reports/nested/missing.png")
                self.assertEqual(ctx.exception.code, 404)

                # Directory listing blocked (403) and dotfiles blocked (404)
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(f"{base}/assets/")
                self.assertEqual(ctx.exception.code, 403)

                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(f"{base}/.secret")
                self.assertEqual(ctx.exception.code, 404)

                # Hot-drop a new Markdown report and confirm immediate visibility via /api/reports & /health
                (data_dir / "2026-12-19.md").write_text(
                    "---\ndate: 2026-12-19\nsummary: \"Live morning briefing.\"\n---\n\n## Markets\nAll green.\n",
                    encoding="utf-8",
                )

                with urllib.request.urlopen(f"{base}/health") as resp:
                    self.assertEqual(json.loads(resp.read().decode("utf-8")), {"ok": True, "reports": 1})

                with urllib.request.urlopen(f"{base}/api/reports") as resp:
                    listing = json.loads(resp.read().decode("utf-8"))
                    self.assertEqual(listing["counts"], {"total": 1, "daily": 1, "one_off": 0})
                    self.assertEqual(listing["latest_stem"], "2026-12-19")
                    self.assertEqual(listing["reports"][0]["format"], "markdown")

                with urllib.request.urlopen(f"{base}/api/reports/2026-12-19") as resp:
                    detail = json.loads(resp.read().decode("utf-8"))
                    self.assertEqual(detail["summary"], "Live morning briefing.")
                    self.assertIn("All green.", detail["markdown"])

                # Unknown report -> 404, invalid stem -> 400
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(f"{base}/api/reports/2026-12-20")
                self.assertEqual(ctx.exception.code, 404)

                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(f"{base}/api/reports/not-a-date")
                self.assertEqual(ctx.exception.code, 400)
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=5)


if __name__ == "__main__":
    unittest.main()
