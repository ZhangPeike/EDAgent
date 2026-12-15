"""Global config: ~/.config/hwagent/config.yaml plus env overrides."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import yaml

DEFAULT_CONFIG_PATH = Path.home() / ".config" / "hwagent" / "config.yaml"


@dataclass(frozen=True)
class Config:
    base_url: str | None = None
    api_key: str | None = None
    model: str = "deepseek-chat"
    rules_dir: str = "hardware-knowledge/interfaces"
    parts_catalog: str = "hardware-knowledge/parts/catalog.json"
    ess: dict | None = None

    @property
    def llm_enabled(self) -> bool:
        return bool(self.base_url and self.api_key)


def load_config(path: str | Path | None = None) -> Config:
    env_path = os.environ.get("HWAGENT_CONFIG")
    path = Path(path) if path else (Path(env_path) if env_path else DEFAULT_CONFIG_PATH)
    doc: dict = {}
    if path.exists():
        loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            doc = loaded
    llm = doc.get("llm") or {}
    env = os.environ
    return Config(
        base_url=env.get("HWAGENT_LLM_BASE_URL") or llm.get("base_url"),
        api_key=env.get("HWAGENT_LLM_API_KEY") or llm.get("api_key"),
        model=env.get("HWAGENT_LLM_MODEL") or llm.get("model") or "deepseek-chat",
        rules_dir=doc.get("rules_dir", "hardware-knowledge/interfaces"),
        parts_catalog=doc.get("parts_catalog", "hardware-knowledge/parts/catalog.json"),
        ess=doc.get("ess") or None,
    )
