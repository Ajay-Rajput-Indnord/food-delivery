import pytest
from fastapi.testclient import TestClient

from app.main import create_app

MOBILE = "+919855555555"


@pytest.fixture
def ctx():
    app = create_app()
    c = TestClient(app)
    c.post("/customers/otp/request", json={"mobile": MOBILE})
    tok = c.post(
        "/customers/login",
        json={"mobile": MOBILE, "otp": app.state.customer_otp.last_code(MOBILE), "device_id": "device-aaaa-1111"},
    ).json()["access_token"]
    return c, {"Authorization": f"Bearer {tok}"}, app, tok


def addr(label="Home", **kw):
    return {"label": label, "text": "12 MG Road, Bengaluru", "geo_point": {"lat": 12.97, "lng": 77.59}, **kw}


def defaults(c, h):
    return [a["label"] for a in c.get("/customers/me/addresses", headers=h).json() if a["is_default"]]


def test_first_address_is_default(ctx):
    c, h, *_ = ctx
    r = c.post("/customers/me/addresses", json=addr(instructions="Ring twice"), headers=h)
    assert r.status_code == 201
    assert r.json()["is_default"] is True and r.json()["instructions"] == "Ring twice"


def test_marking_new_address_default_unmarks_previous(ctx):
    c, h, *_ = ctx
    c.post("/customers/me/addresses", json=addr("Home"), headers=h)
    r = c.post("/customers/me/addresses", json=addr("Work", is_default=True), headers=h)
    assert r.json()["is_default"] is True
    assert defaults(c, h) == ["Work"]
    assert len(c.get("/customers/me/addresses", headers=h).json()) == 2


def test_non_default_add_keeps_existing_default(ctx):
    c, h, *_ = ctx
    c.post("/customers/me/addresses", json=addr("Home"), headers=h)
    c.post("/customers/me/addresses", json=addr("Work"), headers=h)
    assert defaults(c, h) == ["Home"]


def test_update_to_default_switches_default(ctx):
    c, h, *_ = ctx
    c.post("/customers/me/addresses", json=addr("Home"), headers=h)
    wid = c.post("/customers/me/addresses", json=addr("Work"), headers=h).json()["id"]
    r = c.put(f"/customers/me/addresses/{wid}", json=addr("Office", is_default=True), headers=h)
    assert r.status_code == 200 and r.json()["label"] == "Office"
    assert defaults(c, h) == ["Office"]


def test_update_without_default_flag_does_not_unset_default(ctx):
    c, h, *_ = ctx
    hid = c.post("/customers/me/addresses", json=addr("Home"), headers=h).json()["id"]
    c.put(f"/customers/me/addresses/{hid}", json=addr("Home2"), headers=h)
    assert defaults(c, h) == ["Home2"]


def test_deleting_default_promotes_another(ctx):
    c, h, *_ = ctx
    hid = c.post("/customers/me/addresses", json=addr("Home"), headers=h).json()["id"]
    c.post("/customers/me/addresses", json=addr("Work"), headers=h)
    assert c.delete(f"/customers/me/addresses/{hid}", headers=h).status_code == 204
    assert defaults(c, h) == ["Work"]
    wid = c.get("/customers/me/addresses", headers=h).json()[0]["id"]
    c.delete(f"/customers/me/addresses/{wid}", headers=h)
    assert c.get("/customers/me/addresses", headers=h).json() == []


@pytest.mark.parametrize(
    "override",
    [{"geo_point": None}, {"geo_point": {"lat": 100, "lng": 0}}, {"label": ""}, {"text": ""}],
)
def test_invalid_address_rejected(ctx, override):
    c, h, *_ = ctx
    assert c.post("/customers/me/addresses", json={**addr(), **override}, headers=h).status_code == 422


def test_addresses_are_private_per_customer(ctx):
    c, h, app, _ = ctx
    aid = c.post("/customers/me/addresses", json=addr(), headers=h).json()["id"]
    other = "+919866666666"
    c.post("/customers/otp/request", json={"mobile": other})
    tok = c.post(
        "/customers/login",
        json={"mobile": other, "otp": app.state.customer_otp.last_code(other), "device_id": "device-oooo-0000"},
    ).json()["access_token"]
    h2 = {"Authorization": f"Bearer {tok}"}
    assert c.get("/customers/me/addresses", headers=h2).json() == []
    assert c.delete(f"/customers/me/addresses/{aid}", headers=h2).status_code == 404
    assert c.put(f"/customers/me/addresses/{aid}", json=addr(), headers=h2).status_code == 404


def test_requires_auth(ctx):
    c, *_ = ctx
    assert c.get("/customers/me/addresses").status_code == 401
    assert c.post("/customers/me/addresses", json=addr()).status_code == 401
