"""Sound when a long scan is finished. The tones are generated in code, no audio file is needed."""
import base64
from functools import lru_cache
from io import BytesIO
import math
import struct
import wave

import streamlit as st

RATE = 22050
# kind -> notes as (frequency in Hz, seconds)
TONES = {
    "done": ((880.0, 0.28), (1318.5, 0.28), (1760.0, 0.55)),    # rising: finished
    "paused": ((660.0, 0.30), (495.0, 0.30), (330.0, 0.55)),    # falling: stopped early
}
PENDING = "notify_pending"


@lru_cache(maxsize=4)
def chime_wav(kind="done"):
    """Mono 16-bit WAV with soft attack and decay for each note."""
    frames = []
    for frequency, length in TONES[kind]:
        count = int(RATE * length)
        for i in range(count):
            t = i / RATE
            attack = min(1.0, i / (RATE * 0.01))
            decay = math.exp(-5.0 * t / length)
            tone = math.sin(2 * math.pi * frequency * t) + 0.25 * math.sin(2 * math.pi * 2 * frequency * t)
            frames.append(int(32767 * 0.35 * attack * decay * tone))
    buffer = BytesIO()
    with wave.open(buffer, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(RATE)
        out.writeframes(struct.pack("<" + "h" * len(frames), *frames))
    return buffer.getvalue()


def enabled():
    return bool(st.session_state.get("sound_on", True))


def queue(kind="done"):
    """Call when a scan ends; the sound plays in the next run of the page."""
    if enabled():
        st.session_state[PENDING] = kind


def player_html(kind):
    """Invisible player: no controls, no text, starts by itself."""
    data = base64.b64encode(chime_wav(kind)).decode("ascii")
    return f'<audio autoplay style="display:none" src="data:audio/wav;base64,{data}"></audio>'


def play_pending():
    """Play the sound once, unseen. Later reruns (sorting, filters) stay silent."""
    kind = st.session_state.get(PENDING)
    if PENDING in st.session_state:
        del st.session_state[PENDING]
    if kind not in TONES:
        return
    with st.container(key="chime"):
        st.html(player_html(kind))


def settings_controls():
    st.checkbox("Ton, wenn ein Scan fertig ist", value=True, key="sound_on",
                help="Spielt nach einem langen Scan von selbst einen kurzen Klang, ohne sichtbaren Player. Der Browser muss Ton für diese Seite erlauben.")
    if st.button("Ton testen"):
        st.session_state[PENDING] = "done"
