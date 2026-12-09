"""Robot Parts: read the inventory automatically and show, per part, the highest buy order with a link."""
from decimal import Decimal
import os
import time

import streamlit as st

import notify
from bulk_sell import ROBO_PARTS, ROBO_SKUS, bulk_totals, count_robo_parts, recheck_fill, scan_robo, source_summary
from market import MarketError, price_text, reference_price, stamp
from profit_scanner import key_rates
from steam_inventory import load_inventory_pages, local_steamid, resolve_steamid

LINK = st.column_config.LinkColumn("Angebot", display_text="Zum Angebot")


def ref_text(scrap):
    return price_text({"metal": Decimal(scrap) / 9})


def counts_from_loaded_inventory():
    """Fallback when Steam cannot be reached: the inventory read earlier under 'Mein Inventar'."""
    inventory = st.session_state.get("loaded_inventory")
    if inventory is None:
        return None
    counts = {}
    for item in inventory.items:
        if item.sku in ROBO_SKUS and item.tradable and not item.reason:
            counts[item.sku] = counts.get(item.sku, 0) + item.quantity
    return counts, inventory.steamid


def read_counts(profile, browser, bar):
    """Return (counts, uncraftable, nontradable, steamid, note). Falls back to an inventory read earlier."""
    try:
        steamid = resolve_steamid(profile)
        assets, descriptions = load_inventory_pages(
            steamid, browser, progress=lambda n: bar.progress(.2, text=f"{n} Inventar-Einträge von Steam gelesen …"),
            api_key=st.session_state.get("steam_api_key") or os.getenv("STEAM_WEB_API_KEY", ""))
        counts, uncraftable, nontradable = count_robo_parts(assets, descriptions)
        return counts, uncraftable, nontradable, steamid, ""
    except (MarketError, ValueError) as exc:
        earlier = counts_from_loaded_inventory()
        if earlier is None:
            raise
        counts, steamid = earlier
        when = stamp(st.session_state.get("inventory_loaded_at"))
        return counts, 0, 0, steamid, f"Steam war nicht erreichbar ({exc}) Es wird das Inventar von {when} verwendet."


def best_rows(plans):
    """One row per part, plus a total row. 'Erlös für alle' follows the full allocation."""
    rows = []
    for plan in sorted(plans, key=lambda p: p.revenue_scrap, reverse=True):
        best = plan.fills[0] if plan.fills else None
        rows.append({
            "Teil": plan.name, "Im Inventar": plan.owned,
            "Höchster Preis pro Stück": ref_text(best.unit_scrap) if best else "kein bestätigtes Angebot",
            "Käufer": best.offer.seller if best else "—",
            "Quelle": best.offer.source if best else "—",
            "Nimmt bis zu": best.offer.stock if best else None,
            "Erlös für alle Stücke": ref_text(plan.revenue_scrap) if best else "—",
            "Davon verkaufbar": f"{plan.sold} von {plan.owned}",
            "Stand": (stamp(best.offer.updated) if best.offer.updated else "Preisliste (ohne Zeitangabe)") if best else "—",
            "Angebot": best.offer.listing_url if best else None,
        })
    totals = bulk_totals(plans)
    rows.append({"Teil": "SUMME", "Im Inventar": totals["owned"], "Höchster Preis pro Stück": "",
                 "Käufer": "", "Quelle": "", "Nimmt bis zu": None,
                 "Erlös für alle Stücke": ref_text(totals["revenue"]),
                 "Davon verkaufbar": f"{totals['sold']} von {totals['owned']}", "Stand": "", "Angebot": None})
    return rows


MANUAL_SITES = [("Quicksell.store", "https://quicksell.store/"), ("Mannco.store", "https://mannco.store/"),
                ("Marketplace.tf", "https://marketplace.tf/")]


def sources_panel(plans, token):
    """Show which websites were really searched, and which could not be read (with the reason)."""
    summary = source_summary(plans)
    parts = len(plans)
    rows, blind = [], []
    for source in ("everyday.tf", "Crate.tf", "STN.Trading", "backpack.tf", "scrap.tf"):
        row = summary.get(source)
        if row is None:
            continue
        ok = row["read"] > 0
        state = f"gelesen ({row['read']} von {parts} Teilen, {row['bids']} Gebote)" if ok else "nicht lesbar"
        note = "; ".join(f"{k}: {v}" for k, v in row["other"].items())
        if not ok:
            blind.append(source)
        rows.append({"Seite": source, "Status": state, "Hinweis": note, "Link": row["url"]})
    for source, url in MANUAL_SITES:
        rows.append({"Seite": source, "Status": "kein automatischer Zugriff", "Link": url,
                     "Hinweis": "Zahlt in Bargeld oder hat keine lesbare Gebotsliste; nur zum Selbstvergleichen."})
    with st.expander(f"Welche Seiten wurden durchsucht? ({len(rows) - len(blind) - len(MANUAL_SITES)} von "
                     f"{len(rows) - len(MANUAL_SITES)} lesbar)", expanded=bool(blind)):
        st.dataframe(rows, hide_index=True, width="stretch",
                     column_config={"Link": st.column_config.LinkColumn("Seite öffnen", display_text="Öffnen")})
        if "backpack.tf" in blind and not token:
            st.info("backpack.tf wird erst mitgesucht, wenn du in den Einstellungen deinen backpack.tf-Token einträgst.")
        if blind:
            st.warning("Nicht automatisch gelesen: " + ", ".join(blind) + ". Zahlt dort jemand mehr, steckt das nicht im "
                       "Gesamterlös. Mit dem Handelsbrowser (Steam-Anmeldung) kann die App STN.Trading und scrap.tf "
                       "teilweise lesen; Sperren (Fehler 429/403) nach einigen Minuten erneut versuchen.")


def render_bulk(token, browser, open_offer):
    st.subheader("Robo-Teile verkaufen")
    st.write("Ein Klick: Die App liest dein TF2-Inventar, zählt deine Robo-Teile und zeigt dir für jedes Teil das "
             "**höchste Ankaufangebot** mit Link.")
    profile = st.text_input("Steam-Profil oder SteamID64", value=local_steamid(), key="robo_profile",
                            placeholder="https://steamcommunity.com/profiles/7656119…")
    age = st.selectbox("Angebotsalter höchstens", [24, 72, 168], index=1, key="robo_age",
                       format_func=lambda h: f"{h} Stunden" if h < 168 else "7 Tage")
    st.caption("Es zählen nur echte Ankaufangebote mit bestätigter Menge. Die Suche arbeitet bewusst langsam (etwa eine halbe Minute), "
               "damit kein Marktplatz dich sperrt. Am Ende kommt der Fertig-Ton.")
    if st.button("Inventar lesen und beste Angebote suchen", type="primary"):
        bar = st.progress(0, text="Inventar wird gelesen …")
        try:
            counts, uncraftable, nontradable, steamid, note = read_counts(profile, browser, bar)
            owned = {sku: qty for sku, qty in counts.items() if qty > 0}
            if not owned:
                bar.empty()
                st.session_state.robo_scan = {"scan": None, "uncraftable": uncraftable, "nontradable": nontradable,
                                              "note": note, "checked": time.time()}
                st.rerun()
            bid, _ = key_rates(reference_price("5021;6"))
            scan = scan_robo(owned, bid, age, token, browser, steamid,
                             progress=lambda done, count, name: bar.progress(.3 + .7 * done / count, text=f"{done}/{count} · {name}"))
            st.session_state.robo_scan = {"scan": scan, "age": age, "steamid": steamid, "uncraftable": uncraftable,
                                          "nontradable": nontradable, "note": note, "checked": time.time()}
            bar.empty()
            notify.queue("done")
            st.rerun()
        except (MarketError, ValueError, KeyError) as exc:
            bar.empty()
            st.error(str(exc))
    saved = st.session_state.get("robo_scan")
    if not saved:
        return
    if saved.get("note"):
        st.warning(saved["note"])
    scan = saved["scan"]
    extras = []
    if saved.get("uncraftable"):
        extras.append(f"{saved['uncraftable']} nicht craftbare")
    if saved.get("nontradable"):
        extras.append(f"{saved['nontradable']} nicht handelbare")
    if extras:
        st.caption("Nicht berücksichtigt: " + " und ".join(extras) + " Robo-Teile.")
    if scan is None:
        st.info("In deinem Inventar liegen keine handelbaren, craftbaren Robo-Teile.")
        return
    plans = scan.plans
    totals = bulk_totals(plans)
    with st.container(border=True):
        st.markdown("#### Gesamterlös, wenn du alles verkaufst")
        a, b, c, d = st.columns(4)
        a.metric("Gesamterlös", ref_text(totals["revenue"]),
                 help="Jedes Stück geht zum höchsten Käufer, der noch Menge frei hat. Reicht die Menge des besten Käufers nicht, "
                      "geht der Rest zum nächsten. Nur Angebote, die den Prüfungen unten standhalten.")
        a.caption(f"≈ {totals['revenue'] / scan.rate:.2f} Keys".replace(".", ",") if scan.rate else "")
        b.metric("Stücke verkauft", f"{totals['sold']} von {totals['owned']}")
        c.metric("Ø pro Stück", ref_text(totals["average"]) if totals["sold"] else "—")
        d.metric("Nicht verkaufbar", totals["unsold"],
                 help="Stücke, für die kein bestätigtes Angebot mit genug Menge gefunden wurde.")
    if totals["unsold"]:
        st.warning(f"{totals['unsold']} Stück haben keinen bestätigten Käufer und sind in der Summe nicht enthalten.")
    st.caption(f"Inventar und Preise von {stamp(saved['checked'])} · Key-Kurs {ref_text(scan.rate)} · Preise sind Ankaufangebote, keine Gewinnzusage.")
    st.dataframe(best_rows(plans), hide_index=True, width="stretch", column_config={"Angebot": LINK})
    sources_panel(plans, token)
    skipped = [(p, o, why) for p in plans for o, why in p.skipped]
    summary = source_summary(plans)
    read = [source for source, row in summary.items() if row["read"]]
    unread = [source for source, row in summary.items() if not row["read"]]
    st.caption("So wurde geprüft: Es zählen nur Ankaufangebote mit bestätigter Menge, in Keys/Refined, nicht älter als "
               f"{saved.get('age', 72)} Stunden. Gelesen: {', '.join(read) or 'keine Seite'}"
               + (f"; diesmal nicht lesbar: {', '.join(unread)}" if unread else "")
               + " (Gründe unter „Welche Seiten wurden durchsucht?“).")
    if skipped:
        with st.expander(f"Höhere Gebote, die nicht gezählt wurden ({len(skipped)})"):
            st.write("Diese Gebote zahlen mehr als das beste gezählte, wurden aber bewusst ausgelassen, damit du nicht "
                     "auf veraltete oder unbestätigte Preise hereinfällst. Mit „Angebotsalter 7 Tage“ zählen ältere mit.")
            st.dataframe([{"Teil": p.name, "Preis pro Stück": price_text(o.price), "Käufer": o.seller, "Quelle": o.source,
                           "Menge": o.stock, "Stand": stamp(o.updated) if o.updated else "—",
                           "Grund": why, "Angebot": o.listing_url} for p, o, why in skipped],
                         hide_index=True, width="stretch", column_config={"Angebot": LINK})
    short = [p for p in plans if p.fills and p.fills[0].quantity < p.owned]
    if short:
        st.info("Bei " + ", ".join(f"{p.name} ({p.fills[0].quantity} von {p.owned})" for p in short) +
                " nimmt das höchste Angebot nicht die ganze Menge. Die Verteilung auf weitere Käufer steht unten.")
    missing = [p for p in plans if not p.fills]
    if missing:
        st.warning("Kein bestätigtes Ankaufangebot gefunden für: " + ", ".join(p.name for p in missing) + ".")
    with st.expander("Ganze Menge verteilen (höchster Preis zuerst, dann der nächste Käufer)"):
        rows = []
        for p in plans:
            for f in p.fills:
                rows.append({"Teil": p.name, "Menge": f.quantity, "Preis pro Stück": ref_text(f.unit_scrap),
                             "Summe": ref_text(f.unit_scrap * f.quantity), "Quelle": f.offer.source,
                             "Käufer": f.offer.seller, "Angebot": f.offer.listing_url})
        if rows:
            st.dataframe(rows, hide_index=True, width="stretch", column_config={"Angebot": LINK})
            st.caption(f"Erlös bei dieser Verteilung: {ref_text(totals['revenue'])} für {totals['sold']} von {totals['owned']} Teilen in {len(rows)} Angeboten.")
    fills = [(p, f) for p in plans for f in p.fills[:1]]
    if fills:
        with st.expander("Preis erneut prüfen und im Handelsbrowser öffnen"):
            index = st.selectbox("Angebot", range(len(fills)), key="robo_pick",
                                 format_func=lambda i: f"{fills[i][0].name} · {ref_text(fills[i][1].unit_scrap)} · {fills[i][1].offer.seller}")
            if st.button("Prüfen und öffnen", key="robo_open"):
                plan, fill = fills[index]
                try:
                    with st.spinner("Das Ankaufangebot wird erneut geprüft …"):
                        current = recheck_fill(plan, fill, scan.rate, saved["age"], token, browser, saved.get("steamid", ""))
                    st.success("Preis und Menge wurden erneut gefunden.")
                    open_offer(current)
                except (MarketError, ValueError, KeyError) as exc:
                    st.warning(str(exc))
    with st.expander("Geprüfte Quellen"):
        st.dataframe([{"Teil": p.name, "Menge": p.owned,
                       "Quellen": ", ".join(f"{s.source}: {s.state}" for s in p.sources),
                       "Fehler": "; ".join(p.errors)} for p in plans], hide_index=True, width="stretch")
    st.caption("Angebote und Mengen können sich ändern. Die App schickt keinen Handel ab; du bestätigst jeden Tausch selbst auf der Originalseite.")
