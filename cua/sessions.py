from __future__ import annotations

from cua.escalation import CONTROL
from cua.surface.web_a11y import WebA11ySurface


class SessionRegistry:
    def __init__(self) -> None:
        self.surfaces: dict[str, WebA11ySurface] = {}

    def attach(self, run_id: str, surface: WebA11ySurface) -> None:
        self.surfaces[run_id] = surface

    def get(self, run_id: str) -> WebA11ySurface | None:
        return self.surfaces.get(run_id)

    def drop(self, run_id: str) -> None:
        self.surfaces.pop(run_id, None)


SESSIONS = SessionRegistry()
