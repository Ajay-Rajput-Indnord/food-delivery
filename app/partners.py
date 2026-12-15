import uuid
from dataclasses import dataclass, field


@dataclass
class Partner:
    id: str
    mobile: str
    name: str
    status: str = "pending_documents"
    documents: dict[str, str] = field(default_factory=dict)
    online: bool = False
    rejection_reason: str | None = None


class PartnerStore:
    REQUIRED_DOCS = ("id", "vehicle")

    def __init__(self):
        self._by_id: dict[str, Partner] = {}

    def mobile_taken(self, mobile: str) -> bool:
        return any(p.mobile == mobile for p in self._by_id.values())

    def create(self, mobile: str, name: str) -> Partner:
        p = Partner(id=uuid.uuid4().hex, mobile=mobile, name=name)
        self._by_id[p.id] = p
        return p

    def get(self, partner_id: str) -> Partner | None:
        return self._by_id.get(partner_id)

    def add_document(self, p: Partner, kind: str, reference: str) -> None:
        p.documents[kind] = reference
        if p.status in ("pending_documents", "rejected") and all(k in p.documents for k in self.REQUIRED_DOCS):
            p.status = "pending_review"
            p.rejection_reason = None

    def approve(self, p: Partner) -> None:
        if p.status != "pending_review":
            raise ValueError(p.status)
        p.status = "approved"

    def reject(self, p: Partner, reason: str) -> None:
        if p.status != "pending_review":
            raise ValueError(p.status)
        p.status = "rejected"
        p.rejection_reason = reason

    def go_online(self, p: Partner) -> None:
        if p.status != "approved":
            raise PermissionError(p.status)
        p.online = True

    def go_offline(self, p: Partner) -> None:
        p.online = False
