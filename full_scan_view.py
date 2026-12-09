"""UI of the whole-catalog scan. The scan itself runs in scan_job.py, in the background."""
from decimal import Decimal
import hashlib

import streamlit as st

import notify
import profit_view
import scan_job
import throttle
from market import MarketError, metal_to_scrap, price_text
from profit_scanner import CATEGORIES, ScanSettings, key_rates
from scan_job import ScanJob

LIMITS = {"100 Items": 100, "250 Items": 250, "500 Items": 500, "1.000 Items": 1000,
          "2.500 Items": 2500, "Alle passenden Items": None}
SORTS = {"Gewinn pro Stück": lambda d: (d.profit_scrap, d.roi),
         "Spanne in %": lambda d: (d.roi, d.profit_scrap),
         "Gewinn bei Höchstmenge": lambda d: (d.profit_scrap * d.max_quantity, d.roi)}
CARDS = 10


def deal_rows(deals):
    ref_text = profit_view.ref_text
    return [{"Item": d.name, "Kaufen bei": d.purchase.source, "Kaufpreis": price_text(d.purchase.price),
             "Verkaufen bei": d.resale.source, "Verkaufspreis": price_text(d.resale.price),
             "Gewinn pro Stück": ref_text(d.profit_scrap), "Spanne %": round(float(d.roi), 1),
             "Höchstmenge": d.max_quantity, "Gewinn bei Höchstmenge": ref_text(d.profit_scrap * d.max_quantity)}
            for d in deals]


def start_scan(budget, minimum, buffer, category, roi, age, days, limit, token, browser):
    """Load key rate and catalog, pick the items and start the background job. Returns False on a problem."""
    try:
        with st.spinner("Itemkatalog und aktueller Key-Kurs werden geladen …"):
            bid, ask = key_rates(profit_view.reference_price("5021;6"))
            records = profit_view.reference_catalog()
            settings = ScanSettings(Decimal(str(budget)) * ask, Decimal(metal_to_scrap(minimum)),
                                    Decimal(metal_to_scrap(buffer)), Decimal(str(roi)), age)
            pool = scan_job.full_pool(records, category, settings.budget_scrap, ask,
                                      settings.min_profit_scrap, max_ref_days=days)
        total = len(pool)
        if limit:
            pool = pool[:limit]
        if not pool:
            st.info("Im Katalog gibt es dafür keine passenden Items. Budget, Kategorie oder Preisalter ändern.")
            return False
        scan_job.begin(ScanJob(pool, settings, bid, ask, token, browser))
        st.session_state.full_scan_live = True
        st.session_state.full_scan_pool = total
        return True
    except (MarketError, ValueError, KeyError) as exc:
        st.error(f"Der Scan konnte nicht gestartet werden: {exc}")
        return False


def render_full_scan(token, browser, open_offer):
    st.write("Der Scanner geht den TF2-Katalog durch, prüft jedes Item bei allen Marktplätzen und zeigt dir die besten "
             "Paare: dort günstig kaufen, woanders teurer verkaufen. Die Ergebnisse erscheinen schon während er läuft.")
    st.caption("Es zählen nur echte Angebote derselben Variante mit bestätigtem Bestand. Der Katalogpreis (backpack.tf) wählt nur aus, "
               "welche Items sich lohnen könnten; er ist nie der Käufer oder Verkäufer.")
    job = scan_job.current()
    running = job is not None and job.active()
    with st.container(border=True):
        a, b, c = st.columns(3)
        budget = a.number_input("Budget in Keys", min_value=0.1, max_value=100000.0, value=10.0, step=1.0, key="full_budget")
        minimum = b.number_input("Mindestgewinn pro Stück (Ref)", min_value=0.0, max_value=100000.0, value=1.0, step=.11, key="full_min")
        buffer = c.number_input("Puffer pro Stück (Ref)", min_value=0.0, max_value=10000.0, value=.22, step=.11, key="full_buffer")
        a, b, c = st.columns(3)
        category = a.selectbox("Kategorie", list(CATEGORIES), key="full_category")
        roi = b.number_input("Mindestspanne (%)", min_value=0.0, max_value=10000.0, value=.5, step=.5, key="full_roi")
        age = c.selectbox("Angebotsalter höchstens", [24, 72, 168], index=1, format_func=lambda n: f"{n} Stunden", key="full_age")
        a, b = st.columns(2)
        days = a.selectbox("Katalogpreis höchstens so alt", [7, 30, 90], index=1, format_func=lambda n: f"{n} Tage", key="full_days",
                           help="Items, deren Preis länger nicht aktualisiert wurde, werden kaum gehandelt und übersprungen.")
        limit_name = b.selectbox("Wie viele Items durchsuchen", list(LIMITS), index=2, key="full_limit")
        start = st.button("Neu starten" if running else "Alle Items durchsuchen", type="primary", width="stretch", key="full_start")
    limit = LIMITS[limit_name]
    if limit:
        duration = f"{limit:,}".replace(",", ".") + f" Items dauern etwa {scan_job.duration_text(limit)}"
    else:
        duration = "Alle passenden Items sind oft Zehntausende und dauern Stunden bis Tage; du kannst jederzeit anhalten."
    st.caption("Schonend und im Hintergrund: Pro Marktplatz höchstens alle 1,5–3 Sekunden eine Abfrage; bei einem Limit wartet der Scan "
               f"von selbst und macht danach weiter. Die Items kommen nach Aktualität des Katalogpreises dran, die gehandelten zuerst. {duration}")
    if start and start_scan(budget, minimum, buffer, category, roi, age, days, limit, token, browser):
        st.rerun()
    job = scan_job.current()
    if job is None:
        st.info("Starte den Scan. Er braucht kein Itembild und läuft von selbst durch den Katalog.")
        return
    panel = st.fragment(run_every=3 if job.active() else None)(live_scan)
    panel(job, token, browser, open_offer)


def live_scan(job, token, browser, open_offer):
    snap = job.snapshot()
    status = snap["status"]
    if status in ("running", "waiting"):
        st.session_state.full_scan_live = True
    elif st.session_state.get("full_scan_live"):
        # The scan just ended: one full page run plays the sound and stops the polling.
        st.session_state.full_scan_live = False
        notify.queue("done" if status == "done" else "paused")
        st.rerun()
    done, total = snap["done"], snap["total"]
    if status in ("running", "waiting"):
        current = f" · gerade: {snap['current']}" if snap["current"] else ""
        st.progress(done / total if total else 0, text=f"{done} von {total} Items geprüft{current}")
        if status == "waiting":
            st.warning(f"Alle Marktplätze begrenzen gerade Anfragen. Der Scan wartet bis etwa {throttle.until_text(snap['wait_until'])} Uhr "
                       "und macht dann von selbst weiter. In der Zeit wird nichts gesendet.")
        else:
            st.caption(f"Noch etwa {max(1, round(snap['eta_seconds'] / 60))} Min.")
        if st.button("Scan anhalten", key="full_stop"):
            job.stop()
            st.rerun()
    elif status == "done":
        st.success(f"Fertig: alle {total} ausgewählten Items wurden geprüft.")
    elif status in ("stopped", "error"):
        if status == "error":
            st.error(f"Der Scan ist abgebrochen: {snap['message']}")
        else:
            st.info(f"Angehalten nach {done} von {total} Items. Alles bisher Gefundene bleibt stehen.")
        if st.button("Fortsetzen", key="full_resume", type="primary"):
            job.start()
            st.rerun()
    deals = snap["deals"]
    a, b, c = st.columns(3)
    a.metric("Gefundene Chancen", len(deals))
    b.metric("Geprüfte Items", done)
    c.metric("Passende Items im Katalog", st.session_state.get("full_scan_pool", total))
    if not deals:
        if status in ("done", "stopped"):
            st.info("Bisher wurde kein profitables Paar gefunden. Mindestgewinn senken, Budget erhöhen oder mehr Items durchsuchen.")
        else:
            st.caption("Noch nichts gefunden. Neue Treffer erscheinen hier von selbst.")
    else:
        sort = st.selectbox("Sortieren nach", list(SORTS), key="full_sort")
        deals = sorted(deals, key=SORTS[sort], reverse=True)
        st.caption("Gewinn nach dem eingestellten Puffer und nötiger Key-Umrechnung. Keine Gewinnzusage: Preise und Bestand ändern sich; "
                   "den tatsächlichen Tausch bestätigst du auf der Originalseite.")
        st.dataframe(deal_rows(deals), hide_index=True, width="stretch")
        st.markdown(f"**Die besten {min(CARDS, len(deals))} Paare mit Aktionen**")
        for deal in deals[:CARDS]:
            # The key follows the pair, not its position: the list changes while the scan runs.
            key = hashlib.md5(scan_job.deal_id(deal).encode()).hexdigest()[:12]
            profit_view.deal_card(deal, job.settings, key, token, browser, open_offer)
    with st.expander("Geprüfte Items und Quellen"):
        st.dataframe(snap["coverage"], hide_index=True, width="stretch")
