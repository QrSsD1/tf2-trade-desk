"""Official, documented market APIs (STN.Trading and Crate.tf), used when the user has a key.

* STN.Trading  https://api.stntrading.eu/docs  (key from https://stntrading.eu/dev/apikey, costs credits)
* Crate.tf     https://api.crate.tf/docs       (key in the X-API-Key header, whole catalog in a few pages)

An API answer is cleaner than a scraped page: no Cloudflare page, no changed layout. Every call goes
through throttle.py like all other requests. Whenever an API cannot be used (no key, credits low, key
rejected, error) ``ApiUnavailable`` is raised and the caller falls back to the normal page reading, so
a missing key never makes the tool worse. Nothing here ever creates a trade or transaction.
"""
import threading
import time

import requests

import throttle
from market import Listing, MarketError, OfferList

STN_BASE = "https://api.stntrading.eu"
CRATE_BASE = "https://api.crate.tf"
CRATE_PAGE = 250
CRATE_MAX_PAGES = 40
CATALOG_TTL = 60
STN_MIN_CREDIT = 20  # below this the credit-costing STN calls are left alone

MODES = {"single": "Nur bei Einzelabfragen (spart Credits)", "always": "Immer, auch in Scans", "off": "Nie"}
# backpack.tf: the v1 snapshot API is rate limited; Premium accounts get a higher limit.
BPTF_PLANS = {"standard": "Standard (ca. 6 Abfragen pro Minute)", "premium": "Premium (ca. 60 Abfragen pro Minute)"}
BPTF_INTERVAL = {"standard": 10.0, "premium": 1.5}
BPTF_SCAN = {"others": "Nur wenn ein anderer Markt etwas hat", "always": "Immer (langsam)", "never": "Nie"}


class ApiError(MarketError):
    """The API answered with an error or could not be reached."""


class ApiUnavailable(MarketError):
    """The API is not used for this request; the caller reads the page instead."""


_lock = threading.Lock()
_config = {"stn": "", "crate": "", "stn_mode": "single", "bptf_plan": "standard", "bptf_scan": "others"}
_disabled = {}   # name -> reason; set after a rejected key, cleared when the key changes
_credit = {"available": None, "cost": None, "at": 0.0}
_catalog = {"key": "", "at": 0.0, "items": {}}


def configure(stn="", crate="", stn_mode="single", bptf_plan="standard", bptf_scan="others"):
    """Set the keys for this run. A changed key gets a fresh start (rejection and cache forgotten)."""
    stn, crate = (stn or "").strip(), (crate or "").strip()
    with _lock:
        for name, value in (("stn", stn), ("crate", crate)):
            if _config[name] != value:
                _disabled.pop(name, None)
        if _config["crate"] != crate:
            _catalog.update(key="", at=0.0, items={})
        _config.update(stn=stn, crate=crate, stn_mode=stn_mode if stn_mode in MODES else "single",
                       bptf_plan=bptf_plan if bptf_plan in BPTF_PLANS else "standard",
                       bptf_scan=bptf_scan if bptf_scan in BPTF_SCAN else "others")
    throttle.set_interval("backpack.tf", BPTF_INTERVAL[_config["bptf_plan"]])


def reset():
    """Forget everything. Used by tests."""
    with _lock:
        _config.update(stn="", crate="", stn_mode="single", bptf_plan="standard", bptf_scan="others")
        _disabled.clear()
        _credit.update(available=None, cost=None, at=0.0)
        _catalog.update(key="", at=0.0, items={})


def credit():
    with _lock:
        return dict(_credit)


def bptf_scan_mode():
    """How backpack.tf takes part in scans: "others" (only when another market has something), "always", "never"."""
    return _config["bptf_scan"]


def has_key(name):
    return bool(_config.get(name))


def _usable(name):
    with _lock:
        if not _config[name]:
            raise ApiUnavailable("kein API-Schlüssel eingetragen")
        if name in _disabled:
            raise ApiUnavailable(_disabled[name])
        return _config[name]


def _disable(name, reason):
    with _lock:
        _disabled[name] = reason


def _api_get(url, params=None, headers=None, fresh=False):
    """One paced request. Returns (status, json or None, headers). Errors are NOT raised for HTTP statuses."""
    host = throttle.host_of(url)
    # the key is part of the cache key: a refused key must not be answered with another key's page
    cache_key = throttle.cache_key(url, params) + (tuple(sorted((headers or {}).items())),)
    hit = None if fresh else throttle.cached(host, cache_key)
    if hit is not None:
        return hit
    try:
        throttle.pace(host)
    except throttle.Paused as paused:
        raise ApiUnavailable(f"{host} pausiert bis {throttle.until_text(paused.until)} Uhr (Anfragen begrenzt)") from None
    try:
        response = requests.get(url, params=params, headers=headers, timeout=(8, 20))
    except requests.RequestException:
        raise ApiUnavailable(f"{host} nicht erreichbar") from None
    throttle.report(host, response.status_code, response.headers.get("Retry-After"))
    try:
        body = response.json()
    except ValueError:
        body = None
    result = (response.status_code, body, dict(response.headers))
    if response.status_code < 400:
        throttle.store(host, cache_key, result)
    return result


def _price(raw, metal_key):
    """API price -> the app's {"keys", "metal"} dict, or None when it is empty or odd."""
    if not isinstance(raw, dict):
        return None
    try:
        keys, metal = int(raw.get("keys", 0) or 0), float(raw.get(metal_key, 0) or 0)
    except (TypeError, ValueError):
        return None
    if keys < 0 or metal < 0 or (keys == 0 and metal == 0):
        return None
    return {"keys": keys, "metal": metal}


def _order(a, b):
    """A shop never pays more than it asks: the lower price is its bid, the higher its ask.

    Doing it this way keeps the result right whichever side the API calls "buy" or "sell".
    """
    if a is None or b is None:
        return None, None
    low, high = sorted((a, b), key=lambda p: (p["keys"], p["metal"]))
    return low, high


# ---- STN.Trading ----------------------------------------------------------------------------
def _note_credit(headers):
    def number(name):
        try:
            return int(headers.get(name))
        except (TypeError, ValueError):
            return None
    available, cost = number("X-Api-Credit-Available"), number("X-Api-Credit-Cost")
    if available is not None or cost is not None:
        with _lock:
            if available is not None:
                _credit["available"] = available - (cost or 0)
            _credit.update(cost=cost, at=time.time())


def stn_enabled(bulk=False):
    """True when the STN API should be tried: key set, mode allows it, credits not low."""
    with _lock:
        if not _config["stn"] or "stn" in _disabled or _config["stn_mode"] == "off":
            return False
        if bulk and _config["stn_mode"] != "always":
            return False
        available = _credit["available"]
    return available is None or available >= STN_MIN_CREDIT


def _stn_problem(status, body):
    """Why an STN answer is no price: "key" (rejected), "credit" (used up), or other text. None = fine.

    STN reports errors as HTTP 200 with {"success": 0, "error": "..."} (measured with a wrong key,
    answer "Invalid API Key"), so the text is read as well as the status.
    """
    text = str(body.get("error") or "") if isinstance(body, dict) else ""
    lowered = text.lower()
    if status in (401, 403) or ("key" in lowered and ("invalid" in lowered or "missing" in lowered or "unknown" in lowered)):
        return "key", text
    if status == 402 or "credit" in lowered:
        return "credit", text
    if status != 200 or not isinstance(body, dict) or not body.get("success"):
        return "other", text or f"Fehler {status}"
    return None, ""


def stn_api_listings(full_name, url):
    key = _usable("stn")
    status, body, headers = _api_get(STN_BASE + "/GetItemDetails/v1", {"full_name": full_name, "apikey": key})
    _note_credit(headers)
    kind, text = _stn_problem(status, body)
    if kind == "key":
        _disable("stn", "STN-API hat den Schlüssel abgelehnt")
        raise ApiUnavailable("STN-API hat den Schlüssel abgelehnt")
    if kind == "credit":
        with _lock:
            _credit["available"] = 0
        raise ApiUnavailable("STN-API-Credits aufgebraucht")
    if kind:
        raise ApiUnavailable(f"STN-API: {text}")
    item = body.get("item") or {}
    pricing, stock = item.get("pricing") or {}, item.get("stock") or {}
    bid, ask = _order(_price(pricing.get("buy"), "metal"), _price(pricing.get("sell"), "metal"))
    try:
        level, limit = int(stock.get("level")), int(stock.get("limit"))
    except (TypeError, ValueError):
        raise ApiUnavailable("STN-API: Bestand fehlt in der Antwort") from None
    offers = OfferList()
    detail = "STN.Trading, gelesen über die offizielle API; Handel auf der STN-Itemseite, Steam-Anmeldung erforderlich."
    if bid and limit - level > 0:
        offers.append(Listing("buy", bid, "STN.Trading", "STN.Trading", url, stock=limit - level, details=detail))
    if ask and level > 0:
        offers.append(Listing("sell", ask, "STN.Trading", "STN.Trading", url, stock=level, details=detail))
    cost = credit()["cost"]
    offers.note = "über STN-API" + (f" ({cost} Credits)" if cost else "")
    return offers


# ---- Crate.tf -------------------------------------------------------------------------------
def crate_catalog():
    """The whole published Crate.tf catalog as {sku: item}. Cached for a minute, so any number of
    items costs a few requests instead of one page per item."""
    key = _usable("crate")
    with _lock:
        if _catalog["key"] == key and time.time() - _catalog["at"] < CATALOG_TTL and _catalog["items"]:
            return _catalog["items"]
    items = {}
    for page in range(1, CRATE_MAX_PAGES + 1):
        status, body, _ = _api_get(CRATE_BASE + "/v1/items", {"page": page, "limit": CRATE_PAGE}, {"X-API-Key": key})
        if status in (401, 403):
            _disable("crate", "Crate.tf-API hat den Schlüssel abgelehnt")
            raise ApiUnavailable("Crate.tf-API hat den Schlüssel abgelehnt")
        if status != 200 or not isinstance(body, dict) or not isinstance(body.get("items"), list):
            raise ApiUnavailable(f"Crate.tf-API: Fehler {status}")
        for row in body["items"]:
            if isinstance(row, dict) and row.get("sku"):
                items[row["sku"]] = row
        if not body.get("has_more"):
            break
    else:
        raise ApiUnavailable("Crate.tf-API: Katalog hat zu viele Seiten")
    with _lock:
        _catalog.update(key=key, at=time.time(), items=items)
    return items


def crate_api_listings(sku, url):
    """Listings of one SKU from the catalog. ``None`` means: the catalog does not carry this SKU."""
    row = crate_catalog().get(sku)
    if row is None:
        return None
    bid, ask = _order(_price(row.get("buy_price"), "refined"), _price(row.get("sell_price"), "refined"))
    updated = row.get("updated_at")
    offers = OfferList()
    detail = "Crate.tf, gelesen über die offizielle API; Handel auf der Crate.tf-Itemseite, Steam-Anmeldung erforderlich."
    can_buy, can_sell = row.get("user_can_buy_qty"), row.get("user_can_sell_qty")
    if bid and isinstance(can_sell, int) and can_sell > 0:
        offers.append(Listing("buy", bid, "Crate.tf", "Crate.tf", url, stock=can_sell, updated=updated, details=detail))
    if ask and isinstance(can_buy, int) and can_buy > 0:
        offers.append(Listing("sell", ask, "Crate.tf", "Crate.tf", url, stock=can_buy, updated=updated, details=detail))
    offers.note = "über Crate.tf-API"
    return offers


# ---- key checks for the settings ------------------------------------------------------------
def check_stn_key(key):
    """(ok, text). Reads the credit balance, which costs nothing according to the STN docs."""
    key = (key or "").strip()
    if not key:
        return False, "Kein Schlüssel eingetragen."
    try:
        status, body, headers = _api_get(STN_BASE + "/GetCredit/v1", {"apikey": key}, fresh=True)
    except ApiUnavailable as exc:
        return False, str(exc)
    kind, text = _stn_problem(status, body)
    if kind == "key":
        return False, "STN.Trading hat den Schlüssel abgelehnt."
    if kind is None:
        _note_credit(headers)
        with _lock:
            _credit["available"] = body.get("credit")
        return True, f"Schlüssel gültig. Guthaben: {body.get('credit')} Credits."
    return False, f"STN.Trading: {text}"


def check_crate_key(key):
    key = (key or "").strip()
    if not key:
        return False, "Kein Schlüssel eingetragen."
    try:
        status, body, _ = _api_get(CRATE_BASE + "/v1/keyrate", None, {"X-API-Key": key}, fresh=True)
    except ApiUnavailable as exc:
        return False, str(exc)
    if status in (401, 403):
        return False, "Crate.tf hat den Schlüssel abgelehnt."
    if status == 200 and isinstance(body, dict) and "buy_refined" in body:
        return True, f"Schlüssel gültig. Key-Kurs bei Crate.tf: Ankauf {body['buy_refined']} Ref, Verkauf {body['sell_refined']} Ref."
    return False, f"Crate.tf antwortete mit Fehler {status}."

