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


@dataclass
class Outlet:
    id: str
    restaurant_id: str
    profile: dict  # validated outlet profile (see OutletIn in app.main)


class OutletStore:
    def __init__(self):
        self._by_id: dict[str, Outlet] = {}

    def save(self, restaurant_id: str, profile: dict, outlet_id: str | None = None) -> Outlet:
        o = Outlet(outlet_id or uuid.uuid4().hex, restaurant_id, profile)
        self._by_id[o.id] = o
        return o

    def get(self, outlet_id: str) -> Outlet | None:
        return self._by_id.get(outlet_id)

    def list_for(self, restaurant_id: str) -> list[Outlet]:
        return [o for o in self._by_id.values() if o.restaurant_id == restaurant_id]
