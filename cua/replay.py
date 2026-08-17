from __future__ import annotations

import uuid
from pathlib import Path

from cua.artifact.schema import (
    ActionRequest,
    ActionType,
    Capability,
    ResultKind,
    ReplayResult,
    RiskClass,
)
from cua.artifact.store import apply_overlay, substitute
from cua.escalation import CONTROL
from cua.observe import RunLog
from cua.policy import Policy, Redactor, check_action
from cua.surface.web_a11y import WebA11ySurface


class ReplayEngine:
    def __init__(
        self,
        surface: WebA11ySurface,
        policy: Policy,
        log: RunLog,
        evidence_dir: Path,
        *,
        confirm_irreversible: bool = False,
        escalate_on_stuck: bool = False,
        run_id: str | None = None,
        goal: str = "",
    ) -> None:
        self.surface = surface
        self.policy = policy
        self.log = log
        self.evidence_dir = evidence_dir
        self.confirm_irreversible = confirm_irreversible
        self.escalate_on_stuck = escalate_on_stuck
        self.run_id = run_id or uuid.uuid4().hex[:8]
        self.goal = goal
        self.recovery_counts: dict[str, int] = {}

    async def run(self, cap: Capability, params: dict[str, str], tenant_id: str | None = None) -> ReplayResult:
        cap = apply_overlay(cap, tenant_id)
        self.evidence_dir.mkdir(parents=True, exist_ok=True)
        self.log.emit("replay_start", capability=cap.capability_id, tenant=tenant_id, run_id=self.run_id)

        nav = check_action(
            self.policy,
            action_type="navigate",
            control_name=None,
            current_url=cap.entry_url,
        )
        if not nav.allowed:
            return await self._fail("policy", nav.reason, expected="allowlisted origin", observed=cap.entry_url)

        await self.surface.goto(cap.entry_url)
        outputs: dict[str, str] = {}
        recovered: list[str] = []

        for step in cap.steps:
            outcome = await self._business_outcome(cap, step.id)
            if outcome:
                return outcome

            rec = await self._recover(cap)
            if rec:
                recovered.append(rec)

            if step.risk_class == RiskClass.irreversible and not self.confirm_irreversible:
                handed = await self._handoff(step.id, "irreversible step requires a human")
                if handed is not None:
                    return handed
                self.confirm_irreversible = True
                self.log.emit("handoff_resume", step=step.id, note="operator approved irreversible step")

            value = substitute(step.value, params)
            target = step.target
            name = None
            if target and target.strategies:
                name = target.strategies[0].name
            decision = check_action(
                self.policy,
                action_type=step.action.value,
                control_name=name,
                current_url=await self.surface.current_url(),
                confirm_irreversible=self.confirm_irreversible,
            )
            self.log.emit("policy", step=step.id, allowed=decision.allowed, reason=decision.reason)
            if not decision.allowed:
                if decision.requires_human:
                    handed = await self._handoff(step.id, decision.reason)
                    if handed is not None:
                        return handed
                    self.confirm_irreversible = True
                    decision = check_action(
                        self.policy,
                        action_type=step.action.value,
                        control_name=name,
                        current_url=await self.surface.current_url(),
                        confirm_irreversible=True,
                    )
                    if not decision.allowed:
                        return await self._fail(
                            step.id, decision.reason, expected="policy allow", observed=decision.reason
                        )
                else:
                    return await self._fail(
                        step.id, decision.reason, expected="policy allow", observed=decision.reason
                    )

            action = ActionRequest(
                type=step.action,
                target=target,
                value=value,
                extract_as=step.extract_as,
                url=value if step.action == ActionType.navigate else None,
            )
            try:
                extracted = await self.surface.act(action)
            except Exception as exc:
                outcome = await self._business_outcome(cap, step.id)
                if outcome:
                    return outcome
                if self.escalate_on_stuck:
                    handed = await self._handoff(step.id, str(exc))
                    if handed is None:
                        self.log.emit("handoff_resume", step=step.id, note="retrying step after operator")
                        continue
                    return handed
                return await self._fail(step.id, str(exc), expected=step.notes or step.action.value, observed=str(exc))

            if extracted is not None and step.extract_as:
                outputs[step.extract_as] = extracted

            self.log.emit("step", step=step.id, action=step.action.value, locator=name)

            if step.checkpoint:
                cp = step.checkpoint
                text = await self.surface.visible_text()
                outcome = await self._business_outcome(cap, step.id)
                if outcome:
                    return outcome
                ok = await self.surface.wait_for_checkpoint(cp.role, cp.name, cp.text_contains, cp.timeout_ms)
                if not ok and not _checkpoint_optional_after_outcome(text):
                    if self.escalate_on_stuck:
                        handed = await self._handoff(
                            step.id,
                            "checkpoint missed",
                        )
                        if handed is None:
                            if await self.surface.wait_for_checkpoint(
                                cp.role, cp.name, cp.text_contains, cp.timeout_ms
                            ):
                                self.log.emit("handoff_resume", step=step.id, note="checkpoint held after operator")
                                continue
                        else:
                            return handed
                    return await self._fail(
                        step.id,
                        "checkpoint missed",
                        expected=cp.description or cp.name,
                        observed=text[:400],
                    )

        success = cap.success_checkpoint
        ok = await self.surface.wait_for_checkpoint(
            success.role, success.name, success.text_contains, success.timeout_ms
        )
        outcome = await self._business_outcome(cap, "success")
        if outcome:
            return outcome
        if not ok:
            return await self._fail(
                "success",
                "success checkpoint missed",
                expected=success.description,
                observed=(await self.surface.visible_text())[:400],
            )

        result = ReplayResult(
            kind=ResultKind.success if not recovered else ResultKind.recovered,
            capability_id=cap.capability_id,
            outputs=outputs,
            message="ok" if not recovered else f"ok after {recovered}",
            recovered=recovered,
            evidence_dir=str(self.evidence_dir),
        )
        self.log.emit("replay_end", **result.model_dump())
        return result

    async def _business_outcome(self, cap: Capability, step_id: str) -> ReplayResult | None:
        text = await self.surface.visible_text()
        for expected in cap.expected_outcomes:
            if expected.when_text_contains.lower() in text.lower():
                result = ReplayResult(
                    kind=ResultKind.business_outcome,
                    capability_id=cap.capability_id,
                    outcome_code=expected.code,
                    message=expected.message,
                    step_id=step_id,
                    expected=expected.when_text_contains,
                    observed=expected.when_text_contains,
                    evidence_dir=str(self.evidence_dir),
                )
                self.log.emit("business_outcome", **result.model_dump())
                return result
        return None

    async def _recover(self, cap: Capability) -> str | None:
        text = await self.surface.visible_text()
        for rec in cap.recoveries:
            if rec.when_text_contains.lower() not in text.lower():
                continue
            used = self.recovery_counts.get(rec.id, 0)
            if used >= rec.max_times:
                continue
            action = ActionRequest(type=rec.action, target=rec.target)
            await self.surface.act(action)
            self.recovery_counts[rec.id] = used + 1
            self.log.emit("recovered", recovery=rec.id)
            return rec.id
        return None

    async def _fail(self, step_id: str, message: str, expected: str | None, observed: str | None) -> ReplayResult:
        shot = self.evidence_dir / f"fail_{step_id}.png"
        snap = self.evidence_dir / f"fail_{step_id}.a11y.txt"
        try:
            await self.surface.screenshot(shot)
            obs = await self.surface.snapshot()
            snap.write_text(obs.aria_snapshot, encoding="utf-8")
        except Exception:
            pass
        result = ReplayResult(
            kind=ResultKind.hard_failure,
            capability_id="",
            message=message,
            step_id=step_id,
            expected=expected,
            observed=observed,
            evidence_dir=str(self.evidence_dir),
        )
        self.log.emit("hard_failure", **result.model_dump())
        return result

    async def _handoff(self, step_id: str, reason: str) -> ReplayResult | None:
        """Pause the live session. None means the operator resumed; continue the run."""
        result = await self._escalate(step_id, reason)
        if self.escalate_on_stuck and not CONTROL.is_paused(self.run_id):
            self.log.emit("handoff_resume", step=step_id, intervention_id=result.intervention_id)
            return None
        return result

    async def _escalate(self, step_id: str, reason: str) -> ReplayResult:
        shot = self.evidence_dir / "escalation.png"
        try:
            await self.surface.screenshot(shot)
        except Exception:
            shot = None
        req = await CONTROL.escalate(
            run_id=self.run_id,
            goal=self.goal,
            step_id=step_id,
            reason=reason,
            screenshot=shot,
            wait=self.escalate_on_stuck,
        )
        result = ReplayResult(
            kind=ResultKind.escalated,
            capability_id="",
            message=reason,
            step_id=step_id,
            intervention_id=req.id,
            evidence_dir=str(self.evidence_dir),
        )
        self.log.emit("escalated", **result.model_dump(), human_actions=req.human_actions)
        return result


def _checkpoint_optional_after_outcome(text: str) -> bool:
    return False
