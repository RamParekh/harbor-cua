from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from cua.artifact.schema import ActionRequest


@dataclass
class InterventionRequest:
    id: str
    run_id: str
    goal: str
    step_id: str | None
    reason: str
    screenshot: str | None
    created_at: str
    human_actions: list[dict[str, Any]] = field(default_factory=list)
    resolved: bool = False


class ControlPlane:
    """Pause automation, keep the same Playwright session, resume after a human acts."""

    def __init__(self) -> None:
        self.interventions: dict[str, InterventionRequest] = {}
        self._resume: dict[str, asyncio.Event] = {}
        self._paused: dict[str, bool] = {}

    def is_paused(self, run_id: str) -> bool:
        return self._paused.get(run_id, False)

    async def escalate(
        self,
        *,
        run_id: str,
        goal: str,
        step_id: str | None,
        reason: str,
        screenshot: Path | None,
        wait: bool = True,
        timeout_s: float = 300,
    ) -> InterventionRequest:
        iid = uuid.uuid4().hex[:10]
        req = InterventionRequest(
            id=iid,
            run_id=run_id,
            goal=goal,
            step_id=step_id,
            reason=reason,
            screenshot=str(screenshot) if screenshot else None,
            created_at=datetime.now(timezone.utc).isoformat(),
        )
        self.interventions[iid] = req
        self._paused[run_id] = True
        event = asyncio.Event()
        self._resume[run_id] = event
        if wait:
            try:
                await asyncio.wait_for(event.wait(), timeout=timeout_s)
            except TimeoutError:
                req.reason += " (timed out waiting for operator)"
        return req

    def record_human(self, run_id: str, action: dict[str, Any]) -> None:
        for req in self.interventions.values():
            if req.run_id == run_id and not req.resolved:
                req.human_actions.append(action)
                return

    def resume(self, run_id: str) -> None:
        self._paused[run_id] = False
        for req in self.interventions.values():
            if req.run_id == run_id:
                req.resolved = True
        event = self._resume.get(run_id)
        if event:
            event.set()

    async def apply_human_action(self, surface, action: ActionRequest) -> None:
        await surface.act(action)
        self.record_human("live", {"action": action.model_dump()})


CONTROL = ControlPlane()
