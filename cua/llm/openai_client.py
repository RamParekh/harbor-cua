from __future__ import annotations

import json

from openai import AsyncOpenAI

from cua.artifact.schema import Decision, Observation
from cua.llm.prompts import SYSTEM, user_prompt


class OpenAIClient:
    def __init__(self, api_key: str, model: str) -> None:
        self.client = AsyncOpenAI(api_key=api_key)
        self.model = model

    async def decide(self, *, goal: str, observation: Observation, history: list[str]) -> Decision:
        response = await self.client.chat.completions.create(
            model=self.model,
            temperature=0,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": user_prompt(goal, observation, history)},
            ],
        )
        raw = response.choices[0].message.content or "{}"
        return Decision.model_validate(json.loads(raw))
