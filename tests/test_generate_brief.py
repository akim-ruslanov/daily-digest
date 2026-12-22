from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import generate_brief  # noqa: E402
import llm_backends  # noqa: E402


class TestLlmBackendsAndGenerateBrief(unittest.TestCase):
    def test_extract_markdown_strips_outer_fence_and_preamble(self) -> None:
        wrapped = (
            "Here is your report:\n"
            "```markdown\n"
            "---\ndate: 2026-12-21\n---\n\n"
            "## News\n```vega-lite\n{\"mark\": \"bar\"}\n```\n"
            "```\n"
        )
        self.assertEqual(
            llm_backends.extract_markdown(wrapped),
            "---\ndate: 2026-12-21\n---\n\n## News\n```vega-lite\n{\"mark\": \"bar\"}\n```\n",
        )

        preamble = "Sure, generated below:\n---\ndate: 2026-12-21\n---\n\nBody text."
        self.assertEqual(
            llm_backends.extract_markdown(preamble),
            "---\ndate: 2026-12-21\n---\n\nBody text.\n",
        )

    def test_agy_cli_backend_invokes_subprocess_without_shell(self) -> None:
        backend = llm_backends.AgyCliBackend(model="pro", unattended=True, binary="agy")
        fake_proc = subprocess.CompletedProcess(
            args=["agy"],
            returncode=0,
            stdout="---\ndate: 2026-12-21\n---\n\n## Markets\nOK\n",
            stderr="",
        )
        with mock.patch("subprocess.run", return_value=fake_proc) as run_mock:
            res = backend.generate("SYS", "USER", allow_web_search=False, timeout=120)

        self.assertEqual(res.backend, "agy_cli")
        self.assertEqual(res.model, "pro")
        self.assertIn("## Markets", res.text)
        called_cmd = run_mock.call_args[0][0]
        self.assertEqual(called_cmd[0], "agy")
        self.assertIn("--disable-slash-commands", called_cmd)
        self.assertIn("--dangerously-skip-permissions", called_cmd)
        self.assertIn("--model", called_cmd)
        self.assertIn("pro", called_cmd)

    def test_gemini_api_backend_posts_with_header_key_and_grounding(self) -> None:
        backend = llm_backends.GeminiApiBackend(model="gemini-2.5-pro", api_key_env="TEST_GEMINI_KEY")
        fake_resp = {
            "candidates": [
                {"content": {"parts": [{"text": "---\ndate: 2026-12-21\n---\n\n## AI\nHi\n"}]}}
            ]
        }
        with (
            mock.patch.dict(os.environ, {"TEST_GEMINI_KEY": "secret-123"}, clear=False),
            mock.patch.object(llm_backends, "_post_json", return_value=fake_resp) as post_mock,
        ):
            res = backend.generate("SYS", "USER", allow_web_search=True, timeout=60)

        self.assertEqual(res.backend, "gemini_api")
        self.assertEqual(res.model, "gemini-2.5-pro")
        self.assertIn("## AI", res.text)
        url, payload = post_mock.call_args[0]
        headers = post_mock.call_args[1]["headers"]
        self.assertTrue(url.endswith("/models/gemini-2.5-pro:generateContent"))
        self.assertNotIn("secret-123", url)
        self.assertEqual(headers["x-goog-api-key"], "secret-123")
        self.assertEqual(payload["tools"], [{"google_search": {}}])

    def test_openai_compat_backend_supports_custom_base_url_and_no_key(self) -> None:
        backend = llm_backends.OpenAICompatBackend(
            model="qwen2.5:32b",
            base_url="http://127.0.0.1:11434/v1",
            api_key_env="none",
        )
        fake_resp = {
            "model": "qwen2.5:32b",
            "choices": [{"message": {"content": "---\ndate: 2026-12-21\n---\n\nLocal brief."}}],
        }
        with mock.patch.object(llm_backends, "_post_json", return_value=fake_resp) as post_mock:
            res = backend.generate("SYS", "USER", allow_web_search=False, timeout=60)

        self.assertEqual(res.backend, "openai_compat")
        self.assertEqual(res.model, "qwen2.5:32b")
        url, payload = post_mock.call_args[0]
        headers = post_mock.call_args[1]["headers"]
        self.assertEqual(url, "http://127.0.0.1:11434/v1/chat/completions")
        self.assertNotIn("Authorization", headers)
        self.assertEqual(payload["messages"][0]["role"], "system")

    def test_generate_brief_stamps_generated_by_and_supports_repair_prompt(self) -> None:
        snapshot = {
            "today": "2026-12-21",
            "fetched_at": "2026-12-21T07:30:00-07:00",
            "report": {"title": "Daily Briefing", "max_items_per_section": 5},
            "topics": [{"name": "AI", "focus": "Agents"}],
            "stocks": [],
            "feeds": [],
            "urls": [],
            "local_paths": [],
            "agent_discovery": {"enabled": False},
        }
        fake_backend = mock.Mock()
        fake_backend.generate.return_value = llm_backends.GenerationResult(
            text="```markdown\n---\ndate: 2026-12-21\nkind: daily\nsummary: \"Crisp summary.\"\n---\n\n## AI\nDone.\n```",
            backend="gemini_api",
            model="gemini-2.5-pro",
        )
        with mock.patch.object(generate_brief, "create_backend", return_value=fake_backend):
            md, res = generate_brief.generate_brief(
                snapshot,
                backend_name="gemini_api",
                previous_draft="---\ndate: bad\n---\n",
                repair_error="Invalid ISO date",
            )

        self.assertEqual(res.backend, "gemini_api")
        self.assertIn('generated_by: "gemini_api (gemini-2.5-pro)"', md)
        self.assertTrue(md.startswith("---\n"))
        sent_user_prompt = fake_backend.generate.call_args[0][1]
        self.assertIn("Invalid ISO date", sent_user_prompt)

    def test_cli_reads_snapshot_and_writes_output_file(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            snap_path = root / "2026-12-21.json"
            out_path = root / ".2026-12-21.md.tmp"
            snap_path.write_text(
                json.dumps({"today": "2026-12-21", "agent_discovery": {"enabled": False}}),
                encoding="utf-8",
            )
            fake_result = llm_backends.GenerationResult(
                text="---\ndate: 2026-12-21\n---\n\n## News\nTest.\n",
                backend="agy_cli",
                model="default",
            )
            with (
                mock.patch.object(
                    generate_brief,
                    "generate_brief",
                    return_value=("---\ndate: 2026-12-21\ngenerated_by: \"agy_cli\"\n---\n\n## News\nTest.\n", fake_result),
                ),
                mock.patch.object(
                    sys,
                    "argv",
                    ["generate_brief.py", "--snapshot", str(snap_path), "--out", str(out_path), "--backend", "agy_cli"],
                ),
            ):
                rc = generate_brief.main()

            self.assertEqual(rc, 0)
            self.assertTrue(out_path.is_file())
            self.assertIn('generated_by: "agy_cli"', out_path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
