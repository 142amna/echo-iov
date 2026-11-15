import pytest

from echo_iov.agents.config import (
    ConfigError, load_budgets, load_model_config,
)


def test_model_config_loads(monkeypatch):
    monkeypatch.delenv("OPENROUTER_MODEL", raising=False)
    cfg = load_model_config()
    assert cfg.model == "openai/gpt-oss-120b"
    assert cfg.base_url == "https://openrouter.ai/api/v1"
    assert cfg.api_key_env == "OPENROUTER_API_KEY"
    assert cfg.seeds == (1, 2, 3)


def test_env_model_must_match(monkeypatch):
    monkeypatch.setenv("OPENROUTER_MODEL", "some/other-model")
    with pytest.raises(ConfigError):
        load_model_config()


def test_budgets_load():
    b = load_budgets()
    assert b.max_llm_calls_per_case == 9
    assert b.max_tool_calls_per_agent == 2
    assert b.max_retries_per_call == 1
    assert b.challenge_rounds == 1


def test_unknown_key_rejected(tmp_path):
    p = tmp_path / "budgets.yaml"
    p.write_text("max_llm_calls_per_case: 9\nsurprise: 1\n", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_budgets(p)
