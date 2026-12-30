"""Central path constants and cached loaders for Hikayat's static JSON content."""
from __future__ import annotations

import copy
import functools
import json
from pathlib import Path
from typing import Any, Callable, Dict, FrozenSet, List

REPO_ROOT: Path = Path(__file__).resolve().parent.parent
DATA_DIR: Path = REPO_ROOT / "data"
CONTENT_DIR: Path = REPO_ROOT / "content"
JSON_DIR: Path = CONTENT_DIR / "json"

CAMPAIGNS_DIR: Path = JSON_DIR / "campaigns"
CHARACTERS_DIR: Path = JSON_DIR / "characters"
LOCATIONS_DIR: Path = JSON_DIR / "locations"
NARRATIVE_DIR: Path = JSON_DIR / "narrative"
LORE_DIR: Path = JSON_DIR / "lore"
WORLD_DIR: Path = JSON_DIR / "world"
ENEMIES_CATALOG_DIR: Path = JSON_DIR / "enemies"

# Campaigns
GENRES_PATH: Path = CAMPAIGNS_DIR / "genres.json"
SCENARIOS_PATH: Path = CAMPAIGNS_DIR / "scenarios.json"
STARTING_HOOKS_DIR: Path = CAMPAIGNS_DIR / "starting_hooks"

# Characters
CLASS_TEMPLATES_DIR: Path = CHARACTERS_DIR / "classes"
ANOMALOUS_STARTER_CLASSES_PATH: Path = CHARACTERS_DIR / "anomalous_starter_classes.json"
CLASS_WEAPON_LOCALES_PATH: Path = CHARACTERS_DIR / "class_weapon_locales.json"
STARTING_WEAPONS_PATH: Path = CHARACTERS_DIR / "starting_weapons.json"
NAMEGEN_DATA_PATH: Path = CHARACTERS_DIR / "namegen_data.json"
PHYSICAL_CONTINUITY_LEXICON_PATH: Path = CHARACTERS_DIR / "physical_continuity_lexicon.json"

# Locations
LOCATIONS_SEED_DIR: Path = LOCATIONS_DIR / "seeds"
FOLKLORE_VILLAGES_PATH: Path = LOCATIONS_DIR / "folklore_villages.json"
ANOMALOUS_SITES_DIR: Path = LOCATIONS_DIR / "anomalous_sites"
DYNAMIC_REALM_TEMPLATES_PATH: Path = LOCATIONS_DIR / "dynamic_realm_templates.json"

# Narrative
QUEST_ENGINES_PATH: Path = NARRATIVE_DIR / "quest_engines.json"
QUEST_VENUE_CAPABILITIES_PATH: Path = NARRATIVE_DIR / "quest_venue_capabilities.json"
CAMPAIGN_STORYLETS_PATH: Path = NARRATIVE_DIR / "campaign_storylets.json"
WORLD_EVENTS_PATH: Path = NARRATIVE_DIR / "world_events.json"
HIGH_SCHOOL_SEMESTER_ARCS_PATH: Path = NARRATIVE_DIR / "high_school_semester_arcs.json"
PROLOGUE_PROFILES_PATH: Path = NARRATIVE_DIR / "prologue_profiles.json"

# World
CALENDAR_WEATHER_PATH: Path = WORLD_DIR / "calendar_weather.json"
FESTIVALS_PATH: Path = WORLD_DIR / "festivals.json"
SEASONAL_MECHANICS_PATH: Path = WORLD_DIR / "seasonal_mechanics.json"
VENUE_PROFILES_PATH: Path = WORLD_DIR / "venue_profiles.json"
SLOT_SECRETS_PATH: Path = WORLD_DIR / "slot_secrets.json"

# Lore
FOLKLORE_CODEX_DIR: Path = LORE_DIR / "folklore_codex"
ENTITY_PATRONS_PATH: Path = LORE_DIR / "entity_patrons.json"
ANOMALY_PROCEDURAL_POOLS_PATH: Path = LORE_DIR / "anomaly_procedural_pools.json"

DIRECTORY_CATALOG_KEYS: FrozenSet[str] = frozenset({
    "class_templates",
    "locations_seed",
    "anomalous_sites",
    "folklore_codex",
    "starting_hooks",
    "enemies",
})

ALL_CATALOG_PATHS: Dict[str, Path] = {
    "genres": GENRES_PATH,
    "scenarios": SCENARIOS_PATH,
    "starting_hooks": STARTING_HOOKS_DIR,
    "class_templates": CLASS_TEMPLATES_DIR,
    "anomalous_starter_classes": ANOMALOUS_STARTER_CLASSES_PATH,
    "class_weapon_locales": CLASS_WEAPON_LOCALES_PATH,
    "starting_weapons": STARTING_WEAPONS_PATH,
    "namegen_data": NAMEGEN_DATA_PATH,
    "locations_seed": LOCATIONS_SEED_DIR,
    "folklore_villages": FOLKLORE_VILLAGES_PATH,
    "anomalous_sites": ANOMALOUS_SITES_DIR,
    "dynamic_realm_templates": DYNAMIC_REALM_TEMPLATES_PATH,
    "quest_engines": QUEST_ENGINES_PATH,
    "quest_venue_capabilities": QUEST_VENUE_CAPABILITIES_PATH,
    "campaign_storylets": CAMPAIGN_STORYLETS_PATH,
    "world_events": WORLD_EVENTS_PATH,
    "high_school_semester_arcs": HIGH_SCHOOL_SEMESTER_ARCS_PATH,
    "prologue_profiles": PROLOGUE_PROFILES_PATH,
    "calendar_weather": CALENDAR_WEATHER_PATH,
    "physical_continuity_lexicon": PHYSICAL_CONTINUITY_LEXICON_PATH,
    "festivals": FESTIVALS_PATH,
    "seasonal_mechanics": SEASONAL_MECHANICS_PATH,
    "venue_profiles": VENUE_PROFILES_PATH,
    "slot_secrets": SLOT_SECRETS_PATH,
    "folklore_codex": FOLKLORE_CODEX_DIR,
    "entity_patrons": ENTITY_PATRONS_PATH,
    "anomaly_procedural_pools": ANOMALY_PROCEDURAL_POOLS_PATH,
    "enemies": ENEMIES_CATALOG_DIR,
}


def catalog_path(key: str) -> Path:
    """Return the file or directory Path for a canonical static JSON catalog key."""
    if key not in ALL_CATALOG_PATHS:
        raise KeyError(f"Unknown catalog key: {key!r}")
    return ALL_CATALOG_PATHS[key]


def _read_json_file(path: Path) -> Any:
    """Read and parse a UTF-8 JSON file."""
    return json.loads(path.read_text(encoding="utf-8"))


def _load_scenario_catalog_dir(directory: Path) -> Dict[str, Any]:
    """Assemble a scenario-keyed catalog dict from per-scenario JSON files and `_aliases.json`."""
    if not directory.is_dir():
        raise FileNotFoundError(f"Catalog directory not found: {directory}")

    meta_path = directory / "_meta.json"
    preferred_order: List[str] = []
    if meta_path.is_file():
        meta_raw = _read_json_file(meta_path)
        if isinstance(meta_raw, dict):
            preferred_order = [str(k) for k in (meta_raw.get("order") or [])]

    aliases_path = directory / "_aliases.json"
    aliases: Dict[str, str] = {}
    if aliases_path.is_file():
        aliases_raw = _read_json_file(aliases_path)
        if not isinstance(aliases_raw, dict):
            raise ValueError(f"Expected dict in {aliases_path}")
        aliases = {str(k): str(v) for k, v in aliases_raw.items()}

    canonical: Dict[str, Any] = {}
    for file_path in sorted(directory.glob("*.json")):
        if file_path.name.startswith("_"):
            continue
        canonical[file_path.stem] = _read_json_file(file_path)

    for alias_key, target_key in aliases.items():
        if target_key not in canonical:
            raise KeyError(
                f"Alias {alias_key!r} references missing target {target_key!r} in {directory}"
            )

    result: Dict[str, Any] = {}
    for key in preferred_order:
        if key in canonical:
            result[key] = canonical[key]
        elif key in aliases:
            # Deep-copy alias entries so scenario-specific in-memory tweaks never cross-contaminate.
            result[key] = copy.deepcopy(canonical[aliases[key]])

    for key in sorted(canonical):
        if key not in result:
            result[key] = canonical[key]

    for alias_key, target_key in aliases.items():
        if alias_key not in result:
            result[alias_key] = copy.deepcopy(canonical[target_key])

    return result


def _edge_pair_key(from_id: str, to_id: str) -> tuple[str, str]:
    """Return a canonical order-independent key for a room edge endpoint pair."""
    return (from_id, to_id) if from_id <= to_id else (to_id, from_id)


def _index_sub_locations(
    node: Dict[str, Any], out: Dict[str, Dict[str, Any]] | None = None
) -> Dict[str, Dict[str, Any]]:
    """Index all recursive `sub_locations` dicts beneath `node` by string ID."""
    index: Dict[str, Dict[str, Any]] = out if out is not None else {}
    for child in node.get("sub_locations") or []:
        if not isinstance(child, dict):
            continue
        cid = str(child.get("id") or "").strip()
        if cid:
            index[cid] = child
        _index_sub_locations(child, index)
    return index


def _apply_id_remap(node: Dict[str, Any], id_remap: Dict[str, str]) -> None:
    """Apply a single-pass ID remap recursively across node IDs, corridor hubs, parent_sub_id, and room edges."""
    if isinstance(node.get("id"), str) and node["id"] in id_remap:
        node["id"] = id_remap[node["id"]]
    if isinstance(node.get("corridor_hub"), str) and node["corridor_hub"] in id_remap:
        node["corridor_hub"] = id_remap[node["corridor_hub"]]
    if isinstance(node.get("parent_sub_id"), str) and node["parent_sub_id"] in id_remap:
        node["parent_sub_id"] = id_remap[node["parent_sub_id"]]
    for edge in node.get("room_edges") or []:
        if not isinstance(edge, dict):
            continue
        if isinstance(edge.get("from"), str) and edge["from"] in id_remap:
            edge["from"] = id_remap[edge["from"]]
        if isinstance(edge.get("to"), str) and edge["to"] in id_remap:
            edge["to"] = id_remap[edge["to"]]
    for child in node.get("sub_locations") or []:
        if isinstance(child, dict):
            _apply_id_remap(child, id_remap)


def _collect_subtree_ids(node: Dict[str, Any], out: set[str]) -> None:
    """Collect a node's ID and all recursive descendant `sub_locations` IDs."""
    nid = str(node.get("id") or "").strip()
    if nid:
        out.add(nid)
    for child in node.get("sub_locations") or []:
        if isinstance(child, dict):
            _collect_subtree_ids(child, out)


def _prune_sub_locations(
    node: Dict[str, Any], omit_ids: set[str], removed_ids: set[str]
) -> None:
    """Remove matching `sub_locations` recursively and record all dropped node IDs."""
    subs = node.get("sub_locations")
    if not isinstance(subs, list):
        return
    kept: List[Any] = []
    for child in subs:
        if not isinstance(child, dict):
            kept.append(child)
            continue
        cid = str(child.get("id") or "").strip()
        if cid and cid in omit_ids:
            _collect_subtree_ids(child, removed_ids)
            continue
        _prune_sub_locations(child, omit_ids, removed_ids)
        kept.append(child)
    node["sub_locations"] = kept


def _prune_room_edges(
    node: Dict[str, Any],
    removed_ids: set[str],
    omit_edge_pairs: set[tuple[str, str]],
) -> None:
    """Drop `room_edges` incident to removed nodes or matching omitted endpoint pairs."""
    edges = node.get("room_edges")
    if isinstance(edges, list):
        kept_edges: List[Any] = []
        for edge in edges:
            if not isinstance(edge, dict):
                kept_edges.append(edge)
                continue
            from_id = str(edge.get("from") or "").strip()
            to_id = str(edge.get("to") or "").strip()
            if from_id in removed_ids or to_id in removed_ids:
                continue
            if _edge_pair_key(from_id, to_id) in omit_edge_pairs:
                continue
            kept_edges.append(edge)
        node["room_edges"] = kept_edges
    for child in node.get("sub_locations") or []:
        if isinstance(child, dict):
            _prune_room_edges(child, removed_ids, omit_edge_pairs)


def _load_fragment_facility(
    ref_str: str, seed_dir: Path, fragment_cache: Dict[Path, Dict[str, Any]]
) -> Dict[str, Any]:
    """Load and deep-copy a single facility dict referenced via `<rel_path>#<facility_id>`."""
    if "#" not in ref_str:
        raise ValueError(
            f"Invalid facility_ref {ref_str!r}: expected '<rel_path>#<facility_id>'"
        )
    rel_path_str, frag_id = ref_str.split("#", 1)
    rel_path_str = rel_path_str.strip()
    frag_id = frag_id.strip()
    if not rel_path_str or not frag_id:
        raise ValueError(
            f"Invalid facility_ref {ref_str!r}: empty path or facility ID"
        )
    if Path(rel_path_str).is_absolute():
        raise ValueError(
            f"facility_ref path {rel_path_str!r} must be relative and inside LOCATIONS_SEED_DIR"
        )
    base_resolved = seed_dir.resolve()
    target_path = (base_resolved / rel_path_str).resolve()
    try:
        target_path.relative_to(base_resolved)
    except ValueError as exc:
        raise ValueError(
            f"facility_ref path {rel_path_str!r} escapes LOCATIONS_SEED_DIR"
        ) from exc
    if not target_path.is_file():
        raise FileNotFoundError(f"Fragment file not found for {ref_str!r}: {target_path}")

    if target_path not in fragment_cache:
        parsed = _read_json_file(target_path)
        if not isinstance(parsed, dict):
            raise ValueError(f"Expected dict in location fragment {target_path}")
        fragment_cache[target_path] = parsed

    frag_data = fragment_cache[target_path]
    if frag_id not in frag_data:
        raise KeyError(f"Facility {frag_id!r} not found in fragment {rel_path_str!r}")
    raw_facility = frag_data[frag_id]
    if not isinstance(raw_facility, dict):
        raise ValueError(f"Expected dict for facility {frag_id!r} in {rel_path_str!r}")
    return copy.deepcopy(raw_facility)


def _resolve_facility_ref(
    spec: Dict[str, Any], seed_dir: Path, fragment_cache: Dict[Path, Dict[str, Any]]
) -> Dict[str, Any]:
    """Resolve a `facility_ref` directive in the canonical 7-step composition order."""
    ref_raw = spec.get("facility_ref")
    if not isinstance(ref_raw, str) or not ref_raw.strip():
        raise ValueError(f"Invalid 'facility_ref' directive: {ref_raw!r}")
    ref_str = ref_raw.strip()

    # Step 1: Load and deep-copy fragment facility (path-traversal guarded).
    facility = _load_fragment_facility(ref_str, seed_dir, fragment_cache)

    # Step 2: Apply id_remap recursively across id, sub_locations[*].id, corridor_hub, parent_sub_id, room_edges.
    id_remap_raw = spec.get("id_remap")
    if id_remap_raw is not None:
        if not isinstance(id_remap_raw, dict):
            raise ValueError(f"Expected dict for 'id_remap' in facility_ref {ref_str!r}")
        id_remap = {str(k): str(v) for k, v in id_remap_raw.items()}
        if id_remap:
            _apply_id_remap(facility, id_remap)

    # Step 3: Shallow-merge override_fields (never silently overwrite sub_locations).
    override_fields = spec.get("override_fields")
    if override_fields is not None:
        if not isinstance(override_fields, dict):
            raise ValueError(f"Expected dict for 'override_fields' in facility_ref {ref_str!r}")
        if "sub_locations" in override_fields:
            raise ValueError(
                f"facility_ref {ref_str!r} cannot overwrite 'sub_locations' via override_fields"
            )
        for key, value in override_fields.items():
            facility[key] = copy.deepcopy(value)

    # Step 4: Apply sub_overrides recursively by post-remap id (KeyError if absent).
    sub_overrides = spec.get("sub_overrides")
    if sub_overrides is not None:
        if not isinstance(sub_overrides, dict):
            raise ValueError(f"Expected dict for 'sub_overrides' in facility_ref {ref_str!r}")
        node_index = _index_sub_locations(facility)
        for target_id, patch in sub_overrides.items():
            tid = str(target_id)
            if tid not in node_index:
                raise KeyError(
                    f"sub_overrides target {tid!r} not found in facility_ref {ref_str!r}"
                )
            if not isinstance(patch, dict):
                raise ValueError(
                    f"Expected dict for sub_overrides[{tid!r}] in facility_ref {ref_str!r}"
                )
            target_node = node_index[tid]
            for key, value in patch.items():
                target_node[key] = copy.deepcopy(value)

    # Step 5: Remove omit_sub_ids recursively and prune incident edges, then drop omit_room_edges.
    omit_sub_ids_raw = spec.get("omit_sub_ids") or []
    if not isinstance(omit_sub_ids_raw, list):
        raise ValueError(f"Expected list for 'omit_sub_ids' in facility_ref {ref_str!r}")
    omit_ids = {str(nid).strip() for nid in omit_sub_ids_raw if str(nid).strip()}
    removed_ids: set[str] = set()
    if omit_ids:
        _prune_sub_locations(facility, omit_ids, removed_ids)

    omit_edges_raw = spec.get("omit_room_edges") or []
    if not isinstance(omit_edges_raw, list):
        raise ValueError(f"Expected list for 'omit_room_edges' in facility_ref {ref_str!r}")
    omit_edge_pairs: set[tuple[str, str]] = set()
    for edge in omit_edges_raw:
        if not isinstance(edge, dict):
            raise ValueError(f"Expected dict in 'omit_room_edges' for {ref_str!r}")
        from_id = str(edge.get("from") or "").strip()
        to_id = str(edge.get("to") or "").strip()
        if not from_id or not to_id:
            raise ValueError(
                f"Expected non-empty 'from' and 'to' in 'omit_room_edges' for {ref_str!r}"
            )
        omit_edge_pairs.add(_edge_pair_key(from_id, to_id))

    if removed_ids or omit_edge_pairs:
        _prune_room_edges(facility, removed_ids, omit_edge_pairs)

    # Step 6: Insert extra_sub_locations (stripping attach_under; KeyError if target missing).
    extra_subs = spec.get("extra_sub_locations") or []
    if not isinstance(extra_subs, list):
        raise ValueError(
            f"Expected list for 'extra_sub_locations' in facility_ref {ref_str!r}"
        )
    fac_id = str(facility.get("id") or "").strip()
    for raw_extra in extra_subs:
        if not isinstance(raw_extra, dict):
            raise ValueError(
                f"Expected dict in 'extra_sub_locations' for facility_ref {ref_str!r}"
            )
        extra_node = copy.deepcopy(raw_extra)
        attach_under = extra_node.pop("attach_under", None)
        attach_id = str(attach_under).strip() if attach_under is not None else ""
        if not attach_id or attach_id == fac_id:
            parent_node = facility
        else:
            node_index = _index_sub_locations(facility)
            if attach_id not in node_index:
                raise KeyError(
                    f"attach_under target {attach_id!r} not found in facility_ref {ref_str!r}"
                )
            parent_node = node_index[attach_id]
        subs = parent_node.get("sub_locations")
        if subs is None:
            subs = []
            parent_node["sub_locations"] = subs
        elif not isinstance(subs, list):
            raise ValueError(
                f"Expected list for 'sub_locations' on {parent_node.get('id')!r}"
            )
        subs.append(extra_node)

    # Step 7: Append extra_room_edges (validate both endpoints exist in resolved node ID set).
    extra_edges = spec.get("extra_room_edges") or []
    if not isinstance(extra_edges, list):
        raise ValueError(f"Expected list for 'extra_room_edges' in facility_ref {ref_str!r}")
    if extra_edges:
        valid_ids = set(_index_sub_locations(facility).keys())
        if fac_id:
            valid_ids.add(fac_id)
        room_edges = facility.get("room_edges")
        if room_edges is None:
            room_edges = []
            facility["room_edges"] = room_edges
        elif not isinstance(room_edges, list):
            raise ValueError(
                f"Expected list for 'room_edges' on facility_ref {ref_str!r}"
            )
        for raw_edge in extra_edges:
            if not isinstance(raw_edge, dict):
                raise ValueError(
                    f"Expected dict in 'extra_room_edges' for facility_ref {ref_str!r}"
                )
            from_id = str(raw_edge.get("from") or "").strip()
            to_id = str(raw_edge.get("to") or "").strip()
            if not from_id or not to_id:
                raise ValueError(
                    f"Expected non-empty 'from' and 'to' in 'extra_room_edges' for {ref_str!r}"
                )
            if from_id not in valid_ids:
                raise KeyError(
                    f"extra_room_edges 'from' node {from_id!r} not found in facility_ref {ref_str!r}"
                )
            if to_id not in valid_ids:
                raise KeyError(
                    f"extra_room_edges 'to' node {to_id!r} not found in facility_ref {ref_str!r}"
                )
            room_edges.append(copy.deepcopy(raw_edge))

    return facility


def _resolve_facility_entry(
    entry: Any, seed_dir: Path, fragment_cache: Dict[Path, Dict[str, Any]]
) -> Dict[str, Any]:
    """Resolve either a `facility_ref` directive dict or a literal facility dict."""
    if not isinstance(entry, dict):
        raise ValueError(f"Expected facility dict or facility_ref, got {type(entry).__name__}")
    if "facility_ref" in entry:
        return _resolve_facility_ref(entry, seed_dir, fragment_cache)
    return copy.deepcopy(entry)


def _iter_payload_zones(payload: Dict[str, Any]) -> List[tuple[str | None, Dict[str, Any]]]:
    """Yield `(realm_id, zone_dict)` pairs across `realms` (skipping ephemeral realms) and `zones`."""
    entries: List[tuple[str | None, Dict[str, Any]]] = []
    if isinstance(payload.get("realms"), list):
        for realm in payload["realms"]:
            if not isinstance(realm, dict):
                continue
            realm_id = str(realm.get("id") or "").strip() or None
            for zone in realm.get("zones") or []:
                if isinstance(zone, dict):
                    entries.append((realm_id, zone))
    if isinstance(payload.get("zones"), list):
        for zone in payload["zones"]:
            if isinstance(zone, dict):
                entries.append((None, zone))
    return entries


def _resolve_inline_facility_refs(
    payload: Dict[str, Any], seed_dir: Path, fragment_cache: Dict[Path, Dict[str, Any]]
) -> None:
    """Resolve any `facility_ref` objects directly inside zone `primary_locations` lists."""
    for _, zone in _iter_payload_zones(payload):
        primary_locations = zone.get("primary_locations")
        if not isinstance(primary_locations, list):
            continue
        zone["primary_locations"] = [
            _resolve_facility_entry(entry, seed_dir, fragment_cache)
            if isinstance(entry, dict) and "facility_ref" in entry
            else entry
            for entry in primary_locations
        ]


def _apply_zone_patches(
    payload: Dict[str, Any],
    patches: List[Any],
    seed_dir: Path,
    fragment_cache: Dict[Path, Dict[str, Any]],
) -> None:
    """Apply declarative `zone_patches` onto matching zones in `payload`."""
    zones_index = _iter_payload_zones(payload)
    for patch in patches:
        if not isinstance(patch, dict):
            raise ValueError(f"Expected dict in zone_patches, got {type(patch).__name__}")
        zone_id = str(patch.get("zone_id") or "").strip()
        if not zone_id:
            raise ValueError("zone_patch entry missing non-empty 'zone_id'")
        realm_raw = patch.get("realm_id")
        realm_id = str(realm_raw).strip() if realm_raw is not None and str(realm_raw).strip() else None

        matches = [
            zone
            for entry_realm_id, zone in zones_index
            if str(zone.get("id") or "").strip() == zone_id
            and (realm_id is None or entry_realm_id == realm_id)
        ]
        if not matches:
            raise KeyError(f"Zone {zone_id!r} (realm_id={realm_id!r}) not found for zone_patch")
        if len(matches) > 1:
            raise ValueError(
                f"Ambiguous zone_patch target {zone_id!r} across multiple realms; specify realm_id"
            )
        zone = matches[0]

        override_fields = patch.get("override_fields")
        if override_fields is not None:
            if not isinstance(override_fields, dict):
                raise ValueError(f"Expected dict for zone_patch override_fields on {zone_id!r}")
            if "primary_locations" in override_fields:
                raise ValueError(
                    f"zone_patch for {zone_id!r} cannot overwrite 'primary_locations' via override_fields"
                )
            for key, value in override_fields.items():
                zone[key] = copy.deepcopy(value)

        primary_locations = zone.get("primary_locations")
        if primary_locations is None:
            primary_locations = []
            zone["primary_locations"] = primary_locations
        elif not isinstance(primary_locations, list):
            raise ValueError(f"Expected list for 'primary_locations' in zone {zone_id!r}")

        remove_raw = patch.get("remove_facility_ids") or []
        if not isinstance(remove_raw, list):
            raise ValueError(f"Expected list for 'remove_facility_ids' in zone {zone_id!r}")
        remove_ids = {str(fid).strip() for fid in remove_raw if str(fid).strip()}
        if remove_ids:
            primary_locations[:] = [
                item
                for item in primary_locations
                if not (isinstance(item, dict) and str(item.get("id") or "").strip() in remove_ids)
            ]

        replace_raw = patch.get("replace_facilities") or []
        if not isinstance(replace_raw, list):
            raise ValueError(f"Expected list for 'replace_facilities' in zone {zone_id!r}")
        for entry in replace_raw:
            fac = _resolve_facility_entry(entry, seed_dir, fragment_cache)
            fac_id = str(fac.get("id") or "").strip()
            replaced = False
            for idx, existing in enumerate(primary_locations):
                if isinstance(existing, dict) and str(existing.get("id") or "").strip() == fac_id:
                    primary_locations[idx] = fac
                    replaced = True
                    break
            if not replaced:
                raise KeyError(
                    f"replace_facilities target {fac_id!r} not found in zone {zone_id!r}"
                )

        append_raw = patch.get("append_facilities") or []
        if not isinstance(append_raw, list):
            raise ValueError(f"Expected list for 'append_facilities' in zone {zone_id!r}")
        existing_ids = {
            str(item.get("id") or "").strip()
            for item in primary_locations
            if isinstance(item, dict) and str(item.get("id") or "").strip()
        }
        for entry in append_raw:
            fac = _resolve_facility_entry(entry, seed_dir, fragment_cache)
            fac_id = str(fac.get("id") or "").strip()
            if fac_id and fac_id in existing_ids:
                raise ValueError(
                    f"Duplicate facility ID {fac_id!r} in append_facilities for zone {zone_id!r}"
                )
            primary_locations.append(fac)
            if fac_id:
                existing_ids.add(fac_id)


def _resolve_location_seed_stem(
    stem: str,
    raw_by_stem: Dict[str, Any],
    resolved_cache: Dict[str, Any],
    visiting: set[str],
    seed_dir: Path,
    fragment_cache: Dict[Path, Dict[str, Any]],
) -> Any:
    """Resolve one locations seed file, applying `extends`, inline `facility_ref`, and `zone_patches`."""
    if stem in resolved_cache:
        return resolved_cache[stem]
    if stem in visiting:
        raise ValueError(f"Cyclic locations_seed extends detected at {stem!r}")
    if stem not in raw_by_stem:
        raise KeyError(f"Missing locations_seed source {stem!r} in {seed_dir}")

    visiting.add(stem)
    try:
        raw = raw_by_stem[stem]
        if not isinstance(raw, dict):
            raise ValueError(f"Expected dict in {seed_dir / f'{stem}.json'}")

        if "extends" in raw and raw["extends"] is not None:
            base_raw = raw["extends"]
            if not isinstance(base_raw, str) or not base_raw.strip():
                raise ValueError(f"Invalid 'extends' value in {stem!r}: {base_raw!r}")
            base_payload = _resolve_location_seed_stem(
                base_raw.strip(),
                raw_by_stem,
                resolved_cache,
                visiting,
                seed_dir,
                fragment_cache,
            )
            payload: Dict[str, Any] = copy.deepcopy(base_payload)
            for key, value in raw.items():
                if key not in ("extends", "zone_patches"):
                    payload[key] = copy.deepcopy(value)
        else:
            payload = {
                key: copy.deepcopy(value)
                for key, value in raw.items()
                if key != "zone_patches"
            }

        _resolve_inline_facility_refs(payload, seed_dir, fragment_cache)

        if "zone_patches" in raw and raw["zone_patches"] is not None:
            patches = raw["zone_patches"]
            if not isinstance(patches, list):
                raise ValueError(f"Expected list for 'zone_patches' in {stem!r}")
            _apply_zone_patches(payload, patches, seed_dir, fragment_cache)

        resolved_cache[stem] = payload
        return payload
    finally:
        visiting.discard(stem)


@functools.lru_cache(maxsize=1)
def load_locations_seed_catalog() -> Dict[str, Any]:
    """Load, compose, and cache the locations seed catalog from `content/json/locations/seeds/`."""
    directory = LOCATIONS_SEED_DIR
    if not directory.is_dir():
        raise FileNotFoundError(f"Catalog directory not found: {directory}")

    meta_path = directory / "_meta.json"
    preferred_order: List[str] = []
    if meta_path.is_file():
        meta_raw = _read_json_file(meta_path)
        if isinstance(meta_raw, dict):
            preferred_order = [str(k) for k in (meta_raw.get("order") or [])]

    aliases_path = directory / "_aliases.json"
    aliases: Dict[str, str] = {}
    if aliases_path.is_file():
        aliases_raw = _read_json_file(aliases_path)
        if not isinstance(aliases_raw, dict):
            raise ValueError(f"Expected dict in {aliases_path}")
        aliases = {str(k): str(v) for k, v in aliases_raw.items()}

    raw_by_stem: Dict[str, Any] = {}
    for file_path in sorted(directory.glob("*.json")):
        if file_path.name.startswith("_"):
            continue
        raw_by_stem[file_path.stem] = _read_json_file(file_path)

    canonical: Dict[str, Any] = {}
    fragment_cache: Dict[Path, Dict[str, Any]] = {}
    for stem in sorted(raw_by_stem):
        _resolve_location_seed_stem(
            stem, raw_by_stem, canonical, set(), directory, fragment_cache
        )

    for alias_key, target_key in aliases.items():
        if target_key not in canonical:
            raise KeyError(
                f"Alias {alias_key!r} references missing target {target_key!r} in {directory}"
            )

    result: Dict[str, Any] = {}
    for key in preferred_order:
        if key in canonical:
            result[key] = canonical[key]
        elif key in aliases:
            # Deep-copy alias entries so scenario-specific in-memory tweaks never cross-contaminate.
            result[key] = copy.deepcopy(canonical[aliases[key]])

    for key in sorted(canonical):
        if key not in result:
            result[key] = canonical[key]

    for alias_key, target_key in aliases.items():
        if alias_key not in result:
            result[alias_key] = copy.deepcopy(canonical[target_key])

    return result


@functools.lru_cache(maxsize=1)
def load_class_templates_catalog() -> Dict[str, Any]:
    """Load and cache the assembled class templates catalog from `content/json/characters/classes/`."""
    return _load_scenario_catalog_dir(CLASS_TEMPLATES_DIR)


@functools.lru_cache(maxsize=1)
def load_folklore_codex_catalog() -> Dict[str, Any]:
    """Load and cache the assembled folklore codex catalog from `content/json/lore/folklore_codex/`."""
    if not FOLKLORE_CODEX_DIR.is_dir():
        raise FileNotFoundError(f"Folklore codex directory not found: {FOLKLORE_CODEX_DIR}")

    meta = _read_json_file(FOLKLORE_CODEX_DIR / "_meta.json")
    taboo_locales = _read_json_file(FOLKLORE_CODEX_DIR / "taboo_locales.json")
    traditions = list(meta.get("traditions") or [])
    entries: List[Dict[str, Any]] = []
    for trad in traditions:
        trad_key = str(trad.get("key") or "").strip()
        if not trad_key:
            continue
        chunk_path = FOLKLORE_CODEX_DIR / f"{trad_key}.json"
        chunk = _read_json_file(chunk_path)
        if not isinstance(chunk, list):
            raise ValueError(f"Expected list of entries in {chunk_path}")
        entries.extend(chunk)

    return {
        "version": meta.get("version"),
        "traditions": traditions,
        "entries": entries,
        "taboo_locales": taboo_locales,
    }


@functools.lru_cache(maxsize=1)
def load_anomalous_sites_catalog() -> Dict[str, Any]:
    """Load and cache the assembled anomalous sites catalog from `content/json/locations/anomalous_sites/`."""
    if not ANOMALOUS_SITES_DIR.is_dir():
        raise FileNotFoundError(f"Anomalous sites directory not found: {ANOMALOUS_SITES_DIR}")

    meta = _read_json_file(ANOMALOUS_SITES_DIR / "_meta.json")
    if not isinstance(meta, dict):
        raise ValueError(f"Expected dict in {ANOMALOUS_SITES_DIR / '_meta.json'}")

    site_order = [str(sid) for sid in (meta.get("_site_order") or [])]
    result: Dict[str, Any] = {}
    for key, val in meta.items():
        if not str(key).startswith("_"):
            result[key] = val

    merged_sites: Dict[str, Any] = {}
    for file_path in sorted(ANOMALOUS_SITES_DIR.glob("*.json")):
        if file_path.name.startswith("_"):
            continue
        group = _read_json_file(file_path)
        if not isinstance(group, dict):
            raise ValueError(f"Expected dict of sites in {file_path}")
        for sid, spec in group.items():
            if sid in merged_sites:
                raise ValueError(f"Duplicate anomalous site ID {sid!r} in {file_path}")
            merged_sites[sid] = spec

    ordered_sites: Dict[str, Any] = {}
    for sid in site_order:
        if sid in merged_sites:
            ordered_sites[sid] = merged_sites[sid]
    for sid, spec in merged_sites.items():
        if sid not in ordered_sites:
            ordered_sites[sid] = spec

    result["sites"] = ordered_sites
    return result


@functools.lru_cache(maxsize=1)
def load_enemies_catalog() -> Dict[str, Any]:
    """Load and cache the split 5-pillar enemy catalogs from `content/json/enemies/`."""
    if not ENEMIES_CATALOG_DIR.is_dir():
        raise FileNotFoundError(f"Enemies catalog directory not found: {ENEMIES_CATALOG_DIR}")

    meta = _read_json_file(ENEMIES_CATALOG_DIR / "_meta.json")
    lineages = _read_json_file(ENEMIES_CATALOG_DIR / "_lineages.json")
    roles = _read_json_file(ENEMIES_CATALOG_DIR / "roles.json")
    affixes = _read_json_file(ENEMIES_CATALOG_DIR / "affixes.json")
    packs = _read_json_file(ENEMIES_CATALOG_DIR / "packs.json")
    name_grammars = _read_json_file(ENEMIES_CATALOG_DIR / "name_grammars.json")

    if not isinstance(meta, dict):
        raise ValueError(f"Expected dict in {ENEMIES_CATALOG_DIR / '_meta.json'}")
    if not isinstance(lineages, dict):
        raise ValueError(f"Expected dict in {ENEMIES_CATALOG_DIR / '_lineages.json'}")
    if not isinstance(roles, dict):
        raise ValueError(f"Expected dict in {ENEMIES_CATALOG_DIR / 'roles.json'}")
    if not isinstance(affixes, dict):
        raise ValueError(f"Expected dict in {ENEMIES_CATALOG_DIR / 'affixes.json'}")
    if not isinstance(packs, dict):
        raise ValueError(f"Expected dict in {ENEMIES_CATALOG_DIR / 'packs.json'}")
    if not isinstance(name_grammars, dict):
        raise ValueError(f"Expected dict in {ENEMIES_CATALOG_DIR / 'name_grammars.json'}")

    species_dir = ENEMIES_CATALOG_DIR / "species"
    if not species_dir.is_dir():
        raise FileNotFoundError(f"Enemy species directory not found: {species_dir}")

    genre_order = [str(g) for g in (meta.get("genre_families") or [])]
    species_files = {p.stem: p for p in sorted(species_dir.glob("*.json"))}
    ordered_genres: List[str] = list(genre_order)
    for stem in sorted(species_files):
        if stem not in ordered_genres:
            ordered_genres.append(stem)

    species_by_genre: Dict[str, List[Dict[str, Any]]] = {}
    species_by_id: Dict[str, Dict[str, Any]] = {}
    for genre_key in ordered_genres:
        file_path = species_files.get(genre_key)
        if file_path is None:
            raise FileNotFoundError(f"Missing species catalog file for genre {genre_key!r}: {species_dir}")
        raw_species = _read_json_file(file_path)
        if not isinstance(raw_species, list):
            raise ValueError(f"Expected list of species in {file_path}")
        loaded_list: List[Dict[str, Any]] = []
        for entry in raw_species:
            if not isinstance(entry, dict):
                raise ValueError(f"Expected species dict in {file_path}")
            sp_id = str(entry.get("species_id") or "").strip()
            if not sp_id:
                raise ValueError(f"Species entry missing 'species_id' in {file_path}")
            if sp_id in species_by_id:
                raise ValueError(f"Duplicate species_id {sp_id!r} in {file_path}")
            entry["id"] = sp_id
            loaded_list.append(entry)
            species_by_id[sp_id] = entry
        species_by_genre[genre_key] = loaded_list

    return {
        "meta": meta,
        "lineages": lineages,
        "roles": roles,
        "affixes": affixes,
        "packs": packs,
        "name_grammars": name_grammars,
        "species_by_genre": species_by_genre,
        "species_by_id": species_by_id,
    }


@functools.lru_cache(maxsize=1)
def load_calendar_weather_catalog() -> Dict[str, Any]:
    """Load and cache the static calendar, seasons, and weather catalog."""
    return _read_json_file(CALENDAR_WEATHER_PATH)


@functools.lru_cache(maxsize=1)
def load_physical_continuity_lexicon() -> Dict[str, Any]:
    """Load and cache the Layer-1 5-locale physical continuity lexicon."""
    return _read_json_file(PHYSICAL_CONTINUITY_LEXICON_PATH)


@functools.lru_cache(maxsize=1)
def load_festivals_catalog() -> Dict[str, Any]:
    """Load and cache the static multi-layer festivals and seasonal events catalog."""
    return _read_json_file(FESTIVALS_PATH)


@functools.lru_cache(maxsize=1)
def load_seasonal_mechanics_catalog() -> Dict[str, Any]:
    """Load and cache the static seasonal combat, stealth, comfort, spawn, and shop catalog."""
    return _read_json_file(SEASONAL_MECHANICS_PATH)


@functools.lru_cache(maxsize=1)
def load_high_school_semester_arcs_catalog() -> Dict[str, Any]:
    """Load and cache the static 8-plot high school semester arcs catalog."""
    return _read_json_file(HIGH_SCHOOL_SEMESTER_ARCS_PATH)


@functools.lru_cache(maxsize=1)
def load_prologue_profiles_catalog() -> Dict[str, Any]:
    """Load and cache the static 5-locale Prologue profile catalog."""
    return _read_json_file(PROLOGUE_PROFILES_PATH)


@functools.lru_cache(maxsize=1)
def _read_quest_venue_capabilities_catalog_cached() -> Dict[str, Any]:
    """Internal cached reader for `content/json/narrative/quest_venue_capabilities.json`."""
    parsed = _read_json_file(QUEST_VENUE_CAPABILITIES_PATH)
    if not isinstance(parsed, dict):
        raise ValueError(f"Expected dict in {QUEST_VENUE_CAPABILITIES_PATH}")
    return parsed


def load_quest_venue_capabilities_catalog() -> Dict[str, Any]:
    """Load and return a deep copy of the venue-clue capability matrix and 5-locale templates."""
    return copy.deepcopy(_read_quest_venue_capabilities_catalog_cached())


@functools.lru_cache(maxsize=1)
def _read_venue_profiles_catalog_cached() -> Dict[str, Any]:
    """Internal cached reader for `content/json/world/venue_profiles.json`."""
    parsed = _read_json_file(VENUE_PROFILES_PATH)
    if not isinstance(parsed, dict):
        raise ValueError(f"Expected dict in {VENUE_PROFILES_PATH}")
    return parsed


def load_venue_profiles_catalog() -> Dict[str, Any]:
    """Load and return a deep copy of the venue profiles and roaming vendors catalog."""
    return copy.deepcopy(_read_venue_profiles_catalog_cached())


@functools.lru_cache(maxsize=1)
def _read_slot_secrets_catalog_cached() -> Dict[str, Any]:
    """Internal cached reader for `content/json/world/slot_secrets.json`."""
    parsed = _read_json_file(SLOT_SECRETS_PATH)
    if not isinstance(parsed, dict):
        raise ValueError(f"Expected dict in {SLOT_SECRETS_PATH}")
    return parsed


def load_slot_secrets_catalog() -> Dict[str, Any]:
    """Load and return a deep copy of the slot secrets overlay catalog."""
    return copy.deepcopy(_read_slot_secrets_catalog_cached())


@functools.lru_cache(maxsize=1)
def load_starting_hooks_catalog() -> Dict[str, List[Dict[str, Any]]]:
    """Load and cache the assembled starting hooks catalog from `content/json/campaigns/starting_hooks/`."""
    if not STARTING_HOOKS_DIR.is_dir():
        raise FileNotFoundError(f"Starting hooks directory not found: {STARTING_HOOKS_DIR}")

    meta_path = STARTING_HOOKS_DIR / "_meta.json"
    preferred_order: List[str] = []
    if meta_path.is_file():
        meta_raw = _read_json_file(meta_path)
        if isinstance(meta_raw, dict):
            preferred_order = [str(k) for k in (meta_raw.get("order") or [])]

    aliases_path = STARTING_HOOKS_DIR / "_aliases.json"
    aliases: Dict[str, str] = {}
    if aliases_path.is_file():
        aliases_raw = _read_json_file(aliases_path)
        if not isinstance(aliases_raw, dict):
            raise ValueError(f"Expected dict in {aliases_path}")
        aliases = {str(k): str(v) for k, v in aliases_raw.items()}

    raw_by_stem: Dict[str, Any] = {}
    for file_path in sorted(STARTING_HOOKS_DIR.glob("*.json")):
        if file_path.name.startswith("_"):
            continue
        raw_by_stem[file_path.stem] = _read_json_file(file_path)

    canonical: Dict[str, List[Dict[str, Any]]] = {}

    def _resolve_stem(stem: str, visiting: set[str]) -> List[Dict[str, Any]]:
        if stem in canonical:
            return canonical[stem]
        if stem in visiting:
            raise ValueError(f"Cyclic starting_hooks include detected at {stem!r}")
        if stem not in raw_by_stem:
            raise KeyError(f"Missing starting_hooks source {stem!r} in {STARTING_HOOKS_DIR}")

        visiting.add(stem)
        raw = raw_by_stem[stem]
        resolved: List[Dict[str, Any]] = []
        seen_ids: set[str] = set()

        def _append_hook(entry: Any) -> None:
            if not isinstance(entry, dict):
                raise ValueError(f"Expected hook dict in {stem!r}")
            hid = str(entry.get("id") or "").strip()
            if hid and hid in seen_ids:
                return
            if hid:
                seen_ids.add(hid)
            resolved.append(copy.deepcopy(entry))

        if isinstance(raw, list):
            for item in raw:
                _append_hook(item)
        elif isinstance(raw, dict):
            for inc_stem in raw.get("include") or []:
                for inc_item in _resolve_stem(str(inc_stem), visiting):
                    _append_hook(inc_item)
            for item in raw.get("hooks") or []:
                _append_hook(item)
        else:
            raise ValueError(f"Expected list or dict in {STARTING_HOOKS_DIR / f'{stem}.json'}")

        visiting.remove(stem)
        canonical[stem] = resolved
        return resolved

    for stem in sorted(raw_by_stem):
        _resolve_stem(stem, set())

    for alias_key, target_key in aliases.items():
        if target_key not in canonical:
            raise KeyError(
                f"Alias {alias_key!r} references missing target {target_key!r} in {STARTING_HOOKS_DIR}"
            )

    result: Dict[str, List[Dict[str, Any]]] = {}
    for key in preferred_order:
        if key in canonical:
            result[key] = canonical[key]
        elif key in aliases:
            result[key] = copy.deepcopy(canonical[aliases[key]])

    for key in sorted(canonical):
        if key not in result:
            result[key] = canonical[key]

    for alias_key, target_key in aliases.items():
        if alias_key not in result:
            result[alias_key] = copy.deepcopy(canonical[target_key])

    return result


_CATALOG_CLEAR_HOOKS: List[Callable[[], None]] = []


def register_catalog_cache_clear_hook(hook: Callable[[], None]) -> None:
    """Register a zero-arg cache reset callback invoked by `clear_catalog_caches()`."""
    if callable(hook) and hook not in _CATALOG_CLEAR_HOOKS:
        _CATALOG_CLEAR_HOOKS.append(hook)


def clear_catalog_caches() -> None:
    """Clear all `@functools.lru_cache` directory-merging loaders and registered secondary caches."""
    load_locations_seed_catalog.cache_clear()
    load_class_templates_catalog.cache_clear()
    load_folklore_codex_catalog.cache_clear()
    load_anomalous_sites_catalog.cache_clear()
    load_calendar_weather_catalog.cache_clear()
    load_physical_continuity_lexicon.cache_clear()
    load_festivals_catalog.cache_clear()
    load_seasonal_mechanics_catalog.cache_clear()
    load_high_school_semester_arcs_catalog.cache_clear()
    load_prologue_profiles_catalog.cache_clear()
    _read_quest_venue_capabilities_catalog_cached.cache_clear()
    _read_venue_profiles_catalog_cached.cache_clear()
    _read_slot_secrets_catalog_cached.cache_clear()
    load_starting_hooks_catalog.cache_clear()
    load_enemies_catalog.cache_clear()
    for hook in list(_CATALOG_CLEAR_HOOKS):
        try:
            hook()
        except Exception:
            pass


__all__ = [
    "ALL_CATALOG_PATHS",
    "ANOMALOUS_SITES_DIR",
    "ANOMALOUS_STARTER_CLASSES_PATH",
    "ANOMALY_PROCEDURAL_POOLS_PATH",
    "CALENDAR_WEATHER_PATH",
    "CAMPAIGNS_DIR",
    "CAMPAIGN_STORYLETS_PATH",
    "CHARACTERS_DIR",
    "CLASS_TEMPLATES_DIR",
    "CLASS_WEAPON_LOCALES_PATH",
    "CONTENT_DIR",
    "DATA_DIR",
    "DIRECTORY_CATALOG_KEYS",
    "DYNAMIC_REALM_TEMPLATES_PATH",
    "ENEMIES_CATALOG_DIR",
    "ENTITY_PATRONS_PATH",
    "FESTIVALS_PATH",
    "FOLKLORE_CODEX_DIR",
    "FOLKLORE_VILLAGES_PATH",
    "GENRES_PATH",
    "HIGH_SCHOOL_SEMESTER_ARCS_PATH",
    "PROLOGUE_PROFILES_PATH",
    "JSON_DIR",
    "LOCATIONS_DIR",
    "LOCATIONS_SEED_DIR",
    "LORE_DIR",
    "NAMEGEN_DATA_PATH",
    "PHYSICAL_CONTINUITY_LEXICON_PATH",
    "NARRATIVE_DIR",
    "QUEST_ENGINES_PATH",
    "QUEST_VENUE_CAPABILITIES_PATH",
    "REPO_ROOT",
    "SCENARIOS_PATH",
    "SEASONAL_MECHANICS_PATH",
    "SLOT_SECRETS_PATH",
    "STARTING_HOOKS_DIR",
    "STARTING_WEAPONS_PATH",
    "VENUE_PROFILES_PATH",
    "WORLD_DIR",
    "WORLD_EVENTS_PATH",
    "catalog_path",
    "clear_catalog_caches",
    "load_anomalous_sites_catalog",
    "load_calendar_weather_catalog",
    "load_physical_continuity_lexicon",
    "load_class_templates_catalog",
    "load_enemies_catalog",
    "load_festivals_catalog",
    "load_folklore_codex_catalog",
    "load_high_school_semester_arcs_catalog",
    "load_prologue_profiles_catalog",
    "load_locations_seed_catalog",
    "load_quest_venue_capabilities_catalog",
    "load_seasonal_mechanics_catalog",
    "load_slot_secrets_catalog",
    "load_starting_hooks_catalog",
    "load_venue_profiles_catalog",
    "register_catalog_cache_clear_hook",
]
