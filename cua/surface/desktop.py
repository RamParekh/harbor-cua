"""Desktop seam (not implemented). Same Action/ControlTarget as web_a11y."""

from __future__ import annotations


class DesktopSurface:
    """Would bind ControlTarget to OS accessibility (AXAPI / UI Automation)."""

    def __init__(self) -> None:
        raise NotImplementedError(
            "DesktopSurface is a design stub. Replay artifacts stay surface-agnostic; "
            "a driver would resolve role_name locators against the OS accessibility tree."
        )
