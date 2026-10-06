"""Gemini REST adapter for the LLMGateway ModelClient seam.

Minimal surface: generateContent + usageMetadata -> {"text", "usage"}.
Only the caller's message text leaves the boundary — the gateway meters
the spend; this client never touches files/documents.
"""

from __future__ import annotations

import httpx

_ENDPOINT = (
    "https://generativelanguage.googleapis.com/v1beta/models/"
    "{model}:generateContent"
)


class GeminiClient:
    """ModelClient for Gemini's generateContent REST API."""

    def __init__(self, api_key: str, timeout: float = 30.0) -> None:
        self._key = api_key
        self._timeout = timeout

    def complete(
        self, model: str, messages: list[dict], **kwargs: object
    ) -> dict:
        # map generic [{role, content}] -> Gemini contents/parts
        contents = [
            {
                "role": "user" if m.get("role") == "user" else "model",
                "parts": [{"text": m.get("content", "")}],
            }
            for m in messages
        ]
        body: dict = {"contents": contents}
        gen_config: dict = {}
        if kwargs.get("json_mode"):
            gen_config["responseMimeType"] = "application/json"
        if kwargs.get("max_output_tokens"):
            # the provider enforces the same bound the gateway priced
            gen_config["maxOutputTokens"] = int(kwargs["max_output_tokens"])
        if gen_config:
            body["generationConfig"] = gen_config
        resp = httpx.post(
            _ENDPOINT.format(model=model),
            params={"key": self._key},
            json=body,
            timeout=self._timeout,
        )
        resp.raise_for_status()
        data = resp.json()
        text = "".join(
            part.get("text", "")
            for cand in data.get("candidates", [])
            for part in cand.get("content", {}).get("parts", [])
        )
        usage = data.get("usageMetadata", {})
        return {
            "text": text,
            "usage": {"total_tokens": usage.get("totalTokenCount")},
        }
