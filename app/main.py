from typing import Literal

from fastapi import FastAPI, HTTPException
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


def _public(p):
    return {"id": p.id, "mobile": p.mobile, "name": p.name, "status": p.status, "documents": sorted(p.documents)}


def create_app() -> FastAPI:
    app = FastAPI(title="QuickBite")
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

    return app


app = create_app()
