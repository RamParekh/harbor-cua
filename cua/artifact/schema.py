from __future__ import annotations

from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field


class SurfaceKind(str, Enum):
    web_a11y = "web_a11y"
    desktop_a11y = "desktop_a11y"


class ApprovalState(str, Enum):
    draft = "draft"
    approved = "approved"


class RiskClass(str, Enum):
    safe = "safe"
    reversible = "reversible"
    irreversible = "irreversible"


class ActionType(str, Enum):
    click = "click"
    type = "type"
    select = "select"
    extract = "extract"
    navigate = "navigate"
    dismiss = "dismiss"
    wait = "wait"


class ResultKind(str, Enum):
    success = "success"
    business_outcome = "business_outcome"
    recovered = "recovered"
    hard_failure = "hard_failure"
    escalated = "escalated"


class LocatorKind(str, Enum):
    role_name = "role_name"
    a11y_path = "a11y_path"
    text = "text"
    css = "css"
    bbox = "bbox"


class LocatorStrategy(BaseModel):
    kind: LocatorKind
    role: str | None = None
    name: str | None = None
    exact: bool = True
    path: str | None = None
    text: str | None = None
    css: str | None = None
    x: float | None = None
    y: float | None = None
    fragile: bool = False


class ControlTarget(BaseModel):
    """How to find a control. Strategies are tried in order."""

    description: str = ""
    strategies: list[LocatorStrategy] = Field(min_length=1)


class Checkpoint(BaseModel):
    """Assert we reached an expected state instead of assuming the click worked."""

    description: str
    role: str | None = None
    name: str | None = None
    text_contains: str | None = None
    timeout_ms: int = 8000


class ParamDef(BaseModel):
    name: str
    type: Literal["string", "number"] = "string"
    required: bool = True
    description: str = ""


class OutputDef(BaseModel):
    name: str
    type: Literal["string", "number"] = "string"
    description: str = ""


class Contract(BaseModel):
    parameters: list[ParamDef] = Field(default_factory=list)
    outputs: list[OutputDef] = Field(default_factory=list)


class Step(BaseModel):
    id: str
    action: ActionType
    risk_class: RiskClass = RiskClass.safe
    target: ControlTarget | None = None
    value: str | None = None
    """Literal or {{param}} template for type/select/navigate."""
    extract_as: str | None = None
    wait: Checkpoint | None = None
    checkpoint: Checkpoint | None = None
    notes: str = ""


class ExpectedOutcome(BaseModel):
    code: str
    when_text_contains: str
    message: str


class Recovery(BaseModel):
    id: str
    when_text_contains: str
    action: ActionType = ActionType.click
    target: ControlTarget
    max_times: int = 1
    notes: str = ""


class LocatorRewrite(BaseModel):
    match_name: str
    replace_name: str


class TenantOverlay(BaseModel):
    tenant_id: str
    entry_url: str | None = None
    locator_rewrites: list[LocatorRewrite] = Field(default_factory=list)


class Capability(BaseModel):
    """Typed, versioned, reviewable flow an agent can invoke."""

    schema_version: str = "1.0"
    capability_id: str
    version: str = "1"
    title: str
    description: str
    vendor_app: str = "harbor.core"
    surface_kind: SurfaceKind = SurfaceKind.web_a11y
    entry_url: str
    contract: Contract
    steps: list[Step]
    expected_outcomes: list[ExpectedOutcome] = Field(default_factory=list)
    recoveries: list[Recovery] = Field(default_factory=list)
    tenant_overlays: list[TenantOverlay] = Field(default_factory=list)
    success_checkpoint: Checkpoint
    approval: ApprovalState = ApprovalState.draft
    recorded_from: str | None = None


class Observation(BaseModel):
    url: str
    title: str
    aria_snapshot: str
    alerts: list[str] = Field(default_factory=list)
    truncated: bool = False


class ActionRequest(BaseModel):
    type: ActionType
    target: ControlTarget | None = None
    value: str | None = None
    extract_as: str | None = None
    url: str | None = None


class Decision(BaseModel):
    kind: Literal["act", "done", "escalate"]
    thought: str
    action: ActionRequest | None = None
    outputs: dict[str, Any] | None = None
    outcome_code: str | None = None
    escalate_reason: str | None = None


class ReplayResult(BaseModel):
    kind: ResultKind
    capability_id: str
    outputs: dict[str, Any] = Field(default_factory=dict)
    outcome_code: str | None = None
    message: str = ""
    step_id: str | None = None
    expected: str | None = None
    observed: str | None = None
    recovered: list[str] = Field(default_factory=list)
    intervention_id: str | None = None
    evidence_dir: str | None = None
