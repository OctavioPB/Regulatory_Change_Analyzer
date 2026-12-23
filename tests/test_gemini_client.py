"""Gemini adapter (ADR-007): message conversion, schema phases, quota, and the RADAR_MODE guard."""
import json
from types import SimpleNamespace

import httpx
import pytest
from pydantic import ValidationError

from src.config import Settings
from src.services import gemini_client as g


def test_contents_carry_tool_calls_results_and_signatures_back():
    messages = [
        {"role": "user", "content": "Review this."},
        {"role": "assistant", "content": [
            SimpleNamespace(type="text", text="Let me look.", signature=None),
            SimpleNamespace(type="tool_use", id="call_1", name="get_item", input={"start": 6}, signature="SIG=="),
        ]},
        {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": "call_1", "content": "passages…"},
        ]},
        {"role": "assistant", "content": [
            SimpleNamespace(type="tool_use", id="call_2", name="get_item", input={"start": 99}, signature=None),
        ]},
        {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": "call_2", "content": "Error: too far", "is_error": True},
            {"type": "text", "text": "Fix it."},
        ]},
    ]
    c = g.to_gemini_contents(messages)
    assert c[0] == {"role": "user", "parts": [{"text": "Review this."}]}
    assert c[1]["role"] == "model"
    assert c[1]["parts"][1] == {"functionCall": {"name": "get_item", "args": {"start": 6}}, "thoughtSignature": "SIG=="}
    assert c[2]["parts"][0] == {"functionResponse": {"name": "get_item", "response": {"result": "passages…"}}}
    assert c[4]["parts"][0]["functionResponse"]["response"] == {"error": "Error: too far"}
    assert c[4]["parts"][1] == {"text": "Fix it."}


def test_tools_become_function_declarations():
    decl = g.to_gemini_tools([{"name": "t", "description": "d", "input_schema": {"type": "object"}}])
    assert decl == [{"functionDeclarations": [{"name": "t", "description": "d",
                                               "parametersJsonSchema": {"type": "object"}}]}]


def _reply(parts, finish="STOP", prompt=10, out=5, thoughts=2):
    return {"candidates": [{"content": {"parts": parts}, "finishReason": finish}],
            "usageMetadata": {"promptTokenCount": prompt, "candidatesTokenCount": out, "thoughtsTokenCount": thoughts}}


def _client(replies: list, seen: list | None = None, status: int = 200) -> g.AsyncGemini:
    it = iter(replies)

    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(json.loads(request.content))
        assert request.headers["x-goog-api-key"] == "k"
        assert request.url.path.endswith("/models/gemini-x:generateContent")
        if status != 200:
            return httpx.Response(status, json={"error": {"message": "nope"}})
        return httpx.Response(200, json=next(it))

    return g.AsyncGemini("https://gl.example/v1beta", api_key="k", transport=httpx.MockTransport(handler))


async def test_tool_call_comes_back_as_tool_use_with_signature():
    client = _client([_reply([{"thought": True, "text": "thinking"},
                              {"functionCall": {"name": "get_item", "args": {"start": 0}}, "thoughtSignature": "S"}])])
    async with client.messages.stream(model="gemini-x", max_tokens=100, messages=[{"role": "user", "content": "hi"}],
                                      tools=[{"name": "get_item", "description": "", "input_schema": {}}]) as s:
        m = await s.get_final_message()
    assert m.stop_reason == "tool_use"
    assert [b.type for b in m.content] == ["tool_use"]
    assert m.content[0].signature == "S" and m.content[0].id == "call_1"
    assert m.usage.input_tokens == 10 and m.usage.output_tokens == 7
    assert client.requests == 1


async def test_schema_with_tools_runs_a_second_constrained_phase():
    seen: list = []
    client = _client([_reply([{"text": "plain answer"}]), _reply([{"text": '{"ok": true}'}])], seen)
    schema = {"type": "object"}
    async with client.messages.stream(model="gemini-x", max_tokens=100, messages=[{"role": "user", "content": "hi"}],
                                      tools=[{"name": "t", "description": "", "input_schema": {}}],
                                      output_config={"format": {"type": "json_schema", "schema": schema}}) as s:
        text = "".join([t async for t in s.text_stream])
        m = await s.get_final_message()
    assert text == '{"ok": true}' and m.stop_reason == "end_turn"
    assert "tools" in seen[0] and "responseJsonSchema" not in seen[0]["generationConfig"]
    assert "tools" not in seen[1] and seen[1]["generationConfig"]["responseJsonSchema"] == schema
    assert seen[1]["generationConfig"]["temperature"] == 0.0
    assert client.requests == 2 and m.usage.input_tokens == 20


@pytest.mark.parametrize("finish, stop", [("MAX_TOKENS", "max_tokens"), ("SAFETY", "refusal")])
async def test_finish_reasons_map_to_stop_reasons(finish, stop):
    client = _client([_reply([{"text": "x"}], finish=finish)])
    m = await client.messages.create(model="gemini-x", max_tokens=10, messages=[{"role": "user", "content": "x"}])
    assert m.stop_reason == stop


async def test_blocked_prompt_is_a_refusal():
    client = _client([{"usageMetadata": {}}])
    m = await client.messages.create(model="gemini-x", max_tokens=10, messages=[{"role": "user", "content": "x"}])
    assert m.stop_reason == "refusal" and m.content == []


async def test_429_raises_quota_error():
    client = _client([], status=429)
    with pytest.raises(g.GeminiQuotaError):
        await client.messages.create(model="gemini-x", max_tokens=10, messages=[{"role": "user", "content": "x"}])


async def test_other_errors_raise_gemini_error():
    client = _client([], status=400)
    with pytest.raises(g.GeminiError, match="nope"):
        await client.messages.create(model="gemini-x", max_tokens=10, messages=[{"role": "user", "content": "x"}])


def test_gemini_is_refused_outside_the_radar():
    with pytest.raises(ValidationError, match="RADAR_MODE"):
        Settings(llm_provider="gemini", radar_mode=False, _env_file=None)
    assert Settings(llm_provider="gemini", radar_mode=True, gemini_api_key="k", _env_file=None).llm_enabled


def test_get_client_refuses_gemini_without_radar_mode(monkeypatch):
    from src.config import settings
    from src.services import llm

    monkeypatch.setattr(settings, "llm_provider", "gemini")
    monkeypatch.setattr(settings, "radar_mode", False)
    with pytest.raises(RuntimeError):
        llm.get_client()
