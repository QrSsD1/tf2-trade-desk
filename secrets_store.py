"""Remember API keys on this PC so they do not have to be typed again.

By default the file lives outside the project folder (%LOCALAPPDATA%\\TF2TradeDesk\\keys.dat).
TF2_KEYS_FILE may override that location. On Windows it is encrypted with DPAPI for this Windows account.
Elsewhere the file is plain JSON with owner-only permissions.
"""
import base64
import json
import os
import tempfile
from pathlib import Path

NAMES = ("backpack_token", "steam_api_key", "stn_api_key", "crate_api_key")


def path():
    custom = os.getenv("TF2_KEYS_FILE")
    if custom:
        return Path(custom)
    base = os.getenv("LOCALAPPDATA") or str(Path.home() / ".config")
    return Path(base) / "TF2TradeDesk" / "keys.dat"


def _dpapi(data, encrypt):
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    source = Blob(len(data), ctypes.cast(ctypes.create_string_buffer(data, len(data)), ctypes.POINTER(ctypes.c_char)))
    target = Blob()
    call = ctypes.windll.crypt32.CryptProtectData if encrypt else ctypes.windll.crypt32.CryptUnprotectData
    if not call(ctypes.byref(source), None, None, None, None, 0, ctypes.byref(target)):
        raise OSError("DPAPI nicht verfügbar")
    try:
        return ctypes.string_at(target.pbData, target.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(target.pbData)


def _pack(values):
    raw = json.dumps(values).encode("utf-8")
    return _dpapi(raw, True) if os.name == "nt" else raw


def _unpack(blob):
    return json.loads((_dpapi(blob, False) if os.name == "nt" else blob).decode("utf-8"))


def load():
    try:
        data = _unpack(base64.b64decode(path().read_bytes()))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in data.items() if k in NAMES and isinstance(v, str) and v}


def save(name, value):
    """Store one key; an empty value removes it. Returns False when nothing could be written."""
    if name not in NAMES:
        return False
    values = load()
    if value:
        values[name] = value
    else:
        values.pop(name, None)
    target = path()
    temporary = None
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        packed = base64.b64encode(_pack(values))
        # mkstemp creates a private file before any content is written on POSIX.
        # Replacing the complete file also leaves the old store intact on write failure.
        fd, temporary = tempfile.mkstemp(prefix=".keys-", suffix=".tmp", dir=target.parent)
        with os.fdopen(fd, "wb") as stream:
            stream.write(packed)
        os.replace(temporary, target)
    except OSError:
        return False
    finally:
        if temporary is not None:
            try:
                Path(temporary).unlink(missing_ok=True)
            except OSError:
                pass
    return True


def forget_all():
    try:
        path().unlink()
    except OSError:
        pass
