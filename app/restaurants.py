import uuid
from dataclasses import dataclass


@dataclass
class BankAccount:
    holder_name: str
    account_number: str
    ifsc: str


@dataclass
class RestaurantPartner:
    id: str
    legal_name: str
    fssai_licence: str
    bank_account: BankAccount
    created_by: str = "ops_admin"


class RestaurantStore:
    def __init__(self):
        self._by_id: dict[str, RestaurantPartner] = {}

    def fssai_taken(self, licence: str) -> bool:
        return any(r.fssai_licence == licence for r in self._by_id.values())

    def create(self, legal_name: str, fssai_licence: str, bank: BankAccount) -> RestaurantPartner:
        r = RestaurantPartner(uuid.uuid4().hex, legal_name, fssai_licence, bank)
        self._by_id[r.id] = r
        return r

    def get(self, restaurant_id: str) -> RestaurantPartner | None:
        return self._by_id.get(restaurant_id)
