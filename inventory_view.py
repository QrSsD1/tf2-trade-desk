"""Inventory import and ranked pure-sale opportunities."""
from decimal import Decimal
import time

import os

import streamlit as st
import notify
from market import MarketError,reference_price,metal_to_scrap,price_text,stamp
from steam_inventory import (local_steamid,resolve_steamid,load_inventory_pages,parse_inventory,
                             import_inventory,inventory_url)
from inventory_sales import SaleFilters,scan_inventory,recheck_sale
from profit_scanner import key_rates
from profit_view import reference_catalog,ref_text

TOP_CARDS=15
SORTS={"Gesamtvorteil (Vorteil × Menge)":"total","Vorteil pro Stück":"piece","Prozent über Marktwert":"percent"}


def reset_inventory():
    for key in ('loaded_inventory','inventory_sales_scan','inventory_loaded_at'):
        st.session_state.pop(key,None)


def fair_text(scrap,rate):
    keys=int(scrap//rate)
    return price_text({'keys':keys,'metal':(scrap-keys*rate)/9})


def build_inventory(steamid,assets,descriptions,bar):
    with st.spinner("Qualität und genaue Varianten werden zugeordnet …"):
        try:records=reference_catalog()
        except (MarketError,ValueError):
            records=[]
            st.warning('Der Referenzkatalog ist derzeit nicht erreichbar. Das Inventar wird trotzdem eingelesen; nicht auflösbare Varianten bleiben manuell.')
        inventory=parse_inventory(steamid,assets,descriptions,records,
            progress=lambda done,total:bar.progress(.2+.8*done/max(total,1),text=f"Varianten zuordnen: {done}/{total}"))
    st.session_state.loaded_inventory=inventory
    st.session_state.inventory_loaded_at=time.time()
    bar.empty()
    st.rerun()


def profile_steamid(profile):
    try:return resolve_steamid(profile)
    except (MarketError,ValueError):return ""


def import_panel(profile):
    """Fallback when Steam blocks the app: the user copies the data from their own browser."""
    with st.expander("Steam blockiert? Inventar aus deinem Browser einfügen (ohne Anfrage der App an Steam)"):
        st.markdown("1. Mit dem Link unten die Inventar-Daten in **deinem normalen, bei Steam angemeldeten Browser** öffnen. "
                    "Dort sieht man nur Text, das ist richtig. Steht dort nur **null**, begrenzt Steam gerade deine IP-Adresse: "
                    "Dann hilft auch das Einfügen nicht. Bitte warten oder den Steam-Web-API-Schlüssel unter Einstellungen eintragen.\n"
                    "2. Alles markieren (**Strg + A**), kopieren (**Strg + C**) und hier einfügen, oder die Seite als Datei speichern und hochladen.\n"
                    "3. **Inventar importieren** klicken.")
        steamid=profile_steamid(profile)
        if steamid:st.link_button("Inventar-Daten in meinem Browser öffnen",inventory_url(steamid))
        else:st.caption("Trage oben zuerst dein Steam-Profil oder deine SteamID64 ein, dann erscheint der Link.")
        pasted=st.text_area("Eingefügte Inventar-Daten",height=120,key="inventory_paste",
                            placeholder='{"assets":[…],"descriptions":[…],"success":1}')
        upload=st.file_uploader("oder Datei hochladen (.json / .txt)",type=["json","txt"],key="inventory_file")
        st.caption("Hat dein Inventar mehr als eine Seite, meldet die App das und nennt die zweite Adresse; beide Texte werden hintereinander eingefügt. "
                   "Die Daten bleiben nur im Arbeitsspeicher und werden nicht als Datei gespeichert.")
        if st.button("Inventar importieren",type="primary",key="inventory_import"):
            reset_inventory()
            try:
                text=upload.getvalue().decode("utf-8-sig") if upload is not None else pasted
                assets,descriptions=import_inventory(text)
                bar=st.progress(.15,text=f"{len(assets)} Inventar-Einträge gelesen …")
                build_inventory(steamid,assets,descriptions,bar)
            except UnicodeDecodeError:
                st.error("Die Datei ist kein Text. Bitte die gespeicherte JSON- oder TXT-Datei wählen.")
            except (MarketError,ValueError,KeyError) as exc:
                st.error(str(exc))


def deal_table(results,rate,sort):
    rows=[]
    for result in results:
        if not result.offer or result.advantage_scrap is None or result.advantage_scrap<=0:continue
        qty=max(result.max_quantity,1)
        rows.append((result,qty,result.advantage_scrap*qty))
    order={"total":lambda x:x[2],"piece":lambda x:x[0].advantage_scrap,"percent":lambda x:x[0].advantage_percent}[sort]
    rows.sort(key=order,reverse=True)
    return rows


def card_key(item):
    """Stable, unique widget key per inventory row. One SKU can fill several rows (e.g. the same
    killstreak weapon with different sheens), the first asset id cannot."""
    return f"{item.sku or item.name}_{item.asset_ids[0] if item.asset_ids else ''}"


def card(result,scan,inventory,token,browser,open_offer,key):
    item=result.item
    with st.container(border=True):
        if result.exceptional:st.success("BESONDERS GUTES VERKAUFSANGEBOT")
        st.subheader(item.name)
        st.caption(f"Im Inventar: {item.quantity} · genaue Variante: {item.sku}")
        a,b,c=st.columns(3)
        a.metric('Geschätzter Marktwert',fair_text(result.fair_scrap,scan['rate']) if result.fair_scrap is not None else '—')
        b.metric('Angebotener Ankaufpreis',price_text(result.offer.price) if result.offer else '—')
        if result.advantage_scrap is not None:
            sign='+' if result.advantage_scrap>=0 else '−'
            c.metric('Preisvorteil pro Stück',sign+ref_text(abs(result.advantage_scrap)),f"{result.advantage_percent:+.2f} %")
        else:c.metric('Preisvorteil pro Stück','Nicht vergleichbar')
        if result.reference:
            st.caption('PriceDB-Referenzstand: '+stamp(result.reference.get('time')))
            if not result.reference_fresh:st.caption('Die Referenz ist für eine verlässliche Hervorhebung zu alt.')
        offer=result.offer
        st.write(f"**{offer.source}** · {offer.seller}")
        st.caption(f"Ankaufkapazität: {offer.stock}" if offer.stock is not None else 'Ankaufkapazität nicht bestätigt; keine besondere Hervorhebung.')
        quantity=st.number_input('Stückzahl verkaufen',min_value=1,max_value=result.max_quantity,value=1,key=f'inventory_qty_{key}')
        if st.button('Verkaufsangebot prüfen und öffnen',key=f'inventory_sale_{key}',type='primary' if result.exceptional else 'secondary'):
            try:
                with st.spinner('Ankaufpreis und verfügbare Menge werden erneut geprüft …'):
                    rate,_=key_rates(reference_price('5021;6'))
                    current=recheck_sale(result,inventory.steamid,rate,scan['filters'],quantity,token,browser)
                open_offer(current.offer)
            except (MarketError,ValueError,KeyError) as exc:st.warning(str(exc))
        st.link_button('Direkt zum Originalangebot',offer.listing_url,key=f'inventory_link_{key}')
        if result.errors:st.caption('Einzelne Quellen fehlen: '+'; '.join(result.errors))


def render_inventory(token,browser,open_offer):
    st.subheader("Mein TF2-Inventar")
    st.write("Finde aktuelle Ankaufangebote für deine handelbaren Items. Die besten Deals stehen als Liste oben.")
    profile=st.text_input("Steam-Profil oder SteamID64",value=local_steamid(),key="inventory_profile",
                          on_change=reset_inventory,placeholder="https://steamcommunity.com/profiles/7656119…")
    a,b=st.columns(2)
    load=a.button("TF2-Inventar einlesen",type="primary",width="stretch")
    if b.button("Steam-Inventar im Handelsbrowser öffnen",width="stretch"):
        try:
            steamid=resolve_steamid(profile)
            browser.open_steam_inventory(steamid)
            st.info("Die Originalseite ist im Handelsbrowser geöffnet. Falls nötig dort bei Steam anmelden und anschließend das Inventar erneut einlesen.")
        except (MarketError,ValueError) as exc:st.error(str(exc))
        except Exception:
            st.error('Der Handelsbrowser konnte nicht geöffnet werden. Bitte Chrome oder Edge prüfen und erneut versuchen.')
    st.caption("Ein laufendes Steam-Profil wird nach Möglichkeit vorgeschlagen. Das Inventar muss öffentlich oder in deinem Handelsbrowser zugänglich sein. Es werden nur TF2-Items aus Kontext 440/2 gelesen. Steam begrenzt anonyme Abrufe stark; die App fragt höchstens alle 3 Sekunden und merkt sich das Ergebnis 2 Minuten.")
    if load:
        reset_inventory()
        bar=st.progress(0,text="Inventar wird von Steam geladen …")
        try:
            steamid=resolve_steamid(profile)
            assets,descriptions=load_inventory_pages(steamid,browser,
                progress=lambda count:bar.progress(.15,text=f"{count} Inventar-Einträge von Steam gelesen …"),
                api_key=st.session_state.get('steam_api_key') or os.getenv('STEAM_WEB_API_KEY',''))
            build_inventory(steamid,assets,descriptions,bar)
        except (MarketError,ValueError,KeyError) as exc:
            bar.empty()
            st.error(str(exc))
    import_panel(profile)
    inventory=st.session_state.get('loaded_inventory')
    if inventory is None:return
    tradable=sum(i.quantity for i in inventory.items if i.tradable)
    exact=[i for i in inventory.items if i.sku and not i.reason and i.tradable]
    manual=[i for i in inventory.items if not i.sku or i.reason or not i.tradable]
    a,b,c=st.columns(3)
    a.metric("Handelbare Items",tradable)
    b.metric("Eindeutige Varianten",len(exact))
    c.metric("Nicht handelbar · ausgeschlossen",inventory.nontradable)
    owner=f"SteamID {inventory.steamid}" if inventory.steamid else "Importiertes Inventar"
    st.caption(f"{owner} · Inventar eingelesen am {stamp(st.session_state.inventory_loaded_at)}. Gleiche Varianten werden für die Preisabfrage zusammengefasst.")
    if manual:
        st.warning(f"{len(manual)} Varianten benötigen manuelle Prüfung und werden nicht als besonders gute Verkaufschance markiert.")
    with st.expander("Inventar und genaue Varianten"):
        st.dataframe([{'Item':i.name,'Anzahl':i.quantity,'SKU':i.sku or 'Nicht zugeordnet',
                       'Status':i.reason or ('Handelbar · Killstreak-Variante; Sheen und Killstreaker können den Preis erhöhen' if i.notes else 'Handelbar · eindeutige Variante'),'Zusatzmerkmale':'; '.join(i.notes)}
                      for i in inventory.items],hide_index=True,width='stretch')
    if not exact:
        st.info("Keine automatisch vergleichbaren handelbaren Varianten vorhanden.")
        return
    with st.expander("Wann ist ein Angebot besonders gut?",expanded=True):
        a,b,c=st.columns(3)
        percent=a.number_input("Mindestens über Marktwert (%)",min_value=0.0,max_value=10000.0,value=10.0,step=1.0,key='inventory_percent')
        advantage=b.number_input("Mindestens Preisvorteil (Ref)",min_value=0.0,max_value=100000.0,value=1.0,step=.11,key='inventory_advantage')
        age=c.number_input("Referenz höchstens Tage alt",min_value=1,max_value=30,value=7,step=1,key='inventory_ref_age')
        st.caption("Geschätzter Marktwert = Mitte aus PriceDB-Ankauf und -Verkauf. Eine Hervorhebung braucht beide Schwellen, eine aktuelle Referenz und bestätigte Ankaufkapazität. Echtgeldangebote zählen nicht.")
    signature=(percent,advantage,age,inventory.steamid,st.session_state.inventory_loaded_at)
    filters=SaleFilters(Decimal(str(percent)),Decimal(metal_to_scrap(advantage)),age)
    minutes=max(1,round(len(exact)*3/60))
    st.caption(f"Die Prüfung arbeitet bewusst langsam, damit keine Marktplatz-Sperre droht: {len(exact)} Varianten brauchen etwa {minutes} Min.")
    if st.button("Alle handelbaren Varianten auf Verkaufschancen prüfen",type='primary'):
        bar=st.progress(0,text=f"Ankaufangebote für {len(exact)} Varianten werden gesucht …")
        try:
            bid,ask=key_rates(reference_price('5021;6'))
            records=reference_catalog()
            results=scan_inventory(inventory,records,bid,filters,token,browser,
                progress=lambda done,total,name:bar.progress(done/max(total,1),text=f"{done}/{total} · {name}"))
            st.session_state.inventory_sales_scan={'results':results,'rate':bid,'filters':filters,
                'checked':time.time(),'signature':signature}
            bar.empty()
            notify.queue("paused" if any(r.errors and any("Pause aktiv" in e for e in r.errors) for r in results) else "done")
            st.rerun()
        except (MarketError,ValueError,KeyError) as exc:
            bar.empty()
            st.error(f"Verkaufschancen konnten nicht vollständig geprüft werden: {exc}")
    scan=st.session_state.get('inventory_sales_scan')
    if not scan:return
    if scan['signature']!=signature:
        st.info("Die Schwellen wurden geändert. Bitte die Verkaufschancen neu prüfen.")
        return
    results=scan['results']
    special=[r for r in results if r.exceptional]
    st.subheader(f"Beste Deals · {len(special)} besonders gute Verkaufschancen")
    st.caption(f"{len(results)} Varianten geprüft · Ankaufangebote ausschließlich in Keys und Ref · Abruf {stamp(scan['checked'])} · Vergleichskurs: 1 Key = {ref_text(scan['rate'])}")
    sort=SORTS[st.radio("Sortieren nach",list(SORTS),horizontal=True,key='inventory_sort')]
    deals=deal_table(results,scan['rate'],sort)
    if not deals:
        st.info("Kein Ankaufangebot über dem geschätzten Marktwert gefunden. Normale Angebote stehen unten.")
    else:
        st.dataframe([{
            '★':'besonders gut' if r.exceptional else '',
            'Item':r.item.name,'Im Inventar':r.item.quantity,'Menge im Angebot':qty,
            'Marktwert':fair_text(r.fair_scrap,scan['rate']),
            'Bestes Gebot':price_text(r.offer.price),
            'Vorteil pro Stück (Ref)':round(float(r.advantage_scrap)/9,2),
            'Über Marktwert (%)':round(float(r.advantage_percent),2),
            'Gesamtvorteil (Ref)':round(float(total)/9,2),
            'Quelle':r.offer.source,'Käufer':r.offer.seller,
            'Angebotsstand':stamp(r.offer.updated) if r.offer.updated else 'Preisliste (ohne Zeitangabe)',
        } for r,qty,total in deals],hide_index=True,width='stretch')
        st.caption("Vorteil = Gebot minus geschätzter Marktwert. Das ist ein Vergleich mit einer Schätzung, keine Gewinnzusage; Preis und Menge werden vor dem Öffnen erneut geprüft.")
    shown=deals if st.session_state.get('inventory_all_cards') else deals[:TOP_CARDS]
    for result,_,_ in shown:
        card(result,scan,inventory,token,browser,open_offer,card_key(result.item))
    if len(deals)>TOP_CARDS:
        st.checkbox(f"Alle {len(deals)} Deals als Karten anzeigen (statt der besten {TOP_CARDS})",key='inventory_all_cards')
    listed={id(d[0]) for d in deals}
    others=[r for r in results if r.offer and id(r) not in listed]
    if others:
        with st.expander(f"{len(others)} weitere Gebote (nicht über Marktwert)"):
            for result in others:
                card(result,scan,inventory,token,browser,open_offer,"o_"+card_key(result.item))
    nothing=[r for r in results if not r.offer]
    if nothing:
        with st.expander(f"{len(nothing)} Varianten ohne passendes Gebot"):
            st.dataframe([{'Item':r.item.name,'Im Inventar':r.item.quantity,'Hinweis':'; '.join(r.errors) or 'Kein aktuelles Ankaufangebot gefunden'}
                          for r in nothing],hide_index=True,width='stretch')
    with st.expander('Geprüfte Quellen und fehlende Referenzen'):
        st.dataframe([{'Item':r.item.name,'SKU':r.item.sku,'Quellen':', '.join(f'{s.source}: {s.state}' for s in r.sources),
                       'Fehler':'; '.join(r.errors),'Referenz':stamp(r.reference.get('time')) if r.reference else 'Fehlt'}
                      for r in results],hide_index=True,width='stretch')
    st.caption('Angebote und Handelbarkeit können sich ändern. Die Markierung vergleicht mit einer Schätzung; du prüfst und bestätigst jeden Tausch selbst auf der Originalseite.')
