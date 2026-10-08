"""Gemini REST adapter for the LLMGateway ModelClient seam.

generateContent + usageMetadata -> {"text", "blocks", "tool_calls",
"usage"}. The simple text call the router uses is unchanged; the general
lane additionally needs full chat semantics — functionCall /
functionResponse parts, system instructions, tool config, and the
thoughtSignature echo Gemini 3.x requires on replayed tool calls (the
same wire contract langchain_google_genai implements, including the
DUMMY signature patched into active-loop calls that were synthesized
without one). Only message text and declared tool args leave the
boundary — the gateway meters the spend; this client never touches
files/documents.
"""

from __future__ import annotations

import json
import time

import httpx

_ENDPOINT = (
    "https://generativelanguage.googleapis.com/v1beta/models/"
    "{model}:generateContent"
)

# Stand-in signature for replayed functionCall parts inside the active
# loop that carry none (synthesized history, upstream errors). Gemini 3.x
# rejects unsigned active calls — the API treats the dummy as opaque
# thought data. Same byte string langchain_google_genai injects.
_DUMMY_THOUGHT_SIGNATURE_B64 = (
    "ErQCCrECAdHtim8MtxgeMCRCiNiyoyImxtYAEDzz4NXOr/HSL3rA7rPPvHWZCm+T9VSDYh/mt9lESoH4wQh"
    "/ca1zDtWTN6XOL1+S3krYLQeqp47RV/b1eSq5jdZF28S4Lb7w4A3/EFdybc4SFb2/YhMm+CulYLmLA4Tr4V"
    "Su0eMWgxM3HVt6u0jECf5BbXzj0qjJ32tEQYJvKvV8H1tCHvB6J+RZhsDr+TcyOCaqxDoR4WKxXYxNRZb3h"
    "YTuCnBEDPhn1lROumVaghi9nEIgc17z002zLoyqIptlLfIVw70FXkCLsPUSL1SjPQYtGL8PVncVajeqGogR"
    "D/eZSVZ1Zr5tshxh3DQ+JAYNcrHaRHWC4Hg0H6oftYx+JdJD9B/81NYV9jyGxP7zHKFHOELl0IUP5GEXP9I"
    "="
)


def _is_gemini_3_or_later(model: str) -> bool:
    return "gemini-3" in model.lower().replace("models/", "")


def _text_parts(content) -> list[dict]:
    """str content -> [text]; block list -> one part per block."""
    if isinstance(content, str):
        return [{"text": content}]
    parts: list[dict] = []
    for block in content or []:
        if not isinstance(block, dict):
            continue
        btype = block.get("type")
        if btype == "thinking":
            part = {"text": block.get("thinking", ""), "thought": True}
            if block.get("signature"):
                part["thoughtSignature"] = block["signature"]
            parts.append(part)
        elif btype == "text":
            part = {"text": block.get("text", "")}
            extras = block.get("extras") or {}
            if extras.get("signature"):
                part["thoughtSignature"] = extras["signature"]
            elif block.get("signature"):
                part["thoughtSignature"] = block["signature"]
            parts.append(part)
    return parts


def _model_parts(message: dict) -> list[dict]:
    content = message.get("content")
    parts = (
        _text_parts(content)
        if not (isinstance(content, str) and not content)
        else []
    )
    for call in message.get("tool_calls") or []:
        part = {
            "functionCall": {
                "name": call["name"],
                "args": call.get("args") or {},
            }
        }
        if call.get("thought_signature"):
            part["thoughtSignature"] = call["thought_signature"]
        parts.append(part)
    return parts


def _tool_parts(message: dict) -> list[dict]:
    content = message.get("content", "")
    try:
        response = json.loads(content)
    except (TypeError, json.JSONDecodeError):
        response = content
    return [
        {
            "functionResponse": {
                "name": message.get("name", ""),
                "response": (
                    response
                    if isinstance(response, dict)
                    else {"output": response}
                ),
            }
        }
    ]


def _to_contents(messages: list[dict]) -> tuple[dict | None, list[dict]]:
    """[{role, content, tool_calls?}] -> (systemInstruction, contents)."""
    system_parts: list[dict] = []
    contents: list[dict] = []
    for message in messages:
        role = message.get("role", "user")
        if role == "system":
            system_parts.extend(_text_parts(message.get("content")))
            continue
        if role in ("assistant", "model"):
            parts = _model_parts(message)
            if parts:
                contents.append({"role": "model", "parts": parts})
            continue
        if role == "tool":
            contents.append(
                {"role": "user", "parts": _tool_parts(message)}
            )
            continue
        contents.append(
            {"role": "user", "parts": _text_parts(message.get("content"))}
        )
    system = {"parts": system_parts} if system_parts else None
    return system, contents


def _patch_active_loop_signatures(model: str, contents: list[dict]) -> None:
    """Gemini 3.x: first functionCall part of each model turn inside the
    active loop must carry a thoughtSignature — replayed turns without
    one get the dummy (mirrors langchain_google_genai)."""
    if not _is_gemini_3_or_later(model):
        return
    start = 0
    for i in range(len(contents) - 1, -1, -1):
        msg = contents[i]
        if msg["role"] == "user":
            has_fc_response = any(
                "functionResponse" in p for p in msg["parts"]
            )
            has_plain = any(
                "text" in p or "inlineData" in p for p in msg["parts"]
            )
            if has_plain and not has_fc_response:
                start = i + 1
                break
    for msg in contents[start:]:
        if msg["role"] != "model":
            continue
        for part in msg["parts"]:
            if "functionCall" in part:
                part.setdefault(
                    "thoughtSignature", _DUMMY_THOUGHT_SIGNATURE_B64
                )
                break


def _function_calling_config(tool_choice) -> dict:
    """LangChain-style tool_choice -> Gemini functionCallingConfig."""
    if tool_choice in (None, "auto"):
        return {"mode": "AUTO"}
    if tool_choice in ("any", "required"):
        return {"mode": "ANY"}
    if tool_choice == "none":
        return {"mode": "NONE"}
    if isinstance(tool_choice, dict):
        fn = tool_choice.get("function") or {}
        name = fn.get("name") or tool_choice.get("name")
        if name:
            return {"mode": "ANY", "allowedFunctionNames": [name]}
    return {"mode": "AUTO"}


def _sanitize_schema(schema: dict) -> dict:
    """JSON Schema -> Gemini's OpenAPI-3.0-subset Schema: drop keys the
    API rejects outright."""
    return {
        k: v
        for k, v in (schema or {}).items()
        if k not in ("$schema", "$id", "$ref")
    }


# Transient statuses worth one more attempt — provider hiccups, never a
# request-shapes problem (4xx other than 429/408 stays fatal).
_RETRYABLE_STATUS = {408, 429, 500, 502, 503, 504}


class GeminiClient:
    """ModelClient for Gemini's generateContent REST API."""

    def __init__(
        self,
        api_key: str,
        timeout: float = 120.0,
        max_attempts: int = 3,
    ) -> None:
        self._key = api_key
        self._timeout = timeout
        self._max_attempts = max_attempts

    def complete(
        self, model: str, messages: list[dict], **kwargs: object
    ) -> dict:
        system, contents = _to_contents(messages)
        _patch_active_loop_signatures(model, contents)
        body: dict = {"contents": contents}
        if system:
            body["systemInstruction"] = system
        tools = kwargs.get("tools") or []
        if tools:
            body["tools"] = [
                {
                    "functionDeclarations": [
                        {
                            "name": t["name"],
                            "description": t.get("description", ""),
                            "parameters": _sanitize_schema(
                                t.get("parameters") or {}
                            ),
                        }
                        for t in tools
                    ]
                }
            ]
            body["toolConfig"] = {
                "functionCallingConfig": _function_calling_config(
                    kwargs.get("tool_choice")
                )
            }
        gen_config: dict = {}
        if kwargs.get("json_mode"):
            gen_config["responseMimeType"] = "application/json"
        if kwargs.get("response_mime_type"):
            gen_config["responseMimeType"] = kwargs["response_mime_type"]
        if kwargs.get("max_output_tokens"):
            # the provider enforces the same bound the gateway priced
            gen_config["maxOutputTokens"] = int(kwargs["max_output_tokens"])
        if kwargs.get("stop"):
            gen_config["stopSequences"] = list(kwargs["stop"])
        if gen_config:
            body["generationConfig"] = gen_config
        # Bounded retry: a single transient read timeout or 5xx must not
        # kill a WorkRun — the decide() path runs execute synchronously and
        # marks the run failed on any raise (M-EA6 run wr-28452faf05b9).
        for attempt in range(self._max_attempts):
            try:
                resp = httpx.post(
                    _ENDPOINT.format(model=model),
                    # the key rides a header, never `?key=` on the URL —
                    # httpx error messages (and request logging) embed
                    # the URL, so a query-param key lands in every
                    # traceback (W1 §3.5: API key leaked into run logs)
                    headers={"x-goog-api-key": self._key},
                    json=body,
                    timeout=self._timeout,
                )
                resp.raise_for_status()
            except httpx.HTTPStatusError as exc:
                if (
                    exc.response.status_code not in _RETRYABLE_STATUS
                    or attempt + 1 >= self._max_attempts
                ):
                    raise
                time.sleep(min(2**attempt, 8))
            except httpx.TransportError:
                if attempt + 1 >= self._max_attempts:
                    raise
                time.sleep(min(2**attempt, 8))
            else:
                return _normalize(resp.json())
        raise AssertionError("unreachable")


def _normalize(data: dict) -> dict:
    """Provider response -> normalized dict the adapter layer consumes."""
    blocks: list[dict] = []
    tool_calls: list[dict] = []
    texts: list[str] = []
    finish = ""
    candidates = data.get("candidates") or []
    if candidates:
        cand = candidates[0]
        finish = cand.get("finishReason", "")
        parts = (cand.get("content") or {}).get("parts") or []
        for part in parts:
            sig = part.get("thoughtSignature")
            if part.get("thought"):
                block = {
                    "type": "thinking",
                    "thinking": part.get("text", ""),
                }
                if sig:
                    block["signature"] = sig
                blocks.append(block)
            elif "functionCall" in part:
                fc = part["functionCall"]
                tool_calls.append(
                    {
                        "id": part.get("id") or f"call_{len(tool_calls)}",
                        "name": fc.get("name", ""),
                        "args": fc.get("args") or {},
                        "thought_signature": sig,
                    }
                )
            elif "text" in part:
                block = {"type": "text", "text": part["text"]}
                if sig:
                    block["signature"] = sig
                blocks.append(block)
                texts.append(part["text"])
    usage = data.get("usageMetadata", {})
    return {
        "text": "".join(texts),
        "blocks": blocks,
        "tool_calls": tool_calls,
        "usage": {
            "prompt_tokens": usage.get("promptTokenCount"),
            "completion_tokens": usage.get("candidatesTokenCount"),
            "total_tokens": usage.get("totalTokenCount"),
        },
        "finish_reason": finish,
    }
