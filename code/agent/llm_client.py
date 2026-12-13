"""Provider client: strict structured output, retries with backoff and jitter, disk response cache, usage ledger.

Infrastructure failures (rate limits, connection errors, timeouts, 5xx) are retried here and never shown to the
agent. Request errors (4xx) are not retried. Reasoning/validation failures are a different mechanism and are
handled by the callers (validator feedback), not by this module.
"""
from __future__ import annotations

import copy
import json
import os
import random
import re
import time
from pathlib import Path
from typing import Any, Callable, Optional
from urllib.parse import parse_qs, urlparse

from dotenv import load_dotenv
from pydantic import BaseModel

import config
from agent.cache import DiskCache, stable_hash
from agent.usage import UsageTracker

ROOT = config.REPO_ROOT


class LLMError(Exception):
    pass


class LLMInfrastructureError(LLMError):
    """Transient failure that persisted after the retry budget."""


class LLMRequestError(LLMError):
    """The provider rejected the request (4xx); retrying cannot help."""


class LLMOutputError(LLMError):
    """The response was empty, truncated, refused or not valid JSON."""


def parse_endpoint(raw: str) -> tuple[str, Optional[str], Optional[str]]:
    """Split a full chat-completions URL into (base, deployment, api_version)."""
    raw = raw.strip().lstrip("=").strip()
    url = urlparse(raw)
    base = f"{url.scheme}://{url.netloc}"
    match = re.match(r"(.*?)/openai/deployments/([^/]+)", url.path)
    prefix = match.group(1) if match else url.path.rstrip("/")
    deployment = match.group(2) if match else None
    version = parse_qs(url.query).get("api-version", [None])[0]
    return base + prefix, deployment, version


def strict_schema(model: type[BaseModel]) -> dict:
    """Pydantic model -> OpenAI strict-mode JSON schema (refs inlined, every property required, no extras)."""
    schema = model.model_json_schema()
    defs = schema.pop("$defs", {})

    def resolve(node: Any) -> Any:
        if isinstance(node, list):
            return [resolve(n) for n in node]
        if not isinstance(node, dict):
            return node
        if "$ref" in node:
            return resolve(copy.deepcopy(defs[node["$ref"].split("/")[-1]]))
        out = {k: resolve(v) for k, v in node.items() if k not in ("title", "default", "description")}
        if out.get("type") == "object" or "properties" in out:
            out["additionalProperties"] = False
            out["required"] = list(out.get("properties", {}))
        return out

    return resolve(schema)


def _is_retryable(exc: Exception) -> bool:
    name = type(exc).__name__
    if name in ("RateLimitError", "APIConnectionError", "APITimeoutError", "InternalServerError", "ConnectionError",
                "TimeoutError", "ReadTimeout", "ConnectTimeout"):
        return True
    status = getattr(exc, "status_code", None)
    return isinstance(status, int) and (status == 429 or status >= 500)


class LLMResult:
    def __init__(self, parsed: Any, text: str, model: str, cache_hit: bool, prompt_tokens: int, completion_tokens: int):
        self.parsed, self.text, self.model, self.cache_hit = parsed, text, model, cache_hit
        self.prompt_tokens, self.completion_tokens = prompt_tokens, completion_tokens


class ToolTurn:
    """The model's reply to one tool-calling request: optional text plus (id, name, raw-arguments) calls."""

    def __init__(self, content: str, calls: list, finish_reason: str, prompt_tokens: int, completion_tokens: int,
                 cache_hit: bool):
        self.content, self.calls, self.finish_reason = content, calls, finish_reason
        self.prompt_tokens, self.completion_tokens, self.cache_hit = prompt_tokens, completion_tokens, cache_hit

    def assistant_message(self) -> dict:
        msg: dict = {"role": "assistant", "content": self.content or None}
        if self.calls:
            msg["tool_calls"] = [{"id": i, "type": "function", "function": {"name": n, "arguments": a}}
                                 for i, n, a in self.calls]
        return msg


class LLMClient:
    def __init__(
        self,
        tracker: Optional[UsageTracker] = None,
        *,
        transport: Optional[Callable[..., Any]] = None,
        cache: Optional[DiskCache] = None,
        limits: config.AgentLimits = config.SETTINGS.limits,
        sleep: Callable[[float], None] = time.sleep,
        rng: Optional[random.Random] = None,
    ):
        self.tracker = tracker or UsageTracker(run_id="adhoc")
        self.limits = limits
        self.cache = cache
        self._sleep = sleep
        self._rng = rng or random.Random()
        self._transport = transport or self._build_transport()

    @staticmethod
    def _build_transport() -> Callable[..., Any]:
        from openai import AzureOpenAI

        load_dotenv(ROOT / ".env")
        load_dotenv(config.CODE_DIR / ".env")
        base, _deployment, version = parse_endpoint(os.environ["OPENAI_ENDPOINT"])
        client = AzureOpenAI(
            azure_endpoint=base, api_key=os.environ["OPENAI_API_KEY"], api_version=version or "2024-10-21",
            max_retries=0, timeout=config.SETTINGS.limits.request_timeout_s,
        )
        return client.chat.completions.create

    def _call_with_retries(self, **kwargs) -> tuple[Any, int]:
        last: Optional[Exception] = None
        for attempt in range(1, self.limits.max_retries + 1):
            try:
                return self._transport(**kwargs), attempt
            except Exception as exc:  # noqa: BLE001 - classified below
                if not _is_retryable(exc):
                    raise LLMRequestError(f"{type(exc).__name__}: {str(exc)[:300]}") from exc
                last = exc
                if attempt < self.limits.max_retries:
                    delay = min(30.0, 1.0 * 2 ** (attempt - 1)) * (0.5 + self._rng.random())
                    self._sleep(delay)
        raise LLMInfrastructureError(f"{type(last).__name__}: {str(last)[:300]}") from last

    def complete_tools(
        self,
        *,
        messages: list[dict],
        tools: list[dict],
        model: Optional[str] = None,
        case_id: Optional[str] = None,
        purpose: str = "agent_step",
        temperature: float = 0.0,
        max_tokens: int = 3000,
        use_cache: bool = True,
    ) -> "ToolTurn":
        """One native tool-calling turn. The model may answer with text, with tool calls, or both."""
        model = model or config.SETTINGS.models.reasoning_model
        key = stable_hash("tools", model, messages, tools, temperature, max_tokens)
        if use_cache and self.cache is not None:
            hit = self.cache.get(key)
            if hit is not None:
                self.tracker.record(self.tracker.new_record(
                    case_id=case_id, purpose=purpose, model=model, cache_hit=True,
                    saved_prompt_tokens=hit["prompt_tokens"], saved_completion_tokens=hit["completion_tokens"]))
                return ToolTurn(hit["content"], [tuple(c) for c in hit["calls"]], hit["finish"], 0, 0, True)
        started = time.time()
        try:
            resp, attempts = self._call_with_retries(
                model=model, messages=messages, tools=tools, tool_choice="auto", temperature=temperature,
                max_completion_tokens=max_tokens, parallel_tool_calls=False)
        except LLMError as exc:
            self.tracker.record(self.tracker.new_record(
                case_id=case_id, purpose=purpose, model=model, ok=False, error=str(exc)[:200],
                latency_s=time.time() - started))
            raise
        usage = getattr(resp, "usage", None)
        p_tok = getattr(usage, "prompt_tokens", 0) or 0
        c_tok = getattr(usage, "completion_tokens", 0) or 0
        cached = getattr(getattr(usage, "prompt_tokens_details", None), "cached_tokens", 0) or 0
        choice = resp.choices[0]
        calls = [(c.id, c.function.name, c.function.arguments or "") for c in (choice.message.tool_calls or [])]
        content = choice.message.content or ""
        truncated = choice.finish_reason == "length"
        self.tracker.record(self.tracker.new_record(
            case_id=case_id, purpose=purpose, model=model, prompt_tokens=p_tok, completion_tokens=c_tok,
            cached_prompt_tokens=cached, latency_s=time.time() - started, attempts=attempts, ok=not truncated,
            error="output truncated" if truncated else None))
        if truncated:
            raise LLMOutputError("output truncated")
        if use_cache and self.cache is not None:
            self.cache.put(key, {"content": content, "calls": [list(c) for c in calls],
                                 "finish": choice.finish_reason, "prompt_tokens": p_tok, "completion_tokens": c_tok})
        return ToolTurn(content, calls, choice.finish_reason, p_tok, c_tok, False)

    def complete_json(
        self,
        *,
        messages: list[dict],
        schema_name: str,
        schema: dict,
        model: Optional[str] = None,
        case_id: Optional[str] = None,
        purpose: str = "",
        temperature: float = 0.0,
        max_tokens: int = 4000,
        use_cache: bool = True,
    ) -> LLMResult:
        model = model or config.SETTINGS.models.reasoning_model
        key = stable_hash(model, messages, schema, temperature, max_tokens)
        if use_cache and self.cache is not None:
            hit = self.cache.get(key)
            if hit is not None:
                self.tracker.record(self.tracker.new_record(
                    case_id=case_id, purpose=purpose, model=model, cache_hit=True,
                    saved_prompt_tokens=hit["prompt_tokens"], saved_completion_tokens=hit["completion_tokens"],
                ))
                return LLMResult(json.loads(hit["text"]), hit["text"], model, True, 0, 0)

        started = time.time()
        try:
            resp, attempts = self._call_with_retries(
                model=model, messages=messages, temperature=temperature, max_completion_tokens=max_tokens,
                response_format={"type": "json_schema", "json_schema": {"name": schema_name, "strict": True, "schema": schema}},
            )
        except LLMError as exc:
            self.tracker.record(self.tracker.new_record(
                case_id=case_id, purpose=purpose, model=model, ok=False, error=str(exc)[:200],
                latency_s=time.time() - started,
            ))
            raise
        usage = getattr(resp, "usage", None)
        p_tok = getattr(usage, "prompt_tokens", 0) or 0
        c_tok = getattr(usage, "completion_tokens", 0) or 0
        cached = getattr(getattr(usage, "prompt_tokens_details", None), "cached_tokens", 0) or 0
        choice = resp.choices[0]
        text = choice.message.content or ""
        ok, error, parsed = True, None, None
        if getattr(choice.message, "refusal", None):
            ok, error = False, "model refused"
        elif choice.finish_reason == "length":
            ok, error = False, "output truncated"
        else:
            try:
                parsed = json.loads(text)
            except ValueError:
                ok, error = False, "invalid JSON"
        self.tracker.record(self.tracker.new_record(
            case_id=case_id, purpose=purpose, model=model, prompt_tokens=p_tok, completion_tokens=c_tok,
            cached_prompt_tokens=cached, latency_s=time.time() - started, attempts=attempts, ok=ok, error=error,
        ))
        if not ok:
            raise LLMOutputError(error)
        if use_cache and self.cache is not None:
            self.cache.put(key, {"text": text, "prompt_tokens": p_tok, "completion_tokens": c_tok})
        return LLMResult(parsed, text, model, False, p_tok, c_tok)
