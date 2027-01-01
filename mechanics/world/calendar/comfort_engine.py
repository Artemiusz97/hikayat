"""Pure deterministic thermal comfort, wardrobe readiness, duo umbrella sharing, and NPC seasonal outfits."""
from __future__ import annotations

import json
import re
from typing import Any, Dict, Iterable, List, Mapping, Sequence, Tuple

from content.data_paths import load_seasonal_mechanics_catalog
from mechanics.items.envelope import ENVELOPE_PREFIXES, extract_item_envelope
from mechanics.items.mods import resolve_item_mod_bonuses

from .constants import (
    DEFAULT_SEASONAL_INTENSITY,
    WEATHER_ARCHETYPES,
    normalize_season_key,
    normalize_seasonal_intensity,
)
from .seasonal_modifiers import sanitize_seasonal_prose


def _parse_item_meta_safe(item: Mapping[str, Any]) -> Dict[str, Any]:
    return extract_item_envelope(
        item,
        prefixes=("[ITEM_JSON]", "[GEAR_JSON]", "[CONSUMABLE_JSON]"),
    )


def _extract_tags_and_text(item: Mapping[str, Any]) -> Tuple[set[str], str]:
    meta = _parse_item_meta_safe(item)
    tags: set[str] = set()

    for raw_source in (item.get("tags"), meta.get("tags")):
        src = raw_source
        if isinstance(src, str) and src.strip().startswith(("{", "[")):
            try:
                src = json.loads(src)
            except (ValueError, TypeError):
                pass
        if isinstance(src, Mapping):
            for val in src.values():
                if isinstance(val, (list, tuple, set)):
                    tags.update(str(v).strip().lower() for v in val if str(v).strip())
                elif isinstance(val, str) and val.strip():
                    tags.add(val.strip().lower())
        elif isinstance(src, (list, tuple, set)):
            tags.update(str(v).strip().lower() for v in src if str(v).strip())
        elif isinstance(src, str) and src.strip():
            tags.add(src.strip().lower())

    for key in ("armor_class", "weight_class", "style", "archetype", "slot", "item_type"):
        for holder in (item, meta):
            val = holder.get(key)
            if isinstance(val, str) and val.strip():
                tags.add(val.strip().lower())

    if bool(meta.get("festival_limited") or item.get("festival_limited")):
        tags.add("festival_attire")
    if bool(meta.get("festival_gift") or item.get("festival_gift")):
        tags.add("festival_accessory")

    eff_text = str(item.get("effect") or "")
    for prefix in ENVELOPE_PREFIXES:
        if eff_text.startswith(prefix):
            eff_text = ""
            break
    text_blob = " ".join(
        str(part or "")
        for part in (
            item.get("name"),
            item.get("item_name"),
            item.get("description"),
            eff_text,
            meta.get("name"),
            meta.get("style"),
            meta.get("description"),
        )
    ).lower()
    return tags, text_blob


def _normalize_item_entries(items: Any) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    if isinstance(items, Mapping):
        for slot_key, val in items.items():
            if isinstance(val, Mapping):
                entry = dict(val)
                entry.setdefault("slot", str(slot_key))
                out.append(entry)
            elif isinstance(val, str) and val.strip():
                out.append({"name": val.strip(), "slot": str(slot_key)})
        return out
    if isinstance(items, Sequence) and not isinstance(items, (str, bytes)):
        for val in items:
            if isinstance(val, Mapping):
                out.append(dict(val))
            elif isinstance(val, str) and val.strip():
                out.append({"name": val.strip()})
    return out


def _matches_category(
    tags: set[str],
    text_blob: str,
    matcher: Mapping[str, Any] | None,
) -> bool:
    if not isinstance(matcher, Mapping):
        return False
    tag_set = {str(t).strip().lower() for t in (matcher.get("tags") or ()) if str(t).strip()}
    if tags & tag_set:
        return True
    for kw in matcher.get("keywords") or ():
        kw_low = str(kw).strip().lower()
        if not kw_low:
            continue
        if " " in kw_low or "-" in kw_low:
            if kw_low in text_blob:
                return True
        elif re.search(rf"\b{re.escape(kw_low)}\b", text_blob):
            return True
    return False


_FESTIVAL_SCOPE_RULES: Tuple[Tuple[Tuple[str, ...], Tuple[str, ...], Tuple[str, ...]], ...] = (
    (
        ("yukata", "jinbei", "tanabata", "bon odori", "bon_odori", "hanabi", "matsuri", "midsummer"),
        ("summer",),
        ("tanabata", "bon_odori", "matsuri", "midsummer", "tide_and_starlight", "hungry_ghost"),
    ),
    (
        ("santa", "christmas", "yule", "frostlight", "reindeer", "noel"),
        ("winter",),
        ("christmas", "frostlight", "winter", "snow_days", "new_years_eve", "closing_ceremony", "prom"),
    ),
    (
        ("hanami", "sakura", "easter", "painted egg", "painted_egg"),
        ("spring",),
        ("hanami", "easter", "vernal", "club_recruitment", "renewal"),
    ),
    (
        ("halloween", "pumpkin", "mooncake", "mid_autumn", "mid-autumn", "harvest", "witch"),
        ("autumn",),
        ("halloween", "mid_autumn", "harvest", "night_of_veils", "culture_festival", "hollow"),
    ),
    (
        ("cheongsam", "qipao", "lunar new year", "lunar_new_year", "angpao", "ang pao"),
        ("winter", "spring"),
        ("lunar_new_year", "new_years", "years_end"),
    ),
)


def _item_matches_festival_scope(
    tags: set[str],
    text_blob: str,
    active_festival_ids: Sequence[str] | Iterable[str] = (),
    season: str = "",
) -> bool:
    """Return True if festive gear matches active festival/season, or carries no seasonal constraint."""
    combined_tokens = " ".join(sorted(tags)) + " " + str(text_blob or "")
    matched_rules = [
        (allowed_seasons, fest_hints)
        for item_tokens, allowed_seasons, fest_hints in _FESTIVAL_SCOPE_RULES
        if any((tok in tags) or (tok in combined_tokens) for tok in item_tokens)
    ]
    if not matched_rules:
        return True
    canon_season = normalize_season_key(season) if str(season or "").strip() else ""
    fest_lows = [str(f).strip().lower() for f in (active_festival_ids or ()) if str(f).strip()]
    for allowed_seasons, fest_hints in matched_rules:
        if canon_season and canon_season in allowed_seasons:
            return True
        if fest_lows and any(any(hint in fid for hint in fest_hints) for fid in fest_lows):
            return True
    return False


def _resolve_species_thermal_profile(species: str, *, is_furry: bool = False) -> Dict[str, Any]:
    """Derive lightweight biological/synthetic thermal affinities and sensitivities from species."""
    sp_low = str(species or "").strip().lower()
    profile: Dict[str, Any] = {
        "bucket": "standard",
        "immune_mild_cold": False,
        "immune_mild_heat": False,
        "rad_resistant": False,
        "cold_resistant": False,
        "heat_resistant": False,
        "cold_sensitive": False,
        "heat_sensitive": False,
    }
    if not sp_low:
        return profile

    if any(tok in sp_low for tok in ("synth", "android", "automaton", "robot", "golem", "clockwork")):
        profile["bucket"] = "synthetic"
        profile["immune_mild_cold"] = True
        profile["immune_mild_heat"] = True
        return profile

    if any(tok in sp_low for tok in ("irradiated", "mutant", "ghoul")):
        profile["bucket"] = "rad_adapted"
        profile["rad_resistant"] = True

    if any(
        tok in sp_low
        for tok in (
            "reptil",
            "lizard",
            "dragon",
            "drake",
            "kobold",
            "naga",
            "snake",
            "scaled",
            "serpent",
            "croc",
            "gator",
            "gecko",
            "iguana",
        )
    ):
        profile["bucket"] = "reptilian"
        profile["heat_resistant"] = True
        profile["cold_sensitive"] = True
        return profile

    if any(
        tok in sp_low
        for tok in (
            "dwarf",
            "wolf",
            "fox",
            "kitsune",
            "canine",
            "bear",
            "husky",
            "arctic",
            "frost",
            "yeti",
            "snow",
            "nordic",
            "polar",
            "lupine",
            "malamute",
        )
    ):
        profile["cold_resistant"] = True
        if any(
            tok in sp_low
            for tok in ("wolf", "fox", "kitsune", "canine", "bear", "husky", "arctic", "lupine", "malamute")
        ) or is_furry:
            profile["bucket"] = "thick_fur"
            profile["heat_sensitive"] = True
        else:
            profile["bucket"] = "cold_hardy"
    return profile


def _is_heavy_combat_armor(eq_item: Mapping[str, Any]) -> bool:
    """Return True when an equipped Armor item represents heavy non-festival combat armor."""
    meta = _parse_item_meta_safe(eq_item)
    slot_low = str(eq_item.get("slot") or meta.get("slot") or "").strip().lower()
    itype_low = str(eq_item.get("item_type") or meta.get("item_type") or "").strip().lower()
    if slot_low != "armor" and itype_low != "armor":
        return False
    tags, _ = _extract_tags_and_text(eq_item)
    if tags & {"festival_armor", "festival_outfit", "festival_attire"} or bool(
        eq_item.get("festival_limited") or meta.get("festival_limited")
    ):
        return False
    armor_cls = str(meta.get("armor_class") or eq_item.get("armor_class") or "").strip().lower()
    if armor_cls == "heavy" or bool(tags & {"heavy", "power_armor"}):
        return True
    if armor_cls in ("light", "medium"):
        return False
    try:
        base_dt = int(meta.get("base_dt") or meta.get("dt") or eq_item.get("base_dt") or 0)
    except (TypeError, ValueError):
        base_dt = 0
    return base_dt >= 8


def _is_top_or_bottom_clothing(eq_item: Mapping[str, Any]) -> bool:
    meta = _parse_item_meta_safe(eq_item)
    slot_low = str(eq_item.get("slot") or meta.get("slot") or "").strip().lower()
    itype_low = str(eq_item.get("item_type") or meta.get("item_type") or "").strip().lower()
    if slot_low == "armor" or itype_low == "armor":
        return False
    return slot_low in ("inner top", "outer top", "top", "bottom") or itype_low in ("clothing", "lingerie")


def inspect_actor_weather_readiness(
    equipped_items: Any,
    inventory_items: Sequence[Any] | Iterable[Any] = (),
    physical_state: Mapping[str, Any] | None = None,
    *,
    active_festival_ids: Sequence[str] | Iterable[str] = (),
    season: str | None = None,
    weather_archetype: str | None = None,
    feel_band: str | None = None,
) -> Dict[str, Any]:
    """Detect protective clothing, thermal_profile traits, heavy armor overheating, passive pack utilities, and festival attire."""
    fests_list = [str(f).strip() for f in (active_festival_ids or ()) if str(f).strip()]
    has_scope_filter = bool((season is not None and str(season).strip()) or fests_list)
    eff_season = str(season or "").strip()
    catalog = load_seasonal_mechanics_catalog()
    matchers = (catalog.get("comfort_and_wardrobe_rules") or {}).get("readiness_matchers") or {}

    equipped_pool = _normalize_item_entries(equipped_items)
    inv_pool = _normalize_item_entries(list(inventory_items or ()))

    # Respect physical_state garment descriptions & synced wardrobe tags when worn (not removed/none).
    if isinstance(physical_state, Mapping):
        wmeta = physical_state.get("wardrobe_meta") or physical_state.get("wardrobe_meta_json") or {}
        if isinstance(wmeta, str) and wmeta.strip().startswith("{"):
            try:
                wmeta = json.loads(wmeta)
            except (ValueError, TypeError):
                wmeta = {}
        eq_tag_map = (wmeta.get("equipped_garment_tags") or {}) if isinstance(wmeta, Mapping) else {}
        if not isinstance(eq_tag_map, Mapping):
            eq_tag_map = {}

        garments = physical_state.get("garments") or physical_state.get("layers")
        added_garment_slots: set[str] = set()
        if isinstance(garments, Mapping):
            for slot_k, g_val in garments.items():
                slot_s = str(slot_k).strip()
                extra_t = list(eq_tag_map.get(slot_s.lower()) or ())
                if isinstance(g_val, Mapping):
                    st = str(g_val.get("state") or "worn").strip().lower()
                    g_name = str(g_val.get("name") or g_val.get("item_name") or "").strip()
                    g_desc = str(g_val.get("description") or "").strip()
                    if st not in ("removed", "none") and (g_name or g_desc):
                        merged_tags = list(g_val.get("tags") or ()) + extra_t
                        equipped_pool.append({
                            "slot": slot_s,
                            "name": g_name,
                            "item_name": g_name,
                            "description": g_desc,
                            "tags": merged_tags,
                        })
                        added_garment_slots.add(slot_s.lower())
                elif isinstance(g_val, str) and g_val.strip():
                    equipped_pool.append({"slot": slot_s, "name": g_val.strip(), "tags": extra_t})
                    added_garment_slots.add(slot_s.lower())
        elif isinstance(garments, Sequence) and not isinstance(garments, (str, bytes)):
            for g_val in garments:
                if isinstance(g_val, Mapping):
                    st = str(g_val.get("state") or "worn").strip().lower()
                    g_name = str(g_val.get("name") or g_val.get("item_name") or "").strip()
                    g_desc = str(g_val.get("description") or "").strip()
                    slot_s = str(g_val.get("slot") or "").strip()
                    if st not in ("removed", "none") and (g_name or g_desc or g_val.get("tags")):
                        extra_t = list(eq_tag_map.get(slot_s.lower()) or ())
                        entry = dict(g_val)
                        if g_name and not entry.get("name"):
                            entry["name"] = g_name
                        if extra_t:
                            entry["tags"] = list(entry.get("tags") or ()) + extra_t
                        equipped_pool.append(entry)
                        if slot_s:
                            added_garment_slots.add(slot_s.lower())

        clothing_map = physical_state.get("clothing")
        if isinstance(clothing_map, Mapping):
            for slot_k, c_val in clothing_map.items():
                slot_low_k = str(slot_k).strip().lower()
                if slot_low_k in added_garment_slots:
                    continue
                if isinstance(c_val, str) and c_val.strip():
                    c_low = c_val.strip().lower()
                    if c_low not in ("none", "removed", "n/a") and not c_low.startswith("removed"):
                        extra_t = list(eq_tag_map.get(slot_low_k) or ())
                        equipped_pool.append({"slot": str(slot_k), "name": c_val.strip(), "tags": extra_t})

    for inv_item in inv_pool:
        if bool(inv_item.get("equipped")):
            equipped_pool.append(inv_item)

    wearing_heavy_armor = any(
        _is_heavy_combat_armor(eq_item)
        for eq_item in equipped_pool
        if not ("equipped" in eq_item and not bool(eq_item.get("equipped")))
    )

    flags: Dict[str, bool] = {
        "winter_insulated": False,
        "rainproof": False,
        "breathable": False,
        "rad_sealed": False,
        "has_climate_sealed": False,
        "has_protective_facewear": False,
        "has_umbrella": False,
        "has_cooling_parasol": False,
        "has_hand_warmer": False,
        "has_festival_outfit": False,
        "has_festival_accessory": False,
        "raw_festival_outfit": False,
        "raw_festival_accessory": False,
        "unsealed_heavy_armor": False,
        "heavy_armor_overheat": False,
    }
    has_unsealed_overt_heavy = False
    climate_sealed_matcher = {
        "tags": ["vacuum_sealed", "environmental_seal", "hazmat", "nbc", "power_armor"],
        "keywords": [
            "spacesuit",
            "space suit",
            "eva suit",
            "environmental suit",
            "containment suit",
            "exosuit",
            "exo-suit",
            "hazmat",
            "rad-suit",
            "rad suit",
            "power armor",
            "powered armor",
            "cryo suit",
            "hermetic",
        ],
    }
    protective_facewear_matcher = {
        "tags": [
            "protective_facewear",
            "dust_goggles",
            "goggles",
            "gas_mask",
            "respirator",
            "face_mask",
            "sand_goggles",
            "ash_mask",
            "blizzard_goggles",
        ],
        "keywords": [
            "goggles",
            "dust goggles",
            "sand goggles",
            "snow goggles",
            "gas mask",
            "respirator",
            "rebreather",
            "half-mask",
            "half mask",
            "dust mask",
            "ash mask",
            "face mask",
            "cloth mask",
            "filter mask",
            "visor",
        ],
    }
    detected_tags: set[str] = set()
    active_sources: set[str] = set()

    for eq_item in equipped_pool:
        if "equipped" in eq_item and not bool(eq_item.get("equipped")):
            continue
        meta = _parse_item_meta_safe(eq_item)
        thermal_prof = meta.get("thermal_profile")
        if not isinstance(thermal_prof, Mapping):
            thermal_prof = eq_item.get("thermal_profile")
        social_prof = meta.get("social_profile")
        if not isinstance(social_prof, Mapping):
            social_prof = eq_item.get("social_profile")

        tags, text_blob = _extract_tags_and_text(eq_item)
        detected_tags.update(tags)
        name_label = str(eq_item.get("name") or meta.get("name") or "").strip()
        slot_low_eq = str(eq_item.get("slot") or meta.get("slot") or "").strip().lower()
        itype_low_eq = str(eq_item.get("item_type") or meta.get("item_type") or "").strip().lower()

        mod_th = resolve_item_mod_bonuses(meta)["thermal"]
        has_mod_thermal = bool(
            mod_th["insulation_delta"] or mod_th["breathability_delta"] or mod_th["hazard_seal"]
        )
        if isinstance(thermal_prof, Mapping) or has_mod_thermal:
            insul = (int(thermal_prof.get("insulation", 0) or 0) if isinstance(thermal_prof, Mapping) else 0) + int(
                mod_th["insulation_delta"]
            )
            breath = (int(thermal_prof.get("breathability", 0) or 0) if isinstance(thermal_prof, Mapping) else 0) + int(
                mod_th["breathability_delta"]
            )
            wproof = bool(thermal_prof.get("waterproof", False)) if isinstance(thermal_prof, Mapping) else False
            hseal = (bool(thermal_prof.get("hazard_seal", False)) if isinstance(thermal_prof, Mapping) else False) or bool(
                mod_th["hazard_seal"]
            )
            if insul >= 1:
                flags["winter_insulated"] = True
                detected_tags.add("winter_insulated")
                if name_label:
                    active_sources.add(name_label)
            if wproof:
                flags["rainproof"] = True
                detected_tags.add("rainproof")
                if name_label:
                    active_sources.add(name_label)
            if breath >= 1:
                flags["breathable"] = True
                detected_tags.add("breathable")
                if name_label:
                    active_sources.add(name_label)
            if hseal:
                flags["rad_sealed"] = True
                detected_tags.add("rad_sealed")
                if slot_low_eq in ("face", "facewear", "eyewear", "mask", "head") or itype_low_eq in (
                    "face", "facewear", "eyewear", "mask"
                ):
                    flags["has_protective_facewear"] = True
                    detected_tags.add("protective_facewear")
                if slot_low_eq not in ("face", "facewear", "eyewear", "mask", "shoes", "gloves"):
                    flags["has_climate_sealed"] = True
                if name_label:
                    active_sources.add(name_label)
            visibility = str(
                (social_prof or {}).get("visibility")
                or meta.get("visibility")
                or eq_item.get("visibility")
                or ""
            ).strip().lower()
            if visibility == "overt_heavy" and breath <= -2 and not hseal:
                has_unsealed_overt_heavy = True
        else:
            for cat_key, flag_key in (
                ("winter_insulated", "winter_insulated"),
                ("rainproof", "rainproof"),
                ("breathable", "breathable"),
                ("rad_sealed", "rad_sealed"),
            ):
                if _matches_category(tags, text_blob, matchers.get(cat_key)):
                    flags[flag_key] = True
                    if name_label:
                        active_sources.add(name_label)
            if _matches_category(tags, text_blob, climate_sealed_matcher):
                flags["has_climate_sealed"] = True
                if name_label:
                    active_sources.add(name_label)

        facewear_tag_set = set(protective_facewear_matcher["tags"])
        if (
            slot_low_eq in ("face", "facewear", "eyewear", "mask", "head")
            or itype_low_eq in ("face", "facewear", "eyewear", "mask")
            or bool(tags & facewear_tag_set)
        ) and _matches_category(tags, text_blob, protective_facewear_matcher):
            flags["has_protective_facewear"] = True
            detected_tags.add("protective_facewear")
            if name_label:
                active_sources.add(name_label)

        for cat_key, flag_key in (
            ("umbrella_passive", "has_umbrella"),
            ("parasol_passive", "has_cooling_parasol"),
            ("warmer_passive", "has_hand_warmer"),
        ):
            if _matches_category(tags, text_blob, matchers.get(cat_key)):
                flags[flag_key] = True
                if name_label:
                    active_sources.add(name_label)
        for cat_key, raw_key, scoped_key in (
            ("festival_outfit", "raw_festival_outfit", "has_festival_outfit"),
            ("festival_accessory", "raw_festival_accessory", "has_festival_accessory"),
        ):
            if wearing_heavy_armor and _is_top_or_bottom_clothing(eq_item):
                continue
            if _matches_category(tags, text_blob, matchers.get(cat_key)):
                flags[raw_key] = True
                if (not has_scope_filter) or _item_matches_festival_scope(tags, text_blob, fests_list, eff_season):
                    flags[scoped_key] = True
                if name_label:
                    active_sources.add(name_label)

    # Passive backpack items (do not need to be equipped).
    for pack_item in inv_pool:
        tags, text_blob = _extract_tags_and_text(pack_item)
        name_label = str(pack_item.get("name") or "").strip()
        for cat_key, flag_key in (
            ("umbrella_passive", "has_umbrella"),
            ("parasol_passive", "has_cooling_parasol"),
            ("warmer_passive", "has_hand_warmer"),
        ):
            if _matches_category(tags, text_blob, matchers.get(cat_key)):
                flags[flag_key] = True
                detected_tags.add(cat_key)
                if name_label:
                    active_sources.add(name_label)

    if flags["has_umbrella"]:
        flags["rainproof"] = True
    if flags["has_cooling_parasol"]:
        flags["breathable"] = True
    if flags["has_hand_warmer"]:
        flags["winter_insulated"] = True

    unsealed_heavy_armor = bool(has_unsealed_overt_heavy and not flags["has_climate_sealed"])
    arch_low = str(weather_archetype or "").strip().lower()
    feel_low = str(feel_band or "").strip().lower()
    season_low = str(season or "").strip().lower()
    if arch_low == "heatwave" or feel_low in ("hot", "scorching"):
        is_hot_context = True
    elif not arch_low and not feel_low and season_low == "summer":
        is_hot_context = True
    elif arch_low in ("clear", "partly_cloudy", "breeze") and season_low == "summer" and feel_low in (
        "", "warm", "hot", "scorching"
    ):
        is_hot_context = True
    else:
        is_hot_context = False
    flags["unsealed_heavy_armor"] = unsealed_heavy_armor
    flags["heavy_armor_overheat"] = bool(unsealed_heavy_armor and is_hot_context)

    has_festival_attire = bool(flags["has_festival_outfit"] or flags["has_festival_accessory"])
    has_raw_festival_attire = bool(flags["raw_festival_outfit"] or flags["raw_festival_accessory"])
    return {
        **flags,
        "has_festival_attire": has_festival_attire,
        "has_raw_festival_attire": has_raw_festival_attire,
        "detected_tags": sorted(detected_tags),
        "active_sources": sorted(active_sources),
    }


def _match_furry_species_bucket(species: str, species_map: Mapping[str, Any]) -> str:
    sp_low = str(species or "").strip().lower()
    if sp_low:
        for bucket_key, spec in species_map.items():
            if bucket_key == "default" or not isinstance(spec, Mapping):
                continue
            tokens = [str(t).strip().lower() for t in (spec.get("tokens") or ()) if str(t).strip()]
            if any(tok in sp_low for tok in tokens):
                return str(bucket_key)
    return "default"


def _has_status_keyword(active_status_effects: Sequence[Any], keywords: Tuple[str, ...]) -> bool:
    for eff in active_status_effects or ():
        name_low = (
            str(eff.get("name") or "").lower()
            if isinstance(eff, Mapping)
            else str(eff or "").lower()
        )
        if any(kw in name_low for kw in keywords):
            return True
    return False


def _extract_active_thermal_effects(active_status_effects: Sequence[Any]) -> set[str]:
    """Extract canonical thermal effects ('warming', 'cooling', 'drying') from active status entries."""
    from mechanics.combat.status_effects import extract_status_effect_modifiers

    thermals: set[str] = set()
    for eff in active_status_effects or ():
        th_eff = extract_status_effect_modifiers(eff).get("thermal_effect")
        if not th_eff and isinstance(eff, Mapping):
            meta = eff.get("metadata") if isinstance(eff.get("metadata"), Mapping) else {}
            mods = meta.get("modifiers") if isinstance(meta.get("modifiers"), Mapping) else {}
            raw_th = mods.get("thermal_effect") or meta.get("thermal_effect") or eff.get("thermal_effect") or ""
            th_eff = str(raw_th).strip().lower() or None
        if not th_eff:
            if isinstance(eff, Mapping):
                meta = eff.get("metadata") if isinstance(eff.get("metadata"), Mapping) else {}
                name_lower = str(eff.get("name") or meta.get("raw_tag") or "").strip().lower()
                elem_lower = str(meta.get("element") or eff.get("element") or "").strip().lower()
                is_imbue_or_ward = (
                    "imbue" in name_lower
                    or "ward" in name_lower
                    or bool(meta.get("is_weapon_coating"))
                    or bool(meta.get("is_ward"))
                    or bool(eff.get("is_weapon_coating"))
                    or bool(eff.get("is_ward"))
                )
            else:
                name_lower = str(eff or "").strip().lower()
                elem_lower = ""
                is_imbue_or_ward = "imbue" in name_lower or "ward" in name_lower
            if is_imbue_or_ward:
                if elem_lower == "fire" or "fire" in name_lower:
                    th_eff = "warming"
                elif elem_lower in ("ice", "water") or "ice" in name_lower or "frost" in name_lower or "water" in name_lower:
                    th_eff = "cooling"
                elif elem_lower == "wind" or "wind" in name_lower:
                    th_eff = "drying"
        if th_eff in ("warming", "cooling", "drying"):
            thermals.add(th_eff)
    return thermals


def evaluate_actor_thermal_comfort(
    *,
    weather_archetype: str,
    feel_band: str = "mild",
    overlay_profile: str = "standard",
    intensity: str = DEFAULT_SEASONAL_INTENSITY,
    is_indoor: bool = False,
    is_temporal_stasis: bool = False,
    readiness: Mapping[str, Any] | None = None,
    active_status_effects: Sequence[Any] = (),
    location_text: str = "",
    is_furry: bool = False,
    species: str = "",
    active_festival_ids: Sequence[str] | Iterable[str] = (),
    weather_discomfort_mult: float = 1.0,
    weather_exposure_immune: bool = False,
) -> Dict[str, Any]:
    """Evaluate thermal comfort, wetness, cozy indoor bonuses, and stat-free sensory cues (always 0 HP drain)."""
    canon_arch = str(weather_archetype or "clear").strip().lower()
    if canon_arch not in WEATHER_ARCHETYPES:
        canon_arch = "clear"
    canon_feel = str(feel_band or "mild").strip().lower()
    canon_overlay = str(overlay_profile or "standard").strip().lower() or "standard"
    canon_intensity = normalize_seasonal_intensity(intensity)

    catalog = load_seasonal_mechanics_catalog()
    profiles = catalog.get("intensity_profiles") or {}
    profile = profiles.get(canon_intensity) or profiles.get("balanced") or {}
    comfort_cfg = catalog.get("comfort_and_wardrobe_rules") or {}
    states_cfg = comfort_cfg.get("comfort_states") or {}
    combat_cfg = catalog.get("combat_weather_modifiers") or {}

    rd = dict(readiness or {})
    has_rainproof = bool(rd.get("rainproof") or rd.get("has_umbrella") or rd.get("rad_sealed"))
    has_winter = bool(rd.get("winter_insulated") or rd.get("has_hand_warmer") or rd.get("rad_sealed"))
    has_breathable = bool(rd.get("breathable") or rd.get("has_cooling_parasol"))
    has_rad_sealed = bool(rd.get("rad_sealed"))
    has_festival_attire = bool(
        rd.get("has_festival_attire") or rd.get("has_festival_outfit") or rd.get("has_festival_accessory")
    )

    fests = [str(f).strip() for f in (active_festival_ids or ()) if str(f).strip()]
    festival_impression_bonus = (
        int(comfort_cfg.get("festival_attire_impression_bonus") or comfort_cfg.get("festival_attire_cha_bonus") or 1)
        if (has_festival_attire and fests and not is_temporal_stasis)
        else 0
    )

    check_modifiers: Dict[str, int] = {}
    travel_fatigue_delta = 0
    cozy_recovery_bonus = 0.0
    should_be_wet = False
    comfort_state = "mild"
    active_thermals = _extract_active_thermal_effects(active_status_effects)
    has_warming_status = "warming" in active_thermals
    has_cooling_status = "cooling" in active_thermals
    has_drying_status = "drying" in active_thermals
    species_prof = _resolve_species_thermal_profile(species, is_furry=is_furry)
    species_cue = ""
    is_hot_weather = canon_arch == "heatwave" or canon_feel in ("hot", "scorching")
    armor_overheat = False
    if not is_temporal_stasis and not is_indoor:
        has_unsealed_heavy = bool(
            rd.get("heavy_armor_overheat")
            or (rd.get("unsealed_heavy_armor") and not rd.get("has_climate_sealed"))
        )
        armor_overheat = bool(
            has_unsealed_heavy
            and not rd.get("has_climate_sealed")
            and (is_hot_weather or (bool(rd.get("heavy_armor_overheat")) and canon_feel == "warm"))
        )

    if is_temporal_stasis:
        comfort_state = "sheltered"
        festival_impression_bonus = 0
    elif is_indoor:
        cozy_arches = {str(a).strip().lower() for a in (comfort_cfg.get("cozy_indoor_weather_archetypes") or ())}
        cozy_kws = [str(k).strip().lower() for k in (comfort_cfg.get("cozy_indoor_location_keywords") or ())]
        loc_low = str(location_text or "").strip().lower()
        is_cozy_venue = bool(loc_low and any(kw in loc_low for kw in cozy_kws))
        if canon_arch in cozy_arches and is_cozy_venue:
            comfort_state = "cozy"
            cozy_recovery_bonus = float(comfort_cfg.get("cozy_indoor_recovery_bonus") or 0.10)
        else:
            comfort_state = "sheltered"
    else:
        rain_arches = ("light_rain", "heavy_rain", "thunderstorm")
        snow_arches = ("light_snow", "heavy_snow", "blizzard")
        should_be_wet = False if has_drying_status else bool(
            (canon_arch in rain_arches and not has_rainproof)
            or _has_status_keyword(active_status_effects, ("soaked", "drenched", "wet"))
        )

        # Check genre overlay hazard exposure first when active
        hazard = ((combat_cfg.get("genre_overlay_hazards") or {}).get(canon_overlay) or {}).get(canon_arch)
        hazard_matched = isinstance(hazard, Mapping)
        hazard_exposed = False
        if hazard_matched:
            req_tag = str(hazard.get("required_protection_tag") or "")
            alt_tags = [str(t) for t in (hazard.get("alt_protection_tags") or ())]
            rad_haze_resistant = bool(
                species_prof["rad_resistant"]
                and canon_overlay == "post_apoc"
                and "acid" not in str(hazard.get("id") or "").lower()
            )
            protection_lookup = {
                "rad_sealed": has_rad_sealed or rad_haze_resistant,
                "rainproof": has_rainproof,
                "winter_insulated": has_winter,
                "breathable": has_breathable,
            }
            if not any(protection_lookup.get(tag, False) for tag in (req_tag, *alt_tags) if tag):
                hazard_exposed = True
            elif rad_haze_resistant and not has_rad_sealed:
                species_cue = "Your mutated physiology shrugs off the ambient fallout mist without distress."
        hazard_protected = bool(hazard_matched and not hazard_exposed)
        heat_protected = bool(has_breathable or rd.get("has_climate_sealed") or hazard_protected)

        if hazard_exposed and canon_arch in ("thunderstorm", "blizzard", "heatwave", "fog"):
            comfort_state = "exposed"
        elif should_be_wet:
            comfort_state = "soaked"
        elif canon_arch in snow_arches or canon_feel in ("freezing", "cold"):
            if has_winter:
                comfort_state = "crisp"
            elif canon_arch == "blizzard":
                comfort_state = "exposed"
            elif species_prof["immune_mild_cold"]:
                comfort_state = "mild"
                species_cue = "Your synthetic frame keeps internal temperatures steady through the winter chill."
            elif species_prof["cold_resistant"]:
                comfort_state = "crisp"
                species_cue = "Your cold-hardy build shrugs off the wintry chill effortlessly."
            else:
                comfort_state = "chilled"
        elif canon_arch == "heatwave" or canon_feel in ("hot", "scorching"):
            if armor_overheat:
                comfort_state = "overheated"
            elif heat_protected:
                comfort_state = "mild"
            elif species_prof["immune_mild_heat"]:
                comfort_state = "mild"
                species_cue = "Internal thermal vents vent excess heat, keeping your chassis comfortable."
            elif species_prof["heat_resistant"]:
                comfort_state = "mild"
                species_cue = "Sun-adapted scales soak up the fierce warmth comfortably."
            else:
                comfort_state = "overheated"
                if species_prof["heat_sensitive"]:
                    species_cue = "Heavy winter fur traps oppressive heat without breathable gear or shade."
        elif canon_feel == "chilly":
            if species_prof["cold_sensitive"] and not has_winter:
                comfort_state = "chilled" if canon_intensity != "cozy" else "crisp"
                species_cue = "Chilly drafts sap warmth quickly across bare scales without insulated layers."
            else:
                comfort_state = "crisp"
        elif armor_overheat:
            comfort_state = "overheated"
        else:
            comfort_state = "mild"

        is_cold_context = bool(
            comfort_state in ("chilled", "crisp")
            or canon_arch in snow_arches
            or canon_feel in ("freezing", "cold", "chilly")
        )
        is_heat_context = bool(
            comfort_state == "overheated"
            or armor_overheat
            or is_hot_weather
        )
        if has_warming_status:
            if comfort_state == "chilled":
                comfort_state = "crisp"
            elif comfort_state == "exposed" and is_cold_context:
                comfort_state = "chilled"
        if has_cooling_status:
            if comfort_state == "overheated":
                comfort_state = "mild"
            elif comfort_state == "exposed" and is_heat_context:
                comfort_state = "overheated"

        if canon_intensity != "cozy":
            pen = int(profile.get("exposure_check_penalty") or -1)
            if comfort_state in ("exposed", "chilled"):
                check_modifiers = {"AGI": pen, "END": pen}
            elif comfort_state == "soaked":
                check_modifiers = {"AGI": pen}
            elif comfort_state == "overheated":
                check_modifiers = {"END": pen - 1} if armor_overheat else {"END": pen}

            if has_warming_status and is_cold_context:
                for stat_k in list(check_modifiers.keys()):
                    if check_modifiers[stat_k] < 0:
                        check_modifiers[stat_k] = min(0, check_modifiers[stat_k] + 1)
                        if check_modifiers[stat_k] == 0:
                            del check_modifiers[stat_k]
            if has_cooling_status and is_heat_context:
                for stat_k in list(check_modifiers.keys()):
                    if check_modifiers[stat_k] < 0:
                        check_modifiers[stat_k] = min(0, check_modifiers[stat_k] + 1)
                        if check_modifiers[stat_k] == 0:
                            del check_modifiers[stat_k]

            extreme_weather = canon_arch in ("blizzard", "thunderstorm", "heavy_rain", "heavy_snow", "heatwave")
            if comfort_state in ("exposed", "chilled", "soaked", "overheated") and (
                extreme_weather or comfort_state == "exposed" or armor_overheat
            ):
                travel_fatigue_delta = int(profile.get("travel_fatigue_delta") or 0)
                if armor_overheat and is_hot_weather:
                    travel_fatigue_delta = max(travel_fatigue_delta, 1)

            if not hazard_exposed:
                if weather_exposure_immune:
                    check_modifiers.clear()
                    travel_fatigue_delta = 0
                elif 0.0 < float(weather_discomfort_mult) < 1.0:
                    w_mult = float(weather_discomfort_mult)
                    travel_fatigue_delta = int(travel_fatigue_delta * w_mult)
                    for stat_k, pen_v in list(check_modifiers.items()):
                        if pen_v < 0:
                            if abs(pen_v) >= 2:
                                check_modifiers[stat_k] = int(pen_v * w_mult)
                            elif pen_v == -1 and comfort_state in ("chilled", "soaked", "overheated") and not extreme_weather:
                                del check_modifiers[stat_k]

    cues: List[str] = []
    base_cue = sanitize_seasonal_prose(str((states_cfg.get(comfort_state) or {}).get("prose_cue") or ""))
    if base_cue:
        cues.append(base_cue)

    if is_furry and not is_temporal_stasis:
        furry_map = comfort_cfg.get("furry_species_sensory_cues") or {}
        sp_bucket = _match_furry_species_bucket(species, furry_map)
        sp_cues = (furry_map.get(sp_bucket) or {}).get("cues") or {}
        fallback_cues = (furry_map.get("default") or {}).get("cues") or {}
        f_cue = sp_cues.get(comfort_state) or fallback_cues.get(comfort_state)
        clean_f_cue = sanitize_seasonal_prose(str(f_cue or ""))
        if clean_f_cue:
            cues.append(clean_f_cue)
    elif not is_temporal_stasis and species_cue:
        clean_sp_cue = sanitize_seasonal_prose(species_cue)
        if clean_sp_cue:
            cues.append(clean_sp_cue)

    if armor_overheat and comfort_state != "mild" and not is_temporal_stasis:
        overheat_cue = sanitize_seasonal_prose(
            "Heavy unventilated armor traps stifling heat against your body."
        )
        if overheat_cue:
            cues.append(overheat_cue)

    return {
        "comfort_state": comfort_state,
        "should_be_wet": should_be_wet,
        "heavy_armor_overheat": armor_overheat,
        "check_modifiers": check_modifiers,
        "travel_fatigue_delta": travel_fatigue_delta,
        "hp_drain": 0,
        "cozy_indoor_recovery_bonus": cozy_recovery_bonus,
        "festival_attire_active": bool(festival_impression_bonus > 0),
        "festival_impression_bonus": festival_impression_bonus,
        "festival_cha_bonus": 0,
        "prose_cues": cues,
    }


def _companion_has_protection(comp: Mapping[str, Any], need: str) -> bool:
    if isinstance(comp.get("readiness"), Mapping):
        return bool(comp["readiness"].get(need) or comp["readiness"].get("rad_sealed"))
    rd = inspect_actor_weather_readiness(
        comp.get("equipped") or comp.get("equipment") or comp.get("outfit") or (),
        comp.get("inventory") or comp.get("inventory_items") or (),
        comp.get("physical_state") if isinstance(comp.get("physical_state"), Mapping) else None,
    )
    return bool(rd.get(need) or rd.get("rad_sealed"))


def evaluate_duo_umbrella_sharing(
    *,
    weather_archetype: str,
    is_indoor: bool = False,
    in_combat: bool = False,
    player_readiness: Mapping[str, Any] | None = None,
    colocated_companions: Sequence[Mapping[str, Any]] | Iterable[Mapping[str, Any]] = (),
) -> Dict[str, Any]:
    """Share player's passive umbrella/parasol when outdoors out of combat with exactly 1 unprotected companion."""
    canon_arch = str(weather_archetype or "clear").strip().lower()
    rd = dict(player_readiness or {})
    companions = [dict(c) for c in (colocated_companions or ()) if isinstance(c, Mapping)]

    no_share = {
        "shared": False,
        "shelter_item": "",
        "sheltered_npc_key": "",
        "sheltered_npc_name": "",
        "social_mood_bonus": 0,
        "prose_cue": "",
    }
    if is_indoor or in_combat or not companions:
        return no_share

    catalog = load_seasonal_mechanics_catalog()
    comfort_cfg = catalog.get("comfort_and_wardrobe_rules") or {}
    rain_arches = set(comfort_cfg.get("duo_umbrella_rain_archetypes") or ("light_rain", "heavy_rain", "thunderstorm"))
    sun_arches = set(comfort_cfg.get("duo_umbrella_sun_archetypes") or ("heatwave",))

    shelter_item = ""
    need_flag = ""
    if canon_arch in rain_arches and bool(rd.get("has_umbrella")):
        shelter_item = "umbrella"
        need_flag = "rainproof"
    elif canon_arch in sun_arches and bool(rd.get("has_cooling_parasol")):
        shelter_item = "parasol"
        need_flag = "breathable"
    else:
        return no_share

    unprotected = [comp for comp in companions if not _companion_has_protection(comp, need_flag)]
    if len(unprotected) != 1:
        return no_share
    comp = unprotected[0]

    npc_name = str(comp.get("name") or comp.get("npc_name") or comp.get("npc_key") or "Companion").strip()
    npc_key = str(comp.get("npc_key") or comp.get("canon_npc_key") or npc_name).strip()
    mood_bonus = int(comfort_cfg.get("duo_umbrella_social_mood_bonus") or 1)

    if shelter_item == "umbrella":
        raw_cue = f"You angle your umbrella neatly so {npc_name} shares the dry shelter shoulder-to-shoulder."
    else:
        raw_cue = f"You tilt your cooling parasol close so {npc_name} walks comfortably inside the shared shade."

    return {
        "shared": True,
        "shelter_item": shelter_item,
        "sheltered_npc_key": npc_key,
        "sheltered_npc_name": npc_name,
        "social_mood_bonus": mood_bonus,
        "prose_cue": sanitize_seasonal_prose(raw_cue),
    }


def _resolve_outerwear_bucket(season: str, weather_archetype: str) -> str:
    if weather_archetype == "blizzard":
        return "blizzard"
    if weather_archetype in ("light_snow", "heavy_snow"):
        return "snow"
    if weather_archetype in ("light_rain", "heavy_rain", "thunderstorm"):
        return "rain"
    if weather_archetype == "heatwave":
        return "heatwave"
    if season == "winter":
        return "cold"
    if season in ("spring", "autumn"):
        return season
    return "cold" if weather_archetype in ("fog", "overcast") else "spring"


def _resolve_genre_family(genre_family: str) -> str:
    gf = str(genre_family or "modern").strip().lower()
    if gf in ("high_school", "high_school_drama", "anomalous_high_school"):
        return "high_school"
    if gf in ("nuclear_post_apocalypse", "post_apoc", "post_apocalypse"):
        return "post_apoc"
    if gf in ("dark_fantasy", "grimdark"):
        return "dark_fantasy"
    if gf in ("sci_fi", "scifi", "space"):
        return "sci_fi"
    if gf in ("modern", "modern_day", "slice_of_life", "anomalous_incursions"):
        return "modern"
    if gf in ("cyberpunk", "steampunk", "fantasy"):
        return gf
    return "fantasy" if "isekai" in gf else "modern"


def _gift_matches_context(
    gift: Mapping[str, Any],
    *,
    season: str,
    weather_archetype: str,
    active_festival_ids: Sequence[str],
    at_festival_hub: bool,
    on_festival_outing: bool,
) -> bool:
    tags, text_blob = _extract_tags_and_text(gift)
    gift_fests = {str(f).strip() for f in (gift.get("festivals") or ()) if str(f).strip()}
    active_set = {str(f).strip() for f in active_festival_ids if str(f).strip()}
    if gift_fests & active_set and (at_festival_hub or on_festival_outing):
        return True
    if ({"festival_attire", "festival_outfit", "festival_accessory"} & tags) and active_set and (
        at_festival_hub or on_festival_outing
    ):
        return True
    if weather_archetype in ("light_rain", "heavy_rain", "thunderstorm") and (
        "rainproof" in tags or any(k in text_blob for k in ("raincoat", "poncho", "trench", "umbrella"))
    ):
        return True
    if (season == "winter" or weather_archetype in ("light_snow", "heavy_snow", "blizzard")) and (
        "winter_insulated" in tags or any(k in text_blob for k in ("parka", "scarf", "coat", "muffler", "sweater"))
    ):
        return True
    if (season == "summer" or weather_archetype == "heatwave") and (
        "breathable" in tags or any(k in text_blob for k in ("yukata", "linen", "sundress", "parasol"))
    ):
        return True
    return False


def _is_youth_npc_meta(npc_meta: Mapping[str, Any] | None) -> bool:
    if not isinstance(npc_meta, Mapping):
        return False
    if bool(npc_meta.get("is_child") or npc_meta.get("is_youth") or npc_meta.get("is_minor")):
        return True
    age_grp = str(npc_meta.get("age_group") or npc_meta.get("demographic") or "").strip().lower()
    if age_grp in ("child", "youth", "minor", "kid"):
        return True
    raw_age = npc_meta.get("age")
    if raw_age is not None and not isinstance(raw_age, bool) and str(raw_age).strip() != "":
        try:
            if float(raw_age) < 18:
                return True
        except (TypeError, ValueError):
            pass
    return False


def resolve_seasonal_npc_wardrobe_override(
    *,
    npc_meta: Mapping[str, Any] | None,
    season: str,
    weather_archetype: str,
    is_indoor: bool = False,
    active_festival_ids: Sequence[str] | Iterable[str] = (),
    at_festival_hub: bool = False,
    on_festival_outing: bool = False,
    active_kit: str = "",
    is_on_screen_frozen: bool = False,
    has_explicit_outfit_request: bool = False,
    gifted_wearables: Sequence[Mapping[str, Any]] | Iterable[Mapping[str, Any]] = (),
    scenario_tags: Sequence[str] | Iterable[str] = (),
    is_nsfw: bool = False,
    is_youth: bool = False,
    genre_family: str = "modern",
) -> Dict[str, Any]:
    """Resolve NPC seasonal/festival wardrobe with strict freeze, request, kit, gift, hub, and safety gates."""
    canon_season = normalize_season_key(season)
    canon_arch = str(weather_archetype or "clear").strip().lower()
    if canon_arch not in WEATHER_ARCHETYPES:
        canon_arch = "clear"

    catalog = load_seasonal_mechanics_catalog()
    comfort_cfg = catalog.get("comfort_and_wardrobe_rules") or {}
    protected_kits = {str(k).strip().lower() for k in (comfort_cfg.get("protected_kits") or ())}

    def _no_override(reason: str) -> Dict[str, Any]:
        return {
            "override_applied": False,
            "reason": reason,
            "source": "",
            "used_player_gift": False,
            "festival_id": "",
            "outfit_desc": "",
            "sdxl_tags": "",
            "prose_cue": "",
        }

    if is_on_screen_frozen:
        return _no_override("frozen")
    if has_explicit_outfit_request:
        return _no_override("explicit_outfit_request")
    if str(active_kit or "").strip().lower() in protected_kits:
        return _no_override("protected_kit")

    scen_tag_set = {str(t).strip().lower() for t in (scenario_tags or ()) if str(t).strip()}
    has_furry_tag = "furry" in scen_tag_set
    nsfw_allowed = bool(is_nsfw) and not (bool(is_youth) or _is_youth_npc_meta(npc_meta))
    npc_name = str((npc_meta or {}).get("name") or (npc_meta or {}).get("npc_key") or "They").strip()
    fests = [str(f).strip() for f in (active_festival_ids or ()) if str(f).strip()]

    # 1. Player-gifted wearables win over generic seasonal/festival outfits (respecting tag & youth safety).
    for raw_gift in gifted_wearables or ():
        if not isinstance(raw_gift, Mapping):
            continue
        gift_meta = _parse_item_meta_safe(raw_gift)
        gift_tags, gift_blob = _extract_tags_and_text(raw_gift)
        gift_is_nsfw = bool(
            raw_gift.get("requires_nsfw")
            or raw_gift.get("is_nsfw")
            or gift_meta.get("requires_nsfw")
            or gift_meta.get("is_nsfw")
            or ("nsfw" in gift_tags)
            or ("lingerie" in gift_tags)
            or any(tok in gift_blob for tok in ("lingerie", "babydoll", "thong", "g-string", "sheer", "provocative"))
        )
        if gift_is_nsfw and not nsfw_allowed:
            continue
        gift_is_furry = bool(
            raw_gift.get("requires_furry")
            or gift_meta.get("requires_furry")
            or ({"furry", "anthro", "kemonomimi"} & gift_tags)
        )
        if gift_is_furry and not has_furry_tag:
            continue
        if _gift_matches_context(
            raw_gift,
            season=canon_season,
            weather_archetype=canon_arch,
            active_festival_ids=fests,
            at_festival_hub=at_festival_hub,
            on_festival_outing=on_festival_outing,
        ):
            g_name = str(raw_gift.get("name") or "gifted seasonal outfit").strip()
            g_sdxl = str(raw_gift.get("sdxl_tags") or g_name).strip()
            raw_cue = f"{npc_name} wears the {g_name} you gave them with a warm, affectionate glance."
            return {
                "override_applied": True,
                "reason": "player_gift",
                "source": "player_gift",
                "used_player_gift": True,
                "festival_id": "",
                "outfit_desc": f"wearing the {g_name} gifted by the player",
                "sdxl_tags": g_sdxl,
                "prose_cue": sanitize_seasonal_prose(raw_cue),
            }

    # 2. Venue-aware Landmark Festival attire presets
    fest_presets = comfort_cfg.get("npc_festival_attire_presets") or {}
    for fid in fests:
        spec = fest_presets.get(fid)
        if not isinstance(spec, Mapping):
            continue
        if bool(spec.get("requires_furry")) and not has_furry_tag:
            continue
        if bool(spec.get("requires_nsfw")) and not nsfw_allowed:
            continue
        if bool(spec.get("requires_hub_or_outing", True)) and not (at_festival_hub or on_festival_outing):
            continue

        outfit_desc = str(spec.get("outfit_desc") or "").strip()
        if nsfw_allowed and spec.get("nsfw_variant"):
            outfit_desc = str(spec["nsfw_variant"]).strip()
        sdxl_parts = [str(spec.get("sdxl_tags") or "").strip()]
        if has_furry_tag and spec.get("furry_variant"):
            sdxl_parts.append(str(spec["furry_variant"]).strip())
        sdxl_tags = ", ".join(p for p in sdxl_parts if p)
        prose_cue = sanitize_seasonal_prose(f"{npc_name} {spec.get('prose_cue') or ''}")
        return {
            "override_applied": True,
            "reason": "festival_attire",
            "source": "festival_attire",
            "used_player_gift": False,
            "festival_id": fid,
            "outfit_desc": outfit_desc,
            "sdxl_tags": sdxl_tags,
            "prose_cue": prose_cue,
        }

    # 3. Outdoor seasonal outerwear (shed indoors)
    if is_indoor:
        return _no_override("indoor_shed")

    outerwear_map = comfort_cfg.get("npc_seasonal_outerwear_presets") or {}
    gf_key = _resolve_genre_family(genre_family)
    gf_table = outerwear_map.get(gf_key) or outerwear_map.get("modern") or {}
    bucket = _resolve_outerwear_bucket(canon_season, canon_arch)
    ow_spec = gf_table.get(bucket) or gf_table.get("spring") or {}
    if not ow_spec:
        return _no_override("no_preset")

    sdxl_parts = [str(ow_spec.get("sdxl_tags") or "").strip()]
    if has_furry_tag and ow_spec.get("furry_addendum"):
        sdxl_parts.append(str(ow_spec["furry_addendum"]).strip())
    return {
        "override_applied": True,
        "reason": "seasonal_outerwear",
        "source": "seasonal_outerwear",
        "used_player_gift": False,
        "festival_id": "",
        "outfit_desc": str(ow_spec.get("outfit_desc") or "").strip(),
        "sdxl_tags": ", ".join(p for p in sdxl_parts if p),
        "prose_cue": sanitize_seasonal_prose(f"{npc_name} {ow_spec.get('prose_cue') or ''}"),
    }


__all__ = [
    "evaluate_actor_thermal_comfort",
    "evaluate_duo_umbrella_sharing",
    "inspect_actor_weather_readiness",
    "resolve_seasonal_npc_wardrobe_override",
]
