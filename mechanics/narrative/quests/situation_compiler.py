"""Pure Layer-2 Tiered Situation Compiler (Truth Graph v2) anchored to Venue Slots.

Compiles deterministic, zero-ghost `situation_graph` structures inside the hybrid
`climax_spec` compatibility envelope (`schema_version: 2`, mirrored operational keys).
Enforces venue-profile-aware clue typing, strict Spirit Realm fog-of-war isolation,
tiered quest weights, and opportunistic `slot_secrets.json` / `roaming_vendors` fuel.

Zero `fastapi`/`api` imports and zero synthetic unanchored NPC generation.
"""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Literal, Mapping, Sequence

import db
from content import load_quest_venue_capabilities_catalog
from db.social.roster_adapters import slugify_npc_id
from mechanics.narrative.quests.heat_engine import (
    build_initial_heat_state,
    is_heat_eligible,
)
from mechanics.narrative.quests.quest_engines import (
    CANONICAL_QUEST_ENGINES,
    normalize_quest_locale,
)
from mechanics.world.locations.hierarchy import format_short_venue_display
from mechanics.world.locations.residence_fog import SHARED_ABSTRACT_RESIDENCE_NODE
from mechanics.world.venues.slot_resolver import (
    find_slot_secret,
    resolve_node_slot_blueprint,
    resolve_zone_demographic_policy,
)
from mechanics.world.venues.venue_seeder import ensure_venue_staff_seeded
from mechanics.world.venues.venue_templates import (
    PRIVATE_RESIDENCE_KEYWORDS,
    parse_node_state,
)
from mechanics.world.venues.zone_pool_seeder import ensure_zone_citizen_pool_seeded

WeightTier = Literal["main_story", "bounty_gig", "loyalty_arc", "faction_arc", "micro"]

_SPIRIT_REALM_ID = "realm_veiled_spirit_world"
_SPIRIT_ZONE_IDS: frozenset[str] = frozenset({
    "zone_spirit_kitsune",
    "zone_spirit_bunian",
    "zone_spirit_ghoul",
    "zone_spirit_crossroads",
    "zone_spirit_wilds",
    "zone_spirit_peaks",
    "zone_spirit_mire",
    "zone_spirit_boneyard",
})

_INVESTIGATIVE_ENGINES: frozenset[str] = frozenset({
    "MYSTERY_CASE",
    "SOCIAL_BROKERAGE",
    "ACQUISITION_EXCHANGE",
})

_NPC_REQUIRED_FACT_TYPES: frozenset[str] = frozenset({"testimony", "secret"})
_PLACEHOLDER_RE: re.Pattern[str] = re.compile(r"\{[a-zA-Z0-9_]+\}")

_MICRO_PREFIXES: tuple[str, ...] = ("SQ-PRO-", "RMR-", "MNR-", "MAND-")
_LOYALTY_PREFIXES: tuple[str, ...] = ("CLR-",)
_FACTION_PREFIXES: tuple[str, ...] = ("FARC-",)
_BOUNTY_PREFIXES: tuple[str, ...] = ("BQ-", "FBNT-", "BNT-", "COMM-", "SPC-")
_STORY_PREFIXES: tuple[str, ...] = ("SQ-",)

_SPECIAL_ORIGINS: frozenset[str] = frozenset({
    "legacy_adapter",
    "campus_seed",
    "quest_seed",
})

_GENERIC_LOCALIZED_ARTIFACT: dict[str, dict[str, str]] = {
    "record": {
        "pl": "rejestr",
        "ms": "rekod",
        "de": "Unterlage",
        "zh": "记录",
    },
    "physical": {
        "pl": "ślad",
        "ms": "kesan",
        "de": "Spur",
        "zh": "痕迹",
    },
}

_LOCALIZED_FALLBACKS: dict[str, dict[str, str]] = {
    "en": {
        "npc": "a local contact",
        "clue": "clue",
        "target": "the suspect",
        "next_venue": "the next site",
        "broker": "street broker",
        "local_district": "the local district",
        "district": "the district",
        "missing_item": "the missing item",
        "client": "the client",
        "source": "the source",
        "meeting_site": "the meeting site",
    },
    "pl": {
        "npc": "lokalny kontakt",
        "clue": "trop",
        "target": "podejrzany",
        "next_venue": "kolejne miejsce",
        "broker": "uliczny pośrednik",
        "local_district": "okoliczna dzielnica",
        "district": "dzielnica",
        "missing_item": "zaginiony przedmiot",
        "client": "zleceniodawca",
        "source": "źródło",
        "meeting_site": "miejsce spotkania",
    },
    "ms": {
        "npc": "kenalan tempatan",
        "clue": "petunjuk",
        "target": "suspek",
        "next_venue": "lokasi seterusnya",
        "broker": "perantara jalanan",
        "local_district": "daerah setempat",
        "district": "daerah",
        "missing_item": "barangan yang hilang",
        "client": "pelanggan",
        "source": "punca",
        "meeting_site": "lokasi pertemuan",
    },
    "de": {
        "npc": "ein örtlicher Kontakt",
        "clue": "Hinweis",
        "target": "die Zielperson",
        "next_venue": "der nächste Ort",
        "broker": "Straßenhändler",
        "local_district": "das umliegende Viertel",
        "district": "das Viertel",
        "missing_item": "der fehlende Gegenstand",
        "client": "der Auftraggeber",
        "source": "die Quelle",
        "meeting_site": "der Treffpunkt",
    },
    "zh": {
        "npc": "当地线人",
        "clue": "线索",
        "target": "嫌犯",
        "next_venue": "下一处地点",
        "broker": "地下掮客",
        "local_district": "当地街区",
        "district": "街区",
        "missing_item": "失踪物件",
        "client": "委托人",
        "source": "源头",
        "meeting_site": "会面地点",
    },
}

_PREP_OBJECTIVE_TEMPLATES: dict[str, dict[str, str]] = {
    "en": {
        "unknown_location": "Trace the trail leading from {venue}",
        "unknown_identity": "Identify who is behind the incident around {venue}",
        "locked_access": "Find a way past the seal at {venue}",
        "missing_item": "Locate {item} connected to {venue}",
        "unknown_weakness": "Uncover what stops {target} around {venue}",
    },
    "pl": {
        "unknown_location": "Prześledź trop prowadzący z {venue}",
        "unknown_identity": "Ustal, kto stoi za zdarzeniem w pobliżu {venue}",
        "locked_access": "Znajdź sposób na ominięcie zabezpieczeń w {venue}",
        "missing_item": "Odszukaj {item} powiązany z {venue}",
        "unknown_weakness": "Odkryj, co powstrzyma {target} w pobliżu {venue}",
    },
    "ms": {
        "unknown_location": "Jejaki laluan yang bermula dari {venue}",
        "unknown_identity": "Kenal pasti dalang kejadian di sekitar {venue}",
        "locked_access": "Cari jalan melepasi halangan di {venue}",
        "missing_item": "Kesan {item} yang berkait dengan {venue}",
        "unknown_weakness": "Ketahui cara mengekang {target} di sekitar {venue}",
    },
    "de": {
        "unknown_location": "Verfolge die Spur ausgehend von {venue}",
        "unknown_identity": "Finde heraus, wer hinter dem Vorfall bei {venue} steckt",
        "locked_access": "Finde einen Weg an der Sperre in {venue} vorbei",
        "missing_item": "Spüre {item} im Zusammenhang mit {venue} auf",
        "unknown_weakness": "Finde heraus, was {target} bei {venue} aufhält",
    },
    "zh": {
        "unknown_location": "追踪从{venue}延伸出的线索",
        "unknown_identity": "查明{venue}一带事件的幕后黑手",
        "locked_access": "寻找突破{venue}封锁的方法",
        "missing_item": "寻获与{venue}相关的{item}",
        "unknown_weakness": "查明在{venue}一带制衡{target}的弱点",
    },
}

_ENGINE_UNKNOWNS: dict[str, tuple[str, str]] = {
    "MYSTERY_CASE": ("unknown_location", "unknown_identity"),
    "HEIST_BREACH": ("locked_access", "unknown_location"),
    "HUNT_CONTAINMENT": ("unknown_location", "unknown_weakness"),
    "ACQUISITION_EXCHANGE": ("missing_item", "unknown_location"),
    "SOCIAL_BROKERAGE": ("unknown_identity", "unknown_weakness"),
    "CRISIS_DEFENSE": ("unknown_weakness", "locked_access"),
    "RIVALRY_SHOWDOWN": ("unknown_weakness", "unknown_location"),
    "INTIMATE_LIAISON": ("unknown_weakness", "locked_access"),
}

_ENGINE_OBJECTIVE_KINDS: dict[str, tuple[str, str]] = {
    "MYSTERY_CASE": ("investigate", "confront"),
    "HEIST_BREACH": ("infiltrate", "acquire"),
    "HUNT_CONTAINMENT": ("investigate", "neutralize"),
    "ACQUISITION_EXCHANGE": ("acquire", "broker"),
    "SOCIAL_BROKERAGE": ("broker", "confront"),
    "CRISIS_DEFENSE": ("defend", "confront"),
    "RIVALRY_SHOWDOWN": ("investigate", "confront"),
    "INTIMATE_LIAISON": ("rendezvous", "rendezvous"),
}

_ENGINE_ALTERNATE_POOLS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "MYSTERY_CASE": (
        ("stealth_after_hours", "bribe", "faction_authority", "social_favor", "phone_dm"),
        ("conduit_bypass", "rival_deal"),
    ),
    "HEIST_BREACH": (
        ("stealth_after_hours", "bribe", "faction_authority"),
        ("conduit_bypass", "item_or_spell"),
    ),
    "HUNT_CONTAINMENT": (
        ("item_or_spell", "social_favor", "stealth_after_hours"),
        ("codex_rite", "conduit_bypass"),
    ),
    "ACQUISITION_EXCHANGE": (
        ("bribe", "stealth_after_hours", "social_favor"),
        ("faction_authority", "rival_deal", "conduit_bypass"),
    ),
    "SOCIAL_BROKERAGE": (
        ("bribe", "social_favor", "phone_dm"),
        ("rival_deal", "faction_authority", "conduit_bypass"),
    ),
    "CRISIS_DEFENSE": (
        ("social_favor", "faction_authority", "bribe"),
        ("conduit_bypass", "item_or_spell"),
    ),
    "RIVALRY_SHOWDOWN": (
        ("social_favor", "phone_dm", "bribe"),
        ("rival_deal", "conduit_bypass"),
    ),
    "INTIMATE_LIAISON": (
        ("social_favor", "phone_dm"),
        ("commitment_lure", "conduit_bypass"),
    ),
}

_METHOD_FALLBACK_ORDER: tuple[str, ...] = (
    "bribe",
    "stealth_after_hours",
    "social_favor",
    "conduit_bypass",
)

_UNKNOWN_FACT_PREFERENCE: dict[str, tuple[str, ...]] = {
    "unknown_location": ("testimony", "record", "physical", "secret", "rumor", "access"),
    "unknown_identity": ("testimony", "record", "physical", "secret", "rumor"),
    "locked_access": ("access", "record", "testimony", "bypass", "physical", "secret"),
    "missing_item": ("physical", "testimony", "bypass"),
    "unknown_weakness": ("record", "testimony", "physical", "secret", "rumor"),
}

_MISSING_ITEM_HINT_RE: re.Pattern[str] = re.compile(
    r"\b(?:missing|stolen|lost|recover|retrieve|relic|seal|artifact|item)\b",
    re.IGNORECASE,
)


def resolve_quest_weight_tier(family_tier: str, quest_id: str) -> WeightTier:
    """Classify a quest into its canonical Truth Graph v2 weight tier."""
    qid_up = str(quest_id or "").strip().upper()
    if qid_up.startswith(_MICRO_PREFIXES):
        return "micro"
    if qid_up.startswith(_LOYALTY_PREFIXES):
        return "loyalty_arc"
    if qid_up.startswith(_FACTION_PREFIXES):
        return "faction_arc"
    if qid_up.startswith(_BOUNTY_PREFIXES):
        return "bounty_gig"

    fam = str(family_tier or "").strip().lower()
    if fam in ("micro", "rumor", "minor", "dispatch"):
        return "micro"
    if fam in ("loyalty", "loyalty_arc"):
        return "loyalty_arc"
    if fam in ("faction", "faction_arc"):
        return "faction_arc"
    if fam in ("story", "main_story") or qid_up.startswith(_STORY_PREFIXES):
        return "main_story"
    return "bounty_gig"


def _det_idx(seed: str, length: int) -> int:
    if length <= 0:
        return 0
    return int(hashlib.sha256(seed.encode("utf-8")).hexdigest()[:8], 16) % length


def _normalize_engine(engine: str) -> str:
    eng_up = str(engine or "").strip().upper()
    return eng_up if eng_up in CANONICAL_QUEST_ENGINES else "MYSTERY_CASE"


def _render_template(template: str, slots: Mapping[str, str]) -> str:
    out = str(template or "")
    for key, val in slots.items():
        out = out.replace(f"{{{key}}}", str(val or ""))
    out = _PLACEHOLDER_RE.sub("", out)
    return " ".join(out.split()).strip()


def _find_zone_and_realm(
    node: Mapping[str, Any] | None,
    nodes_by_id: Mapping[str, Mapping[str, Any]],
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    if not isinstance(node, Mapping):
        return None, None
    zone_node: dict[str, Any] | None = None
    realm_node: dict[str, Any] | None = None
    cur_type = str(node.get("node_type") or "").strip().upper()
    if cur_type == "ZONE":
        zone_node = dict(node)
    elif cur_type == "REALM":
        realm_node = dict(node)

    seen: set[str] = set()
    pid = str(node.get("parent_id") or "").strip()
    while pid and pid not in seen:
        seen.add(pid)
        parent = nodes_by_id.get(pid)
        if not isinstance(parent, Mapping):
            break
        ptype = str(parent.get("node_type") or "").strip().upper()
        if zone_node is None and ptype == "ZONE":
            zone_node = dict(parent)
        if realm_node is None and ptype == "REALM":
            realm_node = dict(parent)
        pid = str(parent.get("parent_id") or "").strip()
    return zone_node, realm_node


def _is_node_undiscovered_hidden(
    node: Mapping[str, Any] | None,
    nodes_by_id: Mapping[str, Mapping[str, Any]],
    scen_key: str,
) -> bool:
    if not isinstance(node, Mapping):
        return False

    # Walk ALL ancestors (including intermediate BUILDING/FACILITY nodes), guarded against cycles.
    cur: Mapping[str, Any] | None = node
    visited: set[str] = set()
    while isinstance(cur, Mapping):
        cid = str(cur.get("node_id") or "").strip()
        if cid:
            if cid in visited:
                break
            visited.add(cid)
        c_state = parse_node_state(cur)
        c_demo = c_state.get("demographic_policy") if isinstance(c_state.get("demographic_policy"), Mapping) else {}
        c_discovered = c_state.get("discovered") is True
        if c_state.get("is_hidden") is True and not c_discovered:
            return True
        if (
            (c_state.get("npc_spillover") is False or c_demo.get("npc_spillover") is False)
            and not c_discovered
        ):
            return True
        pid = str(cur.get("parent_id") or "").strip()
        cur = nodes_by_id.get(pid) if pid else None

    zone_node, realm_node = _find_zone_and_realm(node, nodes_by_id)
    n_state = parse_node_state(node)
    z_state = parse_node_state(zone_node)
    r_state = parse_node_state(realm_node)
    demo = resolve_zone_demographic_policy(zone_node, realm_node=realm_node, scen_key=scen_key)
    rid = str((realm_node or {}).get("node_id") or "").strip().lower()
    zid = str((zone_node or {}).get("node_id") or "").strip().lower()
    is_spirit = bool(
        rid == _SPIRIT_REALM_ID
        or zid in _SPIRIT_ZONE_IDS
        or z_state.get("veil_village_key")
    )
    if is_spirit and z_state.get("discovered") is not True:
        return True
    if demo.get("is_hidden_enclave") and z_state.get("discovered") is not True:
        return True
    if demo.get("npc_spillover") is False and z_state.get("discovered") is not True and (
        n_state.get("is_hidden") is True
        or z_state.get("is_hidden") is True
        or r_state.get("is_hidden") is True
        or is_spirit
    ):
        return True
    if (
        realm_node is not None
        and r_state.get("is_hidden") is True
        and r_state.get("discovered") is not True
        and z_state.get("discovered") is not True
    ):
        return True
    return False


def _is_private_residence(node: Mapping[str, Any]) -> bool:
    nid = str(node.get("node_id") or "").strip()
    if nid == SHARED_ABSTRACT_RESIDENCE_NODE:
        return True
    state = parse_node_state(node)
    if state.get("is_player_residence"):
        return True
    cat = str(node.get("category") or "").strip().lower()
    name_low = str(node.get("name") or "").strip().lower()
    return bool(cat == "residential" or any(kw in name_low for kw in PRIVATE_RESIDENCE_KEYWORDS))


def _resolve_effective_profile_key(
    node: Mapping[str, Any] | None,
    *,
    scen_key: str,
    nodes_by_id: Mapping[str, Mapping[str, Any]],
    cap_catalog: Mapping[str, Any],
) -> str:
    fallback = str(cap_catalog.get("fallback_profile") or "none").strip().lower() or "none"
    profile_caps = cap_catalog.get("profile_capabilities") if isinstance(cap_catalog.get("profile_capabilities"), Mapping) else {}
    if not isinstance(node, Mapping):
        return fallback
    zone_node, realm_node = _find_zone_and_realm(node, nodes_by_id)
    parent_node = nodes_by_id.get(str(node.get("parent_id") or "").strip())
    facility_node: Mapping[str, Any] | None = None
    cur_walk = parent_node
    seen_walk: set[str] = set()
    while isinstance(cur_walk, Mapping):
        cid_walk = str(cur_walk.get("node_id") or "").strip()
        if cid_walk in seen_walk:
            break
        seen_walk.add(cid_walk)
        if str(cur_walk.get("node_type") or "").strip().upper() == "FACILITY":
            facility_node = cur_walk
            break
        cur_walk = nodes_by_id.get(str(cur_walk.get("parent_id") or "").strip())
    bp = resolve_node_slot_blueprint(
        node,
        scen_key=scen_key,
        zone_node=zone_node,
        realm_node=realm_node,
        facility_node=facility_node,
        parent_node=parent_node,
    )
    raw_key = str(bp.get("profile_key") or "").strip().lower()
    if raw_key and raw_key in profile_caps:
        return raw_key
    return fallback


def _get_node_display(
    node: Mapping[str, Any] | None,
    fallback_loc: str = "",
    *,
    lang: str = "en",
) -> str:
    if isinstance(node, Mapping):
        raw_name = str(node.get("name") or "").strip()
        if raw_name:
            return raw_name
    cleaned = format_short_venue_display(fallback_loc) if fallback_loc else ""
    fb = _LOCALIZED_FALLBACKS.get(lang) or _LOCALIZED_FALLBACKS["en"]
    return cleaned or fb["local_district"]


def _select_artifact_label(
    fact_type: str,
    cap: Mapping[str, Any],
    *,
    lang: str,
    seed: str,
    exclude_artifacts: set[str] | None = None,
) -> str:
    if fact_type not in ("record", "physical"):
        return ""
    if lang != "en":
        return _GENERIC_LOCALIZED_ARTIFACT.get(fact_type, {}).get(lang, "") or _GENERIC_LOCALIZED_ARTIFACT[fact_type]["de"]
    bucket_key = "record_artifacts" if fact_type == "record" else "physical_artifacts"
    items = [str(x).strip() for x in (cap.get(bucket_key) or ()) if str(x or "").strip()]
    if not items:
        return "log" if fact_type == "record" else "trace"
    start = _det_idx(seed, len(items))
    excluded_low = {str(x).strip().lower() for x in (exclude_artifacts or set()) if str(x or "").strip()}
    for offset in range(len(items)):
        cand = items[(start + offset) % len(items)]
        if cand.lower() not in excluded_low:
            return cand
    return items[start]


def _choose_fact_type(
    unknown_kind: str,
    profile_key: str,
    cap_catalog: Mapping[str, Any],
    *,
    has_npc: bool,
    prefer_types: Sequence[str] = (),
) -> str | None:
    profile_caps = cap_catalog.get("profile_capabilities") if isinstance(cap_catalog.get("profile_capabilities"), Mapping) else {}
    unknown_caps = cap_catalog.get("unknown_allowed_fact_types") if isinstance(cap_catalog.get("unknown_allowed_fact_types"), Mapping) else {}
    fallback = str(cap_catalog.get("fallback_profile") or "none")
    cap = profile_caps.get(profile_key) if isinstance(profile_caps.get(profile_key), Mapping) else (profile_caps.get(fallback) or {})
    allowed_profile = {str(x).strip().lower() for x in (cap.get("allowed_fact_types") or ()) if str(x or "").strip()}
    allowed_unknown = {str(x).strip().lower() for x in (unknown_caps.get(unknown_kind) or ()) if str(x or "").strip()}

    ordered: list[str] = []
    for ft in tuple(prefer_types) + _UNKNOWN_FACT_PREFERENCE.get(unknown_kind, ("testimony", "physical", "access", "bypass")):
        low = str(ft or "").strip().lower()
        if low and low not in ordered:
            ordered.append(low)

    for ft in ordered:
        if ft not in allowed_profile:
            continue
        if allowed_unknown and ft not in allowed_unknown:
            continue
        # Hard guard: missing_item NEVER binds a "record" anchor.
        if unknown_kind == "missing_item" and ft == "record":
            continue
        if ft == "record" and not list(cap.get("record_artifacts") or ()):
            continue
        if ft in _NPC_REQUIRED_FACT_TYPES and not has_npc:
            continue
        return ft
    return None


def _collect_candidate_nodes(
    all_nodes: Sequence[Mapping[str, Any]],
    nodes_by_id: Mapping[str, Mapping[str, Any]],
    *,
    scen_key: str,
    climax_node_id: str,
    client_node_id: str,
    allow_climax_node: bool,
) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    for node in all_nodes:
        if not isinstance(node, Mapping):
            continue
        nid = str(node.get("node_id") or "").strip()
        ntype = str(node.get("node_type") or "").strip().upper()
        if not nid or ntype not in ("FACILITY", "ROOM", "BUILDING", "POI"):
            continue
        if _is_private_residence(node):
            continue
        if _is_node_undiscovered_hidden(node, nodes_by_id, scen_key):
            continue
        if not allow_climax_node and climax_node_id and nid == climax_node_id:
            continue
        candidates.append(dict(node))

    def _sort_key(n: Mapping[str, Any]) -> tuple[int, int, str]:
        nid = str(n.get("node_id") or "")
        is_client = 0 if (client_node_id and nid == client_node_id) else 1
        is_fac = 0 if str(n.get("node_type") or "").strip().upper() == "FACILITY" else 1
        return (is_client, is_fac, nid)

    candidates.sort(key=_sort_key)
    return candidates


def _load_faction_officers(
    session_id: int,
    roster_by_id: Mapping[str, Mapping[str, Any]],
    nodes_by_id: Mapping[str, Mapping[str, Any]],
    scen_key: str,
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    officers: list[dict[str, Any]] = []
    by_npc_id: dict[str, dict[str, Any]] = {}
    if session_id <= 0:
        return officers, by_npc_id

    for fac in db.get_factions(session_id) or []:
        if not isinstance(fac, Mapping):
            continue
        fid = str(fac.get("faction_id") or "").strip()
        hq_nid = str(fac.get("hq_node_id") or "").strip()
        if hq_nid and _is_node_undiscovered_hidden(nodes_by_id.get(hq_nid), nodes_by_id, scen_key):
            hq_nid = ""
        raw_roster = fac.get("leadership_roster_json")
        if isinstance(raw_roster, str) and raw_roster.strip():
            try:
                parsed = json.loads(raw_roster)
            except (ValueError, TypeError):
                parsed = []
        elif isinstance(raw_roster, list):
            parsed = raw_roster
        else:
            parsed = []
        for entry in parsed:
            if not isinstance(entry, Mapping):
                continue
            nid = str(entry.get("npc_id") or "").strip()
            if not nid or nid not in roster_by_id:
                continue
            meta = {
                "faction_id": fid,
                "faction_rank": entry.get("rank"),
                "role_key": str(entry.get("role_key") or "").strip(),
                "hq_node_id": hq_nid,
            }
            by_npc_id[nid] = meta
            officers.append({**dict(roster_by_id[nid]), "_faction_meta": meta})
    return officers, by_npc_id


def _is_eligible_roster_npc(
    row: Mapping[str, Any],
    *,
    excluded_ids: set[str],
    nodes_by_id: Mapping[str, Mapping[str, Any]],
    scen_key: str,
) -> bool:
    npc_id = str(row.get("npc_id") or "").strip()
    if not npc_id or npc_id.lower() in excluded_ids:
        return False
    status = str(row.get("staff_status") or "active").strip().lower()
    if status in ("dead", "deceased", "arrested", "removed", "wiped"):
        return False
    bi = row.get("basic_info") if isinstance(row.get("basic_info"), Mapping) else {}
    wp_nid = str(row.get("workplace_node_id") or bi.get("workplace_node_id") or "").strip()
    if wp_nid and wp_nid in nodes_by_id and _is_node_undiscovered_hidden(nodes_by_id[wp_nid], nodes_by_id, scen_key):
        return False
    z_nid = str(bi.get("zone_id") or bi.get("home_zone_id") or "").strip()
    if z_nid and z_nid in nodes_by_id and _is_node_undiscovered_hidden(nodes_by_id[z_nid], nodes_by_id, scen_key):
        return False
    return True


def _seed_non_hidden_cast_and_collect_pool(
    session_id: int,
    *,
    scen_key: str,
    turn_number: int,
    session: Mapping[str, Any] | None,
    all_nodes: list[dict[str, Any]],
    nodes_by_id: Mapping[str, Mapping[str, Any]],
    candidate_nodes: Sequence[Mapping[str, Any]],
    excluded_ids: set[str],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Lazily seed non-hidden Venue Slots & Zone Pool, then return prioritized real `world_roster` candidates."""
    if session_id <= 0:
        return [], []

    # Step A: Lazily seed up to 3 non-hidden staffable candidate nodes.
    seeded_count = 0
    for node in candidate_nodes:
        if seeded_count >= 3:
            break
        nid = str(node.get("node_id") or "").strip()
        if not nid or _is_node_undiscovered_hidden(node, nodes_by_id, scen_key):
            continue
        state = parse_node_state(node)
        if str(state.get("venue_profile") or "").strip().lower() == "none":
            continue
        ensure_venue_staff_seeded(
            session_id,
            nid,
            scen_key=scen_key,
            turn_number=turn_number,
            session=session,
        )
        seeded_count += 1

    # Step B: Lazily seed non-hidden zone_pool on up to 2 owning zones (allow_hidden=False).
    visited_zones: set[str] = set()
    for node in candidate_nodes:
        if len(visited_zones) >= 2:
            break
        zone_node, _ = _find_zone_and_realm(node, nodes_by_id)
        if not isinstance(zone_node, Mapping):
            continue
        zid = str(zone_node.get("node_id") or "").strip()
        if not zid or zid in visited_zones:
            continue
        if _is_node_undiscovered_hidden(zone_node, nodes_by_id, scen_key):
            continue
        visited_zones.add(zid)
        ensure_zone_citizen_pool_seeded(
            session_id,
            zid,
            scen_key=scen_key,
            turn_number=turn_number,
            allow_hidden=False,
            world_nodes=all_nodes,
        )

    roster_rows = db.get_world_roster(session_id, include_legacy_rosters=True) or []
    roster_by_id: dict[str, dict[str, Any]] = {}
    for row in roster_rows:
        if isinstance(row, Mapping):
            rid = str(row.get("npc_id") or "").strip()
            if rid:
                roster_by_id[rid] = dict(row)

    contact_ids: set[str] = set()
    for c in db.get_contacts(session_id) or []:
        if isinstance(c, Mapping):
            cid = str(c.get("npc_id") or "").strip()
            if cid:
                contact_ids.add(cid)

    faction_officers, fac_meta_by_id = _load_faction_officers(session_id, roster_by_id, nodes_by_id, scen_key)
    contraband_vendors: list[dict[str, Any]] = []
    prioritized: list[tuple[int, int, str, dict[str, Any]]] = []
    seen_ids: set[str] = set()

    def _push(rank: int, row: Mapping[str, Any], fac_meta: dict[str, Any] | None = None) -> None:
        rid = str(row.get("npc_id") or "").strip()
        if not rid or rid in seen_ids:
            return
        if not _is_eligible_roster_npc(row, excluded_ids=excluded_ids, nodes_by_id=nodes_by_id, scen_key=scen_key):
            return
        seen_ids.add(rid)
        enriched = dict(row)
        if fac_meta:
            enriched["_faction_meta"] = fac_meta
        prioritized.append((rank, len(prioritized), rid, enriched))

    # Tier 1: Special Cast & Saved Contacts
    for row in roster_rows:
        if not isinstance(row, Mapping):
            continue
        rid = str(row.get("npc_id") or "").strip()
        bi = row.get("basic_info") if isinstance(row.get("basic_info"), Mapping) else {}
        origin = str(row.get("origin") or "").strip().lower()
        if (
            rid in contact_ids
            or origin in _SPECIAL_ORIGINS
            or bi.get("is_special_agent")
            or bi.get("is_folklore_villager")
        ):
            _push(1, row, fac_meta_by_id.get(rid))

    # Tier 2: Faction-Bound HQ Officers
    for off in faction_officers:
        _push(2, off, off.get("_faction_meta"))

    # Tier 3: Fixed Venue Staff Slots
    for row in roster_rows:
        if not isinstance(row, Mapping):
            continue
        origin = str(row.get("origin") or "").strip().lower()
        bi = row.get("basic_info") if isinstance(row.get("basic_info"), Mapping) else {}
        if origin in ("venue_seed", "replacement_hire", "civic_staff", "district_merchant") or bi.get("venue_slot_key"):
            _push(3, row, fac_meta_by_id.get(str(row.get("npc_id") or "").strip()))

    # Tier 4: Zone Citizen Pool Regulars & Roaming Merchants
    for row in roster_rows:
        if not isinstance(row, Mapping):
            continue
        origin = str(row.get("origin") or "").strip().lower()
        bi = row.get("basic_info") if isinstance(row.get("basic_info"), Mapping) else {}
        if origin == "roaming_merchant" and bool(bi.get("is_contraband_peddler")):
            if _is_eligible_roster_npc(row, excluded_ids=excluded_ids, nodes_by_id=nodes_by_id, scen_key=scen_key):
                contraband_vendors.append(dict(row))
        if origin in ("zone_pool", "roaming_merchant"):
            _push(4, row)

    prioritized.sort(key=lambda item: (item[0], item[1]))
    return [item[3] for item in prioritized], contraband_vendors


def _select_unknown_kinds(
    weight_tier: WeightTier,
    engine: str,
    objective: str,
    required_item: str,
) -> list[str]:
    primary, secondary = _ENGINE_UNKNOWNS.get(engine, ("unknown_location", "unknown_identity"))
    if required_item or (engine == "MYSTERY_CASE" and _MISSING_ITEM_HINT_RE.search(objective)):
        if primary != "missing_item":
            secondary = primary
            primary = "missing_item"
    if weight_tier == "main_story":
        return [primary, secondary] if secondary != primary else [primary]
    if weight_tier in ("bounty_gig", "loyalty_arc", "faction_arc"):
        return [primary]
    return []


def _pick_node_for_anchor(
    unknown_kind: str,
    candidate_nodes: Sequence[Mapping[str, Any]],
    npc_row: Mapping[str, Any] | None,
    *,
    nodes_by_id: Mapping[str, Mapping[str, Any]],
    scen_key: str,
    cap_catalog: Mapping[str, Any],
    used_node_ids: set[str],
    climax_node_id: str,
    allow_climax_node: bool,
    used_node_fact_types: set[tuple[str, str]] | None = None,
) -> tuple[dict[str, Any] | None, str, str | None]:
    has_npc = bool(isinstance(npc_row, Mapping) and str(npc_row.get("npc_id") or "").strip())
    fallback_prof = str(cap_catalog.get("fallback_profile") or "none").strip().lower() or "none"
    used_pairs = used_node_fact_types or set()

    npc_nodes: list[dict[str, Any]] = []
    if isinstance(npc_row, Mapping):
        bi = npc_row.get("basic_info") if isinstance(npc_row.get("basic_info"), Mapping) else {}
        fac_meta = npc_row.get("_faction_meta") if isinstance(npc_row.get("_faction_meta"), Mapping) else {}
        for key_nid in (
            npc_row.get("workplace_node_id"),
            fac_meta.get("hq_node_id"),
            npc_row.get("hangout_node_id"),
            bi.get("hangout_node_id"),
        ):
            nid = str(key_nid or "").strip()
            if not nid or nid not in nodes_by_id:
                continue
            node = nodes_by_id[nid]
            if _is_private_residence(node) or _is_node_undiscovered_hidden(node, nodes_by_id, scen_key):
                continue
            if not allow_climax_node and climax_node_id and nid == climax_node_id:
                continue
            npc_nodes.append(dict(node))

    def _dedupe_nodes(items: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        seen: set[str] = set()
        for n in items:
            nid = str(n.get("node_id") or "").strip()
            if not nid or nid in seen:
                continue
            seen.add(nid)
            out.append(dict(n))
        return out

    npc_unused = [n for n in _dedupe_nodes(npc_nodes) if str(n.get("node_id") or "") not in used_node_ids]
    npc_reused = [n for n in _dedupe_nodes(npc_nodes) if str(n.get("node_id") or "") in used_node_ids]
    unused_cands = [dict(n) for n in candidate_nodes if str(n.get("node_id") or "") not in used_node_ids]
    reused_cands = [dict(n) for n in candidate_nodes if str(n.get("node_id") or "") in used_node_ids]

    def _prof(node: Mapping[str, Any]) -> str:
        return _resolve_effective_profile_key(node, scen_key=scen_key, nodes_by_id=nodes_by_id, cap_catalog=cap_catalog)

    def _split_profiled(items: Sequence[Mapping[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        profiled: list[dict[str, Any]] = []
        fallback_only: list[dict[str, Any]] = []
        for n in items:
            if _prof(n) != fallback_prof:
                profiled.append(dict(n))
            else:
                fallback_only.append(dict(n))
        return profiled, fallback_only

    npc_unused_prof, npc_unused_fb = _split_profiled(npc_unused)
    cand_unused_prof, cand_unused_fb = _split_profiled(unused_cands)

    ordered_nodes = _dedupe_nodes(
        npc_unused_prof
        + cand_unused_prof
        + npc_unused_fb
        + cand_unused_fb
        + npc_reused
        + reused_cands
    )

    def _pick_fact_for_node(node: Mapping[str, Any], *, require_npc: bool, avoid_used_pair: bool) -> tuple[str, str | None]:
        nid = str(node.get("node_id") or "").strip()
        prof = _prof(node)
        profile_caps = cap_catalog.get("profile_capabilities") if isinstance(cap_catalog.get("profile_capabilities"), Mapping) else {}
        cap = profile_caps.get(prof) if isinstance(profile_caps.get(prof), Mapping) else (profile_caps.get(fallback_prof) or {})
        allowed_ft = [str(x).strip().lower() for x in (cap.get("allowed_fact_types") or ()) if str(x or "").strip()]
        if avoid_used_pair and used_pairs:
            prefer = [ft for ft in _UNKNOWN_FACT_PREFERENCE.get(unknown_kind, ("testimony", "physical", "access", "bypass")) if ft in allowed_ft and (nid, ft) not in used_pairs]
            if not prefer:
                return prof, None
            ft = _choose_fact_type(unknown_kind, prof, cap_catalog, has_npc=require_npc, prefer_types=prefer)
            if ft is not None and (nid, ft) not in used_pairs:
                return prof, ft
            return prof, None
        ft = _choose_fact_type(unknown_kind, prof, cap_catalog, has_npc=require_npc)
        return prof, ft

    npc_node_ids = {
        str(n.get("node_id") or "").strip()
        for n in (npc_unused + npc_reused)
        if isinstance(n, Mapping) and n.get("node_id")
    }

    # Pass 1: prefer unused (node_id, fact_type) pairs with NPC-bound capability
    if used_pairs:
        for node in ordered_nodes:
            _n_req_npc = bool(has_npc and str(node.get("node_id") or "").strip() in npc_node_ids)
            prof, ft = _pick_fact_for_node(node, require_npc=_n_req_npc, avoid_used_pair=True)
            if ft is not None:
                return node, prof, ft
        if has_npc:
            for node in ordered_nodes:
                prof, ft = _pick_fact_for_node(node, require_npc=False, avoid_used_pair=True)
                if ft is not None:
                    return node, prof, ft

    # Pass 2: standard match across ordered nodes (unused profiled -> unused fallback -> reused)
    for node in ordered_nodes:
        _n_req_npc = bool(has_npc and str(node.get("node_id") or "").strip() in npc_node_ids)
        prof, ft = _pick_fact_for_node(node, require_npc=_n_req_npc, avoid_used_pair=False)
        if ft is not None:
            return node, prof, ft

    # No node compatible with NPC-bound fact type; try without NPC requirement.
    if has_npc:
        for node in ordered_nodes:
            prof, ft = _pick_fact_for_node(node, require_npc=False, avoid_used_pair=False)
            if ft is not None:
                return node, prof, ft
    return None, fallback_prof, None


def _build_anchor_dict(
    *,
    anchor_id: str,
    objective_id: str,
    unknown_kind: str,
    unknown_id: str,
    node: Mapping[str, Any] | None,
    profile_key: str,
    fact_type: str,
    npc_row: Mapping[str, Any] | None,
    climax_short: str,
    target_name: str,
    cap_catalog: Mapping[str, Any],
    lang: str,
    nodes_by_id: Mapping[str, Mapping[str, Any]],
    is_location_known: bool = False,
    exclude_artifacts: set[str] | None = None,
) -> dict[str, Any]:
    nid = str((node or {}).get("node_id") or "").strip()
    zone_node, _ = _find_zone_and_realm(node, nodes_by_id)
    zid = str((zone_node or {}).get("node_id") or "").strip()
    venue_label = _get_node_display(node, climax_short, lang=lang)

    use_npc = bool(
        isinstance(npc_row, Mapping)
        and str(npc_row.get("npc_id") or "").strip()
        and fact_type in ("testimony", "secret")
    )
    npc_id = str(npc_row.get("npc_id") or "").strip() if use_npc else ""
    npc_name = str(npc_row.get("name") or "").strip() if use_npc else ""
    bi = (npc_row.get("basic_info") if isinstance(npc_row, Mapping) and isinstance(npc_row.get("basic_info"), Mapping) else {})
    fac_meta = (npc_row.get("_faction_meta") if isinstance(npc_row, Mapping) and isinstance(npc_row.get("_faction_meta"), Mapping) else {})
    venue_slot_key = str(bi.get("venue_slot_key") or "").strip() if use_npc else ""
    if use_npc and venue_slot_key and nid and not venue_slot_key.startswith(f"{nid}:"):
        venue_slot_key = ""

    profile_caps = cap_catalog.get("profile_capabilities") if isinstance(cap_catalog.get("profile_capabilities"), Mapping) else {}
    cap = profile_caps.get(profile_key) if isinstance(profile_caps.get(profile_key), Mapping) else {}
    artifact = _select_artifact_label(
        fact_type,
        cap,
        lang=lang,
        seed=f"{anchor_id}:{nid}:{fact_type}",
        exclude_artifacts=exclude_artifacts,
    )
    if artifact and exclude_artifacts is not None:
        exclude_artifacts.add(artifact.lower())

    templates = cap_catalog.get("templates") if isinstance(cap_catalog.get("templates"), Mapping) else {}
    lead_labels = templates.get("lead_labels") if isinstance(templates.get("lead_labels"), Mapping) else {}
    lead_reveals = templates.get("lead_reveals") if isinstance(templates.get("lead_reveals"), Mapping) else {}
    lbl_map = lead_labels.get(lang) or lead_labels.get("en") or {}
    rev_map = lead_reveals.get(lang) or lead_reveals.get("en") or {}
    fb = _LOCALIZED_FALLBACKS.get(lang) or _LOCALIZED_FALLBACKS["en"]
    slots = {
        "npc": npc_name or fb["npc"],
        "venue": venue_label,
        "artifact": artifact or fb["clue"],
        "target": target_name or fb["target"],
        "next_venue": climax_short if (is_location_known or unknown_kind == "unknown_location") else fb["next_venue"],
    }
    label = _render_template(str(lbl_map.get(fact_type) or f"Check {venue_label}"), slots)
    reveal_fact = _render_template(str(rev_map.get(fact_type) or f"Points toward {slots['next_venue']}"), slots)

    return {
        "anchor_id": anchor_id,
        "objective_id": objective_id,
        "fact_type": fact_type,
        "status": "open",
        "label": label,
        "node_id": nid,
        "zone_id": zid,
        "venue_profile": profile_key,
        "venue_slot_key": venue_slot_key,
        "npc_id": npc_id,
        "npc_name": npc_name,
        "faction_id": str(fac_meta.get("faction_id") or bi.get("faction_id") or "") if use_npc else "",
        "faction_rank": fac_meta.get("faction_rank") if use_npc else None,
        "role_key": str(fac_meta.get("role_key") or "") if use_npc else "",
        "item_key": "",
        "clue_id": None,
        "reveals_unknown_id": unknown_id,
        "discovers_alternate_ids": [],
        "reveal_fact": reveal_fact,
    }


def _find_slot_secret_targets(
    scen_key: str,
    session_id: int,
    anchors: Sequence[Mapping[str, Any]],
    candidate_nodes: Sequence[Mapping[str, Any]],
    nodes_by_id: Mapping[str, Mapping[str, Any]],
    *,
    excluded_ids: set[str] | None = None,
) -> list[dict[str, str]]:
    """Find anchored or quest-adjacent Venue Slot staffers matching `slot_secrets.json`."""
    if session_id <= 0:
        return []
    hits: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    eff_excluded = {str(x).strip().lower() for x in (excluded_ids or set()) if str(x or "").strip()}
    allowed_nids = {str(a.get("node_id") or "") for a in anchors if a.get("node_id")}
    allowed_nids.update(str(n.get("node_id") or "") for n in candidate_nodes if n.get("node_id"))

    for row in db.get_world_roster(session_id, include_legacy_rosters=False) or []:
        if not isinstance(row, Mapping):
            continue
        if not _is_eligible_roster_npc(
            row,
            excluded_ids=eff_excluded,
            nodes_by_id=nodes_by_id,
            scen_key=scen_key,
        ):
            continue
        npc_id = str(row.get("npc_id") or "").strip()
        bi = row.get("basic_info") if isinstance(row.get("basic_info"), Mapping) else {}
        vsk = str(bi.get("venue_slot_key") or "").strip()
        if ":" not in vsk:
            continue
        nid, slot_key = vsk.split(":", 1)
        nid = nid.strip()
        slot_key = slot_key.strip()
        if not nid or not slot_key or (allowed_nids and nid not in allowed_nids):
            continue
        if _is_node_undiscovered_hidden(nodes_by_id.get(nid), nodes_by_id, scen_key):
            continue
        secret = find_slot_secret(scen_key, nid, slot_key)
        if not isinstance(secret, Mapping):
            continue
        pair = (nid, npc_id)
        if pair in seen:
            continue
        seen.add(pair)
        hits.append({
            "node_id": nid,
            "npc_id": npc_id,
            "npc_name": str(row.get("name") or npc_id).strip(),
            "venue_slot_key": vsk,
        })
    return hits


def _build_alternates(
    *,
    quest_id: str,
    weight_tier: WeightTier,
    engine: str,
    primary_obj_id: str,
    all_obj_ids: Sequence[str],
    anchors: Sequence[Mapping[str, Any]],
    candidate_nodes: Sequence[Mapping[str, Any]],
    cast_pool: Sequence[Mapping[str, Any]],
    slot_secret_hits: Sequence[Mapping[str, str]],
    contraband_vendors: Sequence[Mapping[str, Any]],
    cap_catalog: Mapping[str, Any],
    nodes_by_id: Mapping[str, Mapping[str, Any]],
    scen_key: str,
    lang: str,
) -> list[dict[str, Any]]:
    if weight_tier == "micro":
        return []

    templates = cap_catalog.get("templates") if isinstance(cap_catalog.get("templates"), Mapping) else {}
    alt_labels = templates.get("alternate_labels") if isinstance(templates.get("alternate_labels"), Mapping) else {}
    lbl_map = alt_labels.get(lang) or alt_labels.get("en") or {}
    profile_caps = cap_catalog.get("profile_capabilities") if isinstance(cap_catalog.get("profile_capabilities"), Mapping) else {}

    tactical_pool, strategic_pool = _ENGINE_ALTERNATE_POOLS.get(
        engine,
        (("bribe", "stealth_after_hours", "social_favor"), ("conduit_bypass", "rival_deal")),
    )

    after_hours_node = next(
        (
            str(a.get("node_id") or "")
            for a in anchors
            if a.get("node_id") and bool((profile_caps.get(str(a.get("venue_profile") or "")) or {}).get("supports_after_hours"))
        ),
        "",
    )
    anchor_with_npc = next((a for a in anchors if a.get("npc_id")), None)
    fallback_npc_row = cast_pool[0] if cast_pool else None
    fb = _LOCALIZED_FALLBACKS.get(lang) or _LOCALIZED_FALLBACKS["en"]
    default_npc_id = str((anchor_with_npc or {}).get("npc_id") or (fallback_npc_row or {}).get("npc_id") or "")
    default_npc_name = str((anchor_with_npc or {}).get("npc_name") or (fallback_npc_row or {}).get("name") or fb["npc"])
    default_node_id = str((anchor_with_npc or {}).get("node_id") or (anchors[0].get("node_id") if anchors else "") or (candidate_nodes[0].get("node_id") if candidate_nodes else ""))
    default_venue = _get_node_display(nodes_by_id.get(default_node_id), lang=lang)

    chosen_tactical: list[tuple[str, str, str, str]] = []
    chosen_strategic: list[tuple[str, str, str, str]] = []

    def _add_method(bucket: list[tuple[str, str, str, str]], method: str, nid: str, npc_id: str, npc_name: str, limit: int) -> None:
        if len(bucket) >= limit or any(m == method for m, _, _, _ in bucket):
            return
        bucket.append((method, nid, npc_id, npc_name))

    max_tactical = 2 if weight_tier == "main_story" else 1
    max_strategic = 2 if (weight_tier == "main_story" and slot_secret_hits and contraband_vendors) else 1

    # Tactical selection (prefer stealth_after_hours when an anchored venue supports after-hours)
    if after_hours_node and "stealth_after_hours" in tactical_pool:
        _add_method(chosen_tactical, "stealth_after_hours", after_hours_node, "", "", max_tactical)
    for m in tactical_pool + _METHOD_FALLBACK_ORDER:
        if m == "stealth_after_hours" and not after_hours_node and len(chosen_tactical) < max_tactical:
            continue
        _add_method(chosen_tactical, m, default_node_id, default_npc_id, default_npc_name, max_tactical)

    # Strategic selection (opportunistic slot_secret_leverage & black_market first!)
    if slot_secret_hits:
        hit = slot_secret_hits[0]
        _add_method(chosen_strategic, "slot_secret_leverage", hit["node_id"], hit["npc_id"], hit["npc_name"], max_strategic)
    if contraband_vendors:
        cv = contraband_vendors[0]
        cv_bi = cv.get("basic_info") if isinstance(cv.get("basic_info"), Mapping) else {}
        cv_nid = str(cv.get("workplace_node_id") or cv_bi.get("workplace_node_id") or default_node_id)
        if cv_nid in nodes_by_id and _is_node_undiscovered_hidden(nodes_by_id[cv_nid], nodes_by_id, scen_key):
            cv_nid = default_node_id
        _add_method(chosen_strategic, "black_market", cv_nid, str(cv.get("npc_id") or ""), str(cv.get("name") or fb["broker"]), max_strategic)
    for m in strategic_pool + ("conduit_bypass",):
        _add_method(chosen_strategic, m, default_node_id, default_npc_id, default_npc_name, max_strategic)

    alternates: list[dict[str, Any]] = []
    idx = 0
    for tier_name, bucket in (("tactical", chosen_tactical), ("strategic", chosen_strategic)):
        for method, nid, npc_id, npc_name in bucket:
            idx += 1
            venue_name = _get_node_display(nodes_by_id.get(nid), default_venue, lang=lang)
            label = _render_template(
                str(lbl_map.get(method) or f"Try an alternate approach at {venue_name}"),
                {"npc": npc_name or default_npc_name, "venue": venue_name},
            )
            cost_currency = 30 if method == "bribe" else (45 if method == "black_market" else 0)
            min_affinity = 20 if method == "social_favor" else None
            bypass_ids = [oid for oid in all_obj_ids[:1] if oid == primary_obj_id] if tier_name == "strategic" else []
            alternates.append({
                "alt_id": f"{quest_id}-ALT-{idx}",
                "tier": tier_name,
                "target_objective_id": primary_obj_id,
                "method": method,
                "label": label,
                "is_discovered": False,
                "discovered_via": "",
                "status": "active",
                "bypasses_objective_ids": bypass_ids,
                "target_node_id": nid,
                "target_npc_id": npc_id,
                "cost_currency": cost_currency,
                "required_item_tag": "",
                "required_faction_id": "",
                "min_affinity": min_affinity,
                "heat_delta": -1,
            })

    # Wire the first anchor's `discovers_alternate_ids` to the primary tactical alternate
    return alternates


def compile_truth_graph_v2(
    session_id: int,
    *,
    quest_id: str,
    engine: str,
    family_tier: str,
    title: str,
    objective: str,
    climax_node_id: str,
    climax_location: str,
    culprit_npc_id: str = "",
    culprit_name: str = "",
    client_npc_id: str = "",
    client_name: str = "",
    client_node_id: str = "",
    scen_key: str = "fantasy",
    lang: str = "en",
    session: Mapping[str, Any] | None = None,
    turn_in_mode: str = "in_field",
    required_item: str = "",
    twist_spec: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Compile a Truth Graph v2 hybrid `climax_spec` envelope anchored to live Venue Slots."""
    _ = turn_in_mode
    sid = int(session_id or 0)
    eff_engine = _normalize_engine(engine)
    eff_lang = normalize_quest_locale(lang)
    eff_sess = dict(session) if isinstance(session, Mapping) else (db.get_session_meta(sid) if sid > 0 else {})
    eff_scen = str(scen_key or eff_sess.get("scenario") or "fantasy").strip() or "fantasy"
    eff_turn = int(db.get_effective_session_turn(sid, sess=eff_sess)) if sid > 0 else 0
    weight_tier = resolve_quest_weight_tier(family_tier, quest_id)

    cap_catalog = load_quest_venue_capabilities_catalog()
    templates = cap_catalog.get("templates") if isinstance(cap_catalog.get("templates"), Mapping) else {}
    obj_labels_map = (templates.get("objective_labels") or {}).get(eff_lang) or (templates.get("objective_labels") or {}).get("en") or {}

    all_nodes = [dict(n) for n in (db.get_session_world_nodes(sid) or []) if isinstance(n, Mapping)] if sid > 0 else []
    nodes_by_id = {str(n.get("node_id") or ""): n for n in all_nodes if n.get("node_id")}
    climax_node = nodes_by_id.get(str(climax_node_id or "").strip())
    climax_zone, climax_realm = _find_zone_and_realm(climax_node, nodes_by_id)
    climax_zone_id = str((climax_zone or {}).get("node_id") or "").strip()
    climax_realm_id = str((climax_realm or {}).get("node_id") or "").strip()
    fb = _LOCALIZED_FALLBACKS.get(eff_lang) or _LOCALIZED_FALLBACKS["en"]
    climax_short = _get_node_display(climax_node, climax_location, lang=eff_lang)

    eff_culprit_name = str(culprit_name or "").strip()
    eff_culprit_id = str(culprit_npc_id or (slugify_npc_id(eff_culprit_name) if eff_culprit_name else "")).strip()
    eff_client_name = str(client_name or "").strip()
    eff_client_id = str(client_npc_id or (slugify_npc_id(eff_client_name) if eff_client_name else "")).strip()

    unknown_kinds = _select_unknown_kinds(weight_tier, eff_engine, objective, required_item)
    is_location_known = "unknown_location" not in unknown_kinds
    is_culprit_known = "unknown_identity" not in unknown_kinds
    gate_type = "open" if is_location_known else "secret"
    target_label = (
        (eff_culprit_name or (str(title or fb["target"]).strip() if title else fb["target"]))
        if is_culprit_known
        else fb["target"]
    )

    unknowns: list[dict[str, Any]] = []
    for idx_u, u_kind in enumerate(unknown_kinds):
        truth_val: dict[str, Any] = {
            "node_id": str(climax_node_id or ""),
            "location_display": str(climax_location or climax_short),
            "npc_id": eff_culprit_id,
            "npc_name": eff_culprit_name,
        }
        if u_kind == "missing_item" and required_item:
            truth_val["item_key"] = str(required_item).strip()
        unknowns.append({
            "unknown_id": f"{quest_id}-UNK-{idx_u + 1}",
            "kind": u_kind,
            "resolved": False,
            "resolved_by": "",
            "truth_value": truth_val,
        })

    # Collect non-hidden, non-residential candidate venues and real anchored cast
    candidate_nodes = _collect_candidate_nodes(
        all_nodes,
        nodes_by_id,
        scen_key=eff_scen,
        climax_node_id=str(climax_node_id or ""),
        client_node_id=str(client_node_id or ""),
        allow_climax_node=is_location_known,
    )
    excluded_ids = {x.lower() for x in (eff_culprit_id, eff_client_id) if x}
    cast_pool, contraband_vendors = _seed_non_hidden_cast_and_collect_pool(
        sid,
        scen_key=eff_scen,
        turn_number=eff_turn,
        session=eff_sess,
        all_nodes=all_nodes,
        nodes_by_id=nodes_by_id,
        candidate_nodes=candidate_nodes,
        excluded_ids=excluded_ids,
    )

    prep_kind, climax_kind = _ENGINE_OBJECTIVE_KINDS.get(eff_engine, ("investigate", "confront"))
    goal_summary = " ".join(str(objective or title or "").split()).strip() or _render_template(
        str(obj_labels_map.get(prep_kind) or "Investigate {venue}"),
        {
            "target": target_label,
            "venue": climax_short if is_location_known else fb["district"],
            "item": str(required_item or fb["missing_item"]),
            "npc": eff_client_name or target_label,
            "client": eff_client_name or fb["client"],
        },
    )

    def _make_obj(obj_id: str, kind: str, label: str, status: str, *, resolves: list[str], requires: list[str], target_nid: str = "", target_npc_id: str = "") -> dict[str, Any]:
        return {
            "obj_id": obj_id,
            "objective_id": obj_id,
            "label": label,
            "kind": kind,
            "status": status,
            "superseded_by": "",
            "touched": False,
            "resolves_unknown_ids": list(resolves),
            "requires_unknown_ids": list(requires),
            "target_node_id": target_nid,
            "zone_id": str((_find_zone_and_realm(nodes_by_id.get(target_nid), nodes_by_id)[0] or {}).get("node_id") or "") if target_nid in nodes_by_id else "",
            "target_npc_id": target_npc_id,
            "lead_ids": [],
            "alternate_ids": [],
        }

    obj_slots = {
        "target": target_label,
        "venue": climax_short if is_location_known else _get_node_display(candidate_nodes[0] if candidate_nodes else None, fb["district"], lang=eff_lang),
        "item": str(required_item or fb["missing_item"]),
        "npc": eff_client_name or target_label,
        "client": eff_client_name or fb["client"],
    }
    prep_tmpls = _PREP_OBJECTIVE_TEMPLATES.get(eff_lang) or _PREP_OBJECTIVE_TEMPLATES["en"]

    objectives: list[dict[str, Any]] = []
    if weight_tier == "main_story":
        for idx_u, unk in enumerate(unknowns):
            oid = f"{quest_id}-OBJ-{idx_u + 1}"
            prep_tmpl = str(prep_tmpls.get(unk["kind"]) or obj_labels_map.get(prep_kind) or "Investigate {venue}")
            lbl = _render_template(prep_tmpl, obj_slots)
            objectives.append(
                _make_obj(
                    oid,
                    prep_kind,
                    lbl,
                    "active",
                    resolves=[unk["unknown_id"]],
                    requires=[],
                )
            )
        climax_obj_id = f"{quest_id}-OBJ-CLIMAX"
        climax_slots = {**obj_slots, "venue": climax_short if is_location_known else fb["source"]}
        objectives.append(
            _make_obj(
                climax_obj_id,
                climax_kind,
                _render_template(str(obj_labels_map.get(climax_kind) or "Confront {target} at {venue}"), climax_slots),
                "active" if (is_location_known and is_culprit_known and not unknowns) else "hidden",
                resolves=[],
                requires=[u["unknown_id"] for u in unknowns],
                target_nid=str(climax_node_id or "") if is_location_known else "",
                target_npc_id=eff_culprit_id if is_culprit_known else "",
            )
        )
    elif weight_tier in ("loyalty_arc", "faction_arc"):
        unk_ids = [u["unknown_id"] for u in unknowns]
        oid_1 = f"{quest_id}-OBJ-1"
        climax_obj_id = f"{quest_id}-OBJ-2"
        first_unk_kind = unknowns[0]["kind"] if unknowns else ""
        prep_tmpl = str(prep_tmpls.get(first_unk_kind) or obj_labels_map.get(prep_kind) or "Investigate {venue}")
        objectives.append(
            _make_obj(
                oid_1,
                prep_kind,
                _render_template(prep_tmpl, obj_slots),
                "active",
                resolves=unk_ids,
                requires=[],
            )
        )
        objectives.append(
            _make_obj(
                climax_obj_id,
                climax_kind,
                _render_template(str(obj_labels_map.get(climax_kind) or "Confront {target} at {venue}"), {**obj_slots, "venue": climax_short if is_location_known else fb["meeting_site"]}),
                "active" if (is_location_known and is_culprit_known and not unknowns) else "hidden",
                resolves=[],
                requires=unk_ids,
                target_nid=str(climax_node_id or "") if is_location_known else "",
                target_npc_id=eff_culprit_id if is_culprit_known else "",
            )
        )
    else:
        # bounty_gig and micro: strictly 1 concrete objective (zero 3-stage padding)
        climax_obj_id = f"{quest_id}-OBJ-1"
        objectives.append(
            _make_obj(
                climax_obj_id,
                climax_kind if weight_tier == "micro" else prep_kind,
                goal_summary,
                "active",
                resolves=[u["unknown_id"] for u in unknowns],
                requires=[],
                target_nid=str(climax_node_id or "") if is_location_known else "",
                target_npc_id=eff_culprit_id if is_culprit_known else "",
            )
        )

    # Compile venue-typed anchors strictly backed by real nodes and real world_roster cast
    anchors: list[dict[str, Any]] = []
    used_node_ids: set[str] = set()
    used_npc_ids: set[str] = set()
    tried_npc_ids: set[str] = set()
    used_node_fact_types: set[tuple[str, str]] = set()
    used_artifacts_by_node: dict[str, set[str]] = {}
    seen_anchor_signatures: set[tuple[str, str]] = set()
    anchor_counter = 0

    def _next_npc() -> dict[str, Any] | None:
        blocked = used_npc_ids | tried_npc_ids
        for row in cast_pool:
            rid = str(row.get("npc_id") or "")
            if rid and rid not in blocked:
                return row
        return cast_pool[0] if cast_pool else None

    target_anchors_per_primary = 2 if weight_tier == "main_story" else (1 if weight_tier == "micro" else 2)
    if weight_tier == "main_story" and len(candidate_nodes) >= 3:
        target_anchors_per_primary = 3

    anchor_plan: list[tuple[dict[str, Any], str, str, int]] = []
    if weight_tier == "main_story":
        for i_u, unk in enumerate(unknowns):
            obj_ref = objectives[i_u] if i_u < len(objectives) else objectives[0]
            count = target_anchors_per_primary if i_u == 0 else (1 if candidate_nodes else 0)
            anchor_plan.append((obj_ref, unk["unknown_id"], unk["kind"], count))
    elif weight_tier in ("bounty_gig", "loyalty_arc", "faction_arc"):
        if unknowns:
            anchor_plan.append((objectives[0], unknowns[0]["unknown_id"], unknowns[0]["kind"], min(2, max(1, len(candidate_nodes)))))
    else:
        if candidate_nodes:
            anchor_plan.append((objectives[0], "", "unknown_location", 1))

    for obj_ref, unk_id, unk_kind, desired in anchor_plan:
        for _ in range(desired):
            npc_row = _next_npc()
            if isinstance(npc_row, Mapping):
                npc_cand_id = str(npc_row.get("npc_id") or "").strip()
                if npc_cand_id:
                    tried_npc_ids.add(npc_cand_id)
            node, prof, ft = _pick_node_for_anchor(
                unk_kind,
                candidate_nodes,
                npc_row,
                nodes_by_id=nodes_by_id,
                scen_key=eff_scen,
                cap_catalog=cap_catalog,
                used_node_ids=used_node_ids,
                climax_node_id=str(climax_node_id or ""),
                allow_climax_node=is_location_known,
                used_node_fact_types=used_node_fact_types,
            )
            if node is None or ft is None:
                continue
            cand_nid = str(node.get("node_id") or "").strip()
            node_artifacts = used_artifacts_by_node.setdefault(cand_nid, set())
            tentative_num = anchor_counter + 1
            anchor_target_name = (
                eff_culprit_name
                if (is_culprit_known or unk_kind == "unknown_identity") and eff_culprit_name
                else fb["target"]
            )
            anc = _build_anchor_dict(
                anchor_id=f"{quest_id}-ANC-{tentative_num}",
                objective_id=obj_ref["obj_id"],
                unknown_kind=unk_kind,
                unknown_id=unk_id,
                node=node,
                profile_key=prof,
                fact_type=ft,
                npc_row=npc_row,
                climax_short=climax_short,
                target_name=anchor_target_name,
                cap_catalog=cap_catalog,
                lang=eff_lang,
                nodes_by_id=nodes_by_id,
                is_location_known=is_location_known,
                exclude_artifacts=node_artifacts,
            )
            sig = (str(anc.get("label") or "").strip().lower(), str(anc.get("node_id") or ""))
            if sig in seen_anchor_signatures and obj_ref["lead_ids"]:
                continue
            anchor_counter = tentative_num
            seen_anchor_signatures.add(sig)
            anchors.append(anc)
            obj_ref["lead_ids"].append(anc["anchor_id"])
            if anc["node_id"]:
                used_node_ids.add(anc["node_id"])
                used_node_fact_types.add((anc["node_id"], ft))
            if anc["npc_id"]:
                used_npc_ids.add(anc["npc_id"])

    slot_secret_hits = _find_slot_secret_targets(
        eff_scen,
        sid,
        anchors,
        candidate_nodes,
        nodes_by_id,
        excluded_ids=excluded_ids,
    )
    primary_obj = objectives[0]
    alternates = _build_alternates(
        quest_id=quest_id,
        weight_tier=weight_tier,
        engine=eff_engine,
        primary_obj_id=primary_obj["obj_id"],
        all_obj_ids=[o["obj_id"] for o in objectives],
        anchors=anchors,
        candidate_nodes=candidate_nodes,
        cast_pool=cast_pool,
        slot_secret_hits=slot_secret_hits,
        contraband_vendors=contraband_vendors,
        cap_catalog=cap_catalog,
        nodes_by_id=nodes_by_id,
        scen_key=eff_scen,
        lang=eff_lang,
    )
    for alt in alternates:
        primary_obj["alternate_ids"].append(alt["alt_id"])
    if anchors and alternates:
        anchors[0]["discovers_alternate_ids"].append(alternates[0]["alt_id"])

    opposition_faction_id = ""
    if isinstance(twist_spec, Mapping) and twist_spec.get("faction_id"):
        opposition_faction_id = str(twist_spec["faction_id"]).strip()

    ch_num = int(eff_sess.get("current_chapter") or eff_sess.get("chapter") or 1)
    quest_probe = {"quest_id": quest_id, "is_story_quest": weight_tier == "main_story"}
    dossier_probe = {
        "quest_id": quest_id,
        "engine": eff_engine,
        "family_tier": weight_tier,
        "climax_spec": {
            "chapter": ch_num,
            "faction_id": opposition_faction_id,
            "situation_graph": {"tier": weight_tier, "engine": eff_engine, "faction_id": opposition_faction_id},
        },
    }
    heat_enabled = False if weight_tier == "micro" else is_heat_eligible(eff_sess, quest_probe, dossier_probe)
    heat_state = build_initial_heat_state(
        enabled=heat_enabled,
        time_pressure_enabled=bool(heat_enabled and weight_tier == "main_story"),
    )

    situation_graph: dict[str, Any] = {
        "tier": weight_tier,
        "engine": eff_engine,
        "status": "active",
        "goal_summary": goal_summary,
        "phrasing_source": "deterministic_fallback",
        "zone_id": climax_zone_id,
        "realm_id": climax_realm_id,
        "faction_id": opposition_faction_id,
        "unknowns": unknowns,
        "objectives": objectives,
        "anchors": anchors,
        "alternates": alternates,
        "climax": {
            "objective_id": climax_obj_id,
            "node_id": str(climax_node_id or ""),
            "culprit_npc_id": eff_culprit_id,
            "is_location_known": is_location_known,
            "is_culprit_known": is_culprit_known,
            "sequence_broken": False,
            "completed": False,
        },
        "heat": heat_state,
    }

    return {
        "schema_version": 2,
        "has_structured_model": True,
        "location": str(climax_location or climax_short),
        "target_location": str(climax_location or climax_short),
        "node_id": str(climax_node_id or ""),
        "true_culprit": eff_culprit_name,
        "target_npc": eff_culprit_name,
        "gate_type": gate_type,
        "gate_mode": gate_type,
        "is_unlocked": gate_type == "open",
        "boss_sheet": None,
        "boss_defeated": False,
        "boss_escalation_only": eff_engine in _INVESTIGATIVE_ENGINES,
        "escalated": False,
        "reinforcements": [],
        "encounter_roster": [],
        "zone_id": climax_zone_id,
        "realm_id": climax_realm_id,
        "faction_id": opposition_faction_id,
        "situation_graph": situation_graph,
    }


__all__ = [
    "WeightTier",
    "compile_truth_graph_v2",
    "resolve_quest_weight_tier",
]
