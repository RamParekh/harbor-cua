from fastapi.testclient import TestClient

from cua.catalog import app


def test_tools_and_list():
    client = TestClient(app)
    tools = client.get("/capabilities/tools").json()["tools"]
    names = {t["function"]["name"] for t in tools}
    assert "lookup_member_savings" in names
    listed = client.get("/capabilities").json()["capabilities"]
    assert any(c["id"] == "lookup_member_savings" for c in listed)


def test_draft_capability_blocked_unattended():
    client = TestClient(app)
    r = client.post(
        "/capabilities/open_sub_account/invoke",
        json={"arguments": {"member_id": "12345", "amount": "25.00"}},
    )
    assert r.status_code == 403
