from __future__ import annotations

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from cua.artifact.schema import ActionRequest, ActionType, ControlTarget, LocatorKind, LocatorStrategy
from cua.artifact.store import load_capability
from cua.escalation import CONTROL
from cua.observe import RunLog
from cua.policy import Redactor, load_policy
from cua.replay import ReplayEngine
from cua.sessions import SESSIONS
from cua.settings import get_settings
from cua.surface.web_a11y import WebA11ySurface

app = FastAPI(title="CUA catalog", version="0.1.0")


class InvokeBody(BaseModel):
    arguments: dict[str, str]
    tenant_id: str | None = None
    confirm_irreversible: bool = False


class HumanActBody(BaseModel):
    type: str = "click"
    role: str = "button"
    name: str
    value: str | None = None


def _cap_dir() -> Path:
    return get_settings().capabilities_dir


@app.get("/health")
def health() -> dict:
    return {"ok": True}


@app.get("/capabilities")
def list_capabilities() -> dict:
    items = []
    for path in sorted(_cap_dir().glob("*.yaml")):
        cap = load_capability(path)
        items.append(
            {
                "id": cap.capability_id,
                "title": cap.title,
                "description": cap.description,
                "approval": cap.approval.value,
                "parameters": [p.model_dump() for p in cap.contract.parameters],
                "outputs": [o.model_dump() for o in cap.contract.outputs],
            }
        )
    return {"capabilities": items}


@app.get("/capabilities/tools")
def tool_schemas() -> dict:
    """OpenAI-style tool definitions an agent can bind."""
    tools = []
    for path in sorted(_cap_dir().glob("*.yaml")):
        cap = load_capability(path)
        props = {p.name: {"type": "string", "description": p.description} for p in cap.contract.parameters}
        required = [p.name for p in cap.contract.parameters if p.required]
        tools.append(
            {
                "type": "function",
                "function": {
                    "name": cap.capability_id,
                    "description": cap.description,
                    "parameters": {"type": "object", "properties": props, "required": required},
                },
            }
        )
    return {"tools": tools}


@app.post("/capabilities/{capability_id}/invoke")
async def invoke(capability_id: str, body: InvokeBody) -> dict:
    settings = get_settings()
    path = _cap_dir() / f"{capability_id}.yaml"
    if not path.exists():
        raise HTTPException(404, "unknown capability")
    cap = load_capability(path)
    if cap.approval.value != "approved" and not body.confirm_irreversible:
        raise HTTPException(403, "capability is not approved for unattended replay")
    policy = load_policy(settings.policy_path)
    evidence = settings.evidence_dir / "catalog_invoke"
    log = RunLog(evidence / "run.jsonl", Redactor(list(body.arguments.values())))
    surface, _, _ = await WebA11ySurface.launch(headless=settings.headless)
    try:
        engine = ReplayEngine(
            surface,
            policy,
            log,
            evidence,
            confirm_irreversible=body.confirm_irreversible,
            goal=cap.title,
        )
        result = await engine.run(cap, body.arguments, tenant_id=body.tenant_id)
        return result.model_dump()
    finally:
        await surface.close()


@app.get("/operator/{run_id}", response_class=HTMLResponse)
def operator_page(run_id: str) -> str:
    open_reqs = [r for r in CONTROL.interventions.values() if r.run_id == run_id]
    req = open_reqs[-1] if open_reqs else None
    shot = req.screenshot if req else ""
    reason = req.reason if req else "no open intervention"
    paused = CONTROL.is_paused(run_id)
    return f"""<!DOCTYPE html>
<html><head><title>Operator {run_id}</title>
<style>
body {{ font-family: sans-serif; max-width: 720px; margin: 24px; }}
code {{ background:#eee; padding:2px 4px; }}
button {{ padding:6px 12px; }}
</style></head>
<body>
<h1>Human handoff</h1>
<p>Run <code>{run_id}</code> paused={paused}</p>
<p>{reason}</p>
<p>Screenshot: <code>{shot}</code></p>
<p>The headed Chromium window is the live session. Act there, or POST an action below, then resume.</p>
<form method="post" action="/operator/{run_id}/act">
  <p>
    <label>role <input name="role" value="button"></label>
    <label>name <input name="name" value="Continue"></label>
    <label>type
      <select name="type"><option>click</option><option>type</option></select>
    </label>
    <label>value <input name="value"></label>
    <button type="submit">Act on live session</button>
  </p>
</form>
<form method="post" action="/operator/{run_id}/resume">
  <button type="submit">Resume automation</button>
</form>
</body></html>"""


@app.post("/operator/{run_id}/resume")
async def operator_resume(run_id: str) -> dict:
    CONTROL.resume(run_id)
    return {"ok": True, "run_id": run_id}


@app.post("/operator/{run_id}/act")
async def operator_act(run_id: str, body: HumanActBody | None = None, role: str = "", name: str = "", type: str = "click", value: str = "") -> dict:
    surface = SESSIONS.get(run_id)
    if surface is None:
        raise HTTPException(404, "no live session for run")
    role_n = (body.role if body else role) or "button"
    name_n = (body.name if body else name) or ""
    type_n = (body.type if body else type) or "click"
    value_n = (body.value if body else value) or None
    action = ActionRequest(
        type=ActionType(type_n),
        value=value_n,
        target=ControlTarget(
            description="operator",
            strategies=[LocatorStrategy(kind=LocatorKind.role_name, role=role_n, name=name_n)],
        ),
    )
    await surface.act(action)
    CONTROL.record_human(run_id, {"type": type_n, "role": role_n, "name": name_n})
    return {"ok": True}


def tool_catalog_for_agent() -> list[dict]:
    return tool_schemas()["tools"]
