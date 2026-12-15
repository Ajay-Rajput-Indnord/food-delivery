import pytest
from fastapi.testclient import TestClient

from app.main import create_app

MOBILE = "+919833333333"
OPS = {"X-Ops-Admin-Token": "secret"}


class Clock:
    now = 1_000_000.0

    def __call__(self):
        return self.now


@pytest.fixture
def ctx():
    app = create_app(ops_admin_token="secret")
    clock = Clock()
    app.state.customers.clock = clock
    app.state.customer_otp.clock = clock
    return TestClient(app), app.state, clock


def login(c, state, device_id="device-aaaa-1111", mobile=MOBILE, **kw):
    c.post("/customers/otp/request", json={"mobile": mobile})
    body = {"mobile": mobile, "otp": state.customer_otp.last_code(mobile), "device_id": device_id}
    return c.post("/customers/login", json={**body, **kw})


def bearer(tok):
    return {"Authorization": f"Bearer {tok}"}


def test_login_issues_tokens_bound_to_device_and_listed(ctx):
    c, st, _ = ctx
    r = login(c, st)
    assert r.status_code == 200
    body = r.json()
    assert body["expires_in"] == 900 and body["device_id"] == "device-aaaa-1111"
    devs = c.get("/customers/me/devices", headers=bearer(body["access_token"])).json()
    assert [d["device_id"] for d in devs] == ["device-aaaa-1111"]
    assert "refresh_token" not in str(devs)


@pytest.mark.parametrize("bad", [None, "", "short", "has space device"])
def test_device_identifier_required(ctx, bad):
    c, st, _ = ctx
    c.post("/customers/otp/request", json={"mobile": MOBILE})
    body = {"mobile": MOBILE, "otp": st.customer_otp.last_code(MOBILE)}
    if bad is not None:
        body["device_id"] = bad
    assert c.post("/customers/login", json=body).status_code == 422


def test_login_requires_valid_otp(ctx):
    c, st, _ = ctx
    c.post("/customers/otp/request", json={"mobile": MOBILE})
    wrong = "000000" if st.customer_otp.last_code(MOBILE) != "000000" else "111111"
    r = c.post("/customers/login", json={"mobile": MOBILE, "otp": wrong, "device_id": "device-aaaa-1111"})
    assert r.status_code == 400


def test_access_token_expires_after_15_minutes(ctx):
    c, st, clock = ctx
    tok = login(c, st).json()["access_token"]
    clock.now += 899
    assert c.get("/customers/me/devices", headers=bearer(tok)).status_code == 200
    clock.now += 2
    assert c.get("/customers/me/devices", headers=bearer(tok)).status_code == 401


def test_missing_or_garbage_token_rejected(ctx):
    c, _, _ = ctx
    assert c.get("/customers/me/devices").status_code == 401
    assert c.get("/customers/me/devices", headers=bearer("nope")).status_code == 401


def test_refresh_gives_new_access_token_and_expires_after_30_days(ctx):
    c, st, clock = ctx
    t = login(c, st).json()
    clock.now += 901
    r = c.post("/customers/token/refresh", json={"refresh_token": t["refresh_token"]})
    assert r.status_code == 200
    assert c.get("/customers/me/devices", headers=bearer(r.json()["access_token"])).status_code == 200
    clock.now += 30 * 24 * 3600
    assert c.post("/customers/token/refresh", json={"refresh_token": t["refresh_token"]}).status_code == 401


def test_revoking_one_device_leaves_others_authenticated(ctx):
    c, st, _ = ctx
    a = login(c, st, device_id="device-aaaa-1111").json()
    b = login(c, st, device_id="device-bbbb-2222").json()
    r = c.post(f"/ops/customers/{a['customer_id']}/devices/device-aaaa-1111/revoke", headers=OPS)
    assert r.status_code == 204
    assert c.post("/customers/token/refresh", json={"refresh_token": a["refresh_token"]}).status_code == 401
    assert c.get("/customers/me/devices", headers=bearer(a["access_token"])).status_code == 401
    assert c.post("/customers/token/refresh", json={"refresh_token": b["refresh_token"]}).status_code == 200
    devs = c.get("/customers/me/devices", headers=bearer(b["access_token"])).json()
    assert [d["device_id"] for d in devs] == ["device-bbbb-2222"]


def test_customer_can_revoke_own_device(ctx):
    c, st, _ = ctx
    a = login(c, st, device_id="device-aaaa-1111").json()
    b = login(c, st, device_id="device-bbbb-2222").json()
    assert c.delete("/customers/me/devices/device-aaaa-1111", headers=bearer(b["access_token"])).status_code == 204
    assert c.post("/customers/token/refresh", json={"refresh_token": a["refresh_token"]}).status_code == 401
    assert c.delete("/customers/me/devices/device-aaaa-1111", headers=bearer(b["access_token"])).status_code == 404


def test_cannot_revoke_another_customers_device(ctx):
    c, st, _ = ctx
    login(c, st, mobile=MOBILE)
    other = login(c, st, mobile="+919844444444", device_id="device-zzzz-9999").json()
    r = c.delete("/customers/me/devices/device-aaaa-1111", headers=bearer(other["access_token"]))
    assert r.status_code == 404


def test_relogin_on_same_device_replaces_old_tokens(ctx):
    c, st, _ = ctx
    old = login(c, st).json()
    new = login(c, st).json()
    assert old["customer_id"] == new["customer_id"]
    assert c.post("/customers/token/refresh", json={"refresh_token": old["refresh_token"]}).status_code == 401
    assert c.get("/customers/me/devices", headers=bearer(old["access_token"])).status_code == 401
    assert len(c.get("/customers/me/devices", headers=bearer(new["access_token"])).json()) == 1


def test_ops_revoke_requires_admin(ctx):
    c, st, _ = ctx
    a = login(c, st).json()
    assert c.post(f"/ops/customers/{a['customer_id']}/devices/device-aaaa-1111/revoke").status_code == 403
