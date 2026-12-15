import secrets
import time

OTP_TTL = 300
MAX_ATTEMPTS = 5
LOCKOUT = 30 * 60


class OtpError(Exception):
    def __init__(self, code: str, status: int = 400):
        self.code, self.status = code, status


class OtpService:
    """In-memory OTP + verification-token service (delivery goes through a provider in prod)."""

    def __init__(self, clock=time.time):
        self.clock = clock
        self._pending: dict[str, dict] = {}
        self._locked_until: dict[str, float] = {}
        self._failures: dict[str, int] = {}  # per mobile, survives re-requesting a code
        self._tokens: dict[str, str] = {}

    def request(self, mobile: str) -> str:
        if self._locked_until.get(mobile, 0) > self.clock():
            raise OtpError("locked_out", 429)
        code = f"{secrets.randbelow(10**6):06d}"
        self._pending[mobile] = {"code": code, "issued": self.clock()}
        return code

    def last_code(self, mobile: str) -> str:
        return self._pending[mobile]["code"]

    def verify(self, mobile: str, code: str) -> str:
        now = self.clock()
        if self._locked_until.get(mobile, 0) > now:
            raise OtpError("locked_out", 429)
        entry = self._pending.get(mobile)
        if entry is None:
            raise OtpError("otp_not_requested")
        if now - entry["issued"] > OTP_TTL:
            del self._pending[mobile]
            raise OtpError("otp_expired")
        if not secrets.compare_digest(entry["code"], code):
            self._failures[mobile] = self._failures.get(mobile, 0) + 1
            if self._failures[mobile] >= MAX_ATTEMPTS:
                self._locked_until[mobile] = now + LOCKOUT
                self._failures.pop(mobile)
                del self._pending[mobile]
            raise OtpError("otp_invalid")
        self._failures.pop(mobile, None)
        del self._pending[mobile]
        token = secrets.token_urlsafe(24)
        self._tokens[token] = mobile
        return token

    def consume_token(self, token: str | None, mobile: str) -> bool:
        """Single-use; token must belong to this mobile."""
        if not token or self._tokens.get(token) != mobile:
            return False
        del self._tokens[token]
        return True
