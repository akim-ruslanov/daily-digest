#!/usr/bin/env python3
"""Swappable, stdlib-only synthesis backends (local CLI agents & direct REST APIs).

This module knows nothing about feeds, snapshots, or report rendering.
Every backend accepts `(system_prompt, user_prompt)` and returns raw text.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Protocol

DEFAULT_GEMINI_MODEL = "gemini-2.5-pro"
DEFAULT_OPENAI_MODEL = "gpt-4.1"
DEFAULT_OPENAI_BASE_URL = "https://api.openai.com/v1"
GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta"

_OUTER_FENCE_RE = re.compile(
    r"(?:^|\n)(`{3,})(?:markdown|md)?\s*\n(---\n[\s\S]*)\n\1\s*$",
    re.IGNORECASE,
)
_FRONTMATTER_START_RE = re.compile(r"(?:^|\n)(---\n[\s\S]+?\n---\n[\s\S]*)$")


@dataclass(frozen=True)
class GenerationResult:
    text: str
    backend: str
    model: str


class SynthesisBackend(Protocol):
    name: str

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        allow_web_search: bool = True,
        timeout: int = 300,
    ) -> GenerationResult: ...


def extract_markdown(raw_text: str) -> str:
    """Strip accidental outer markdown fences or prose preamble before YAML frontmatter."""
    text = raw_text.replace("\r\n", "\n").strip()
    if not text:
        return ""

    if not text.startswith("---\n"):
        fence_match = _OUTER_FENCE_RE.search(text)
        if fence_match:
            text = fence_match.group(2).strip()
        else:
            fm_match = _FRONTMATTER_START_RE.search(text)
            if fm_match:
                text = fm_match.group(1).strip()

    return text + "\n"


def _post_json(
    url: str,
    payload: dict[str, Any],
    *,
    headers: dict[str, str],
    timeout: int,
) -> dict[str, Any]:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req_headers = {"Content-Type": "application/json", **headers}
    req = urllib.request.Request(url, data=body, headers=req_headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")[:500]
        raise RuntimeError(f"HTTP {exc.code} from {url}: {err_body}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise RuntimeError(f"Request to {url} failed: {exc}") from exc

    parsed = json.loads(raw)
    if not isinstance(parsed, dict):
        raise RuntimeError(f"Unexpected non-object JSON response from {url}")
    return parsed


class AgyCliBackend:
    """Runs local Antigravity CLI (`agy`) non-interactively."""

    name = "agy_cli"

    def __init__(
        self,
        *,
        model: str = "",
        mode: str = "",
        unattended: bool | None = None,
        binary: str = "",
    ) -> None:
        self.model = model or os.environ.get("AGY_MODEL", "").strip()
        self.mode = mode or os.environ.get("AGY_MODE", "").strip()
        self.unattended = (
            unattended
            if unattended is not None
            else os.environ.get("AGY_UNATTENDED", "0").strip() == "1"
        )
        self.binary = binary or os.environ.get("AGY_BIN", "agy").strip() or "agy"

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        allow_web_search: bool = True,
        timeout: int = 600,
    ) -> GenerationResult:
        search_note = (
            "You may use web search for market catalysts, failed URLs, and configured agent discovery, "
            "but do NOT write or modify any files and do NOT run shell commands—return ONLY the final "
            "Markdown document (starting with `---`)."
            if allow_web_search
            else "Do NOT use web search, write files, or run shell commands—synthesize strictly from the "
            "provided snapshot and return ONLY the final Markdown document (starting with `---`)."
        )
        combined_prompt = f"{system_prompt}\n\n{search_note}\n\n{user_prompt}"

        cmd = [
            self.binary,
            "-p",
            combined_prompt,
            "--disable-slash-commands",
            "--output-format",
            "text",
            "--print-timeout",
            f"{max(10, int(timeout))}s",
        ]
        if self.model:
            cmd.extend(["--model", self.model])
        if self.mode:
            cmd.extend(["--mode", self.mode])
        if self.unattended:
            cmd.append("--dangerously-skip-permissions")

        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout + 30,
            check=False,
        )
        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout).strip()[:800]
            raise RuntimeError(f"agy_cli exited with code {proc.returncode}: {err}")

        output = proc.stdout.strip()
        if not output:
            raise RuntimeError("agy_cli returned empty output")
        return GenerationResult(
            text=output,
            backend=self.name,
            model=self.model or "default",
        )


class GeminiApiBackend:
    """Direct Gemini REST API backend (supports optional native Google Search grounding)."""

    name = "gemini_api"

    def __init__(
        self,
        *,
        model: str = "",
        api_key_env: str = "GEMINI_API_KEY",
        base_url: str = GEMINI_API_BASE,
    ) -> None:
        self.model = model or os.environ.get("GEMINI_MODEL", "").strip() or DEFAULT_GEMINI_MODEL
        self.api_key_env = api_key_env or "GEMINI_API_KEY"
        self.base_url = (base_url or GEMINI_API_BASE).rstrip("/")

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        allow_web_search: bool = True,
        timeout: int = 180,
    ) -> GenerationResult:
        api_key = os.environ.get(self.api_key_env, "").strip()
        if not api_key:
            raise RuntimeError(f"Missing API key in environment variable '{self.api_key_env}'")

        url = f"{self.base_url}/models/{self.model}:generateContent"
        payload: dict[str, Any] = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
        }
        if allow_web_search:
            payload["tools"] = [{"google_search": {}}]

        resp = _post_json(url, payload, headers={"x-goog-api-key": api_key}, timeout=timeout)
        candidates = resp.get("candidates") or []
        if not candidates or not isinstance(candidates[0], dict):
            raise RuntimeError(f"gemini_api returned no candidates: {json.dumps(resp)[:400]}")

        parts = ((candidates[0].get("content") or {}).get("parts")) or []
        text = "".join(
            str(part.get("text") or "")
            for part in parts
            if isinstance(part, dict) and part.get("text")
        ).strip()
        if not text:
            raise RuntimeError("gemini_api returned empty candidate text")

        return GenerationResult(text=text, backend=self.name, model=self.model)


class OpenAICompatBackend:
    """OpenAI-compatible Chat Completions REST backend (OpenAI, OpenRouter, Ollama, LiteLLM)."""

    name = "openai_compat"

    def __init__(
        self,
        *,
        model: str = "",
        base_url: str = "",
        api_key_env: str = "OPENAI_API_KEY",
    ) -> None:
        self.model = model or os.environ.get("OPENAI_MODEL", "").strip() or DEFAULT_OPENAI_MODEL
        self.base_url = (
            base_url
            or os.environ.get("OPENAI_BASE_URL", "").strip()
            or DEFAULT_OPENAI_BASE_URL
        ).rstrip("/")
        self.api_key_env = api_key_env

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        allow_web_search: bool = True,
        timeout: int = 180,
    ) -> GenerationResult:
        headers: dict[str, str] = {}
        if self.api_key_env and self.api_key_env.lower() != "none":
            api_key = os.environ.get(self.api_key_env, "").strip()
            if not api_key:
                raise RuntimeError(f"Missing API key in environment variable '{self.api_key_env}'")
            headers["Authorization"] = f"Bearer {api_key}"

        url = f"{self.base_url}/chat/completions"
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        resp = _post_json(url, payload, headers=headers, timeout=timeout)
        choices = resp.get("choices") or []
        if not choices or not isinstance(choices[0], dict):
            raise RuntimeError(f"openai_compat returned no choices: {json.dumps(resp)[:400]}")

        msg = choices[0].get("message") or {}
        content = msg.get("content")
        if isinstance(content, list):
            text = "".join(
                str(part.get("text") or "")
                for part in content
                if isinstance(part, dict)
            ).strip()
        else:
            text = str(content or "").strip()

        if not text:
            raise RuntimeError("openai_compat returned empty message content")

        return GenerationResult(
            text=text,
            backend=self.name,
            model=str(resp.get("model") or self.model),
        )


def create_backend(
    name: str,
    *,
    model: str = "",
    base_url: str = "",
    api_key_env: str = "",
    unattended: bool | None = None,
) -> SynthesisBackend:
    normalized = name.strip().lower()
    if normalized in ("agy", "agy_cli"):
        return AgyCliBackend(model=model, unattended=unattended)
    if normalized in ("gemini", "gemini_api"):
        return GeminiApiBackend(
            model=model,
            api_key_env=api_key_env or "GEMINI_API_KEY",
            base_url=base_url or GEMINI_API_BASE,
        )
    if normalized in ("openai", "openai_compat"):
        return OpenAICompatBackend(
            model=model,
            base_url=base_url,
            api_key_env=api_key_env if api_key_env != "" else "OPENAI_API_KEY",
        )
    raise ValueError(
        f"Unsupported backend {name!r} (expected 'agy_cli', 'gemini_api', or 'openai_compat')"
    )
