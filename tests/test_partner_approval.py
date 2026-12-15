import pytest
from fastapi.testclient import TestClient

from app.main import create_app

MOBILE = "+919800000001"
OPS = {"X-Ops-Admin-Token": "secret"}


@pytest.fixture
def client():
    return TestClient(create_app(ops_admin_token="secret"))


def _register(client, docs=("id", "vehicle")):
    state = client.app.state
    client.post("/partners/otp/request", json={"mobile": MOBILE})
    tok = client.post("/partners/otp/verify", json={"mobile": MOBILE, "otp": state.otp.last_code(MOBILE)}).json()["verification_token"]
    pid = client.post("/partners/register", json={"mobile": MOBILE, "name": "R", "verification_token": tok}).json()["id"]
    for k in docs:
        client.post(f"/partners/{pid}/documents", json={"kind": k, "reference": f"ref-{k}"})
    return pid


def test_unapproved_partner_cannot_go_online(client):
    pid = _register(client)  # pending_review
    r = client.post(f"/partners/{pid}/online")
    assert r.status_code == 403
    assert r.json()["detail"] == "partner_not_approved"
    assert client.get(f"/partners/{pid}").json()["online"] is False


def test_partner_without_documents_cannot_go_online(client):
    pid = _register(client, docs=())
    assert client.post(f"/partners/{pid}/online").status_code == 403


def test_approved_partner_can_go_online_and_offline(client):
    pid = _register(client)
    assert client.post(f"/ops/partners/{pid}/approve", headers=OPS).json()["status"] == "approved"
    assert client.post(f"/partners/{pid}/online").json()["online"] is True
    assert client.post(f"/partners/{pid}/offline").json()["online"] is False


def test_ops_endpoints_require_admin_token(client):
    pid = _register(client)
    assert client.post(f"/ops/partners/{pid}/approve").status_code == 403
    assert client.post(f"/ops/partners/{pid}/approve", headers={"X-Ops-Admin-Token": "bad"}).status_code == 403
    assert client.get(f"/partners/{pid}").json()["status"] == "pending_review"


def test_cannot_approve_before_documents_complete(client):
    pid = _register(client, docs=("id",))
    assert client.post(f"/ops/partners/{pid}/approve", headers=OPS).status_code == 409


def test_rejected_partner_blocked_then_can_resubmit(client):
    pid = _register(client)
    r = client.post(f"/ops/partners/{pid}/reject", json={"reason": "blurry ID"}, headers=OPS)
    assert r.json()["status"] == "rejected" and r.json()["rejection_reason"] == "blurry ID"
    assert client.post(f"/partners/{pid}/online").status_code == 403
    client.post(f"/partners/{pid}/documents", json={"kind": "id", "reference": "new"})
    assert client.get(f"/partners/{pid}").json()["status"] == "pending_review"


def test_reupload_does_not_revoke_approval(client):
    pid = _register(client)
    client.post(f"/ops/partners/{pid}/approve", headers=OPS)
    client.post(f"/partners/{pid}/documents", json={"kind": "id", "reference": "x"})
    assert client.get(f"/partners/{pid}").json()["status"] == "approved"
