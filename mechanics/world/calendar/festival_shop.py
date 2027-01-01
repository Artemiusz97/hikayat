"""Pure deterministic seasonal shop stock, Omikuji fortune draws, and anti-exploit festival mystery items."""
from __future__ import annotations

import hashlib
import random
from typing import Any, Dict, Iterable, List, Mapping, Sequence

from content import scenario_data
from content.data_paths import load_seasonal_mechanics_catalog
from mechanics.items.consumables.metadata import (
    normalize_consumable_metadata,
    serialize_consumable_metadata,
)
from mechanics.items.envelope import serialize_item

from .constants import normalize_season_key, parse_calendar_state
from .seasonal_modifiers import normalize_lang_code, pick_localized_text
from .weather_engine import resolve_overlay_profile


def _blake2b_seed(*parts: Any) -> int:
    h = hashlib.blake2b(digest_size=8)
    for part in parts:
        h.update(str(part).encode("utf-8", errors="replace"))
        h.update(b"\x1f")
    return int.from_bytes(h.digest(), "big")


def compute_festival_shop_signature(
    *,
    season: str,
    day: int,
    active_festival_ids: Sequence[str] | Iterable[str] = (),
    eve_festival_ids: Sequence[str] | Iterable[str] = (),
    scenario_key: str = "",
    is_nsfw: bool = False,
    is_furry: bool = False,
    store_kind: str = "merchant",
    is_combat_enabled: bool = True,
    include_spirit_bazaar: bool = False,
    party_level: int = 1,
    lang: str = "en",
    is_child_player: bool = False,
) -> str:
    """Compute a deterministic cache-busting signature sensitive to season, day, festivals, scenario, and store/content gates."""
    canon_season = normalize_season_key(season)
    safe_day = max(1, int(day or 1))
    fest_list = sorted({str(fid).strip() for fid in (active_festival_ids or ()) if str(fid).strip()})
    fest_set = set(fest_list)
    eve_list = sorted({str(fid).strip() for fid in (eve_festival_ids or ()) if str(fid).strip()} - fest_set)
    scen_clean = str(scenario_key or "").strip().lower()
    store_clean = str(store_kind or "merchant").strip().lower() or "merchant"
    eff_lvl = max(1, int(party_level or 1))
    lang_code = normalize_lang_code(lang)
    raw = (
        f"{canon_season}|{safe_day}|{','.join(fest_list)}|{scen_clean}|"
        f"{int(bool(is_nsfw))}|{int(bool(is_furry))}|{store_clean}|"
        f"{int(bool(is_combat_enabled))}|{int(bool(include_spirit_bazaar))}|{eff_lvl}|{lang_code}|"
        f"{int(bool(is_child_player))}"
    )
    if eve_list:
        raw = f"{raw}|eve:{','.join(eve_list)}"
    digest = hashlib.blake2b(raw.encode("utf-8"), digest_size=8).hexdigest()
    return f"sig_{canon_season}_{safe_day}_{digest}"


def _scale_price(base_price: int, party_level: int, discount_mult: float, *, scale_with_level: bool) -> int:
    lvl = max(1, int(party_level or 1))
    lvl_mult = (1.0 + 0.08 * (lvl - 1)) if scale_with_level else 1.0
    raw = int(round(max(1, int(base_price)) * lvl_mult * float(discount_mult)))
    return max(1, raw)


def _serialize_shop_entry(
    spec: Mapping[str, Any],
    *,
    is_essential: bool,
    season: str,
    party_level: int,
    discount_mult: float,
    lang: str,
    scenario_key: str = "",
    is_combat_enabled: bool = True,
) -> Dict[str, Any]:
    lvl = max(1, int(party_level or 1))
    kind = "essential" if is_essential else str(spec.get("kind") or "gear")
    name = pick_localized_text(spec.get("names"), lang, str(spec.get("id") or "Seasonal Item"))
    desc = pick_localized_text(spec.get("descriptions"), lang, "")
    item_type = str(spec.get("item_type") or "Misc")
    slot = str(spec.get("slot") or "")
    tier = int(spec.get("tier") or 3)
    tags = [str(t) for t in (spec.get("tags") or ())]
    base_price = int(spec.get("price") or 20)
    scale_price_lvl = bool(spec.get("combat_only") or kind in ("weapon", "armor"))
    final_price = _scale_price(base_price, lvl, discount_mult, scale_with_level=scale_price_lvl)
    store_category = str(spec.get("store_category") or ("clothing" if item_type == "Clothing" else "accessories"))
    is_giftable = bool(spec.get("is_giftable", False)) or bool(int(spec.get("social_affinity_bonus") or 0) > 0)
    is_festival_gift = ("festival_gift" in tags) or ((not is_essential) and is_giftable)
    seasonal_tag = f"essential_{season}" if is_essential else f"festival_{season}"
    mystery_kind = str(spec.get("mystery_kind") or "")
    req_furry = bool(spec.get("requires_furry"))
    req_nsfw = bool(spec.get("requires_nsfw"))

    if kind in ("consumable", "mystery"):
        hp_val = int(spec.get("hp_restore") or 0)
        mp_val = int(spec.get("mp_restore") or 0)
        if hp_val > 0:
            hp_val += (lvl - 1) * 4
        if mp_val > 0:
            mp_val += (lvl - 1) * 3
        meta: Dict[str, Any] = {
            "name": name,
            "item_type": item_type,
            "tier": tier,
            "purpose_tags": list(spec.get("purpose_tags") or ["utility"]),
            "effect_tags": list(spec.get("effect_tags") or []),
            "taste_tags": list(spec.get("taste_tags") or []),
            "hp_restore": hp_val,
            "mp_restore": mp_val,
            "buffs": dict(spec.get("buffs") or {}),
            "cure_status": [],
            "damage": 0,
            "tags": tags,
            "seasonal_tag": seasonal_tag,
            "festival_limited": not is_essential,
            "festival_gift": is_festival_gift,
            "store_category": store_category,
            "party_level_scaled": lvl,
            "requires_furry": req_furry,
            "requires_nsfw": req_nsfw,
        }
        if mystery_kind:
            meta["mystery_kind"] = mystery_kind
        if spec.get("social_affinity_bonus"):
            meta["social_affinity_bonus"] = int(spec["social_affinity_bonus"])
        if spec.get("thermal_effect"):
            meta["thermal_effect"] = str(spec["thermal_effect"]).strip().lower()
        if spec.get("morale_boost") or "morale_boost" in (meta.get("effect_tags") or ()):
            meta["morale_boost"] = True
        meta = normalize_consumable_metadata(
            meta,
            {"name": name, "item_type": item_type, "tier": tier, "tags": tags},
        )
        effect_str = serialize_consumable_metadata(meta)
    else:
        stat_mods = {
            str(k): int(v)
            for k, v in (spec.get("stat_modifiers") or {}).items()
            if str(k).lower() not in ("dt", "str", "str_", "per", "per_", "end", "end_", "cha", "int", "int_", "agi", "luk", "luck")
        }
        base_dt = int(spec.get("base_dt") or 0)
        raw_mult = spec.get("multiplier") if spec.get("multiplier") is not None else spec.get("base_damage_mult")
        meta = {
            "name": name,
            "description": desc,
            "item_type": item_type,
            "slot": slot,
            "tier": tier,
            "tags": tags,
            "stat_modifiers": stat_mods,
            "social_modifiers": {},
            "base_dt": base_dt,
            "dt": base_dt,
            "type_dt": {},
            "seasonal_tag": seasonal_tag,
            "festival_limited": not is_essential,
            "festival_gift": is_festival_gift,
            "store_category": store_category,
            "party_level_scaled": lvl,
            "combat_only": bool(spec.get("combat_only")),
            "requires_furry": req_furry,
            "requires_nsfw": req_nsfw,
        }
        if raw_mult is not None:
            meta["multiplier"] = round(float(raw_mult), 2)
        for opt_key in (
            "handedness",
            "archetype",
            "crit_bonus",
            "damage_types",
            "elem_convert_pct",
            "elem_convert_type",
            "armor_class",
            "init_mod",
            "range_band",
            "magic_dt",
            "magic_dr",
            "block_chance",
            "mp_regen",
            "style",
            "social_flags",
            "full_body",
            "full_undergarment_set",
            "enclosed",
            "coverage",
            "sealed_helmet",
            "unique_equip",
        ):
            if spec.get(opt_key) is not None:
                meta[opt_key] = spec[opt_key]
        if spec.get("social_affinity_bonus"):
            meta["social_affinity_bonus"] = int(spec["social_affinity_bonus"])
        effect_str = serialize_item(meta)

    from mechanics.items.seasonal_badges import (
        format_consumable_shop_badges,
        format_equipment_stat_badges,
    )

    entry = {
        "id": str(spec.get("id") or ""),
        "name": name,
        "item_type": item_type,
        "slot": slot,
        "description": desc,
        "price": final_price,
        "base_price": base_price,
        "quantity": 1 if spec.get("combat_only") else 2,
        "tier": tier,
        "category": store_category,
        "store_category": store_category,
        "seasonal_tag": seasonal_tag,
        "festival_limited": not is_essential,
        "festival_gift": is_festival_gift,
        "combat_only": bool(spec.get("combat_only")),
        "requires_furry": req_furry,
        "requires_nsfw": req_nsfw,
        "requires_spirit_bazaar": bool(spec.get("requires_spirit_bazaar")),
        "mystery_kind": mystery_kind,
        "tags": tags,
        "metadata": meta,
        "effect": effect_str,
    }
    if kind in ("consumable", "mystery"):
        shop_badges = format_consumable_shop_badges(
            entry,
            scenario=scenario_key or None,
            is_combat_enabled=is_combat_enabled,
        )
    else:
        is_wp = item_type.lower() in ("weapon", "main weapon", "off-hand weapon") or slot in ("Weapon", "Main Weapon", "Off-Hand Weapon")
        shop_badges = format_equipment_stat_badges(meta, is_weapon=is_wp, is_narrative=False)
    if shop_badges:
        entry["stat_badges"] = shop_badges
        entry["badges"] = list(shop_badges)
    return entry


def get_festival_discounts_map() -> Dict[str, float]:
    """Return mapping of festival_id -> shop discount multiplier in (0, 1)."""
    catalog = load_seasonal_mechanics_catalog()
    shop_cfg = catalog.get("seasonal_shop_catalog") or {}
    raw = shop_cfg.get("festival_discounts") or {}
    out: Dict[str, float] = {}
    if not isinstance(raw, Mapping):
        return out
    for raw_k, raw_v in raw.items():
        key = str(raw_k or "").strip()
        if not key:
            continue
        try:
            mult = float(raw_v if raw_v is not None else 1.0)
        except (TypeError, ValueError):
            continue
        if 0.0 < mult < 1.0:
            out[key] = mult
    return out


def get_festival_discount_multiplier(
    active_festival_ids: Sequence[str] | Iterable[str] = (),
    *,
    is_stasis: bool = False,
) -> float:
    """Return the lowest active festival shop discount multiplier in (0, 1], or 1.0 during stasis."""
    if is_stasis:
        return 1.0
    discounts_cfg = get_festival_discounts_map()
    discount_mult = 1.0
    for raw_fid in active_festival_ids or ():
        fid = str(raw_fid or "").strip()
        if fid and fid in discounts_cfg:
            discount_mult = min(discount_mult, discounts_cfg[fid])
    return discount_mult if 0.0 < discount_mult <= 1.0 else 1.0


def build_seasonal_and_festival_shop_items(
    *,
    season: str,
    active_festival_ids: Sequence[str] | Iterable[str] = (),
    eve_festival_ids: Sequence[str] | Iterable[str] = (),
    scenario_key: str = "",
    party_level: int = 1,
    store_kind: str = "merchant",
    is_combat_enabled: bool = True,
    is_nsfw: bool = False,
    is_furry: bool = False,
    include_spirit_bazaar: bool = False,
    lang: str = "en",
    day: int = 1,
    is_child_player: bool = False,
) -> Dict[str, Any]:
    """Build deterministic seasonal essentials and festival-limited stock (plus Eve prep stock) with tag & combat gating."""
    canon_season = normalize_season_key(season)
    lang_code = normalize_lang_code(lang)
    lvl = max(1, int(party_level or 1))
    clean_store = str(store_kind or "merchant").strip().lower()

    eff_combat = bool(is_combat_enabled)
    if scenario_key:
        eff_combat = eff_combat and bool(scenario_data.is_combat_enabled(scenario_key))
    if clean_store == "school_mart":
        eff_combat = False
    eff_nsfw = False if (clean_store == "school_mart" or bool(is_child_player)) else bool(is_nsfw)

    overlay = resolve_overlay_profile(scenario_key) if scenario_key else "standard"
    fests = [str(f).strip() for f in (active_festival_ids or ()) if str(f).strip()]
    fest_set = set(fests)
    eve_fests = [
        str(f).strip()
        for f in (eve_festival_ids or ())
        if str(f).strip() and str(f).strip() not in fest_set
    ]
    eve_set = set(eve_fests)

    catalog = load_seasonal_mechanics_catalog()
    shop_cfg = catalog.get("seasonal_shop_catalog") or {}
    # Day-of-festival discounts apply strictly on active festival days, never early on Festival Eve.
    discount_mult = get_festival_discount_multiplier(fests)

    items: List[Dict[str, Any]] = []
    seen_ids: set[str] = set()

    for ess in shop_cfg.get("seasonal_essentials") or ():
        if not isinstance(ess, Mapping):
            continue
        ess_seasons = {str(s).strip().lower() for s in (ess.get("seasons") or ())}
        if ess_seasons and canon_season not in ess_seasons:
            continue
        req_overlays = {str(o).strip().lower() for o in (ess.get("requires_overlays") or ())}
        if req_overlays and overlay not in req_overlays:
            continue
        if bool(ess.get("combat_only")) and not eff_combat:
            continue
        built = _serialize_shop_entry(
            ess,
            is_essential=True,
            season=canon_season,
            party_level=lvl,
            discount_mult=discount_mult,
            lang=lang_code,
            scenario_key=scenario_key,
            is_combat_enabled=eff_combat,
        )
        if built["id"] not in seen_ids:
            seen_ids.add(built["id"])
            items.append(built)

    for f_spec in shop_cfg.get("festival_items") or ():
        if not isinstance(f_spec, Mapping):
            continue
        target_fests = {str(fid).strip() for fid in (f_spec.get("festivals") or ()) if str(fid).strip()}
        matched_active = bool(target_fests & fest_set)
        matched_eve = bool(target_fests & eve_set)
        if not matched_active and not matched_eve:
            continue
        if bool(f_spec.get("combat_only")) and not eff_combat:
            continue
        if bool(f_spec.get("requires_furry")) and not is_furry:
            continue
        if bool(f_spec.get("requires_nsfw")) and not eff_nsfw:
            continue
        if bool(f_spec.get("requires_spirit_bazaar")) and not include_spirit_bazaar:
            continue
        built = _serialize_shop_entry(
            f_spec,
            is_essential=False,
            season=canon_season,
            party_level=lvl,
            discount_mult=discount_mult,
            lang=lang_code,
            scenario_key=scenario_key,
            is_combat_enabled=eff_combat,
        )
        if not matched_active and matched_eve:
            built["festival_eve_prep"] = True
            if isinstance(built.get("metadata"), dict):
                built["metadata"]["festival_eve_prep"] = True
        if built["id"] not in seen_ids:
            seen_ids.add(built["id"])
            items.append(built)

    signature = compute_festival_shop_signature(
        season=canon_season,
        day=day,
        active_festival_ids=fests,
        eve_festival_ids=eve_fests,
        scenario_key=scenario_key,
        is_nsfw=eff_nsfw,
        is_furry=bool(is_furry),
        store_kind=clean_store,
        is_combat_enabled=eff_combat,
        include_spirit_bazaar=bool(include_spirit_bazaar),
        party_level=lvl,
        lang=lang_code,
        is_child_player=bool(is_child_player),
    )
    return {
        "items": items,
        "discount_multiplier": round(discount_mult, 4),
        "active_festival_ids": fests,
        "eve_festival_ids": eve_fests,
        "signature": signature,
    }


def _weighted_pick_tier(rng: random.Random, tiers: Sequence[Mapping[str, Any]]) -> Mapping[str, Any]:
    total = sum(max(0, int(t.get("weight") or 0)) for t in tiers)
    if total <= 0:
        return tiers[0]
    roll = rng.uniform(0, total)
    acc = 0.0
    for t in tiers:
        w = max(0, int(t.get("weight") or 0))
        acc += w
        if roll <= acc:
            return t
    return tiers[-1]


def _prune_omikuji_draws(omikuji_log: Dict[str, Any], min_keep_day: int) -> Dict[str, Any]:
    """Prune stale historical omikuji draw keys older than `min_keep_day`."""
    pruned: Dict[str, Any] = {}
    for k, v in omikuji_log.items():
        if not isinstance(k, str) or ":" not in k:
            continue
        try:
            key_day = int(k.rsplit(":", 1)[1])
        except (TypeError, ValueError):
            continue
        if key_day >= min_keep_day:
            pruned[k] = v
    return pruned


def roll_omikuji_fortune(
    *,
    session_id: int,
    user_id: int,
    current_day: int,
    calendar_state: Mapping[str, Any] | str | None = None,
    at_shrine_redraw: bool = False,
    lang: str = "en",
    character_id: int | None = None,
) -> Dict[str, Any]:
    """Deterministically draw a daily Omikuji fortune (1/day cap per character; 1 shrine redraw only after misfortune)."""
    safe_day = max(1, int(current_day or 1))
    safe_uid = int(user_id or 0)
    safe_sid = int(session_id or 0)
    safe_cid = int(character_id) if character_id is not None and int(character_id or 0) > 0 else None
    lang_code = normalize_lang_code(lang)

    state = parse_calendar_state(calendar_state)
    raw_log = state.get("omikuji_draws")
    omikuji_log = _prune_omikuji_draws(dict(raw_log) if isinstance(raw_log, Mapping) else {}, safe_day - 7)
    legacy_key = f"{safe_uid}:{safe_day}"
    draw_key = f"char_{safe_cid}:{safe_day}" if safe_cid is not None else legacy_key
    prev = omikuji_log.get(draw_key) if isinstance(omikuji_log.get(draw_key), Mapping) else None
    if prev is None and safe_cid is not None and isinstance(omikuji_log.get(legacy_key), Mapping):
        # Preserve legacy user-scoped records when no other character exists under that key
        has_other_char = any(
            isinstance(k, str) and k.startswith("char_") and k != draw_key and k.endswith(f":{safe_day}")
            for k in omikuji_log
        )
        if not has_other_char:
            prev = omikuji_log.get(legacy_key)

    catalog = load_seasonal_mechanics_catalog()
    omi_cfg = (catalog.get("seasonal_shop_catalog") or {}).get("omikuji_tiers") or {}
    tiers = [dict(t) for t in (omi_cfg.get("tiers") or ()) if isinstance(t, Mapping)]
    allow_shrine_redraw = bool(omi_cfg.get("allow_shrine_redraw_after_misfortune", True))

    seed_actor: Any = f"char_{safe_cid}" if safe_cid is not None else safe_uid

    if prev is not None:
        prev_tier_key = str(prev.get("tier") or "")
        already_redrawn = bool(prev.get("redrawn"))
        if not at_shrine_redraw:
            return {
                "allowed": False,
                "reason": "already_drawn",
                "is_redraw": False,
                "previous_tier": prev_tier_key,
                "next_calendar_state": state,
            }
        if already_redrawn:
            return {
                "allowed": False,
                "reason": "already_redrawn",
                "is_redraw": False,
                "previous_tier": prev_tier_key,
                "next_calendar_state": state,
            }
        if not allow_shrine_redraw or prev_tier_key != "minor_misfortune":
            return {
                "allowed": False,
                "reason": "not_misfortune",
                "is_redraw": False,
                "previous_tier": prev_tier_key,
                "next_calendar_state": state,
            }

        blessing_pool = [t for t in tiers if not bool(t.get("is_misfortune"))] or tiers
        rng_redraw = random.Random(_blake2b_seed(safe_sid, seed_actor, safe_day, 1, "omikuji_redraw"))
        chosen = _weighted_pick_tier(rng_redraw, blessing_pool)
        tier_key = str(chosen.get("key") or "small_blessing")
        omikuji_log[draw_key] = {"tier": tier_key, "draw_count": 2, "redrawn": True}
        next_state = {**state, "omikuji_draws": omikuji_log}
        return {
            "allowed": True,
            "is_redraw": True,
            "cleared_misfortune": True,
            "tier": tier_key,
            "label": pick_localized_text(chosen.get("labels"), lang_code, tier_key),
            "message": pick_localized_text(chosen.get("messages"), lang_code, ""),
            "is_misfortune": False,
            "shrine_clearable": False,
            "stat_modifiers": dict(chosen.get("stat_modifiers") or {}),
            "hp_restore": int(chosen.get("hp_restore") or 0),
            "mp_restore": int(chosen.get("mp_restore") or 0),
            "next_calendar_state": next_state,
        }

    rng_first = random.Random(_blake2b_seed(safe_sid, seed_actor, safe_day, 0, "omikuji"))
    chosen = _weighted_pick_tier(rng_first, tiers)
    tier_key = str(chosen.get("key") or "modest_fortune")
    omikuji_log[draw_key] = {"tier": tier_key, "draw_count": 1, "redrawn": False}
    next_state = {**state, "omikuji_draws": omikuji_log}
    return {
        "allowed": True,
        "is_redraw": False,
        "cleared_misfortune": False,
        "tier": tier_key,
        "label": pick_localized_text(chosen.get("labels"), lang_code, tier_key),
        "message": pick_localized_text(chosen.get("messages"), lang_code, ""),
        "is_misfortune": bool(chosen.get("is_misfortune")),
        "shrine_clearable": bool(chosen.get("shrine_clearable")),
        "stat_modifiers": dict(chosen.get("stat_modifiers") or {}),
        "hp_restore": int(chosen.get("hp_restore") or 0),
        "mp_restore": int(chosen.get("mp_restore") or 0),
        "next_calendar_state": next_state,
    }


def resolve_mystery_festival_item_outcome(
    *,
    item_kind: str,
    session_id: int,
    user_id: int,
    current_day: int,
    draw_index: int = 0,
    party_level: int = 1,
    was_shop_bought: bool = False,
    purchase_price_paid: int = 0,
    lang: str = "en",
) -> Dict[str, Any]:
    """Resolve deterministic mystery festival outcomes with strict anti-exploit caps on shop-bought angpao."""
    kind = str(item_kind or "").strip().lower()
    safe_sid = int(session_id or 0)
    safe_uid = int(user_id or 0)
    safe_day = max(1, int(current_day or 1))
    safe_idx = max(0, int(draw_index or 0))
    lvl = max(1, int(party_level or 1))
    lang_code = normalize_lang_code(lang)

    catalog = load_seasonal_mechanics_catalog()
    mystery_cfg = (catalog.get("seasonal_shop_catalog") or {}).get("mystery_items") or {}
    rng = random.Random(_blake2b_seed(safe_sid, safe_uid, safe_day, safe_idx, kind, bool(was_shop_bought)))

    if kind == "angpao":
        spec = mystery_cfg.get("angpao") or {}
        if was_shop_bought:
            paid_cap = max(0, int(purchase_price_paid or 0))
            if paid_cap <= 0:
                gold_awarded = 0
            else:
                r_min = float(spec.get("bought_payout_ratio_min") or 0.5)
                r_max = min(1.0, float(spec.get("bought_payout_ratio_max") or 1.0))
                lo = max(1, min(paid_cap, int(round(paid_cap * r_min))))
                hi = max(lo, min(paid_cap, int(round(paid_cap * r_max))))
                gold_awarded = rng.randint(lo, hi)
        else:
            b_min = int(spec.get("rewarded_base_min") or 25)
            b_max = int(spec.get("rewarded_base_max") or 65)
            l_bon = int(spec.get("rewarded_level_bonus") or 12)
            lo = b_min + (lvl - 1) * l_bon
            hi = max(lo, b_max + (lvl - 1) * l_bon)
            gold_awarded = rng.randint(lo, hi)

        return {
            "item_kind": "angpao",
            "gold_awarded": gold_awarded,
            "was_shop_bought": bool(was_shop_bought),
            "purchase_price_paid": int(purchase_price_paid or 0),
            "title": pick_localized_text(spec.get("titles"), lang_code, "Angpao Opened"),
            "message": pick_localized_text(spec.get("messages"), lang_code, ""),
        }

    if kind == "painted_renewal_egg":
        spec = mystery_cfg.get("painted_renewal_egg") or {}
        pool = [dict(r) for r in (spec.get("reward_pool") or ()) if isinstance(r, Mapping)]
        chosen = rng.choice(pool) if pool else {}
        hp_restore = int(chosen.get("hp_restore") or 0)
        mp_restore = int(chosen.get("mp_restore") or 0)
        gold_bonus = int(chosen.get("gold_bonus") or 0)
        if hp_restore > 0:
            hp_restore += (lvl - 1) * 3
        if mp_restore > 0:
            mp_restore += (lvl - 1) * 2
        if gold_bonus > 0:
            gold_bonus += (lvl - 1) * 4
        if was_shop_bought:
            gold_bonus = min(gold_bonus, max(0, int(purchase_price_paid or 0)))

        return {
            "item_kind": "painted_renewal_egg",
            "reward_id": str(chosen.get("id") or "egg_treat"),
            "reward_type": str(chosen.get("reward_type") or "treat"),
            "reward_name": pick_localized_text(chosen.get("names"), lang_code, "Spring Confection"),
            "hp_restore": hp_restore,
            "mp_restore": mp_restore,
            "gold_awarded": gold_bonus,
            "buffs": dict(chosen.get("buffs") or {}),
            "title": pick_localized_text(spec.get("titles"), lang_code, "Painted Renewal Egg"),
            "message": pick_localized_text(chosen.get("messages"), lang_code, ""),
        }

    return {
        "item_kind": kind,
        "gold_awarded": 0,
        "title": "",
        "message": "",
    }


__all__ = [
    "build_seasonal_and_festival_shop_items",
    "compute_festival_shop_signature",
    "resolve_mystery_festival_item_outcome",
    "roll_omikuji_fortune",
]
