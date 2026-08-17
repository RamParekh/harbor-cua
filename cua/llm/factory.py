from __future__ import annotations

from cua.llm.gemini_client import GeminiClient
from cua.llm.openai_client import OpenAIClient
from cua.settings import Settings


def make_llm(settings: Settings):
    provider = settings.llm_provider.lower()
    if provider == "gemini":
        if not settings.gemini_api_key:
            raise RuntimeError("GEMINI_API_KEY is missing")
        return GeminiClient(settings.gemini_api_key, settings.gemini_model)
    if not settings.openai_api_key:
        raise RuntimeError("OPENAI_API_KEY is missing")
    return OpenAIClient(settings.openai_api_key, settings.openai_model)
