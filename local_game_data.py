"""Read installed game names without distributing Valve resource files."""
import os
from pathlib import Path
import re


def game_directories():
    custom = os.getenv("TF2_GAME_DIR")
    if custom:
        yield Path(custom)
    steam_roots = []
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            steam_roots.append(Path(winreg.QueryValueEx(key, "SteamPath")[0]))
    except (ImportError, OSError):
        pass
    for variable in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA"):
        if os.getenv(variable):
            steam_roots.append(Path(os.environ[variable]) / "Steam")
    steam_roots.extend((Path.home() / ".steam/steam", Path.home() / ".local/share/Steam",
                        Path.home() / "Library/Application Support/Steam"))
    for root in dict.fromkeys(steam_roots):
        yield root / "steamapps/common/Team Fortress 2"
        try:
            libraries = (root / "steamapps/libraryfolders.vdf").read_text(encoding="utf-8")
        except OSError:
            continue
        for library in re.findall(r'"path"\s*"([^"\r\n]+)"', libraries):
            yield Path(library.replace("\\\\", "\\")) / "steamapps/common/Team Fortress 2"


def read_tokens(file):
    raw = file.read_bytes()
    encoding = "utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
    pairs = re.findall(r'^\s*"([^"\r\n]+)"\s*"((?:\\.|[^"\\\r\n])*)"',
                       raw.decode(encoding), re.M)
    return {key.casefold(): value.replace('\\"', '"') for key, value in pairs}


def load_translations():
    for directory in game_directories():
        resource = directory / "tf/resource"
        try:
            english = read_tokens(resource / "tf_english.txt")
            german = read_tokens(resource / "tf_german.txt")
        except (OSError, UnicodeError):
            continue
        aliases, effects = {}, []
        for token, name in english.items():
            de = german.get(token, name)
            if token.startswith("attrib_particle") and token[15:].isdigit():
                effects.append({"id": int(token[15:]), "name": name, "de": de})
            if de and name and "%" not in de + name and len(name) < 160:
                aliases.setdefault(de, []).append(name.removeprefix("The "))
        return {"aliases": aliases, "effects": effects}
    # No local game: English names still work; fetch only the public effect list.
    from market import get, MarketError
    try:
        rows = get("https://sku.pricedb.io/api/effect/list").json()["data"]
        effects = [{"id": int(row["id"]), "name": row["name"], "de": row["name"]} for row in rows]
    except (MarketError, ValueError, KeyError, TypeError):
        effects = []
    return {"aliases": {}, "effects": effects}
