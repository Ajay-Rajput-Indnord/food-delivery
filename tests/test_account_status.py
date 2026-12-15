import pytest
from fastapi.testclient import TestClient

from app.main import create_app


@pytest.fixture
def ctx():
    app = create_app()
    return TestClient(app), app.state.accounts


def _sign_in(client, account_id):
    return client.post("/auth/sign-in", json={"account_id": account_id})


def _headers(token):
    return {"Authorization": f"Bearer {token}"}


def test_suspended_account_can_sign_in(ctx):
    client, accounts = ctx
    acc = accounts.create("customer", status="suspended")
    r = _sign_in(client, acc.id)
    assert r.status_code == 200
    assert r.json()["token"]


def test_suspended_customer_cannot_place_order(ctx):
    client, accounts = ctx
    acc = accounts.create("customer", status="suspended")
    token = _sign_in(client, acc.id).json()["token"]
    r = client.post("/orders", json={"outlet_id": "o1"}, headers=_headers(token))
    assert r.status_code == 403
    assert r.json()["detail"] == "account_suspended"


def test_active_customer_can_place_order(ctx):
    client, accounts = ctx
    acc = accounts.create("customer")
    token = _sign_in(client, acc.id).json()["token"]
    r = client.post("/orders", json={"outlet_id": "o1"}, headers=_headers(token))
    assert r.status_code == 201


def test_suspension_takes_effect_immediately_on_existing_token(ctx):
    client, accounts = ctx
    acc = accounts.create("customer")
    token = _sign_in(client, acc.id).json()["token"]
    accounts.set_status(acc.id, "suspended")
    r = client.post("/orders", json={"outlet_id": "o1"}, headers=_headers(token))
    assert r.status_code == 403


def test_suspended_delivery_partner_cannot_accept_delivery(ctx):
    client, accounts = ctx
    acc = accounts.create("delivery_partner", status="suspended")
    token = _sign_in(client, acc.id).json()["token"]
    r = client.post("/deliveries/d1/accept", headers=_headers(token))
    assert r.status_code == 403


def test_deactivated_account_cannot_transact(ctx):
    client, accounts = ctx
    acc = accounts.create("customer", status="deactivated")
    token = _sign_in(client, acc.id).json()["token"]
    r = client.post("/orders", json={"outlet_id": "o1"}, headers=_headers(token))
    assert r.status_code == 403
    assert r.json()["detail"] == "account_deactivated"


def test_wrong_role_forbidden(ctx):
    client, accounts = ctx
    acc = accounts.create("delivery_partner")
    token = _sign_in(client, acc.id).json()["token"]
    r = client.post("/orders", json={"outlet_id": "o1"}, headers=_headers(token))
    assert r.status_code == 403


def test_unknown_account_and_missing_token(ctx):
    client, _ = ctx
    assert _sign_in(client, "nope").status_code == 401
    assert client.post("/orders", json={"outlet_id": "o1"}).status_code == 401
