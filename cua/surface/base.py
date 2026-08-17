from __future__ import annotations

from typing import Protocol

from cua.artifact.schema import ActionRequest, Observation


class Surface(Protocol):
    """Perception/action seam. Web and desktop drivers implement this; artifacts do not."""

    async def goto(self, url: str) -> None: ...

    async def snapshot(self) -> Observation: ...

    async def visible_text(self) -> str: ...

    async def act(self, action: ActionRequest) -> str | None:
        """Perform an action. Extract returns the string value."""

    async def screenshot(self, path) -> None: ...

    async def current_url(self) -> str: ...

    async def wait_for_checkpoint(self, role: str | None, name: str | None, text_contains: str | None, timeout_ms: int) -> bool: ...

    async def close(self) -> None: ...
