import uuid
from dataclasses import dataclass, field


@dataclass
class Partner:
    id: str
    mobile: str
    name: str
    status: str = "pending_documents"
    documents: dict[str, str] = field(default_factory=dict)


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
        if all(k in p.documents for k in self.REQUIRED_DOCS):
            p.status = "pending_review"
