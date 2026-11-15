"""Load config/model.yaml and config/budgets.yaml into small typed objects.

No secrets live in these files. The API key is read from the environment only
when a real client is built (see llm_client.py).
"""

import os
from dataclasses import dataclass
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]
MODEL_PATH = ROOT / "config" / "model.yaml"
BUDGETS_PATH = ROOT / "config" / "budgets.yaml"


class ConfigError(ValueError):
    """A configuration file is missing a key or has an invalid value."""


@dataclass(frozen=True)
class ModelConfig:
    provider: str
    model: str
    base_url: str
    api_key_env: str
    temperature: float
    seeds: tuple
    reasoning_effort: str
    max_output_tokens: int
    json_schema_output: bool


@dataclass(frozen=True)
class Budgets:
    max_llm_calls_per_case: int
    max_tool_calls_per_agent: int
    max_retries_per_call: int
    challenge_rounds: int
    llm_timeout_s: float


def _read(path: Path, expected: set) -> dict:
    with open(path, encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    if set(data) != expected:
        raise ConfigError(f"{path.name}: keys must be exactly {sorted(expected)}")
    return data


def load_model_config(path: Path = MODEL_PATH) -> ModelConfig:
    d = _read(path, {f for f in ModelConfig.__dataclass_fields__})
    d["seeds"] = tuple(d["seeds"])
    cfg = ModelConfig(**d)
    if not 0 <= cfg.temperature <= 2:
        raise ConfigError("temperature must be in [0, 2]")
    if cfg.reasoning_effort not in ("low", "medium", "high"):
        raise ConfigError("reasoning_effort must be low, medium or high")
    if not cfg.seeds or not all(type(s) is int for s in cfg.seeds):
        raise ConfigError("seeds must be a non-empty list of integers")
    # .env may also name a model; it must not silently disagree with this file.
    env_model = os.getenv("OPENROUTER_MODEL")
    if env_model and env_model != cfg.model:
        raise ConfigError("OPENROUTER_MODEL in the environment differs from model.yaml")
    return cfg


def load_budgets(path: Path = BUDGETS_PATH) -> Budgets:
    b = Budgets(**_read(path, {f for f in Budgets.__dataclass_fields__}))
    ints = ("max_llm_calls_per_case", "max_tool_calls_per_agent",
            "max_retries_per_call", "challenge_rounds")
    if any(type(getattr(b, n)) is not int or getattr(b, n) < 0 for n in ints):
        raise ConfigError("budget counts must be non-negative integers")
    if b.challenge_rounds > 1:
        raise ConfigError("only one challenge round is supported")
    if not b.llm_timeout_s > 0:
        raise ConfigError("llm_timeout_s must be positive")
    return b
