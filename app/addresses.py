import uuid
from dataclasses import dataclass


@dataclass
class Address:
    id: str
    customer_id: str
    label: str
    text: str
    geo_point: dict
    instructions: str | None
    is_default: bool = False


class AddressStore:
    """Invariant: a customer with at least one address has exactly one default."""

    def __init__(self):
        self._by_customer: dict[str, list[Address]] = {}

    def for_customer(self, customer_id: str) -> list[Address]:
        return list(self._by_customer.get(customer_id, []))

    def get(self, customer_id: str, address_id: str) -> Address | None:
        return next((a for a in self._by_customer.get(customer_id, []) if a.id == address_id), None)

    def add(self, customer_id: str, label, text, geo_point, instructions, make_default: bool) -> Address:
        items = self._by_customer.setdefault(customer_id, [])
        a = Address(uuid.uuid4().hex, customer_id, label, text, geo_point, instructions)
        items.append(a)
        if make_default or len(items) == 1:  # the first address is always the default
            self._set_default(items, a)
        return a

    def update(self, a: Address, label, text, geo_point, instructions, make_default: bool | None) -> None:
        a.label, a.text, a.geo_point, a.instructions = label, text, geo_point, instructions
        if make_default:
            self._set_default(self._by_customer[a.customer_id], a)

    def delete(self, a: Address) -> None:
        items = self._by_customer[a.customer_id]
        items.remove(a)
        if a.is_default and items:  # promote the oldest remaining address
            self._set_default(items, items[0])

    @staticmethod
    def _set_default(items: list[Address], chosen: Address) -> None:
        for x in items:
            x.is_default = x is chosen
