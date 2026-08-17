from __future__ import annotations

import hashlib
import re
from typing import Any

from pydantic import BaseModel, Field

_MONEY = re.compile(r"\$[\d,]+(?:\.\d{2})?")
_FIVE_DIGIT = re.compile(r"\b\d{5}\b")
_CONF = re.compile(r"\bOA-\d+-\d+\b")
_SESSION = re.compile(r"\bs\d{10,}\b")


class Redactor:
    """Never persist credentials, tokens, or raw member identifiers into artifacts/logs."""

    def __init__(self, extra_values: list[str] | None = None) -> None:
        self.extra = [v for v in (extra_values or []) if v]

    def mask(self, text: str) -> str:
        out = text
        for v in sorted(self.extra, key=len, reverse=True):
            if len(v) >= 3:
                out = out.replace(v, _token(v))
        out = _MONEY.sub("$***", out)
        out = _CONF.sub("OA-***", out)
        out = _SESSION.sub("s***", out)
        out = _FIVE_DIGIT.sub("*****", out)
        return out

    def mask_obj(self, obj: Any) -> Any:
        if isinstance(obj, str):
            return self.mask(obj)
        if isinstance(obj, dict):
            return {k: self.mask_obj(v) for k, v in obj.items()}
        if isinstance(obj, list):
            return [self.mask_obj(v) for v in obj]
        return obj


def _token(value: str) -> str:
    digest = hashlib.sha256(value.encode("utf-8")).hexdigest()[:6]
    return f"[redacted:{digest}]"


class Policy(BaseModel):
    allowed_origins: list[str]
    allowed_actions: list[str]
    max_steps: int = 20
    max_run_seconds: int = 120
    irreversible_name_patterns: list[str] = Field(default_factory=list)
    blocked_name_patterns: list[str] = Field(default_factory=list)


class PolicyDecision(BaseModel):
    allowed: bool
    reason: str = ""
    requires_human: bool = False


def load_policy(path) -> Policy:
    import yaml

    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return Policy.model_validate(data)


def origin_of(url: str) -> str:
    from urllib.parse import urlparse

    p = urlparse(url)
    if not p.scheme:
        return ""
    return f"{p.scheme}://{p.netloc}"


def check_navigation(policy: Policy, url: str) -> PolicyDecision:
    origin = origin_of(url)
    if origin not in policy.allowed_origins:
        return PolicyDecision(allowed=False, reason=f"origin {origin!r} is not allowlisted")
    return PolicyDecision(allowed=True)


def check_action(
    policy: Policy,
    *,
    action_type: str,
    control_name: str | None,
    current_url: str,
    confirm_irreversible: bool = False,
) -> PolicyDecision:
    nav = check_navigation(policy, current_url)
    if not nav.allowed:
        return nav
    if action_type not in policy.allowed_actions:
        return PolicyDecision(allowed=False, reason=f"action {action_type!r} is not allowlisted")
    name = control_name or ""
    for pat in policy.blocked_name_patterns:
        if pat.lower() in name.lower():
            return PolicyDecision(allowed=False, reason=f"control {name!r} is blocked by policy")
    for pat in policy.irreversible_name_patterns:
        if pat.lower() in name.lower():
            if confirm_irreversible:
                return PolicyDecision(allowed=True, reason="irreversible action confirmed")
            return PolicyDecision(
                allowed=False,
                requires_human=True,
                reason=f"irreversible action {name!r} requires human confirmation",
            )
    return PolicyDecision(allowed=True)
