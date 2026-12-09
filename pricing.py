from dataclasses import dataclass
from enum import Enum
from typing import Iterable


SCRAP_PER_REF = 9


@dataclass(frozen=True)
class Item:
    name: str
    quality: str
    effect: str


class Side(Enum):
    SELL = "sell"
    BUY = "buy"


@dataclass(frozen=True)
class Offer:
    item: Item
    side: Side
    source: str
    keys: int
    metal_scrap: int

    def total_scrap(self, scrap_per_key: int) -> int:
        return self.keys * scrap_per_key + self.metal_scrap


@dataclass(frozen=True)
class Comparison:
    best_sell_offer: Offer | None
    best_buy_offer: Offer | None
    estimated_scrap: int | None


def compare_offers(
    item: Item, offers: Iterable[Offer], scrap_per_key: int
) -> Comparison:
    matching = [offer for offer in offers if offer.item == item]
    best_sell = min(
        (offer for offer in matching if offer.side is Side.SELL),
        key=lambda offer: offer.total_scrap(scrap_per_key),
        default=None,
    )
    best_buy = max(
        (offer for offer in matching if offer.side is Side.BUY),
        key=lambda offer: offer.total_scrap(scrap_per_key),
        default=None,
    )
    if best_sell is None or best_buy is None:
        return Comparison(best_sell, best_buy, None)

    total = best_sell.total_scrap(scrap_per_key) + best_buy.total_scrap(scrap_per_key)
    # Round a midpoint ending in half a Scrap up to the next whole Scrap.
    return Comparison(best_sell, best_buy, (total + 1) // 2)


def format_price(total_scrap: int, scrap_per_key: int) -> str:
    keys, metal_scrap = divmod(total_scrap, scrap_per_key)
    refined, remainder = divmod(metal_scrap, SCRAP_PER_REF)
    # Use TF2 trade notation for recurring decimals, e.g. 5 Scrap is 0.55 Ref.
    hundredths = remainder * 100 // SCRAP_PER_REF
    key_unit = "Key" if keys == 1 else "Keys"
    return f"{keys} {key_unit} + {refined},{hundredths:02d} Ref"
