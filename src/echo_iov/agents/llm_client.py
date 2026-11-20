"""The only module that talks to the LLM provider.

OpenRouterClient uses the official OpenAI Python SDK pointed at OpenRouter.
FakeLLM returns scripted replies for tests; it never touches the network.

Each complete() call makes exactly ONE attempt. Retry policy and call counting
live in agent.py; its total request budget includes retries.
The API key is read from the environment and is never logged or returned.
"""

import os
import time
from dataclasses import dataclass, field
from typing import Optional, Protocol

from echo_iov.agents.config import ROOT, Budgets, ModelConfig


@dataclass
class LLMResponse:
    status: str                        # "ok" or an ErrorCode (TEAM_INTERFACES section 2)
    text: Optional[str] = None
    prompt_tokens: Optional[int] = None
    completion_tokens: Optional[int] = None
    reasoning_tokens: Optional[int] = None
    duration_s: float = 0.0
    error_message: Optional[str] = None


class LLMClient(Protocol):
    model_name: str

    def complete(self, messages: list, *, schema: dict, schema_name: str,
                 seed: Optional[int]) -> LLMResponse: ...


class MissingAPIKeyError(RuntimeError):
    """No usable API key in the environment or the local .env file."""


def load_api_key(cfg: ModelConfig) -> str:
    """Read the key from the environment (.env loaded if present). Never printed."""
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    key = os.getenv(cfg.api_key_env, "").strip()
    if not key or key.startswith("your-"):
        raise MissingAPIKeyError(
            f"{cfg.api_key_env} is not set. Copy .env.example to .env in the project "
            f"root and put your own key from https://openrouter.ai/keys after "
            f"{cfg.api_key_env}=. (Mock runs and tests need no key.)")
    return key


class OpenRouterClient:
    """Real client. Building it makes no network request; complete() does."""

    def __init__(self, cfg: ModelConfig, budgets: Budgets, *, sdk=None):
        self.cfg = cfg
        self.model_name = cfg.model
        if sdk is None:
            from openai import OpenAI
            sdk = OpenAI(base_url=cfg.base_url, api_key=load_api_key(cfg),
                         timeout=budgets.llm_timeout_s, max_retries=0)
        self._sdk = sdk

    def describe(self) -> dict:
        """Settings recorded in traces (no secrets)."""
        return {"name": self.cfg.model, "provider": self.cfg.provider,
                "temperature": self.cfg.temperature,
                "reasoning_effort": self.cfg.reasoning_effort,
                "max_output_tokens": self.cfg.max_output_tokens,
                "json_schema_output": self.cfg.json_schema_output}

    def request_kwargs(self, messages: list, schema: dict, schema_name: str,
                       seed: Optional[int]) -> dict:
        kwargs = {
            "model": self.cfg.model,
            "messages": messages,
            "temperature": self.cfg.temperature,
            "max_tokens": self.cfg.max_output_tokens,
            # OpenRouter-specific options: low reasoning effort, reasoning text
            # excluded from the reply, and only route to providers that honour
            # every parameter we send (e.g. response_format).
            "extra_body": {
                "reasoning": {"effort": self.cfg.reasoning_effort, "exclude": True},
                "provider": {"require_parameters": True},
            },
        }
        if seed is not None:
            kwargs["seed"] = seed
        if self.cfg.json_schema_output:
            kwargs["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": schema_name, "schema": schema, "strict": False},
            }
        return kwargs

    def complete(self, messages, *, schema, schema_name, seed) -> LLMResponse:
        import openai
        start = time.perf_counter()
        try:
            resp = self._sdk.chat.completions.create(
                **self.request_kwargs(messages, schema, schema_name, seed))
        except openai.APITimeoutError as e:
            return LLMResponse("timeout", duration_s=time.perf_counter() - start,
                               error_message=type(e).__name__)
        except openai.OpenAIError as e:  # connection, auth, rate limit, 4xx/5xx
            return LLMResponse("model_unavailable", duration_s=time.perf_counter() - start,
                               error_message=type(e).__name__)
        except Exception as e:  # transport/decoding failures outside the SDK hierarchy
            return LLMResponse("model_unavailable", duration_s=time.perf_counter() - start,
                               error_message=type(e).__name__)
        duration = time.perf_counter() - start
        usage = getattr(resp, "usage", None)
        details = getattr(usage, "completion_tokens_details", None)
        choices = getattr(resp, "choices", None) or []
        message = getattr(choices[0], "message", None) if choices else None
        text = getattr(message, "content", None)
        if not isinstance(text, str) or not text:
            text = None  # malformed or empty provider reply
        return LLMResponse(
            status="ok" if text else "invalid_json",
            text=text,
            prompt_tokens=_count(getattr(usage, "prompt_tokens", None)),
            completion_tokens=_count(getattr(usage, "completion_tokens", None)),
            reasoning_tokens=_count(getattr(details, "reasoning_tokens", None)),
            duration_s=duration,
            error_message=None if text else "empty or malformed reply",
        )


def _count(value):
    """Token usage is optional provider metadata; anything but an int is unknown."""
    return value if type(value) is int else None


def make_openrouter_client(model_path=None, budgets_path=None) -> OpenRouterClient:
    """The shared client for FAA, BNCA and MFAA, built from config/model.yaml and
    config/budgets.yaml. Reads the API key; makes no network request."""
    from echo_iov.agents.config import load_budgets, load_model_config
    cfg = load_model_config(model_path) if model_path else load_model_config()
    budgets = load_budgets(budgets_path) if budgets_path else load_budgets()
    return OpenRouterClient(cfg, budgets)


@dataclass
class FakeLLM:
    """Scripted test double. Each reply is a string (returned as model text),
    an LLMResponse (returned as is), or a callable(messages) -> either."""
    replies: list
    model_name: str = "fake-llm"
    calls: list = field(default_factory=list)

    def describe(self) -> dict:
        return {"name": self.model_name, "provider": "fake (scripted test replies)"}

    def complete(self, messages, *, schema, schema_name, seed) -> LLMResponse:
        self.calls.append({"messages": messages, "schema_name": schema_name, "seed": seed})
        if not self.replies:
            raise AssertionError("FakeLLM ran out of scripted replies")
        reply = self.replies.pop(0)
        if callable(reply):
            reply = reply(messages)
        if isinstance(reply, LLMResponse):
            return reply
        return LLMResponse("ok", text=reply, prompt_tokens=0, completion_tokens=0)
