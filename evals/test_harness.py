"""Eval harness: replay correctness, outcome taxonomy, overlays, policy, stability."""

from __future__ import annotations

from pathlib import Path

import pytest

from cua.artifact.store import load_capability
from cua.observe import RunLog
from cua.policy import Policy, Redactor, check_navigation, load_policy
from cua.replay import ReplayEngine
from cua.settings import ROOT
from cua.surface.web_a11y import WebA11ySurface

CAP = ROOT / "capabilities" / "lookup_member_savings.yaml"


async def _replay(member_id: str, tenant: str | None = None, extra_url: str | None = None):
    cap = load_capability(CAP)
    if extra_url:
        cap = cap.model_copy(update={"entry_url": extra_url})
    policy = load_policy(ROOT / "policy.yaml")
    evidence = ROOT / "evals" / ".work"
    log = RunLog(evidence / "eval.jsonl", Redactor([member_id]))
    surface, _, _ = await WebA11ySurface.launch(headless=True)
    try:
        engine = ReplayEngine(surface, policy, log, evidence, confirm_irreversible=False)
        return await engine.run(cap, {"member_id": member_id}, tenant_id=tenant)
    finally:
        await surface.close()


@pytest.mark.asyncio
async def test_happy_path_extracts_balance(core_server):
    result = await _replay("12345")
    assert result.kind.value == "success"
    assert "savings_balance" in result.outputs
    assert "$" in result.outputs["savings_balance"]


@pytest.mark.asyncio
async def test_unknown_member_is_business_outcome(core_server):
    result = await _replay("00000")
    assert result.kind.value == "business_outcome"
    assert result.outcome_code == "MEMBER_NOT_FOUND"


@pytest.mark.asyncio
async def test_validation_is_business_outcome(core_server):
    result = await _replay("12")
    assert result.kind.value == "business_outcome"
    assert result.outcome_code == "VALIDATION_ERROR"


@pytest.mark.asyncio
async def test_permission_denied_is_business_outcome(core_server):
    result = await _replay("24680")
    assert result.kind.value == "business_outcome"
    assert result.outcome_code == "PERMISSION_DENIED"


@pytest.mark.asyncio
async def test_pioneer_overlay_replays(core_server):
    result = await _replay("12345", tenant="pioneer")
    assert result.kind.value == "success"
    assert "savings_balance" in result.outputs


@pytest.mark.asyncio
async def test_without_overlay_pioneer_labels_fail(core_server):
    cap = load_capability(CAP)
    cap = cap.model_copy(update={"entry_url": f"{core_server}/pioneer/", "tenant_overlays": []})
    policy = load_policy(ROOT / "policy.yaml")
    evidence = ROOT / "evals" / ".work"
    log = RunLog(evidence / "eval.jsonl", Redactor(["12345"]))
    surface, _, _ = await WebA11ySurface.launch(headless=True)
    try:
        engine = ReplayEngine(surface, policy, log, evidence)
        result = await engine.run(cap, {"member_id": "12345"})
    finally:
        await surface.close()
    assert result.kind.value == "hard_failure"


@pytest.mark.asyncio
async def test_session_expired_is_business_outcome(core_server):
    result = await _replay("12345", extra_url=f"{core_server}/harbor/search?force_timeout=1")
    assert result.kind.value == "business_outcome"
    assert result.outcome_code == "SESSION_EXPIRED"


@pytest.mark.asyncio
async def test_interstitial_recovers(core_server):
    result = await _replay("12345", extra_url=f"{core_server}/harbor/search?q=12345&interstitial=1")
    assert result.kind.value in {"success", "recovered"}
    assert "savings_balance" in result.outputs


@pytest.mark.asyncio
async def test_stability_three_runs(core_server):
    kinds = []
    for _ in range(3):
        result = await _replay("12345")
        kinds.append(result.kind.value)
    assert kinds == ["success", "success", "success"]


def test_policy_blocks_foreign_origin():
    policy = load_policy(ROOT / "policy.yaml")
    d = check_navigation(policy, "https://evil.example/core")
    assert d.allowed is False


def test_capability_files_are_reviewable():
    text = Path(CAP).read_text(encoding="utf-8")
    assert "member_id" in text
    assert "savings_balance" in text
    assert "MEMBER_NOT_FOUND" in text
