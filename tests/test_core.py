from fastapi.testclient import TestClient

from apps.legacy_core.app import app
from apps.legacy_core.data import MEMBERS


def test_harbor_search_happy():
    client = TestClient(app)
    r = client.get("/harbor/search", params={"q": "12345"})
    assert r.status_code == 200
    assert "Open" in r.text
    assert "data-testid" not in r.text


def test_harbor_not_found():
    client = TestClient(app)
    r = client.get("/harbor/search", params={"q": "00000"})
    assert "Record not found" in r.text


def test_pioneer_uses_cif_label():
    client = TestClient(app)
    r = client.get("/pioneer/search")
    assert "CIF" in r.text
    assert "Find CIF" in r.text
    assert "Search Member" not in r.text


def test_member_balance_matches_seed():
    client = TestClient(app)
    r = client.get("/harbor/member/12345")
    assert MEMBERS["12345"].savings_balance in r.text
    assert "Savings balance" in r.text


def test_open_account_confirmation():
    client = TestClient(app)
    r = client.post(
        "/harbor/open",
        data={"member_id": "12345", "product": "savings", "amount": "25.00"},
    )
    assert "Confirmation" in r.text
    assert "OA-" in r.text
