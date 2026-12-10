"""Read TF2 inventories and resolve exact variants. Never submit trades."""
from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
import json
import re

import throttle
from urllib.parse import urlparse,parse_qs
import xml.etree.ElementTree as ET

from bs4 import BeautifulSoup
from localization import effects,killstreak_tier,normalize
from market import MarketError,get,resolve_name

STEAM_BASE=76561197960265728
QUALITY={"normal":0,"genuine":1,"rarity1":1,"vintage":3,"rarity4":5,"unusual":5,"unique":6,
         "strange":11,"haunted":13,"collectors":14,"paintkitweapon":15}


@dataclass(frozen=True)
class InventoryItem:
    name: str
    sku: str | None
    asset_ids: tuple[str,...]
    quantity: int
    notes: tuple[str,...]=()
    reason: str=""
    tradable: bool=True
    # what Steam shows for the item: image hash, name colour, type line and description lines (text, colour)
    icon: str=""
    color: str=""
    kind: str=""
    lines: tuple=()


@dataclass(frozen=True)
class Inventory:
    steamid: str
    items: tuple[InventoryItem,...]
    nontradable: int
    total: int


def local_steamid():
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,r"Software\Valve\Steam\ActiveProcess") as key:
            account=int(winreg.QueryValueEx(key,"ActiveUser")[0])
        return str(STEAM_BASE+account) if account>0 else ""
    except (ImportError,OSError,ValueError):
        return ""


def resolve_steamid(value):
    value=value.strip()
    if re.fullmatch(r"7656119\d{10}",value):return value
    parsed=urlparse(value if "://" in value else "https://"+value)
    if parsed.scheme!="https" or parsed.hostname not in ("steamcommunity.com","www.steamcommunity.com"):
        raise MarketError("Bitte eine SteamID64 oder einen Link zu deinem Steam-Profil eingeben.")
    parts=parsed.path.strip("/").split("/")
    if len(parts)>=2 and parts[0]=="profiles" and re.fullmatch(r"7656119\d{10}",parts[1]):return parts[1]
    if len(parts)>=2 and parts[0]=="id" and re.fullmatch(r"[A-Za-z0-9_-]{1,100}",parts[1]):
        try:
            root=ET.fromstring(get("https://steamcommunity.com/id/"+parts[1]+"/",params={"xml":1}).text)
            steamid=root.findtext("steamID64") or ""
        except ET.ParseError:
            steamid=""
        if re.fullmatch(r"7656119\d{10}",steamid):return steamid
    raise MarketError("Steam-Profil nicht auflösbar. Bitte die 17-stellige SteamID64 verwenden.")


IMPORT_HINT=" Alternative: Inventar aus deinem eigenen Browser einfügen (Bereich „Steam blockiert?“ unten); das hilft nur, solange die Seite dort Daten statt „null“ zeigt."
IMPORT_LIMIT=60*1024*1024


def merge_page(data,assets,descriptions,seen):
    for asset in data.get("assets",[]):
        key=str(asset.get("assetid",""))
        if not key or key in seen:continue
        seen.add(key)
        assets.append(asset)
    for desc in data.get("descriptions",[]):
        descriptions[(str(desc.get("classid")),str(desc.get("instanceid","0")))]=desc


def inventory_url(steamid):
    """Address that shows the raw inventory in the user's own, signed-in browser."""
    return f"https://steamcommunity.com/inventory/{steamid}/440/2?l=english&count=5000"


def import_inventory(text):
    """Read inventory JSON copied from the user's own browser. No request to Steam is made.

    Several pages may be pasted one after another; incomplete inventories are rejected.
    """
    if len(text)>IMPORT_LIMIT:raise MarketError("Der eingefügte Text ist zu groß für ein TF2-Inventar.")
    text=text.strip().lstrip("﻿")
    if not text:raise MarketError("Es wurde nichts eingefügt.")
    decoder=json.JSONDecoder()
    assets,descriptions,seen=[],{},set()
    total=0
    cursors=[]
    position=0
    pages=0
    while position<len(text):
        try:data,position=decoder.raw_decode(text,position)
        except ValueError:
            raise MarketError("Der Text ist kein gültiges Inventar-JSON. Auf der Steam-Seite alles markieren (Strg + A), kopieren (Strg + C) und hier einfügen.") from None
        while position<len(text) and text[position].isspace():position+=1
        if not isinstance(data,dict) or data.get("success") not in (1,True) or not isinstance(data.get("assets"),list):
            raise MarketError("Das ist kein TF2-Inventar von Steam (success oder assets fehlen). Bei einer Fehlermeldung ist das Inventar privat oder du bist dort nicht angemeldet.")
        pages+=1
        merge_page(data,assets,descriptions,seen)
        try:total=max(total,int(data.get("total_inventory_count",0)))
        except (TypeError,ValueError):pass
        if data.get("more_items") and data.get("last_assetid"):cursors.append(str(data["last_assetid"]))
    if total>len(assets):
        hint=f" Öffne zusätzlich die Adresse mit &start_assetid={cursors[-1]} am Ende und füge den Text darunter ein." if cursors else ""
        raise MarketError(f"Das Inventar ist unvollständig ({len(assets)} von {total} Einträgen).{hint}")
    return assets,descriptions


API_URL="https://api.steampowered.com/IEconService/GetInventoryItemsWithDescriptions/v1/"
LIMIT_TEXT=("Steam hat die Anfrage mit „null“ beantwortet. Das ist ein Anfrage-Limit (429) für deine IP-Adresse; "
            "es gilt auch in deinem normalen Browser. Bitte einige Minuten warten und in der Zwischenzeit nichts mehr bei Steam anfragen, "
            "oder den Steam-Web-API-Schlüssel unter Einstellungen eintragen (eigenes Limit).")


def load_inventory_api(steamid,api_key,progress=None):
    """Official route with the user's own Steam Web API key; separate limit from the community page."""
    if not re.fullmatch(r"[0-9A-Fa-f]{32}",api_key.strip()):
        raise MarketError("Der Steam-Web-API-Schlüssel hat nicht das erwartete Format (32 Zeichen, Zahlen und Buchstaben A–F).")
    assets,descriptions,seen=[],{},set()
    cursor=None
    for page in range(100):
        params={"key":api_key.strip(),"steamid":steamid,"appid":440,"contextid":2,
                "get_descriptions":"true","language":"english","count":1000}
        if cursor:params["start_assetid"]=cursor
        try:payload=get(API_URL,params=params).json()
        except (MarketError,ValueError) as exc:
            status=getattr(exc,"status",None)
            reason={401:"Schlüssel ungültig",403:"Schlüssel ungültig oder Inventar privat",429:"Steam begrenzt gerade die Anfragen (429)"}.get(status,"nicht erreichbar")
            raise MarketError(f"Steam-Web-API: {reason}.") from exc
        data=payload.get("response") if isinstance(payload,dict) and "response" in payload else payload
        if not isinstance(data,dict) or not isinstance(data.get("assets"),list):
            raise MarketError("Steam-Web-API lieferte kein Inventar. Das Inventar muss öffentlich sein oder dir gehören.")
        merge_page(data,assets,descriptions,seen)
        if progress:progress(len(assets))
        if not data.get("more_items"):
            if int(data.get("total_inventory_count",len(assets)))>len(assets):
                raise MarketError("Steam hat nicht alle Inventar-Einträge geliefert. Bitte neu laden.")
            return assets,descriptions
        next_cursor=str(data.get("last_assetid") or "")
        if not next_cursor or next_cursor==cursor:
            raise MarketError("Steam hat eine unvollständige Inventarseite geliefert. Bitte neu laden.")
        cursor=next_cursor
    raise MarketError("Zu viele Inventarseiten. Es wird kein unvollständiges Inventar als vollständig angezeigt.")


def load_inventory_pages(steamid,browser=None,progress=None,api_key=""):
    if not re.fullmatch(r"7656119\d{10}",steamid):raise MarketError("Ungültige SteamID64")
    if api_key and api_key.strip():
        try:return load_inventory_api(steamid,api_key,progress)
        except MarketError as api_error:
            try:return load_inventory_pages(steamid,browser,progress)
            except MarketError as exc:
                raise MarketError(f"{api_error} {exc}") from exc
    assets=[]
    descriptions={}
    seen=set()
    cursor=None
    for page in range(100):
        params={"l":"english","count":5000}
        if cursor:params["start_assetid"]=cursor
        url=f"https://steamcommunity.com/inventory/{steamid}/440/2"
        data=browser.inventory_json(steamid,params) if browser and hasattr(browser,"inventory_json") else None
        if data is None:
            try:
                data=get(url,params=params).json()
                if data is None:
                    throttle.report("steamcommunity.com",429)
                    raise MarketError(LIMIT_TEXT)
            except (MarketError,ValueError) as exc:
                if str(exc)==LIMIT_TEXT:raise
                message="Steam-Inventar nicht erreichbar. Es muss öffentlich oder in deinem Handelsbrowser zugänglich sein."
                if getattr(exc,'status',None)==429:message+=" Steam begrenzt gerade die Anfragen (429)."
                message+=IMPORT_HINT
                raise MarketError(message) from exc
        if not isinstance(data,dict) or data.get("success") not in (1,True):
            raise MarketError("Steam gibt das Inventar nicht frei. Profil und Inventar prüfen oder im Handelsbrowser bei Steam anmelden."+IMPORT_HINT)
        merge_page(data,assets,descriptions,seen)
        if progress:progress(len(assets))
        if not data.get("more_items"):
            if int(data.get('total_inventory_count',len(assets)))>len(assets):
                raise MarketError("Steam hat nicht alle Inventar-Einträge geliefert. Bitte neu laden.")
            return assets,descriptions
        next_cursor=str(data.get("last_assetid") or "")
        if not next_cursor or next_cursor==cursor:
            raise MarketError("Steam hat eine unvollständige Inventarseite geliefert. Bitte neu laden.")
        cursor=next_cursor
    raise MarketError("Zu viele Inventarseiten. Es wird kein unvollständiges Inventar als vollständig angezeigt.")


_HEX=re.compile(r"[0-9A-Fa-f]{6}")
_ICON=re.compile(r"[A-Za-z0-9_\-]{10,400}")


def visuals(desc):
    """Image hash, name colour, type and description lines of a Steam description, cleaned for display.

    The hash and the colours only pass when they have the expected characters, so nothing else can
    end up in an image address or a style. The lines are plain text.
    """
    if not isinstance(desc,dict):return "","","",()
    icon=str(desc.get("icon_url") or "")
    icon=icon if _ICON.fullmatch(icon) else ""
    color=str(desc.get("name_color") or "")
    color=color.upper() if _HEX.fullmatch(color) else ""
    lines=[]
    for row in desc.get("descriptions",[]) or []:
        if not isinstance(row,dict):continue
        text=BeautifulSoup(str(row.get("value","")),"html.parser").get_text(" ",strip=True)
        if not text:continue
        tint=str(row.get("color") or "")
        lines.append((text[:200],tint.upper() if _HEX.fullmatch(tint) else ""))
        if len(lines)>=30:break
    return icon,color,str(desc.get("type") or "")[:120],tuple(lines)


def text_lines(desc):
    return [BeautifulSoup(str(row.get("value","")),"html.parser").get_text(" ",strip=True)
            for row in desc.get("descriptions",[]) if row.get("value")]


def variant_query(desc):
    name=(desc.get("market_hash_name") or desc.get("market_name") or desc.get("name") or "").strip().lstrip("★ ")
    if not name:raise MarketError("Itemname fehlt")
    lines=text_lines(desc)
    app=desc.get("app_data") or {}
    try:quality=int(app["quality"]) if "quality" in app else None
    except (ValueError,TypeError):quality=None
    if quality is None:
        for tag in desc.get("tags",[]):
            if tag.get("category")=="Quality":quality=QUALITY.get(str(tag.get("internal_name","")).casefold())
    if quality is None and re.match(r"^(?:Non-Craftable |Strange )*Unusual\s",name):quality=5
    noncraft=name.startswith("Non-Craftable ") or any(re.search(r"not (?:usable|useable) in crafting|cannot be used in crafting",x,re.I) for x in lines)
    if noncraft and not name.startswith("Non-Craftable "):name="Non-Craftable "+name
    effect_id=None
    effect_name=None
    effect_lines=[m[1] for m in (re.search(r"(?:Unusual Effect|Ungewöhnlicher Effekt)\s*:\s*(.+)",line,re.I) for line in lines) if m]
    if len({normalize(x) for x in effect_lines})>1:
        # Cases and crates list every effect their contents can have ("★ Unusual Effect: Green Confetti", ...).
        # An item has at most one effect of its own, so a list of different effects describes the contents.
        effect_lines=[]
    for raw_effect in effect_lines:
        target=normalize(raw_effect)
        found=next((e for e in effects() if target in (normalize(e['name']),normalize(e['de']))),None)
        if not found:raise MarketError("Unusual-Effekt nicht eindeutig erkannt: "+raw_effect)
        if quality not in (None,5):raise MarketError("Unusual-Effekt und Steam-Qualität widersprechen sich")
        effect_id,effect_name=found['id'],found['name']
        quality=5
    if quality==5:
        if effect_id is None:raise MarketError("Unusual ohne eindeutig lesbaren Effekt")
        name=re.sub(r"\bUnusual\s+","",name,count=1)
        if effect_name.casefold() not in name.casefold():
            words=name.split()
            index=0
            while index<len(words) and words[index] in ("Strange","Non-Craftable"):index+=1
            words[index:index]=effect_name.split()
            name=" ".join(words)
    definition=app.get("def_index")
    if definition is None:
        for action in desc.get("actions",[]):
            link=action.get("link","")
            if "wiki.teamfortress.com" in link:
                definition=parse_qs(urlparse(link).query).get("id",[None])[0]
                if definition:break
    notes=[]
    for line in lines:
        if re.search(r"Paint Color:|Halloween:|Spell:|Sheen:|Killstreaker:|Strange Part:",line,re.I):notes.append(line)
    counters=[line for line in lines if re.fullmatch(r"\([^:]+:\s*[\d,]+\)",line)]
    if len(counters)>1:notes.extend(counters)
    # These attributes may carry a premium not represented by the basic SKU.
    return (name,quality,effect_id,noncraft,str(definition) if definition is not None else None,tuple(notes),
            killstreak_tier(name))


def premium_notes(notes):
    """Attributes that can change the price a lot. Sheen and Killstreaker of a killstreak weapon do not:
    the tier is part of the variant (kt-1/2/3), the sheen and killstreaker only decorate it."""
    # Kit fabricators show their output's sheen in brackets: "(Sheen: Team Shine)".
    return tuple(n for n in notes if not re.match(r"\s*\(?\s*(?:Sheen|Killstreaker)\s*:",n,re.I))


def compatible(sku,quality,effect,noncraft,definition,tier=None):
    parts=sku.split(";")
    return (len(parts)>=2 and (quality is None or parts[1]==str(quality))
            and (tier is None or f"kt-{tier}" in parts)
            and (effect is None or f"u{effect}" in parts)
            and ("uncraftable" in parts)==noncraft
            and (definition is None or parts[0]==definition))


@lru_cache(maxsize=2048)
def resolve_variant(name):
    return resolve_name(name)


def parse_inventory(steamid,assets,descriptions,records=(),progress=None):
    names=defaultdict(list)
    for row in records:
        if row.get("name") and row.get("sku"):names[row['name'].casefold()].append(row)
    groups={}
    nontradable=0
    total=0
    resolved={}
    for index,asset in enumerate(assets,1):
        quantity=int(asset.get("amount",1))
        total+=quantity
        desc=descriptions.get((str(asset.get("classid")),str(asset.get("instanceid","0"))))
        blocked=False
        if desc is None:
            name="Unbekanntes Item"
            sku=None
            notes=()
            reason="Steam-Beschreibung fehlt; Handelsstatus nicht bestätigt"
        elif desc.get("tradable") not in (1,True) or asset.get("tradable",1) not in (1,True):
            # Not tradable: counted, and listed with its name so the whole inventory can be seen.
            nontradable+=quantity
            blocked=True
            name=desc.get('market_hash_name') or desc.get('name') or 'Unbekanntes Item'
            sku=None
            notes=()
            reason="Nicht handelbar"
        else:
            key=(str(desc.get('classid')),str(desc.get('instanceid','0')))
            if key not in resolved:
                name=desc.get('market_hash_name') or desc.get('name') or 'Unbekanntes Item'
                notes=()
                try:
                    query,quality,effect,noncraft,definition,notes,tier=variant_query(desc)
                    matching=[r for r in names.get(query.casefold(),[]) if compatible(r['sku'],quality,effect,noncraft,definition,tier)]
                    variants={r['sku']:r for r in matching}
                    row=next(iter(variants.values())) if len(variants)==1 else resolve_variant(query)
                    if not compatible(row['sku'],quality,effect,noncraft,definition,tier):
                        raise MarketError("Qualität, Effekt oder Craftability widersprechen der Steam-Beschreibung")
                    name,sku=row['name'],row['sku']
                    reason="Zusatzmerkmale: Preis und Annahme manuell prüfen" if premium_notes(notes) else ""
                except (MarketError,ValueError,KeyError) as exc:
                    sku=None
                    reason=str(exc)
                resolved[key]=(name,sku,notes,reason)
            name,sku,notes,reason=resolved[key]
        group=(sku or name,notes,reason)
        if group not in groups:groups[group]={'name':name,'sku':sku,'notes':notes,'reason':reason,'ids':[],'quantity':0,'tradable':desc is not None and not blocked,
                                   'visual':visuals(desc)}
        groups[group]['ids'].append(str(asset.get('assetid')))
        groups[group]['quantity']+=quantity
        if progress:progress(index,len(assets))
    items=tuple(InventoryItem(g['name'],g['sku'],tuple(g['ids']),g['quantity'],g['notes'],g['reason'],g['tradable'],*g['visual'])
                for g in groups.values())
    return Inventory(steamid,items,nontradable,total)
