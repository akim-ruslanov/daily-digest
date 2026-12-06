from __future__ import annotations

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
    def test_serves_static_files_blocks_listings_and_dotfiles(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            site_dir = Path(td)
            (site_dir / "index.html").write_text("<h1>OK</h1>", encoding="utf-8")
            reports_dir = site_dir / "reports"
            reports_dir.mkdir()
            (reports_dir / ".gitkeep").write_text("", encoding="utf-8")

            server = serve.create_server("127.0.0.1", 0, site_dir=site_dir)
            port = server.server_address[1]
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                base = f"http://127.0.0.1:{port}"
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


if __name__ == "__main__":
    unittest.main()
