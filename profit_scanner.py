"""Find positive, stock-backed spreads between offers of ONE exact SKU.

Reference prices only choose candidates. A reference price can never serve as
the other half of a trade. No orders are submitted by this module.
"""
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
import time

import throttle
from market import MarketError, Listing, collect_listings, get, metal_to_scrap, reference_price, total_scrap


class ScanPaused(MarketError):
    """Raised when every marketplace is in a cooldown; remaining items are not requested."""


@dataclass(frozen=True)
class ScanSettings:
    budget_scrap: Decimal
    min_profit_scrap: Decimal = Decimal(9)
    buffer_scrap: Decimal = Decimal(2)
    min_roi: Decimal = Decimal("0.5")
    max_age_hours: int = 72


@dataclass(frozen=True)
class Opportunity:
    name: str
    sku: str
    purchase: Listing
    resale: Listing
    cost_scrap: Decimal
    profit_scrap: Decimal
    roi: Decimal
    max_quantity: int
    checked_at: float
    reference: dict | None = None


LIQUID_SKUS=("725;6;uncraftable","725;6","5021;6","5020;6","5044;6","241;6",
             "5039;6","5050;6","31390;5;u295")


CATEGORIES=("Alle Kategorien","Unusuals","Killstreak-Waffen","Professional Killstreak",
            "Specialized Killstreak","Killstreak (Basis)","Andere Items")


def weapon_tier(sku):
    """Killstreak tier (1-3) of a weapon SKU; None for everything else. Kits and fabricators carry
    kt-N as well but are not weapons (they have a target/output definition)."""
    parts=sku.split(";")
    if any(p.startswith(("td-","od-")) for p in parts):
        return None
    for part in parts:
        if part.startswith("kt-") and part[3:].isdigit():
            return int(part[3:]) or None
    return None


def in_category(sku,category):
    unusual=sku.split(";")[1]=="5"
    tier=weapon_tier(sku)
    return {"Unusuals":unusual,"Andere Items":not unusual,"Killstreak-Waffen":tier is not None,
            "Professional Killstreak":tier==3,"Specialized Killstreak":tier==2,
            "Killstreak (Basis)":tier==1}.get(category,True)


def all_reference_items():
    data=get("https://pricedb.io/api/autob/items",timeout=(8,45)).json()
    if not data.get("success") or not isinstance(data.get("items"),list):
        raise MarketError("Der Itemkatalog für den Scanner konnte nicht geladen werden.")
    return data["items"]


def key_rates(record):
    if not record or any(record.get(side,{}).get("keys") for side in ("buy","sell")):
        raise MarketError("Kein verlässlicher aktueller Key-Kurs verfügbar.")
    bid=metal_to_scrap(record["buy"].get("metal",0))
    ask=metal_to_scrap(record["sell"].get("metal",0))
    if min(bid,ask)<=0 or ask<bid:
        raise MarketError("Der aktuelle Key-Kurs ist unplausibel.")
    return bid,ask


def candidate_items(records,category,budget,key_ask,current=None):
    found={}
    for row in records:
        sku=row.get("sku","")
        if not row.get("name") or ";" not in sku or sku in found:
            continue
        if not isinstance(row.get("buy"),dict) or not isinstance(row.get("sell"),dict):
            continue
        if not in_category(sku,category):
            continue
        value=total_scrap(row["buy"],key_ask)
        if value<=0 or value>budget*3:
            continue
        found[sku]=row
    def rank(row):
        bid=total_scrap(row["buy"],key_ask)
        ask=total_scrap(row["sell"],key_ask)
        spread=max(Decimal(0),ask-bid)/max(bid,1)
        return (0 if row["sku"] in LIQUID_SKUS else 1,spread,-float(row.get("time") or 0),row["sku"])
    ordered=sorted(found.values(),key=rank)
    if current and current.get("sku") in found:
        chosen=found[current["sku"]]
        ordered=[chosen]+[r for r in ordered if r["sku"]!=chosen["sku"]]
    return ordered


def offer_identity(offer):
    return (offer.source,offer.steamid or offer.seller,offer.listing_url,offer.side)


def same_counterparty(a,b):
    if a.steamid and b.steamid:
        return a.steamid==b.steamid
    return a.source==b.source and a.seller==b.seller


def fresh_enough(offer,now,max_age_hours):
    # A live page can publish current stock/prices without an individual timestamp.
    # When a timestamp IS supplied, honor the selected age limit.
    if not offer.updated:
        return True
    try:
        value=offer.updated
        if isinstance(value,str) and not value.isdigit():
            dt=datetime.fromisoformat(value.replace("Z","+00:00"))
            when=dt.replace(tzinfo=timezone.utc).timestamp() if dt.tzinfo is None else dt.timestamp()
        else:when=float(value)
        return -300<=now-when<=max_age_hours*3600
    except (ValueError,TypeError,OverflowError):
        return False


def executable_pure(price):
    try:
        if not price or not set(price).issubset({'keys','metal'}):return False
        keys=Decimal(str(price.get("keys",0)))
        metal=Decimal(str(price.get("metal",0)))
        return (keys.is_finite() and metal.is_finite() and keys>=0 and metal>=0
                and keys==keys.to_integral_value())
    except Exception:
        return False


def find_opportunities(item,offers,key_bid,key_ask,settings,now=None):
    now=time.time() if now is None else now
    stock=[o for o in offers if isinstance(o.stock,int) and o.stock>0
           and executable_pure(o.price) and fresh_enough(o,now,settings.max_age_hours)]
    asks=[o for o in stock if o.side=="sell"]
    bids=[o for o in stock if o.side=="buy"]
    found=[]
    for ask in asks:
        cost=total_scrap(ask.price,key_ask)
        if cost<=0 or cost>settings.budget_scrap:
            continue
        for bid in bids:
            if same_counterparty(ask,bid):
                continue
            # Matching key amounts cancel. Only a net key conversion incurs spread.
            delta_keys=Decimal(str(bid.price.get("keys",0)))-Decimal(str(ask.price.get("keys",0)))
            delta_metal=metal_to_scrap(bid.price.get("metal",0))-metal_to_scrap(ask.price.get("metal",0))
            profit=delta_keys*(key_bid if delta_keys>=0 else key_ask)+delta_metal-settings.buffer_scrap
            roi=profit/cost*100
            if profit<=0 or profit<settings.min_profit_scrap or roi<settings.min_roi:
                continue
            qty=min(ask.stock,bid.stock,int(settings.budget_scrap//cost))
            if qty>0:
                found.append(Opportunity(item["name"],item["sku"],ask,bid,cost,profit,roi,qty,now,item))
    return sorted(found,key=lambda d:(d.profit_scrap,d.roi),reverse=True)


def scan_items(items,settings,key_bid,key_ask,token="",browser=None,progress=None):
    deals=[]
    coverage=[]
    def check(item):
        # Every source is limiting us: stop instead of sending requests that cannot succeed.
        if throttle.all_paused():
            raise ScanPaused("Alle Marktplätze haben Anfragen begrenzt; der Scan pausiert.")
        offers,errors,reports=collect_listings(item["name"],item["sku"],token,browser,bulk=True)
        chances=find_opportunities(item,offers,key_bid,key_ask,settings)
        return item,chances[:1],errors,reports
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures={pool.submit(check,item):item for item in items}
        stopped=False
        for index,future in enumerate(as_completed(futures),1):
            item=futures[future]
            if future.cancelled():
                continue
            try:
                _,chances,errors,reports=future.result()
                deals.extend(chances)
                coverage.append({"Item":item["name"],"SKU":item["sku"],"Chancen":len(chances),
                                 "Quellen":", ".join(f"{r.source}: {r.state}" for r in reports),
                                 "Fehler":"; ".join(errors)})
            except ScanPaused:
                if not stopped:
                    stopped=True
                    for pending in futures:pending.cancel()
                continue
            except (MarketError,ValueError,KeyError) as exc:
                coverage.append({"Item":item["name"],"SKU":item["sku"],"Chancen":0,"Quellen":"",
                                 "Fehler":str(exc)})
            if progress:progress(index,len(items),item["name"])
    return sorted(deals,key=lambda d:d.profit_scrap,reverse=True),coverage


def revalidate(deal,settings,quantity=1,token="",browser=None):
    from marketplaces import public_scrap_prices
    public_scrap_prices.cache_clear()
    throttle.clear_cache()  # a trade is about to be opened: prices must be fresh (still paced)
    key_bid,key_ask=key_rates(reference_price("5021;6"))
    item={"name":deal.name,"sku":deal.sku}
    offers,errors,reports=collect_listings(deal.name,deal.sku,token,browser)
    for current in find_opportunities(item,offers,key_bid,key_ask,settings):
        if (offer_identity(current.purchase)==offer_identity(deal.purchase)
            and offer_identity(current.resale)==offer_identity(deal.resale)
            and current.purchase.price==deal.purchase.price
            and current.resale.price==deal.resale.price
            and current.max_quantity>=quantity):
            return current
    raise MarketError("Dieses Angebotspaar ist nicht mehr zum angezeigten Preis und mit ausreichendem Bestand verfügbar. Bitte erneut scannen.")
