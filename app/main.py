import os
import secrets
from decimal import Decimal
from typing import Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from pydantic import BaseModel, Field, field_validator, model_validator

from app.addresses import AddressStore
from app.customers import AuthError, CustomerStore
from app.otp import OtpError, OtpService
from app.partners import PartnerStore
from app.payments import CodPolicy
from app.restaurants import BankAccount, OutletStore, RestaurantStore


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


class CodToggle(BaseModel):
    enabled: bool


class RejectRequest(BaseModel):
    reason: str


class GeoPoint(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)


class AddressIn(BaseModel):
    label: str = Field(min_length=1, max_length=50)
    text: str = Field(min_length=1)
    geo_point: GeoPoint
    instructions: str | None = None
    # POST: true makes it the default. PUT: true promotes it; false/omitted leaves default status unchanged
    # (a customer's default can only be replaced by marking another address default).
    is_default: bool = False


def _address_public(a):
    return {
        "id": a.id,
        "label": a.label,
        "text": a.text,
        "geo_point": a.geo_point,
        "instructions": a.instructions,
        "is_default": a.is_default,
    }


class CustomerLogin(BaseModel):
    mobile: str
    otp: str
    device_id: str = Field(min_length=8, max_length=128, pattern=r"^\S+$")  # client-generated


class RefreshRequest(BaseModel):
    refresh_token: str


class BankAccountIn(BaseModel):
    holder_name: str = Field(min_length=1)
    account_number: str = Field(pattern=r"^\d{9,18}$")
    ifsc: str = Field(pattern=r"^[A-Z]{4}0[A-Z0-9]{6}$")


class RestaurantCreate(BaseModel):
    legal_name: str = Field(min_length=1)
    fssai_licence: str = Field(pattern=r"^\d{14}$")  # FSSAI licence numbers are 14 digits
    bank_account: BankAccountIn


WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_HHMM = r"^([01]\d|2[0-3]):[0-5]\d$"


class TimeWindow(BaseModel):
    open: str = Field(pattern=_HHMM)
    close: str = Field(pattern=_HHMM)

    @model_validator(mode="after")
    def _ordered(self):
        if self.open >= self.close:
            raise ValueError("open must be before close")
        return self


class OutletIn(BaseModel):
    name: str = Field(min_length=1)
    address: str = Field(min_length=1)
    geo_point: GeoPoint
    cuisine_tags: list[str] = Field(min_length=1)
    # weekday -> windows; a missing or empty day means closed
    opening_hours: dict[str, list[TimeWindow]]
    avg_prep_minutes: int = Field(ge=5, le=60)

    @field_validator("opening_hours")
    @classmethod
    def _weekdays(cls, v):
        bad = set(v) - set(WEEKDAYS)
        if bad:
            raise ValueError(f"unknown weekday keys: {sorted(bad)}")
        return v

    @field_validator("cuisine_tags")
    @classmethod
    def _tags(cls, v):
        tags = [t.strip().lower() for t in v]
        if any(not t for t in tags):
            raise ValueError("blank cuisine tag")
        return sorted(set(tags))


def _outlet_public(o):
    return {"id": o.id, "restaurant_id": o.restaurant_id, **o.profile}


def _restaurant_public(r):
    # Never echo the full account number back.
    return {
        "id": r.id,
        "legal_name": r.legal_name,
        "fssai_licence": r.fssai_licence,
        "bank_account": {
            "holder_name": r.bank_account.holder_name,
            "account_number_last4": r.bank_account.account_number[-4:],
            "ifsc": r.bank_account.ifsc,
        },
    }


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
    app.state.otp = OtpService()  # delivery partners
    app.state.customer_otp = OtpService()
    app.state.customers = CustomerStore()
    app.state.addresses = AddressStore()
    app.state.partners = PartnerStore()
    app.state.restaurants = RestaurantStore()
    app.state.outlets = OutletStore()
    app.state.cod = CodPolicy()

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

    @app.post("/customers/otp/request", status_code=202)
    def request_customer_otp(body: OtpRequest):
        try:
            app.state.customer_otp.request(body.mobile)  # sent via SMS provider; never returned
        except OtpError as e:
            raise HTTPException(e.status, e.code)
        return {"status": "sent"}

    @app.post("/customers/otp/verify")
    def verify_customer_otp(body: OtpVerify):
        try:
            return {"verification_token": app.state.customer_otp.verify(body.mobile, body.otp)}
        except OtpError as e:
            raise HTTPException(e.status, e.code)

    @app.post("/customers/login")
    def customer_login(body: CustomerLogin):
        try:
            app.state.customer_otp.verify(body.mobile, body.otp)
        except OtpError as e:
            raise HTTPException(e.status, e.code)
        customer = app.state.customers.get_or_create(body.mobile)
        return {"customer_id": customer.id, **app.state.customers.login(customer, body.device_id)}

    @app.post("/customers/token/refresh")
    def customer_refresh(body: RefreshRequest):
        try:
            return app.state.customers.refresh(body.refresh_token)
        except AuthError as e:
            raise HTTPException(401, str(e))

    def current_customer(authorization: str | None = Header(None)):
        if not authorization or not authorization.lower().startswith("bearer "):
            raise HTTPException(401, "missing_token")
        try:
            return app.state.customers.authenticate(authorization[7:].strip())
        except AuthError as e:
            raise HTTPException(401, str(e))

    @app.get("/customers/me/devices")
    def list_my_devices(customer=Depends(current_customer)):
        return app.state.customers.list_devices(customer.id)

    @app.delete("/customers/me/devices/{device_id}", status_code=204)
    def revoke_my_device(device_id: str, customer=Depends(current_customer)):
        if not app.state.customers.revoke_device(customer.id, device_id):
            raise HTTPException(404, "device_not_found")

    def _address_or_404(customer, address_id: str):
        a = app.state.addresses.get(customer.id, address_id)
        if a is None:
            raise HTTPException(404, "address_not_found")
        return a

    @app.post("/customers/me/addresses", status_code=201)
    def add_address(body: AddressIn, customer=Depends(current_customer)):
        a = app.state.addresses.add(
            customer.id, body.label.strip(), body.text.strip(), body.geo_point.model_dump(), body.instructions, body.is_default
        )
        return _address_public(a)

    @app.get("/customers/me/addresses")
    def list_addresses(customer=Depends(current_customer)):
        return [_address_public(a) for a in app.state.addresses.for_customer(customer.id)]

    @app.put("/customers/me/addresses/{address_id}")
    def update_address(address_id: str, body: AddressIn, customer=Depends(current_customer)):
        a = _address_or_404(customer, address_id)
        app.state.addresses.update(
            a, body.label.strip(), body.text.strip(), body.geo_point.model_dump(), body.instructions, body.is_default
        )
        return _address_public(a)

    @app.delete("/customers/me/addresses/{address_id}", status_code=204)
    def delete_address(address_id: str, customer=Depends(current_customer)):
        app.state.addresses.delete(_address_or_404(customer, address_id))

    @app.post("/ops/customers/{customer_id}/devices/{device_id}/revoke", status_code=204, dependencies=[Depends(require_ops_admin)])
    def ops_revoke_device(customer_id: str, device_id: str):
        if not app.state.customers.revoke_device(customer_id, device_id):
            raise HTTPException(404, "device_not_found")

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

    @app.post("/ops/restaurants", status_code=201, dependencies=[Depends(require_ops_admin)])
    def create_restaurant(body: RestaurantCreate):
        store = app.state.restaurants
        if store.fssai_taken(body.fssai_licence):
            raise HTTPException(409, "fssai_already_registered")
        r = store.create(body.legal_name.strip(), body.fssai_licence, BankAccount(**body.bank_account.model_dump()))
        return _restaurant_public(r)

    @app.get("/ops/restaurants/{restaurant_id}", dependencies=[Depends(require_ops_admin)])
    def get_restaurant(restaurant_id: str):
        r = app.state.restaurants.get(restaurant_id)
        if r is None:
            raise HTTPException(404, "restaurant_not_found")
        return _restaurant_public(r)

    def _restaurant_or_404(restaurant_id: str):
        if app.state.restaurants.get(restaurant_id) is None:
            raise HTTPException(404, "restaurant_not_found")

    def _outlet_or_404(restaurant_id: str, outlet_id: str):
        o = app.state.outlets.get(outlet_id)
        if o is None or o.restaurant_id != restaurant_id:
            raise HTTPException(404, "outlet_not_found")
        return o

    @app.post("/ops/restaurants/{restaurant_id}/outlets", status_code=201, dependencies=[Depends(require_ops_admin)])
    def create_outlet(restaurant_id: str, body: OutletIn):
        _restaurant_or_404(restaurant_id)
        return _outlet_public(app.state.outlets.save(restaurant_id, body.model_dump()))

    @app.put("/ops/restaurants/{restaurant_id}/outlets/{outlet_id}", dependencies=[Depends(require_ops_admin)])
    def update_outlet(restaurant_id: str, outlet_id: str, body: OutletIn):
        _restaurant_or_404(restaurant_id)
        _outlet_or_404(restaurant_id, outlet_id)
        return _outlet_public(app.state.outlets.save(restaurant_id, body.model_dump(), outlet_id))

    @app.get("/ops/restaurants/{restaurant_id}/outlets/{outlet_id}", dependencies=[Depends(require_ops_admin)])
    def get_outlet(restaurant_id: str, outlet_id: str):
        _restaurant_or_404(restaurant_id)
        return _outlet_public(_outlet_or_404(restaurant_id, outlet_id))

    @app.get("/ops/restaurants/{restaurant_id}/outlets", dependencies=[Depends(require_ops_admin)])
    def list_outlets(restaurant_id: str):
        _restaurant_or_404(restaurant_id)
        return [_outlet_public(o) for o in app.state.outlets.list_for(restaurant_id)]

    @app.get("/payments/options")
    def payment_options(zone_id: str, order_value: Decimal = Query(ge=0), customer=Depends(current_customer)):
        return {"methods": app.state.cod.methods(zone_id, customer.id, order_value)}

    @app.put("/ops/zones/{zone_id}/cod", dependencies=[Depends(require_ops_admin)])
    def set_zone_cod(zone_id: str, body: CodToggle):
        app.state.cod.set_zone_enabled(zone_id, body.enabled)
        return {"zone_id": zone_id, "cod_enabled": body.enabled}

    @app.post("/ops/customers/{customer_id}/cod-rejections", status_code=201, dependencies=[Depends(require_ops_admin)])
    def record_cod_rejection(customer_id: str):
        app.state.cod.record_rejection(customer_id)
        return {"customer_id": customer_id, "recent_cod_rejections": app.state.cod.recent_rejections(customer_id)}

    return app


app = create_app()
