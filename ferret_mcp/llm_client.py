"""Dual-provider LLM client — Anthropic + OpenAI-compatible (Ollama, vLLM, etc.)."""

from __future__ import annotations

import os
import time

_DEFAULT_TIMEOUT = 300
_MAX_RETRIES = 3


class LLMClient:
    """Thin wrapper that normalises Anthropic and OpenAI-compatible APIs.

    Uses streaming to keep connections alive (avoids idle TCP drops on WSL/proxies).
    Retries are handled manually (SDK retries disabled to avoid compounding).

    Configuration via environment variables:
        FERRET_LLM_PROVIDER  — "anthropic" (default) or "openai"
        FERRET_LLM_MODEL     — model name (default: claude-haiku-4-5-20251001 / qwen3:8b)
        FERRET_LLM_API_KEY   — API key (required for Anthropic; "ollama" for local)
        FERRET_LLM_BASE_URL  — base URL for OpenAI-compatible (default: http://localhost:11434/v1)
    """

    def __init__(self) -> None:
        self.provider = os.getenv("FERRET_LLM_PROVIDER", "anthropic")
        self.model = os.getenv("FERRET_LLM_MODEL") or self._default_model()
        self.api_key = os.getenv("FERRET_LLM_API_KEY", "")
        self.base_url = os.getenv(
            "FERRET_LLM_BASE_URL", "http://localhost:11434/v1"
        )
        self._client: object | None = None

    def _default_model(self) -> str:
        if self.provider == "anthropic":
            return "claude-haiku-4-5-20251001"
        return "qwen3:8b"

    def _ensure_client(self) -> None:
        if self._client is not None:
            return

        if self.provider == "anthropic":
            if not self.api_key:
                raise RuntimeError(
                    "FERRET_LLM_API_KEY is required when using the Anthropic provider. "
                    "Set it to your Anthropic API key, or switch to a local provider: "
                    "FERRET_LLM_PROVIDER=openai FERRET_LLM_BASE_URL=http://localhost:11434/v1"
                )
            import anthropic

            self._client = anthropic.Anthropic(
                api_key=self.api_key,
                timeout=_DEFAULT_TIMEOUT,
                max_retries=0,  # We handle retries manually in complete()
            )
        else:
            import openai

            self._client = openai.OpenAI(
                base_url=self.base_url,
                api_key=self.api_key or "ollama",
                timeout=_DEFAULT_TIMEOUT,
                max_retries=0,  # We handle retries manually in complete()
            )
            self._check_reachable()

    def _check_reachable(self) -> None:
        """Verify the OpenAI-compatible endpoint is reachable and looks correct."""
        import httpx

        # Hit /v1/models to verify it's actually an OpenAI-compatible API
        url = self.base_url.rstrip("/") + "/models"
        try:
            resp = httpx.get(url, timeout=5)
            resp.raise_for_status()
        except httpx.ConnectError as exc:
            raise ConnectionError(
                f"Cannot reach LLM server at {self.base_url}. "
                f"If using Ollama, start it with: ollama serve"
            ) from exc
        except httpx.TimeoutException as exc:
            raise ConnectionError(
                f"LLM server at {self.base_url} timed out."
            ) from exc
        except httpx.HTTPStatusError as exc:
            raise ConnectionError(
                f"LLM server at {self.base_url} returned HTTP {exc.response.status_code}. "
                f"Verify the URL is an OpenAI-compatible API endpoint."
            ) from exc

    def _stream_anthropic(
        self, system: str, user_message: str, max_tokens: int
    ) -> str:
        """Stream Anthropic response, collecting text chunks."""
        chunks: list[str] = []
        with self._client.messages.stream(
            model=self.model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": user_message}],
        ) as stream:
            for text in stream.text_stream:
                chunks.append(text)
        return "".join(chunks)

    def _stream_openai(
        self, system: str, user_message: str, max_tokens: int
    ) -> str:
        """Stream OpenAI-compatible response, collecting text chunks."""
        chunks: list[str] = []
        with self._client.chat.completions.create(
            model=self.model,
            max_tokens=max_tokens,
            stream=True,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user_message},
            ],
        ) as stream:
            for chunk in stream:
                if not chunk.choices:
                    continue
                delta = chunk.choices[0].delta.content
                if delta:
                    chunks.append(delta)
        return "".join(chunks)

    def complete(
        self,
        system: str,
        user_message: str,
        max_tokens: int = 16384,
    ) -> str:
        """Send a system + user message and return the assistant's text.

        Uses streaming to keep connections alive. Retries on failure.
        """
        self._ensure_client()

        last_err: Exception | None = None
        for attempt in range(_MAX_RETRIES + 1):
            try:
                if self.provider == "anthropic":
                    return self._stream_anthropic(system, user_message, max_tokens)
                return self._stream_openai(system, user_message, max_tokens)
            except Exception as exc:
                last_err = exc
                if attempt < _MAX_RETRIES:
                    time.sleep(2 ** attempt)
                    self._client = None
                    self._ensure_client()

        assert last_err is not None  # guaranteed by loop
        raise last_err
