import hashlib
import secrets
import time
import uuid
from dataclasses import dataclass, field

ACCESS_TTL = 15 * 60
REFRESH_TTL = 30 * 24 * 3600


@dataclass
class Customer:
    id: str
    mobile: str


@dataclass
class DeviceSession:
    """One refresh token per (customer, device); the access token hangs off the same session."""

    customer_id: str
    device_id: str
    refresh_hash: str
    refresh_expires: float
    created_at: float
    access: dict[str, float] = field(default_factory=dict)  # access-token hash -> expiry
    revoked: bool = False


class AuthError(Exception):
    pass


def _h(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class CustomerStore:
    def __init__(self, clock=time.time):
        self.clock = clock
        self._by_mobile: dict[str, Customer] = {}
        self._by_id: dict[str, Customer] = {}
        self._sessions: dict[tuple[str, str], DeviceSession] = {}
        self._access: dict[str, DeviceSession] = {}
        self._refresh: dict[str, DeviceSession] = {}

    def get_or_create(self, mobile: str) -> Customer:
        c = self._by_mobile.get(mobile)
        if c is None:
            c = Customer(uuid.uuid4().hex, mobile)
            self._by_mobile[mobile] = c
            self._by_id[c.id] = c
        return c

    def get(self, customer_id: str) -> Customer | None:
        return self._by_id.get(customer_id)

    def _issue_access(self, s: DeviceSession) -> str:
        now = self.clock()
        for h in [h for h, exp in s.access.items() if exp <= now]:  # prune expired
            del s.access[h]
            self._access.pop(h, None)
        token = secrets.token_urlsafe(32)
        h = _h(token)
        s.access[h] = now + ACCESS_TTL
        self._access[h] = s
        return token

    def login(self, customer: Customer, device_id: str) -> dict:
        """Issue tokens bound to device_id; logging in again on a device replaces its session."""
        key = (customer.id, device_id)
        old = self._sessions.get(key)
        if old:
            self._drop(old)
        now = self.clock()
        refresh = secrets.token_urlsafe(32)
        s = DeviceSession(customer.id, device_id, _h(refresh), now + REFRESH_TTL, now)
        self._sessions[key] = s
        self._refresh[s.refresh_hash] = s
        return {
            "access_token": self._issue_access(s),
            "refresh_token": refresh,
            "expires_in": ACCESS_TTL,
            "device_id": device_id,
        }

    def refresh(self, refresh_token: str) -> dict:
        s = self._refresh.get(_h(refresh_token))
        if s is None or s.revoked or s.refresh_expires <= self.clock():
            raise AuthError("invalid_refresh_token")
        return {"access_token": self._issue_access(s), "expires_in": ACCESS_TTL, "device_id": s.device_id}

    def authenticate(self, access_token: str) -> Customer:
        h = _h(access_token)
        s = self._access.get(h)
        if s is None or s.revoked or s.access[h] <= self.clock():
            raise AuthError("invalid_token")
        return self._by_id[s.customer_id]

    def list_devices(self, customer_id: str) -> list[dict]:
        return [
            {"device_id": s.device_id, "created_at": s.created_at, "refresh_expires_at": s.refresh_expires}
            for s in self._sessions.values()
            if s.customer_id == customer_id and not s.revoked
        ]

    def revoke_device(self, customer_id: str, device_id: str) -> bool:
        s = self._sessions.get((customer_id, device_id))
        if s is None or s.revoked:
            return False
        self._drop(s)
        return True

    def _drop(self, s: DeviceSession) -> None:
        s.revoked = True
        self._sessions.pop((s.customer_id, s.device_id), None)
        self._refresh.pop(s.refresh_hash, None)
        for h in s.access:
            self._access.pop(h, None)
