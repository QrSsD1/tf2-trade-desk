"""Open a market page as a new tab of the browser the user is already in.

The page runs in the user's own browser, so the tab is opened from there (a tiny inline component calls
``window.open``) instead of starting a separate browser window from Python. Only the markets the app knows
and Steam trade links are opened, whatever address is handed in.
"""
import re
from urllib.parse import urlparse
import uuid

import streamlit as st

from trading_browser import allowed_url

MODES = {"tab": "Neuer Tab in diesem Browser", "window": "Handelsbrowser (eigenes Fenster)"}
STEAM_INVENTORY = "Steam-Inventar"

JS = """
export default function (component) {
  const { data } = component
  if (!data || typeof data.url !== "string" || !data.url.startsWith("https://") || !data.nonce) return
  // A rerun runs this again: every request is opened once.
  const seen = (window.__tf2OpenedTabs = window.__tf2OpenedTabs || new Set())
  if (seen.has(data.nonce)) return
  seen.add(data.nonce)
  const tab = window.open(data.url, "_blank")
  if (tab) { try { tab.opener = null } catch (e) { /* cross-origin: fine */ } }
}
"""

_OPEN = st.components.v2.component("open_tab", html="<span></span>", js=JS)


def opening_mode():
    mode = st.session_state.get("open_mode", "tab")
    return mode if mode in MODES else "tab"


def allowed_target(site, url):
    """True for the pages of a known market (or its Steam trade link) and a Steam inventory page."""
    if site == STEAM_INVENTORY:
        parsed = urlparse(url)
        return (parsed.scheme == "https" and parsed.hostname == "steamcommunity.com" and not parsed.username
                and not parsed.password and bool(re.fullmatch(r"/profiles/7656119\d{10}/inventory/?", parsed.path)))
    return allowed_url(site, url)


def open_in_tab(site, url):
    """Open ``url`` in a new tab of the current browser. Returns False (and says why) for a refused address."""
    if not allowed_target(site, url):
        st.error("Diese Adresse wird aus Sicherheitsgründen nicht geöffnet.")
        return False
    count = st.session_state["_open_tab_count"] = st.session_state.get("_open_tab_count", 0) + 1
    with st.container(key=f"opentab_{count}"):  # hidden by assets/desk.css; the script still runs
        _OPEN(key=f"opentab_component_{count}", data={"url": url, "nonce": uuid.uuid4().hex})
    st.success(f"{site}: in einem neuen Tab geöffnet. Prüfe dort Item, Preis und Menge, den Tausch bestätigst du selbst.")
    # Browsers block tabs that are opened too long after the click; this link always works.
    st.link_button("Hat sich kein Tab geöffnet? Hier klicken", url, key=f"opentab_link_{count}")
    return True
