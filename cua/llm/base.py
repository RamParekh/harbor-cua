from __future__ import annotations

from typing import Protocol

from cua.artifact.schema import Decision, Observation


class LLMClient(Protocol):
    async def decide(self, *, goal: str, observation: Observation, history: list[str]) -> Decision: ...
