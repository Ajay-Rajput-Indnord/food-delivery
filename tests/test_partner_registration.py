import pytest
from fastapi.testclient import TestClient

from app.main import create_app


@pytest.fixture
def ctx():
    app = create_app()
    return TestClient(app), app.state


MOBILE = "+919800000001"


def _verified_token(client, state, mobile=MOBILE):
    client.post("/partners/otp/request", json={"mobile": mobile})
    code = state.otp.last_code(mobile)
    r = client.post("/partners/otp/verify", json={"mobile": mobile, "otp": code})
    assert r.status_code == 200
    return r.json()["verification_token"]


def test_registration_without_verified_otp_rejected(ctx):
    client, _ = ctx
    r = client.post("/partners/register", json={"mobile": MOBILE, "name": "Ravi"})
    assert r.status_code == 400
    assert r.json()["detail"] == "otp_not_verified"


def test_registration_with_bogus_token_rejected(ctx):
    client, _ = ctx
    r = client.post("/partners/register", json={"mobile": MOBILE, "name": "Ravi", "verification_token": "x"})
    assert r.status_code == 400


def test_registration_after_otp_succeeds(ctx):
    client, state = ctx
    token = _verified_token(client, state)
    r = client.post("/partners/register", json={"mobile": MOBILE, "name": "Ravi", "verification_token": token})
    assert r.status_code == 201
    assert r.json()["status"] == "pending_documents"


def test_token_bound_to_mobile_and_single_use(ctx):
    client, state = ctx
    token = _verified_token(client, state)
    r = client.post("/partners/register", json={"mobile": "+919800000002", "name": "A", "verification_token": token})
    assert r.status_code == 400
    ok = client.post("/partners/register", json={"mobile": MOBILE, "name": "A", "verification_token": token})
    assert ok.status_code == 201
    again = client.post("/partners/register", json={"mobile": MOBILE, "name": "A", "verification_token": token})
    assert again.status_code == 400


def test_wrong_otp_rejected_and_locks_after_five(ctx):
    client, state = ctx
    client.post("/partners/otp/request", json={"mobile": MOBILE})
    real = state.otp.last_code(MOBILE)
    wrong = "000000" if real != "000000" else "111111"
    for _ in range(5):
        assert client.post("/partners/otp/verify", json={"mobile": MOBILE, "otp": wrong}).status_code == 400
    r = client.post("/partners/otp/verify", json={"mobile": MOBILE, "otp": real})
    assert r.status_code == 429


def test_expired_otp_rejected(ctx):
    client, state = ctx
    client.post("/partners/otp/request", json={"mobile": MOBILE})
    code = state.otp.last_code(MOBILE)
    state.otp.clock = lambda: 10**10
    r = client.post("/partners/otp/verify", json={"mobile": MOBILE, "otp": code})
    assert r.status_code == 400
    assert r.json()["detail"] == "otp_expired"


def test_upload_documents(ctx):
    client, state = ctx
    token = _verified_token(client, state)
    pid = client.post("/partners/register", json={"mobile": MOBILE, "name": "Ravi", "verification_token": token}).json()["id"]
    r = client.post(f"/partners/{pid}/documents", json={"kind": "id", "reference": "s3://x/id.png"})
    assert r.status_code == 201
    r = client.post(f"/partners/{pid}/documents", json={"kind": "vehicle", "reference": "s3://x/rc.png"})
    assert r.status_code == 201
    assert client.post(f"/partners/{pid}/documents", json={"kind": "selfie", "reference": "x"}).status_code == 422
    assert client.post("/partners/nope/documents", json={"kind": "id", "reference": "x"}).status_code == 404
    assert client.get(f"/partners/{pid}").json()["status"] == "pending_review"
