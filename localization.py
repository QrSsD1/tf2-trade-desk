"""Local TF2 translations; game resources are not redistributed in releases."""
from functools import lru_cache
import json
import os
from pathlib import Path
import re
import unicodedata


def normalize(text):
    text = unicodedata.normalize("NFKD", text.casefold())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


@lru_cache(maxsize=1)
def translations():
    custom = os.getenv("TF2_LOCALIZATION_FILE")
    legacy = Path(__file__).parent / "data" / "tf2_german.json"
    if custom or legacy.exists():
        return json.loads(Path(custom or legacy).read_text(encoding="utf-8"))
    from local_game_data import load_translations
    return load_translations()


QUALITIES = {"ungewohnlich": 5, "unusual": 5, "seltsam": 11, "strange": 11,
             "vintage": 3, "klassisch": 3, "genuine": 1, "echt": 1,
             "haunted": 13, "heimgesucht": 13, "collectors": 14, "sammler": 14}


def strip_quality(text):
    words = normalize(text).split()
    while words and words[0] in QUALITIES:
        words.pop(0)
    while words and words[-1] in QUALITIES:
        words.pop()
    return " ".join(words)


def infer_traits(lines):
    quality = None
    effect = None
    for line in lines:
        normalized = normalize(line)
        for word, value in QUALITIES.items():
            if re.search(r"\b"+word+r"\b", normalized):
                quality = value
        for entry in effects():
            for name in (entry["name"], entry["de"]):
                target = normalize(name)
                if len(target) >= 5 and (normalized == target or normalized.endswith("effect " + target)
                                        or normalized.endswith("effekt " + target)):
                    effect = entry["id"]
    if effect is not None:
        quality = 5
    return {"quality": quality, "effect": effect}


def effects():
    # Valve may have red/blue particle systems with the same market name.
    # Price services identify these by the first (canonical) effect ID.
    unique = {}
    for entry in sorted(translations()["effects"], key=lambda e:e["id"]):
        unique.setdefault(entry["name"].casefold(), entry)
    return sorted(unique.values(), key=lambda e:e["name"].casefold())


def canonical_effect(effect_id):
    entry = next((e for e in translations()["effects"] if e["id"] == effect_id), None)
    if entry is None:
        return effect_id
    return next(e["id"] for e in effects() if e["name"].casefold() == entry["name"].casefold())


def effect_query(base_name, effect_id):
    entry = next(e for e in effects() if e["id"] == effect_id)
    return entry["name"] + " " + base_name


# ---- Killstreak weapons and free-text variant search -------------------------------------
TIER_NAMES = {1: "Killstreak", 2: "Specialized Killstreak", 3: "Professional Killstreak"}
# Tried in this order, each match is removed from the text. A lone "pro" or "spec" is NOT a tier
# (too many ordinary words); "pro ks", "spec killstreak", "professional" and "spezialised" are.
_TIER_PATTERNS = (
    (3, r"\b(?:professional|prof|pro)\s+(?:killstreak|ks)\b|\bprofessional\b|\bpks\b"),
    (2, r"\b(?:specialized|specialised|spezialisiert|spezialised|spezialized|spec|spez)\s+(?:killstreak|ks)\b"
        r"|\b(?:specialized|specialised|spezialisiert|spezialised|spezialized)\b|\bsks\b"),
    (1, r"\b(?:killstreak|ks)\b"),
)
_QUALITY_WORDS = {"strange": "Strange", "seltsam": "Strange", "genuine": "Genuine", "echt": "Genuine",
                  "vintage": "Vintage", "klassisch": "Vintage", "haunted": "Haunted", "heimgesucht": "Haunted",
                  "collector's": "Collector's", "collectors": "Collector's", "sammler": "Collector's"}


def killstreak_tier(text):
    """Killstreak tier named in an item name or screenshot line: 3, 2, 1 or None."""
    n = normalize(text)
    if re.search(r"\bprofessional killstreak\b", n):
        return 3
    if re.search(r"\bspecialized killstreak\b", n):
        return 2
    if re.search(r"\bkillstreak\b", n):
        return 1
    return None


def infer_killstreak(lines):
    tiers = [t for t in (killstreak_tier(line) for line in lines) if t]
    return max(tiers) if tiers else None


def parse_search(text, tier=None):
    """Split a typed query into tier, quality words and the plain weapon name."""
    rest = " " + text.strip() + " "
    found = None
    for value, pattern in _TIER_PATTERNS:
        rest, count = re.subn(pattern, " ", rest, flags=re.I)
        if count and found is None:
            found = value
    found = found or tier
    quality = None
    for word, canonical in _QUALITY_WORDS.items():
        rest, count = re.subn(r"(?<![\w'])" + re.escape(word) + r"(?![\w'])", " ", rest, flags=re.I)
        if count and quality is None:
            quality = canonical
    flags = {}
    for key, pattern in (("festivized", r"\bfestivi[sz]ed\b"), ("australium", r"\baustralium\b"),
                         ("noncraftable", r"\bnon-?craftable\b|\buncraftable\b")):
        rest, count = re.subn(pattern, " ", rest, flags=re.I)
        flags[key] = bool(count)
    base = re.sub(r"\s+", " ", rest).strip()
    if base.islower():
        base = " ".join(w[:1].upper() + w[1:] for w in base.split())
    return {"tier": found, "quality": quality, "base": base, **flags}


def compose_search(parsed, with_qualifiers=True):
    """Name in the order price lists use: Non-Craftable, quality, Festivized, tier, Australium, weapon."""
    parts = []
    if with_qualifiers:
        if parsed["noncraftable"]:
            parts.append("Non-Craftable")
        if parsed["quality"]:
            parts.append(parsed["quality"])
        if parsed["festivized"]:
            parts.append("Festivized")
    if parsed["tier"]:
        parts.append(TIER_NAMES[parsed["tier"]])
    if with_qualifiers and parsed["australium"]:
        parts.append("Australium")
    parts.append(parsed["base"])
    return " ".join(p for p in parts if p)
