"""Local visual assets and presentation for the price comparison."""
import base64
from functools import lru_cache
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).parent
PICKS = (
    ("Hut", "Sapped Splitting Headache", "31390;5;u295", "Unusual · Sapped", "d93986d5cb0f3da5763da0d20ee40be6a3486a998a7725b1cd58a91241988d6e"),
    ("Ticket", "Tour of Duty Ticket", "725;6", "MvM · Unique", "fc8b440a8d1f53cd9f6dccb4ac97b29ce6c3aa6f9630d401ad0286ca246e9108"),
    ("Key", "Mann Co. Supply Crate Key", "5021;6", "Handelswährung", "ae37052b5ae3cc5ce051873dae8804da043c2d13aa4729f8629ff4a29968c258"),
)


@lru_cache(maxsize=3)
def icon(digest):
    data = (ROOT / ".cache" / "icons" / (digest + ".png"))
    return "data:image/png;base64," + base64.b64encode(data.read_bytes()).decode() if data.exists() else ""


def style():
    css = (ROOT / "assets" / "desk.css").read_text(encoding="utf-8")
    for label, _, _, _, digest in PICKS:
        css += f'.st-key-pick_{label} button::before {{background-image:url("{icon(digest)}")}}'
    st.html("<style>" + css + "</style>")


def masthead():
    st.html('<div class="brand"><span class="mark" aria-hidden="true">T<span>F</span></span>Trade Desk</div>')


def hero(compact=False):
    cards = "".join(
        f'<div class="slot slot-{i}"><img src="{icon(digest)}" alt=""></div>'
        for i, (_, _, _, _, digest) in enumerate(PICKS)
    )
    size = "hero compact" if compact else "hero"
    st.html(f"""<section class="{size}"><div class="intro"><div class="kicker">TEAM FORTRESS 2</div>
    <h1>Preisvergleich<span>.</span></h1>
    <p>Finde heraus, was dein Item wert ist und wo du es am besten kaufen oder verkaufen kannst.</p></div>
    <div class="inventory" aria-hidden="true">{cards}</div></section>""")
