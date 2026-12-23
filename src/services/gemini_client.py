"""Gemini API (free tier) behind the Anthropic SDK's shape — public radar only (ADR-007).

The radar's agent calls ``get_client().messages.stream(...)`` / ``.create(...)`` and reads
``.text_stream``, ``get_final_message()``, ``content`` blocks, ``stop_reason`` and ``usage``, exactly
as with Claude or Ollama. This adapter implements that subset on ``models/{id}:generateContent``.

Translation:
    system                      →  systemInstruction
    user text / tool_result     →  user content: text / functionResponse parts
    assistant text / tool_use   →  model content: text / functionCall parts
    tools[].input_schema        →  functionDeclarations[].parametersJsonSchema
    output_config.format.schema →  generationConfig.responseJsonSchema (application/json)
    max_tokens                  →  generationConfig.maxOutputTokens
    effort, eager_input_streaming →  ignored

**Reasoning state.** Gemini attaches a ``thoughtSignature`` to the parts of a turn that used
internal reasoning, and requires it back unchanged in the next request. ``loop.run_agent`` appends
the assistant's content blocks exactly as received, so the adapter stores the signature on the block
(``block.signature``) and writes it back into the same part.

**Tools and a schema in one turn** run in two phases, as in the Ollama adapter: tools only first;
if the model called no tool, the turn is asked again with the schema and no tools.

Free-tier content is used by Google to improve its products, so ``Settings`` refuses this provider
outside ``RADAR_MODE`` and the radar process never connects to the app's database. Requests are
counted (``requests``) so the radar can enforce its budget; a 429 raises :class:`GeminiQuotaError`
and is never retried here. The API key travels in a header and is never logged.
"""
from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import httpx

_REFUSAL_REASONS = {"SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII", "RECITATION", "IMAGE_SAFETY"}


class GeminiError(RuntimeError):
    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


class GeminiQuotaError(GeminiError):
    """429: the free-tier quota is used up (the radar switches to its fallback)."""


def _get(block: Any, key: str, default: Any = None) -> Any:
    if isinstance(block, dict):
        return block.get(key, default)
    return getattr(block, key, default)


def _blocks(content: Any) -> list:
    return [{"type": "text", "text": content}] if isinstance(content, str) else list(content or [])


def to_gemini_contents(messages: list) -> list[dict]:
    contents: list[dict] = []
    tool_names: dict[str, str] = {}
    for m in messages:
        blocks = _blocks(m["content"])
        if m["role"] == "assistant":
            parts: list[dict] = []
            for b in blocks:
                kind = _get(b, "type")
                part: dict | None = None
                if kind == "text" and _get(b, "text"):
                    part = {"text": _get(b, "text")}
                elif kind == "tool_use":
                    tool_names[_get(b, "id")] = _get(b, "name")
                    part = {"functionCall": {"name": _get(b, "name"), "args": _get(b, "input") or {}}}
                if part is None:
                    continue
                if _get(b, "signature"):
                    part["thoughtSignature"] = _get(b, "signature")
                parts.append(part)
            if parts:
                contents.append({"role": "model", "parts": parts})
            continue
        parts = []
        for b in blocks:
            kind = _get(b, "type")
            if kind == "tool_result":
                content = _get(b, "content", "")
                if not isinstance(content, str):
                    content = "".join(_get(c, "text", "") for c in content)
                key = "error" if _get(b, "is_error") else "result"
                name = tool_names.get(_get(b, "tool_use_id"), "")
                parts.append({"functionResponse": {"name": name, "response": {key: content}}})
            elif kind == "text" and _get(b, "text"):
                parts.append({"text": _get(b, "text")})
        if parts:
            contents.append({"role": "user", "parts": parts})
    return contents


def to_gemini_tools(tools: list | None) -> list[dict] | None:
    if not tools:
        return None
    return [{"functionDeclarations": [
        {"name": t["name"], "description": t.get("description", ""), "parametersJsonSchema": t["input_schema"]}
        for t in tools
    ]}]


class _Stream:
    """Async context manager with the ``AsyncMessageStream`` surface used by the app.

    The request runs on enter (generateContent is not streamed); ``text_stream`` yields the whole
    text once.
    """

    def __init__(self, client: AsyncGemini, model: str, body: dict, schema: dict | None):
        self._client, self._model, self._body, self._schema = client, model, body, schema
        self._message: SimpleNamespace | None = None

    async def __aenter__(self) -> _Stream:
        body = dict(self._body)
        if self._schema is not None and "tools" not in body:
            body["generationConfig"] = {**body["generationConfig"], **_json_config(self._schema)}
        data = await self._client._post(self._model, body)
        usage = _usage(data)
        message = _to_message(data, self._model, self._client._next_call_id)
        if self._schema is not None and "tools" in body and message.stop_reason != "tool_use":
            # Phase 2: the model answered without tools — ask again, schema-constrained
            body = {k: v for k, v in body.items() if k not in ("tools", "toolConfig")}
            body["generationConfig"] = {**body["generationConfig"], **_json_config(self._schema)}
            data = await self._client._post(self._model, body)
            message = _to_message(data, self._model, self._client._next_call_id)
            message.usage.input_tokens += usage.input_tokens
            message.usage.output_tokens += usage.output_tokens
        self._message = message
        return self

    async def __aexit__(self, *exc) -> bool:
        return False

    @property
    def text_stream(self):
        async def gen():
            text = "".join(b.text for b in self._message.content if b.type == "text")
            if text:
                yield text
        return gen()

    async def get_final_message(self) -> SimpleNamespace:
        return self._message


def _json_config(schema: dict) -> dict:
    return {"responseMimeType": "application/json", "responseJsonSchema": schema}


def _usage(data: dict) -> SimpleNamespace:
    meta = data.get("usageMetadata") or {}
    return SimpleNamespace(input_tokens=int(meta.get("promptTokenCount", 0) or 0),
                           output_tokens=int(meta.get("candidatesTokenCount", 0) or 0)
                           + int(meta.get("thoughtsTokenCount", 0) or 0))


def _to_message(data: dict, model: str, next_id) -> SimpleNamespace:
    usage = _usage(data)
    candidates = data.get("candidates") or []
    if not candidates:  # the prompt itself was blocked
        return SimpleNamespace(content=[], stop_reason="refusal", usage=usage, model=model)
    cand = candidates[0]
    content: list = []
    for part in (cand.get("content") or {}).get("parts") or []:
        if part.get("thought"):
            continue  # reasoning summary, not answer text
        sig = part.get("thoughtSignature")
        if "functionCall" in part:
            call = part["functionCall"]
            args = call.get("args") or {}
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except json.JSONDecodeError:
                    args = {}
            content.append(SimpleNamespace(type="tool_use", id=call.get("id") or next_id(),
                                           name=call.get("name", ""), input=args, signature=sig))
        elif part.get("text"):
            content.append(SimpleNamespace(type="text", text=part["text"], signature=sig))
    reason = cand.get("finishReason") or ""
    if any(b.type == "tool_use" for b in content):
        stop = "tool_use"
    elif reason == "MAX_TOKENS":
        stop = "max_tokens"
    elif reason in _REFUSAL_REASONS:
        stop = "refusal"
    else:
        stop = "end_turn"
    return SimpleNamespace(content=content, stop_reason=stop, usage=usage, model=model)


class _Messages:
    def __init__(self, client: AsyncGemini):
        self._client = client

    def _request(self, *, model: str, max_tokens: int, messages: list, system: str | None = None,
                 tools: list | None = None, output_config: dict | None = None, temperature: float = 0.0,
                 **_ignored) -> tuple[str, dict, dict | None]:
        body: dict = {
            "contents": to_gemini_contents(messages),
            "generationConfig": {"temperature": temperature, "maxOutputTokens": max_tokens},
        }
        if system:
            body["systemInstruction"] = {"parts": [{"text": system}]}
        if (decl := to_gemini_tools(tools)) is not None:
            body["tools"] = decl
        schema = ((output_config or {}).get("format") or {}).get("schema")
        return model, body, schema

    def stream(self, **kwargs) -> _Stream:
        model, body, schema = self._request(**kwargs)
        return _Stream(self._client, model, body, schema)

    async def create(self, **kwargs) -> SimpleNamespace:
        async with self.stream(**kwargs) as s:
            return await s.get_final_message()


class AsyncGemini:
    """Drop-in for the ``messages`` surface of ``anthropic.AsyncAnthropic``."""

    def __init__(self, base_url: str, *, api_key: str, timeout_s: float = 120.0,
                 transport: httpx.AsyncBaseTransport | None = None):
        self._http = httpx.AsyncClient(base_url=base_url.rstrip("/"), timeout=httpx.Timeout(timeout_s, connect=10.0),
                                       transport=transport, headers={"x-goog-api-key": api_key})
        self.messages = _Messages(self)
        self.requests = 0
        self._ids = 0

    def _next_call_id(self) -> str:
        self._ids += 1
        return f"call_{self._ids}"

    async def _post(self, model: str, body: dict) -> dict:
        self.requests += 1
        model_id = model.removeprefix("models/")
        try:
            response = await self._http.post(f"/models/{model_id}:generateContent", json=body)
        except (httpx.ConnectError, httpx.TimeoutException) as exc:
            raise GeminiError(f"Gemini unreachable: {type(exc).__name__}") from exc
        if response.status_code == 429:
            raise GeminiQuotaError("Gemini quota exhausted (429)", 429)
        if response.status_code >= 400:
            raise GeminiError(f"Gemini {response.status_code}: {_error_message(response)}", response.status_code)
        return response.json()


def _error_message(response: httpx.Response) -> str:
    try:
        return str((response.json().get("error") or {}).get("message", ""))[:300]
    except ValueError:
        return response.text[:300]
