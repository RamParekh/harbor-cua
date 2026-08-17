from __future__ import annotations

import json

from google import genai
from google.genai import types

from cua.artifact.schema import Decision, Observation
from cua.llm.prompts import SYSTEM, user_prompt


class GeminiClient:
    def __init__(self, api_key: str, model: str) -> None:
        self.client = genai.Client(api_key=api_key)
        self.model = model

    async def decide(self, *, goal: str, observation: Observation, history: list[str]) -> Decision:
        response = self.client.models.generate_content(
            model=self.model,
            contents=user_prompt(goal, observation, history),
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM,
                temperature=0,
                response_mime_type="application/json",
            ),
        )
        raw = response.text or "{}"
        return Decision.model_validate(json.loads(raw))
