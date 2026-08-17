from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    openai_api_key: str = ""
    openai_model: str = "gpt-4.1-mini"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.0-flash"
    llm_provider: str = "openai"
    core_base_url: str = "http://127.0.0.1:8765"
    headless: bool = True
    evidence_dir: Path = ROOT / "evidence"
    capabilities_dir: Path = ROOT / "capabilities"
    policy_path: Path = ROOT / "policy.yaml"


def get_settings() -> Settings:
    return Settings()
