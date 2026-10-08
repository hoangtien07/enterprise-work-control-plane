"""GeminiClient chat surface — tools + thought-signature replay (M-EA3).

The general lane needs full chat semantics over the same generateContent
REST endpoint: functionCall/functionResponse parts, system instruction,
tool config, and the thoughtSignature echo Gemini 3.x requires on
replayed tool calls (same contract langchain_google_genai implements —
including the DUMMY signature patched into active-loop calls that were
synthesized without one). Serialization is pinned offline against a
fake transport; no live API needed.
"""

from __future__ import annotations

import base64

import httpx
import pytest

from ewcp.runtime.gemini_client import GeminiClient

B64_SIG = base64.b64encode(b"sig-bytes").decode("ascii")


def _client(monkeypatch, response: dict):
    captured: dict = {}

    class _Resp:
        def raise_for_status(self):
            return None

        def json(self):
            return response

    def fake_post(url, *, json, timeout, params=None, headers=None):
        captured["url"] = url
        captured["params"] = params
        captured["headers"] = headers
        captured["json"] = json
        captured["timeout"] = timeout
        return _Resp()

    monkeypatch.setattr(httpx, "post", fake_post)
    return GeminiClient(api_key="K"), captured


def _canned(parts, usage=None, finish="STOP"):
    return {
        "candidates": [
            {
                "content": {"role": "model", "parts": parts},
                "finishReason": finish,
            }
        ],
        "usageMetadata": (
            usage
            if usage is not None
            else {
                "promptTokenCount": 10,
                "candidatesTokenCount": 5,
                "totalTokenCount": 15,
            }
        ),
    }


class TestRequestShape:
    def test_chat_tools_and_roles(self, monkeypatch):
        client, cap = _client(monkeypatch, _canned([{"text": "ok"}]))
        client.complete(
            model="gemini-3.1-flash-lite",
            messages=[
                {"role": "system", "content": "sys prompt"},
                {"role": "user", "content": "hi"},
                {
                    "role": "assistant",
                    "content": [{"type": "text", "text": "plan"}],
                    "tool_calls": [
                        {
                            "id": "call_0",
                            "name": "read_file",
                            "args": {"path": "x.txt"},
                            "thought_signature": B64_SIG,
                        }
                    ],
                },
                {
                    "role": "tool",
                    "tool_call_id": "call_0",
                    "name": "read_file",
                    "content": "file body",
                },
                {"role": "user", "content": "go on"},
            ],
            tools=[
                {
                    "name": "read_file",
                    "description": "đọc file",
                    "parameters": {
                        "type": "object",
                        "properties": {"path": {"type": "string"}},
                        "$schema": "http://x",  # stripped — not a Gemini Schema key
                    },
                }
            ],
            tool_choice="any",
            max_output_tokens=64,
            stop=["END"],
        )
        body = cap["json"]
        # the key rides the x-goog-api-key header — never the URL, so a
        # logged request line / httpx error can never leak it
        assert cap["headers"]["x-goog-api-key"] == "K"
        assert "key" not in (cap["params"] or {})
        assert body["systemInstruction"]["parts"][0]["text"] == "sys prompt"
        contents = body["contents"]
        assert contents[0] == {
            "role": "user",
            "parts": [{"text": "hi"}],
        }
        model_turn = contents[1]
        assert model_turn["role"] == "model"
        assert {
            "functionCall": {"name": "read_file", "args": {"path": "x.txt"}},
            "thoughtSignature": B64_SIG,
        } in model_turn["parts"]
        assert {"text": "plan"} in model_turn["parts"]
        assert contents[2] == {
            "role": "user",
            "parts": [
                {
                    "functionResponse": {
                        "name": "read_file",
                        "response": {"output": "file body"},
                    }
                }
            ],
        }
        assert contents[3] == {"role": "user", "parts": [{"text": "go on"}]}
        assert body["tools"] == [
            {
                "functionDeclarations": [
                    {
                        "name": "read_file",
                        "description": "đọc file",
                        "parameters": {
                            "type": "object",
                            "properties": {"path": {"type": "string"}},
                        },
                    }
                ]
            }
        ]
        assert body["toolConfig"]["functionCallingConfig"]["mode"] == "ANY"
        assert body["generationConfig"]["maxOutputTokens"] == 64
        assert body["generationConfig"]["stopSequences"] == ["END"]

    def test_tool_response_dict_passthrough(self, monkeypatch):
        """JSON-parseable tool content travels as a dict response — the
        same shape langchain_google_genai emits."""
        client, cap = _client(monkeypatch, _canned([{"text": "ok"}]))
        client.complete(
            model="gemini-3.1-flash-lite",
            messages=[
                {
                    "role": "tool",
                    "tool_call_id": "c1",
                    "name": "t",
                    "content": '{"rows": 3}',
                }
            ],
        )
        assert cap["json"]["contents"][0]["parts"][0]["functionResponse"][
            "response"
        ] == {"rows": 3}

    def test_missing_signature_patched_with_dummy(self, monkeypatch):
        """A replayed functionCall inside the active loop without a
        signature gets the dummy — Gemini 3.x rejects unsigned calls."""
        client, cap = _client(monkeypatch, _canned([{"text": "ok"}]))
        client.complete(
            model="gemini-3.1-flash-lite",
            messages=[
                {"role": "user", "content": "work"},
                {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {"id": "c1", "name": "t", "args": {}},
                        {"id": "c2", "name": "t2", "args": {}},
                    ],
                },
            ],
        )
        fc_parts = [
            p
            for p in cap["json"]["contents"][1]["parts"]
            if "functionCall" in p
        ]
        # only the FIRST fc part of the model turn needs the patch
        assert fc_parts[0]["thoughtSignature"]
        assert "thoughtSignature" not in fc_parts[1]

    def test_signature_not_patched_outside_active_loop(self, monkeypatch):
        """History before the current loop keeps what it had — the
        dummy only covers the active turn's calls."""
        client, cap = _client(monkeypatch, _canned([{"text": "ok"}]))
        client.complete(
            model="gemini-3.1-flash-lite",
            messages=[
                {"role": "user", "content": "first"},
                {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [{"id": "c1", "name": "t", "args": {}}],
                },
                {
                    "role": "tool",
                    "tool_call_id": "c1",
                    "name": "t",
                    "content": "r",
                },
                {"role": "user", "content": "second"},
            ],
        )
        model_parts = cap["json"]["contents"][1]["parts"]
        assert "thoughtSignature" not in model_parts[0]

    def test_named_tool_choice_maps_allowed_names(self, monkeypatch):
        client, cap = _client(monkeypatch, _canned([{"text": "ok"}]))
        client.complete(
            model="m",
            messages=[{"role": "user", "content": "x"}],
            tools=[{"name": "a", "description": "", "parameters": {}}],
            tool_choice={"type": "function", "function": {"name": "a"}},
        )
        fcc = cap["json"]["toolConfig"]["functionCallingConfig"]
        assert fcc["mode"] == "ANY"
        assert fcc["allowedFunctionNames"] == ["a"]

    def test_thinking_blocks_echo_as_thought_parts(self, monkeypatch):
        client, cap = _client(monkeypatch, _canned([{"text": "ok"}]))
        client.complete(
            model="m",
            messages=[
                {
                    "role": "assistant",
                    "content": [
                        {
                            "type": "thinking",
                            "thinking": "suy nghĩ",
                            "signature": B64_SIG,
                        },
                        {"type": "text", "text": "answer"},
                    ],
                },
            ],
        )
        parts = cap["json"]["contents"][0]["parts"]
        assert {
            "text": "suy nghĩ",
            "thought": True,
            "thoughtSignature": B64_SIG,
        } in parts
        assert {"text": "answer"} in parts


class TestTransientRetry:
    """Provider hiccups must not surface as WorkRun failures — the
    decide() path runs execute synchronously and marks the run failed on
    any raise (M-EA6: wr-28452faf05b9 died on one ReadTimeout)."""

    def _flaky(self, monkeypatch, failures, response):
        calls = {"n": 0}

        class _Resp:
            def __init__(self, status=200, payload=None):
                self._status = status
                self._payload = payload or response

            def raise_for_status(self):
                if self._status >= 400:
                    raise httpx.HTTPStatusError(
                        "err", request=None, response=_FakeResp(self._status)
                    )

            def json(self):
                return self._payload

        class _FakeResp:
            def __init__(self, status):
                self.status_code = status

        def fake_post(url, *, json, timeout, params=None, headers=None):
            calls["n"] += 1
            failure = failures.pop(0) if failures else None
            if failure == "timeout":
                raise httpx.ReadTimeout("read timed out")
            if isinstance(failure, int):
                return _Resp(status=failure)
            return _Resp()

        monkeypatch.setattr(httpx, "post", fake_post)
        monkeypatch.setattr(
            "ewcp.runtime.gemini_client.time.sleep", lambda s: None
        )
        return calls

    def test_retries_transient_read_timeout(self, monkeypatch):
        calls = self._flaky(
            monkeypatch, ["timeout"], _canned([{"text": "ok"}])
        )
        resp = GeminiClient(api_key="K").complete(
            model="m", messages=[{"role": "user", "content": "hi"}]
        )
        assert resp["text"] == "ok"
        assert calls["n"] == 2

    def test_retry_exhaustion_reraises(self, monkeypatch):
        calls = self._flaky(
            monkeypatch, ["timeout"] * 5, _canned([{"text": "ok"}])
        )
        with pytest.raises(httpx.ReadTimeout):
            GeminiClient(api_key="K").complete(
                model="m", messages=[{"role": "user", "content": "hi"}]
            )
        assert calls["n"] == 3  # max_attempts, no more

    def test_retries_5xx_and_429(self, monkeypatch):
        calls = self._flaky(
            monkeypatch, [503, 429], _canned([{"text": "ok"}])
        )
        resp = GeminiClient(api_key="K").complete(
            model="m", messages=[{"role": "user", "content": "hi"}]
        )
        assert resp["text"] == "ok"
        assert calls["n"] == 3

    def test_client_error_stays_fatal(self, monkeypatch):
        calls = self._flaky(monkeypatch, [400], _canned([{"text": "x"}]))
        with pytest.raises(httpx.HTTPStatusError):
            GeminiClient(api_key="K").complete(
                model="m", messages=[{"role": "user", "content": "hi"}]
            )
        assert calls["n"] == 1  # 4xx (non-429) never retried


class TestKeyNeverLeaks:
    """W1 §3.5: an HTTP error must not put the API key into logs —
    httpx error messages embed the request URL, so the key must ride
    a header, never a `?key=` query param."""

    def _raising_post(self, monkeypatch, captured):
        def fake_post(url, *, json, timeout, params=None, headers=None):
            # build the request the way httpx would — the URL it prints
            # in error messages is exactly this
            req = httpx.Request(
                "POST", url, params=params, headers=headers
            )
            captured["request"] = req
            resp = httpx.Response(503, request=req)
            raise httpx.HTTPStatusError(
                "boom", request=req, response=resp
            )

        monkeypatch.setattr(httpx, "post", fake_post)
        monkeypatch.setattr(
            "ewcp.runtime.gemini_client.time.sleep", lambda s: None
        )

    def test_url_carries_no_key(self, monkeypatch):
        captured: dict = {}
        self._raising_post(monkeypatch, captured)
        with pytest.raises(httpx.HTTPStatusError):
            GeminiClient(api_key="SECRETKEY123").complete(
                model="m", messages=[{"role": "user", "content": "hi"}]
            )
        assert "SECRETKEY123" not in str(captured["request"].url)
        assert "key" not in (captured["request"].url.params or {})
        assert (
            captured["request"].headers.get("x-goog-api-key")
            == "SECRETKEY123"
        )

    def test_error_message_carries_no_key(self, monkeypatch):
        captured: dict = {}
        self._raising_post(monkeypatch, captured)
        try:
            GeminiClient(api_key="SECRETKEY123").complete(
                model="m", messages=[{"role": "user", "content": "hi"}]
            )
        except httpx.HTTPStatusError as exc:
            assert "SECRETKEY123" not in str(exc)
            assert "SECRETKEY123" not in str(exc.request.url)
        else:  # pragma: no cover - test must raise
            raise AssertionError("expected HTTPStatusError")


class TestResponseShape:
    def test_normalizes_blocks_tool_calls_usage(self, monkeypatch):
        client, _ = _client(
            monkeypatch,
            _canned(
                [
                    {"text": "mình sẽ đọc file"},
                    {
                        "functionCall": {"name": "read_file", "args": {"p": 1}},
                        "thoughtSignature": B64_SIG,
                    },
                    {"text": "suy nghĩ", "thought": True, "thoughtSignature": B64_SIG},
                ],
                usage={
                    "promptTokenCount": 12,
                    "candidatesTokenCount": 8,
                    "totalTokenCount": 20,
                },
            ),
        )
        resp = client.complete(
            model="m", messages=[{"role": "user", "content": "hi"}]
        )
        assert resp["text"] == "mình sẽ đọc file"
        assert resp["tool_calls"] == [
            {
                "id": "call_0",
                "name": "read_file",
                "args": {"p": 1},
                "thought_signature": B64_SIG,
            }
        ]
        assert {
            "type": "thinking",
            "thinking": "suy nghĩ",
            "signature": B64_SIG,
        } in resp["blocks"]
        assert {"type": "text", "text": "mình sẽ đọc file"} in resp["blocks"]
        assert resp["usage"] == {
            "prompt_tokens": 12,
            "completion_tokens": 8,
            "total_tokens": 20,
        }
        assert resp["finish_reason"] == "STOP"

    def test_missing_usage_surfaces_none(self, monkeypatch):
        """No usageMetadata -> total_tokens None — the gateway's
        deny-on-missing-usage rule decides, never a blind charge."""
        client, _ = _client(
            monkeypatch, _canned([{"text": "x"}], usage={})
        )
        resp = client.complete(
            model="m", messages=[{"role": "user", "content": "hi"}]
        )
        assert resp["usage"]["total_tokens"] is None

    def test_text_only_call_keeps_router_shape(self, monkeypatch):
        """The router's simple call still works unchanged."""
        client, cap = _client(monkeypatch, _canned([{"text": "route"}]))
        resp = client.complete(
            model="gemini-3.5-flash",
            messages=[{"role": "user", "content": "phân loại"}],
            json_mode=True,
            max_output_tokens=1024,
        )
        assert resp["text"] == "route"
        body = cap["json"]
        assert body["generationConfig"]["responseMimeType"] == (
            "application/json"
        )
