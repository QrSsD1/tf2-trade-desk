"""Imported first by every test file: keeps the tests away from the real stored API keys."""
import atexit
import os
import shutil
import tempfile
from pathlib import Path

_dir = tempfile.mkdtemp(prefix="tf2-test-keys-")
os.environ["TF2_KEYS_FILE"] = os.path.join(_dir, "keys.dat")
os.environ["TF2_LOCALIZATION_FILE"] = str(Path(__file__).parent / "tests/fixtures/localization.json")
atexit.register(shutil.rmtree, _dir, True)
