import testenv  # noqa: F401  (must stay first: isolates the key store)
import io
import unittest
import wave
from pathlib import Path

from streamlit.testing.v1 import AppTest

import notify

APP = str(Path(__file__).with_name("app.py"))


def chimes(app):
    """Sound players on the page (hidden <audio autoplay> elements)."""
    return [e for e in app.get("html") if "<audio" in str(e.proto.body)]


class NotifyTests(unittest.TestCase):
    def test_generated_tones_are_valid_wav_files_of_sensible_length(self):
        for kind in notify.TONES:
            with wave.open(io.BytesIO(notify.chime_wav(kind))) as w:
                seconds = w.getnframes() / w.getframerate()
                self.assertEqual((w.getnchannels(), w.getsampwidth()), (1, 2))
                self.assertTrue(0.8 < seconds < 1.6, seconds)
        self.assertNotEqual(notify.chime_wav("done"), notify.chime_wav("paused"))

    def test_sound_plays_once_after_a_finished_scan(self):
        app = AppTest.from_file(APP, default_timeout=20).run()
        self.assertEqual(len(chimes(app)), 0)
        app.session_state[notify.PENDING] = "done"
        app.run()
        self.assertFalse(app.exception)
        self.assertEqual(len(chimes(app)), 1)
        self.assertNotIn(notify.PENDING, app.session_state)
        app.run()  # any later rerun (sorting, filters) stays silent
        self.assertEqual(len(chimes(app)), 0)

    def test_sound_can_be_switched_off(self):
        def script():
            import streamlit as st
            import notify
            notify.queue("done")
            st.write("queued:" + str(st.session_state.get("notify_pending")))

        on = AppTest.from_function(script).run()
        self.assertEqual(on.markdown[0].value, "queued:done")
        off = AppTest.from_function(script)
        off.session_state["sound_on"] = False
        off.run()
        self.assertEqual(off.markdown[0].value, "queued:None")

    def test_test_button_queues_the_sound(self):
        app = AppTest.from_file(APP, default_timeout=20).run()
        next(b for b in app.button if b.label == "Ton testen").click().run()
        self.assertEqual(len(chimes(app)), 1)


if __name__ == "__main__":
    unittest.main()
