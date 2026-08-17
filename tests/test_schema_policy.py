from pathlib import Path

from cua.artifact.schema import Capability
from cua.artifact.store import apply_overlay, canonicalize_url, load_capability, parameterize_value
from cua.policy import Policy, Redactor, check_action, check_navigation


def test_canonicalize_member_path():
    assert canonicalize_url("http://127.0.0.1:8765/harbor/member/12345") == "http://127.0.0.1:8765/harbor/member/:id"


def test_parameterize_value():
    assert parameterize_value("12345", {"member_id": "12345"}) == "{{member_id}}"


def test_redactor_masks_balance_and_member_id():
    r = Redactor(["Alex Rivera"])
    text = r.mask("Member 12345 Alex Rivera has $4,250.18")
    assert "12345" not in text
    assert "4,250" not in text
    assert "Alex Rivera" not in text
    assert "$***" in text


def test_allowlist_blocks_foreign_origin():
    policy = Policy(
        allowed_origins=["http://127.0.0.1:8765"],
        allowed_actions=["click"],
    )
    d = check_navigation(policy, "https://evil.example/login")
    assert d.allowed is False


def test_irreversible_requires_human():
    policy = Policy(
        allowed_origins=["http://127.0.0.1:8765"],
        allowed_actions=["click"],
        irreversible_name_patterns=["Confirm Open Account"],
    )
    d = check_action(
        policy,
        action_type="click",
        control_name="Confirm Open Account",
        current_url="http://127.0.0.1:8765/harbor/open",
    )
    assert d.allowed is False
    assert d.requires_human is True


def test_irreversible_with_confirm():
    policy = Policy(
        allowed_origins=["http://127.0.0.1:8765"],
        allowed_actions=["click"],
        irreversible_name_patterns=["Confirm Open Account"],
    )
    d = check_action(
        policy,
        action_type="click",
        control_name="Confirm Open Account",
        current_url="http://127.0.0.1:8765/harbor/open",
        confirm_irreversible=True,
    )
    assert d.allowed is True


def test_handwritten_capability_loads():
    path = Path("capabilities/lookup_member_savings.yaml")
    cap = load_capability(path)
    assert isinstance(cap, Capability)
    assert cap.contract.parameters[0].name == "member_id"
    pioneer = apply_overlay(cap, "pioneer")
    names = [s.target.strategies[0].name for s in pioneer.steps if s.target]
    assert "CIF" in names
    assert "Member #" not in names
