import pytest
from fastapi.testclient import TestClient

from app.main import create_app

OPS = {"X-Ops-Admin-Token": "secret"}
VALID = {
    "legal_name": "Spice Garden Pvt Ltd",
    "fssai_licence": "12345678901234",
    "bank_account": {"holder_name": "Spice Garden Pvt Ltd", "account_number": "123456789012", "ifsc": "HDFC0001234"},
}


@pytest.fixture
def client():
    return TestClient(create_app(ops_admin_token="secret"))


def test_create_restaurant_partner(client):
    r = client.post("/ops/restaurants", json=VALID, headers=OPS)
    assert r.status_code == 201
    body = r.json()
    assert body["fssai_licence"] == VALID["fssai_licence"]
    assert body["bank_account"]["account_number_last4"] == "9012"
    assert "account_number\"" not in r.text
    assert client.get(f"/ops/restaurants/{body['id']}", headers=OPS).status_code == 200


def test_missing_fssai_rejected(client):
    payload = {k: v for k, v in VALID.items() if k != "fssai_licence"}
    assert client.post("/ops/restaurants", json=payload, headers=OPS).status_code == 422


@pytest.mark.parametrize("bad", ["", "   ", "123", "abcdefghijklmn", None])
def test_blank_or_malformed_fssai_rejected(client, bad):
    assert client.post("/ops/restaurants", json={**VALID, "fssai_licence": bad}, headers=OPS).status_code == 422


@pytest.mark.parametrize("field", ["legal_name", "bank_account"])
def test_missing_required_fields_rejected(client, field):
    payload = {k: v for k, v in VALID.items() if k != field}
    assert client.post("/ops/restaurants", json=payload, headers=OPS).status_code == 422


def test_invalid_bank_details_rejected(client):
    bad = {**VALID, "bank_account": {**VALID["bank_account"], "ifsc": "bogus"}}
    assert client.post("/ops/restaurants", json=bad, headers=OPS).status_code == 422


def test_requires_ops_admin(client):
    assert client.post("/ops/restaurants", json=VALID).status_code == 403
    assert client.post("/ops/restaurants", json=VALID, headers={"X-Ops-Admin-Token": "x"}).status_code == 403


def test_duplicate_fssai_conflict(client):
    assert client.post("/ops/restaurants", json=VALID, headers=OPS).status_code == 201
    assert client.post("/ops/restaurants", json=VALID, headers=OPS).status_code == 409
