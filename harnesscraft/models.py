"""Model adapters. One deliberately small interface: complete(messages, tools) -> assistant message."""
from __future__ import annotations

import copy
import json
import os
import urllib.error
import urllib.request
from typing import Any


class ModelError(RuntimeError):
    """A model request failed or returned an unusable response."""


class ScriptedModel:
    """Deterministic model for offline lessons and tests.

    Each item is an OpenAI-style assistant message. A response with ``tool_calls``
    continues the loop; a response with only ``content`` ends it.
    """

    def __init__(self, responses: list[dict[str, Any]]) -> None:
        self.responses = copy.deepcopy(responses)
        self.requests: list[dict[str, Any]] = []

    def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> dict[str, Any]:
        self.requests.append({"messages": copy.deepcopy(messages), "tools": copy.deepcopy(tools)})
        if not self.responses:
            raise ModelError("ScriptedModel ran out of responses")
        return copy.deepcopy(self.responses.pop(0))


class OpenAICompatibleModel:
    """Talk to any OpenAI-compatible ``/chat/completions`` endpoint.

    No SDK and no vendor lock-in: Ollama, llama.cpp, vLLM, LiteLLM and hosted
    gateways all speak this wire format. Set the API key through an environment
    variable or pass it explicitly; it is never written to a transcript.
    """

    def __init__(
        self,
        base_url: str | None = None,
        model: str | None = None,
        api_key: str | None = None,
        timeout: int = 180,
        temperature: float = 0.0,
    ) -> None:
        self.base_url = (base_url or os.environ.get("HARNESSCRAFT_BASE_URL") or "http://127.0.0.1:11434/v1").rstrip("/")
        self.model = model or os.environ.get("HARNESSCRAFT_MODEL") or "qwen2.5-coder:7b"
        self.api_key = api_key if api_key is not None else os.environ.get("HARNESSCRAFT_API_KEY", "")
        self.timeout = timeout
        self.temperature = temperature

    def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> dict[str, Any]:
        payload: dict[str, Any] = {"model": self.model, "messages": messages, "stream": False, "temperature": self.temperature}
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        headers = {"Content-Type": "application/json", "Accept": "application/json", "User-Agent": "harnesscraft/0.1.0"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        request = urllib.request.Request(f"{self.base_url}/chat/completions", data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                raw = response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            detail = exc.read(2000).decode("utf-8", errors="replace")
            raise ModelError(f"model endpoint returned HTTP {exc.code} — check HARNESSCRAFT_BASE_URL / model / key. {detail[:500]}") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise ModelError(f"could not reach the model endpoint at {self.base_url}: {exc}") from exc
        try:
            data = json.loads(raw)
            message = data["choices"][0]["message"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise ModelError(f"unexpected model response (expected OpenAI chat.completions format): {raw[:400]}") from exc
        if not isinstance(message, dict):
            raise ModelError("unexpected model response: assistant message is not an object")
        return message

