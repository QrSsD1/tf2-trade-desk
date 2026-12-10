"""Inventory import and ranked pure-sale opportunities."""
from decimal import Decimal
import time

import os

import streamlit as st
import notify
import open_tab
from market import MarketError,reference_price,metal_to_scrap,price_text,stamp,total_scrap
from steam_inventory import (local_steamid,resolve_steamid,load_inventory_pages,parse_inventory,
                             import_inventory,inventory_url)
from inventory_sales import SaleFilters,scan_inventory,recheck_sale,reference_value,allocate_bids
from inventory_list import (render_item_list,render_selected,compare_item,comparable,item_key,sale_total,
                            total_value,with_quantity)
from steam_inventory import Inventory
from profit_scanner import key_rates
from profit_view import reference_catalog,ref_text

TOP_CARDS=15
SORTS={"Gesamtvorteil (Vorteil × Menge)":"total","Vorteil pro Stück":"piece","Prozent über Marktwert":"percent"}


def reset_inventory():
    for key in ('loaded_inventory','inventory_sales_scan','inventory_loaded_at','inventory_values',
                'inv_selected','inv_base','inv_signature','inv_rev'):
        st.session_state.pop(key,None)


def fair_text(scrap,rate):
    keys=int(scrap//rate)
    return price_text({'keys':keys,'metal':(scrap-keys*rate)/9})


def price_estimates(inventory,records):
    """Estimated value (middle of PriceDB bid and ask, in scrap) per SKU, for the item list. Empty when unavailable."""
    values,rate={},None
    try:
        rate,_=key_rates(reference_price('5021;6'))
        refs={r['sku']:r for r in records if r.get('sku')}
        for item in inventory.items:
            if item.sku and item.sku not in values:
                value=reference_value(refs.get(item.sku),rate)
                if value:values[item.sku]=value
    except (MarketError,ValueError,KeyError):
        rate=None
    return {'rate':rate,'values':values}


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
    st.session_state.inventory_values=price_estimates(inventory,records)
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


def set_state(key,value):
    st.session_state[key]=value


def set_max_quantity(qkey,owned):
    set_state(qkey,owned)
    remember_card_quantity(qkey)


card_key=item_key  # stable, unique widget key per inventory row (see inventory_list.item_key)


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
        owned=item.quantity
        qkey=f'inventory_qty_{key}'
        # A scan of the selection starts with the amount the user chose; a scan of everything starts with one piece.
        st.session_state.setdefault(qkey,st.session_state.get('card_qty',{}).get(qkey,owned if str(scan.get('scope','')).startswith('Auswahl') else 1))
        if not 1<=int(st.session_state[qkey])<=owned:st.session_state[qkey]=min(max(int(st.session_state[qkey]),1),owned)
        a,b=st.columns([3,1],vertical_alignment='bottom')
        quantity=a.number_input('Stückzahl verkaufen',min_value=1,max_value=owned,step=1,key=qkey,on_change=remember_card_quantity,args=(qkey,),persist_state='session')
        b.button('Max',key=f'inventory_max_{key}',on_click=set_max_quantity,args=(qkey,owned),disabled=owned<=1,
                 help=f'Alle {owned} Stück',width='stretch')
        lines,left=allocate_bids(result.bids,quantity)
        if lines:
            earned=sum(total_scrap(o.price,scan['rate'])*n for o,n in lines)
            st.markdown(f"**Erlös für {quantity-left} von {quantity} Stück: ≈ {fair_text(earned,scan['rate'])}**"
                        +(f" · verteilt auf {len(lines)} Käufer" if len(lines)>1 else ""))
            if left:st.warning(f"Für {left} Stück gibt es keine bestätigten Gebote; sie fehlen in der Summe.")
            if len(lines)>1:
                with st.expander(f"So verteilst du {quantity} Stück auf {len(lines)} Käufer"):
                    st.dataframe([{'Käufer':o.seller,'Quelle':o.source,'Stück':n,'Preis pro Stück':price_text(o.price),
                                   'Summe':fair_text(total_scrap(o.price,scan['rate'])*n,scan['rate'])} for o,n in lines],
                                 hide_index=True,width='stretch')
                    st.caption("Der Knopf unten prüft und öffnet das höchste Gebot. Die weiteren Käufer öffnest du hier; dort Preis und Menge selbst prüfen.")
                    for index,(o,n) in enumerate(lines[1:],1):
                        st.link_button(f"{o.source} · {o.seller} ({n} Stück)",o.listing_url,key=f'inventory_split_{key}_{index}')
        first=lines[0][1] if lines else quantity
        if st.button('Verkaufsangebot prüfen und öffnen',key=f'inventory_sale_{key}',type='primary' if result.exceptional else 'secondary',
                     help=f'Prüft das höchste Gebot für {first} Stück erneut und öffnet es.' if len(lines)>1 else None):
            try:
                with st.spinner('Ankaufpreis und verfügbare Menge werden erneut geprüft …'):
                    rate,_=key_rates(reference_price('5021;6'))
                    current=recheck_sale(result,inventory.steamid,rate,scan['filters'],first,token,browser)
                open_offer(current.offer)
                if work_status(item_key(item))=='offen':mark_status(item_key(item),'geöffnet')
            except (MarketError,ValueError,KeyError) as exc:st.warning(str(exc))
        st.link_button('Direkt zum Originalangebot',offer.listing_url,key=f'inventory_link_{key}')
        if item.sku:st.button('Preise vergleichen (kaufen und verkaufen)',key=f'inventory_compare_{key}',on_click=compare_item,args=(item.name,item.sku,quantity,owned,item_key(item)))
        if result.errors:st.caption('Einzelne Quellen fehlen: '+'; '.join(result.errors))


ICONS={'offen':'○','geöffnet':'◐','verkauft':'✓'}


def work_status(key):
    return st.session_state.get('work_status',{}).get(key,'offen')


def mark_status(key,status):
    st.session_state.work_status={**st.session_state.get('work_status',{}),key:status}


def remember_card_quantity(qkey):
    store=dict(st.session_state.get('card_qty',{}))
    try:store[qkey]=int(st.session_state[qkey])
    except (KeyError,TypeError,ValueError):return
    st.session_state.card_qty=store


def step_work(keys,delta):
    """Callback: go to the previous/next item of the list."""
    current=st.session_state.get('work_pick')
    index=keys.index(current) if current in keys else 0
    st.session_state.work_pick=keys[(index+delta)%len(keys)]


def next_open(keys):
    """Callback: jump to the next item that is not sold yet (after the current one, then from the start)."""
    current=st.session_state.get('work_pick')
    start=keys.index(current)+1 if current in keys else 0
    for key in keys[start:]+keys[:start]:
        if key!=current and work_status(key)!='verkauft':
            st.session_state.work_pick=key
            return


def sold_and_next(keys):
    current=st.session_state.get('work_pick')
    if current in keys:mark_status(current,'verkauft')
    next_open(keys)


def work_order(results,rate):
    """Items with a buyer first (most revenue first), then those without one."""
    def revenue(result):
        lines,_=allocate_bids(result.bids,result.item.quantity) if result.bids else ([],0)
        return sum((total_scrap(o.price,rate)*n for o,n in lines),0)
    return sorted(results,key=lambda r:(r.offer is None,-revenue(r)))


def render_work(results,scan,inventory,token,browser,open_offer):
    """One item after the other: pick an item from the list (or step with the buttons), deal with it, go on."""
    ordered=work_order(results,scan['rate'])
    keys=[card_key(r.item) for r in ordered]
    by_key=dict(zip(keys,ordered))
    if st.session_state.get('work_pick') not in by_key:st.session_state.work_pick=keys[0]
    st.subheader("Abarbeiten: ein Item nach dem anderen")
    overview=st.container()  # filled below, after the card: opening an offer changes the status shown here
    def label(key):
        result=by_key[key]
        best=price_text(result.offer.price) if result.offer else 'kein Gebot'
        return f"{result.item.name} · {result.item.quantity} Stück · {best}"
    def earned(result):
        lines,_=allocate_bids(result.bids,result.item.quantity) if result.bids else ([],0)
        return fair_text(sum((total_scrap(o.price,scan['rate'])*n for o,n in lines),0),scan['rate']) if lines else '—'
    a,b,c,d=st.columns([1,4,1,2],vertical_alignment='bottom')
    a.button('◀ Voriges',on_click=step_work,args=(keys,-1),key='work_prev',disabled=len(keys)<2,width='stretch')
    b.selectbox('Item',keys,format_func=label,key='work_pick',persist_state='session',
                help='Springe zu einem beliebigen Item deiner Auswahl. ○ offen · ◐ Angebot geöffnet · ✓ verkauft (siehe Tabelle)')
    c.button('Nächstes ▶',on_click=step_work,args=(keys,1),key='work_next',disabled=len(keys)<2,width='stretch')
    d.button('Nächstes offenes Item',on_click=next_open,args=(keys,),key='work_next_open',
             disabled=all(work_status(k)=='verkauft' for k in keys),width='stretch')
    key=st.session_state.work_pick
    result=by_key[key]
    if result.offer is not None:
        card(result,scan,inventory,token,browser,open_offer,'w_'+key)
    else:
        with st.container(border=True):
            st.subheader(result.item.name)
            st.warning('Für dieses Item gibt es kein passendes Ankaufangebot. '+('; '.join(result.errors) if result.errors else ''))
            if result.item.sku:
                st.button('Preise vergleichen (kaufen und verkaufen)',key=f'work_compare_{key}',on_click=compare_item,
                          args=(result.item.name,result.item.sku,result.item.quantity,result.item.quantity,key))
    x,y=st.columns(2)
    x.button('Als verkauft markieren und weiter',on_click=sold_and_next,args=(keys,),key='work_sold',type='primary',
             disabled=work_status(key)=='verkauft')
    y.button('Wieder auf offen setzen',on_click=mark_status,args=(key,'offen'),key='work_reopen',disabled=work_status(key)=='offen')
    st.caption('Die Markierungen sind nur eine Merkhilfe in dieser Sitzung. Verkauft wird auf der Originalseite; dort bestätigst du den Tausch selbst.')
    done=sum(1 for k in keys if work_status(k)=='verkauft')
    with overview:
        st.progress(done/len(keys),text=f"{done} von {len(keys)} als verkauft markiert")
        st.dataframe([{'Jetzt':'▶' if k==key else '','Status':f"{ICONS[work_status(k)]} {work_status(k)}",
                       'Item':by_key[k].item.name,'Stück':by_key[k].item.quantity,
                       'Bestes Gebot':price_text(by_key[k].offer.price) if by_key[k].offer else 'kein Gebot',
                       'Erlös':earned(by_key[k]),'Käufer':by_key[k].offer.seller if by_key[k].offer else ''} for k in keys],
                     hide_index=True,width='stretch')


def render_inventory(token,browser,open_offer):
    st.subheader("Mein TF2-Inventar")
    st.write("Finde aktuelle Ankaufangebote für deine handelbaren Items. Die besten Deals stehen als Liste oben.")
    profile=st.text_input("Steam-Profil oder SteamID64",value=local_steamid(),key="inventory_profile",
                          on_change=reset_inventory,placeholder="https://steamcommunity.com/profiles/7656119…")
    a,b=st.columns(2)
    load=a.button("TF2-Inventar einlesen",type="primary",width="stretch")
    if b.button("Steam-Inventar öffnen",width="stretch"):
        try:
            steamid=resolve_steamid(profile)
            if open_tab.opening_mode()=="tab":
                open_tab.open_in_tab(open_tab.STEAM_INVENTORY,f"https://steamcommunity.com/profiles/{steamid}/inventory/")
            else:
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
    exact=[i for i in inventory.items if comparable(i)]
    manual=[i for i in inventory.items if i.tradable and not comparable(i)]
    info=st.session_state.get('inventory_values') or {}
    worth,_=total_value(inventory.items,info.get('values'))
    a,b,c,d=st.columns(4)
    a.metric("Handelbare Items",tradable)
    b.metric("Eindeutige Varianten",len(exact))
    c.metric("Nicht handelbar",inventory.nontradable)
    d.metric("Geschätzter Gesamtwert",f"≈ {fair_text(worth,info['rate'])}" if info.get('rate') and worth else "—",
             help="Mitte aus PriceDB-Ankauf und -Verkauf aller handelbaren Items mit Preisschätzung. Eine Schätzung, kein Verkaufserlös.")
    owner=f"SteamID {inventory.steamid}" if inventory.steamid else "Importiertes Inventar"
    st.caption(f"{owner} · Inventar eingelesen am {stamp(st.session_state.inventory_loaded_at)}. Gleiche Varianten werden für die Preisabfrage zusammengefasst.")
    if manual:
        st.warning(f"{len(manual)} Varianten benötigen manuelle Prüfung und werden nicht als besonders gute Verkaufschance markiert.")
    with st.expander("Wann ist ein Angebot besonders gut?"):
        a,b,c=st.columns(3)
        percent=a.number_input("Mindestens über Marktwert (%)",min_value=0.0,max_value=10000.0,value=10.0,step=1.0,key='inventory_percent',persist_state='session')
        advantage=b.number_input("Mindestens Preisvorteil (Ref)",min_value=0.0,max_value=100000.0,value=1.0,step=.11,key='inventory_advantage',persist_state='session')
        age=c.number_input("Referenz höchstens Tage alt",min_value=1,max_value=30,value=7,step=1,key='inventory_ref_age',persist_state='session')
        st.caption("Geschätzter Marktwert = Mitte aus PriceDB-Ankauf und -Verkauf. Eine Hervorhebung braucht beide Schwellen, eine aktuelle Referenz und bestätigte Ankaufkapazität. Echtgeldangebote zählen nicht.")
    signature=(percent,advantage,age,inventory.steamid,st.session_state.inventory_loaded_at)
    filters=SaleFilters(Decimal(str(percent)),Decimal(metal_to_scrap(advantage)),age)

    def run_scan(items,scope):
        bar=st.progress(0,text=f"Ankaufangebote für {len(items)} Varianten werden gesucht …")
        try:
            bid,ask=key_rates(reference_price('5021;6'))
            records=reference_catalog()
            for stale in ('work_status','work_pick','card_qty'):st.session_state.pop(stale,None)
            part=Inventory(inventory.steamid,tuple(items),inventory.nontradable,inventory.total)
            results=scan_inventory(part,records,bid,filters,token,browser,
                progress=lambda done,total,name:bar.progress(done/max(total,1),text=f"{done}/{total} · {name}"))
            st.session_state.inventory_sales_scan={'results':results,'rate':bid,'filters':filters,
                'checked':time.time(),'signature':signature,'scope':scope}
            bar.empty()
            notify.queue("paused" if any(r.errors and any("Pause aktiv" in e for e in r.errors) for r in results) else "done")
            st.rerun()
        except (MarketError,ValueError,KeyError) as exc:
            bar.empty()
            st.error(f"Verkaufschancen konnten nicht vollständig geprüft werden: {exc}")

    selection=render_item_list(inventory,info,fair_text)
    st.markdown("**Ausgewählt**")
    render_selected(selection,info.get('values'),info.get('rate'),fair_text)
    counted=with_quantity(selection)  # the rows with the chosen amounts
    ready=[i for i in counted if comparable(i)]
    pieces=sum(i.quantity for i in counted)
    owned_pieces=sum(i.quantity for i in selection)
    picked,_=total_value(counted,info.get('values'))
    st.markdown(f"**{len(selection)} Varianten · {pieces} von {owned_pieces} Stück gewählt**"
                +(f" · Marktwert ≈ {fair_text(picked,info['rate'])}" if info.get('rate') and picked else ""))
    if selection and len(ready)<len(selection):
        st.caption(f"{len(selection)-len(ready)} der ausgewählten Varianten lassen sich nicht automatisch auf Verkaufschancen prüfen "
                   "(nicht handelbar, nicht zugeordnet oder mit Farbe, Spell oder Strange-Parts). Preise ansehen kannst du trotzdem mit „Preise vergleichen“.")
    a,b=st.columns(2)
    sell_selected=a.button(f"Auswahl auf Verkaufschancen prüfen ({len(ready)})",type='primary',disabled=not ready,key='inventory_scan_selected',
                           help="Sucht für jedes angehakte Item das höchste Ankaufgebot für die gewählte Stückzahl und zeigt den Erlös.")
    sell_all=b.button("Alle handelbaren Varianten auf Verkaufschancen prüfen",disabled=not exact,key='inventory_scan_all',
                      help=f"{len(exact)} Varianten, etwa {max(1,round(len(exact)*3/60))} Min.; die Prüfung arbeitet bewusst langsam, damit keine Marktplatz-Sperre droht.")
    if sell_selected:run_scan(ready,f"Auswahl ({len(ready)} Varianten, {pieces} Stück)")
    if sell_all:run_scan(exact,"Alle handelbaren Varianten")
    if not exact and not st.session_state.get('inventory_sales_scan'):
        st.info("Keine automatisch vergleichbaren handelbaren Varianten vorhanden.")
        return
    scan=st.session_state.get('inventory_sales_scan')
    if not scan:return
    if scan['signature']!=signature:
        st.info("Die Schwellen wurden geändert. Bitte die Verkaufschancen neu prüfen.")
        return
    results=scan['results']
    special=[r for r in results if r.exceptional]
    st.subheader(f"Beste Deals · {len(special)} besonders gute Verkaufschancen")
    if scan.get('scope'):st.caption(f"Geprüft: {scan['scope']}")
    revenue=sale_total(results,scan['rate'])
    if revenue>0:
        st.metric("Erlös der gewählten Mengen",f"≈ {fair_text(revenue,scan['rate'])}",
                  help="Jeder Stapel wird auf die Käufer verteilt, höchstes Gebot zuerst. Eingerechnet ist nur, was die Käufer bestätigt abnehmen; Stücke ohne bestätigtes Gebot fehlen.")
    if results:render_work(results,scan,inventory,token,browser,open_offer)
    st.subheader("Alle Ergebnisse")
    st.caption(f"{len(results)} Varianten geprüft · Ankaufangebote ausschließlich in Keys und Ref · Abruf {stamp(scan['checked'])} · Vergleichskurs: 1 Key = {ref_text(scan['rate'])}")
    sort=SORTS[st.radio("Sortieren nach",list(SORTS),horizontal=True,key='inventory_sort',persist_state='session')]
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
