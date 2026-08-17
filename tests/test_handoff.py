import asyncio

import pytest

from cua.escalation import ControlPlane


@pytest.mark.asyncio
async def test_operator_resume_unpauses_same_run():
    plane = ControlPlane()

    async def operator() -> None:
        await asyncio.sleep(0.05)
        plane.record_human("run1", {"type": "click", "name": "Continue"})
        plane.resume("run1")

    asyncio.create_task(operator())
    req = await plane.escalate(
        run_id="run1",
        goal="lookup",
        step_id="s2",
        reason="stuck",
        screenshot=None,
        wait=True,
        timeout_s=2,
    )
    assert req.resolved is True
    assert plane.is_paused("run1") is False
    assert req.human_actions[0]["name"] == "Continue"
