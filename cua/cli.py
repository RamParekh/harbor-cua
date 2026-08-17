from __future__ import annotations

import argparse
import asyncio
import json
import sys

from dotenv import load_dotenv

load_dotenv()

from cua.agent import DiscoveryAgent
from cua.artifact.store import load_capability
from cua.catalog import app as catalog_app
from cua.escalation import CONTROL
from cua.llm.factory import make_llm
from cua.observe import RunLog
from cua.policy import Redactor, load_policy
from cua.replay import ReplayEngine
from cua.sessions import SESSIONS
from cua.settings import get_settings
from cua.surface.web_a11y import WebA11ySurface


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="cua", description="Computer-use automation CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("core", help="Run the local Harbor/Pioneer core UI")
    sub.add_parser("serve", help="Run catalog + operator HTTP API")

    d = sub.add_parser("discover", help="LLM-driven run; emit a capability artifact")
    d.add_argument("--goal", required=True)
    d.add_argument("--url", default="")
    d.add_argument("--member-id", default="12345")
    d.add_argument("--capability-id", default="lookup_member_savings")
    d.add_argument("--headed", action="store_true")

    r = sub.add_parser("replay", help="Deterministic replay (no LLM)")
    r.add_argument("--capability", default="lookup_member_savings")
    r.add_argument("--member-id", default="12345")
    r.add_argument("--amount", default="")
    r.add_argument("--tenant", default="")
    r.add_argument("--confirm", action="store_true")
    r.add_argument("--headed", action="store_true")
    r.add_argument("--escalate", action="store_true", help="Wait for operator on stuck/irreversible")

    h = sub.add_parser("hitl-demo", help="Force an escalation and wait for operator resume")
    h.add_argument("--headed", action="store_true")

    sub.add_parser("evals", help="Run eval harness (pytest evals/)")
    sub.add_parser("evidence", help="Capture /evidence for replay, failure, overlay, HITL")

    a = sub.add_parser("agent-invoke", help="Show catalog tools and invoke one capability")
    a.add_argument("--capability", default="lookup_member_savings")
    a.add_argument("--member-id", default="12345")

    args = parser.parse_args(argv)
    if args.cmd == "core":
        from apps.legacy_core.app import run

        run()
        return
    if args.cmd == "serve":
        import uvicorn

        uvicorn.run(catalog_app, host="127.0.0.1", port=8766, log_level="info")
        return
    if args.cmd == "evals":
        import subprocess

        raise SystemExit(subprocess.call([sys.executable, "-m", "pytest", "evals", "-q"]))
    if args.cmd == "discover":
        asyncio.run(_discover(args))
        return
    if args.cmd == "replay":
        asyncio.run(_replay(args))
        return
    if args.cmd == "hitl-demo":
        asyncio.run(_hitl(args))
        return
    if args.cmd == "agent-invoke":
        asyncio.run(_agent_invoke(args))
        return
    if args.cmd == "evidence":
        asyncio.run(_evidence())
        return


async def _discover(args) -> None:
    settings = get_settings()
    url = args.url or f"{settings.core_base_url}/harbor/"
    policy = load_policy(settings.policy_path)
    evidence = settings.evidence_dir / "discovery"
    log = RunLog(evidence / "run.jsonl", Redactor([args.member_id]))
    llm = make_llm(settings)
    surface, _, _ = await WebA11ySurface.launch(headless=not args.headed and settings.headless)
    SESSIONS.attach("discover", surface)
    try:
        agent = DiscoveryAgent(surface, llm, policy, log, evidence, run_id="discover")
        result, path = await agent.run(
            goal=args.goal,
            entry_url=url,
            params={"member_id": args.member_id},
            capability_id=args.capability_id,
            title=args.goal,
        )
        print(json.dumps(result.model_dump(), indent=2))
        if path:
            print(f"artifact: {path}")
    finally:
        await surface.close()


async def _replay(args) -> None:
    settings = get_settings()
    cap_path = settings.capabilities_dir / f"{args.capability}.yaml"
    cap = load_capability(cap_path)
    params = {"member_id": args.member_id}
    if args.amount:
        params["amount"] = args.amount
    policy = load_policy(settings.policy_path)
    evidence = settings.evidence_dir / f"replay_{args.member_id}"
    log = RunLog(evidence / "run.jsonl", Redactor(list(params.values())))
    surface, _, _ = await WebA11ySurface.launch(headless=not args.headed and settings.headless)
    SESSIONS.attach("replay", surface)
    try:
        engine = ReplayEngine(
            surface,
            policy,
            log,
            evidence,
            confirm_irreversible=args.confirm,
            escalate_on_stuck=args.escalate,
            run_id="replay",
            goal=cap.title,
        )
        tenant = args.tenant or None
        result = await engine.run(cap, params, tenant_id=tenant)
        print(json.dumps(result.model_dump(), indent=2))
        (evidence / "result.json").write_text(json.dumps(result.model_dump(), indent=2), encoding="utf-8")
    finally:
        await surface.close()


async def _hitl(args) -> None:
    """Open a live session, raise an intervention, wait until /operator/hitl/resume."""
    settings = get_settings()
    policy = load_policy(settings.policy_path)
    evidence = settings.evidence_dir / "hitl"
    log = RunLog(evidence / "run.jsonl", Redactor([]))
    surface, _, _ = await WebA11ySurface.launch(headless=False)
    SESSIONS.attach("hitl", surface)
    try:
        await surface.goto(f"{settings.core_base_url}/harbor/")
        await surface.screenshot(evidence / "before.png")
        print("Intervention open. In another terminal:")
        print("  python -m cua serve")
        print("  open http://127.0.0.1:8766/operator/hitl")
        print("Act in the headed window if needed, then Resume.")
        engine = ReplayEngine(
            surface, policy, log, evidence, escalate_on_stuck=True, run_id="hitl", goal="hitl-demo"
        )
        result = await engine._escalate("manual", "demo: operator takeover of live session")  # noqa: SLF001
        await surface.screenshot(evidence / "after.png")
        (evidence / "intervention.json").write_text(
            json.dumps(
                {
                    "result": result.model_dump(),
                    "human_actions": [
                        r.human_actions for r in CONTROL.interventions.values() if r.run_id == "hitl"
                    ],
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        print(json.dumps(result.model_dump(), indent=2))
    finally:
        SESSIONS.drop("hitl")
        await surface.close()


async def _evidence() -> None:
    import threading
    import time

    import httpx
    import uvicorn

    from apps.legacy_core.app import app as core_app
    from cua.capture import capture_evidence

    settings = get_settings()
    try:
        httpx.get(f"{settings.core_base_url}/health", timeout=0.4)
    except Exception:
        config = uvicorn.Config(core_app, host="127.0.0.1", port=8765, log_level="warning")
        server = uvicorn.Server(config)
        threading.Thread(target=server.run, daemon=True).start()
        for _ in range(80):
            try:
                if httpx.get(f"{settings.core_base_url}/health", timeout=0.2).status_code == 200:
                    break
            except Exception:
                time.sleep(0.05)
    await capture_evidence(settings.core_base_url)
    print(f"wrote {settings.evidence_dir}")


async def _agent_invoke(args) -> None:
    from cua.catalog import list_capabilities, tool_schemas

    print(json.dumps(tool_schemas(), indent=2))
    print(json.dumps(list_capabilities(), indent=2))
    class NS:
        capability = args.capability
        member_id = args.member_id
        amount = ""
        tenant = ""
        confirm = False
        headed = False
        escalate = False

    await _replay(NS())


if __name__ == "__main__":
    main()
