import time
from decimal import Decimal

ONLINE_METHODS = ("upi", "card", "netbanking", "wallet")
COD_MAX_ORDER_VALUE = Decimal("1500")  # rupees, inclusive
COD_REJECTION_LIMIT = 2
COD_REJECTION_WINDOW = 30 * 24 * 3600  # seconds


class CodPolicy:
    """COD eligibility: zone toggle (default on), order value cap, and recent-rejection lockout."""

    def __init__(self, clock=time.time):
        self.clock = clock
        self._zone_disabled: set[str] = set()
        self._rejections: dict[str, list[float]] = {}

    def set_zone_enabled(self, zone_id: str, enabled: bool) -> None:
        (self._zone_disabled.discard if enabled else self._zone_disabled.add)(zone_id)

    def zone_enabled(self, zone_id: str) -> bool:
        return zone_id not in self._zone_disabled

    def record_rejection(self, customer_id: str) -> None:
        self._rejections.setdefault(customer_id, []).append(self.clock())

    def recent_rejections(self, customer_id: str) -> int:
        cutoff = self.clock() - COD_REJECTION_WINDOW
        return sum(1 for t in self._rejections.get(customer_id, []) if t > cutoff)

    def allowed(self, zone_id: str, customer_id: str, order_value: Decimal | int | float) -> bool:
        return (
            self.zone_enabled(zone_id)
            and Decimal(str(order_value)) <= COD_MAX_ORDER_VALUE
            and self.recent_rejections(customer_id) < COD_REJECTION_LIMIT
        )

    def methods(self, zone_id: str, customer_id: str, order_value) -> list[str]:
        cod = ["cod"] if self.allowed(zone_id, customer_id, order_value) else []
        return [*ONLINE_METHODS, *cod]
