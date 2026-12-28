"""AI engines: ask one prompt, get one answer with its sources (V0-022).

Each adapter calls a provider's documented API with the user's own
credentials and turns the reply into an :class:`Answer`. Adapters never
retry; the runner decides that from :class:`EngineError`.

Request and response formats, as documented (checked 2026-12-20):

* Claude: Messages API with the ``web_search_20260318`` server tool, called
  directly (``allowed_callers: ["direct"]``) so every consulted result is in
  the response. Citations are ``web_search_result_location`` entries on text
  blocks; ``pause_turn`` is resumed by sending the turn back.
* OpenAI: Responses API with the ``web_search`` tool; citations are
  ``url_citation`` annotations; consulted sources come from
  ``include: ["web_search_call.action.sources"]``.
* Gemini: Interactions API (``/v1beta/interactions``) with the
  ``google_search`` tool; citations are ``url_citation`` annotations on
  ``model_output`` steps.
* OpenRouter: Chat Completions with the ``web`` plugin; citations are
  ``url_citation`` annotations. The response reports its own cost.
* Ollama: local chat with no web search, so answers come only from what the
  model learned in training.

:meth:`Engine.generate` is the other kind of call, used by AI skills
(:mod:`indexa.skills`): a system instruction and a prompt, with no tools and
no web search, so the model works only from the data it's given. Gemini takes
the system instruction as ``system_instruction`` and the output cap as
``generation_config.max_output_tokens``; OpenAI as ``instructions`` and
``max_output_tokens``.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Any

import httpx

from indexa.ai.verify import ollama_url
from indexa.visibility.brand import domain_of

TIMEOUT = 180.0
MAX_TOKENS = 8192
MAX_CONTINUATIONS = 5
ANTHROPIC_SEARCH_TOOL = "web_search_20260318"
ANTHROPIC_BASIC_SEARCH_TOOL = "web_search_20250305"
# Models from before dynamic filtering only take the basic tool.
_ANTHROPIC_BASIC_ONLY = ("claude-3", "claude-haiku-4-5", "claude-sonnet-4-5", "claude-opus-4-5", "claude-opus-4-1", "claude-sonnet-4-2", "claude-opus-4-2")
OPENAI_URL = "https://api.openai.com/v1/responses"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
GEMINI_API_REVISION = "2026-05-20"
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
# Hosts that only redirect to the real source; the title names the source.
_REDIRECT_HOSTS = ("vertexaisearch.cloud.google.com",)
_NATIVE_SEARCH_PREFIXES = ("openai/", "anthropic/", "google/", "perplexity/")


class EngineError(Exception):
    """A failed request. ``fatal`` errors (bad key, unknown model, no credit)
    would fail every later request too, so the engine stops; ``retryable``
    ones may succeed on a later attempt."""

    def __init__(self, message: str, *, retryable: bool = False, fatal: bool = False, retry_after: float | None = None):
        super().__init__(message)
        self.message = message
        self.retryable = retryable
        self.fatal = fatal
        self.retry_after = retry_after


@dataclass
class Answer:
    text: str
    outcome: str  # answered | truncated | refused | empty
    citations: list[dict[str, str]] = field(default_factory=list)  # sources the answer cites
    sources: list[dict[str, str]] = field(default_factory=list)  # results the engine looked at
    queries: list[str] = field(default_factory=list)
    usage: dict[str, Any] = field(default_factory=dict)  # input_tokens, output_tokens, searches, reported_cost_usd
    model: str = ""
    stop_reason: str = ""


@dataclass(frozen=True)
class Location:
    country: str = ""  # ISO 3166-1 alpha-2, e.g. "IN"
    city: str = ""
    region: str = ""
    timezone: str = ""

    def fields(self) -> dict[str, str]:
        return {k: v for k, v in (("country", self.country.upper()), ("city", self.city), ("region", self.region), ("timezone", self.timezone)) if v}


def link(url: str, title: str = "") -> dict[str, str] | None:
    """A source as stored: its URL, title and the site it belongs to."""
    url = (url or "").strip()
    if not url:
        return None
    domain = domain_of(url)
    if domain in _REDIRECT_HOSTS or any(domain.endswith("." + h) for h in _REDIRECT_HOSTS):
        titled = domain_of(title) if title and " " not in title.strip() and "." in title else ""
        domain = titled or domain
    return {"url": url, "title": (title or "").strip()[:300], "domain": domain}


def unique(links: list[dict[str, str] | None]) -> list[dict[str, str]]:
    seen, out = set(), []
    for item in links:
        if item and item["url"] not in seen:
            seen.add(item["url"])
            out.append(item)
    return out


def _http_error(provider: str, response: httpx.Response) -> EngineError:
    status = response.status_code
    try:
        body = response.json()
    except ValueError:
        body = {}
    error = body.get("error") if isinstance(body, dict) else None
    detail = ""
    code = ""
    if isinstance(error, dict):
        detail = str(error.get("message") or "")[:300]
        code = str(error.get("code") or error.get("type") or error.get("status") or "")
    elif isinstance(error, str):
        detail = error[:300]
    retry_after = None
    try:
        retry_after = float(response.headers.get("retry-after", ""))
    except ValueError:
        pass
    message = f"{provider} returned HTTP {status}" + (f": {detail}" if detail else "")
    if status in (401, 403):
        return EngineError(f"{provider} rejected the credentials (HTTP {status}). Reconnect it in Settings.", fatal=True)
    if status == 402 or code == "insufficient_quota":
        return EngineError(f"{provider} says the account has no credit left (HTTP {status}).", fatal=True)
    if status == 429 or status == 408 or status >= 500:
        return EngineError(message, retryable=True, retry_after=retry_after)
    # Other 4xx (unknown model, unsupported option) would repeat on every prompt.
    return EngineError(message, fatal=True)


class Engine:
    provider = ""
    web_search = True

    def __init__(self, model: str, key: str | None, *, transport: httpx.AsyncBaseTransport | None = None):
        self.model = model
        self.key = key
        self.transport = transport

    async def ask(self, prompt: str, location: Location | None = None) -> Answer:  # pragma: no cover - interface
        raise NotImplementedError

    async def generate(self, system: str, prompt: str, *, max_tokens: int = MAX_TOKENS, schema: dict[str, Any] | None = None) -> Answer:
        """Answer ``prompt`` under the ``system`` instruction, with no tools or web search."""
        raise NotImplementedError  # pragma: no cover - interface

    async def _post(self, url: str, headers: dict[str, str], body: dict[str, Any]) -> dict[str, Any]:
        try:
            async with httpx.AsyncClient(timeout=TIMEOUT, transport=self.transport) as client:
                response = await client.post(url, headers=headers, json=body)
        except httpx.TimeoutException:
            raise EngineError(f"{self.provider} took too long to answer", retryable=True) from None
        except httpx.HTTPError as exc:
            raise EngineError(f"couldn't reach {self.provider} ({type(exc).__name__})", retryable=True) from None
        if response.status_code != 200:
            raise _http_error(self.provider, response)
        try:
            data = response.json()
        except ValueError:
            raise EngineError(f"{self.provider} sent a reply that isn't JSON", retryable=True) from None
        if not isinstance(data, dict):
            raise EngineError(f"{self.provider} sent an unexpected reply", retryable=True)
        return data


class AnthropicEngine(Engine):
    provider = "anthropic"

    def _client(self):
        import anthropic

        options: dict[str, Any] = {"max_retries": 0, "timeout": TIMEOUT}
        if self.transport is not None:  # tests: the SDK runs on httpx2, so this is an httpx2 transport
            import httpx2

            options["http_client"] = httpx2.AsyncClient(transport=self.transport, timeout=TIMEOUT)
        # Without a key, the SDK finds its own credentials (an `ant auth login` sign-in).
        return anthropic.AsyncAnthropic(api_key=self.key, **options) if self.key else anthropic.AsyncAnthropic(**options)

    def tool(self, location: Location | None) -> dict[str, Any]:
        basic = self.model.startswith(_ANTHROPIC_BASIC_ONLY)
        tool: dict[str, Any] = {"type": ANTHROPIC_BASIC_SEARCH_TOOL if basic else ANTHROPIC_SEARCH_TOOL, "name": "web_search", "max_uses": 5}
        if not basic:
            tool["allowed_callers"] = ["direct"]
        if location and location.fields():
            tool["user_location"] = {"type": "approximate", **location.fields()}
        return tool

    async def ask(self, prompt: str, location: Location | None = None) -> Answer:
        import anthropic

        client = None
        messages: list[dict[str, Any]] = [{"role": "user", "content": prompt}]
        tool = self.tool(location)
        blocks: list[Any] = []
        usage = {"input_tokens": 0, "output_tokens": 0, "searches": 0}
        stop_reason, model, container = "", self.model, None
        try:
            client = self._client()
            for _ in range(MAX_CONTINUATIONS + 1):
                params: dict[str, Any] = {"model": self.model, "max_tokens": MAX_TOKENS, "messages": messages, "tools": [tool]}
                if container:
                    params["container"] = container
                response = await client.messages.create(**params)
                blocks.extend(response.content)
                u = response.usage
                usage["input_tokens"] += (u.input_tokens or 0) + (getattr(u, "cache_creation_input_tokens", 0) or 0) + (
                    getattr(u, "cache_read_input_tokens", 0) or 0
                )
                usage["output_tokens"] += u.output_tokens or 0
                server = getattr(u, "server_tool_use", None)
                usage["searches"] += (getattr(server, "web_search_requests", 0) or 0) if server else 0
                stop_reason, model = response.stop_reason or "", response.model or model
                if getattr(response, "container", None):
                    container = response.container.id
                if stop_reason != "pause_turn":
                    break
                # A paused turn continues when it's sent back unchanged.
                messages = [*messages, {"role": "assistant", "content": response.content}] if messages[-1]["role"] == "user" else [
                    *messages[:-1],
                    {"role": "assistant", "content": [*messages[-1]["content"], *response.content]},
                ]
        except anthropic.AnthropicError as exc:
            raise _anthropic_error(exc, "this model or web search") from None
        finally:
            if client is not None:
                await client.close()

        text_parts, citations, sources, queries = [], [], [], []
        for block in blocks:
            kind = getattr(block, "type", "")
            if kind == "text":
                text_parts.append(block.text)
                for c in getattr(block, "citations", None) or []:
                    if getattr(c, "type", "") == "web_search_result_location":
                        citations.append(link(c.url, getattr(c, "title", "") or ""))
            elif kind == "server_tool_use" and getattr(block, "name", "") == "web_search":
                query = (getattr(block, "input", None) or {}).get("query")
                if isinstance(query, str):
                    queries.append(query)
            elif kind == "web_search_tool_result":
                content = getattr(block, "content", None)
                if isinstance(content, list):
                    for result in content:
                        sources.append(link(getattr(result, "url", ""), getattr(result, "title", "") or ""))
        text = "".join(text_parts).strip()
        outcome = {"refusal": "refused", "max_tokens": "truncated", "pause_turn": "truncated"}.get(stop_reason, "answered")
        if outcome == "answered" and not text:
            outcome = "empty"
        return Answer(text, outcome, unique(citations), unique(sources), queries, usage, model, stop_reason)

    async def generate(self, system: str, prompt: str, *, max_tokens: int = MAX_TOKENS, schema: dict[str, Any] | None = None) -> Answer:
        import anthropic

        client = None
        try:
            client = self._client()
            response = await client.messages.create(
                model=self.model, max_tokens=max_tokens, system=system, messages=[{"role": "user", "content": prompt}]
            )
        except anthropic.AnthropicError as exc:
            raise _anthropic_error(exc, "this model") from None
        finally:
            if client is not None:
                await client.close()
        text = "".join(block.text for block in response.content if getattr(block, "type", "") == "text").strip()
        u = response.usage
        usage = {
            "input_tokens": (u.input_tokens or 0)
            + (getattr(u, "cache_creation_input_tokens", 0) or 0)
            + (getattr(u, "cache_read_input_tokens", 0) or 0),
            "output_tokens": u.output_tokens or 0,
            "searches": 0,
        }
        stop_reason = response.stop_reason or ""
        outcome = {"refusal": "refused", "max_tokens": "truncated"}.get(stop_reason, "answered" if text else "empty")
        return Answer(text, outcome, usage=usage, model=response.model or self.model, stop_reason=stop_reason)


def _anthropic_error(exc: Any, using: str) -> EngineError:
    import anthropic

    if isinstance(exc, anthropic.AuthenticationError):
        return EngineError("Anthropic rejected the credentials (HTTP 401). Reconnect it in Settings.", fatal=True)
    if isinstance(exc, anthropic.PermissionDeniedError):
        return EngineError(f"These Anthropic credentials can't use {using} (HTTP 403).", fatal=True)
    if isinstance(exc, anthropic.RateLimitError):
        return EngineError("Anthropic rate limit reached (HTTP 429)", retryable=True, retry_after=_retry_after(exc))
    if isinstance(exc, (anthropic.APITimeoutError, anthropic.APIConnectionError)):
        return EngineError("couldn't reach the Claude API", retryable=True)
    if isinstance(exc, anthropic.APIStatusError):
        status = exc.status_code
        detail = _anthropic_detail(exc)
        if status >= 500 or status in (408, 409):
            return EngineError(f"the Claude API returned HTTP {status}", retryable=True)
        if "credit balance" in detail.lower():
            return EngineError("Your Claude Console organization has no credits left.", fatal=True)
        return EngineError(f"the Claude API returned HTTP {status}" + (f": {detail}" if detail else ""), fatal=True)
    return EngineError("No Claude credentials found. Run `ant auth login` or connect an API key in Settings.", fatal=True)


def _retry_after(exc: Any) -> float | None:
    try:
        return float(exc.response.headers.get("retry-after", ""))
    except (AttributeError, ValueError):
        return None


def _anthropic_detail(exc: Any) -> str:
    body = getattr(exc, "body", None)
    if isinstance(body, dict) and isinstance(body.get("error"), dict):
        return str(body["error"].get("message", ""))[:300]
    return ""


class OpenAIEngine(Engine):
    provider = "openai"

    def body(self, prompt: str, location: Location | None) -> dict[str, Any]:
        # Without a location the tool assumes the United States, so an empty
        # approximate location is sent instead.
        user_location = {"type": "approximate", **(location.fields() if location else {})}
        return {
            "model": self.model,
            "input": prompt,
            "tools": [{"type": "web_search", "user_location": user_location}],
            "include": ["web_search_call.action.sources"],
            "store": False,
        }

    async def ask(self, prompt: str, location: Location | None = None) -> Answer:
        if not self.key:
            raise EngineError("OpenAI isn't connected. Add an API key in Settings.", fatal=True)
        return self._answer(await self._post(OPENAI_URL, {"Authorization": f"Bearer {self.key}"}, self.body(prompt, location)))

    async def generate(self, system: str, prompt: str, *, max_tokens: int = MAX_TOKENS, schema: dict[str, Any] | None = None) -> Answer:
        if not self.key:
            raise EngineError("OpenAI isn't connected. Add an API key in Settings.", fatal=True)
        body = {"model": self.model, "instructions": system, "input": prompt, "max_output_tokens": max_tokens, "store": False}
        return self._answer(await self._post(OPENAI_URL, {"Authorization": f"Bearer {self.key}"}, body))

    def _answer(self, data: dict[str, Any]) -> Answer:
        text_parts, citations, sources, queries, refused = [], [], [], [], False
        searches = 0
        for item in data.get("output") or []:
            kind = item.get("type")
            if kind == "web_search_call":
                action = item.get("action") or {}
                if action.get("type", "search") == "search":
                    searches += 1
                    for q in action.get("queries") or ([action["query"]] if action.get("query") else []):
                        if isinstance(q, str):
                            queries.append(q)
                for s in action.get("sources") or []:
                    if isinstance(s, dict):
                        sources.append(link(s.get("url", ""), s.get("title", "")))
            elif kind == "message":
                for part in item.get("content") or []:
                    if part.get("type") == "output_text":
                        text_parts.append(part.get("text", ""))
                        for a in part.get("annotations") or []:
                            if a.get("type") == "url_citation":
                                citations.append(link(a.get("url", ""), a.get("title", "")))
                    elif part.get("type") == "refusal":
                        refused = True
                        text_parts.append(part.get("refusal", ""))
        usage = data.get("usage") or {}
        billed = ((data.get("tool_usage") or {}).get("web_search") or {}).get("num_requests")
        text = "".join(text_parts).strip()
        status = data.get("status", "")
        reason = (data.get("incomplete_details") or {}).get("reason", "")
        if refused:
            outcome = "refused"
        elif status == "incomplete":
            outcome = "refused" if reason == "content_filter" else "truncated"
        else:
            outcome = "answered" if text else "empty"
        return Answer(
            text,
            outcome,
            unique(citations),
            unique(sources),
            queries,
            {
                "input_tokens": int(usage.get("input_tokens") or 0),
                "output_tokens": int(usage.get("output_tokens") or 0),
                "searches": int(billed if isinstance(billed, int) else searches),
            },
            data.get("model", self.model),
            reason or status,
        )


class GeminiEngine(Engine):
    provider = "gemini"

    def body(self, prompt: str) -> dict[str, Any]:
        return {"model": self.model, "input": prompt, "tools": [{"type": "google_search"}], "store": False}

    def _headers(self) -> dict[str, str]:
        if not self.key:
            raise EngineError("Gemini isn't connected. Add an API key in Settings.", fatal=True)
        return {"x-goog-api-key": self.key, "Api-Revision": GEMINI_API_REVISION}

    async def ask(self, prompt: str, location: Location | None = None) -> Answer:
        return self._answer(await self._post(GEMINI_URL, self._headers(), self.body(prompt)))

    async def generate(self, system: str, prompt: str, *, max_tokens: int = MAX_TOKENS, schema: dict[str, Any] | None = None) -> Answer:
        body = {
            "model": self.model,
            "system_instruction": system,
            "input": prompt,
            "generation_config": {"max_output_tokens": max_tokens},
            "store": False,
        }
        return self._answer(await self._post(GEMINI_URL, self._headers(), body))

    def _answer(self, data: dict[str, Any]) -> Answer:
        text_parts, citations, sources, queries = [], [], [], []
        for step in data.get("steps") or []:
            kind = step.get("type")
            if kind == "google_search_call":
                for q in (step.get("arguments") or {}).get("queries") or []:
                    if isinstance(q, str):
                        queries.append(q)
            elif kind == "google_search_result":
                for result in step.get("result") or []:
                    if isinstance(result, dict) and result.get("url"):
                        sources.append(link(result["url"], result.get("title", "")))
            elif kind == "model_output":
                for part in step.get("content") or []:
                    if part.get("type") == "text":
                        text_parts.append(part.get("text", ""))
                        for a in part.get("annotations") or []:
                            if a.get("type") == "url_citation":
                                citations.append(link(a.get("url", ""), a.get("title", "")))
        usage = data.get("usage") or {}
        text = "".join(text_parts).strip()
        status = data.get("status", "")
        if status in ("failed", "blocked"):
            outcome = "refused"
        elif status == "incomplete":
            outcome = "truncated"
        else:
            outcome = "answered" if text else "empty"
        cited = unique(citations)
        return Answer(
            text,
            outcome,
            cited,
            unique([*sources, *cited]),  # Gemini lists only the sources it cites
            queries,
            {
                "input_tokens": int(usage.get("total_input_tokens") or 0),
                "output_tokens": int(usage.get("total_output_tokens") or 0),
                # Billing counts every query the model runs; the listed ones are a lower bound.
                "searches": len(queries),
            },
            data.get("model", self.model),
            status,
        )


def searches_anyway(model: str) -> bool:
    """OpenRouter models that search the web on every request (Perplexity's, and ``:online`` variants)."""
    return model.startswith("perplexity/") or model.endswith(":online")


class OpenRouterEngine(Engine):
    provider = "openrouter"

    def body(self, prompt: str) -> dict[str, Any]:
        plugin: dict[str, Any] = {"id": "web"}
        if self.model.startswith(_NATIVE_SEARCH_PREFIXES):
            plugin["engine"] = "native"  # the model's own search, as its app would use
        return {"model": self.model, "messages": [{"role": "user", "content": prompt}], "plugins": [plugin]}

    async def ask(self, prompt: str, location: Location | None = None) -> Answer:
        return self._answer(await self._post(OPENROUTER_URL, self._headers(), self.body(prompt)), searched=True)

    async def generate(self, system: str, prompt: str, *, max_tokens: int = MAX_TOKENS, schema: dict[str, Any] | None = None) -> Answer:
        if searches_anyway(self.model):
            raise EngineError(f"{self.model} always searches the web, so it can't be used here; choose another model.", fatal=True)
        body = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            "max_tokens": max_tokens,
        }
        return self._answer(await self._post(OPENROUTER_URL, self._headers(), body), searched=False)

    def _headers(self) -> dict[str, str]:
        if not self.key:
            raise EngineError("OpenRouter isn't connected. Sign in or add a key in Settings.", fatal=True)
        return {"Authorization": f"Bearer {self.key}"}

    def _answer(self, data: dict[str, Any], *, searched: bool) -> Answer:
        choices = data.get("choices") or []
        if not choices:
            error = data.get("error") or {}
            message = error.get("message") if isinstance(error, dict) else None
            raise EngineError(f"OpenRouter returned no answer{': ' + str(message)[:300] if message else ''}", retryable=True)
        message = choices[0].get("message") or {}
        citations = []
        for a in message.get("annotations") or []:
            if a.get("type") == "url_citation":
                inner = a.get("url_citation") if isinstance(a.get("url_citation"), dict) else a
                citations.append(link(inner.get("url", ""), inner.get("title", "")))
        extra = [link(u) for u in data.get("citations") or [] if isinstance(u, str)]
        text = (message.get("content") or "").strip() if isinstance(message.get("content"), str) else ""
        finish = choices[0].get("finish_reason") or ""
        if finish == "content_filter" or message.get("refusal"):
            outcome = "refused"
        elif finish == "length":
            outcome = "truncated"
        else:
            outcome = "answered" if text else "empty"
        usage = data.get("usage") or {}
        cost = usage.get("cost")
        cited = unique(citations)
        return Answer(
            text,
            outcome,
            cited,
            unique([*cited, *extra]),
            [],
            {
                "input_tokens": int(usage.get("prompt_tokens") or 0),
                "output_tokens": int(usage.get("completion_tokens") or 0),
                "searches": 1 if searched else 0,
                **({"reported_cost_usd": float(cost)} if isinstance(cost, (int, float)) else {}),
            },
            data.get("model", self.model),
            finish,
        )


class OllamaEngine(Engine):
    provider = "ollama"
    web_search = False

    async def ask(self, prompt: str, location: Location | None = None) -> Answer:
        return await self._chat({"model": self.model, "messages": [{"role": "user", "content": prompt}], "stream": False})

    async def generate(self, system: str, prompt: str, *, max_tokens: int = MAX_TOKENS, schema: dict[str, Any] | None = None) -> Answer:
        body: dict[str, Any] = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            "stream": False,
            "options": {"num_predict": max_tokens},
        }
        if schema is not None:
            body["format"] = schema  # Ollama constrains the reply to this JSON schema
        return await self._chat(body)

    async def _chat(self, body: dict[str, Any]) -> Answer:
        try:
            async with httpx.AsyncClient(timeout=600.0, transport=self.transport) as client:
                response = await client.post(f"{ollama_url()}/api/chat", json=body)
        except httpx.HTTPError:
            raise EngineError(f"Ollama isn't running at {ollama_url()}", fatal=True) from None
        if response.status_code == 404:
            raise EngineError(f"Ollama has no model called {self.model}. Pull it with `ollama pull {self.model}`.", fatal=True)
        if response.status_code != 200:
            raise _http_error("Ollama", response)
        data = response.json()
        text = ((data.get("message") or {}).get("content") or "").strip()
        return Answer(
            text,
            "answered" if text else "empty",
            usage={"input_tokens": int(data.get("prompt_eval_count") or 0), "output_tokens": int(data.get("eval_count") or 0), "searches": 0},
            model=data.get("model", self.model),
            stop_reason=data.get("done_reason", ""),
        )


ENGINES: dict[str, type[Engine]] = {
    "anthropic": AnthropicEngine,
    "openai": OpenAIEngine,
    "gemini": GeminiEngine,
    "openrouter": OpenRouterEngine,
    "ollama": OllamaEngine,
}


async def ollama_models(*, transport: httpx.AsyncBaseTransport | None = None) -> list[str] | None:
    """Installed Ollama models, or None when Ollama isn't running."""
    try:
        async with httpx.AsyncClient(timeout=2.0, transport=transport) as client:
            response = await client.get(f"{ollama_url()}/api/tags")
        if response.status_code != 200:
            return None
        return [m["name"] for m in response.json().get("models", []) if isinstance(m, dict) and m.get("name")]
    except (httpx.HTTPError, ValueError):
        return None


def backoff(attempt: int, retry_after: float | None = None) -> float:
    """Seconds to wait before retry ``attempt`` (1-based): exponential, with jitter."""
    if retry_after is not None and 0 <= retry_after <= 60:
        return retry_after
    return min(30.0, 2.0 * 2 ** (attempt - 1)) + random.uniform(0, 1)
