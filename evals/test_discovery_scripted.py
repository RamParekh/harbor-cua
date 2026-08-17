import pytest

from cua.agent import DiscoveryAgent
from cua.observe import RunLog
from cua.policy import Redactor, load_policy
from cua.settings import ROOT
from cua.surface.web_a11y import WebA11ySurface
from evals.scripted_llm import ScriptedLLM


@pytest.mark.asyncio
async def test_scripted_discovery_emits_artifact(core_server, tmp_path):
    policy = load_policy(ROOT / "policy.yaml")
    log = RunLog(tmp_path / "run.jsonl", Redactor(["12345"]))
    surface, _, _ = await WebA11ySurface.launch(headless=True)
    try:
        agent = DiscoveryAgent(surface, ScriptedLLM(), policy, log, tmp_path, escalate_on_stuck=False)
        result, path = await agent.run(
            goal="look up member 12345 and read savings balance",
            entry_url=f"{core_server}/harbor/",
            params={"member_id": "12345"},
            capability_id="lookup_member_savings",
            title="lookup",
        )
    finally:
        await surface.close()
    assert result.kind.value == "success"
    assert path is not None
    assert "savings_balance" in result.outputs
