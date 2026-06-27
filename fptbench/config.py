"""Configuration loading: .env secrets + YAML configs with ${ENV} expansion."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

# Project root = parent of the fptbench package directory.
ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "configs"
DATA_DIR = ROOT / "data"

_ENV_RE = re.compile(r"\$\{([A-Z0-9_]+)\}")


def _expand(value: Any) -> Any:
    """Recursively replace ${ENV_VAR} with the environment value."""
    if isinstance(value, str):
        def sub(m: re.Match[str]) -> str:
            var = m.group(1)
            got = os.environ.get(var)
            if got is None:
                raise KeyError(f"Required env var {var} is not set (check .env)")
            return got
        return _ENV_RE.sub(sub, value)
    if isinstance(value, list):
        return [_expand(v) for v in value]
    if isinstance(value, dict):
        return {k: _expand(v) for k, v in value.items()}
    return value


def load_env() -> None:
    """Load .env from the project root if present."""
    load_dotenv(ROOT / ".env")


@dataclass
class ModelSpec:
    name: str
    litellm_model: str
    api_key: str
    api_base: str | None = None
    price_in_per_mtok: float = 0.0
    price_out_per_mtok: float = 0.0

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "ModelSpec":
        return cls(
            name=d["name"],
            litellm_model=d["litellm_model"],
            api_key=d["api_key"],
            api_base=d.get("api_base"),
            price_in_per_mtok=float(d.get("price_in_per_mtok", 0.0)),
            price_out_per_mtok=float(d.get("price_out_per_mtok", 0.0)),
        )


@dataclass
class ModelsConfig:
    solvers: list[ModelSpec]
    taskgen: ModelSpec


@dataclass
class RunConfig:
    max_steps: int = 40
    token_budget: int = 250000
    timeout_sec: int = 1200
    scaffold: str = "bash-only"
    environment: str = "docker"
    mining: dict[str, Any] = field(default_factory=dict)
    resolve_threshold: float = 0.40   # aggregate match-rate cutoff for recommendation
    match_threshold: float = 0.50     # per-task similarity cutoff for `matched`


def load_models(path: Path | None = None) -> ModelsConfig:
    load_env()
    path = path or CONFIG_DIR / "models.yaml"
    raw = _expand(yaml.safe_load(path.read_text()))
    return ModelsConfig(
        solvers=[ModelSpec.from_dict(d) for d in raw["solvers"]],
        taskgen=ModelSpec.from_dict(raw["taskgen"]),
    )


def load_run(path: Path | None = None) -> RunConfig:
    load_env()
    path = path or CONFIG_DIR / "run.yaml"
    raw = yaml.safe_load(path.read_text())
    budget = raw.get("budget", {})
    return RunConfig(
        max_steps=int(budget.get("max_steps", 40)),
        token_budget=int(budget.get("token_budget", 250000)),
        timeout_sec=int(budget.get("timeout_sec", 1200)),
        scaffold=raw.get("scaffold", "bash-only"),
        environment=raw.get("environment", "docker"),
        mining=raw.get("mining", {}),
        resolve_threshold=float(raw.get("aggregate", {}).get("resolve_threshold", 0.40)),
        match_threshold=float(raw.get("aggregate", {}).get("match_threshold", 0.50)),
    )
