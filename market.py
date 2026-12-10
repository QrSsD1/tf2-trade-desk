"""Read-only market integrations. Quotes and executable listings stay separate."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from functools import lru_cache
import re
from urllib.parse import quote, urlencode, urlparse, parse_qs

import requests
from bs4 import BeautifulSoup

import throttle


class MarketError(RuntimeError):
    status = None


class SourcePaused(MarketError):
    """The site limited or blocked us; it is left alone for a while (see throttle.py)."""


def get(url, **kwargs):
    host = throttle.host_of(url)
    key = throttle.cache_key(url, kwargs.get("params"))
    hit = throttle.cached(host, key)
    if hit is not None:
        return hit
    try:
        throttle.pace(host)
    except throttle.Paused as paused:
        error = SourcePaused(f"{host}: pausiert bis {throttle.until_text(paused.until)} Uhr, "
                             "die Seite hat Anfragen begrenzt. Es wird bewusst nichts gesendet")
        error.status = paused.status
        raise error from None
    try:
        response = requests.get(url, timeout=kwargs.pop("timeout", (8, 20)), **kwargs)
        throttle.report(host, response.status_code, response.headers.get("Retry-After"))
        response.raise_for_status()
        throttle.store(host, key, response)
        return response
    except requests.RequestException as exc:
        status = getattr(exc.response, "status_code", None)
        reason = {401: "Zugangstoken fehlt oder ist ungültig",
                  403: "Zugriff blockiert (Bot-Schutz); Seite im Handelsbrowser öffnen und anmelden",
                  429: "Zu viele Anfragen; bitte später erneut versuchen"}.get(status)
        if reason is None:
            reason = (f"Serverfehler der Seite ({status}); die Seite ist gerade gestört, später erneut versuchen"
                      if isinstance(status, int) and status >= 500 else "Quelle nicht erreichbar")
        # Do not expose request URLs that might contain credentials.
        until = throttle.paused_hosts().get(host)
        if until:
            # This answer started a cooldown: say so right away, with the time it ends.
            error = SourcePaused(f"{urlparse(url).hostname}: {reason}. Pause bis {throttle.until_text(until)} Uhr, "
                                 "bis dahin wird nichts dorthin gesendet")
        else:
            error = MarketError(f"{urlparse(url).hostname}: {reason}")
        error.status=status
        raise error from None


def metal_to_scrap(metal):
    # TF2's .11/.22/.33 etc. denote ninths, not decimal money.
    value = Decimal(str(metal))
    return int((value * 9).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def price_text(price):
    keys = Decimal(str(price.get("keys", 0)))
    scrap = metal_to_scrap(price.get("metal", 0))
    whole, rem = divmod(scrap, 9)
    metal = f"{whole},{rem * 100 // 9:02d} Ref"
    return (f"{keys.normalize():f} {'Key' if keys == 1 else 'Keys'} + " if keys else "") + metal


def total_scrap(price, key_scrap):
    return Decimal(str(price.get("keys", 0))) * key_scrap + metal_to_scrap(price.get("metal", 0))


def multiply_price(price, quantity):
    return {"keys": price.get("keys", 0)*quantity,
            "metal": Decimal(metal_to_scrap(price.get("metal", 0))*quantity)/9}


def stamp(timestamp):
    if not timestamp:
        return "Zeitpunkt unbekannt"
    if isinstance(timestamp, str) and not timestamp.isdigit():
        dt = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    else:
        dt = datetime.fromtimestamp(float(timestamp), timezone.utc)
    return dt.astimezone().strftime("%d.%m.%Y %H:%M %Z")


def search_items(query):
    data = get("https://pricedb.io/api/search", params={"q": query, "limit": 50}).json()
    return data.get("data", {}).get("results", [])


KIT_WORDS = re.compile(r"\b(?:Kit|Fabricator)\b", re.I)
PREFIX_WORDS = re.compile(r"^(?:Non-Craftable|Strange|Genuine|Vintage|Haunted|Collector's|Festivized|"
                          r"Professional Killstreak|Specialized Killstreak|Killstreak|Australium)\s+", re.I)


def plain_weapon(name):
    """Name without quality/killstreak prefixes; what is left is the base item."""
    while True:
        stripped = PREFIX_WORDS.sub("", name, count=1)
        if stripped == name:
            return name
        name = stripped


def search_variants(query, tier=None, limit=80):
    """Name search that understands killstreak tiers and quality words ("pro ks rocket launcher").

    The price service only finds names that contain the typed text in order, so the query is
    rebuilt in the order price lists use. Without a tier, the killstreak versions of the same
    weapon are searched as well, otherwise they drown in the 50 results of a plain name.
    """
    from localization import compose_search, killstreak_tier, parse_search
    parsed = parse_search(query, tier)
    full = compose_search(parsed)
    queries = [full]
    if parsed["tier"]:
        queries.append(compose_search(parsed, with_qualifiers=False))
    elif parsed["base"]:
        queries.append("Killstreak " + parsed["base"])
    found, errors = {}, []

    def run(text):
        try:
            for row in search_items(text):
                if row.get("sku") and row.get("name"):
                    found.setdefault(row["sku"], row)
        except MarketError as exc:
            errors.append(exc)

    for text in dict.fromkeys(q for q in queries if q):
        run(text)
    if not found and query.strip():
        run(query.strip())  # last resort: the text exactly as typed
    if not found and errors:
        raise errors[0]
    wants_kit = bool(KIT_WORDS.search(query))
    base = parsed["base"].casefold()

    def rank(row):
        name = row["name"]
        exact = name.casefold() == full.casefold()
        # the weapon itself (with any prefix) before paint kits, skins and kits
        weapon = plain_weapon(name).casefold() == base
        kit = bool(KIT_WORDS.search(name)) and not wants_kit
        return (0 if exact else 1, 0 if weapon else 1, kit, killstreak_tier(name) or 0, name)

    return sorted(found.values(), key=rank)[:limit]


def reference_price(sku):
    return get("https://pricedb.io/api/item/" + quote(sku, safe="")).json()


@lru_cache(maxsize=1)
def catalog():
    data = get("https://sku.pricedb.io/api/schema").json()
    return data["raw"]["schema"]["items"]


def resolve_name(name):
    data = get("https://sku.pricedb.io/api/name/" + quote(name, safe="")).json()
    if not data.get("success"):
        raise MarketError("Itemname nicht eindeutig auflösbar")
    return data["data"]


def recognized_item(base_name, quality=None, effect=None):
    """Resolve identity independently of the paginated, fuzzy price search."""
    from localization import effect_query, canonical_effect
    if effect is not None:
        effect = canonical_effect(effect)
    quality_names = {1:"Genuine",3:"Vintage",11:"Strange",13:"Haunted",14:"Collector's"}
    if quality == 5:
        if effect is None:
            raise MarketError("Bitte zuerst den Unusual-Effekt auswählen.")
        query = effect_query(base_name, effect)
    else:
        prefix = quality_names.get(quality)
        query = f"{prefix} {base_name}" if prefix else base_name
    item = resolve_name(query)
    parts = item["sku"].split(";")
    if quality is not None and parts[1] != str(quality):
        raise MarketError("Die erkannte Qualität konnte nicht eindeutig zugeordnet werden.")
    if effect is not None and f"u{effect}" not in parts:
        raise MarketError("Der gewählte Effekt konnte nicht eindeutig zugeordnet werden.")
    return item


@dataclass(frozen=True)
class Listing:
    side: str  # sell = user buys, buy = user sells
    price: dict
    seller: str
    source: str
    listing_url: str
    steamid: str = ""
    trade_url: str = ""
    stock: int | None = None
    updated: str | int | None = None
    details: str = ""


UNLIMITED_STOCK = 65535
# Currency items can only be priced in a smaller unit: a Key listed for "20 Keys" is no real offer.
CURRENCY_SKUS = {"5021;6": "Key", "5002;6": "Refined Metal", "5001;6": "Reclaimed Metal", "5000;6": "Scrap Metal"}


def pure_price(price):
    """True for a price in Keys and Refined only, not negative and not zero (a USD or empty price is no offer here)."""
    try:
        if not isinstance(price, dict) or not price or set(price) - {"keys", "metal"}:
            return False
        values = [Decimal(str(price.get(unit) or 0)) for unit in ("keys", "metal")]
        return all(v.is_finite() and v >= 0 for v in values) and any(values)
    except (ArithmeticError, ValueError, TypeError):
        return False


def plausible_offers(sku, offers):
    """Drop listings that cannot be real trades; returns (kept, dropped_count)."""
    kept = [o for o in offers if pure_price(o.price)]
    if sku in CURRENCY_SKUS:
        kept = [o for o in kept if not o.price.get("keys")]
    return kept, len(offers) - len(kept)


def soup_html(text):
    # This site's streamed HTML puts final content in <template> nodes.
    return BeautifulSoup(re.sub(r"</?template\b[^>]*>", "", text), "html.parser")


def parse_everyday(html, name, url):
    soup = soup_html(html)
    offers = []
    seen = set()
    for row in soup.select('section[aria-label^="Selling"], section[aria-label^="Buying"]'):
        image = row.select_one('img[alt]:not([alt=""])')
        # Exact identity only. Never include the page's widened variants.
        if image is None or image.get("alt", "").casefold() != name.casefold():
            continue
        match = re.fullmatch(r"(Selling|Buying) (\d+) for (.+?)(?: each)?\.?", row.get("aria-label", ""))
        profile = row.select_one('a[href^="/inventory/"]')
        form = row.select_one('form[action^="/checkout/"]')
        if not match or profile is None or form is None:
            continue
        action = form["action"]
        if action in seen:
            continue
        seen.add(action)
        raw_price = match[3].replace(",", "")
        key_match = re.search(r"([\d.]+)\s*keys?", raw_price, re.I)
        metal_match = re.search(r"([\d.]+)\s*ref", raw_price, re.I)
        if not key_match and not metal_match:
            continue
        side = "sell" if match[1] == "Selling" else "buy"
        button = row.select_one("button[commandfor]")
        anchor = button.get("commandfor", "") if button else ""
        time = row.select_one("time[datetime]")
        description = row.select_one("[data-listing-description]")
        details = description.get_text(" ", strip=True) if description else ""
        stock = int(match[2])
        if stock >= UNLIMITED_STOCK:
            # 65535 is the site's "no limit" placeholder (uint16 maximum), not a confirmed capacity.
            stock = None
            details = (details + " " if details else "") + "Kein festes Limit angegeben (Seite zeigt 65535)."
        offers.append(Listing(
            side=side,
            price={"keys": float(key_match[1]) if key_match else 0,
                   "metal": float(metal_match[1]) if metal_match else 0},
            seller=profile.get_text(" ", strip=True), source="everyday.tf",
            listing_url=url + ("#" + anchor if anchor else ""),
            steamid=profile["href"].rsplit("/", 1)[-1], stock=stock,
            updated=time.get("datetime") if time else None,
            details=details))
    return offers


EMPTY_EVERYDAY = ("everyday.tf liefert gerade eine leere Seite (kein Angebot gelesen, nicht „keine Angebote“). "
                  "Die Seite selbst zeigt sich dann auch im Browser leer; später erneut versuchen")

_everyday_pages = {}


def everyday_listings(name, browser=None):
    # The search page only maps a name to its item page. That mapping does not change,
    # so it is looked up once per name and then costs no request at all.
    url = _everyday_pages.get(name.casefold())
    if url is None:
        search_url="https://everyday.tf/search-global?"+urlencode({"search":name})
        html=browser.snapshot("everyday.tf",search_url) if browser else None
        page = html if html is not None else get(search_url).text
        if not page.strip():
            raise MarketError(EMPTY_EVERYDAY)
        soup = soup_html(page)
        for link in soup.select('a[href^="/item/"]'):
            title = link.select_one("div > div")
            label = title.get_text(" ", strip=True) if title else link.get_text(" ", strip=True)
            if label.casefold() == name.casefold():
                # /widened/ pages intentionally match different variants. Use exact page.
                match = re.match(r"/item/(\d+)", link["href"])
                if match:
                    url = "https://everyday.tf/item/" + match[1]
                    _everyday_pages[name.casefold()] = url
                    break
    if not url:
        return []
    html=browser.snapshot("everyday.tf",url) if browser else None
    page = html if html is not None else get(url).text
    if not page.strip():
        raise MarketError(EMPTY_EVERYDAY)
    return parse_everyday(page, name, url)


def trade_link(steamid):
    if not re.fullmatch(r"7656119\d{10}", steamid):
        return ""
    soup = soup_html(get("https://everyday.tf/inventory/" + steamid).text)
    for link in soup.select('a[href]'):
        href = link["href"]
        if valid_trade_link(href, steamid):
            return href
    return ""


def valid_trade_link(url, steamid=""):
    parts = urlparse(url)
    params = parse_qs(parts.query)
    if parts.scheme != "https" or parts.netloc != "steamcommunity.com" or parts.path != "/tradeoffer/new/":
        return False
    partner = params.get("partner", [""])[0]
    if not partner.isdigit() or not params.get("token"):
        return False
    return not steamid or (steamid.isdigit() and int(steamid)-76561197960265728 == int(partner))


BPTF_QUALITIES = {"0": "Normal", "1": "Genuine", "3": "Vintage", "5": "Unusual", "6": "Unique", "9": "Self-Made",
                  "11": "Strange", "13": "Haunted", "14": "Collector's", "15": "Decorated Weapon"}


def backpack_item_url(name, sku):
    """Address of the backpack.tf page of one item variant, built only from the parts that site knows:
    /stats/<quality>/<name>/<Tradable>/<Craftable>[/<crate series or unusual effect>].

    The old link used a ``?sku=`` parameter, which backpack.tf does not know; it answered with an error page.
    Without enough information the plain classifieds search for the name is used, with the one parameter
    (``item``) every classifieds link has."""
    parts = (sku or "").split(";")
    quality = BPTF_QUALITIES.get(parts[1]) if len(parts) > 1 else None
    base = (name or "").strip()
    if not quality or not base:
        return "https://backpack.tf/classifieds" + ("?" + urlencode({"item": base}) if base else "")
    flags = parts[2:]
    series = next((p[1:] for p in flags if re.fullmatch(r"c\d+", p)), "")
    effect = next((p[1:] for p in flags if re.fullmatch(r"u\d+", p)), "")
    base = re.sub(r"^Non-Craftable\s+", "", base)
    if series:
        base = re.sub(r"\s*#\d+$", "", base)  # "Mann Co. Supply Crate #101": the series goes into the address
    if quality == "Unusual" and effect:
        from localization import translations
        label = next((e["name"] for e in translations()["effects"] if str(e["id"]) == effect), "")
        if label and base.casefold().startswith(label.casefold() + " "):
            base = base[len(label) + 1:]
    elif quality in ("Strange", "Vintage", "Genuine", "Haunted", "Collector's"):
        base = re.sub(r"^" + re.escape(quality) + r"\s+", "", base)
    segments = [quality, base, "Non-Tradable" if "untradable" in flags else "Tradable",
                "Non-Craftable" if "uncraftable" in flags else "Craftable"]
    if series or effect:
        segments.append(series or effect)
    return "https://backpack.tf/stats/" + "/".join(quote(s, safe="") for s in segments)


class OfferList(list):
    """Offers of one source plus a short remark on what was read and what was dropped."""
    note = ""


# Attributes a backpack.tf BUY order can demand that the plain variant (the SKU) does not have:
# Halloween spells (1004-1009), paint (142, 261), strange parts (380, 382, 384), a specific
# killstreaker (2013) or sheen (2014). Such an order pays for that special piece only, e.g.
# 46 keys for a double-spelled weapon that is otherwise worth 12.
PREMIUM_ATTRIBUTES = {1004, 1005, 1006, 1007, 1008, 1009, 142, 261, 380, 382, 384, 2013, 2014}


def demands_extras(item):
    for attribute in (item or {}).get("attributes") or []:
        try:
            index = int(attribute.get("defindex"))
        except (TypeError, ValueError, AttributeError):
            continue
        # 229 is the craft number; generic orders carry it without a value.
        if index in PREMIUM_ATTRIBUTES or (index == 229 and attribute.get("value") not in (None, "", 0, "0")):
            return True
    return False


def _backpack_rows(item_key, sku, token, name=None):
    data = get("https://backpack.tf/api/classifieds/listings/snapshot",
               params={"appid": 440, "sku": item_key, "token": token}).json()
    rows = data.get("listings", []) if isinstance(data, dict) else []
    offers, dropped = [], {"archiviert": 0, "andere Variante": 0, "ohne Preis": 0,
                           "nicht in Keys/Ref": 0, "Kaufgesuch nur für Sonderstücke": 0}
    for row in rows:
        if row.get("archived") or row.get("status", "active") not in ("active", None):
            dropped["archiviert"] += 1
            continue
        # Snapshot is item-scoped. Reject rows explicitly identified as another SKU.
        if row.get("item", {}).get("sku", sku) != sku:
            dropped["andere Variante"] += 1
            continue
        price = row.get("currencies")
        if not price or row.get("intent") not in ("buy", "sell", 0, 1):
            dropped["ohne Preis"] += 1
            continue
        if not pure_price(price):
            dropped["nicht in Keys/Ref"] += 1  # e.g. {"usd": 29.99}
            continue
        side = "sell" if row["intent"] in (1, "sell") else "buy"
        if side == "buy" and demands_extras(row.get("item")):
            dropped["Kaufgesuch nur für Sonderstücke"] += 1
            continue
        user = row.get("user") or {}
        offers.append(Listing(side, price, user.get("name", "backpack.tf-Händler"),
            "backpack.tf", backpack_item_url(name, sku),
            str(row.get("steamid", "")), user.get("tradeOfferUrl", ""),
            stock=_bptf_stock(row), updated=row.get("bump") or row.get("timestamp"),
            details=(row.get("details", "") + " " if row.get("details") else "") + "backpack.tf: ein Stück je Angebot."))
    return offers, len(rows), {k: v for k, v in dropped.items() if v}


def _bptf_stock(row):
    """A backpack.tf listing names one item (sell) or one wanted item (buy) unless it states an amount."""
    amount = row.get("amount")
    return amount if isinstance(amount, int) and not isinstance(amount, bool) and amount > 0 else 1


_BPTF_FORM = {"form": None}  # which spelling of the snapshot's "sku" parameter worked: "name" or "sku"


def backpack_listings(sku, token, name=None):
    """Listings of one variant from the backpack.tf snapshot API.

    The endpoint is documented with the item NAME in its ``sku`` parameter, so the name is asked
    first and the TF2 SKU string second, only when the first answer is empty. What was read and
    dropped is written into ``note`` so an empty result can be explained.
    """
    attempts = [key for key in dict.fromkeys([name, sku]) if key]
    # Every request counts against a tight limit: once one spelling has been answered with entries, only it is used.
    if _BPTF_FORM["form"] == "sku":
        attempts = [sku]
    elif _BPTF_FORM["form"] == "name" and name:
        attempts = [name]
    notes = []
    for key in attempts:
        offers, total, dropped = _backpack_rows(key, sku, token, name)
        label = "Name" if key == name else "SKU"
        if total:
            _BPTF_FORM["form"] = "name" if key == name else "sku"
        extra = ", ".join(f"{n} {why}" for why, n in dropped.items())
        notes.append(f"Abfrage per {label}: {total} Einträge" + (f", davon verworfen: {extra}" if extra else ""))
        if offers:
            result = OfferList(offers)
            result.note = "; ".join(notes)
            return result
    result = OfferList()
    result.note = "; ".join(notes)
    return result


def stock_note(offers):
    """How many of the read offers state a quantity (only those count for several pieces and in the scanner)."""
    known = sum(1 for o in offers if o.stock is not None)
    if not offers or known == len(offers):
        return " mit Bestand" if offers else ""
    return f", davon {known} mit Bestand" if known else " ohne Mengenangabe"


def collect_listings(name, sku, token="", browser=None, bulk=False):
    from marketplaces import (SourceReport, ManualSearch, NotListed, stn_listings, stn_url,
                              scrap_listings, scrap_url, crate_listings, crate_url)
    import market_apis
    offers, errors, reports = [], [], []
    bp_url = backpack_item_url(name, sku)
    jobs = [("everyday.tf", "https://everyday.tf/search-global?"+urlencode({"search":name}),lambda: everyday_listings(name,browser)),
            ("STN.Trading",stn_url(name,sku),lambda: stn_listings(name,sku,browser,bulk)),
            ("scrap.tf",scrap_url(sku),lambda: scrap_listings(name,sku,browser)),
            ("Crate.tf",crate_url(sku),lambda: crate_listings(name,sku,browser,bulk))]
    backpack = ("backpack.tf", bp_url, lambda: backpack_listings(sku, token, name))
    # backpack.tf allows only a few requests a minute. In a scan it can be asked last, and only for items
    # where another market has something (setting), so the limit is spent where it can matter.
    scan_mode = market_apis.bptf_scan_mode() if bulk else "always"
    deferred = None
    if not token:
        reports.append(SourceReport("backpack.tf","Token erforderlich","Optionalen Zugangstoken unter Einstellungen eintragen",0,bp_url))
    elif scan_mode == "never":
        reports.append(SourceReport("backpack.tf","Übersprungen","Einstellung: backpack.tf wird in Scans nicht abgefragt",0,bp_url))
    elif scan_mode == "others":
        deferred = backpack
    else:
        jobs.append(backpack)

    def settle(source, url, call):
        try:
            result = call()
            found,dropped=plausible_offers(sku,result)
            offers.extend(found)
            note=f"; {dropped} unplausible Preise ausgeschlossen" if dropped else ""
            if getattr(result,"note",""):note+=f" ({result.note})"
            reports.append(SourceReport(source,"Abgefragt",f"{len(found)} passende Angebote{stock_note(found)}{note}",len(found),url))
        except ManualSearch as exc:
            reports.append(SourceReport(source,"Manuell prüfen",str(exc),0,url))
        except NotListed as exc:
            reports.append(SourceReport(source,"Nicht gelistet",str(exc),0,url))
        except SourcePaused as exc:
            errors.append(f"{source}: {exc}")
            reports.append(SourceReport(source,"Pausiert",str(exc),0,url))
        except (MarketError, ValueError, KeyError) as exc:
            message=f"{source}: {exc}"
            errors.append(message)
            reports.append(SourceReport(source,"Nicht erreichbar",str(exc),0,url))

    with ThreadPoolExecutor(max_workers=5) as pool:
        pending = [(source,url,pool.submit(fn)) for source,url,fn in jobs]
        for source,url,future in pending:
            settle(source, url, future.result)
    if deferred:
        if offers:
            settle(*deferred)
        else:
            reports.append(SourceReport("backpack.tf","Übersprungen","Scan-Einstellung: nur wenn ein anderer Markt etwas hat (hier hatte keiner etwas)",0,bp_url))
    return offers, errors, reports
