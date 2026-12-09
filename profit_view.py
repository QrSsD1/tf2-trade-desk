"""Profit scanner UI, kept separate from the existing item comparison."""
from decimal import Decimal
import time

import streamlit as st

import notify

from market import MarketError, metal_to_scrap, price_text, reference_price, stamp
from profit_scanner import (CATEGORIES,ScanSettings,all_reference_items,candidate_items,key_rates,
                            scan_items,revalidate)


@st.cache_data(ttl=600,show_spinner=False)
def reference_catalog():
    return all_reference_items()


def ref_text(scrap):
    return price_text({"metal":Decimal(scrap)/9})


def deal_card(deal,settings,key,token,browser,open_offer):
    """One buy/sell pair with its actions. ``key`` must stay the same for the same pair."""
    with st.container(border=True):
        st.subheader(deal.name)
        a,b,c=st.columns(3)
        a.metric("Kaufen für",price_text(deal.purchase.price))
        b.metric("Weiterverkaufen für",price_text(deal.resale.price))
        c.metric("Spanne nach Puffer",ref_text(deal.profit_scrap),f"{deal.roi:.2f} %")
        st.caption(f"Bestand und Ankauf reichen rechnerisch für bis zu {deal.max_quantity} Stück im Budget. SKU: {deal.sku}")
        quantity=st.number_input("Geplante Stückzahl",min_value=1,max_value=deal.max_quantity,value=1,key=f"deal_qty_{key}")
        if quantity>1:st.write("Spanne für die gewählte Menge: **"+ref_text(deal.profit_scrap*quantity)+"**")
        a,b,c=st.columns(3)
        with a:
            st.caption("Kauf: "+deal.purchase.source+" · "+deal.purchase.seller)
            buy=st.button("Kaufangebot öffnen",key=f"deal_buy_{key}",type="primary")
        with b:
            st.caption("Verkauf: "+deal.resale.source+" · "+deal.resale.seller)
            sell=st.button("Verkaufsangebot öffnen",key=f"deal_sell_{key}")
        with c:
            check=st.button("Beide Angebote neu prüfen",key=f"deal_check_{key}")
        if buy or sell or check:
            try:
                with st.spinner("Beide Originalangebote werden erneut geprüft …"):
                    current_deal=revalidate(deal,settings,quantity,token,browser)
                st.success("Beide Preise und die benötigten Mengen wurden erneut gefunden.")
                if buy:open_offer(current_deal.purchase)
                if sell:open_offer(current_deal.resale)
            except (MarketError,ValueError,KeyError) as exc:
                st.warning(str(exc))
        with st.expander("Originalangebote und Referenzpreis"):
            st.link_button("Kauf auf Originalseite",deal.purchase.listing_url)
            st.link_button("Ankauf auf Originalseite",deal.resale.listing_url)
            st.caption("Diese Originalseiten öffnen direkt; nur die Aktionsbuttons darüber führen vorher die erneute Paarprüfung aus.")
            record=deal.reference or {}
            if record.get("buy") and record.get("sell"):
                st.write("PriceDB-Referenz: "+price_text(record['buy'])+" bis "+price_text(record['sell']))
                st.caption("Referenzstand: "+stamp(record.get('time'))+" · Referenz ist kein Handelsangebot.")
            for offer in (deal.purchase,deal.resale):
                if offer.details:st.text(offer.source+": "+offer.details)


def render_quick_scan(token,browser,open_offer,current=None):
    st.write("Finde Itempaare: günstig kaufen und ein höheres Ankaufangebot zum Weiterverkaufen öffnen.")
    st.caption("Es zählen echte Angebote derselben Itemvariante mit bestätigtem Bestand und Ankaufkapazität. Ein Referenzpreis allein zählt nicht als Käufer.")
    with st.container(border=True):
        a,b,c=st.columns(3)
        budget=a.number_input("Budget in Keys",min_value=0.1,max_value=100000.0,value=10.0,step=1.0,key="profit_budget")
        minimum=b.number_input("Mindestgewinn pro Stück (Ref)",min_value=0.0,max_value=100000.0,value=1.0,step=.11,key="profit_min")
        buffer=c.number_input("Puffer pro Stück (Ref)",min_value=0.0,max_value=10000.0,value=.22,step=.11,key="profit_buffer")
        a,b,c=st.columns(3)
        category=a.selectbox("Kategorie",list(CATEGORIES),key="profit_category")
        roi=b.number_input("Mindestspanne (%)",min_value=0.0,max_value=10000.0,value=.5,step=.5,key="profit_roi")
        age=c.selectbox("Angebotsalter höchstens",[24,72,168],index=1,format_func=lambda n:f"{n} Stunden",key="profit_age")
        limit=st.select_slider("Items pro Durchlauf",options=[5,10,20,30,50,100],value=20,key="profit_limit")
        custom=st.text_area("Bestimmte Items zusätzlich prüfen (optional)",placeholder="Vollständiger englischer Variantenname, ein Item pro Zeile",max_chars=2000,key="profit_custom")
        a,b=st.columns(2)
        start=a.button("Profit-Chancen suchen",type="primary",width="stretch")
        more=b.button("Nächste Items prüfen",width="stretch",disabled="profit_scan" not in st.session_state)
    minutes=max(1,round(limit*3/60))
    st.caption(f"Schonender Scan: Pro Marktplatz wird höchstens alle 1,5–3 Sekunden etwas abgerufen, gleiche Seiten kommen kurz aus dem Zwischenspeicher, "
               f"und bei einem Limit pausiert der Scan automatisch. {limit} Items dauern deshalb etwa {minutes} Min.")
    signature=(budget,minimum,buffer,category,roi,age,custom)
    if start or more:
        try:
            with st.spinner("Itemkatalog und aktueller Key-Kurs werden geladen …"):
                key=reference_price("5021;6")
                bid,ask=key_rates(key)
                records=reference_catalog()
                settings=ScanSettings(Decimal(str(budget))*ask,Decimal(metal_to_scrap(minimum)),
                                      Decimal(metal_to_scrap(buffer)),Decimal(str(roi)),age)
                pool=candidate_items(records,category,settings.budget_scrap,ask,current)
                requested=[line.strip() for line in custom.splitlines() if line.strip()][:10]
                by_name={r["name"].casefold():r for r in records if r.get("name")}
                extras=[]
                for name in requested:
                    entry=by_name.get(name.casefold())
                    if entry:extras.append(entry)
                    else:st.warning(f"Keine eindeutige Variante im Katalog: {name}")
                ids={r['sku'] for r in extras}
                pool=extras+[r for r in pool if r['sku'] not in ids]
            old=st.session_state.get("profit_scan",{})
            offset=old.get("next",0) if more and old.get("signature")==signature else 0
            if offset>=len(pool):offset=0
            batch=pool[offset:offset+limit]
            if not batch:
                st.info("Keine passenden Kandidaten im Katalog. Budget oder Kategorie ändern.")
                return
            bar=st.progress(0,text="Angebote werden marktübergreifend geprüft …")
            deals,coverage=scan_items(batch,settings,bid,ask,token,browser,
                progress=lambda done,total,name:bar.progress(done/total,text=f"{done}/{total} · {name}"))
            bar.empty()
            # If the scan stopped early (sites limiting us), continue after the last item done.
            done={c["SKU"] for c in coverage}
            processed=0
            for row in batch:
                if row["sku"] not in done:break
                processed+=1
            st.session_state.profit_scan={"signature":signature,"settings":settings,"deals":deals,
                "coverage":coverage,"next":offset+processed,"pool":len(pool),"checked":time.time(),
                "key":key,"start":offset,"budget":budget,"stopped":processed<len(batch)}
            notify.queue("paused" if processed<len(batch) else "done")
            st.rerun()
        except (MarketError,ValueError,KeyError) as exc:
            st.error(f"Der Scan konnte nicht abgeschlossen werden: {exc}")
            return
    scan=st.session_state.get("profit_scan")
    if not scan:
        st.info("Starte einen Scan. Du brauchst dafür kein Itembild; der Scanner wählt Kandidaten aus dem TF2-Preiskatalog.")
        return
    if scan["signature"]!=signature:
        st.info("Die Filter wurden geändert. Starte einen neuen Scan für Ergebnisse mit diesen Einstellungen.")
        return
    if scan.get("stopped"):
        st.warning("Der Scan wurde vorzeitig angehalten, weil die Marktplätze Anfragen begrenzt haben. "
                   "Es werden bewusst keine weiteren Anfragen gesendet, damit du nicht gesperrt wirst. "
                   "Warte die Pause ab und setze danach mit „Nächste Items prüfen“ fort.")
    a,b,c=st.columns(3)
    a.metric("Gefundene Angebotspaare",len(scan["deals"]))
    b.metric("Geprüfte Items",len(scan["coverage"]))
    c.metric("Kandidaten im Filter",scan["pool"])
    st.caption(f"Kandidaten {scan['start']+1}–{scan['next']} geprüft · Scan vom {stamp(scan['checked'])}. Mit „Nächste Items prüfen“ geht es im Katalog weiter.")
    st.caption("Gewinnspanne nach dem eingestellten Puffer und nötiger Key-Umrechnung. Keine Gewinnzusage: Preis, Bestand und Ankauf können sich ändern; den tatsächlichen Tausch bestätigst du auf der Originalseite.")
    if not scan["deals"]:
        st.info("In diesem Durchlauf wurde kein passendes profitables Angebotspaar gefunden. Weitere Items prüfen oder Filter anpassen.")
    for index,deal in enumerate(scan["deals"]):
        deal_card(deal,scan["settings"],f"{index}_{scan['checked']}",token,browser,open_offer)
    with st.expander("Geprüfte Items und Quellen"):
        st.dataframe(scan["coverage"],hide_index=True,width="stretch")
