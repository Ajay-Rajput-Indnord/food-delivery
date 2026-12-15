import uuid

from fastapi import Depends, FastAPI, HTTPException, Request
from pydantic import BaseModel

from app.accounts import Account, AccountStore
from app.deps import require_transactor


class SignInRequest(BaseModel):
    account_id: str


class OrderRequest(BaseModel):
    outlet_id: str


def create_app() -> FastAPI:
    app = FastAPI(title="QuickBite")
    app.state.accounts = AccountStore()

    @app.post("/auth/sign-in")
    def sign_in(body: SignInRequest, request: Request):
        # Status is deliberately not checked: suspended accounts may sign in.
        acc = request.app.state.accounts.get(body.account_id)
        if acc is None:
            raise HTTPException(401, "invalid_credentials")
        return {"token": request.app.state.accounts.issue_token(acc.id), "status": acc.status}

    @app.post("/orders", status_code=201)
    def place_order(body: OrderRequest, acc: Account = Depends(require_transactor("customer"))):
        return {"id": uuid.uuid4().hex, "customer_id": acc.id, "outlet_id": body.outlet_id}

    @app.post("/deliveries/{delivery_id}/accept")
    def accept_delivery(delivery_id: str, acc: Account = Depends(require_transactor("delivery_partner"))):
        return {"delivery_id": delivery_id, "partner_id": acc.id}

    return app


app = create_app()
