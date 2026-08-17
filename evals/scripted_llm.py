"""Scripted discovery loop — same observe/decide/act path, no paid tokens."""

from __future__ import annotations

from cua.artifact.schema import ActionRequest, ControlTarget, Decision, LocatorKind, LocatorStrategy, Observation


class ScriptedLLM:
    def __init__(self) -> None:
        self.i = 0
        self.script = [
            Decision(
                kind="act",
                thought="Type the member id",
                action=ActionRequest(
                    type="type",
                    value="12345",
                    target=ControlTarget(
                        description="id",
                        strategies=[LocatorStrategy(kind=LocatorKind.role_name, role="textbox", name="Member #")],
                    ),
                ),
            ),
            Decision(
                kind="act",
                thought="Search",
                action=ActionRequest(
                    type="click",
                    target=ControlTarget(
                        description="search",
                        strategies=[LocatorStrategy(kind=LocatorKind.role_name, role="button", name="Search Member")],
                    ),
                ),
            ),
            Decision(
                kind="act",
                thought="Open profile",
                action=ActionRequest(
                    type="click",
                    target=ControlTarget(
                        description="open",
                        strategies=[LocatorStrategy(kind=LocatorKind.role_name, role="link", name="Open")],
                    ),
                ),
            ),
            Decision(
                kind="act",
                thought="Extract balance",
                action=ActionRequest(
                    type="extract",
                    extract_as="savings_balance",
                    target=ControlTarget(
                        description="bal",
                        strategies=[LocatorStrategy(kind=LocatorKind.role_name, role="none", name="Savings balance")],
                    ),
                ),
            ),
            Decision(kind="done", thought="Goal met", outputs={"savings_balance": "$4,250.18"}),
        ]

    async def decide(self, *, goal: str, observation: Observation, history: list[str]) -> Decision:
        step = self.script[min(self.i, len(self.script) - 1)]
        self.i += 1
        return step
