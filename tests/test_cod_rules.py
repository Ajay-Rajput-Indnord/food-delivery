import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.payments import COD_MAX_ORDER_VALUE, COD_REJECTION_LIMIT, COD_REJECTION_WINDOW, CodPolicy

MOBILE = "+919866666666"
ADMIN = {"X-Ops-Admin-Token": "admin-secret"}
DAY = 24 * 3600


@pytest.fixture
def ctx():
    app = create_app(ops_admin_token="admin-secret")
    c = TestClient(app)
    c.post("/customers/otp/request", json={"mobile": MOBILE})
    body = c.post(
        "/customers/login",
        json={"mobile": MOBILE, "otp": app.state.customer_otp.last_code(MOBILE), "device_id": "device-aaaa-1111"},
    ).json()
    return c, {"Authorization": f"Bearer {body['access_token']}"}, body["customer_id"], app


def methods(c, h, value, zone="z1"):
    r = c.get("/payments/options", params={"zone_id": zone, "order_value": value}, headers=h)
    assert r.status_code == 200
    return r.json()["methods"]


def reject(c, cid, n=1):
    for _ in range(n):
        assert c.post(f"/ops/customers/{cid}/cod-rejections", headers=ADMIN).status_code == 201


def test_cod_offered_within_cap(ctx):
    c, h, *_ = ctx
    assert "cod" in methods(c, h, 1500)
    assert {"upi", "card", "netbanking", "wallet"} <= set(methods(c, h, 100))


def test_cod_blocked_above_cap(ctx):
    c, h, *_ = ctx
    m = methods(c, h, 1500.01)
    assert "cod" not in m and "upi" in m


def test_cod_disabled_after_two_rejections(ctx):
    c, h, cid, _ = ctx
    reject(c, cid, 1)
    assert "cod" in methods(c, h, 500)
    reject(c, cid, 1)
    assert "cod" not in methods(c, h, 500)


def test_old_rejections_expire(ctx):
    c, h, cid, app = ctx
    now = [1_000_000.0]
    app.state.cod.clock = lambda: now[0]
    reject(c, cid, 2)
    assert "cod" not in methods(c, h, 500)
    now[0] += 30 * DAY + 1
    assert "cod" in methods(c, h, 500)


def test_rejections_are_per_customer(ctx):
    c, h, cid, _ = ctx
    reject(c, "someone-else", 3)
    assert "cod" in methods(c, h, 500)


def test_zone_toggle(ctx):
    c, h, *_ = ctx
    assert c.put("/ops/zones/z1/cod", json={"enabled": False}, headers=ADMIN).status_code == 200
    assert "cod" not in methods(c, h, 500, "z1")
    assert "cod" in methods(c, h, 500, "z2")
    c.put("/ops/zones/z1/cod", json={"enabled": True}, headers=ADMIN)
    assert "cod" in methods(c, h, 500, "z1")


def test_auth_required(ctx):
    c, *_ = ctx
    assert c.get("/payments/options", params={"zone_id": "z1", "order_value": 1}).status_code == 401
    assert c.put("/ops/zones/z1/cod", json={"enabled": False}).status_code == 403
    assert c.post("/ops/customers/x/cod-rejections").status_code == 403


def test_invalid_order_value(ctx):
    c, h, *_ = ctx
    assert c.get("/payments/options", params={"zone_id": "z1", "order_value": -1}, headers=h).status_code == 422


def test_policy_constants():
    assert COD_MAX_ORDER_VALUE == 1500 and COD_REJECTION_LIMIT == 2 and COD_REJECTION_WINDOW == 30 * DAY
    assert CodPolicy().allowed("z", "c", 1500)
