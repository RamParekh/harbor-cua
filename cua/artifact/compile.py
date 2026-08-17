from __future__ import annotations

from cua.artifact.schema import (
    ActionRequest,
    Capability,
    Checkpoint,
    ControlTarget,
    LocatorKind,
    LocatorStrategy,
    RiskClass,
    Step,
)
from cua.artifact.store import parameterize_value


def _risk_for(action: ActionRequest) -> RiskClass:
    name = ""
    if action.target:
        for s in action.target.strategies:
            if s.name:
                name = s.name
                break
    lowered = (name + " " + (action.value or "")).lower()
    if any(k in lowered for k in ("confirm open", "confirm new", "transfer", "close account", "delete")):
        return RiskClass.irreversible
    if action.type.value in {"type", "select"}:
        return RiskClass.reversible
    return RiskClass.safe


def compile_capability(
    *,
    capability_id: str,
    title: str,
    description: str,
    entry_url: str,
    vendor_app: str,
    actions: list[ActionRequest],
    params: dict[str, str],
    outputs_wanted: list[str],
    recorded_from: str,
) -> Capability:
    steps: list[Step] = []
    for i, action in enumerate(actions, start=1):
        value = action.value
        if value:
            value = parameterize_value(value, params)
        url = action.url
        if url:
            url = parameterize_value(url, params)
        target = action.target
        if target:
            target = target.model_copy(deep=True)
            for strat in target.strategies:
                if strat.name:
                    strat.name = parameterize_value(strat.name, params)
                if strat.text:
                    strat.text = parameterize_value(strat.text, params)
        steps.append(
            Step(
                id=f"s{i}",
                action=action.type,
                risk_class=_risk_for(action),
                target=target,
                value=value or url,
                extract_as=action.extract_as,
                wait=Checkpoint(description="control visible", timeout_ms=8000) if target else None,
                notes="",
            )
        )

    success_name = "Savings balance" if "savings_balance" in outputs_wanted else "Confirmation"
    return Capability(
        capability_id=capability_id,
        title=title,
        description=description,
        vendor_app=vendor_app,
        entry_url=parameterize_value(entry_url, params) if entry_url.startswith("http") else entry_url,
        contract={
            "parameters": [
                {"name": k, "type": "string", "required": True, "description": k.replace("_", " ")}
                for k in params
            ],
            "outputs": [{"name": n, "type": "string", "description": n.replace("_", " ")} for n in outputs_wanted],
        },
        steps=steps,
        expected_outcomes=[
            {
                "code": "MEMBER_NOT_FOUND",
                "when_text_contains": "Record not found",
                "message": "No member/CIF exists for the supplied identifier.",
            },
            {
                "code": "VALIDATION_ERROR",
                "when_text_contains": "Validation error",
                "message": "The core rejected the input as invalid.",
            },
            {
                "code": "PERMISSION_DENIED",
                "when_text_contains": "Permission denied",
                "message": "Operator is not authorized for this record.",
            },
            {
                "code": "SESSION_EXPIRED",
                "when_text_contains": "session has expired",
                "message": "The back-office session expired.",
            },
        ],
        recoveries=[
            {
                "id": "dismiss_notice",
                "when_text_contains": "System notice",
                "action": "click",
                "target": {
                    "description": "Continue on interstitial",
                    "strategies": [
                        {"kind": LocatorKind.role_name, "role": "link", "name": "Continue"},
                    ],
                },
                "notes": "Known vendor interstitial; dismiss and continue.",
            }
        ],
        success_checkpoint=Checkpoint(
            description="Reached terminal success state",
            name=success_name,
            timeout_ms=8000,
        ),
        recorded_from=recorded_from,
    )
