"""Bulk sale of Robot Parts: where to sell everything in the backpack for the best total price.

Only real buy orders with confirmed capacity count. A buyer who takes 5 pieces is filled with
5 pieces; the rest goes to the next best buyer. Nothing is sold or reserved by this module.
"""
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from decimal import Decimal
import re
import time

import throttle
from market import MarketError, Listing, collect_listings, total_scrap
from profit_scanner import executable_pure, fresh_enough, offer_identity

# TF2 item schema, item type "Robot Part" (craft_item), quality Unique.
ROBO_PARTS = (
    (5700, "Pristine Robot Currency Digester"),
    (5701, "Pristine Robot Brainstorm Bulb"),
    (5702, "Reinforced Robot Emotion Detector"),
    (5703, "Reinforced Robot Humor Suppression Pump"),
    (5704, "Reinforced Robot Bomb Stabilizer"),
    (5705, "Battle-Worn Robot Taunt Processor"),
    (5706, "Battle-Worn Robot KB-808"),
    (5707, "Battle-Worn Robot Money Furnace"),
)
ROBO_SKUS = {f"{definition};6": name for definition, name in ROBO_PARTS}


NONCRAFTABLE = re.compile(r"not (?:usable|useable) in crafting|cannot be used in crafting", re.I)


def count_robo_parts(assets, descriptions):
    """Count Robot Parts straight from raw Steam inventory data, no price lookups needed.

    Returns (counts by SKU for tradable craftable parts, tradable non-craftable count, non-tradable count).
    """
    by_name = {name.casefold(): sku for sku, name in ROBO_SKUS.items()}
    counts, uncraftable, nontradable = {}, 0, 0
    for asset in assets:
        desc = descriptions.get((str(asset.get("classid")), str(asset.get("instanceid", "0"))))
        if not desc:
            continue
        raw = (desc.get("market_hash_name") or desc.get("name") or "").strip()
        base = raw[len("Non-Craftable "):] if raw.startswith("Non-Craftable ") else raw
        sku = by_name.get(base.casefold())
        app = desc.get("app_data") or {}
        if sku is None and str(app.get("def_index", "")).isdigit() and f"{app['def_index']};6" in ROBO_SKUS:
            sku = f"{app['def_index']};6"
        if sku is None or str(app.get("quality", "6")) != "6":
            continue
        try:
            amount = int(asset.get("amount", 1))
        except (TypeError, ValueError):
            amount = 1
        if desc.get("tradable") not in (1, True) or asset.get("tradable", 1) not in (1, True):
            nontradable += amount
        elif raw.startswith("Non-Craftable ") or any(NONCRAFTABLE.search(str(row.get("value", "")))
                                                     for row in desc.get("descriptions", [])):
            uncraftable += amount
        else:
            counts[sku] = counts.get(sku, 0) + amount
    return counts, uncraftable, nontradable


@dataclass(frozen=True)
class Fill:
    offer: Listing
    quantity: int
    unit_scrap: Decimal


@dataclass(frozen=True)
class PartPlan:
    sku: str
    name: str
    owned: int
    fills: tuple
    errors: tuple = ()
    sources: tuple = ()
    skipped: tuple = ()  # (offer, reason): higher bids that were left out on purpose

    @property
    def sold(self):
        return sum(f.quantity for f in self.fills)

    @property
    def unsold(self):
        return self.owned - self.sold

    @property
    def revenue_scrap(self):
        return sum(f.quantity * f.unit_scrap for f in self.fills)


@dataclass(frozen=True)
class BuyerLine:
    sku: str
    name: str
    quantity: int
    unit_scrap: Decimal
    offer: Listing


@dataclass(frozen=True)
class BuyerTotal:
    source: str
    seller: str
    lines: tuple

    @property
    def pieces(self):
        return sum(line.quantity for line in self.lines)

    @property
    def revenue_scrap(self):
        return sum(line.quantity * line.unit_scrap for line in self.lines)


@dataclass(frozen=True)
class BulkScan:
    plans: tuple
    buyers: tuple
    rate: Decimal
    checked_at: float
    owned: dict


def valid_bids(offers, now, max_age_hours, own_steamid=""):
    """Real, current buy orders with confirmed capacity, paid in keys and refined only."""
    return [o for o in offers
            if o.side == "buy" and executable_pure(o.price)
            and isinstance(o.stock, int) and o.stock > 0
            and (not own_steamid or o.steamid != own_steamid)
            and fresh_enough(o, now, max_age_hours)]


def skip_reason(offer, now, max_age_hours, own_steamid=""):
    if own_steamid and offer.steamid == own_steamid:
        return "dein eigenes Angebot"
    if not (isinstance(offer.stock, int) and offer.stock > 0):
        return "Menge nicht bestätigt"
    if not fresh_enough(offer, now, max_age_hours):
        return "älter als der gewählte Zeitraum"
    if not executable_pure(offer.price):
        return "nicht in Keys und Refined"
    return ""


def skipped_higher(offers, fills, rate, now, max_age_hours, own_steamid="", limit=3):
    """Buy orders paying more than the best used one, which were excluded - shown so nothing is hidden."""
    floor = max((total_scrap(f.offer.price, rate) for f in fills), default=None)
    out = []
    for offer in offers:
        if offer.side != "buy":
            continue
        reason = skip_reason(offer, now, max_age_hours, own_steamid)
        if reason and (floor is None or total_scrap(offer.price, rate) > floor):
            out.append((offer, reason))
    out.sort(key=lambda row: -total_scrap(row[0].price, rate))
    return tuple(out[:limit])


def bulk_totals(plans):
    """Revenue if every piece goes to the highest still-available buyer."""
    owned = sum(p.owned for p in plans)
    sold = sum(p.sold for p in plans)
    revenue = sum((p.revenue_scrap for p in plans), Decimal(0))
    return {"owned": owned, "sold": sold, "unsold": owned - sold, "revenue": revenue,
            "average": revenue / sold if sold else Decimal(0)}


def source_summary(plans):
    """Per website: for how many of the owned parts it was actually read, and why not otherwise."""
    summary = {}
    for plan in plans:
        for report in plan.sources:
            row = summary.setdefault(report.source, {"read": 0, "bids": 0, "other": {}, "url": report.url})
            if report.state == "Abgefragt":
                row["read"] += 1
                row["bids"] += report.count
            else:
                row["other"].setdefault(report.state, report.message)
    return summary


def ranked(bids, rate):
    return sorted(bids, key=lambda o: (-total_scrap(o.price, rate), -o.stock))


def plan_part(sku, name, owned, offers, rate, now=None, max_age_hours=72, own_steamid="", errors=(), sources=()):
    """Fill the owned pieces from the highest bid downwards."""
    now = time.time() if now is None else now
    remaining = owned
    fills = []
    for bid in ranked(valid_bids(offers, now, max_age_hours, own_steamid), rate):
        if remaining <= 0:
            break
        quantity = min(remaining, bid.stock)
        fills.append(Fill(bid, quantity, total_scrap(bid.price, rate)))
        remaining -= quantity
    return PartPlan(sku, name, owned, tuple(fills), tuple(errors), tuple(sources),
                    skipped_higher(offers, fills, rate, now, max_age_hours, own_steamid))


def buyer_totals(owned, bids_by_sku, rate, names=None):
    """What each single buyer would pay for everything it can take of the owned pieces."""
    names = names or ROBO_SKUS
    grouped = {}
    for sku, bids in bids_by_sku.items():
        have = owned.get(sku, 0)
        if have <= 0:
            continue
        best = {}
        for bid in bids:
            who = (bid.source, bid.steamid or bid.seller)
            if who not in best or total_scrap(bid.price, rate) > total_scrap(best[who].price, rate):
                best[who] = bid
        for who, bid in best.items():
            grouped.setdefault(who, []).append(
                BuyerLine(sku, names.get(sku, sku), min(have, bid.stock), total_scrap(bid.price, rate), bid))
    totals = [BuyerTotal(who[0], lines[0].offer.seller, tuple(lines)) for who, lines in grouped.items()]
    return sorted(totals, key=lambda t: (t.revenue_scrap, t.pieces), reverse=True)


def scan_robo(owned, rate, max_age_hours=72, token="", browser=None, own_steamid="", progress=None):
    """Look up buy orders for every robot part that is actually owned (fewer requests)."""
    wanted = {sku: qty for sku, qty in owned.items() if sku in ROBO_SKUS and qty > 0}
    if not wanted:
        raise MarketError("Keine Robo-Teile angegeben. Menge bei mindestens einem Teil eintragen.")
    now = time.time()
    plans = []
    bids_by_sku = {}

    def check(sku):
        if throttle.all_paused():
            raise MarketError("Alle Marktplätze haben Anfragen begrenzt (Pause aktiv); Suche angehalten.")
        offers, errors, sources = collect_listings(ROBO_SKUS[sku], sku, token, browser)
        return sku, offers, errors, sources

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = {pool.submit(check, sku): sku for sku in wanted}
        for done, future in enumerate(as_completed(futures), 1):
            sku = futures[future]
            try:
                _, offers, errors, sources = future.result()
            except (MarketError, ValueError, KeyError) as exc:
                offers, errors, sources = [], [str(exc)], []
            bids_by_sku[sku] = valid_bids(offers, now, max_age_hours, own_steamid)
            plans.append(plan_part(sku, ROBO_SKUS[sku], wanted[sku], offers, rate, now,
                                   max_age_hours, own_steamid, errors, sources))
            if progress:
                progress(done, len(wanted), ROBO_SKUS[sku])
    order = {sku: i for i, sku in enumerate(ROBO_SKUS)}
    plans.sort(key=lambda p: order[p.sku])
    return BulkScan(tuple(plans), tuple(buyer_totals(wanted, bids_by_sku, rate)), rate, now, wanted)


def recheck_fill(plan, fill, rate, max_age_hours=72, token="", browser=None, own_steamid=""):
    """Look the chosen order up again right before the trade page is opened."""
    from marketplaces import public_scrap_prices
    public_scrap_prices.cache_clear()
    throttle.clear_cache()
    offers, _, _ = collect_listings(plan.name, plan.sku, token, browser)
    for bid in valid_bids(offers, time.time(), max_age_hours, own_steamid):
        if (offer_identity(bid) == offer_identity(fill.offer) and bid.price == fill.offer.price
                and bid.stock >= fill.quantity):
            return bid
    raise MarketError("Dieses Ankaufangebot ist nicht mehr zum gleichen Preis und mit ausreichender Menge verfügbar. Bitte neu suchen.")
