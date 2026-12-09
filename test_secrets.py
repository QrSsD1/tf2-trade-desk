import testenv  # noqa: F401  (must stay first: isolates the key store)
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

import secrets_store


class SecretsStoreTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.file = str(Path(self.dir.name) / "keys.dat")
        patcher = patch.dict(os.environ, {"TF2_KEYS_FILE": self.file})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.dir.cleanup)

    def test_round_trip_and_file_is_not_plain_text(self):
        self.assertTrue(secrets_store.save("backpack_token", "SECRET-TOKEN-123"))
        self.assertTrue(secrets_store.save("steam_api_key", "STEAMKEY"))
        self.assertEqual(secrets_store.load(), {"backpack_token": "SECRET-TOKEN-123", "steam_api_key": "STEAMKEY"})
        if os.name == "nt":
            self.assertNotIn(b"SECRET-TOKEN-123", Path(self.file).read_bytes())

    def test_empty_value_removes_and_unknown_names_are_refused(self):
        secrets_store.save("backpack_token", "x")
        secrets_store.save("backpack_token", "")
        self.assertEqual(secrets_store.load(), {})
        self.assertFalse(secrets_store.save("password", "x"))

    def test_corrupt_file_is_ignored(self):
        Path(self.file).write_bytes(b"garbage")
        self.assertEqual(secrets_store.load(), {})

    def test_failed_replacement_preserves_previous_key_and_removes_temporary_file(self):
        self.assertTrue(secrets_store.save("backpack_token", "OLD"))
        with patch("secrets_store.os.replace", side_effect=OSError("test failure")):
            self.assertFalse(secrets_store.save("backpack_token", "NEW"))
        self.assertEqual(secrets_store.load(), {"backpack_token": "OLD"})
        self.assertEqual(list(Path(self.dir.name).glob(".keys-*.tmp")), [])


class IsolationTests(unittest.TestCase):
    def test_every_test_file_isolates_the_key_store_first(self):
        for file in Path(__file__).parent.glob("test_*.py"):
            first = file.read_text(encoding="utf-8").splitlines()[0]
            self.assertTrue(first.startswith("import testenv"), f"{file.name} must start with 'import testenv'")

    def test_tests_never_point_at_the_real_key_file(self):
        real = Path(os.environ.get("LOCALAPPDATA", "~")) / "TF2TradeDesk"
        self.assertNotIn(str(real).lower(), os.environ["TF2_KEYS_FILE"].lower())


class SettingsRememberTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        patcher = patch.dict(os.environ, {"TF2_KEYS_FILE": str(Path(self.dir.name) / "keys.dat")})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.dir.cleanup)

    def app(self):
        return AppTest.from_file(str(Path(__file__).with_name("app.py")), default_timeout=30).run()

    def test_typed_keys_come_back_in_a_new_session(self):
        first = self.app()
        first.text_input(key="steam_api_key_input").set_value("MYSTEAMKEY").run()
        first.text_input(key="backpack_token_input").set_value(" MYTOKEN ").run()
        self.assertFalse(first.exception)
        self.assertEqual(secrets_store.load(), {"steam_api_key": "MYSTEAMKEY", "backpack_token": "MYTOKEN"})
        second = self.app()
        # The stored key is used, but never sent back into the (browser-side) field.
        self.assertEqual(second.session_state["steam_api_key"], "MYSTEAMKEY")
        self.assertEqual(second.session_state["backpack_token"], "MYTOKEN")
        self.assertEqual(second.text_input(key="backpack_token_input").value, "")

    def test_an_empty_field_never_deletes_a_stored_key(self):
        # Reported case: the settings popover mounted after a rerun showed the field empty, the next
        # click sent the empty value back, and the stored key was deleted.
        secrets_store.save("backpack_token", "KEEP")
        app = self.app()
        app.text_input(key="backpack_token_input").set_value("").run()
        next(b for b in app.button if b.label == "Ton testen").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(secrets_store.load(), {"backpack_token": "KEEP"})
        self.assertEqual(app.session_state["backpack_token"], "KEEP")

    def test_a_new_value_replaces_and_the_buttons_remove_the_key(self):
        secrets_store.save("steam_api_key", "OLD")
        app = self.app()
        app.text_input(key="steam_api_key_input").set_value("NEW").run()
        self.assertEqual(secrets_store.load(), {"steam_api_key": "NEW"})
        next(b for b in app.button if b.key == "steam_api_key_forget").click().run()
        self.assertEqual(secrets_store.load(), {})
        self.assertEqual(app.session_state["steam_api_key"], "")
        secrets_store.save("backpack_token", "T")
        again = self.app()
        next(b for b in again.button if b.label == "Gespeicherte Schlüssel löschen").click().run()
        self.assertEqual(secrets_store.load(), {})
        self.assertEqual(again.session_state["backpack_token"], "")


if __name__ == "__main__":
    unittest.main()
