import uuid
from dataclasses import dataclass

STATUSES = ("active", "suspended", "deactivated")


@dataclass
class Account:
    id: str
    role: str
    status: str = "active"


class AccountStore:
    """In-memory account repository; swap for a PostgreSQL-backed one later."""

    def __init__(self):
        self._accounts: dict[str, Account] = {}
        self._tokens: dict[str, str] = {}

    def create(self, role: str, status: str = "active") -> Account:
        if status not in STATUSES:
            raise ValueError(f"invalid status {status!r}")
        acc = Account(id=uuid.uuid4().hex, role=role, status=status)
        self._accounts[acc.id] = acc
        return acc

    def get(self, account_id: str) -> Account | None:
        return self._accounts.get(account_id)

    def set_status(self, account_id: str, status: str) -> None:
        if status not in STATUSES:
            raise ValueError(f"invalid status {status!r}")
        self._accounts[account_id].status = status

    def issue_token(self, account_id: str) -> str:
        token = uuid.uuid4().hex
        self._tokens[token] = account_id
        return token

    def resolve_token(self, token: str) -> Account | None:
        account_id = self._tokens.get(token)
        return self._accounts.get(account_id) if account_id else None
