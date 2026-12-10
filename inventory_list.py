"""The whole inventory as one list: look at every item, tick the ones you care about, then check selling
chances or compare buy and sell prices. The logic is kept free of Streamlit so it can be tested directly."""
from dataclasses import replace
from decimal import Decimal

import pandas as pd
import streamlit as st

from profit_scanner import weapon_tier

KINDS = ("Alle", "Handelbar", "Nicht handelbar", "Unusuals", "Killstreak-Waffen", "Manuell prüfen")
SORTS = ("Reihenfolge im Inventar", "Wert pro Stück (hoch zuerst)", "Gesamtwert (hoch zuerst)", "Name A–Z", "Anzahl (viel zuerst)")
VIEWS = ("Bilder", "Tabelle")
SELECT = "Auswählen"
MAX_COMPARE = 15
MAX_PANEL = 40


def item_key(item):
    """Stable, unique key per inventory row. One SKU can fill several rows (e.g. the same killstreak
    weapon with different sheens); the first asset id tells them apart."""
    return f"{item.sku or item.name}_{item.asset_ids[0] if item.asset_ids else ''}"


def item_status(item):
    if not item.tradable:
        return item.reason or "Nicht handelbar"
    if not item.sku:
        return "Nicht zugeordnet: " + item.reason if item.reason else "Nicht zugeordnet"
    if item.reason:
        return "Manuell prüfen"
    return "Handelbar · Sheen/Killstreaker beachten" if item.notes else "Handelbar"


def comparable(item):
    """True when the sale check can price this row: exact variant, tradable, no price-changing extras."""
    return bool(item.sku and item.tradable and not item.reason)


def matches(item, text="", kind="Alle"):
    text = (text or "").strip().casefold()
    if text and text not in f"{item.name} {item.sku or ''} {' '.join(item.notes)}".casefold():
        return False
    quality = item.sku.split(";")[1] if item.sku and ";" in item.sku else ""
    return {
        "Alle": True,
        "Handelbar": item.tradable,
        "Nicht handelbar": not item.tradable,
        "Unusuals": quality == "5",
        "Killstreak-Waffen": bool(item.sku) and weapon_tier(item.sku) is not None,
        "Manuell prüfen": item.tradable and (not item.sku or bool(item.reason)),
    }.get(kind, True)


def unit_value(item, values):
    return (values or {}).get(item.sku) if item.sku else None


def total_value(items, values):
    """Estimated value (scrap) of the tradable items that have a price estimate, and how many have none."""
    total, unpriced = Decimal(0), 0
    for item in items:
        if not item.tradable:
            continue
        value = unit_value(item, values)
        if value is None:
            unpriced += item.quantity
        else:
            total += Decimal(value) * item.quantity
    return total, unpriced


def sort_items(items, mode, values):
    """Stable sort; items without a price estimate go last when sorting by value."""
    def worth(item, pieces):
        value = unit_value(item, values)
        return -(float(value) * (item.quantity if pieces else 1)) if value is not None else float("inf")
    if mode == SORTS[1]:
        return sorted(items, key=lambda i: worth(i, False))
    if mode == SORTS[2]:
        return sorted(items, key=lambda i: worth(i, True))
    if mode == SORTS[3]:
        return sorted(items, key=lambda i: i.name.casefold())
    if mode == SORTS[4]:
        return sorted(items, key=lambda i: -i.quantity)
    return list(items)


def frame(items, selected, values):
    """Table rows in the order of ``items``; the first column is the tick box."""
    rows = []
    for item in items:
        value = unit_value(item, values)
        rows.append({
            SELECT: item_key(item) in selected,
            "Item": item.name,
            "Anzahl": item.quantity,
            "Status": item_status(item),
            "Marktwert pro Stück (Ref)": None if value is None else round(float(value) / 9, 2),
            "Gesamtwert (Ref)": None if value is None else round(float(value) * item.quantity / 9, 2),
            "Zusatzmerkmale": "; ".join(item.notes),
            "SKU": item.sku or "",
        })
    return pd.DataFrame(rows, columns=[SELECT, "Item", "Anzahl", "Status", "Marktwert pro Stück (Ref)",
                                       "Gesamtwert (Ref)", "Zusatzmerkmale", "SKU"])


def sync_selection(selected, displayed_keys, checked_keys):
    """New selection: what is ticked among the shown rows, plus what was selected in rows hidden by a filter."""
    return (set(selected) - set(displayed_keys)) | set(checked_keys)


def chosen(items, selected):
    return [item for item in items if item_key(item) in selected]


def sale_total(results, rate):
    """Scrap you would get for the checked amounts: each stack is split over the buyers, highest bid first,
    and only what the buyers confirm counts."""
    from inventory_sales import allocate_bids
    from market import total_scrap
    total = Decimal(0)
    for result in results:
        bids, item = getattr(result, "bids", ()), getattr(result, "item", None)
        if bids and item is not None:
            lines, _ = allocate_bids(bids, item.quantity)
            total += sum((total_scrap(offer.price, rate) * pieces for offer, pieces in lines), Decimal(0))
        elif result.offer is not None and result.max_quantity:
            total += total_scrap(result.offer.price, rate) * result.max_quantity
    return total


# ---- Streamlit side -------------------------------------------------------------------------
COMPARE_RESET = ("selected_identity", "image_bytes", "traits", "image_digest", "candidates", "ocr",
                 "search_notice", "recognized_name", "image_error")


def compare_item(name, sku, quantity=1, owned=0, key=""):
    """Callback: open the price comparison (cheapest buy, best sell, all markets) for one item.

    ``quantity`` is the amount to compare for, ``owned`` how many the user has (for the Max button there)."""
    for key in COMPARE_RESET:
        st.session_state.pop(key, None)
    item = {"name": name, "sku": sku}
    st.session_state.results = [item]
    st.session_state.variant = item
    st.session_state.input_revision = st.session_state.get("input_revision", 0) + 1
    st.session_state.compare_qty = max(1, min(int(quantity or 1), 1000))
    st.session_state.compare_owned = {"sku": sku, "count": int(owned or 0), "key": key}
    st.session_state.desk_mode = "Preisvergleich"


# ---- how many pieces of a selected stack should be sold -------------------------------------
def qty_widget_key(item):
    return f"inv_qty_{item_key(item)}"


def chosen_quantity(item):
    """Pieces of this row to sell or compare: what the user chose, at least 1 and at most what is owned."""
    try:
        value = int(st.session_state.get("inv_qty", {}).get(item_key(item), 1))
    except (TypeError, ValueError):
        value = 1
    return max(1, min(value, item.quantity))


def with_quantity(items):
    """Copies of the rows holding only the chosen pieces (and the first asset ids of that many)."""
    result = []
    for item in items:
        qty = chosen_quantity(item)
        result.append(replace(item, quantity=qty, asset_ids=item.asset_ids[:qty]))
    return result


def _remember(item_key_, widget_key):
    store = dict(st.session_state.get("inv_qty", {}))
    try:
        store[item_key_] = int(st.session_state[widget_key])
    except (KeyError, TypeError, ValueError):
        return
    st.session_state.inv_qty = store


def set_quantities(items, mode):
    """Callback: ``mode`` "max" sets every row to all owned pieces, "one" to a single piece."""
    store = dict(st.session_state.get("inv_qty", {}))
    for item in items:
        store[item_key(item)] = item.quantity if mode == "max" else 1
        st.session_state[qty_widget_key(item)] = store[item_key(item)]
    st.session_state.inv_qty = store


def render_selected(selection, values, rate, fair_text):
    """Per selected item: how many pieces (number box and a Max button) and a button for the price comparison."""
    if not selection:
        st.caption("Hake oben Items an. Hier legst du dann pro Item die Stückzahl fest (mit dem Knopf Max nimmst du alle) "
                   "und kannst die Preise zum Kaufen und Verkaufen vergleichen.")
        return
    a, b, c = st.columns([1, 1, 2])
    a.button("Alle auf Max", on_click=set_quantities, args=(selection, "max"), key="inv_all_max",
             help="Setzt bei allen ausgewählten Items die Stückzahl auf alles, was du davon hast.")
    b.button("Alle auf 1", on_click=set_quantities, args=(selection, "one"), key="inv_all_one")
    c.caption("Die gewählte Menge gilt für die Verkaufsprüfung und den Preisvergleich.")
    for item in selection[:MAX_PANEL]:
        wkey = qty_widget_key(item)
        st.session_state.setdefault(wkey, chosen_quantity(item))
        if not 1 <= int(st.session_state[wkey]) <= item.quantity:
            st.session_state[wkey] = chosen_quantity(item)
        x, y, z, w = st.columns([3, 2, 1, 2], vertical_alignment="center")
        x.write(f"**{item.name}**")
        x.caption(f"{item.quantity} im Inventar · {item_status(item)}")
        y.number_input(f"Stückzahl {item.name}", min_value=1, max_value=max(item.quantity, 1), step=1, key=wkey,
                       label_visibility="collapsed", on_change=_remember, args=(item_key(item), wkey), persist_state="session")
        z.button("Max", key=f"inv_max_{item_key(item)}", on_click=set_quantities, args=([item], "max"),
                 disabled=item.quantity <= 1, help=f"Alle {item.quantity} Stück", width="stretch")
        if item.sku:
            qty = chosen_quantity(item)
            w.button("Preise vergleichen", key=f"inventory_cmp_{item_key(item)}", on_click=compare_item,
                     args=(item.name, item.sku, qty, item.quantity, item_key(item)), width="stretch")
    if len(selection) > MAX_PANEL:
        st.caption(f"Es werden {MAX_PANEL} von {len(selection)} gezeigt; die übrigen zählen mit einem Stück. "
                   "„Alle auf Max“ gilt für alle ausgewählten.")


def select_keys(keys):
    st.session_state.inv_selected = set(st.session_state.get("inv_selected", set())) | set(keys)
    st.session_state.inv_rev = st.session_state.get("inv_rev", 0) + 1


def clear_selection():
    st.session_state.inv_selected = set()
    st.session_state.inv_rev = st.session_state.get("inv_rev", 0) + 1


# ---- stepping through the selection while comparing prices --------------------------------
def selected_with_sku():
    """The selected rows that have a variant code, in inventory order."""
    inventory = st.session_state.get("loaded_inventory")
    selected = st.session_state.get("inv_selected") or set()
    return [i for i in inventory.items if item_key(i) in selected and i.sku] if inventory is not None else []


def back_to_inventory():
    st.session_state.desk_mode = "Mein Inventar"


def compare_step(delta):
    """Callback: compare the previous/next item of the selection (with its chosen amount)."""
    items = selected_with_sku()
    owned = st.session_state.get("compare_owned") or {}
    if not items:
        return
    keys = [item_key(i) for i in items]
    variant = st.session_state.get("variant") or {}
    if owned.get("key") in keys:
        index = keys.index(owned["key"])
    else:
        index = next((n for n, i in enumerate(items) if i.sku == variant.get("sku")), 0)
    target = items[(index + delta) % len(items)]
    compare_item(target.name, target.sku, chosen_quantity(target), target.quantity, item_key(target))


def render_compare_nav():
    """In the price comparison of an item taken from the inventory: back button and previous/next of the selection."""
    owned = st.session_state.get("compare_owned") or {}
    if not owned:
        return
    items = selected_with_sku()
    keys = [item_key(i) for i in items]
    variant = st.session_state.get("variant") or {}
    index = keys.index(owned["key"]) if owned.get("key") in keys else next(
        (n for n, i in enumerate(items) if i.sku == variant.get("sku")), None)
    with st.container(border=True, key="compare_nav"):
        a, b, c, d = st.columns([2, 1.2, 1.2, 2.4], vertical_alignment="center")
        a.button("← Zurück zum Inventar", on_click=back_to_inventory, key="nav_back",
                 help="Deine Auswahl und die Mengen bleiben erhalten.")
        if index is None:
            d.caption("Dieses Item gehört nicht zu deiner aktuellen Auswahl.")
            return
        b.button("◀ Voriges Item", on_click=compare_step, args=(-1,), key="nav_prev", disabled=len(items) < 2, width="stretch")
        c.button("Nächstes Item ▶", on_click=compare_step, args=(1,), key="nav_next", disabled=len(items) < 2, width="stretch")
        d.caption(f"Aus deiner Auswahl: Item {index + 1} von {len(items)}")


def render_item_list(inventory, info, fair_text):
    """Show every item (picture grid like the TF2 backpack, or a table) and let the user select.
    Returns the selected InventoryItems (all rows, also those hidden by a filter)."""
    from inventory_grid import fallback_icon, icon_url, inventory_grid, tile
    values, rate = (info or {}).get("values", {}), (info or {}).get("rate")
    st.subheader("Alle meine Items")
    a, b, c = st.columns([2, 1, 1], vertical_alignment="bottom")
    text = a.text_input("Item suchen", key="inv_text", placeholder="Name, SKU oder Merkmal", persist_state="session")
    kind = b.selectbox("Zeigen", KINDS, key="inv_kind", persist_state="session")
    sort = c.selectbox("Sortieren", SORTS, key="inv_sort", persist_state="session")
    view = st.segmented_control("Ansicht", VIEWS, default=VIEWS[0], key="inv_view", label_visibility="collapsed", persist_state="session") or VIEWS[0]
    shown = sort_items([item for item in inventory.items if matches(item, text, kind)], sort, values)
    keys = [item_key(item) for item in shown]
    st.session_state.inv_valid_keys = {item_key(item) for item in inventory.items}

    selected = set(st.session_state.get("inv_selected", set()))
    revision = st.session_state.get("inv_rev", 0)
    signature = (revision, text.strip().casefold(), kind, sort)
    # Coming back from another area the table is built anew: its tick boxes must start from the selection,
    # not from an older snapshot (that would silently drop what was selected since).
    remounted = not st.session_state.get("inv_list_live", False)
    st.session_state.inv_list_live = True
    if st.session_state.get("inv_signature") != signature or remounted:
        # A new view (filter or button): the table's tick boxes start from the current selection.
        st.session_state.inv_base = set(selected)
        st.session_state.inv_signature = signature
    base = st.session_state.get("inv_base", set())

    d, e, f = st.columns([1, 1, 2], vertical_alignment="bottom")
    d.button("Alle angezeigten auswählen", on_click=select_keys, args=(keys,), disabled=not shown, key="inv_select_shown")
    e.button("Auswahl leeren", on_click=clear_selection, disabled=not selected, key="inv_clear")
    total, unpriced = total_value(shown, values)
    f.caption(f"{len(shown)} von {len(inventory.items)} Varianten angezeigt"
              + (f" · Marktwert der angezeigten: ≈ {fair_text(total, rate)}" if rate and total else "")
              + (f" · {unpriced} Stück ohne Preisschätzung" if unpriced else ""))
    if not shown:
        st.info("Kein Item passt zur Suche.")
        return chosen(inventory.items, selected)

    if view == "Bilder":
        tiles = []
        for item, key in zip(shown, keys):
            value = unit_value(item, values)
            tiles.append(tile(item, key, item_status(item),
                              f"Marktwert ≈ {fair_text(Decimal(value), rate)} pro Stück" if value is not None and rate else "",
                              "" if icon_url(item.icon) else fallback_icon(item)))
        inventory_grid(tiles, selected)
        return chosen(inventory.items, set(st.session_state.get("inv_selected", set())))

    st.caption("Hake die Items an, die dich interessieren. Mit der Auswahl kannst du unten die Verkaufschancen prüfen "
               "oder die Preise zum Kaufen und Verkaufen vergleichen. Die Spalten lassen sich per Klick auf die Überschrift sortieren; "
               "das Suchsymbol über der Tabelle sucht darin.")
    table = frame(shown, base, values)
    edited = st.data_editor(
        table, key="inv_editor_" + "_".join(map(str, signature)), hide_index=True, num_rows="fixed",
        disabled=[col for col in table.columns if col != SELECT], width="stretch",
        height=min(36 * (len(table) + 1) + 4, 480),
        column_config={
            SELECT: st.column_config.CheckboxColumn("Auswählen", help="Anhaken, um das Item in die Auswahl zu nehmen."),
            "Anzahl": st.column_config.NumberColumn(format="%d"),
            "Marktwert pro Stück (Ref)": st.column_config.NumberColumn(format="%.2f"),
            "Gesamtwert (Ref)": st.column_config.NumberColumn(format="%.2f"),
        })
    checked = {keys[i] for i, flag in enumerate(edited[SELECT].tolist()) if flag}
    selected = sync_selection(selected, keys, checked)
    st.session_state.inv_selected = selected
    return chosen(inventory.items, selected)
