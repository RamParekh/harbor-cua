from __future__ import annotations

import json
from cua.artifact.store import load_capability
from cua.escalation import CONTROL
from cua.observe import RunLog
from cua.policy import Redactor, load_policy
from cua.replay import ReplayEngine
from cua.settings import get_settings
from cua.surface.web_a11y import WebA11ySurface


async def capture_evidence(core_url: str) -> None:
    """Write /evidence artifacts for discovery-shaped replay, failure, overlay, HITL."""
    settings = get_settings()
    policy = load_policy(settings.policy_path)
    cap = load_capability(settings.capabilities_dir / "lookup_member_savings.yaml")
    cases = [
        ("replay_success", "12345", None, False),
        ("replay_not_found", "00000", None, False),
        ("replay_validation", "12ab", None, False),
        ("replay_pioneer", "12345", "pioneer", False),
    ]
    for name, member_id, tenant, _ in cases:
        dest = settings.evidence_dir / name
        dest.mkdir(parents=True, exist_ok=True)
        log = RunLog(dest / "run.jsonl", Redactor([member_id]))
        surface, _, _ = await WebA11ySurface.launch(headless=True)
        try:
            engine = ReplayEngine(surface, policy, log, dest, run_id=name, goal=cap.title)
            result = await engine.run(cap, {"member_id": member_id}, tenant_id=tenant)
            await surface.screenshot(dest / "final.png")
            (dest / "result.json").write_text(json.dumps(result.model_dump(), indent=2), encoding="utf-8")
        finally:
            await surface.close()

    hitl = settings.evidence_dir / "hitl"
    hitl.mkdir(parents=True, exist_ok=True)
    log = RunLog(hitl / "run.jsonl", Redactor([]))
    surface, _, _ = await WebA11ySurface.launch(headless=True)
    try:
        await surface.goto(f"{core_url}/harbor/")
        await surface.screenshot(hitl / "session.png")
        engine = ReplayEngine(surface, policy, log, hitl, escalate_on_stuck=False, run_id="hitl", goal="hitl")
        result = await engine._escalate("demo", "operator must take the live session")  # noqa: SLF001
        CONTROL.record_human("hitl", {"type": "click", "name": "Continue", "note": "recorded operator action"})
        CONTROL.resume("hitl")
        (hitl / "intervention.json").write_text(
            json.dumps(
                {
                    "result": result.model_dump(),
                    "interventions": [r.__dict__ for r in CONTROL.interventions.values() if r.run_id == "hitl"],
                },
                indent=2,
                default=str,
            ),
            encoding="utf-8",
        )
    finally:
        await surface.close()

    expired = settings.evidence_dir / "replay_session_expired"
    expired.mkdir(parents=True, exist_ok=True)
    log = RunLog(expired / "run.jsonl", Redactor(["12345"]))
    cap_to = cap.model_copy(update={"entry_url": f"{core_url}/harbor/search?force_timeout=1"})
    surface, _, _ = await WebA11ySurface.launch(headless=True)
    try:
        engine = ReplayEngine(surface, policy, log, expired, run_id="timeout", goal=cap.title)
        result = await engine.run(cap_to, {"member_id": "12345"})
        await surface.screenshot(expired / "final.png")
        (expired / "result.json").write_text(json.dumps(result.model_dump(), indent=2), encoding="utf-8")
    finally:
        await surface.close()

    from cua.agent import DiscoveryAgent
    from cua.catalog import tool_schemas
    from evals.scripted_llm import ScriptedLLM

    catalog_dir = settings.evidence_dir / "catalog"
    catalog_dir.mkdir(parents=True, exist_ok=True)
    (catalog_dir / "tools.json").write_text(json.dumps(tool_schemas(), indent=2), encoding="utf-8")

    loop_dir = settings.evidence_dir / "discovery_loop"
    loop_dir.mkdir(parents=True, exist_ok=True)
    log = RunLog(loop_dir / "run.jsonl", Redactor(["12345"]))
    surface, _, _ = await WebA11ySurface.launch(headless=True)
    try:
        agent = DiscoveryAgent(
            surface, ScriptedLLM(), policy, log, loop_dir, run_id="scripted", escalate_on_stuck=False
        )
        result, path = await agent.run(
            goal="look up member 12345 and read their current savings balance",
            entry_url=f"{core_url}/harbor/",
            params={"member_id": "12345"},
            capability_id="lookup_member_savings",
            title="Look up member savings balance",
        )
        (loop_dir / "result.json").write_text(json.dumps(result.model_dump(), indent=2), encoding="utf-8")
        (loop_dir / "NOTE.txt").write_text(
            "This folder is the observe→decide→act loop with a scripted Decision sequence "
            "(same code path as OpenAI/Gemini). Run `python -m cua discover` with an API key "
            "for a genuine model transcript; it writes evidence/discovery/.\n",
            encoding="utf-8",
        )
        if path:
            (loop_dir / "compiled_from_loop.txt").write_text(str(path), encoding="utf-8")
    finally:
        await surface.close()

    seed = settings.capabilities_dir / "lookup_member_savings.yaml"
    (settings.evidence_dir / "lookup_member_savings.yaml").write_text(seed.read_text(encoding="utf-8"), encoding="utf-8")
    (settings.evidence_dir / "README.md").write_text(
        """# Evidence

Saved example artifact: `lookup_member_savings.yaml` (also `discovery/artifact.yaml` from the live LLM run).

| Path | What it is |
|---|---|
| `discovery/` | Genuine LLM discovery: `run.jsonl` (`observe` / `decide` / `thought`), screenshots, compiled `artifact.yaml` |
| `replay_success/` | Deterministic replay, typed `savings_balance` |
| `replay_not_found/` | `business_outcome` / `MEMBER_NOT_FOUND` |
| `replay_validation/` | `VALIDATION_ERROR` |
| `replay_pioneer/` | Same Harbor artifact on Pioneer via overlay |
| `hitl/` | Intervention on the live session + recorded human action |
| `discovery_loop/` | Same agent loop with scripted decisions (no paid tokens) |

`python -m cua evidence` refreshes replay/HITL folders. It does **not** overwrite `discovery/` — that folder is only from `python -m cua discover`.
""",
        encoding="utf-8",
    )
