from fastapi import Depends, Header, HTTPException, Request

from app.accounts import Account


def current_account(request: Request, authorization: str | None = Header(None)) -> Account:
    """Authenticate only; any status may pass (suspended users can sign in and read)."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "missing_token")
    acc = request.app.state.accounts.resolve_token(authorization[7:])
    if acc is None:
        raise HTTPException(401, "invalid_token")
    return acc


def require_transactor(*roles: str):
    """Gate for transactional endpoints: status is read live on every call,
    so a suspension applies immediately to tokens already issued."""

    def dep(acc: Account = Depends(current_account)) -> Account:
        if acc.status != "active":
            raise HTTPException(403, f"account_{acc.status}")
        if acc.role not in roles:
            raise HTTPException(403, "role_not_permitted")
        return acc

    return dep
