"""Pure Layer-2 resolver for venue slot blueprints, zone demographic policies, and slot secrets.

Zero DB calls, zero FastAPI/api imports, zero side effects.
"""
from __future__ import annotations

import copy
import re
from typing import Any, Mapping

from content import load_slot_secrets_catalog, load_venue_profiles_catalog, scenario_data
from mechanics.world.venues.venue_templates import (
    is_civic_or_multi_wing_hub_node,
    is_node_staffable,
    parse_node_state,
    select_venue_template,
)


_FALLBACK_TEMPLATE_TO_PROFILE: dict[str, str] = {
    "bazaar_hub": "plaza_commons",
    "bazaar_hub_school": "plaza_commons",
    "apothecary_alchemy": "apothecary_curio",
    "magic_arcane": "apothecary_curio",
    "clinic_hospital": "clinic_hospital",
    "library_archive": "school_library",
    "guild_civic": "guild_hall",
    "civic_hq": "guardhouse_precinct",
    "tavern_inn": "tavern_inn",
    "cafe_restaurant": "cafe",
    "convenience_konbini": "convenience_konbini",
    "clothing_boutique": "gift_shop",
    "school_campus": "school_cafeteria",
    "general_shop": "general_shop",
}


def _normalize_scenario_key(scen_key: str) -> str:
    sk = str(scen_key or "").strip().lower()
    if not sk:
        return "fantasy"
    return str(scenario_data.COMMON_SCENARIO_ALIASES.get(sk, sk)).strip().lower()


def _slugify_slot_key(text: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "_", str(text or "").strip().lower()).strip("_")
    return cleaned or "slot"


def _merge_staff_slots(
    base_slots: list[dict[str, Any]],
    override_slots: list[Any],
) -> list[dict[str, Any]]:
    merged: list[dict[str, Any]] = [copy.deepcopy(dict(s)) for s in base_slots if isinstance(s, Mapping)]
    index: dict[str, int] = {}
    for idx, slot in enumerate(merged):
        skey = str(slot.get("slot_key") or "").strip()
        if skey and skey not in index:
            index[skey] = idx

    for item in override_slots:
        if not isinstance(item, Mapping):
            continue
        skey = str(item.get("slot_key") or "").strip()
        copied = copy.deepcopy(dict(item))
        if skey and skey in index:
            merged[index[skey]].update(copied)
        else:
            if skey:
                index[skey] = len(merged)
            merged.append(copied)
    return merged


def _merge_patron_slots(
    base: Mapping[str, Any] | None,
    override: Mapping[str, Any] | None,
) -> dict[str, Any]:
    result: dict[str, Any] = copy.deepcopy(dict(base)) if isinstance(base, Mapping) else {}
    if not isinstance(override, Mapping):
        return result
    for key, val in override.items():
        if key == "by_block" and isinstance(val, Mapping):
            blocks = result.get("by_block")
            merged_blocks = dict(blocks) if isinstance(blocks, Mapping) else {}
            merged_blocks.update(copy.deepcopy(dict(val)))
            result["by_block"] = merged_blocks
        else:
            result[key] = copy.deepcopy(val)
    return result


def _apply_scenario_override(
    scenario_overrides: Mapping[str, Any],
    norm_scen: str,
    profile_key: str,
    staff_slots: list[dict[str, Any]],
    patron_slots: dict[str, Any],
    allowed_custom_roles: list[str],
) -> tuple[list[dict[str, Any]], dict[str, Any], list[str]]:
    sc_map = scenario_overrides.get(norm_scen)
    if not isinstance(sc_map, Mapping):
        return staff_slots, patron_slots, allowed_custom_roles
    prof_ov = sc_map.get(profile_key)
    if not isinstance(prof_ov, Mapping):
        return staff_slots, patron_slots, allowed_custom_roles

    if isinstance(prof_ov.get("staff_slots"), list):
        staff_slots = _merge_staff_slots(staff_slots, prof_ov["staff_slots"])
    if isinstance(prof_ov.get("patron_archetype_weights"), Mapping):
        patron_slots = _merge_patron_slots(
            patron_slots,
            {"archetype_weights": dict(prof_ov["patron_archetype_weights"])},
        )
    if isinstance(prof_ov.get("patron_slots"), Mapping):
        patron_slots = _merge_patron_slots(patron_slots, prof_ov["patron_slots"])
    if isinstance(prof_ov.get("allowed_custom_roles"), list):
        allowed_custom_roles = [str(r) for r in prof_ov["allowed_custom_roles"] if str(r or "").strip()]
    return staff_slots, patron_slots, allowed_custom_roles


def _resolve_fallback_profile_key(tpl_key: str, location_name: str) -> str:
    low = str(location_name or "").strip().lower()
    if tpl_key == "cafe_restaurant":
        if any(k in low for k in ("restaurant", "ramen", "diner", "bistro")):
            return "restaurant"
        if "bakery" in low:
            return "bakery"
        return "cafe"
    if tpl_key == "tavern_inn":
        if re.search(r"\b(?:nightclub|club|lounge|bar)\b", low):
            return "bar_nightlife"
        return "tavern_inn"
    if tpl_key == "clothing_boutique" and "arcade" in low:
        return "arcade"
    return _FALLBACK_TEMPLATE_TO_PROFILE.get(tpl_key, tpl_key)


def resolve_node_slot_blueprint(
    node: Mapping[str, Any],
    *,
    scen_key: str,
    zone_node: Mapping[str, Any] | None = None,
    realm_node: Mapping[str, Any] | None = None,
    facility_node: Mapping[str, Any] | None = None,
    parent_node: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Resolve staff/patron slot blueprint for a world node from explicit metadata, parent inheritance, or keyword fallback."""
    if not isinstance(node, Mapping):
        return {
            "profile_key": "none",
            "staff_slots": [],
            "patron_slots": {},
            "allowed_custom_roles": [],
            "source": "none",
        }

    state = parse_node_state(node)
    if state.get("is_patron_dwelling") or state.get("no_ambient_npcs"):
        return {
            "profile_key": "none",
            "staff_slots": [],
            "patron_slots": {},
            "allowed_custom_roles": [],
            "source": "none",
        }
    raw_profile = state.get("venue_profile")
    profile_key = str(raw_profile).strip().lower() if raw_profile is not None else ""
    raw_npc_slots = state.get("npc_slots")
    npc_slots: Mapping[str, Any] = raw_npc_slots if isinstance(raw_npc_slots, Mapping) else {}

    if profile_key == "none":
        return {
            "profile_key": "none",
            "staff_slots": [],
            "patron_slots": {},
            "allowed_custom_roles": [],
            "source": "none",
        }

    catalog = load_venue_profiles_catalog()
    profiles: Mapping[str, Any] = catalog.get("profiles") if isinstance(catalog.get("profiles"), Mapping) else {}
    scenario_overrides: Mapping[str, Any] = (
        catalog.get("scenario_overrides") if isinstance(catalog.get("scenario_overrides"), Mapping) else {}
    )
    raw_sk = str(scen_key or "").strip().lower()
    norm_scen = raw_sk if raw_sk in scenario_overrides else _normalize_scenario_key(scen_key)

    if profile_key:
        base_prof = profiles.get(profile_key)
        if isinstance(base_prof, Mapping):
            staff_slots = _merge_staff_slots([], list(base_prof.get("staff_slots") or []))
            patron_slots = _merge_patron_slots({}, base_prof.get("patron_slots") if isinstance(base_prof.get("patron_slots"), Mapping) else {})
            allowed_custom_roles = [str(r) for r in (base_prof.get("allowed_custom_roles") or []) if str(r or "").strip()]
        else:
            staff_slots = []
            patron_slots = {}
            allowed_custom_roles = []

        staff_slots, patron_slots, allowed_custom_roles = _apply_scenario_override(
            scenario_overrides,
            norm_scen,
            profile_key,
            staff_slots,
            patron_slots,
            allowed_custom_roles,
        )

        if isinstance(npc_slots.get("staff_slots"), list):
            staff_slots = _merge_staff_slots(staff_slots, npc_slots["staff_slots"])
        if isinstance(npc_slots.get("patron_slots"), Mapping):
            patron_slots = _merge_patron_slots(patron_slots, npc_slots["patron_slots"])
        if isinstance(npc_slots.get("allowed_custom_roles"), list):
            allowed_custom_roles = [str(r) for r in npc_slots["allowed_custom_roles"] if str(r or "").strip()]

        return {
            "profile_key": profile_key,
            "staff_slots": staff_slots,
            "patron_slots": patron_slots,
            "allowed_custom_roles": allowed_custom_roles,
            "source": "explicit",
        }

    # Explicit npc_slots without venue_profile
    if npc_slots and isinstance(npc_slots.get("staff_slots"), list):
        staff_slots = _merge_staff_slots([], npc_slots["staff_slots"])
        patron_slots = _merge_patron_slots(
            {},
            npc_slots.get("patron_slots") if isinstance(npc_slots.get("patron_slots"), Mapping) else {},
        )
        allowed_custom_roles = (
            [str(r) for r in npc_slots["allowed_custom_roles"] if str(r or "").strip()]
            if isinstance(npc_slots.get("allowed_custom_roles"), list)
            else []
        )
        return {
            "profile_key": "",
            "staff_slots": staff_slots,
            "patron_slots": patron_slots,
            "allowed_custom_roles": allowed_custom_roles,
            "source": "explicit",
        }

    # Untagged ROOM inheritance from explicit parent ROOM "none" or non-hub parent FACILITY blueprint
    node_type = str(node.get("node_type") or "").strip().upper()
    node_id = str(node.get("node_id") or node.get("id") or "").strip()
    if node_type == "ROOM" and not npc_slots:
        if isinstance(parent_node, Mapping):
            p_type = str(parent_node.get("node_type") or "").strip().upper()
            p_id = str(parent_node.get("node_id") or parent_node.get("id") or "").strip()
            p_state = parse_node_state(parent_node)
            p_profile = str(p_state.get("venue_profile") or "").strip().lower()
            if p_type == "ROOM" and p_id != node_id and p_profile == "none":
                return {
                    "profile_key": "none",
                    "staff_slots": [],
                    "patron_slots": {},
                    "allowed_custom_roles": [],
                    "source": "none",
                    "inherited_from": p_id,
                }
        if isinstance(facility_node, Mapping):
            fac_id = str(facility_node.get("node_id") or facility_node.get("id") or "").strip()
            if fac_id and fac_id != node_id:
                fac_state = parse_node_state(facility_node)
                fac_profile = str(fac_state.get("venue_profile") or "").strip().lower()
                fac_npc_slots = fac_state.get("npc_slots")
                if not is_civic_or_multi_wing_hub_node(facility_node, scen_key=norm_scen) and (
                    fac_profile or isinstance(fac_npc_slots, Mapping)
                ):
                    if fac_profile == "none":
                        return {
                            "profile_key": "none",
                            "staff_slots": [],
                            "patron_slots": {},
                            "allowed_custom_roles": [],
                            "source": "none",
                            "inherited_from": fac_id,
                        }
                    inherited_bp = resolve_node_slot_blueprint(
                        facility_node,
                        scen_key=norm_scen,
                        zone_node=zone_node,
                        realm_node=realm_node,
                    )
                    inherited_bp["inherited_from"] = fac_id
                    return inherited_bp

    # Fallback: keyword inference via select_venue_template()
    location_name = str(node.get("name") or "").strip()
    category = str(node.get("category") or "").strip()
    tpl_key, raw_specs = select_venue_template(
        location_name,
        category=category,
        scen_key=norm_scen,
        node=dict(node),
    )

    if (
        not npc_slots
        and node_type == "FACILITY"
        and tpl_key == "general_shop"
        and not is_node_staffable(node, scen_key=norm_scen)
    ):
        return {
            "profile_key": "none",
            "staff_slots": [],
            "patron_slots": {},
            "allowed_custom_roles": [],
            "source": "none",
        }

    staff_slots = []
    seen_keys: set[str] = set()
    for idx, spec in enumerate(raw_specs):
        base_skey = _slugify_slot_key(str(spec.get("role") or spec.get("occupation") or f"slot_{idx}"))
        skey = base_skey
        if skey in seen_keys:
            skey = f"{base_skey}_{idx}"
        seen_keys.add(skey)
        entry = dict(spec)
        entry["slot_key"] = skey
        entry.setdefault("public_role", str(spec.get("role") or ""))
        entry["merchant_archetypes"] = list(spec.get("merchant_archetypes") or ())
        staff_slots.append(entry)

    mapped_profile = _resolve_fallback_profile_key(tpl_key, location_name)
    patron_slots = {}
    allowed_custom_roles = []
    if mapped_profile in profiles and isinstance(profiles[mapped_profile], Mapping):
        prof_data = profiles[mapped_profile]
        patron_slots = _merge_patron_slots(
            {},
            prof_data.get("patron_slots") if isinstance(prof_data.get("patron_slots"), Mapping) else {},
        )
        allowed_custom_roles = [str(r) for r in (prof_data.get("allowed_custom_roles") or []) if str(r or "").strip()]
        _, patron_slots, allowed_custom_roles = _apply_scenario_override(
            scenario_overrides,
            norm_scen,
            mapped_profile,
            [],
            patron_slots,
            allowed_custom_roles,
        )

    source = "fallback"
    if npc_slots:
        if isinstance(npc_slots.get("patron_slots"), Mapping):
            patron_slots = _merge_patron_slots(patron_slots, npc_slots["patron_slots"])
            source = "explicit"
        if isinstance(npc_slots.get("allowed_custom_roles"), list):
            allowed_custom_roles = [str(r) for r in npc_slots["allowed_custom_roles"] if str(r or "").strip()]
            source = "explicit"

    return {
        "profile_key": mapped_profile or tpl_key,
        "staff_slots": staff_slots,
        "patron_slots": patron_slots,
        "allowed_custom_roles": allowed_custom_roles,
        "source": source,
    }


def _extract_node_policy(node: Mapping[str, Any] | None, state: Mapping[str, Any]) -> Mapping[str, Any]:
    if isinstance(state.get("demographic_policy"), Mapping):
        return state["demographic_policy"]
    if isinstance(node, Mapping) and isinstance(node.get("demographic_policy"), Mapping):
        return node["demographic_policy"]
    return {}


def _extract_explicit_bool(
    *sources: Mapping[str, Any] | None,
    key: str,
) -> bool | None:
    for src in sources:
        if isinstance(src, Mapping) and key in src and src[key] is not None:
            return bool(src[key])
    return None


def resolve_zone_demographic_policy(
    zone_node: Mapping[str, Any] | None,
    *,
    realm_node: Mapping[str, Any] | None = None,
    scen_key: str = "",
) -> dict[str, Any]:
    """Resolve effective demographic pool policy and NPC spillover rules for a zone."""
    _ = scen_key
    z_state = parse_node_state(zone_node)
    r_state = parse_node_state(realm_node)
    z_policy = _extract_node_policy(zone_node, z_state)
    r_policy = _extract_node_policy(realm_node, r_state)

    merged_policy: dict[str, Any] = {}
    if r_policy:
        merged_policy.update(copy.deepcopy(dict(r_policy)))
    if z_policy:
        merged_policy.update(copy.deepcopy(dict(z_policy)))

    realm_id = str((realm_node or {}).get("node_id") or (realm_node or {}).get("id") or "").strip().lower()
    is_hidden_enclave = bool(
        merged_policy.get("is_hidden_enclave")
        or z_state.get("is_hidden")
        or (zone_node.get("is_hidden") if isinstance(zone_node, Mapping) else False)
        or z_state.get("veil_village_key")
        or (zone_node.get("veil_village_key") if isinstance(zone_node, Mapping) else False)
        or r_state.get("is_hidden")
        or (realm_node.get("is_hidden") if isinstance(realm_node, Mapping) else False)
    )

    z_spill = _extract_explicit_bool(z_policy, z_state, zone_node, key="npc_spillover")
    r_policy_spill = _extract_explicit_bool(r_policy, key="npc_spillover")
    r_state_spill = _extract_explicit_bool(r_state, realm_node, key="npc_spillover")
    is_primary_non_hidden = bool(
        r_state.get("is_primary_realm")
        or (realm_node.get("is_primary_realm") if isinstance(realm_node, Mapping) else False)
    ) and not is_hidden_enclave and realm_id != "realm_veiled_spirit_world"

    if realm_id == "realm_veiled_spirit_world" or is_hidden_enclave:
        npc_spillover = False
    elif z_spill is not None:
        npc_spillover = z_spill
    elif r_policy_spill is not None:
        npc_spillover = r_policy_spill
    elif r_state_spill is True:
        npc_spillover = True
    elif r_state_spill is False and not is_primary_non_hidden:
        npc_spillover = False
    else:
        npc_spillover = True

    pool_key = str(
        merged_policy.get("pool_key")
        or z_state.get("veil_village_key")
        or (zone_node.get("veil_village_key") if isinstance(zone_node, Mapping) else "")
        or "default"
    ).strip()
    raw_species = merged_policy.get("species_pool")
    species_pool = [str(s) for s in raw_species if str(s or "").strip()] if isinstance(raw_species, list) else []
    name_pool = str(merged_policy.get("name_pool") or "").strip()
    raw_weights = merged_policy.get("archetype_weights")
    archetype_weights = copy.deepcopy(dict(raw_weights)) if isinstance(raw_weights, Mapping) else {}
    pool_size = int(merged_policy.get("pool_size") or 0)
    pair_tie_ratio = float(merged_policy.get("pair_tie_ratio") or 0.0)

    return {
        "pool_key": pool_key,
        "species_pool": species_pool,
        "name_pool": name_pool,
        "archetype_weights": archetype_weights,
        "pool_size": pool_size,
        "pair_tie_ratio": pair_tie_ratio,
        "npc_spillover": npc_spillover,
        "is_hidden_enclave": is_hidden_enclave,
    }


def find_slot_secret(scen_key: str, node_id: str, slot_key: str) -> dict[str, Any] | None:
    """Look up a hidden NPC slot secret from `slot_secrets.json` by scenario, node_id, and slot_key.

    Supports optional `scenario_families` list on entries, and lets `anomalous_high_school`
    inherit `anomalous_incursions` city secrets when no AHS-specific entry overrides the slot.
    """
    norm_scen = _normalize_scenario_key(scen_key)
    nid = str(node_id or "").strip().lower()
    skey = str(slot_key or "").strip().lower()
    if not norm_scen or not nid or not skey:
        return None

    catalog = load_slot_secrets_catalog()
    secrets = catalog.get("secrets") if isinstance(catalog, Mapping) else None
    if not isinstance(secrets, list):
        return None

    inherited_match: Mapping[str, Any] | None = None
    for entry in secrets:
        if not isinstance(entry, Mapping):
            continue
        e_nid = str(entry.get("node_id") or "").strip().lower()
        e_skey = str(entry.get("slot_key") or "").strip().lower()
        e_legacy = str(entry.get("legacy_slot_id") or "").strip().lower()
        if e_nid != nid or (e_skey != skey and not (e_legacy and e_legacy == skey)):
            continue
        e_scen = str(entry.get("scenario_family") or "").strip().lower()
        extra_fams = {
            str(f or "").strip().lower()
            for f in (entry.get("scenario_families") or ())
            if str(f or "").strip()
        }
        if e_scen == norm_scen or norm_scen in extra_fams:
            return copy.deepcopy(dict(entry))
        if norm_scen == "anomalous_high_school" and e_scen == "anomalous_incursions" and inherited_match is None:
            inherited_match = entry
    if inherited_match is not None:
        return copy.deepcopy(dict(inherited_match))
    return None
