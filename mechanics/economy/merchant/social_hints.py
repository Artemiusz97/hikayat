"""Fog-of-War social/outfit/bestiary shop hints and 5-locale clerk greetings.

Belongs here: pure Layer-2 badge attachment using ONLY discovered contact likes, active
pending outfit requests, and discovered bestiary weaknesses, plus deterministic 5-locale
clerk greetings. Does not belong here: SQLite queries, HTTP handlers, or raw unmasked reads.
"""
from __future__ import annotations

import json
import re
from typing import Any, Mapping, Sequence, TYPE_CHECKING

import localization
from mechanics.items.envelope import extract_item_envelope
from mechanics.system.elements import CANONICAL_ELEMENTS, resolve_canonical_element

if TYPE_CHECKING:
    from .spatial import VendorDescriptor

_INACTIVE_OUTFIT_STATUSES: frozenset[str] = frozenset({
    "complied_immediate",
    "complied_violation",
    "fulfilled",
    "completed",
    "refused",
    "cancelled",
    "canceled",
    "expired",
})

_GENERIC_OUTFIT_WORDS: frozenset[str] = frozenset({
    "a", "an", "the", "some", "new", "nice", "cute", "pretty", "something",
    "outfit", "clothes", "clothing", "wear", "attire", "casual", "formal",
    "date", "sleepwear", "duty", "my", "your", "this", "that", "for", "with",
})

_SEVERE_COLD_STATES: frozenset[str] = frozenset({
    "blizzard", "heavy_snow", "light_snow", "snow", "frost", "cold_snap", "freezing",
})
_SEVERE_RAIN_STATES: frozenset[str] = frozenset({
    "heavy_rain", "thunderstorm", "storm", "monsoon", "typhoon", "rain", "light_rain",
})
_SEVERE_HEAT_STATES: frozenset[str] = frozenset({
    "heatwave", "scorching", "drought", "extreme_heat",
})

_COMBAT_NAME_ELEMENT_HINTS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b(?:frost|ice|cryo|glacial|blizzard|chill)\b", re.IGNORECASE), "ice"),
    (re.compile(r"\b(?:flame|fire|ember|pyro|inferno|blaze|cinder)\b", re.IGNORECASE), "fire"),
    (re.compile(r"\b(?:shock|lightning|thunder|arc|volt|emp|storm)\b", re.IGNORECASE), "electric"),
    (re.compile(r"\b(?:venom|poison|toxic|acid|caustic|bio|blight)\b", re.IGNORECASE), "bio"),
    (re.compile(r"\b(?:aqua|hydro|tidal|water)\b", re.IGNORECASE), "water"),
    (re.compile(r"\b(?:gale|wind|zephyr|aero|tempest)\b", re.IGNORECASE), "wind"),
    (re.compile(r"\b(?:terra|stone|earth|quake)\b", re.IGNORECASE), "earth"),
    (re.compile(r"\b(?:holy|sacred|radiant|sunlight|consecrated|blessed)\b", re.IGNORECASE), "holy"),
    (re.compile(r"\b(?:shadow|dark|void|umbral|necrotic)\b", re.IGNORECASE), "dark"),
    (re.compile(r"\b(?:psionic|psychic|neural|cognito|mind)\b", re.IGNORECASE), "psychic"),
    (re.compile(r"\b(?:arcane|aether|mana|rift)\b", re.IGNORECASE), "arcane"),
)

_ARCHETYPE_GREETING_KEYS: dict[str, str] = {
    "weapon_merchant": "greeting_arch_weapons",
    "weaponsmith": "greeting_arch_weapons",
    "blacksmith": "greeting_arch_weapons",
    "armor_merchant": "greeting_arch_armor",
    "armorer": "greeting_arch_armor",
    "potion_merchant": "greeting_arch_potion",
    "magic_merchant": "greeting_arch_magic",
    "spellbook_merchant": "greeting_arch_spellbook",
    "food_merchant": "greeting_arch_food",
    "restaurant_merchant": "greeting_arch_food",
    "cafe_merchant": "greeting_arch_cafe",
    "tavern_merchant": "greeting_arch_tavern",
    "nightclub_merchant": "greeting_arch_tavern",
    "clothes_merchant": "greeting_arch_clothes",
    "brand_clothes_merchant": "greeting_arch_clothes",
    "accessories_merchant": "greeting_arch_accessories",
    "gift_merchant": "greeting_arch_gift",
    "adult_store_merchant": "greeting_arch_adult",
    "school_merchant": "greeting_arch_school",
    "student_merchant": "greeting_arch_school",
    "club_merchant": "greeting_arch_school",
    "convenience_merchant": "greeting_arch_convenience",
    "night_market_merchant": "greeting_arch_default",
    "kitsune_spirit_merchant": "greeting_arch_spirit",
    "bunian_pusaka_merchant": "greeting_arch_spirit",
    "crossroads_bazaar_merchant": "greeting_arch_spirit",
    "quartermaster": "greeting_arch_quartermaster",
    "faction_quartermaster": "greeting_arch_quartermaster",
}

_STAT_TAG_CLEAN_RE = re.compile(
    r"\[(?:ITEM_JSON|GEAR_JSON|CONSUMABLE_JSON|SPELLBOOK_JSON|DIGITAL_JSON)\][^\n]*",
    re.IGNORECASE,
)


def _safe_dict(raw: Any) -> dict[str, Any]:
    if isinstance(raw, Mapping):
        return dict(raw)
    if isinstance(raw, str) and raw.strip().startswith("{"):
        try:
            parsed = json.loads(raw)
            return dict(parsed) if isinstance(parsed, Mapping) else {}
        except (ValueError, TypeError):
            return {}
    return {}


def _safe_str_list(raw: Any) -> list[str]:
    if isinstance(raw, str):
        s = raw.strip()
        if s.startswith("["):
            try:
                raw = json.loads(s)
            except (ValueError, TypeError):
                return [s] if s else []
        else:
            return [s] if s else []
    if isinstance(raw, (list, tuple, set)):
        return [str(x).strip() for x in raw if str(x or "").strip()]
    return []


def _has_false_met_flag(mapping: Mapping[str, Any]) -> bool:
    for key in ("is_met", "met"):
        if key in mapping and mapping[key] is not None:
            val = mapping[key]
            if isinstance(val, str):
                if val.strip().lower() in ("0", "false", "no", ""):
                    return True
            elif val in (False, 0):
                return True
    return False


def _has_true_hidden_flag(mapping: Mapping[str, Any]) -> bool:
    for key in ("is_unmet", "is_hidden", "hidden", "is_hidden_village", "undiscovered"):
        val = mapping.get(key)
        if isinstance(val, str):
            if val.strip().lower() in ("1", "true", "yes"):
                return True
        elif bool(val):
            return True
    return False


def _is_contact_met(contact: Mapping[str, Any]) -> bool:
    if not isinstance(contact, Mapping):
        return False
    if _has_false_met_flag(contact) or _has_true_hidden_flag(contact):
        return False
    basic = _safe_dict(contact.get("basic_info") or contact.get("basic_info_json"))
    if basic and (_has_false_met_flag(basic) or _has_true_hidden_flag(basic)):
        return False
    return True


def _lookup_discovered_likes(
    contact: Mapping[str, Any],
    discovered_likes_by_contact: Mapping[Any, Sequence[Any]],
) -> list[str]:
    if not isinstance(discovered_likes_by_contact, Mapping):
        return []
    raw_entries: Sequence[Any] = ()
    cid = contact.get("id")
    if cid is not None:
        if cid in discovered_likes_by_contact:
            raw_entries = discovered_likes_by_contact[cid] or ()
        else:
            try:
                int_cid = int(cid)
            except (TypeError, ValueError):
                int_cid = None
            if int_cid is not None and int_cid in discovered_likes_by_contact:
                raw_entries = discovered_likes_by_contact[int_cid] or ()
            elif str(cid) in discovered_likes_by_contact:
                raw_entries = discovered_likes_by_contact[str(cid)] or ()
    if not raw_entries and contact.get("npc_id"):
        nid = str(contact["npc_id"]).strip()
        if nid in discovered_likes_by_contact:
            raw_entries = discovered_likes_by_contact[nid] or ()

    likes: list[str] = []
    for entry in raw_entries:
        if isinstance(entry, Mapping):
            cat = str(entry.get("fact_category") or "like").strip().lower()
            if cat not in ("like", "likes", "preference", ""):
                continue
            val = str(entry.get("fact_value") or entry.get("fact_key") or entry.get("value") or "").strip()
        else:
            val = str(entry or "").strip()
        if not val:
            continue
        low = val.lower()
        if low.startswith(("dislikes ", "hates ", "fears ")):
            continue
        likes.append(val.replace("_", " "))
    return likes


def _build_item_like_probe(item: Mapping[str, Any]) -> tuple[str, dict[str, Any]]:
    meta = extract_item_envelope(
        item,
        prefixes=("[CONSUMABLE_JSON]", "[ITEM_JSON]", "[GEAR_JSON]", "[SPELLBOOK_JSON]"),
        merge_effect_and_metadata=True,
        normalize=False,
    )
    item_name = str(item.get("name") or meta.get("name") or "").strip()
    taste_tags: list[str] = []
    tags: list[str] = []
    for src in (meta.get("taste_tags"), item.get("taste_tags")):
        taste_tags.extend(_safe_str_list(src))
    for src in (meta.get("tags"), item.get("tags"), meta.get("social_flags"), item.get("social_flags")):
        tags.extend(_safe_str_list(src))
    itype = str(item.get("item_type") or meta.get("item_type") or "").strip().lower()
    if itype and itype not in ("item", "consumable", "misc", "gift", "clothing"):
        tags.append(itype)
    merged_meta = {
        **meta,
        "name": item_name,
        "taste_tags": list(dict.fromkeys(taste_tags)),
        "tags": list(dict.fromkeys(tags)),
    }
    return item_name, merged_meta


def _matches_pending_outfit_request(
    item: Mapping[str, Any],
    item_name: str,
    contact: Mapping[str, Any],
) -> bool:
    from mechanics.characters.wardrobe.requests import (
        _has_explicit_minor_or_youth_marker,
        classify_wearable_gift_target,
        is_spicy_wearable_gift,
    )

    basic = _safe_dict(contact.get("basic_info") or contact.get("basic_info_json"))
    req = basic.get("pending_outfit_request")
    if not isinstance(req, Mapping):
        return False
    status = str(req.get("status") or "").strip().lower()
    if status in _INACTIVE_OUTFIT_STATUSES:
        return False

    target_bucket, _slot_cat = classify_wearable_gift_target(item, item_name)
    if not target_bucket:
        return False
    if (
        _has_explicit_minor_or_youth_marker(contact)
        or _has_explicit_minor_or_youth_marker(basic)
    ) and is_spicy_wearable_gift(item, item_name, target_bucket):
        return False

    req_preset = str(req.get("requested_preset") or "").strip().lower()
    req_phrase = str(req.get("requested_item_phrase") or "").strip().lower()

    meta = extract_item_envelope(
        item,
        prefixes=("[ITEM_JSON]", "[GEAR_JSON]", "[CONSUMABLE_JSON]"),
        merge_effect_and_metadata=True,
        normalize=False,
    )
    probe_parts = [
        item_name.lower(),
        str(item.get("description") or meta.get("description") or "").lower(),
        str(item.get("item_type") or meta.get("item_type") or "").lower(),
        str(item.get("slot") or meta.get("slot") or "").lower(),
        str(item.get("archetype") or meta.get("archetype") or "").lower(),
        str(item.get("style") or meta.get("style") or "").lower(),
        " ".join(_safe_str_list(item.get("tags")) + _safe_str_list(meta.get("tags"))).lower(),
        " ".join(_safe_str_list(item.get("social_flags")) + _safe_str_list(meta.get("social_flags"))).lower(),
    ]
    probe = " ".join(p for p in probe_parts if p)

    phrase_tokens = [
        tok for tok in re.findall(r"[a-z0-9]+", req_phrase)
        if len(tok) >= 3 and tok not in _GENERIC_OUTFIT_WORDS
    ]
    if phrase_tokens:
        if req_phrase in probe:
            return True
        if any(re.search(r"\b" + re.escape(tok) + r"\b", probe) for tok in phrase_tokens):
            return True
        # Match close garment substrings such as "dress" inside "sundress"
        if any(tok in probe for tok in phrase_tokens if len(tok) >= 5):
            return True
        return False

    if req_preset and req_preset == target_bucket:
        return True
    if req_preset == "date" and target_bucket in ("casual", "accessory"):
        return True
    return False


def attach_social_hints(
    stock: list[dict],
    *,
    contacts: Sequence[dict],
    discovered_likes_by_contact: Mapping[int, Sequence[str]],
    lang: str = "en",
) -> list[dict]:
    """Attach up to 2 Fog-of-War-safe social/outfit match hints per shop stock row."""
    if not isinstance(stock, list):
        return stock

    from mechanics.social.relationships.affinity_engine import _calculate_gift_affinity

    met_contacts: list[tuple[dict[str, Any], str, list[str]]] = []
    for raw_c in contacts or ():
        if not isinstance(raw_c, Mapping) or not _is_contact_met(raw_c):
            continue
        c_dict = dict(raw_c)
        c_name = str(c_dict.get("name") or "").strip()
        if not c_name:
            continue
        likes = _lookup_discovered_likes(c_dict, discovered_likes_by_contact)
        met_contacts.append((c_dict, c_name, likes))

    for row in stock:
        if not isinstance(row, dict) or not row.get("name"):
            continue
        item_name, merged_meta = _build_item_like_probe(row)
        hints: list[dict[str, str]] = []
        seen_keys: set[tuple[str, str]] = set()

        # Pass 1: Active pending outfit requests
        for c_dict, c_name, _ in met_contacts:
            if len(hints) >= 2:
                break
            if _matches_pending_outfit_request(row, item_name, c_dict):
                key = ("outfit_match", c_name.lower())
                if key not in seen_keys:
                    seen_keys.add(key)
                    hints.append({
                        "kind": "outfit_match",
                        "contact_name": c_name,
                        "label": localization.get_merchant_ui_label(
                            "social_hint_outfit_match", lang, name=c_name
                        ),
                    })

        # Pass 2: Discovered contact likes (strictly from discovered_likes_by_contact)
        for _, c_name, likes in met_contacts:
            if len(hints) >= 2:
                break
            if not likes:
                continue
            for like_tok in likes:
                delta, _ = _calculate_gift_affinity(
                    item_name,
                    like_tok,
                    gifted_item_meta=merged_meta,
                )
                if delta > 0:
                    key = ("like", c_name.lower())
                    if key not in seen_keys:
                        seen_keys.add(key)
                        hints.append({
                            "kind": "like",
                            "contact_name": c_name,
                            "label": localization.get_merchant_ui_label(
                                "social_hint_like", lang, name=c_name
                            ),
                        })
                    break

        row["social_hints"] = hints[:2]

    return stock


def _extract_item_combat_elements(item: Mapping[str, Any]) -> list[str]:
    meta = extract_item_envelope(
        item,
        prefixes=("[CONSUMABLE_JSON]", "[ITEM_JSON]", "[GEAR_JSON]", "[SPELLBOOK_JSON]"),
        merge_effect_and_metadata=True,
        normalize=False,
    )
    itype_low = str(item.get("item_type") or meta.get("item_type") or "").strip().lower()
    slot_low = str(item.get("slot") or meta.get("slot") or "").strip().lower()
    c_role = str(item.get("consumable_role") or meta.get("consumable_role") or "").strip().lower()
    tact_kind = str(meta.get("tactical_kind") or item.get("tactical_kind") or "").strip().lower()

    is_combat_item = (
        itype_low in ("weapon", "main weapon", "off-hand weapon", "coating", "throwable", "tactical", "spellbook")
        or slot_low in ("weapon", "main weapon", "off-hand weapon", "shield", "armor")
        or c_role in ("coating", "throwable", "tactical")
        or tact_kind == "weapon_coating"
        or bool(meta.get("elem_convert_type"))
        or bool(meta.get("enchant_theme") or meta.get("enchantment_theme"))
        or bool(meta.get("spell_data"))
    )
    if not is_combat_item:
        return []

    raw_tokens: list[str] = []
    for key in (
        "element",
        "damage_type",
        "enchant_theme",
        "enchantment_theme",
        "elem_convert_type",
        "catalyst_element",
        "default_imbue_element",
    ):
        val = item.get(key) or meta.get(key)
        if val:
            raw_tokens.append(str(val))

    sp_data = meta.get("spell_data") if isinstance(meta.get("spell_data"), Mapping) else {}
    for key in ("element", "damage_type", "canonical_element"):
        if sp_data.get(key):
            raw_tokens.append(str(sp_data[key]))

    comps = meta.get("components") if isinstance(meta.get("components"), Mapping) else {}
    for mod in comps.get("mods") or ():
        if isinstance(mod, Mapping):
            for key in ("element", "elem_convert_type", "damage_type"):
                if mod.get(key):
                    raw_tokens.append(str(mod[key]))

    for tag in _safe_str_list(item.get("tags")) + _safe_str_list(meta.get("tags")):
        canon_tag = resolve_canonical_element(tag)
        if canon_tag in CANONICAL_ELEMENTS:
            raw_tokens.append(canon_tag)

    elements: list[str] = []
    for tok in raw_tokens:
        canon = resolve_canonical_element(tok)
        if canon in CANONICAL_ELEMENTS and canon not in elements:
            elements.append(canon)

    if not elements:
        item_name = str(item.get("name") or meta.get("name") or "")
        for pat, canon_el in _COMBAT_NAME_ELEMENT_HINTS:
            if pat.search(item_name) and canon_el not in elements:
                elements.append(canon_el)

    return elements


def attach_bestiary_prep_hints(
    stock: list[dict],
    *,
    bestiary_records: Sequence[dict],
    is_combat_enabled: bool,
    lang: str = "en",
) -> list[dict]:
    """Attach up to 2 Fog-of-War-safe Bestiary weakness prep hints per combat stock row."""
    if not isinstance(stock, list):
        return stock

    if not is_combat_enabled:
        for row in stock:
            if isinstance(row, dict):
                row["tactical_hints"] = []
        return stock

    discovered_entries: list[tuple[str, str, set[str]]] = []
    for rec in bestiary_records or ():
        if not isinstance(rec, Mapping):
            continue
        raw_weak = rec.get("discovered_weaknesses")
        if raw_weak is None:
            raw_weak = rec.get("discovered_weaknesses_json")
        weak_list = _safe_str_list(raw_weak)
        if not weak_list:
            continue
        canon_weak = {resolve_canonical_element(w) for w in weak_list if w}
        canon_weak.discard("")
        if not canon_weak:
            continue
        sp_id = str(rec.get("species_id") or rec.get("id") or "").strip()
        sp_name = str(rec.get("species_name") or rec.get("display_name") or rec.get("name") or sp_id).strip()
        if sp_name:
            discovered_entries.append((sp_id or sp_name.lower(), sp_name, canon_weak))

    for row in stock:
        if not isinstance(row, dict) or not row.get("name"):
            continue
        if not discovered_entries:
            row["tactical_hints"] = []
            continue
        item_elems = _extract_item_combat_elements(row)
        if not item_elems:
            row["tactical_hints"] = []
            continue
        hints: list[dict[str, str]] = []
        seen_species: set[str] = set()
        for sp_id, sp_name, weak_set in discovered_entries:
            if len(hints) >= 2:
                break
            matched = next((el for el in item_elems if el in weak_set), "")
            if matched and sp_id not in seen_species:
                seen_species.add(sp_id)
                hints.append({
                    "species_id": sp_id,
                    "species_name": sp_name,
                    "matched_element": matched,
                    "label": localization.get_merchant_ui_label(
                        "tactical_effective_vs", lang, species=sp_name
                    ),
                })
        row["tactical_hints"] = hints[:2]

    return stock


def _detect_greeting_weather_kind(weather_state: Mapping[str, Any] | None) -> str:
    if not isinstance(weather_state, Mapping):
        return ""
    raw = str(
        weather_state.get("weather_archetype")
        or weather_state.get("archetype")
        or weather_state.get("condition")
        or weather_state.get("weather")
        or ""
    ).strip().lower().replace(" ", "_")
    if raw in _SEVERE_COLD_STATES:
        return "cold"
    if raw in _SEVERE_RAIN_STATES:
        return "rain"
    if raw in _SEVERE_HEAT_STATES:
        return "heat"
    if weather_state.get("is_severe"):
        return "rain"
    return ""


def _vendor_field(vendor: Mapping[str, Any] | VendorDescriptor, key: str, default: str = "") -> str:
    if isinstance(vendor, Mapping):
        return str(vendor.get(key) or default)
    return str(getattr(vendor, key, default) or default)


def compose_clerk_greeting(
    vendor: dict | VendorDescriptor,
    *,
    patronage_rank: int,
    clerk_affinity: int,
    weather_state: dict | None,
    active_events: Sequence[dict],
    festival_active: bool,
    lang: str = "en",
) -> str:
    """Compose a deterministic 1-line 5-locale clerk greeting with zero stat/tag leaks."""
    weather_kind = _detect_greeting_weather_kind(weather_state)
    if weather_kind:
        key = f"greeting_weather_{weather_kind}"
    elif festival_active or any(
        isinstance(ev, Mapping) and str(ev.get("kind") or "").strip().lower() == "festival"
        for ev in (active_events or ())
    ):
        key = "greeting_festival"
    elif active_events:
        key = "greeting_world_event"
    elif int(patronage_rank or 0) >= 3:
        key = "greeting_vip"
    elif int(patronage_rank or 0) == 2:
        key = "greeting_valued_patron"
    elif int(patronage_rank or 0) == 1 or int(clerk_affinity or 0) >= 25:
        key = "greeting_regular_warm"
    else:
        vkind = _vendor_field(vendor, "vendor_kind").strip().lower()
        mtype = _vendor_field(vendor, "primary_merchant_type") or _vendor_field(vendor, "merchant_type")
        mtype = mtype.strip().lower()
        if vkind == "roamer":
            key = "greeting_arch_roamer"
        elif vkind == "quartermaster":
            key = "greeting_arch_quartermaster"
        else:
            key = _ARCHETYPE_GREETING_KEYS.get(mtype, "greeting_arch_default")

    raw_text = localization.get_merchant_ui_label(key, lang)
    return _STAT_TAG_CLEAN_RE.sub("", raw_text).strip()


__all__ = [
    "attach_bestiary_prep_hints",
    "attach_social_hints",
    "compose_clerk_greeting",
]
