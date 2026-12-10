import base64
from decimal import Decimal, ROUND_HALF_UP
from desk_ui import PICKS, hero, masthead, style
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import time
from urllib.parse import urlencode

from PIL import Image, ImageOps, UnidentifiedImageError
import streamlit as st
import streamlit.components.v1 as components

from market import (MarketError, collect_listings, metal_to_scrap, price_text,
                    reference_price, search_items, search_variants, stamp, total_scrap, trade_link, multiply_price, valid_trade_link,
                    recognized_item)
from recognition import build_index, recognize
from localization import infer_traits, infer_killstreak, effects, canonical_effect, TIER_NAMES
from marketplaces import extra_market_links
from trading_browser import TradingBrowser, SITES
import notify
import market_apis
import open_tab
import secrets_store
import throttle
from profit_scanner import fresh_enough
from profit_view import render_quick_scan
from full_scan_view import render_full_scan
from inventory_view import render_inventory
from inventory_list import render_compare_nav
from bulk_view import render_bulk

paste_image = components.declare_component("tf2_paste", path=str(Path(__file__).parent / "paste_component"))


@st.cache_data(ttl=45, show_spinner=False)
def load_market(name, sku, token, browser_revision=0, _browser=None):
    with ThreadPoolExecutor(max_workers=3) as pool:
        quote_job = pool.submit(reference_price, sku)
        key_job = pool.submit(reference_price, "5021;6")
        offers_job = pool.submit(collect_listings, name, sku, token, _browser)
        errors = []
        try:
            quote = quote_job.result()
        except MarketError as exc:
            quote = None
            errors.append(str(exc))
        try:
            key = key_job.result()
        except MarketError as exc:
            key = None
            errors.append(str(exc))
        offers, source_errors, reports = offers_job.result()
    return quote, key, offers, errors + source_errors, reports, time.time()


@st.cache_data(ttl=300, show_spinner=False)
def cached_trade_link(steamid):
    return trade_link(steamid)


@st.cache_resource
def trading_browser():
    return TradingBrowser()


def open_market(site,url=None,login=False):
    if open_tab.opening_mode()=="tab":
        open_tab.open_in_tab(site,url or SITES[site][1 if login else 0])
        return
    try:
        with st.spinner("Handelsbrowser wird geöffnet …"):
            trading_browser().open(site,url,login=login)
        st.success("Im Handelsbrowser geöffnet. Anmeldung gegebenenfalls dort abschließen.")
    except Exception:
        st.error("Der Handelsbrowser konnte nicht geöffnet werden. Schließe ihn gegebenenfalls und versuche es erneut.")
        st.link_button("Seite im normalen Browser öffnen",url or SITES[site][1 if login else 0])


def open_offer(offer):
    url=offer.trade_url if valid_trade_link(offer.trade_url,offer.steamid) else ""
    if not url and offer.steamid and offer.source=="everyday.tf":  # only everyday.tf shows a seller's trade link
        try:
            with st.spinner("Direkter Handelslink wird geladen …"):
                url=cached_trade_link(offer.steamid)
        except MarketError:
            pass
    open_market(offer.source,url or offer.listing_url)
    if offer.source=="backpack.tf" and not url:
        st.info(f"backpack.tf zeigt dort alle Angebote dieses Items. Suche das Gebot von {offer.seller} und sende ihm von dort ein Handelsangebot; "
                "Preis und Menge prüfst du auf der Seite selbst.")


KEY_NAMES = secrets_store.NAMES


def forget_key(key):
    secrets_store.save(key, "")
    st.session_state[f"{key}_input"] = ""
    st.session_state.pop(f"{key}_session", None)


def forget_keys():
    secrets_store.forget_all()
    for key in KEY_NAMES:
        st.session_state[f"{key}_input"] = ""
        st.session_state.pop(f"{key}_session", None)


def remembered_key(label, key, env_name, help_text):
    """Password field for a key that is remembered on this PC (see secrets_store).

    The stored key is never put into the field. A field inside the settings popover can come back
    empty from the browser (it mounts after a rerun without its value), and an empty field must
    never delete a stored key. So: empty field = use the stored key, a typed value replaces it,
    only the buttons remove it. The effective key is left in ``st.session_state[key]`` for the
    other pages; the environment variable is the fallback when nothing is stored.
    """
    stored = secrets_store.load().get(key, "")
    typed = st.text_input(label, type="password", key=f"{key}_input", help=help_text,
                          placeholder="Gemerkt · zum Ersetzen neuen Schlüssel eingeben" if stored else None).strip()
    if typed and typed != stored:
        if secrets_store.save(key, typed):
            stored = typed
            st.caption("Gespeichert: wird beim nächsten Start automatisch eingesetzt.")
        else:
            st.session_state[f"{key}_session"] = typed
            st.caption("Konnte nicht dauerhaft gespeichert werden; gilt nur bis zum Schließen der App.")
    elif stored:
        st.caption("Gemerkt auf diesem PC. Das Feld bleibt aus Sicherheitsgründen leer.")
    if stored:
        st.button("Diesen Schlüssel entfernen", key=f"{key}_forget", on_click=forget_key, args=(key,), type="tertiary")
    value = typed or stored or st.session_state.get(f"{key}_session", "") or os.getenv(env_name, "")
    st.session_state[key] = value
    return value


def settings():
    token = remembered_key("backpack.tf-Token (optional)", "backpack_token", "BACKPACK_TF_TOKEN",
                           "Ergänzt den Vergleich um Angebote von backpack.tf.")
    st.link_button("Token bei backpack.tf verwalten", "https://backpack.tf/developer")
    bptf_plan = st.selectbox("backpack.tf-Tempo", list(market_apis.BPTF_PLANS), format_func=market_apis.BPTF_PLANS.get, key="bptf_plan",
                             help="backpack.tf begrenzt die Abfragen seiner Angebots-Schnittstelle streng (laut Berichten etwa 6 pro Minute, mit Premium etwa 60). "
                                  "Standard fragt höchstens alle 10 Sekunden und bleibt so unter dem Limit. Hast du backpack.tf Premium, wähle Premium.")
    bptf_scan = st.selectbox("backpack.tf in Scans", list(market_apis.BPTF_SCAN), format_func=market_apis.BPTF_SCAN.get, key="bptf_scan",
                             help="Ein Scan fragt viele Items, backpack.tf erlaubt aber nur wenige Abfragen. „Nur wenn ein anderer Markt etwas hat“ spart sie "
                                  "für Items, bei denen ein Paar möglich ist. „Immer“ findet auch Paare nur auf backpack.tf, dauert aber ca. 10 Sekunden pro Item.")
    st.divider()
    st.markdown("**Offizielle Markt-Schnittstellen (API)**")
    st.caption("Mit einem Schlüssel liest die App STN.Trading und Crate.tf direkt über deren API statt über die Webseite: "
               "zuverlässiger und ohne Bot-Schutz. Ohne Schlüssel funktioniert alles wie bisher.")
    stn_key = remembered_key("STN.Trading-API-Schlüssel (optional)", "stn_api_key", "STN_API_KEY",
                             "Schlüssel von stntrading.eu/dev/apikey. Die STN-API kostet Credits (Guthaben siehe „API-Schlüssel testen“).")
    st.link_button("STN-Schlüssel erstellen", "https://stntrading.eu/dev/apikey")
    stn_mode = st.selectbox("STN-API verwenden", list(market_apis.MODES), format_func=market_apis.MODES.get, key="stn_api_mode",
                            help="Jede STN-Abfrage kostet Credits. Ein Scan fragt viele Items; deshalb nutzt er die API nur auf Wunsch. "
                                 "Unter 20 Credits Guthaben bleibt die API automatisch aus.")
    crate_key = remembered_key("Crate.tf-API-Schlüssel (optional)", "crate_api_key", "CRATE_API_KEY",
                               "Schlüssel für die Crate.tf-API (X-API-Key). Mit ihm wird der ganze Crate.tf-Katalog mit wenigen Abfragen gelesen.")
    st.link_button("Crate.tf-API-Dokumentation", "https://api.crate.tf/docs")
    market_apis.configure(stn_key, crate_key, stn_mode, bptf_plan, bptf_scan)
    if st.button("API-Schlüssel testen", key="test_api_keys"):
        for label, check, value in (("STN.Trading", market_apis.check_stn_key, stn_key),
                                    ("Crate.tf", market_apis.check_crate_key, crate_key)):
            if value.strip():
                ok, text = check(value)
                (st.success if ok else st.warning)(f"{label}: {text}")
        if not (stn_key.strip() or crate_key.strip()):
            st.info("Trage zuerst einen Schlüssel ein.")
    st.divider()
    st.markdown("**Benachrichtigung**")
    notify.settings_controls()
    st.divider()
    st.markdown("**Angebote öffnen**")
    st.selectbox("Angebote öffnen in", list(open_tab.MODES), format_func=open_tab.MODES.get, key="open_mode",
                 help="„Neuer Tab“ öffnet das Angebot als Tab in dem Browser, in dem du die App gerade benutzt (dort bist du wahrscheinlich schon bei Steam und den Märkten angemeldet). "
                      "Das Handelsbrowser-Fenster ist ein eigener Chrome oder Edge; die App braucht ihn nur, um angemeldete Seiten wie STN.Trading und scrap.tf selbst zu lesen.")
    st.divider()
    st.markdown("**Steam-Inventar**")
    remembered_key("Steam-Web-API-Schlüssel (optional)", "steam_api_key", "STEAM_WEB_API_KEY",
                   "Liest dein Inventar über die offizielle Steam-API mit eigenem Limit, wenn die Steam-Webseite deine IP-Adresse begrenzt (Antwort „null“).")
    st.link_button("Schlüssel bei Steam erstellen", "https://steamcommunity.com/dev/apikey")
    st.divider()
    st.markdown("**Bilderkennung**")
    st.caption("Die Erkennung läuft lokal. Der Bildkatalog hilft bei Screenshots ohne lesbaren Itemnamen.")
    if st.button("Vollständigen Bildkatalog laden"):
        bar = st.progress(0, text="Bildkatalog wird geprüft …")
        try:
            count, failed = build_index(lambda done, total: bar.progress(done/max(total, 1), text=f"{done} von {total} Bildern"))
            bar.empty()
            st.success(f"{count} Itembilder bereit.")
            if failed:
                st.warning(f"{failed} Bilder konnten nicht geladen werden.")
        except MarketError as exc:
            bar.empty()
            st.error(str(exc))
    st.divider()
    st.caption("Schlüssel liegen verschlüsselt (Windows-Konto) in %LOCALAPPDATA%/TF2TradeDesk, nicht im App-Ordner, und gehen nie in ein ZIP. "
               "Markt-Anmeldungen bleiben im lokalen Handelsbrowser gespeichert.")
    st.button("Gespeicherte Schlüssel löschen", on_click=forget_keys)
    if st.button("Handelsbrowser schließen"):
        trading_browser().close()
        st.success("Handelsbrowser geschlossen.")
    return token


def set_compare_quantity(count):
    st.session_state.compare_qty = max(1, min(int(count), 1000))


def reset_result():
    for key in ("results", "selected_identity", "variant", "image_bytes", "traits",
                "image_digest", "candidates", "ocr", "search_notice", "recognized_name", "image_error"):
        st.session_state.pop(key, None)
    st.session_state.pop("compare_qty", None)
    st.session_state.pop("compare_owned", None)
    st.session_state["input_revision"] = st.session_state.get("input_revision", 0) + 1


def quick_pick(name, sku):
    reset_result()
    st.session_state.results = [{"name": name, "sku": sku}]


KILLSTREAK_QUALITY = {1: "Genuine", 3: "Vintage", 11: "Strange", 13: "Haunted", 14: "Collector's"}
TIER_ANY = "Beliebig"
TIER_CHOICES = {TIER_ANY: None, **{name: tier for tier, name in TIER_NAMES.items()}}


def manual_search():
    query = st.session_state.get("search_query", "").strip()
    reset_result()
    if not query:
        st.session_state.search_notice = "Gib einen TF2-Itemnamen ein."
        return
    try:
        st.session_state.results = search_variants(query, TIER_CHOICES[st.session_state.get("search_tier", TIER_ANY)])
        if not st.session_state.results:
            st.session_state.search_notice = "Keine passende Variante gefunden. Versuche den englischen Itemnamen."
    except (MarketError, ValueError) as exc:
        st.session_state.search_notice = f"Suche derzeit nicht verfügbar. {exc}"


def read_image(encoded):
    try:
        data = base64.b64decode(encoded.split(",", 1)[1], validate=True)
        digest = sha256(data).hexdigest()
        if st.session_state.get("image_digest") == digest:
            return
        st.session_state.update(image_digest=digest, image_bytes=None, results=[],
                                selected_identity=None, candidates=[], image_error=None, search_notice=None)
        st.session_state.pop("variant", None)
        if len(data) > 15*1024*1024:
            raise ValueError("Bitte ein Bild mit maximal 15 MB wählen.")
        with Image.open(BytesIO(data)) as original:
            if original.width * original.height > 25_000_000:
                raise ValueError("Bitte einen kleineren Bildausschnitt verwenden.")
            image = ImageOps.exif_transpose(original).convert("RGB")
        with st.spinner("Screenshot wird lokal ausgewertet …"):
            candidates, lines, _ = recognize(image)
        st.session_state.update(image_bytes=data, candidates=candidates, ocr=lines, traits={**infer_traits(lines), "killstreak": infer_killstreak(lines)})
    except (MarketError, UnidentifiedImageError, ValueError, OSError, IndexError, Image.DecompressionBombError) as exc:
        st.session_state.image_error = f"Bild konnte nicht ausgewertet werden. {exc}"


def confirm_image():
    state = st.session_state
    with st.container(border=True):
        preview, controls = st.columns([1, 3])
        with preview:
            st.image(state.image_bytes, width=145)
            st.button("Bild entfernen", on_click=reset_result)
        with controls:
            if not state.candidates:
                st.warning("Kein Item erkannt. Nutze ein Bild mit sichtbarem Namen oder die Namensuche.")
                return
            selected = st.selectbox("Erkanntes Item", state.candidates, key="recognized_name")
            traits = state.get("traits", {})
            effect = canonical_effect(traits["effect"]) if traits.get("effect") is not None else None
            if traits.get("quality") == 5:
                options = effects()
                ids = [e["id"] for e in options]
                selected_effect = st.selectbox("Unusual-Effekt", [None] + options,
                    index=ids.index(effect)+1 if effect in ids else 0,
                    format_func=lambda e: f"{e['name']} · {e['de']}" if e else "Effekt aus der Itembeschreibung wählen",
                    key="effect_" + state.image_digest)
                effect = selected_effect["id"] if selected_effect else None
            ready = traits.get("quality") != 5 or effect is not None
            identity = (selected, traits.get("quality"), effect)
            retry = st.button("Angebote suchen", disabled=not ready)
            if not ready:
                state.update(results=[], selected_identity=None)
                st.caption("Wähle den Unusual-Effekt, damit du den Preis für den richtigen Hut bekommst.")
            elif retry or state.get("selected_identity") != identity or not state.get("results"):
                if retry:
                    load_market.clear()
                    cached_trade_link.clear()
                state.update(results=[], selected_identity=identity)
                try:
                    with st.spinner("Variante wird gesucht …"):
                        if traits.get("killstreak") and traits.get("quality") != 5:
                            prefix = KILLSTREAK_QUALITY.get(traits.get("quality"), "")
                            state.results = search_variants(f"{prefix} {selected}".strip(), traits["killstreak"])
                        elif traits.get("quality") is not None:
                            state.results = [recognized_item(selected, traits["quality"], effect)]
                        else:
                            query = next((line for line in state.get("ocr", []) if
                                line.casefold().endswith(selected.casefold()) and len(line)<len(selected)+80), selected)
                            state.results = search_items(query)
                    if not state.results:
                        st.info("Keine Variante gefunden. Versuche die Namensuche.")
                except (MarketError, ValueError) as exc:
                    st.error(str(exc))
        with st.expander("Erkannten Text ansehen"):
            st.text("\n".join(state.get("ocr", [])) or "Kein lesbarer Text im Bild.")


def find_item():
    left, right = st.columns([1.35, 1], gap="medium")
    with left, st.container(border=True, key="find"):
        st.subheader("Item finden")
        shot, name = st.tabs(["Screenshot", "Itemname"])
        with shot:
            encoded = paste_image(key=f"clipboard_{st.session_state.get('input_revision', 0)}", default=None)
            st.caption("Am besten mit sichtbarem Itemnamen und Unusual-Effekt.")
        with name:
            with st.form("manual_search"):
                st.text_input("Itemname", placeholder="z. B. Splitting Headache oder pro ks Rocket Launcher", key="search_query")
                st.selectbox("Killstreak", list(TIER_CHOICES), key="search_tier",
                             help="Nur für Waffen mit Killstreak-Set. Du kannst die Stufe auch in den Namen schreiben: "
                                  "„Professional Killstreak Rocket Launcher“, „pro ks Rocket Launcher“, „spec Brass Beast“.")
                st.form_submit_button("Item suchen", type="primary", on_click=manual_search)
        if st.session_state.get("search_notice"):
            st.info(st.session_state.search_notice)
    with right, st.container(border=True, key="quick"):
        st.subheader("Schnellauswahl")
        for label, item, sku, detail, _ in PICKS:
            st.button(f"**{item}**  \n*{detail}*", key="pick_"+label,
                      width="stretch", on_click=quick_pick, args=(item, sku))
    if encoded:
        read_image(encoded)
    if st.session_state.get("image_error"):
        st.error(st.session_state.image_error)
        st.button("Bild zurücksetzen", on_click=reset_result)
    if st.session_state.get("image_bytes"):
        confirm_image()


def key_rate(key):
    if not key or key["buy"].get("keys"):
        return None
    rate = metal_to_scrap(key["buy"].get("metal", 0))
    return rate if rate > 0 else None


def reference_midpoint(quote, rate):
    if not quote or any(not isinstance(quote.get(side), dict) for side in ("buy", "sell")):
        return None
    low, high = quote["buy"], quote["sell"]
    low_keys, high_keys = low.get("keys", 0), high.get("keys", 0)
    if low_keys == high_keys:
        keys = low_keys
        metal = Decimal(metal_to_scrap(low.get("metal", 0)) + metal_to_scrap(high.get("metal", 0))) / 2
    elif rate:
        midpoint = (total_scrap(low, rate) + total_scrap(high, rate)) / 2
        keys, metal = divmod(midpoint.quantize(1, rounding=ROUND_HALF_UP), rate)
    else:
        return None
    return {"keys": keys, "metal": metal.quantize(1, rounding=ROUND_HALF_UP) / 9}


def sorted_offers(offers, side, rate):
    return sorted((o for o in offers if o.side == side),
                  key=lambda o: total_scrap(o.price, rate or 0), reverse=side == "buy")


def offer_summary(label, offers, quantity, button):
    offer = next(iter(offers), None)
    st.metric(label, price_text(offer.price) if offer else "—")
    if not offer:
        st.caption("Kein vergleichbares Angebot für diese Menge.")
        return
    st.caption(offer.source + " · " + offer.seller)
    if quantity > 1:
        st.write(f"Für {quantity} Stück · **{price_text(multiply_price(offer.price, quantity))}**")
    if st.button(button, key="top_"+offer.side, width="stretch", help=offer.details or None):
        open_offer(offer)


def market_directory(item=None, reports=()):
    with st.expander(f"Marktplätze & Anmeldungen · {len(SITES)}"):
        st.caption("Öffne einen Anbieter in einem neuen Tab deines Browsers (Einstellung „Angebote öffnen in“). Angemeldete Seiten wie STN.Trading und scrap.tf liest die App nur über den "
                   "Handelsbrowser; dafür dort anmelden und danach die Angebote neu laden.")
        for host, until in throttle.paused_hosts().items():
            st.warning(f"{host} hat Anfragen begrenzt. Pause bis {throttle.until_text(until)} Uhr, bis dahin wird nichts dorthin gesendet.")
        browser = trading_browser()
        if st.button("Anmeldungen prüfen und Angebote neu laden"):
            browser.revision += 1
            load_market.clear()
            st.rerun()
        try:
            statuses = browser.statuses()
        except Exception:
            statuses = {}
        links = dict(extra_market_links(item["name"], item["sku"])) if item else {}
        if item:
            links["everyday.tf"] = "https://everyday.tf/search-global?" + urlencode({"search": item["name"]})
        by_source = {r.source: r for r in reports}
        for site in SITES:
            info, page, login = st.columns([3, 1, 1])
            report = by_source.get(site)
            with info:
                st.markdown(f"**{site}**")
                mode = "Manuell prüfen" if site in ("Quicksell.store", "Marketplace.tf", "Mannco.store") else "Preisquelle"
                st.caption(" · ".join(filter(None, [report.state if report else mode,
                    report.message if report else "", statuses.get(site)])))
            if page.button("Seite öffnen", key="open-"+site, width="stretch"):
                open_market(site, links.get(site, SITES[site][0]))
            if login.button("Anmelden", key="login-"+site, width="stretch"):
                open_market(site, login=True)


CASH_SITES = ("Quicksell.store", "Marketplace.tf", "Mannco.store")


def source_rows(item, reports, token):
    """One row per market: what was read, why not, and a link to this exact item there."""
    links = dict(extra_market_links(item["name"], item["sku"]))
    links["everyday.tf"] = "https://everyday.tf/search-global?" + urlencode({"search": item["name"]})
    by_source = {r.source: r for r in reports}
    rows = []
    for site in SITES:
        report = by_source.get(site)
        if site in CASH_SITES:
            status, count, note = "Manuell prüfen", None, "Echtgeld-Markt: Preise in Geld, nicht in Keys/Ref; hier nicht verglichen"
        elif report:
            status, count, note = report.state, report.count, report.message
        else:
            status, count, note = "Nicht abgefragt", None, ""
        if site == "backpack.tf" and not token:
            note = "Token unter Einstellungen eintragen; ohne Token liest die App diese Seite nicht"
        if status == "Manuell prüfen" and site == "scrap.tf":
            note += " · im Handelsbrowser bei scrap.tf anmelden"
        rows.append({"Markt": site, "Status": status, "Angebote": "–" if count is None else str(count), "Hinweis": note,
                     "Seite": links.get(site, SITES[site][0])})
    return rows


def market_overview(item, reports, token, expanded=True):
    rows = source_rows(item, reports, token)
    read = sum(1 for r in rows if r["Status"] == "Abgefragt")
    with st.expander(f"Alle Märkte im Überblick · {read} von {len(rows)} gelesen", expanded=expanded):
        st.caption("Jeder Markt, den die App kennt, mit dem Ergebnis für genau dieses Item. Über „öffnen“ siehst du den Markt selbst.")
        st.dataframe(rows, hide_index=True, width="stretch",
                     column_config={"Seite": st.column_config.LinkColumn("Seite", display_text="öffnen")})


def comparison(item, quantity, token):
    browser = trading_browser()
    with st.spinner("Preise und Angebote der Marktplätze werden verglichen …"):
        quote, key, offers, errors, reports, fetched = load_market(
            item["name"], item["sku"], token, browser.revision, browser)
    rate = key_rate(key)
    age = st.selectbox("Angebotsalter höchstens", [24, 72, 168, 720], index=1, key="offer_age",
                       format_func=lambda h: f"{h} Stunden" if h < 168 else f"{h // 24} Tage",
                       help="Listings, die länger nicht aktualisiert wurden, sind oft nicht mehr aktiv. Angebote ohne Zeitangabe (z. B. Preislisten) bleiben sichtbar.")
    now = time.time()
    current = [o for o in offers if fresh_enough(o, now, age)]
    stale = len(offers) - len(current)
    stocked = [o for o in current if (quantity == 1 and o.stock is None) or
               (o.stock is not None and o.stock >= quantity)]
    eligible = [o for o in stocked if rate or not o.price.get("keys", 0)]
    buys = sorted_offers(eligible, "sell", rate)
    sells = sorted_offers(eligible, "buy", rate)
    fair = reference_midpoint(quote, rate)
    with st.container(border=True, key="result"):
        st.subheader(item["name"])
        st.caption(f"Preis pro Stück · {len(eligible)} passende Angebote · Abgerufen am {stamp(fetched)}")
        a, b, c = st.columns(3)
        with a, st.container(border=True, key="fair"):
            st.metric("Geschätzter Marktwert", price_text(fair) if fair is not None else "—")
            st.caption("Mittelwert aus PriceDB-Ankauf und -Verkauf." if fair is not None else "Kein vergleichbarer Referenzpreis.")
        with b, st.container(border=True, key="buy"):
            offer_summary("Du kaufst ab", buys, quantity, "Zum günstigsten Angebot")
        with c, st.container(border=True, key="sell"):
            offer_summary("Beim Sofortverkauf erhältst du", sells, quantity, "Zum höchsten Gebot")
        if len(eligible) != len(stocked):
            st.info("Der aktuelle Key-Kurs fehlt. Angebote mit Keys sind vom Preisvergleich ausgenommen.")
        if stale:
            st.caption(f"{stale} ältere Angebote ausgeblendet (länger als {age} Stunden nicht aktualisiert).")
        if quantity > 1:
            st.caption("Für mehrere Stück zählen nur Angebote mit bestätigtem Bestand für die gesamte Menge.")
        market_overview(item, reports, token, expanded=not eligible or bool(errors))
        with st.expander("Preisquellen und Kurs"):
            if quote:
                st.write(f"PriceDB · Ankauf **{price_text(quote['buy'])}** · Verkauf **{price_text(quote['sell'])}**")
                st.caption(f"{quote.get('source') or 'PriceDB'} · Preisstand {stamp(quote.get('time'))}")
            if key:
                st.write(f"1 Key · Ankauf **{price_text(key['buy'])}** · Verkauf **{price_text(key['sell'])}**")
                st.caption("Key-Kurs vom " + stamp(key.get("time")))
            st.caption("Für den Vergleich zählt der Key-Ankaufskurs. Marktwert auf den nächsten Scrap gerundet.")
            for message in dict.fromkeys(errors):
                st.text(message)
    if eligible:
        with st.expander(f"Alle passenden Angebote · {len(eligible)}"):
            direction = st.radio("Handelsrichtung", ["Kaufen", "Verkaufen"], horizontal=True)
            selected = buys if direction == "Kaufen" else sells
            if not selected:
                st.info("Für diese Handelsrichtung liegt kein Angebot vor.")
            for i, offer in enumerate(selected):
                details, action = st.columns([3, 1])
                details.markdown(f"**{price_text(offer.price)}** · {offer.source}")
                notes = [offer.seller, f"{offer.stock} Stück" if offer.stock is not None else "Bestand unbekannt"]
                if quantity > 1:
                    notes.append("Gesamt " + price_text(multiply_price(offer.price, quantity)))
                if offer.updated:
                    notes.append(stamp(offer.updated))
                details.caption(" · ".join(notes))
                if action.button("Angebot öffnen", key=f"all-{offer.side}-{i}", help=offer.details or None):
                    open_offer(offer)
    market_directory(item, reports)


def main():
    st.set_page_config(page_title="Trade Desk · TF2-Preisvergleich", page_icon="🔑", layout="wide")
    style()
    with st.container(key="topbar"):
        brand, tools = st.columns([4, 1], vertical_alignment="center")
        with brand:
            masthead()
        with tools, st.popover("Einstellungen"):
            token = settings()
    mode=st.radio("Bereich",["Preisvergleich","Profit-Scanner","Mein Inventar","Robo-Teile verkaufen"],horizontal=True,label_visibility="collapsed",key="desk_mode")
    notify.play_pending()
    if mode != "Mein Inventar":
        st.session_state.pop("inv_list_live", None)  # the item list is gone; see inventory_list.render_item_list
    if mode=="Robo-Teile verkaufen":
        render_bulk(token,trading_browser(),open_offer)
        market_directory()
        return
    if mode=="Mein Inventar":
        render_inventory(token,trading_browser(),open_offer)
        market_directory()
        return
    if mode=="Profit-Scanner":
        selected=st.session_state.get("variant")
        current=selected if isinstance(selected,dict) else next(iter(st.session_state.get("results",[])),None)
        st.subheader("Profit-Scanner")
        scan_kind=st.radio("Suchart",["Alle Items durchsuchen","Schnellscan (Auswahl)"],horizontal=True,
                           label_visibility="collapsed",key="profit_mode")
        if scan_kind.startswith("Alle"):render_full_scan(token,trading_browser(),open_offer)
        else:render_quick_scan(token,trading_browser(),open_offer,current)
        market_directory(current)
        return
    hero(compact=bool(st.session_state.get("results")))
    render_compare_nav()
    if st.session_state.get("results"):
        with st.expander("Anderes Item suchen"):
            find_item()
    else:
        find_item()
    results = st.session_state.get("results", [])
    if not results:
        market_directory()
        return
    with st.container(border=True):
        left, mid, maxcol, right = st.columns([3, 1, .8, 1.4], vertical_alignment="bottom")
        item = left.selectbox("Itemvariante", results, format_func=lambda x: x["name"], key="variant",
                              index=0 if len(results)==1 else None, placeholder="Qualität und Effekt auswählen …")
        quantity = mid.number_input("Anzahl", min_value=1, max_value=1000, step=1, key="compare_qty")
        owned = st.session_state.get("compare_owned") or {}
        if isinstance(item, dict) and owned.get("sku") == item.get("sku") and owned.get("count", 0) > 1:
            maxcol.button(f"Max ({owned['count']})", on_click=set_compare_quantity, args=(owned["count"],),
                          help=f"Alle {owned['count']} Stück aus deinem Inventar", width="stretch")
        if right.button("Preise aktualisieren", width="stretch"):
            load_market.clear()
            cached_trade_link.clear()
    if item is None:
        st.info("Wähle die Variante mit der Qualität und dem Effekt aus deiner Itembeschreibung.")
        market_directory()
        return
    try:
        comparison(item, quantity, token)
    except (MarketError, KeyError, ValueError) as exc:
        st.error(f"Preise konnten nicht vollständig geladen werden. {exc}")
        market_directory(item)


if __name__ == "__main__":
    main()
