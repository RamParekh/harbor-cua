from __future__ import annotations

import uuid
from pathlib import Path

from cua.artifact.compile import compile_capability
from cua.artifact.schema import ActionRequest, ResultKind, ReplayResult
from cua.artifact.store import dump_capability
from cua.settings import ROOT
from cua.escalation import CONTROL
from cua.observe import RunLog
from cua.policy import Policy, Redactor, check_action
from cua.surface.web_a11y import WebA11ySurface


class DiscoveryAgent:
    def __init__(
        self,
        surface: WebA11ySurface,
        llm,
        policy: Policy,
        log: RunLog,
        evidence_dir: Path,
        *,
        run_id: str | None = None,
        confirm_irreversible: bool = False,
        escalate_on_stuck: bool = True,
    ) -> None:
        self.surface = surface
        self.llm = llm
        self.policy = policy
        self.log = log
        self.evidence_dir = evidence_dir
        self.run_id = run_id or uuid.uuid4().hex[:8]
        self.confirm_irreversible = confirm_irreversible
        self.escalate_on_stuck = escalate_on_stuck

    async def run(
        self,
        *,
        goal: str,
        entry_url: str,
        params: dict[str, str],
        capability_id: str,
        title: str,
        max_steps: int | None = None,
    ) -> tuple[ReplayResult, Path | None]:
        self.evidence_dir.mkdir(parents=True, exist_ok=True)
        nav = check_action(self.policy, action_type="navigate", control_name=None, current_url=entry_url)
        if not nav.allowed:
            return ReplayResult(kind=ResultKind.hard_failure, capability_id=capability_id, message=nav.reason), None

        await self.surface.goto(entry_url)
        history: list[str] = []
        recorded: list[ActionRequest] = []
        outputs: dict[str, str] = {}
        limit = max_steps or self.policy.max_steps

        for i in range(limit):
            obs = await self.surface.snapshot()
            (self.evidence_dir / f"step_{i:02d}.a11y.txt").write_text(obs.aria_snapshot, encoding="utf-8")
            await self.surface.screenshot(self.evidence_dir / f"step_{i:02d}.png")
            self.log.emit("observe", step=i, url=obs.url, alerts=obs.alerts)

            decision = await self.llm.decide(goal=goal, observation=obs, history=history)
            self.log.emit("decide", step=i, kind=decision.kind, thought=decision.thought)

            if decision.kind == "done":
                if decision.outputs:
                    outputs.update({k: str(v) for k, v in decision.outputs.items()})
                if decision.outcome_code:
                    result = ReplayResult(
                        kind=ResultKind.business_outcome,
                        capability_id=capability_id,
                        outcome_code=decision.outcome_code,
                        message=decision.thought,
                        outputs=outputs,
                        evidence_dir=str(self.evidence_dir),
                    )
                    return result, None
                path = self._save(capability_id, title, goal, entry_url, params, recorded, list(outputs))
                return (
                    ReplayResult(
                        kind=ResultKind.success,
                        capability_id=capability_id,
                        outputs=outputs,
                        message="discovered",
                        evidence_dir=str(self.evidence_dir),
                    ),
                    path,
                )

            if decision.kind == "escalate" or decision.action is None:
                shot = self.evidence_dir / "escalation.png"
                await self.surface.screenshot(shot)
                req = await CONTROL.escalate(
                    run_id=self.run_id,
                    goal=goal,
                    step_id=str(i),
                    reason=decision.escalate_reason or decision.thought,
                    screenshot=shot,
                    wait=self.escalate_on_stuck,
                )
                if self.escalate_on_stuck and not CONTROL.is_paused(self.run_id):
                    history.append(f"operator resumed after: {req.reason}")
                    continue
                return (
                    ReplayResult(
                        kind=ResultKind.escalated,
                        capability_id=capability_id,
                        message=req.reason,
                        intervention_id=req.id,
                        evidence_dir=str(self.evidence_dir),
                    ),
                    None,
                )

            action = decision.action
            name = None
            if action.target and action.target.strategies:
                name = action.target.strategies[0].name
            pol = check_action(
                self.policy,
                action_type=action.type.value,
                control_name=name,
                current_url=await self.surface.current_url(),
                confirm_irreversible=self.confirm_irreversible,
            )
            if not pol.allowed:
                self.log.emit("policy_block", reason=pol.reason)
                if pol.requires_human:
                    shot = self.evidence_dir / "escalation.png"
                    await self.surface.screenshot(shot)
                    req = await CONTROL.escalate(
                        run_id=self.run_id,
                        goal=goal,
                        step_id=str(i),
                        reason=pol.reason,
                        screenshot=shot,
                        wait=self.escalate_on_stuck,
                    )
                    if self.escalate_on_stuck and not CONTROL.is_paused(self.run_id):
                        self.confirm_irreversible = True
                        history.append(f"operator approved: {pol.reason}")
                        continue
                    return (
                        ReplayResult(
                            kind=ResultKind.escalated,
                            capability_id=capability_id,
                            message=pol.reason,
                            intervention_id=req.id,
                            evidence_dir=str(self.evidence_dir),
                        ),
                        None,
                    )
                return ReplayResult(kind=ResultKind.hard_failure, capability_id=capability_id, message=pol.reason), None

            extracted = await self.surface.act(action)
            if extracted is not None and action.extract_as:
                outputs[action.extract_as] = extracted
                action = action.model_copy(update={"value": extracted})
            recorded.append(action)
            history.append(f"{action.type.value} {name or ''} {action.value or ''}".strip())

        return ReplayResult(kind=ResultKind.hard_failure, capability_id=capability_id, message="max steps"), None

    def _save(
        self,
        capability_id: str,
        title: str,
        goal: str,
        entry_url: str,
        params: dict[str, str],
        recorded: list[ActionRequest],
        outputs_wanted: list[str],
    ) -> Path:
        cap = compile_capability(
            capability_id=capability_id,
            title=title,
            description=goal,
            entry_url=entry_url,
            vendor_app="harbor.core",
            actions=recorded,
            params=params,
            outputs_wanted=outputs_wanted or ["savings_balance"],
            recorded_from=f"discovery:{self.run_id}",
        )
        discovered = self.evidence_dir / "artifact.yaml"
        dump_capability(cap, discovered)
        dump_capability(cap, ROOT / "capabilities" / f"{capability_id}.discovered.yaml")
        return discovered
