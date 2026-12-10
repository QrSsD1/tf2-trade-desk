"""Read-only adapters for public item pages and price tables."""
from dataclasses import dataclass
from functools import lru_cache
import re
import time
from urllib.parse import quote

from bs4 import BeautifulSoup
from market import Listing, MarketError, OfferList, backpack_item_url, get
import market_apis


@dataclass(frozen=True)
class SourceReport:
    source: str
    state: str
    message: str
    count: int
    url: str


class ManualSearch(MarketError):
    pass


class NotListed(MarketError):
    """The site answered normally but does not trade this variant (shown as "Nicht gelistet")."""


# Every paint can of the TF2 item schema (tool type "paint_can", checked 2026-12-08 against sku.pricedb.io).
PAINT_CANS = {5023, *range(5027, 5041), 5046, *range(5051, 5057), *range(5060, 5066), 5076, 5077}


def market_html(source,url,browser=None):
    html=browser.snapshot(source,url) if browser else None
    return html if html is not None else get(url).text


@lru_cache(maxsize=2)
def public_scrap_prices(minute):
    # One shared public price table per minute, instead of one request per item.
    return get("https://scrap.tf/items").text


def parse_pure(text):
    text = text.lower().replace(",", " ")
    keys = re.search(r"(\d+(?:\.\d+)?)\s*keys?\b", text)
    metal = re.search(r"(\d+(?:\.\d+)?)\s*(?:refined|ref)\b", text)
    if not keys and not metal:
        raise MarketError("Preisformat nicht erkannt")
    return {"keys": float(keys[1]) if keys else 0,
            "metal": float(metal[1]) if metal else 0}


def stn_name(name, sku):
    if sku.split(";")[1] != "5" or "Unusual" in name.split():
        return name
    words = name.split()
    index = 0
    while index < len(words) and words[index] in ("Strange", "Non-Craftable"):
        index += 1
    words.insert(index, "Unusual")
    return " ".join(words)


def stn_url(name, sku):
    return "https://stntrading.eu/item/tf2/" + quote(stn_name(name, sku), safe="")


def parse_stn(html, name, sku, url):
    soup = BeautifulSoup(html,"html.parser")
    if "Item not found" in soup.get_text(" ",strip=True)[:600]:
        raise NotListed("STN.Trading führt diese Variante nicht (Seite meldet „Item not found“)")
    expected = stn_name(name,sku).casefold()
    if not any(h.get_text(" ",strip=True).casefold()==expected for h in soup.select("h1")):
        return []
    offers = []
    for label,side,pattern in [("Sell it for:","buy",r"We can buy\s+(\d+)\s+more"),
                                ("Buy it for:","sell",r"(\d+)\s+in Stock")]:
        p = next((p for p in soup.select("p") if p.get_text(" ",strip=True)==label),None)
        if p is None:
            continue
        block = p.parent
        price = p.find_next_sibling("p")
        stock = re.search(pattern,block.get_text(" ",strip=True),re.I)
        if price is None or stock is None:
            raise MarketError("Preis oder Bestand auf der Itemseite nicht eindeutig")
        quantity = int(stock[1])
        if quantity > 0:
            offers.append(Listing(side,parse_pure(price.get_text(" ",strip=True)),"STN.Trading","STN.Trading",url,
                                  stock=quantity,details="Handel auf der STN-Itemseite; Steam-Anmeldung erforderlich."))
    return offers


def stn_listings(name,sku,browser=None,bulk=False):
    url = stn_url(name,sku)
    skipped = ""
    if market_apis.stn_enabled(bulk):
        try:
            return market_apis.stn_api_listings(stn_name(name,sku),url)
        except market_apis.ApiUnavailable as exc:
            skipped = f"API nicht genutzt: {exc}; Seite gelesen"
    offers = OfferList(parse_stn(market_html("STN.Trading",url,browser),name,sku,url))
    offers.note = skipped
    return offers


def scrap_url(sku):
    quality = sku.split(";")[1]
    return "https://scrap.tf/" + ({"5":"unusuals","11":"stranges"}.get(quality,"items"))


def parse_scrap(html,name,sku):
    soup = BeautifulSoup(html,"html.parser")
    for row in soup.select("tr[data-defindex][data-quality]"):
        cells = row.find_all("td",recursive=False)
        if len(cells)<5 or cells[1].get_text(" ",strip=True).casefold()!=name.casefold():
            continue
        parts=sku.split(";")
        if row.get("data-defindex")!=parts[0] or row.get("data-quality")!=parts[1]:
            continue
        if int(parts[0]) in PAINT_CANS:
            # Reported case: the table promised a paint can, the bot's stock was a hat painted with it.
            raise ManualSearch("Farbdose: Der Bestand der Preisliste ist nicht verlässlich (bemalte Items können "
                               "statt der Dose angeboten werden); direkt auf scrap.tf prüfen")
        capacity=next((x.get("title","") for x in cells[-1].select("[title]")
                       if re.fullmatch(r"\d+/\d+",x.get("title",""))),None)
        if capacity is None:
            raise ManualSearch("Preis sichtbar, aber Bestand nicht eindeutig; auf scrap.tf prüfen")
        have,limit=map(int,capacity.split("/"))
        offers=[]
        for side,cell,qty in [("sell",cells[2],have),("buy",cells[3],max(0,limit-have))]:
            if qty>0:
                offers.append(Listing(side,parse_pure(cell.get_text(" ",strip=True)),"Scrap.TF","scrap.tf",
                                      "https://scrap.tf/items#pricelist",stock=qty,
                                      details="Öffentliche Itempreisliste; Handel nach Steam-Anmeldung auf scrap.tf."))
        return offers
    raise ManualSearch("Diese Variante ist nicht in der öffentlichen Itempreisliste; manuelle Suche nach Anmeldung")


def scrap_listings(name,sku,browser=None):
    # The public misc-item price table does not list unusuals/stranges.
    if sku.split(";")[1] in ("5","11"):
        if browser:
            html=browser.snapshot("scrap.tf",scrap_url(sku))
            if html is not None:
                # Only a genuinely visible supported price table may enter ranking.
                try:return parse_scrap(html,name,sku)
                except ManualSearch:
                    raise ManualSearch("Browser-Sitzung verfügbar; diese Kategorie bitte direkt auf scrap.tf auswählen")
        raise ManualSearch("Für diese Kategorie ist eine Steam-Anmeldung zur Angebotssuche erforderlich")
    html=browser.snapshot("scrap.tf","https://scrap.tf/items") if browser else None
    return parse_scrap(html if html is not None else public_scrap_prices(int(time.time()//60)),name,sku)


def crate_url(sku):
    return "https://crate.tf/item/" + quote(sku.replace(";","-"),safe="-")


def parse_crate(html,name,sku,url):
    soup=BeautifulSoup(html,"html.parser")
    if not any(h.get_text(" ",strip=True).casefold()==name.casefold() for h in soup.select("h1")):
        return []
    text=soup.get_text(" ",strip=True)
    match=re.search(r"Sell it for\s+(.+?)\s+We can buy\s+(\d+)\s+more\s+Sell\s+Buy it for\s+(.+?)\s+Stock:\s*(\d+)",text,re.I)
    if not match:
        raise MarketError("Preis oder Bestand auf der Crate.tf-Itemseite nicht eindeutig")
    offers=[]
    for side,price,qty in [("buy",match[1],int(match[2])),("sell",match[3],int(match[4]))]:
        if qty>0:
            offers.append(Listing(side,parse_pure(price),"Crate.tf","Crate.tf",url,stock=qty,
                                  details="Handel auf der Crate.tf-Itemseite; Steam-Anmeldung erforderlich."))
    return offers


def crate_listings(name,sku,browser=None,bulk=False):
    url=crate_url(sku)
    skipped = ""
    if market_apis.has_key("crate"):
        try:
            offers = market_apis.crate_api_listings(sku,url)
            if offers is None:
                raise NotListed("Crate.tf führt diese Variante nicht (nicht im Katalog der Crate.tf-API)")
            return offers
        except market_apis.ApiUnavailable as exc:
            skipped = f"API nicht genutzt: {exc}; Seite gelesen"
    result = crate_page_listings(name,sku,browser,url)
    result = OfferList(result)
    result.note = skipped
    return result


def crate_page_listings(name,sku,browser,url):
    try:
        html=market_html("Crate.tf",url,browser)
    except MarketError as exc:
        if getattr(exc,"status",None)==404:
            raise NotListed("Crate.tf führt diese Variante nicht (Seite nicht vorhanden); "
                            "die Seite handelt vor allem Crates, Cases und Keys") from None
        raise
    return parse_crate(html,name,sku,url)


def extra_market_links(name,sku):
    return [
        ("scrap.tf",scrap_url(sku)),
        ("STN.Trading",stn_url(name,sku)),
        ("Crate.tf",crate_url(sku)),
        ("backpack.tf",backpack_item_url(name,sku)),
        ("Quicksell.store","https://quicksell.store/"),
        ("Marketplace.tf","https://marketplace.tf/items/tf2/"+quote(sku,safe=";")),
        ("Mannco.store","https://mannco.store/"),
    ]
