"""5-language localization hub aggregating keywords, affixes, and UI label lookups.

Belongs here: static locale modules (`en`, `pl`, `ms`, `zh`, `de`) and pure language-fallback lookup helpers. Does not belong here: SQLite persistence (`db/`), gameplay state transitions (`mechanics/`), or delivery adapters (`api/`).
"""
from __future__ import annotations
from typing import Any, Dict, List, Optional, Tuple, Set

from . import en
from . import pl
from . import ms
from . import zh
from . import de

SUPPORTED_LOCALES: Tuple[str, ...] = ("en", "pl", "ms", "zh", "de")

LOCALES = {
    "en": en,
    "pl": pl,
    "ms": ms,
    "zh": zh,
    "de": de,
}

# 1. Affix Mappings
ALL_AFFIX_TRANSLATIONS: Dict[str, Dict[str, str]] = {
    lang: getattr(mod, "ENEMY_AFFIXES", {})
    for lang, mod in LOCALES.items()
}

# Reverse mapping: any localized affix (lowercase + hyphen/underscore/space variants) -> Canonical English
def _normalize_affix_key(raw: str) -> str:
    return " ".join(str(raw or "").strip().lower().replace("_", " ").replace("-", " ").split())


CANONICAL_AFFIX_LOOKUP: Dict[str, str] = {}
for lang, locale_affixes in ALL_AFFIX_TRANSLATIONS.items():
    for en_affix, loc_affix in locale_affixes.items():
        for variant in (loc_affix.lower(), _normalize_affix_key(loc_affix), en_affix.lower(), _normalize_affix_key(en_affix)):
            if variant:
                CANONICAL_AFFIX_LOOKUP[variant] = en_affix


def translate_affix(affix: str, language: str = "en") -> str:
    """Translates a canonical English affix to the target language with case/hyphen-insensitive fallback."""
    if not affix:
        return ""
    lang = (language or "en").lower().strip()
    lang_map = ALL_AFFIX_TRANSLATIONS.get(lang, {})
    if affix in lang_map:
        return lang_map[affix]
    canon = canonicalize_affix(affix)
    if canon in lang_map:
        return lang_map[canon]
    en_map = ALL_AFFIX_TRANSLATIONS.get("en", {})
    return en_map.get(canon, affix)


def canonicalize_affix(affix: str) -> str:
    """Resolves a localized or canonical affix back to its canonical English form."""
    if not affix:
        return ""
    clean = affix.strip().lower()
    if clean in CANONICAL_AFFIX_LOOKUP:
        return CANONICAL_AFFIX_LOOKUP[clean]
    norm = _normalize_affix_key(affix)
    return CANONICAL_AFFIX_LOOKUP.get(norm, affix)


# 2. Item Icon Keywords (Aggregated across all supported locales)
# Maps category key -> unique tuple of keywords across all languages
ICON_KEYWORDS: Dict[str, Tuple[str, ...]] = {}

# Gather all unique categories defined across all locales
all_icon_categories: Set[str] = set()
for mod in LOCALES.values():
    if hasattr(mod, "ITEM_ICON_KEYWORDS"):
        all_icon_categories.update(mod.ITEM_ICON_KEYWORDS.keys())

for category in all_icon_categories:
    cat_keywords: List[str] = []
    for mod in LOCALES.values():
        mod_kw = getattr(mod, "ITEM_ICON_KEYWORDS", {}).get(category, ())
        for kw in mod_kw:
            if kw and kw not in cat_keywords:
                cat_keywords.append(kw)
    ICON_KEYWORDS[category] = tuple(cat_keywords)


def get_icon_keywords(category: str) -> Tuple[str, ...]:
    """Retrieves all localized keywords for an item icon category."""
    return ICON_KEYWORDS.get(category, ())


# 3. Two-Handed Equipment Keywords & Archetypes
_all_2h_keywords: List[str] = []
for mod in LOCALES.values():
    for kw in getattr(mod, "TWO_HANDED_KEYWORDS", ()):
        if kw and kw not in _all_2h_keywords:
            _all_2h_keywords.append(kw)
TWO_HANDED_KEYWORDS: Tuple[str, ...] = tuple(_all_2h_keywords)

_all_2h_archs: List[str] = []
for mod in LOCALES.values():
    for arch in getattr(mod, "TWO_HANDED_ARCHETYPES", ()):
        if arch and arch not in _all_2h_archs:
            _all_2h_archs.append(arch)
TWO_HANDED_ARCHETYPES: Tuple[str, ...] = tuple(_all_2h_archs)


# 4. Item Lemmas for Generation & Loot Parsing
def get_all_item_lemmas(category: str) -> List[str]:
    """Returns aggregated item lemmas for a specific category across non-English locales."""
    results = []
    for lang, mod in LOCALES.items():
        if lang == "en":
            continue
        lemmas = getattr(mod, "ITEM_LEMMAS", {})
        if category in lemmas:
            results.extend(lemmas[category])
    return results


# 5. Narrative Intent Phrases (Exits, Initiations, Movement)
_all_exits: List[str] = []
_all_inits: List[str] = []
_all_moves: List[str] = []

for mod in LOCALES.values():
    for phrase in getattr(mod, "DIALOGUE_EXIT_PHRASES", ()):
        if phrase and phrase not in _all_exits:
            _all_exits.append(phrase)
    for phrase in getattr(mod, "DIALOGUE_INIT_PREFIXES", ()):
        if phrase and phrase not in _all_inits:
            _all_inits.append(phrase)
    for phrase in getattr(mod, "MOVEMENT_PREFIXES", ()):
        if phrase and phrase not in _all_moves:
            _all_moves.append(phrase)

ALL_DIALOGUE_EXIT_PHRASES: Tuple[str, ...] = tuple(_all_exits)
ALL_DIALOGUE_INIT_PREFIXES: Tuple[str, ...] = tuple(_all_inits)
ALL_MOVEMENT_PREFIXES: Tuple[str, ...] = tuple(_all_moves)


def get_all_dialogue_exit_phrases() -> Tuple[str, ...]:
    """Returns dialogue exit phrases across non-English locales."""
    results = []
    for lang, mod in LOCALES.items():
        if lang == "en":
            continue
        results.extend(getattr(mod, "DIALOGUE_EXIT_PHRASES", ()))
    return tuple(results)


def get_all_dialogue_init_prefixes() -> Tuple[str, ...]:
    """Returns dialogue initiation prefixes across non-English locales."""
    results = []
    for lang, mod in LOCALES.items():
        if lang == "en":
            continue
        results.extend(getattr(mod, "DIALOGUE_INIT_PREFIXES", ()))
    return tuple(results)


def get_all_movement_prefixes() -> Tuple[str, ...]:
    """Returns movement prefixes across non-English locales."""
    results = []
    for lang, mod in LOCALES.items():
        if lang == "en":
            continue
        results.extend(getattr(mod, "MOVEMENT_PREFIXES", ()))
    return tuple(results)


def get_folklore_sanctuary_label(key: str, language: str = "en") -> str:
    """Returns a localized Folklore Sanctuary UI/badge string with fallback to English."""
    lang = (language or "en").lower().strip()
    mod = LOCALES.get(lang, en)
    labels = getattr(mod, "FOLKLORE_SANCTUARY_LABELS", {}) or {}
    if key in labels:
        return labels[key]
    return getattr(en, "FOLKLORE_SANCTUARY_LABELS", {}).get(key, key)


SPIRIT_COURT_LABELS = getattr(en, "SPIRIT_COURT_LABELS", {})


def get_spirit_court_label(key: str, language: str = "en") -> str:
    """Returns a localized Spirit Court / Expansion v2 UI string across all 5 languages."""
    lang = (language or "en").lower().strip()[:2]
    mod = LOCALES.get(lang, en)
    labels = getattr(mod, "SPIRIT_COURT_LABELS", {}) or {}
    if key in labels:
        return labels[key]
    return getattr(en, "SPIRIT_COURT_LABELS", {}).get(key, key)


def get_quest_ui_label(key: str, language: str = "en") -> str:
    """Returns a localized Quest/Chronicle UI string with fallback to English."""
    lang = (language or "en").lower().strip()[:2]
    mod = LOCALES.get(lang, en)
    labels = getattr(mod, "QUEST_UI_LABELS", {}) or {}
    if key in labels:
        return labels[key]
    return getattr(en, "QUEST_UI_LABELS", {}).get(key, key)


def format_quest_travel_label(destination: str, language: str = "en") -> str:
    """Formats a localized remote quest travel choice label (e.g. 'Travel to {dest}')."""
    dest = str(destination or "").strip()
    tpl = get_quest_ui_label("quest_travel_to", language)
    return tpl.format(dest=dest) if "{dest}" in tpl else f"{tpl} {dest}".strip()


def format_quest_dialogue_handoff_label(npc: str, destination: str, language: str = "en") -> str:
    """Formats a localized dialogue-exit quest handoff choice label."""
    npc_clean = str(npc or "").strip() or "them"
    dest_clean = str(destination or "").strip()
    tpl = get_quest_ui_label("quest_wrap_up_and_head_to", language)
    if "{npc}" in tpl or "{dest}" in tpl:
        return tpl.format(npc=npc_clean, dest=dest_clean).strip()
    return f"{tpl} {dest_clean}".strip()

def get_anomalous_site_ui_label(key: str, language: str = "en") -> str:
    """Return a localized Anomalous Site Registry / Map UI label with English fallback."""
    lang = (language or "en").lower().strip()[:2]
    mod = LOCALES.get(lang, en)
    labels = getattr(mod, "ANOMALOUS_SITE_UI_LABELS", {}) or {}
    if key in labels:
        return labels[key]
    return getattr(en, "ANOMALOUS_SITE_UI_LABELS", {}).get(key, key)


def get_stature_label(key: str, language: str = "en") -> str:
    """Return a localized stature tier label with English fallback."""
    norm = str(key or "").strip().lower().replace("-", "_").replace(" ", "_")
    if not norm:
        return ""
    lang = (language or "en").lower().strip()[:2]
    mod = LOCALES.get(lang, en)
    labels = getattr(mod, "STATURE_LABELS", {}) or {}
    if norm in labels:
        return labels[norm]
    return getattr(en, "STATURE_LABELS", {}).get(norm, norm.replace("_", " ").title())


_PHYSIQUE_LABEL_ALIASES = {
    "slender": "slim",
    "petite": "slim",
    "curvy": "voluptuous",
}


def get_physique_label(key: str, language: str = "en") -> str:
    """Return a localized physique tier label with English fallback."""
    norm = str(key or "").strip().lower().replace("-", "_").replace(" ", "_")
    if not norm:
        return ""
    norm = _PHYSIQUE_LABEL_ALIASES.get(norm, norm)
    lang = (language or "en").lower().strip()[:2]
    mod = LOCALES.get(lang, en)
    labels = getattr(mod, "PHYSIQUE_LABELS", {}) or {}
    if norm in labels:
        return labels[norm]
    return getattr(en, "PHYSIQUE_LABELS", {}).get(norm, norm.replace("_", " ").title())


def get_asset_texture_label(key: str, language: str = "en") -> str:
    """Return a localized single-word BB/PP tactile texture label with English fallback."""
    norm = str(key or "").strip().lower().replace("-", "_").replace(" ", "_")
    if not norm:
        return ""
    lang = (language or "en").lower().strip()[:2]
    mod = LOCALES.get(lang, en)
    labels = getattr(mod, "ASSET_TEXTURE_LABELS", {}) or {}
    if norm in labels:
        return labels[norm]
    return getattr(en, "ASSET_TEXTURE_LABELS", {}).get(norm, norm.replace("_", " ").title())


def get_species_surface_label(key: str, language: str = "en") -> str:
    """Return a localized species surface label with English fallback."""
    norm = str(key or "").strip().lower().replace("-", "_").replace(" ", "_")
    if not norm or norm == "natural":
        return ""
    lang = (language or "en").lower().strip()[:2]
    mod = LOCALES.get(lang, en)
    labels = getattr(mod, "SPECIES_SURFACE_LABELS", {}) or {}
    if norm in labels:
        return labels[norm]
    return getattr(en, "SPECIES_SURFACE_LABELS", {}).get(norm, norm.replace("_", " ").title())


_REAR_SIZE_ALIASES = {
    "flat": "flat",
    "minimal": "flat",
    "tiny": "flat",
    "narrow": "flat",
    "slim": "flat",
    "small": "small",
    "compact": "small",
    "petite": "small",
    "modest": "small",
    "perky": "small",
    "average": "average",
    "shapely": "average",
    "medium": "average",
    "proportional": "average",
    "toned": "average",
    "rounded": "average",
    "large": "large",
    "plump": "large",
    "full": "large",
    "curvy": "large",
    "voluptuous": "large",
    "thick": "large",
    "chubby": "large",
    "huge": "huge",
    "bountiful": "huge",
    "massive": "huge",
    "heavy": "huge",
    "plus_size": "huge",
}

_REAR_TEXTURE_ALIASES = {
    "firm": "firm",
    "toned": "firm",
    "perky": "firm",
    "muscular": "firm",
    "taut": "taut",
    "tight": "taut",
    "fit": "taut",
    "supple": "supple",
    "smooth": "supple",
    "yielding": "supple",
    "rounded": "rounded",
    "round": "rounded",
    "curvy": "rounded",
    "heart_shaped": "rounded",
    "plush": "plush",
    "soft": "plush",
    "pillowy": "plush",
    "cushioned": "plush",
    "jiggly": "jiggly",
    "jiggle": "jiggly",
    "bouncy": "jiggly",
    "heavy": "jiggly",
}


def get_rear_size_label(key: str, language: str = "en") -> str:
    """Return a localized 5-tier rear size label with English fallback."""
    norm = str(key or "").strip().lower().replace("-", "_").replace(" ", "_")
    if not norm:
        return ""
    tier = _REAR_SIZE_ALIASES.get(norm, norm)
    lang = (language or "en").lower().strip()[:2]
    mod = LOCALES.get(lang, en)
    labels = getattr(mod, "REAR_SIZE_LABELS", {}) or {}
    if tier in labels:
        return labels[tier]
    return getattr(en, "REAR_SIZE_LABELS", {}).get(tier, norm.replace("_", " ").title())


def get_rear_texture_label(key: str, language: str = "en") -> str:
    """Return a localized single-word rear tactile texture label with English fallback."""
    norm = str(key or "").strip().lower().replace("-", "_").replace(" ", "_")
    if not norm:
        return ""
    canon = _REAR_TEXTURE_ALIASES.get(norm, norm)
    lang = (language or "en").lower().strip()[:2]
    mod = LOCALES.get(lang, en)
    labels = getattr(mod, "REAR_TEXTURE_LABELS", {}) or {}
    if canon in labels:
        return labels[canon]
    return getattr(en, "REAR_TEXTURE_LABELS", {}).get(canon, canon.replace("_", " ").title())


def get_body_preference_label(key: str, language: str = "en") -> str:
    """Return a localized intimate body preference label with English fallback."""
    norm = str(key or "").strip().lower().replace("-", "_").replace(" ", "_")
    if not norm:
        return ""
    lang = (language or "en").lower().strip()[:2]
    mod = LOCALES.get(lang, en)
    labels = getattr(mod, "BODY_PREFERENCE_LABELS", {}) or {}
    if norm in labels:
        return labels[norm]
    return getattr(en, "BODY_PREFERENCE_LABELS", {}).get(norm, norm.replace("_", " ").title())


def get_excitement_status_label(key: str, language: str = "en") -> str:
    """Return a localized excitement meter status or band label with English fallback."""
    norm = str(key or "").strip().lower().replace("-", "_").replace(" ", "_")
    if not norm:
        return ""
    lang = (language or "en").lower().strip()[:2]
    mod = LOCALES.get(lang, en)
    labels = getattr(mod, "EXCITEMENT_STATUS_LABELS", {}) or {}
    if norm in labels:
        return labels[norm]
    return getattr(en, "EXCITEMENT_STATUS_LABELS", {}).get(norm, norm.replace("_", " ").title())


def get_room_anchor_label(key: str, language: str = "en") -> str:
    """Return a localized room-anchor HUD/choice label with English fallback."""
    norm = str(key or "").strip().lower().replace("-", "_").replace(" ", "_")
    if not norm:
        return ""
    lang = (language or "en").lower().strip()[:2]
    mod = LOCALES.get(lang, en)
    labels = getattr(mod, "ROOM_ANCHOR_LABELS", {}) or {}
    if norm in labels:
        return labels[norm]
    return getattr(en, "ROOM_ANCHOR_LABELS", {}).get(norm, norm.replace("_", " ").title())


def format_room_anchor_template(key: str, prop: str, language: str = "en") -> str:
    """Formats a room-anchor choice or action template with a prop display name in the target language."""
    tmpl = get_room_anchor_label(key, language=language)
    prop_clean = str(prop or "").strip()
    return tmpl.replace("{prop}", prop_clean)


def format_talking_with_label(partners: list[str] | str, language: str = "en") -> str:
    """Format the localized 'Talking with <names>' label for active dialogue partners."""
    if isinstance(partners, str):
        raw_list = [partners]
    elif isinstance(partners, (list, tuple, set)):
        raw_list = list(partners)
    else:
        return ""
    names: list[str] = []
    seen: set[str] = set()
    for p in raw_list:
        clean = str(p or "").strip()
        if clean and clean.lower() not in seen:
            seen.add(clean.lower())
            names.append(clean)
    if not names:
        return ""
    tmpl = get_room_anchor_label("talking_with", language=language)
    return tmpl.replace("{names}", ", ".join(names))


def is_dialogue_focal_label(text: str) -> bool:
    """Return True when `text` matches a localized 'Talking with {names}' focal label."""
    clean = str(text or "").strip().lower()
    if not clean:
        return False
    for mod in LOCALES.values():
        labels = getattr(mod, "ROOM_ANCHOR_LABELS", {}) or {}
        tmpl = str(labels.get("talking_with") or "").strip().lower()
        if "{names}" not in tmpl:
            continue
        prefix, suffix = tmpl.split("{names}", 1)
        if clean.startswith(prefix) and clean.endswith(suffix):
            end_idx = len(clean) - len(suffix) if suffix else len(clean)
            if clean[len(prefix):end_idx].strip():
                return True
    return False


def format_speak_with_companion_label(name: str, language: str = "en") -> str:
    """Format the localized 'Speak with companion: <name>' persistent action choice label."""
    clean_name = str(name or "").strip()
    if not clean_name:
        return ""
    lang = (language or "en").lower().strip()[:2]
    mod = LOCALES.get(lang, en)
    tmpl = getattr(mod, "SPEAK_WITH_COMPANION_TEMPLATE", None) or getattr(
        en, "SPEAK_WITH_COMPANION_TEMPLATE", "Speak with companion: {name}"
    )
    return str(tmpl).replace("{name}", clean_name)


def format_speak_with_npc_label(name: str, role: str = "", language: str = "en") -> str:
    """Format the localized 'Speak with <name>' (optional ' (<role>)') bystander action choice label."""
    clean_name = str(name or "").strip()
    if not clean_name:
        return ""
    clean_role = str(role or "").strip()
    lang = (language or "en").lower().strip()[:2]
    mod = LOCALES.get(lang, en)
    tmpl = getattr(mod, "SPEAK_WITH_NPC_TEMPLATE", None) or getattr(
        en, "SPEAK_WITH_NPC_TEMPLATE", "Speak with {name}"
    )
    base = str(tmpl).replace("{name}", clean_name)
    if clean_role and len(clean_name) + len(clean_role) < 32:
        return f"{base} ({clean_role})"
    return base


def format_overhear_pair_label(npc_a: str, npc_b: str, language: str = "en") -> str:
    """Format the localized 'Listen in on <a> and <b>' ambient overhear choice label."""
    clean_a = str(npc_a or "").strip()
    clean_b = str(npc_b or "").strip()
    if not clean_a or not clean_b:
        return ""
    lang = (language or "en").lower().strip()[:2]
    mod = LOCALES.get(lang, en)
    tmpl = getattr(mod, "OVERHEAR_PAIR_TEMPLATE", None) or getattr(
        en, "OVERHEAR_PAIR_TEMPLATE", "Listen in on {a} and {b}"
    )
    return str(tmpl).replace("{a}", clean_a).replace("{b}", clean_b)


def format_contact_exchange_label(name: str, mode: str = "phone", language: str = "en") -> str:
    """Format an explicit contact-addition choice label across phone, correspondence, and spirit relay modes."""
    clean_name = str(name or "").strip()
    if not clean_name:
        return ""
    lang = (language or "en").lower().strip()[:2]
    mod = LOCALES.get(lang, en)
    norm_mode = str(mode or "phone").strip().lower()
    mod_map = getattr(mod, "CONTACT_EXCHANGE_TEMPLATES", {}) or {}
    en_map = getattr(en, "CONTACT_EXCHANGE_TEMPLATES", {}) or {}
    tmpl = mod_map.get(norm_mode) or en_map.get(norm_mode) or en_map.get("phone", "Ask for {name}'s Contact Info")
    return str(tmpl).replace("{name}", clean_name)


def get_contact_exchange_keywords(language: str | None = None) -> tuple[str, ...]:
    """Return localized contact-exchange phrases across all 5 languages (or one locale + English)."""
    seen: set[str] = set()
    items: list[str] = []
    if language:
        lang = str(language).lower().strip()[:2]
        mods = [LOCALES.get(lang, en)]
        if lang != "en":
            mods.append(en)
    else:
        mods = list(LOCALES.values())
    for mod in mods:
        for kw in getattr(mod, "CONTACT_EXCHANGE_KEYWORDS", ()) or ():
            clean_kw = str(kw or "").strip().lower()
            if clean_kw and clean_kw not in seen:
                seen.add(clean_kw)
                items.append(clean_kw)
    return tuple(items)


def get_phone_device_name(device_key: str, language: str = "en") -> str:
    """Return the localized display name for a scenario phone/hub device key."""
    norm = str(device_key or "").strip().lower().replace("-", "_").replace(" ", "_")
    if not norm:
        norm = "smartphone"
    lang = (language or "en").lower().strip()[:2]
    mod = LOCALES.get(lang, en)
    labels = getattr(mod, "PHONE_DEVICE_NAMES", {}) or {}
    if norm in labels:
        return labels[norm]
    return getattr(en, "PHONE_DEVICE_NAMES", {}).get(norm, norm.replace("_", " ").title())


def get_phone_bounty_subtitle(subtitle: str, language: str = "en") -> str:
    """Return the localized display subtitle for phone bounty/commission apps."""
    raw = str(subtitle or "").strip()
    if not raw:
        return ""
    norm = raw.lower().replace("&", " ").replace("-", "_").replace(" ", "_")
    norm = "_".join(tok for tok in norm.split("_") if tok)
    lang = (language or "en").lower().strip()[:2]
    mod = LOCALES.get(lang, en)
    labels = getattr(mod, "PHONE_BOUNTY_SUBTITLES", {}) or {}
    if norm in labels:
        return labels[norm]
    return getattr(en, "PHONE_BOUNTY_SUBTITLES", {}).get(norm, raw)


def get_seasonal_ui_label(key: str, language: str = "en") -> str:
    """Return a localized Phase 3 seasonal mechanics UI label across all 5 languages."""
    norm = str(key or "").strip().lower().replace("-", "_").replace(" ", "_")
    if not norm:
        return ""
    lang = (language or "en").lower().strip()[:2]
    mod = LOCALES.get(lang, en)
    labels = getattr(mod, "SEASONAL_UI_LABELS", {}) or {}
    if norm in labels:
        return labels[norm]
    return getattr(en, "SEASONAL_UI_LABELS", {}).get(norm, norm.replace("_", " ").title())


def get_combat_sim_text(key: str, language: str = "en") -> str:
    """Return a localized Combat Simulation Room string across all 5 languages."""
    norm = str(key or "").strip().lower()
    if not norm:
        return ""
    lang = (language or "en").lower().strip()[:2]
    mod = LOCALES.get(lang, en)
    strings = getattr(mod, "COMBAT_SIM_STRINGS", {}) or {}
    if norm in strings:
        return str(strings[norm])
    return str(getattr(en, "COMBAT_SIM_STRINGS", {}).get(norm, norm))


def get_desire_room_text(key: str, language: str = "en") -> str:
    """Return a localized Room of Desires string across all 5 languages."""
    norm = str(key or "").strip().lower()
    if not norm:
        return ""
    lang = (language or "en").lower().strip()[:2]
    mod = LOCALES.get(lang, en)
    strings = getattr(mod, "DESIRE_ROOM_STRINGS", {}) or {}
    if norm in strings:
        return str(strings[norm])
    return str(getattr(en, "DESIRE_ROOM_STRINGS", {}).get(norm, norm))


def get_living_world_message(key: str, language: str = "en", **kwargs: Any) -> str:
    """Return a formatted localized living-world DM/gossip/note string across all 5 languages."""
    norm = str(key or "").strip().lower()
    if not norm:
        return ""
    lang_code = (language or "en").lower().strip()[:2]
    mod = LOCALES.get(lang_code, en)
    messages = getattr(mod, "LIVING_WORLD_MESSAGES", {}) or {}
    tmpl = messages.get(norm)
    if tmpl is None:
        tmpl = (getattr(en, "LIVING_WORLD_MESSAGES", {}) or {}).get(norm, norm)
    text = str(tmpl)
    if kwargs:
        try:
            text = text.format(**kwargs)
        except (KeyError, ValueError, IndexError):
            pass
    return text


def get_weather_front_label(key: str, language: str = "en", fallback: str = "") -> str:
    """Return a localized named weather front title or UI label across all 5 languages."""
    norm = str(key or "").strip().lower()
    if not norm:
        return str(fallback or "")
    lang_code = (language or "en").lower().strip()[:2]
    mod = LOCALES.get(lang_code, en)
    labels = getattr(mod, "WEATHER_FRONT_LABELS", {}) or {}
    val = labels.get(norm)
    if val is None or not str(val).strip():
        val = (getattr(en, "WEATHER_FRONT_LABELS", {}) or {}).get(norm)
    if val is None or not str(val).strip():
        return str(fallback or norm)
    return str(val).strip()


def format_weather_front_advisory(
    front_name: str,
    *,
    days_until: int = 2,
    audience: str = "metro",
    language: str = "en",
) -> str:
    """Format a localized 1–2 day advance weather-front advisory string across all 5 languages."""
    clean_name = str(front_name or "").strip() or "Weather Front"
    day_bucket = "1d" if int(days_until or 2) <= 1 else "2d"
    aud = str(audience or "metro").strip().lower()
    if aud not in ("student", "metro", "hud"):
        aud = "metro"
    key = f"advisory_{aud}_{day_bucket}" if aud == "hud" else f"advisory_{day_bucket}_{aud}"
    tpl = get_weather_front_label(key, language=language, fallback="{front}")
    return tpl.replace("{front}", clean_name)


def get_calendar_c2_label(key: str, language: str = "en", fallback: str = "") -> str:
    """Return a localized Pass C2 calendar/birthday/treat/schedule label across all 5 languages."""
    norm = str(key or "").strip()
    if not norm:
        return str(fallback or "")
    lang = (language or "en").lower().strip().split("-")[0][:2]
    mod = LOCALES.get(lang, en)
    labels = getattr(mod, "CALENDAR_PASS_C2_LABELS", {}) or {}
    val = labels.get(norm)
    if val is None or not str(val).strip():
        val = (getattr(en, "CALENDAR_PASS_C2_LABELS", {}) or {}).get(norm)
    if val is None or not str(val).strip():
        return str(fallback or norm)
    return str(val).strip()


NPC_DRIVE_LABELS = getattr(en, "NPC_DRIVE_LABELS", {})
INTIMACY_STAGE_LABELS = getattr(en, "INTIMACY_STAGE_LABELS", {})
INTIMATE_AXIS_LABELS = getattr(en, "INTIMATE_AXIS_LABELS", {})


def get_npc_drive_label(key: str, language: str = "en") -> str:
    """Return a localized visible NPC drive pill label across all 5 languages."""
    norm = str(key or "").strip().lower()
    if not norm:
        return ""
    lang = (language or "en").lower().strip().split("-")[0][:2]
    mod = LOCALES.get(lang, en)
    labels = getattr(mod, "NPC_DRIVE_LABELS", {}) or {}
    val = labels.get(norm)
    if val is None or not str(val).strip():
        val = (getattr(en, "NPC_DRIVE_LABELS", {}) or {}).get(norm, norm)
    return str(val).strip()


def get_intimacy_stage_label(key: str, language: str = "en") -> str:
    """Return a localized intimacy stage badge label across all 5 languages."""
    norm = str(key or "").strip().lower()
    if not norm:
        return ""
    lang = (language or "en").lower().strip().split("-")[0][:2]
    mod = LOCALES.get(lang, en)
    labels = getattr(mod, "INTIMACY_STAGE_LABELS", {}) or {}
    val = labels.get(norm)
    if val is None or not str(val).strip():
        val = (getattr(en, "INTIMACY_STAGE_LABELS", {}) or {}).get(norm, norm)
    return str(val).strip()


def get_intimate_axis_label(axis: str, key: str, language: str = "en") -> str:
    """Return a localized 'Title — description' label for an intimate axis (openness, demeanor, dynamic)."""
    ax = str(axis or "").strip().lower()
    norm = str(key or "").strip().lower()
    if not ax or not norm:
        return ""
    lang = (language or "en").lower().strip().split("-")[0][:2]
    mod = LOCALES.get(lang, en)
    axes_map = getattr(mod, "INTIMATE_AXIS_LABELS", {}) or {}
    val = (axes_map.get(ax) or {}).get(norm)
    if val is None or not str(val).strip():
        val = ((getattr(en, "INTIMATE_AXIS_LABELS", {}) or {}).get(ax) or {}).get(norm, norm)
    return str(val).strip()


def get_academic_string(key: str, language: str = "en", **kwargs: Any) -> str:
    """Return a localized Academics/PeerPulse UI string with English fallback."""
    norm = str(key or "").strip()
    if not norm:
        return ""
    lang_code = (language or "en").lower().strip().split("-")[0][:2]
    mod = LOCALES.get(lang_code, en)
    strings = getattr(mod, "ACADEMIC_STRINGS", {}) or {}
    tmpl = strings.get(norm)
    if tmpl is None or not str(tmpl).strip():
        tmpl = (getattr(en, "ACADEMIC_STRINGS", {}) or {}).get(norm, norm)
    text = str(tmpl)
    if kwargs:
        try:
            text = text.format(**kwargs)
        except (KeyError, ValueError, IndexError):
            pass
    return text


def get_scandal_string(key: str, language: str = "en", **kwargs: Any) -> str:
    """Return a localized social scandal / taboo string with English fallback."""
    norm = str(key or "").strip()
    if not norm:
        return ""
    lang_code = (language or "en").lower().strip().split("-")[0][:2]
    mod = LOCALES.get(lang_code, en)
    strings = getattr(mod, "SCANDAL_STRINGS", {}) or {}
    tmpl = strings.get(norm)
    if tmpl is None or not str(tmpl).strip():
        tmpl = (getattr(en, "SCANDAL_STRINGS", {}) or {}).get(norm, norm)
    text = str(tmpl)
    if kwargs:
        try:
            text = text.format(**kwargs)
        except (KeyError, ValueError, IndexError):
            pass
    return text


def get_school_banner_string(key: str, language: str = "en", **kwargs: Any) -> str:
    """Return a localized School Class Banner UI string with English fallback."""
    norm = str(key or "").strip()
    if not norm:
        return ""
    lang_code = (language or "en").lower().strip().split("-")[0][:2]
    mod = LOCALES.get(lang_code, en)
    strings = getattr(mod, "SCHOOL_BANNER_STRINGS", {}) or {}
    tmpl = strings.get(norm)
    if tmpl is None or not str(tmpl).strip():
        tmpl = (getattr(en, "SCHOOL_BANNER_STRINGS", {}) or {}).get(norm, norm)
    text = str(tmpl)
    if kwargs:
        try:
            text = text.format(**kwargs)
        except (KeyError, ValueError, IndexError):
            pass
    return text


def get_combat_bridge_label(key: str, language: str = "en", **kwargs: Any) -> str:
    """Return a localized Combat Overhaul / M4 Bridge label or template with English fallback."""
    norm = str(key or "").strip()
    if not norm:
        return ""
    lang_code = (language or "en").lower().strip().split("-")[0][:2]
    mod = LOCALES.get(lang_code, en)
    strings = getattr(mod, "COMBAT_BRIDGE_LABELS", {}) or {}
    tmpl = strings.get(norm)
    if tmpl is None or not str(tmpl).strip():
        tmpl = (getattr(en, "COMBAT_BRIDGE_LABELS", {}) or {}).get(norm, norm)
    text = str(tmpl)
    if kwargs:
        try:
            text = text.format(**kwargs)
        except (KeyError, ValueError, IndexError):
            pass
    return text


def get_equipment_quality_label(
    quality_tier: str,
    *,
    genre_family: str = "fantasy",
    item_category: str = "gear",
    language: str = "en",
) -> str:
    """Return a localized 4x4 quality label by genre family and item category with English fallback."""
    q = str(quality_tier or "standard").strip().lower()
    fam = str(genre_family or "fantasy").strip().lower()
    cat = str(item_category or "gear").strip().lower()
    lang_code = (language or "en").lower().strip().split("-")[0][:2]
    for mod in (LOCALES.get(lang_code, en), en):
        table = getattr(mod, "QUALITY_LABELS_BY_GENRE", {}) or {}
        fam_map = table.get(fam) or table.get("fantasy") or {}
        eff_cat = cat if cat in fam_map else ("clothing" if cat == "props" else "gear")
        val = (fam_map.get(eff_cat) or fam_map.get("gear") or {}).get(q)
        if val:
            return str(val)
    return q.replace("_", " ").title()


def get_equipment_enchantment_label(
    enchantment_tier: str,
    *,
    ench_family: str = "fantasy",
    language: str = "en",
) -> str:
    """Return a localized 4x4 enchantment label by genre family with English fallback."""
    e = str(enchantment_tier or "none").strip().lower()
    fam = str(ench_family or "fantasy").strip().lower()
    lang_code = (language or "en").lower().strip().split("-")[0][:2]
    for mod in (LOCALES.get(lang_code, en), en):
        table = getattr(mod, "ENCHANTMENT_LABELS_BY_GENRE", {}) or {}
        fam_map = table.get(fam) or table.get("fantasy") or {}
        val = fam_map.get(e)
        if val:
            return str(val)
    return e.replace("_", " ").title()


def get_weapon_archetype_label(archetype: str, language: str = "en") -> str:
    """Return a localized weapon archetype label with English fallback."""
    arch = str(archetype or "").strip().lower()
    if not arch:
        return ""
    lang_code = (language or "en").lower().strip().split("-")[0][:2]
    mod = LOCALES.get(lang_code, en)
    labels = getattr(mod, "WEAPON_ARCHETYPE_LABELS", {}) or {}
    val = labels.get(arch) or (getattr(en, "WEAPON_ARCHETYPE_LABELS", {}) or {}).get(arch)
    return str(val) if val else arch.replace("_", " ").title()


def get_equipment_ui_label(key: str, language: str = "en") -> str:
    """Return a localized equipment UI/profile label with English fallback."""
    norm = str(key or "").strip().lower()
    if not norm:
        return ""
    lang_code = (language or "en").lower().strip().split("-")[0][:2]
    mod = LOCALES.get(lang_code, en)
    labels = getattr(mod, "EQUIPMENT_UI_LABELS", {}) or {}
    val = labels.get(norm) or (getattr(en, "EQUIPMENT_UI_LABELS", {}) or {}).get(norm)
    return str(val) if val else norm.replace("_", " ").title()


def get_workshop_ui_label(key: str, language: str = "en") -> str:
    """Return a localized workshop UI/status label with English fallback."""
    norm = str(key or "").strip().lower()
    if not norm:
        return ""
    lang_code = (language or "en").lower().strip().split("-")[0][:2]
    mod = LOCALES.get(lang_code, en)
    labels = getattr(mod, "WORKSHOP_UI_LABELS", {}) or {}
    val = labels.get(norm) or (getattr(en, "WORKSHOP_UI_LABELS", {}) or {}).get(norm)
    return str(val) if val else norm.replace("_", " ").title()


def get_merchant_ui_label(key: str, language: str = "en", **kwargs: Any) -> str:
    """Return a localized Merchant v2 UI/greeting/hint string across all 5 languages."""
    norm = str(key or "").strip()
    if not norm:
        return ""
    lang_code = (language or "en").lower().strip().split("-")[0][:2]
    mod = LOCALES.get(lang_code, en)
    labels = getattr(mod, "MERCHANT_V2_TEXT", {}) or {}
    tmpl = labels.get(norm)
    if tmpl is None or not str(tmpl).strip():
        tmpl = (getattr(en, "MERCHANT_V2_TEXT", {}) or {}).get(norm, norm)
    text = str(tmpl)
    if kwargs:
        try:
            text = text.format(**kwargs)
        except (KeyError, ValueError, IndexError):
            pass
    return text


def translate_intimate_preference(pref_id: str, language: str = "en") -> str:
    """Translate a canonical intimate preference ID into the target language (en, pl, ms, de, zh)."""
    norm = str(pref_id or "").strip().lower()
    if not norm:
        return ""
    lang_code = (language or "en").lower().strip().split("-")[0][:2]
    mod = LOCALES.get(lang_code, en)
    labels = getattr(mod, "INTIMATE_PREFERENCE_LABELS", {}) or {}
    if norm in labels:
        return str(labels[norm])
    return str((getattr(en, "INTIMATE_PREFERENCE_LABELS", {}) or {}).get(norm, norm))


__all__ = [
    "SUPPORTED_LOCALES",
    "LOCALES",
    "ALL_AFFIX_TRANSLATIONS",
    "CANONICAL_AFFIX_LOOKUP",
    "translate_affix",
    "canonicalize_affix",
    "ICON_KEYWORDS",
    "get_icon_keywords",
    "TWO_HANDED_KEYWORDS",
    "TWO_HANDED_ARCHETYPES",
    "get_all_item_lemmas",
    "ALL_DIALOGUE_EXIT_PHRASES",
    "ALL_DIALOGUE_INIT_PREFIXES",
    "format_speak_with_companion_label",
    "format_speak_with_npc_label",
    "format_overhear_pair_label",
    "format_contact_exchange_label",
    "get_contact_exchange_keywords",
    "ALL_MOVEMENT_PREFIXES",
    "get_all_dialogue_exit_phrases",
    "get_all_dialogue_init_prefixes",
    "get_all_movement_prefixes",
    "get_folklore_sanctuary_label",
    "SPIRIT_COURT_LABELS",
    "get_spirit_court_label",
    "get_quest_ui_label",
    "format_quest_travel_label",
    "format_quest_dialogue_handoff_label",
    "get_anomalous_site_ui_label",
    "get_stature_label",
    "get_physique_label",
    "get_asset_texture_label",
    "get_species_surface_label",
    "get_rear_size_label",
    "get_rear_texture_label",
    "get_body_preference_label",
    "get_excitement_status_label",
    "get_room_anchor_label",
    "format_room_anchor_template",
    "format_talking_with_label",
    "is_dialogue_focal_label",
    "get_phone_device_name",
    "get_seasonal_ui_label",
    "get_combat_sim_text",
    "get_desire_room_text",
    "get_living_world_message",
    "get_weather_front_label",
    "format_weather_front_advisory",
    "get_calendar_c2_label",
    "NPC_DRIVE_LABELS",
    "INTIMACY_STAGE_LABELS",
    "INTIMATE_AXIS_LABELS",
    "get_npc_drive_label",
    "get_intimacy_stage_label",
    "get_intimate_axis_label",
    "get_academic_string",
    "get_school_banner_string",
    "get_combat_bridge_label",
    "get_equipment_quality_label",
    "get_equipment_enchantment_label",
    "get_weapon_archetype_label",
    "get_equipment_ui_label",
    "get_workshop_ui_label",
    "get_merchant_ui_label",
    "translate_intimate_preference",
    "en",
    "pl",
    "ms",
    "zh",
    "de",
]
