"""Rank real pure buy orders for the exact variants held in an inventory."""
from concurrent.futures import ThreadPoolExecutor,as_completed
from dataclasses import dataclass
from decimal import Decimal
import time

import throttle
from market import MarketError,Listing,collect_listings,total_scrap,reference_price
from profit_scanner import fresh_enough,executable_pure,offer_identity
from steam_inventory import InventoryItem


@dataclass(frozen=True)
class SaleFilters:
    min_percent: Decimal=Decimal(10)
    min_advantage_scrap: Decimal=Decimal(9)
    max_reference_days: int=7
    max_offer_hours: int=72


@dataclass(frozen=True)
class SaleResult:
    item: InventoryItem
    offer: Listing | None
    fair_scrap: Decimal | None
    advantage_scrap: Decimal | None
    advantage_percent: Decimal | None
    exceptional: bool
    reference: dict | None
    reference_fresh: bool
    max_quantity: int
    checked_at: float
    errors: tuple[str,...]=()
    sources: tuple=()
    bids: tuple=()  # every valid buy offer, highest first (for splitting a stack over several buyers)


def reference_value(record,rate):
    if not record or not rate or not isinstance(record.get('buy'),dict) or not isinstance(record.get('sell'),dict):return None
    for side in ('buy','sell'):
        price=record[side]
        if not price or not set(price).issubset({'keys','metal'}):return None
        try:
            values=[Decimal(str(price.get(k,0))) for k in ('keys','metal')]
            if not all(v.is_finite() and v>=0 for v in values):return None
        except Exception:return None
    low,high=total_scrap(record['buy'],rate),total_scrap(record['sell'],rate)
    return (low+high)/2 if high>=low and high>0 else None


def allocate_bids(bids,quantity):
    """Greedy split of ``quantity`` pieces over buy offers (highest first). Returns ([(offer, pieces)], unsold).

    A bid without a stated capacity takes one piece. Only what the buyers confirm is counted."""
    left,lines=quantity,[]
    for offer in bids:
        take=min(left,offer.stock if offer.stock is not None else 1)
        if take>0:
            lines.append((offer,take))
            left-=take
        if left<=0:break
    return lines,left


def evaluate_sale(item,offers,record,rate,filters,steamid='',now=None,errors=(),sources=()):
    now=time.time() if now is None else now
    bids=[o for o in offers if o.side=='buy' and executable_pure(o.price)
          and (o.stock is None or o.stock>0) and (not steamid or o.steamid!=steamid)
          and fresh_enough(o,now,filters.max_offer_hours)]
    # No base-variant quote is substituted for unresolved or premium attributes.
    if not item.sku or item.reason or not item.tradable:bids=[]
    offer=max(bids,key=lambda o:total_scrap(o.price,rate),default=None)
    fair=reference_value(record,rate) if item.sku and not item.reason else None
    gain=total_scrap(offer.price,rate)-fair if offer and fair is not None else None
    percent=gain/fair*100 if gain is not None and fair>0 else None
    try:
        age=now-float(record.get('time') or 0) if record else float('inf')
        fresh=-300<=age<=filters.max_reference_days*86400
    except (ValueError,TypeError):fresh=False
    exceptional=bool(offer and offer.stock is not None and gain is not None and gain>0
                     and gain>=filters.min_advantage_scrap and percent>=filters.min_percent and fresh)
    qty=min(item.quantity,offer.stock if offer.stock is not None else 1) if offer else 0
    ranked=tuple(sorted(bids,key=lambda o:total_scrap(o.price,rate),reverse=True))
    return SaleResult(item,offer,fair,gain,percent,exceptional,record,fresh,qty,now,tuple(errors),tuple(sources),ranked)


def scan_inventory(inventory,records,rate,filters,token='',browser=None,progress=None):
    references={r['sku']:r for r in records if r.get('sku')}
    eligible=[i for i in inventory.items if i.sku and not i.reason and i.tradable]
    results=[]
    def check(item):
        if throttle.all_paused():
            return evaluate_sale(item,[],references.get(item.sku),rate,filters,inventory.steamid,
                                 errors=["Nicht geprüft: alle Marktplätze haben Anfragen begrenzt (Pause aktiv)"])
        offers,errors,sources=collect_listings(item.name,item.sku,token,browser,bulk=True)
        return evaluate_sale(item,offers,references.get(item.sku),rate,filters,inventory.steamid,
                             errors=errors,sources=sources)
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures={pool.submit(check,item):item for item in eligible}
        for done,future in enumerate(as_completed(futures),1):
            item=futures[future]
            try:results.append(future.result())
            except (MarketError,ValueError,KeyError) as exc:
                results.append(evaluate_sale(item,[],references.get(item.sku),rate,filters,inventory.steamid,errors=[str(exc)]))
            if progress:progress(done,len(eligible),item.name)
    return sorted(results,key=lambda r:(r.exceptional,r.offer is not None,
        r.advantage_scrap if r.advantage_scrap is not None else Decimal('-Infinity')),reverse=True)


def recheck_sale(result,steamid,rate,filters,quantity=1,token='',browser=None):
    from marketplaces import public_scrap_prices
    public_scrap_prices.cache_clear()
    throttle.clear_cache()
    offers,errors,sources=collect_listings(result.item.name,result.item.sku,token,browser)
    original=result.offer
    matching=[o for o in offers if original and offer_identity(o)==offer_identity(original)
              and o.price==original.price]
    if not matching or not any(o.stock is None and quantity==1 or o.stock is not None and o.stock>=quantity for o in matching):
        raise MarketError("Das angezeigte Ankaufangebot ist nicht mehr zum gleichen Preis und mit ausreichender Menge verfügbar. Bitte neu prüfen.")
    # Refresh the quote before repeating any 'above market' comparison.
    try:record=reference_price(result.item.sku)
    except MarketError:record=None
    current=evaluate_sale(result.item,matching,record,rate,filters,steamid,errors=errors,sources=sources)
    if current.offer is None or quantity>current.max_quantity:raise MarketError("Dieses Angebot passt nicht mehr zu deinem Inventar-Item.")
    return current
