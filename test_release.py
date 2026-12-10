import testenv  # noqa: F401 (isolate keys before importing app code)
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image, PngImagePlugin

from tools.prepare_release import main, manifest_paths, scan
from local_game_data import load_translations


class ReleaseTests(unittest.TestCase):
    def test_only_approved_screenshots_without_metadata_pass_the_release_scan(self):
        name = "docs/screenshots/inventar.png"
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "preview.png"
            with Image.new("RGB", (4, 4)) as image:
                image.save(path)
                self.assertEqual(scan([(name, path)]), [])
                self.assertEqual(scan([("other.png", path)]), [("other.png", 0, "non-text-file")])
                metadata = PngImagePlugin.PngInfo()
                metadata.add_text("Comment", "sample metadata")
                image.save(path, pnginfo=metadata)
            self.assertEqual(scan([(name, path)]), [(name, 0, "invalid-screenshot-or-png-metadata")])

    def test_check_detects_stale_checksums_but_accepts_checkout_line_endings(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "sample.txt"
            source.write_bytes(b"first line\r\n")
            (root / "release-files.json").write_text(json.dumps(["sample.txt"]), encoding="utf-8")
            with patch("tools.prepare_release.ROOT", root), patch("tools.prepare_release.known_secrets", return_value=[]):
                self.assertEqual(main(["--refresh-checksums"]), 0)
                self.assertEqual(main(["--check"]), 0)
                source.write_bytes(b"first line\n")
                self.assertEqual(main(["--check"]), 0)
                source.write_bytes(b"changed line\n")
                self.assertEqual(main(["--check"]), 1)

    def test_secret_values_are_blocked_without_disclosing_them(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sample.txt"
            secret = "ghp_" + "Z" * 36
            path.write_text("value=" + secret, encoding="utf-8")
            findings = scan([("sample.txt", path)], [secret])
            self.assertTrue(any(f[2] == "provider-token" for f in findings))
            self.assertTrue(any(f[2] == "locally-stored-secret" for f in findings))
            self.assertNotIn(secret, repr(findings))

    def test_private_paths_and_path_escape_cannot_enter_release(self):
        for forbidden in ("../outside.py", ".market-browser/Cookies", ".env", "keys.dat",
                          ".venv/pyvenv.cfg", "data/tf2_german.json"):
            with self.subTest(path=forbidden), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                (root / "release-files.json").write_text(json.dumps([forbidden]), encoding="utf-8")
                with self.assertRaises(ValueError):
                    manifest_paths(root)

    def test_local_game_tokens_preserve_aliases_and_effect_ids(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            resource = root / "tf/resource"
            resource.mkdir(parents=True)
            for language, text in (
                ("english", '"Hat_Test" "The Example Hat"\n"Attrib_Particle295" "Sapped"'),
                ("german", '"Hat_Test" "Beispielhut"\n"Attrib_Particle295" "Sabotiert"'),
            ):
                (resource / f"tf_{language}.txt").write_text(text, encoding="utf-16")
            with patch("local_game_data.game_directories", return_value=[root]):
                data = load_translations()
            self.assertEqual(data["aliases"]["Beispielhut"], ["Example Hat"])
            self.assertEqual(data["effects"], [{"id": 295, "name": "Sapped", "de": "Sabotiert"}])

    @patch("market.get")
    def test_missing_game_uses_public_english_effects(self, get):
        get.return_value.json.return_value = {"data": [{"id": 295, "name": "Sapped"}]}
        with patch("local_game_data.game_directories", return_value=[]):
            data = load_translations()
        self.assertEqual(data["aliases"], {})
        self.assertEqual(data["effects"][0]["id"], 295)
        get.assert_called_once_with("https://sku.pricedb.io/api/effect/list")
