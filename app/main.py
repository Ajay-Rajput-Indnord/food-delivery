import os
import secrets
from typing import Literal

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel

from app.otp import OtpError, OtpService
from app.partners import PartnerStore


class OtpRequest(BaseModel):
    mobile: str


class OtpVerify(BaseModel):
    mobile: str
    otp: str


class RegisterRequest(BaseModel):
    mobile: str
    name: str
    verification_token: str | None = None


class DocumentUpload(BaseModel):
    kind: Literal["id", "vehicle"]
    reference: str


class RejectRequest(BaseModel):
    reason: str


def _public(p):
    return {
        "id": p.id,
        "mobile": p.mobile,
        "name": p.name,
        "status": p.status,
        "documents": sorted(p.documents),
        "online": p.online,
        "rejection_reason": p.rejection_reason,
    }


def create_app(ops_admin_token: str | None = None) -> FastAPI:
    app = FastAPI(title="QuickBite")
    # Placeholder ops-admin auth; the design calls for SSO (OIDC/SAML) and is not built yet.
    admin_token = ops_admin_token or os.environ.get("OPS_ADMIN_TOKEN") or secrets.token_urlsafe(32)
    app.state.ops_admin_token = admin_token

    def require_ops_admin(x_ops_admin_token: str | None = Header(None)):
        if not x_ops_admin_token or not secrets.compare_digest(x_ops_admin_token, admin_token):
            raise HTTPException(403, "ops_admin_required")

    def _partner_or_404(partner_id: str):
        p = app.state.partners.get(partner_id)
        if p is None:
            raise HTTPException(404, "partner_not_found")
        return p
    app.state.otp = OtpService()
    app.state.partners = PartnerStore()

    @app.post("/partners/otp/request", status_code=202)
    def request_otp(body: OtpRequest):
        try:
            app.state.otp.request(body.mobile)  # delivered via SMS provider; never returned
        except OtpError as e:
            raise HTTPException(e.status, e.code)
        return {"status": "sent"}

    @app.post("/partners/otp/verify")
    def verify_otp(body: OtpVerify):
        try:
            return {"verification_token": app.state.otp.verify(body.mobile, body.otp)}
        except OtpError as e:
            raise HTTPException(e.status, e.code)

    @app.post("/partners/register", status_code=201)
    def register(body: RegisterRequest):
        if not app.state.otp.consume_token(body.verification_token, body.mobile):
            raise HTTPException(400, "otp_not_verified")
        if app.state.partners.mobile_taken(body.mobile):
            raise HTTPException(409, "mobile_already_registered")
        return _public(app.state.partners.create(body.mobile, body.name))

    @app.post("/partners/{partner_id}/documents", status_code=201)
    def upload_document(partner_id: str, body: DocumentUpload):
        p = app.state.partners.get(partner_id)
        if p is None:
            raise HTTPException(404, "partner_not_found")
        app.state.partners.add_document(p, body.kind, body.reference)
        return _public(p)

    @app.get("/partners/{partner_id}")
    def get_partner(partner_id: str):
        p = app.state.partners.get(partner_id)
        if p is None:
            raise HTTPException(404, "partner_not_found")
        return _public(p)

    @app.post("/ops/partners/{partner_id}/approve", dependencies=[Depends(require_ops_admin)])
    def approve_partner(partner_id: str):
        p = _partner_or_404(partner_id)
        try:
            app.state.partners.approve(p)
        except ValueError:
            raise HTTPException(409, "not_pending_review")
        return _public(p)

    @app.post("/ops/partners/{partner_id}/reject", dependencies=[Depends(require_ops_admin)])
    def reject_partner(partner_id: str, body: RejectRequest):
        p = _partner_or_404(partner_id)
        try:
            app.state.partners.reject(p, body.reason)
        except ValueError:
            raise HTTPException(409, "not_pending_review")
        return _public(p)

    @app.post("/partners/{partner_id}/online")
    def go_online(partner_id: str):
        p = _partner_or_404(partner_id)
        try:
            app.state.partners.go_online(p)
        except PermissionError:
            raise HTTPException(403, "partner_not_approved")
        return _public(p)

    @app.post("/partners/{partner_id}/offline")
    def go_offline(partner_id: str):
        p = _partner_or_404(partner_id)
        app.state.partners.go_offline(p)
        return _public(p)

    return app


app = create_app()
