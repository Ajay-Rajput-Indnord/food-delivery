import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from tests.test_restaurant_onboarding import OPS, VALID

OUTLET = {
    "name": "Spice Garden - Indiranagar",
    "address": "12 100 Feet Rd, Bengaluru",
    "geo_point": {"lat": 12.9784, "lng": 77.6408},
    "cuisine_tags": ["North Indian", "mughlai", "north indian"],
    "opening_hours": {"mon": [{"open": "10:00", "close": "23:00"}], "sun": []},
    "avg_prep_minutes": 25,
}


@pytest.fixture
def ctx():
    c = TestClient(create_app(ops_admin_token="secret"))
    rid = c.post("/ops/restaurants", json=VALID, headers=OPS).json()["id"]
    return c, f"/ops/restaurants/{rid}/outlets"


def test_create_and_read_outlet(ctx):
    c, url = ctx
    r = c.post(url, json=OUTLET, headers=OPS)
    assert r.status_code == 201
    body = r.json()
    assert body["cuisine_tags"] == ["mughlai", "north indian"]  # normalised, de-duplicated
    assert body["geo_point"] == OUTLET["geo_point"]
    assert c.get(f"{url}/{body['id']}", headers=OPS).json() == body
    assert c.get(url, headers=OPS).json() == [body]


def test_outlet_without_geo_point_rejected(ctx):
    c, url = ctx
    payload = {k: v for k, v in OUTLET.items() if k != "geo_point"}
    assert c.post(url, json=payload, headers=OPS).status_code == 422
    assert c.post(url, json={**payload, "geo_point": None}, headers=OPS).status_code == 422
    assert c.get(url, headers=OPS).json() == []


def test_update_without_geo_point_rejected_and_keeps_old(ctx):
    c, url = ctx
    oid = c.post(url, json=OUTLET, headers=OPS).json()["id"]
    payload = {k: v for k, v in OUTLET.items() if k != "geo_point"}
    assert c.put(f"{url}/{oid}", json=payload, headers=OPS).status_code == 422
    assert c.get(f"{url}/{oid}", headers=OPS).json()["geo_point"] == OUTLET["geo_point"]


def test_update_outlet(ctx):
    c, url = ctx
    oid = c.post(url, json=OUTLET, headers=OPS).json()["id"]
    r = c.put(f"{url}/{oid}", json={**OUTLET, "avg_prep_minutes": 40}, headers=OPS)
    assert r.status_code == 200 and r.json()["avg_prep_minutes"] == 40 and r.json()["id"] == oid


@pytest.mark.parametrize(
    "override",
    [
        {"geo_point": {"lat": 91, "lng": 0}},
        {"geo_point": {"lat": 0, "lng": 181}},
        {"geo_point": {"lat": 1}},
        {"address": ""},
        {"cuisine_tags": []},
        {"cuisine_tags": [" "]},
        {"avg_prep_minutes": 4},
        {"avg_prep_minutes": 61},
        {"opening_hours": {"funday": []}},
        {"opening_hours": {"mon": [{"open": "23:00", "close": "10:00"}]}},
        {"opening_hours": {"mon": [{"open": "9am", "close": "10:00"}]}},
    ],
)
def test_invalid_fields_rejected(ctx, override):
    c, url = ctx
    assert c.post(url, json={**OUTLET, **override}, headers=OPS).status_code == 422


def test_unknown_restaurant_and_cross_restaurant_access(ctx):
    c, url = ctx
    assert c.post("/ops/restaurants/nope/outlets", json=OUTLET, headers=OPS).status_code == 404
    oid = c.post(url, json=OUTLET, headers=OPS).json()["id"]
    other = c.post("/ops/restaurants", json={**VALID, "fssai_licence": "99999999999999"}, headers=OPS).json()["id"]
    assert c.get(f"/ops/restaurants/{other}/outlets/{oid}", headers=OPS).status_code == 404


def test_requires_ops_admin(ctx):
    c, url = ctx
    assert c.post(url, json=OUTLET).status_code == 403
