import re

import pytest
from fastapi.testclient import TestClient

from app.main import create_app

MOBILE = "+919811111111"


class Clock:
    def __init__(self):
        self.now = 1_000_000.0

    def __call__(self):
        return self.now


@pytest.fixture
def ctx():
    app = create_app()
    clock = Clock()
    app.state.customer_otp.clock = clock
    return TestClient(app), app.state.customer_otp, clock


def _request(c):
    assert c.post("/customers/otp/request", json={"mobile": MOBILE}).status_code == 202


def _verify(c, code):
    return c.post("/customers/otp/verify", json={"mobile": MOBILE, "otp": code})


def _wrong(real):
    return "000000" if real != "000000" else "111111"


def test_otp_is_six_digits_and_not_exposed(ctx):
    c, svc, _ = ctx
    r = c.post("/customers/otp/request", json={"mobile": MOBILE})
    assert re.fullmatch(r"\d{6}", svc.last_code(MOBILE))
    assert svc.last_code(MOBILE) not in r.text


def test_valid_otp_verifies(ctx):
    c, svc, _ = ctx
    _request(c)
    r = _verify(c, svc.last_code(MOBILE))
    assert r.status_code == 200 and r.json()["verification_token"]


def test_otp_valid_at_exactly_five_minutes(ctx):
    c, svc, clock = ctx
    _request(c)
    clock.now += 300
    assert _verify(c, svc.last_code(MOBILE)).status_code == 200


def test_otp_expires_after_five_minutes(ctx):
    c, svc, clock = ctx
    _request(c)
    clock.now += 301
    r = _verify(c, svc.last_code(MOBILE))
    assert r.status_code == 400 and r.json()["detail"] == "otp_expired"


def test_otp_is_single_use(ctx):
    c, svc, _ = ctx
    _request(c)
    code = svc.last_code(MOBILE)
    assert _verify(c, code).status_code == 200
    assert _verify(c, code).status_code == 400


def test_lockout_after_five_failed_attempts_then_lifts_after_30_minutes(ctx):
    c, svc, clock = ctx
    _request(c)
    real = svc.last_code(MOBILE)
    for _ in range(5):
        assert _verify(c, _wrong(real)).status_code == 400
    assert _verify(c, real).status_code == 429  # even the right code is blocked
    assert c.post("/customers/otp/request", json={"mobile": MOBILE}).status_code == 429
    clock.now += 30 * 60 - 1
    assert _verify(c, real).status_code == 429
    clock.now += 2
    _request(c)
    assert _verify(c, svc.last_code(MOBILE)).status_code == 200


def test_four_failures_do_not_lock(ctx):
    c, svc, _ = ctx
    _request(c)
    real = svc.last_code(MOBILE)
    for _ in range(4):
        _verify(c, _wrong(real))
    assert _verify(c, real).status_code == 200


def test_requesting_new_code_does_not_reset_attempts(ctx):
    c, svc, _ = ctx
    for _ in range(5):
        _request(c)
        _verify(c, _wrong(svc.last_code(MOBILE)))
    assert c.post("/customers/otp/request", json={"mobile": MOBILE}).status_code == 429


def test_lockout_is_per_mobile(ctx):
    c, svc, _ = ctx
    _request(c)
    for _ in range(5):
        _verify(c, _wrong(svc.last_code(MOBILE)))
    other = "+919822222222"
    c.post("/customers/otp/request", json={"mobile": other})
    r = c.post("/customers/otp/verify", json={"mobile": other, "otp": svc.last_code(other)})
    assert r.status_code == 200


def test_verify_without_request(ctx):
    c, _, _ = ctx
    assert _verify(c, "123456").status_code == 400
