"""mechanics/combat/custom_classifier.py

Deterministic zero-LLM 5-locale keyword classifier for custom player combat
inputs, inventory-gated item matching, and interactive room prop detection.
"""
from __future__ import annotations

import importlib
import re
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from mechanics.items.consumables import is_combat_quick_belt_consumable

from .initiative import ACTION_PRIORITY

_SUPPORTED_LOCALES: Tuple[str, ...] = ("en", "pl", "ms", "de", "zh")
_ACTION_CLASSES: Tuple[str, ...] = ("flee", "magic", "defend", "heavy", "quick", "parley")
_CONSUMABLE_VERB_CLASSES: Tuple[str, ...] = ("coat", "throw", "use", "eat_drink", "share")

_ENGLISH_CONSUMABLE_VERB_FALLBACK: Dict[str, Tuple[str, ...]] = {
    "coat": ("coat", "apply coating", "imbue weapon", "poison blade", "venom blade", "oil blade", "grease blade"),
    "throw": ("throw", "toss", "hurl", "lob", "detonate", "pop smoke"),
    "use": ("use", "drink", "swallow", "inject", "pop", "quaff", "chug", "gulp"),
    "eat_drink": ("eat", "sip", "chew", "bite", "snack", "consume", "dine", "feast"),
    "share": ("share", "split", "offer drink", "offer meal", "toast"),
}

_BUILTIN_KEYWORDS: Dict[str, Dict[str, Tuple[str, ...]]] = {
    "en": {
        "flee": ("flee", "run away", "escape", "retreat", "disengage", "bolt away", "bolt out", "dash out", "bail out", "withdraw"),
        "magic": (
            "cast", "snap cast", "snap-cast", "quick cast", "quick-cast",
            "spell", "cantrip", "incantation", "conjure", "channel",
            "firebolt", "shadow bolt", "ice shard", "lightning", "arcane",
            "spark jolt", "water jet", "stone spike", "gale blade", "mind spike",
            "radiant spark", "venom dart", "mend", "aegis ward", "weaken hex",
        ),
        "defend": ("defend", "guard", "brace", "block", "parry", "shield", "duck", "crouch", "take cover", "cover", "behind", "hide", "dodge", "shelter", "hunker"),
        "heavy": ("heavy", "overhead", "smash", "slam", "cleave", "wind up", "crush", "charge", "haymaker", "power strike", "full force", "all-out", "brutal", "sweeping", "lunging cleave"),
        "quick": ("quick", "fast", "swift", "jab", "snap", "dart", "feint", "rapid", "flick", "poke", "stab fast", "nimble", "light strike"),
        "parley": ("parley", "talk", "reason", "negotiate", "calm", "surrender", "persuade", "truce", "plead", "taunt", "distract", "appease"),
    },
    "pl": {
        "flee": ("uciekaj", "uciec", "uciekam", "ucieczka", "odwrót", "wycofaj", "wycofuję", "wiej", "zmykam"),
        "magic": (
            "rzuć czar", "rzucam czar", "czar", "zaklęcie", "magia", "ognista strzała",
            "ognista kula", "pocisk cienia", "lodowy odłamek", "uzdrowienie", "klątwa",
        ),
        "defend": ("schowaj", "ukryj", "osłoń", "osłona", "osłoną", "blok", "blokuj", "unik", "unikaj", "garda", "obrona", "broń się", "schyl", "za ladą", "za osłoną", "zasłona", "tarcza", "paruj"),
        "heavy": ("potężny", "potężnie", "zamach", "zmiażdż", "uderzenie z góry", "rozłup", "szarża", "ciężki", "ciężko", "z całej siły", "gruchoczący"),
        "quick": ("szybki", "szybko", "pchnięcie", "szybkie cięcie", "błyskawicz", "krótki cios", "zwinny", "żądło", "dźgnięcie"),
        "parley": ("rozmawiaj", "negocjuj", "uspokój", "pertraktuj", "poddaj", "przekonaj", "rozmowa", "rozejm", "zaczep", "prowokuj"),
    },
    "ms": {
        "flee": ("lari", "cabut", "undur", "melarikan", "berundur", "lepas diri", "beredar cepat"),
        "magic": (
            "lontar sihir", "sihir", "jampi", "mantera", "seru", "bola api",
            "panah bayang", "serpihan ais", "sembuh", "sumpahan",
        ),
        "defend": ("elak", "tahan", "perisai", "tunduk", "sembunyi", "di balik", "berlindung", "lindung", "pertahan", "tepis", "lindung diri"),
        "heavy": ("kuat", "hayun", "hentam", "pukul kuat", "rempuh", "hancur", "tebasan berat", "serbu", "sekuat hati", "hentak"),
        "quick": ("cepat", "pantas", "tikam", "tusuk", "tumbuk laju", "cergas", "kilat", "cucuk"),
        "parley": ("pujuk", "runding", "bincang", "tenang", "menyerah", "rayu", "damai", "ejek", "cakap"),
    },
    "de": {
        "flee": ("fliehen", "fliehe", "flucht", "rückzug", "weglaufen", "laufe weg", "entkommen", "zurückziehen", "absetzen"),
        "magic": (
            "wirke", "zauber", "zaubere", "spruch", "magie", "feuerblitz",
            "schattenblitz", "eissplitter", "heilung", "fluch",
        ),
        "defend": ("hinter", "ducken", "ducke", "schutz", "deckung", "abwehr", "abwehren", "parier", "blocken", "blocke", "schild", "ausweich", "versteck", "verteidig", "in deckung"),
        "heavy": ("wuchtig", "schwer", "schmetter", "niederschmetter", "überkopf", "hieb", "zerschmetter", "stürm", "voller wucht", "brutal"),
        "quick": ("schnell", "rasch", "blitz", "stich", "flink", "stoß", "kurzer", "zustoßen", "leichter schlag"),
        "parley": ("verhandel", "rede", "beruhig", "aufgeb", "überred", "waffenstillstand", "spotten", "ablenken", "besänftig"),
    },
    "zh": {
        "flee": ("逃跑", "撤退", "逃走", "脱身", "逃离", "溜走", "撤离"),
        "magic": (
            "施法", "法术", "咒语", "火矢", "火球", "暗影箭",
            "冰锥", "闪电", "治疗", "诅咒", "召唤",
        ),
        "defend": ("防御", "格挡", "掩体", "躲", "闪避", "招架", "护住", "蹲下", "架住", "防备", "躲避", "掩护"),
        "heavy": ("重击", "劈砍", "猛砸", "猛击", "蓄力", "全力", "横扫", "重劈", "冲锋", "砸下"),
        "quick": ("快速", "疾刺", "快攻", "突刺", "轻击", "迅捷", "闪击", "刺击", "快斩"),
        "parley": ("谈判", "说服", "安抚", "交涉", "投降", "劝说", "停战", "挑衅", "周旋"),
    },
}

_ENGLISH_CAST_MODE_FALLBACK: Dict[str, Tuple[str, ...]] = {
    "snap": ("snap cast", "snap-cast", "quick cast", "quick-cast", "quick pulse"),
    "standard": ("standard cast", "standard tempo"),
    "overcast": ("overcast", "overcharge", "over-cast", "empower cast", "overdrive"),
}

_PROP_STOPWORDS: frozenset[str] = frozenset({
    "the", "and", "with", "behind", "from", "into", "over", "under", "near",
    "old", "new", "big", "small", "oak", "iron", "wood", "wooden", "stone",
    "reinforced", "cover", "large", "heavy", "broken", "dusty", "der", "die",
    "das", "den", "za", "na", "di", "ke",
})

_CLASS_TO_PRIORITY: Dict[str, int] = {
    "quick": ACTION_PRIORITY["quick"],
    "defend": ACTION_PRIORITY["defend"],
    "heavy": ACTION_PRIORITY["heavy"],
    "flee": ACTION_PRIORITY["flee"],
    "parley": ACTION_PRIORITY["parley"],
    "magic": ACTION_PRIORITY["standard"],
    "standard": ACTION_PRIORITY["standard"],
}


def _normalize_locale(language: str) -> str:
    raw = str(language or "en").strip().lower()
    short = raw.split("-")[0].split("_")[0]
    return short if short in _SUPPORTED_LOCALES else "en"


def _load_locale_keywords(language: str) -> Dict[str, Tuple[str, ...]]:
    """Merge optional `localization.<lang>` combat classifier dicts over built-in fallbacks."""
    lang = _normalize_locale(language)
    merged: Dict[str, List[str]] = {
        cls: list(words) for cls, words in _BUILTIN_KEYWORDS["en"].items()
    }
    if lang != "en":
        for cls, words in _BUILTIN_KEYWORDS.get(lang, {}).items():
            for w in words:
                if w not in merged[cls]:
                    merged[cls].append(w)

    try:
        loc_mod = importlib.import_module(f"localization.{lang}")
    except ImportError:
        loc_mod = None

    if loc_mod is not None:
        ext_table = getattr(loc_mod, "COMBAT_CLASSIFIER_KEYWORDS", None)
        if isinstance(ext_table, Mapping):
            for cls in _ACTION_CLASSES:
                ext_words = ext_table.get(cls)
                if isinstance(ext_words, (list, tuple, set)):
                    # Prefer locale-provided keywords ahead of built-in defaults
                    prioritized = [
                        str(w).strip().lower()
                        for w in ext_words
                        if str(w).strip() and not (cls == "flee" and str(w).strip().lower() == "bolt")
                    ]
                    for w in merged[cls]:
                        if w not in prioritized:
                            prioritized.append(w)
                    merged[cls] = prioritized

    return {cls: tuple(words) for cls, words in merged.items()}


def _load_consumable_verb_keywords(language: str) -> Dict[str, Tuple[str, ...]]:
    """Read optional `localization.<lang>.CONSUMABLE_VERB_KEYWORDS` with English fallback."""
    lang = _normalize_locale(language)
    merged: Dict[str, List[str]] = {
        cls: list(words) for cls, words in _ENGLISH_CONSUMABLE_VERB_FALLBACK.items()
    }
    try:
        loc_mod = importlib.import_module(f"localization.{lang}")
    except ImportError:
        loc_mod = None

    ext_verbs = getattr(loc_mod, "CONSUMABLE_VERB_KEYWORDS", _ENGLISH_CONSUMABLE_VERB_FALLBACK) if loc_mod is not None else _ENGLISH_CONSUMABLE_VERB_FALLBACK
    if isinstance(ext_verbs, Mapping):
        for cls in _CONSUMABLE_VERB_CLASSES:
            ext_words = ext_verbs.get(cls)
            if isinstance(ext_words, (list, tuple, set)):
                prioritized = [str(w).strip().lower() for w in ext_words if str(w).strip()]
                for w in merged[cls]:
                    if w not in prioritized:
                        prioritized.append(w)
                merged[cls] = prioritized

    return {cls: tuple(words) for cls, words in merged.items()}


def _load_cast_mode_keywords(language: str) -> Dict[str, Tuple[str, ...]]:
    """Read `localization.<lang>.COMBAT_CAST_MODE_KEYWORDS` with English fallback."""
    lang = _normalize_locale(language)
    merged: Dict[str, List[str]] = {
        mode: list(words) for mode, words in _ENGLISH_CAST_MODE_FALLBACK.items()
    }
    try:
        en_mod = importlib.import_module("localization.en")
    except ImportError:
        en_mod = None
    if en_mod is not None:
        en_table = getattr(en_mod, "COMBAT_CAST_MODE_KEYWORDS", None)
        if isinstance(en_table, Mapping):
            for mode in ("snap", "standard", "overcast"):
                for w in (en_table.get(mode) or ()):
                    w_low = str(w).strip().lower()
                    if w_low and w_low not in merged[mode]:
                        merged[mode].insert(0, w_low)

    if lang != "en":
        try:
            loc_mod = importlib.import_module(f"localization.{lang}")
        except ImportError:
            loc_mod = None
        if loc_mod is not None:
            ext_table = getattr(loc_mod, "COMBAT_CAST_MODE_KEYWORDS", None)
            if isinstance(ext_table, Mapping):
                for mode in ("snap", "standard", "overcast"):
                    ext_words = ext_table.get(mode)
                    if isinstance(ext_words, (list, tuple, set)):
                        prioritized = [str(w).strip().lower() for w in ext_words if str(w).strip()]
                        for w in merged[mode]:
                            if w not in prioritized:
                                prioritized.append(w)
                        merged[mode] = prioritized

    return {mode: tuple(words) for mode, words in merged.items()}


def _detect_consumable_verb(norm_text: str, lang: str, *, is_cjk: bool) -> Optional[str]:
    verb_table = _load_consumable_verb_keywords(lang)
    for verb_cls in _CONSUMABLE_VERB_CLASSES:
        for phrase in verb_table.get(verb_cls, ()):
            if _phrase_matches(norm_text, phrase, is_cjk=is_cjk):
                return verb_cls
    return None


def _extract_consumable_item_hint(
    norm_text: str,
    lang: str,
    verb_cls: Optional[str],
    *,
    is_cjk: bool,
) -> Optional[str]:
    if not verb_cls:
        return None
    verb_table = _load_consumable_verb_keywords(lang)
    phrases = sorted(verb_table.get(verb_cls, ()), key=len, reverse=True)
    for phrase in phrases:
        p = phrase.strip().lower()
        if not p:
            continue
        if is_cjk or any("\u4e00" <= ch <= "\u9fff" for ch in p):
            idx = norm_text.find(p)
            if idx != -1:
                rest = norm_text[idx + len(p):].strip(" .!?,;:")
                rest = re.sub(r"^(?:的|一瓶|一杯|一颗|一个|一块|一些)", "", rest).strip()
                if rest:
                    return rest
        else:
            m = re.search(rf"(?<![a-zA-Z0-9\u00C0-\u024F]){re.escape(p)}\b\s*(.+)$", norm_text)
            if m:
                rest = m.group(1).strip(" .!?,;:")
                rest = re.sub(
                    r"^(?:(?:a|an|the|my|some|with|using|blade\s+with|weapon\s+with|miecz|ostrze|pedang\s+dengan|klinge\s+mit|schwert\s+mit)\s+)+",
                    "",
                    rest,
                    flags=re.IGNORECASE,
                ).strip()
                if rest:
                    return rest
    return None


def _detect_cast_mode(norm_text: str, lang: str, *, is_cjk: bool) -> Optional[str]:
    mode_table = _load_cast_mode_keywords(lang)
    for mode in ("overcast", "snap", "standard"):
        for phrase in mode_table.get(mode, ()):
            if _phrase_matches(norm_text, phrase, is_cjk=is_cjk):
                return mode
    return None


def _extract_spell_hint(
    norm_text: str,
    lang: str,
    *,
    matched_spell_id: Optional[str],
    detected_cast_mode: Optional[str],
    has_magic_keyword: bool,
    is_cjk: bool,
) -> Optional[str]:
    if matched_spell_id:
        return matched_spell_id
    if not (has_magic_keyword or detected_cast_mode in ("snap", "overcast")):
        return None
    phrases: List[str] = []
    if detected_cast_mode:
        mode_tbl = _load_cast_mode_keywords(lang)
        phrases.extend(mode_tbl.get(detected_cast_mode, ()))
    if has_magic_keyword:
        kw_tbl = _load_locale_keywords(lang)
        phrases.extend(kw_tbl.get("magic", ()))
    for phrase in sorted({p.strip().lower() for p in phrases if p.strip()}, key=len, reverse=True):
        if is_cjk or any("\u4e00" <= ch <= "\u9fff" for ch in phrase):
            idx = norm_text.find(phrase)
            if idx != -1:
                rest = norm_text[idx + len(phrase):].strip(" .!?,;:-")
                if rest:
                    return rest
        else:
            m = re.search(rf"(?<![a-zA-Z0-9\u00C0-\u024F]){re.escape(phrase)}(?:\s+|$)(.+)$", norm_text)
            if m:
                rest = m.group(1).strip(" .!?,;:-")
                rest = re.sub(r"^(?:spell|czar|zaklęcie|sihir|zauber|of|with|on|at)\s+", "", rest).strip()
                if rest:
                    return rest
    return None


def _match_known_spell_name(norm_text: str, *, is_cjk: bool) -> Optional[str]:
    try:
        from mechanics.magic.spells.registry import SPELL_REGISTRY
    except Exception:
        return None
    for sid, sp in SPELL_REGISTRY.items():
        if not isinstance(sp, Mapping):
            continue
        sp_name = str(sp.get("name") or "").strip().lower()
        if sp_name and len(sp_name) >= 4 and _phrase_matches(norm_text, sp_name, is_cjk=is_cjk):
            return str(sid)
    return None


def _phrase_matches(norm_text: str, phrase: str, *, is_cjk: bool = False) -> bool:
    p = phrase.strip().lower()
    if not p:
        return False
    if is_cjk or any("\u4e00" <= ch <= "\u9fff" for ch in p):
        return p in norm_text
    # Prefix-tolerant word boundary so inflections (e.g. ducking/fliehe/ausweichen) match cleanly
    pattern = rf"(?<![a-zA-Z0-9\u00C0-\u024F]){re.escape(p)}"
    if " " in p:
        return bool(re.search(pattern, norm_text))
    return bool(re.search(pattern, norm_text))


def _match_inventory_item(
    norm_text: str,
    inventory_items: Optional[Sequence[Mapping[str, Any]]],
    *,
    is_cjk: bool,
) -> Optional[Dict[str, Any]]:
    if not inventory_items:
        return None
    best_match: Optional[Dict[str, Any]] = None
    best_len = 0
    for item in inventory_items:
        if not isinstance(item, Mapping):
            continue
        name = str(item.get("name") or item.get("item_name") or "").strip()
        if not name:
            continue
        name_low = name.lower()
        if _phrase_matches(norm_text, name_low, is_cjk=is_cjk) and len(name_low) > best_len:
            best_match = dict(item)
            best_len = len(name_low)
    return best_match


def _match_room_prop(
    norm_text: str,
    room_props: Optional[Sequence[Any]],
    *,
    is_cjk: bool,
) -> Optional[Dict[str, Any]]:
    if not room_props:
        return None
    best_match: Optional[Dict[str, Any]] = None
    best_score = 0
    for prop in room_props:
        if isinstance(prop, Mapping):
            prop_dict = dict(prop)
            name = str(prop.get("name") or prop.get("label") or prop.get("id") or "").strip()
        elif isinstance(prop, str) and prop.strip():
            prop_dict = {"name": prop.strip()}
            name = prop.strip()
        else:
            continue
        if not name:
            continue
        name_low = name.lower()
        if _phrase_matches(norm_text, name_low, is_cjk=is_cjk):
            score = len(name_low) + 100
            if score > best_score:
                best_match = prop_dict
                best_score = score
            continue
        if not is_cjk:
            for token in re.findall(r"[a-zA-Z0-9\u00C0-\u024F]{4,}", name_low):
                if token in _PROP_STOPWORDS:
                    continue
                if _phrase_matches(norm_text, token, is_cjk=False) and len(token) > best_score:
                    best_match = prop_dict
                    best_score = len(token)
    return best_match


def classify_custom_combat_action(
    text: str,
    *,
    language: str = "en",
    inventory_items: list[dict] | None = None,
    room_props: list[dict] | None = None,
) -> dict[str, Any]:
    """Deterministically classify a free-text combat action across 5 locales with zero LLM calls."""
    norm_text = re.sub(r"\s+", " ", str(text or "").strip().lower())
    lang = _normalize_locale(language)
    is_cjk = lang == "zh" or any("\u4e00" <= ch <= "\u9fff" for ch in norm_text)

    if not norm_text:
        return {
            "action_class": "standard",
            "action_priority": ACTION_PRIORITY["standard"],
            "matched_item": None,
            "matched_prop": None,
            "cast_mode": "standard",
            "zero_llm": True,
        }

    matched_item = _match_inventory_item(norm_text, inventory_items, is_cjk=is_cjk)
    matched_prop = _match_room_prop(norm_text, room_props, is_cjk=is_cjk)
    detected_cast_mode = _detect_cast_mode(norm_text, lang, is_cjk=is_cjk)
    detected_consumable_verb = _detect_consumable_verb(norm_text, lang, is_cjk=is_cjk)
    extracted_item_hint = (
        str(matched_item.get("name") or matched_item.get("item_name") or "").strip()
        if matched_item is not None
        else _extract_consumable_item_hint(norm_text, lang, detected_consumable_verb, is_cjk=is_cjk)
    )

    if matched_item is not None:
        if not is_combat_quick_belt_consumable(matched_item):
            out_blocked: Dict[str, Any] = {
                "action_class": "item_blocked",
                "action_priority": ACTION_PRIORITY["standard"],
                "matched_item": matched_item,
                "matched_prop": matched_prop,
                "cast_mode": detected_cast_mode or "standard",
                "combat_blocked": True,
                "blocked_reason": "ooc_only_consumable",
                "zero_llm": True,
            }
            if detected_consumable_verb is not None:
                out_blocked["consumable_verb"] = detected_consumable_verb
            if extracted_item_hint:
                out_blocked["item_hint"] = extracted_item_hint
            return out_blocked
        is_quick_belt = bool(
            matched_item.get("quick_belt")
            or matched_item.get("is_quick_belt")
            or matched_item.get("belt_slot") is not None
        )
        out_item: Dict[str, Any] = {
            "action_class": "item",
            "action_priority": ACTION_PRIORITY["quick_belt"] if is_quick_belt else ACTION_PRIORITY["standard"],
            "matched_item": matched_item,
            "matched_prop": matched_prop,
            "cast_mode": detected_cast_mode or "standard",
            "zero_llm": True,
        }
        if detected_consumable_verb is not None:
            out_item["consumable_verb"] = detected_consumable_verb
        if extracted_item_hint:
            out_item["item_hint"] = extracted_item_hint
        return out_item

    keywords = _load_locale_keywords(lang)
    matched_spell_id = _match_known_spell_name(norm_text, is_cjk=is_cjk)
    for action_class in _ACTION_CLASSES:
        matched_kw = any(
            _phrase_matches(norm_text, phrase, is_cjk=is_cjk)
            for phrase in keywords.get(action_class, ())
        )
        if action_class == "magic" and (matched_kw or matched_spell_id is not None):
            eff_cm = detected_cast_mode or "standard"
            magic_prio = (
                ACTION_PRIORITY["quick"]
                if eff_cm == "snap"
                else (ACTION_PRIORITY["heavy"] if eff_cm == "overcast" else ACTION_PRIORITY["standard"])
            )
            out_magic: Dict[str, Any] = {
                "action_class": "magic",
                "action_priority": magic_prio,
                "matched_item": None,
                "matched_prop": matched_prop,
                "cast_mode": eff_cm,
                "zero_llm": True,
            }
            if matched_spell_id is not None:
                out_magic["matched_spell_id"] = matched_spell_id
            sp_hint_m = _extract_spell_hint(
                norm_text,
                lang,
                matched_spell_id=matched_spell_id,
                detected_cast_mode=detected_cast_mode,
                has_magic_keyword=matched_kw,
                is_cjk=is_cjk,
            )
            if sp_hint_m:
                out_magic["spell_hint"] = sp_hint_m
            if detected_consumable_verb is not None:
                out_magic["consumable_verb"] = detected_consumable_verb
            if extracted_item_hint:
                out_magic["item_hint"] = extracted_item_hint
            return out_magic
        if matched_kw:
            out_kw: Dict[str, Any] = {
                "action_class": action_class,
                "action_priority": _CLASS_TO_PRIORITY[action_class],
                "matched_item": None,
                "matched_prop": matched_prop,
                "cast_mode": detected_cast_mode or "standard",
                "zero_llm": True,
            }
            if detected_consumable_verb is not None:
                out_kw["consumable_verb"] = detected_consumable_verb
            if extracted_item_hint:
                out_kw["item_hint"] = extracted_item_hint
            return out_kw

    out_std: Dict[str, Any] = {
        "action_class": "standard",
        "action_priority": ACTION_PRIORITY["standard"],
        "matched_item": None,
        "matched_prop": matched_prop,
        "cast_mode": detected_cast_mode or "standard",
        "zero_llm": True,
    }
    sp_hint_std = _extract_spell_hint(
        norm_text,
        lang,
        matched_spell_id=matched_spell_id,
        detected_cast_mode=detected_cast_mode,
        has_magic_keyword=False,
        is_cjk=is_cjk,
    )
    if sp_hint_std:
        out_std["spell_hint"] = sp_hint_std
    if detected_consumable_verb is not None:
        out_std["consumable_verb"] = detected_consumable_verb
    if extracted_item_hint:
        out_std["item_hint"] = extracted_item_hint
    return out_std


__all__ = ["classify_custom_combat_action"]
