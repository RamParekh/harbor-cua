from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlparse, urlunparse

import yaml

from cua.artifact.schema import Capability

_ID_IN_PATH = re.compile(r"/(\d{4,})(/|$)")


def canonicalize_url(url: str) -> str:
    parsed = urlparse(url)
    path = _ID_IN_PATH.sub(r"/:id\2", parsed.path)
    return urlunparse((parsed.scheme, parsed.netloc, path, "", "", ""))


def substitute(value: str | None, params: dict[str, Any]) -> str | None:
    if value is None:
        return None
    out = value
    for key, raw in params.items():
        out = out.replace("{{" + key + "}}", str(raw))
    return out


def parameterize_value(value: str, params: dict[str, Any]) -> str:
    out = value
    for key, raw in params.items():
        token = str(raw)
        if token and token in out:
            out = out.replace(token, "{{" + key + "}}")
    return canonicalize_url(out) if out.startswith("http") else out


def dump_capability(cap: Capability, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = cap.model_dump(mode="json")
    if path.suffix in {".yaml", ".yml"}:
        path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    else:
        path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def load_capability(path: Path) -> Capability:
    text = path.read_text(encoding="utf-8")
    if path.suffix in {".yaml", ".yml"}:
        data = yaml.safe_load(text)
    else:
        data = json.loads(text)
    return Capability.model_validate(data)


def apply_overlay(cap: Capability, tenant_id: str | None) -> Capability:
    if not tenant_id:
        return cap
    overlay = next((o for o in cap.tenant_overlays if o.tenant_id == tenant_id), None)
    if overlay is None:
        return cap
    cloned = cap.model_copy(deep=True)
    if overlay.entry_url:
        cloned.entry_url = overlay.entry_url
    rewrites = {r.match_name: r.replace_name for r in overlay.locator_rewrites}
    for step in cloned.steps:
        if not step.target:
            continue
        for strat in step.target.strategies:
            if strat.name and strat.name in rewrites:
                strat.name = rewrites[strat.name]
        if step.checkpoint and step.checkpoint.name and step.checkpoint.name in rewrites:
            step.checkpoint.name = rewrites[step.checkpoint.name]
        if step.wait and step.wait.name and step.wait.name in rewrites:
            step.wait.name = rewrites[step.wait.name]
    if cloned.success_checkpoint.name and cloned.success_checkpoint.name in rewrites:
        cloned.success_checkpoint.name = rewrites[cloned.success_checkpoint.name]
    for rec in cloned.recoveries:
        for strat in rec.target.strategies:
            if strat.name and strat.name in rewrites:
                strat.name = rewrites[strat.name]
    return cloned
