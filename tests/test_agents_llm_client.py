"""LLM client tests. No network: the OpenAI SDK is replaced by a stub."""

from types import SimpleNamespace

import openai
import pytest

from echo_iov.agents.config import load_budgets, load_model_config
from echo_iov.agents.llm_client import FakeLLM, LLMResponse, OpenRouterClient


class StubSDK:
    def __init__(self, result=None, error=None):
        self.kwargs = None
        self._result, self._error = result, error
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.kwargs = kwargs
        if self._error:
            raise self._error
        return self._result


def _reply(text):
    usage = SimpleNamespace(prompt_tokens=11, completion_tokens=7,
                            completion_tokens_details=SimpleNamespace(reasoning_tokens=3))
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text))],
                           usage=usage)


@pytest.fixture
def cfg(monkeypatch):
    monkeypatch.delenv("OPENROUTER_MODEL", raising=False)
    return load_model_config(), load_budgets()


def test_request_uses_shared_model_and_schema(cfg):
    sdk = StubSDK(_reply('{"a": 1}'))
    client = OpenRouterClient(*cfg, sdk=sdk)
    r = client.complete([{"role": "user", "content": "hi"}],
                        schema={"type": "object"}, schema_name="PhaseAOutput", seed=2)
    k = sdk.kwargs
    assert k["model"] == "openai/gpt-oss-120b"
    assert k["seed"] == 2
    assert k["response_format"]["json_schema"]["name"] == "PhaseAOutput"
    assert k["extra_body"]["reasoning"] == {"effort": "low", "exclude": True}
    assert r.status == "ok" and r.text == '{"a": 1}'
    assert (r.prompt_tokens, r.completion_tokens, r.reasoning_tokens) == (11, 7, 3)


def test_empty_reply_is_invalid_json(cfg):
    r = OpenRouterClient(*cfg, sdk=StubSDK(_reply(None))).complete(
        [], schema={}, schema_name="x", seed=None)
    assert r.status == "invalid_json"


def test_timeout_maps_to_error_code(cfg):
    err = openai.APITimeoutError.__new__(openai.APITimeoutError)  # no HTTP objects needed
    r = OpenRouterClient(*cfg, sdk=StubSDK(error=err)).complete(
        [], schema={}, schema_name="x", seed=None)
    assert r.status == "timeout"


def test_connection_error_maps_to_model_unavailable(cfg):
    err = openai.APIConnectionError.__new__(openai.APIConnectionError)
    r = OpenRouterClient(*cfg, sdk=StubSDK(error=err)).complete(
        [], schema={}, schema_name="x", seed=None)
    assert r.status == "model_unavailable"


def test_fake_llm_scripts_and_records():
    fake = FakeLLM(["one", LLMResponse("timeout")])
    assert fake.complete([], schema={}, schema_name="s", seed=1).text == "one"
    assert fake.complete([], schema={}, schema_name="s", seed=1).status == "timeout"
    assert len(fake.calls) == 2
