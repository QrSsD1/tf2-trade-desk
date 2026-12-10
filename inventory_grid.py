"""The inventory as a picture grid like the TF2 backpack: small item images, details when the mouse is over
an item, click to select. An inline Streamlit custom component (v2); all hovering happens in the browser,
only clicks go back to Python. Item text comes from other players too (custom names and descriptions), so the
script only ever writes it with textContent, never as HTML."""
from functools import lru_cache
import re

import streamlit as st

CDN = "https://community.cloudflare.steamstatic.com/economy/image/"
SCHEMA_CDN = "https://media.steampowered.com/apps/440/icons/"
GRID_KEY = "inv_grid"
HINT = ("Fahre mit der Maus über ein Item für alle Details. Klick wählt aus, Umschalt + Klick wählt einen Bereich, "
        "Doppelklick öffnet den Preisvergleich.")
# Name colours of the TF2 qualities (used when Steam sends none).
QUALITY_COLORS = {"6": "FFD700", "11": "CF6A32", "3": "476291", "1": "4D7455", "5": "8650AC", "13": "38F3AB",
                  "14": "AA0000", "15": "FAFAD2", "9": "70B04A", "0": "B2B2B2"}
DEFAULT_COLOR = "B2B2B2"
_HEX = re.compile(r"[0-9A-Fa-f]{6}")

HTML = """
<div class="wrap">
  <div class="hint"></div>
  <div class="grid" role="group" aria-label="Inventar"></div>
  <div class="tip" role="tooltip"></div>
</div>
"""

CSS = """
.wrap { font-family: var(--st-font, sans-serif); color: #ece5da; }
.hint { font-size: 12px; opacity: .75; margin: 0 0 8px; }
.grid {
  display: grid; grid-template-columns: repeat(auto-fill, 68px); gap: 6px; justify-content: start;
  max-height: 580px; overflow: auto; padding: 10px; background: #1d1a17;
  border: 1px solid #4a4239; border-radius: 8px;
}
.tile {
  position: relative; width: 64px; height: 64px; box-sizing: border-box; cursor: pointer; overflow: hidden;
  display: flex; align-items: center; justify-content: center; user-select: none;
  background: linear-gradient(#403931, #2a2521); border: 2px solid var(--c, #b2b2b2); border-radius: 4px;
}
.tile:hover { filter: brightness(1.25); }
.tile img { width: 100%; height: 100%; object-fit: contain; pointer-events: none; }
.tile .ph { font-size: 10px; line-height: 1.1; text-align: center; padding: 2px; opacity: .85; pointer-events: none; word-break: break-word; }
.tile .qty {
  position: absolute; right: 3px; bottom: 1px; font-size: 12px; font-weight: 700; color: #fff; pointer-events: none;
  text-shadow: 0 0 3px #000, 0 0 3px #000, 0 0 3px #000;
}
.tile .chk {
  position: absolute; left: 3px; top: 0; font-size: 14px; font-weight: 700; color: #ffb066; display: none; pointer-events: none;
  text-shadow: 0 0 3px #000, 0 0 3px #000;
}
.tile.sel { outline: 3px solid #ffb066; outline-offset: 1px; box-shadow: 0 0 10px #ffb066; }
.tile.sel .chk { display: block; }
.tile.off { filter: grayscale(.8) brightness(.65); }
.tile.off::after { content: "nicht handelbar"; position: absolute; left: 0; right: 0; top: 0; font-size: 8px; text-align: center;
  background: rgba(0, 0, 0, .6); color: #ddd; pointer-events: none; }
.tip {
  position: fixed; z-index: 99999; display: none; min-width: 210px; max-width: 360px; padding: 10px 12px;
  background: #15120e; border: 1px solid #6b6154; border-radius: 6px; font-size: 13px; line-height: 1.35;
  box-shadow: 0 8px 26px rgba(0, 0, 0, .65); pointer-events: none;
}
.tip .n { font-size: 15px; font-weight: 700; margin-bottom: 2px; }
.tip .m { color: #bdb4a7; }
.tip .d { margin-top: 1px; }
.tip .gap { height: 6px; }
.tip .s { margin-top: 8px; font-size: 11px; opacity: .6; word-break: break-all; }
"""

JS = """
const STATE = new WeakMap()
const COLOR = /^#[0-9A-Fa-f]{6}$/
const SAFE_IMAGES = [
  "https://community.cloudflare.steamstatic.com/economy/image/",
  "https://media.steampowered.com/apps/440/icons/",
]

export default function (component) {
  const { data, parentElement, setTriggerValue } = component
  const grid = parentElement.querySelector(".grid")
  const tip = parentElement.querySelector(".tip")
  const hint = parentElement.querySelector(".hint")
  if (!grid || !tip || !hint) return

  const tiles = (data && data.tiles) || []
  const selected = new Set((data && data.selected) || [])
  const memory = STATE.get(parentElement) || { last: -1, nonce: 0 }
  STATE.set(parentElement, memory)
  hint.textContent = (data && data.hint) || ""

  const colorOf = (value) => (typeof value === "string" && COLOR.test(value) ? value : "#b2b2b2")

  function placeholder(name) {
    const ph = document.createElement("div")
    ph.className = "ph"
    ph.textContent = name
    return ph
  }

  const fragment = document.createDocumentFragment()
  tiles.forEach((t, i) => {
    const el = document.createElement("div")
    el.className = "tile" + (t.tradable ? "" : " off") + (selected.has(t.key) ? " sel" : "")
    el.style.setProperty("--c", colorOf(t.color))
    el.dataset.i = String(i)
    if (typeof t.icon === "string" && SAFE_IMAGES.some((prefix) => t.icon.startsWith(prefix))) {
      const img = document.createElement("img")
      img.alt = ""
      img.loading = "lazy"
      img.referrerPolicy = "no-referrer"
      img.onerror = () => { img.replaceWith(placeholder(t.name)) }
      img.src = t.icon
      el.appendChild(img)
    } else {
      el.appendChild(placeholder(t.name))
    }
    if (t.qty > 1) {
      const qty = document.createElement("span")
      qty.className = "qty"
      qty.textContent = String(t.qty)
      el.appendChild(qty)
    }
    const chk = document.createElement("span")
    chk.className = "chk"
    chk.textContent = "✓"
    el.appendChild(chk)
    fragment.appendChild(el)
  })
  grid.replaceChildren(fragment)

  function line(cls, text, color) {
    const div = document.createElement("div")
    div.className = cls
    div.textContent = text
    if (color) div.style.color = colorOf(color)
    return div
  }

  function show(el) {
    const t = tiles[Number(el.dataset.i)]
    if (!t) return
    tip.replaceChildren()
    tip.appendChild(line("n", t.name, t.color))
    ;(t.meta || []).forEach((m) => tip.appendChild(line("m", m)))
    if ((t.lines || []).length) tip.appendChild(line("gap", ""))
    ;(t.lines || []).forEach((l) => tip.appendChild(line("d", l[0], l[1])))
    if (t.sku) tip.appendChild(line("s", "SKU: " + t.sku))
    tip.style.display = "block"
    const box = el.getBoundingClientRect()
    const w = tip.offsetWidth
    const h = tip.offsetHeight
    let left = box.right + 10
    if (left + w > window.innerWidth - 8) left = Math.max(8, box.left - w - 10)
    let top = box.top
    if (top + h > window.innerHeight - 8) top = Math.max(8, window.innerHeight - h - 8)
    tip.style.left = left + "px"
    tip.style.top = top + "px"
  }
  const hide = () => { tip.style.display = "none" }
  const tileOf = (e) => (e.target && e.target.closest ? e.target.closest(".tile") : null)

  grid.onmouseover = (e) => { const el = tileOf(e); if (el) show(el); else hide() }
  grid.onmouseleave = hide
  grid.onscroll = hide

  function mark(keys, on) {
    grid.querySelectorAll(".tile").forEach((el) => {
      const t = tiles[Number(el.dataset.i)]
      if (t && keys.includes(t.key)) el.classList.toggle("sel", on === null ? !el.classList.contains("sel") : on)
    })
  }

  grid.onclick = (e) => {
    const el = tileOf(e)
    if (!el) return
    const i = Number(el.dataset.i)
    let op = "toggle"
    let keys = [tiles[i].key]
    if (e.shiftKey && memory.last >= 0 && memory.last < tiles.length) {
      const [from, to] = memory.last < i ? [memory.last, i] : [i, memory.last]
      keys = tiles.slice(from, to + 1).map((t) => t.key)
      op = "set"
    }
    mark(keys, op === "set" ? true : null)
    memory.last = i
    memory.nonce += 1
    setTriggerValue("pick", { op, keys, n: memory.nonce })
  }

  grid.ondblclick = (e) => {
    const el = tileOf(e)
    if (!el) return
    memory.nonce += 1
    setTriggerValue("open", { key: tiles[Number(el.dataset.i)].key, n: memory.nonce })
  }

  return hide
}
"""

_GRID = st.components.v2.component("inventory_grid", html=HTML, css=CSS, js=JS)


# ---- data for the component -----------------------------------------------------------------
def icon_url(icon):
    return CDN + icon + "/96fx96f" if icon and re.fullmatch(r"[A-Za-z0-9_\-]{10,400}", icon) else ""


@lru_cache(maxsize=1)
def schema_icons():
    """defindex -> picture of the plain item from Valve's item schema. Used when Steam sent no picture."""
    try:
        from market import catalog
        rows = catalog()
    except Exception:  # noqa: BLE001 - the pictures are optional, the grid works with names
        return {}
    icons = {}
    for row in rows:
        url = str(row.get("image_url") or "").replace("http://", "https://", 1)
        if row.get("defindex") is not None and re.fullmatch(re.escape(SCHEMA_CDN) + r"[A-Za-z0-9_.\-]+\.png", url):
            icons[str(row["defindex"])] = url
    return icons


def fallback_icon(item):
    if not item.sku:
        return ""
    return schema_icons().get(item.sku.split(";")[0], "")


def tile_color(item):
    color = item.color if _HEX.fullmatch(item.color or "") else ""
    if not color and item.sku and ";" in item.sku:
        color = QUALITY_COLORS.get(item.sku.split(";")[1], "")
    return "#" + (color or DEFAULT_COLOR).upper()


def tile(item, key, status, value_text, fallback=""):
    meta = []
    if item.kind:
        meta.append(item.kind)
    meta.append(f"Anzahl: {item.quantity}")
    meta.append(status)
    if value_text:
        meta.append(value_text)
    return {"key": key, "name": item.name, "qty": item.quantity, "icon": icon_url(item.icon) or fallback, "color": tile_color(item),
            "tradable": bool(item.tradable), "sku": item.sku or "", "meta": meta,
            "lines": [[text, ("#" + tint) if tint and _HEX.fullmatch(tint) else ""] for text, tint in item.lines]}


# ---- clicks coming back from the browser ----------------------------------------------------
def apply_pick(selected, op, keys):
    keys = set(keys)
    if op == "set":
        return set(selected) | keys
    if op == "unset":
        return set(selected) - keys
    return set(selected) ^ keys  # toggle


def _trigger(name):
    state = st.session_state.get(GRID_KEY)
    try:
        return state[name]
    except (KeyError, TypeError):
        return getattr(state, name, None)


def read_pick(payload, valid_keys):
    """(op, keys) of a click payload, or None. Only keys of items that exist are accepted."""
    if not isinstance(payload, dict) or payload.get("op") not in ("toggle", "set", "unset"):
        return None
    keys = payload.get("keys")
    if not isinstance(keys, list) or len(keys) > 20000:
        return None
    keys = [k for k in keys if isinstance(k, str) and k in valid_keys]
    return (payload["op"], keys) if keys else None


def on_pick():
    picked = read_pick(_trigger("pick"), st.session_state.get("inv_valid_keys", set()))
    if picked:
        st.session_state.inv_selected = apply_pick(st.session_state.get("inv_selected", set()), *picked)
        st.session_state.inv_rev = st.session_state.get("inv_rev", 0) + 1  # the table view starts from the new selection


def on_open():
    payload = _trigger("open")
    inventory = st.session_state.get("loaded_inventory")
    if not isinstance(payload, dict) or not isinstance(payload.get("key"), str) or inventory is None:
        return
    from inventory_list import chosen_quantity, compare_item, item_key
    item = next((i for i in inventory.items if item_key(i) == payload["key"]), None)
    if item is not None and item.sku:
        compare_item(item.name, item.sku, chosen_quantity(item), item.quantity, item_key(item))


def inventory_grid(tiles, selected):
    return _GRID(key=GRID_KEY, data={"tiles": tiles, "selected": sorted(selected), "hint": HINT},
                 on_pick_change=on_pick, on_open_change=on_open)
