from __future__ import annotations
"""
Deterministic Awakened vs. Unawakened Tag Engine for Anomalous Incursions.

Internal DB/wire tag keys (`TAG_SPECIAL_AGENT = "special_agent"` and `TAG_CIVILIAN = "civilian"`)
are intentionally retained for backwards compatibility with existing saves and cross-scenario code;
player-facing and LLM-facing labels are standardized to **Awakened** (rare Resonance users: agency
operatives, freelancers, civilians, or criminals) and **Unawakened** (ordinary people using full
standard stat-derived HP with 0 MP, zero abilities, mundane weapon penalty vs. anomalies unless
using anomalous/elemental gear, +50% anomaly damage taken, and permadeath stakes).
"""
import hashlib
import json
import random
import re
from typing import Any, Dict, List, Optional, Tuple

import db
from content import scenario_data
from mechanics.attributes import (
    compute_role_vitals,
    derive_hp,
    generate_npc_intrinsic_profile,
    scale_virtual_loadout,
)
from mechanics.characters.rosters.roster_tags import (
    LONG_LIVED_RACE_TOKENS,
    derive_age_group,
)

TAG_SPECIAL_AGENT = "special_agent"  # Player/LLM label: Awakened
TAG_CIVILIAN = "civilian"            # Player/LLM label: Unawakened
TAG_ANOMALY_ENTITY = "anomaly_entity"
TAG_FOLKLORE_VILLAGER = "folklore_villager"
TAG_FOLKLORE_LOCAL = "folklore_local"

_TAG_ALIASES: Dict[str, str] = {
    "awakened": TAG_SPECIAL_AGENT,
    "unawakened": TAG_CIVILIAN,
}

CIVILIAN_BASE_HP = 100
CIVILIAN_BASE_MP = 0

# Tier 1..5 dedicated Special Agent baseline vitals (strictly outscaling Civilian 100 HP / 0 MP)
SPECIAL_AGENT_TIER_VITALS: Dict[int, Tuple[int, int]] = {
    1: (130, 60),
    2: (165, 85),
    3: (205, 110),
    4: (245, 135),
    5: (290, 165),
}

# Explicit awakened / mana-wielding operative patterns for emergent narrative NPCs
_AWAKENED_OPERATIVE_PATTERNS: List[str] = [
    r"\bspecial\s+agent\b",
    r"\bfield\s+operative\b",
    r"\bcontainment\s+(?:\w+[-\s]+)?(?:specialist|operative|marshal|officer|commander|agent)\b",
    r"\bbreach\s+(?:\w+[-\s]+)?(?:operative|breaker|specialist|vanguard|warden)\b",
    r"\b(?:incursion|anomaly|anomalous|relic|occult|paranormal|rogue|freelance)\s+(?:\w+[-\s]+)?(?:hunter|operative|specialist|exorcist|investigator|contractor|slayer|stalker|mercenary)\b",
    r"\b(?:exorcist|onmyoji|shrine\s+warden|shrine\s+maiden|purifier|barrier\s+master|monastic\s+sentinel|ascetic\s+monk|talisman\s+master)\b",
    r"\b(?:ritualist|blood[-\s]weaver|void[-\s]caller|covenant\s+apostle|occult\s+adept|thaumaturge|geomancer|hex[-\s]slinger|esper|psion|telekinetic|technomancer)\b",
    r"\bawakened\s+(?:\w+[-\s]+)?(?:enforcer|operative|mercenary|hunter|assassin|agent|fighter|brawler|ronin|specialist|guard)\b",
    r"\bmana[-\s](?:wielder|user|infused|adept|operative)\b",
    r"\b(?:aegis\s+vanguard|tactical\s+breacher|resonance\s+sniper|street\s+ronin|shadow\s+broker)\b",
]

# Mundane roles that NEVER get Special Agent unless an explicit awakened/mana marker is also present
_MUNDANE_CIVILIAN_PATTERNS: List[str] = [
    r"\b(?:quartermaster|requisition\s+clerk|armorer|supply\s+officer|logistics\s+clerk|archivist|receptionist|dispatcher|secretary)\b",
    r"\b(?:duty\s+officer|operations\s+supervisor|intake\s+clerk|intake\s+nurse|canteen\s+barista|tailoring\s+outfitter|facilities\s+tech|front\s+desk)\b",
    r"\b(?:police|police\s+officer|cop|patrol\s+officer|precinct\s+detective|homicide\s+detective|traffic\s+warden|swat)\b",
    r"\b(?:security\s+guard|security\s+officer|campus\s+guard|night\s+watchman|bouncer|bodyguard|mall\s+cop)\b",
    r"\b(?:street\s+thug|gang\s+member|gangster|mugger|hooligan|delinquent|syndicate\s+grunt|cartel\s+thug|pickpocket)\b",
    r"\b(?:clerk|cashier|barista|bartender|waiter|waitress|chef|cook|butcher|janitor|mechanic|driver|taxi\s+driver|courier)\b",
    r"\b(?:student|teacher|professor|nurse|doctor|surgeon|paramedic|journalist|reporter|civilian|citizen|bystander|resident|neighbor)\b",
    r"\b(?:mother|father|sister|brother|cousin|uncle|aunt|grandmother|grandfather|parent|spouse|landlord|landlady|shopkeeper|merchant|vendor)\b",
]

_CLAUSE_STOP = r"(?!\bas\s+(?:a|an|the)\b|\bwho\b|\band\b|\bbut\b|[,.;])"
_ORG_NOUNS = (
    r"(?:agency|bureau|division|department|ministry|office|directorate|headquarters|hq|"
    r"team|unit|squad|corp(?:oration)?|conglomerate|firm|order|syndicate|guild|foundation|"
    r"institute|center|centre|sector|wing|branch|command|precinct)"
)
_WORKPLACE_CLAUSE_RE = re.compile(
    rf"\b(?:employed\s+by|works?\s+(?:at|for|with)|stationed\s+at|assigned\s+to|at)\s+"
    rf"(?:the\s+)?(?:{_CLAUSE_STOP}.)+",
    re.IGNORECASE,
)
_EMPLOYER_ORG_CLAUSE_RE = re.compile(
    rf"\b(?:for|with)\s+(?:the\s+)?(?:{_CLAUSE_STOP}.)+?\b{_ORG_NOUNS}\b",
    re.IGNORECASE,
)
_SUPPORT_ORG_CLAUSE_RE = re.compile(
    rf"\b(?:assists?|supports?|aids?|helps?)\s+(?:the\s+)?(?:{_CLAUSE_STOP}.)+?\b{_ORG_NOUNS}\b",
    re.IGNORECASE,
)
_AGENCY_ORG_PHRASE_RE = re.compile(
    r"\b(?:public\s+)?(?:anomaly\s+investigation\s+agency|containment\s+(?:bureau|agency))\b",
    re.IGNORECASE,
)


def _strip_workplace_clauses(text: str) -> str:
    if not text:
        return ""
    cleaned = _WORKPLACE_CLAUSE_RE.sub(" ", text)
    cleaned = _EMPLOYER_ORG_CLAUSE_RE.sub(" ", cleaned)
    cleaned = _SUPPORT_ORG_CLAUSE_RE.sub(" ", cleaned)
    cleaned = _AGENCY_ORG_PHRASE_RE.sub(" ", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()

_AWAKENED_RE = [re.compile(p, re.IGNORECASE) for p in _AWAKENED_OPERATIVE_PATTERNS]
_MUNDANE_RE = [re.compile(p, re.IGNORECASE) for p in _MUNDANE_CIVILIAN_PATTERNS]


def _stable_hash(seed_text: str) -> int:
    return int(hashlib.md5(seed_text.encode("utf-8", errors="ignore")).hexdigest()[:12], 16)


def _extract_basic_info(entity: Any) -> Dict[str, Any]:
    if not isinstance(entity, dict):
        return {}
    b = entity.get("basic_info")
    if isinstance(b, dict):
        return dict(b)
    if isinstance(b, str) and b.strip().startswith("{"):
        try:
            parsed = json.loads(b)
            if isinstance(parsed, dict):
                return parsed
        except Exception:
            pass
    return {}


_UNSET = object()


def _get_known_faction_class_names_lower() -> set[str]:
    try:
        from mechanics.items.anomalous_gear import (
            ANOMALOUS_FACTION_CLASSES,
            _LEGACY_ANOMALOUS_CLASS_FACTIONS,
        )
        names: set[str] = set(_LEGACY_ANOMALOUS_CLASS_FACTIONS.keys())
        for f_classes in ANOMALOUS_FACTION_CLASSES.values():
            if isinstance(f_classes, dict):
                for c_name in f_classes.keys():
                    if c_name:
                        names.add(str(c_name).strip().lower())
        return names
    except Exception:
        return set()


def classify_anomalous_npc_tag(
    entity: Any,
    session_id: int = 0,
    scen_key: str = "",
    contact_record: Any = _UNSET,
    lore_record: Any = _UNSET,
    agent_roster_names: Optional[set[str]] = None,
    *,
    read_only: bool = False,
    preloaded_agent_roster: Optional[List[Dict[str, Any]]] = None,
    preloaded_session: Optional[Dict[str, Any]] = None,
) -> str:
    """
    Deterministically classifies an NPC in Anomalous Incursions as either
    `special_agent` or `civilian`.

    Immutability Rule:
    - Once `anomalous_npc_tag` is persisted on the NPC, Contact, or Lorebook record,
      that tag is permanent and never changes mid-campaign.
    """
    if isinstance(entity, str):
        name = entity.strip()
        ent_dict: Dict[str, Any] = {"name": name}
    elif isinstance(entity, dict):
        ent_dict = entity
        name = str(ent_dict.get("name") or ent_dict.get("title") or "").strip()
    else:
        return TAG_CIVILIAN

    basic = _extract_basic_info(ent_dict)

    # 0. Anomalous Entities in "Present in Scene" tracker are never classified as human Civilians or Special Agents
    if (
        ent_dict.get("is_anomalous_entity")
        or basic.get("is_anomalous_entity")
        or str(ent_dict.get("npc_type") or basic.get("npc_type") or "").strip().lower() == "anomaly"
        or str(ent_dict.get("social_role_type") or basic.get("social_role_type") or "").strip().lower() == "anomaly"
    ):
        return TAG_ANOMALY_ENTITY
    role_check_low = str(ent_dict.get("role") or basic.get("role") or "").strip().lower()
    if any(k in role_check_low for k in ("non-hostile entity", "non-hostile object", "non-hostile phenomenon")):
        return TAG_ANOMALY_ENTITY

    # 0b. Fog-of-War mask for unrevealed Hidden-in-Plain-Sight Awakened NPCs
    if bool(ent_dict.get("hidden_awakened") or basic.get("hidden_awakened")) and not bool(
        ent_dict.get("hidden_secret_revealed") or basic.get("hidden_secret_revealed")
    ):
        return TAG_CIVILIAN

    # 1. Check direct persisted tag on entity or basic_info (Strictly Permanent)
    for raw_tag in (
        ent_dict.get("anomalous_npc_tag"),
        basic.get("anomalous_npc_tag"),
    ):
        clean_t = str(raw_tag or "").strip().lower()
        clean_t = _TAG_ALIASES.get(clean_t, clean_t)
        if clean_t in (
            TAG_SPECIAL_AGENT,
            TAG_CIVILIAN,
            TAG_ANOMALY_ENTITY,
            TAG_FOLKLORE_VILLAGER,
            TAG_FOLKLORE_LOCAL,
        ):
            return clean_t

    if ent_dict.get("is_folklore_local") or basic.get("is_folklore_local"):
        return TAG_FOLKLORE_LOCAL

    try:
        from mechanics.characters.rosters.folklore_roster import get_folklore_villager_spec, npc_is_folklore_villager
        if npc_is_folklore_villager(ent_dict):
            return TAG_FOLKLORE_VILLAGER
        if session_id and name and get_folklore_villager_spec(
            session_id,
            name,
            session=preloaded_session,
            persist_db=False,
            read_only=read_only,
        ):
            return TAG_FOLKLORE_VILLAGER
    except Exception:
        pass

    if ent_dict.get("is_special_agent") is True or basic.get("is_special_agent") is True:
        return TAG_SPECIAL_AGENT
    if ent_dict.get("is_special_agent") is False and ent_dict.get("anomalous_npc_tag") == TAG_CIVILIAN:
        return TAG_CIVILIAN

    # 2. Check 44 Pre-Seeded Special Agents Roster + Persisted DB Contact / Lorebook
    if (
        session_id
        or contact_record is not _UNSET
        or lore_record is not _UNSET
        or agent_roster_names is not None
        or preloaded_agent_roster is not None
    ) and name:
        if preloaded_agent_roster is not None:
            try:
                from mechanics.characters.rosters.agent_roster import match_special_agent_in_roster
                if match_special_agent_in_roster(preloaded_agent_roster, name):
                    return TAG_SPECIAL_AGENT
            except Exception:
                pass
        elif agent_roster_names is not None:
            if name.lower() in agent_roster_names:
                return TAG_SPECIAL_AGENT
        elif session_id and not read_only:
            try:
                from mechanics.characters.rosters.agent_roster import find_special_agent_by_name
                if find_special_agent_by_name(session_id, name, scen_key=scen_key):
                    return TAG_SPECIAL_AGENT
            except Exception:
                pass

        try:
            if contact_record is not _UNSET:
                c_rec = contact_record if isinstance(contact_record, dict) else None
            elif session_id and not read_only:
                c_rec = db.get_contact(session_id, name)
                if not isinstance(c_rec, dict):
                    for cand in (db.get_contacts(session_id, resolve_relations=False, ensure_scene=False) or []):
                        if isinstance(cand, dict) and str(cand.get("name") or "").strip().lower() == name.lower():
                            c_rec = cand
                            break
            else:
                c_rec = None
            if isinstance(c_rec, dict):
                cb = _extract_basic_info(c_rec)
                persisted_c_tag = str(cb.get("anomalous_npc_tag") or c_rec.get("anomalous_npc_tag") or "").strip().lower()
                persisted_c_tag = _TAG_ALIASES.get(persisted_c_tag, persisted_c_tag)
                if persisted_c_tag in (TAG_SPECIAL_AGENT, TAG_CIVILIAN, TAG_FOLKLORE_VILLAGER, TAG_FOLKLORE_LOCAL):
                    return persisted_c_tag
                if cb.get("is_folklore_local") or c_rec.get("is_folklore_local"):
                    return TAG_FOLKLORE_LOCAL
                try:
                    from mechanics.characters.rosters.folklore_roster import npc_is_folklore_villager
                    if npc_is_folklore_villager(c_rec):
                        return TAG_FOLKLORE_VILLAGER
                except Exception:
                    pass
                if cb.get("is_special_agent") is True:
                    return TAG_SPECIAL_AGENT
                if not ent_dict.get("role") and cb.get("role"):
                    ent_dict = {**ent_dict, "role": cb.get("role"), "description": cb.get("description", "")}
                    basic = {**cb, **basic}
        except Exception:
            pass

        try:
            if lore_record is not _UNSET:
                lore_ent = lore_record if isinstance(lore_record, dict) else None
            elif session_id and not read_only:
                lore_ent = db.get_lorebook_entity(session_id, name)
            else:
                lore_ent = None
            if isinstance(lore_ent, dict):
                l_meta = lore_ent.get("metadata") if isinstance(lore_ent.get("metadata"), dict) else {}
                persisted_l_tag = str(
                    lore_ent.get("anomalous_npc_tag")
                    or l_meta.get("anomalous_npc_tag")
                    or ""
                ).strip().lower()
                persisted_l_tag = _TAG_ALIASES.get(persisted_l_tag, persisted_l_tag)
                if persisted_l_tag in (TAG_SPECIAL_AGENT, TAG_CIVILIAN, TAG_FOLKLORE_VILLAGER, TAG_FOLKLORE_LOCAL):
                    return persisted_l_tag
                if l_meta.get("is_folklore_local") or lore_ent.get("is_folklore_local"):
                    return TAG_FOLKLORE_LOCAL
                try:
                    from mechanics.characters.rosters.folklore_roster import is_folklore_race
                    if is_folklore_race(str(lore_ent.get("race") or "")):
                        return TAG_FOLKLORE_VILLAGER
                except Exception:
                    pass
                if not ent_dict.get("role") and (lore_ent.get("role") or lore_ent.get("description")):
                    ent_dict = {
                        **ent_dict,
                        "role": ent_dict.get("role") or lore_ent.get("role", ""),
                        "description": ent_dict.get("description") or lore_ent.get("description", ""),
                    }
        except Exception:
            pass

    # 3. Evaluate Role / Class / Description for Emergent Awakened Operatives vs. Mundane Civilians
    agent_cls = str(ent_dict.get("agent_class") or basic.get("agent_class") or ent_dict.get("char_class") or "").strip()
    role = str(ent_dict.get("role") or ent_dict.get("occupation") or basic.get("role") or basic.get("occupation") or "").strip()
    desc = str(ent_dict.get("description") or basic.get("description") or ent_dict.get("personality_summary") or "").strip()

    known_classes = _get_known_faction_class_names_lower()
    if agent_cls and agent_cls.lower() in known_classes:
        return TAG_SPECIAL_AGENT
    if role and role.lower() in known_classes:
        return TAG_SPECIAL_AGENT

    role_and_cls = f"{agent_cls} {role}".strip()
    awakened_role_and_cls = _strip_workplace_clauses(role_and_cls)
    sanitized_desc = _strip_workplace_clauses(desc)
    combined_for_awakened = f"{name} {awakened_role_and_cls} {sanitized_desc}".strip()

    has_awakened_in_role = any(rx.search(awakened_role_and_cls) for rx in _AWAKENED_RE)
    has_awakened_in_desc = any(rx.search(combined_for_awakened) for rx in _AWAKENED_RE)
    has_mundane_in_role = any(rx.search(role_and_cls) for rx in _MUNDANE_RE)

    # HQ quartermasters, clerks, regular police, security guards, street thugs -> Civilian unless explicitly Awakened
    if has_mundane_in_role:
        if re.search(r"\b(awakened|mana[-\s]wielder|special\s+agent|exorcist|esper|thaumaturge|ritualist|operative|rift\s+runner|illusion\s+breaker|ward\s+scribe|alley\s+breacher)\b", awakened_role_and_cls, re.IGNORECASE):
            return TAG_SPECIAL_AGENT
        return TAG_CIVILIAN

    if has_awakened_in_role:
        return TAG_SPECIAL_AGENT

    # Description match only counts if it explicitly describes THE NPC as an operative/awakened (and not a mundane role)
    if has_awakened_in_desc and not any(rx.search(combined_for_awakened) for rx in _MUNDANE_RE):
        if re.search(
            r"\b(freelance\s+hunter|rogue\s+exorcist|awakened\s+operative|awakened\s+enforcer|mana[-\s]wielder|containment\s+(?:specialist|agent)|special\s+agent)\b",
            combined_for_awakened,
            re.IGNORECASE,
        ):
            return TAG_SPECIAL_AGENT

    return TAG_CIVILIAN


def _infer_emergent_agent_faction_and_class(role_text: str, seed_val: int) -> Tuple[str, str, str, int]:
    """
    Deterministically infers `(faction_id, faction_name, agent_class, agent_tier)` for an
    emergent narrative Special Agent outside the 44 pre-seeded roster.
    """
    low = role_text.lower()
    tier = 2
    if any(k in low for k in ("commander", "director", "grand", "master", "arch", "chief", "veteran", "senior", "elite")):
        tier = 3 + (seed_val % 2)  # Tier 3 or 4
    elif any(k in low for k in ("junior", "rookie", "initiate", "novice", "apprentice", "probationary")):
        tier = 1
    else:
        tier = 1 + (seed_val % 2)  # Tier 1 or 2

    if any(k in low for k in ("cult", "covenant", "ritualist", "blood-weaver", "apostle", "heretic")):
        return ("cult_faction", "Obsidian Covenant", "Esoteric Ritualist", tier)
    if any(k in low for k in ("syndicate", "assassin", "black-market", "clandestine", "smuggler", "fixer", "enforcer")):
        return ("clandestine_faction", "Hollow Syndicate", "Relic Assassin", tier)
    if any(k in low for k in ("exorcist", "shrine", "monk", "monastic", "talisman", "onmyoji", "purifier", "ward")):
        return ("monastic_order", "Eastern Shrine Order", "Shinto Shrine Exorcist", tier)
    if any(k in low for k in ("marshal", "bureau", "directorate", "public containment", "federal")):
        return ("public_agency", "Public Containment Bureau", "Field Containment Agent", tier)
    if any(k in low for k in (
        "surplus", "storefront", "trouble-shooter", "small agency", "local agency",
        "licensed field", "gunsmith", "partner-owned", "independent agency", "private case",
    )):
        return ("private_agency_2", "Independent Private Agency", "Licensed Field Specialist", tier)
    if any(k in low for k in (
        "corporate", "contractor", "executive", "conglomerate", "proprietary",
        "asset recovery", "applied ordnance", "overwatch telemetry", "loss-prevention",
    )):
        return ("private_agency_1", "Containment Conglomerate", "Asset Recovery Operator", tier)

    freelance_classes = [
        "Freelance Anomaly Hunter",
        "Street Ronin",
        "Rogue Exorcist",
        "Hex-Slinger",
        "Relic Hound",
    ]
    chosen_cls = freelance_classes[seed_val % len(freelance_classes)]
    return ("freelancer", "Independent Freelancer", chosen_cls, tier)


def resolve_special_agent_weapon_profile(faction_id: str, agent_class: str, agent_tier: int, seed_val: int = 0) -> Dict[str, Any]:
    """Returns a dedicated mana-resonant weapon profile for a Special Agent."""
    tier_clamped = max(1, min(5, int(agent_tier or 1)))
    atk_bonus = 6 + tier_clamped * 3
    matk_bonus = 5 + tier_clamped * 3
    cls_low = f"{faction_id} {agent_class}".lower()

    if "honor roll student" in cls_low:
        return {
            "name": "Suppressed 9mm Service Pistol",
            "atk_bonus": atk_bonus + 1,
            "matk_bonus": matk_bonus + 1,
            "damage_types": {"piercing": 0.6, "magical": 0.4},
            "mundane_weapon": False,
            "mana_infused": True,
        }
    if "athletic regular" in cls_low:
        return {
            "name": "Live-Steel Wakizashi Blade",
            "atk_bonus": atk_bonus + 2,
            "matk_bonus": matk_bonus,
            "damage_types": {"slashing": 0.6, "magical": 0.4},
            "mundane_weapon": False,
            "mana_infused": True,
        }
    if "quiet bookworm" in cls_low:
        return {
            "name": "Consecrated Silver Athame",
            "atk_bonus": atk_bonus,
            "matk_bonus": matk_bonus + 2,
            "damage_types": {"holy": 0.6, "piercing": 0.4},
            "mundane_weapon": False,
            "mana_infused": True,
        }
    if "back-row rebel" in cls_low:
        return {
            "name": "Sawed-Off Street Scattergun",
            "atk_bonus": atk_bonus + 2,
            "matk_bonus": matk_bonus,
            "damage_types": {"piercing": 0.6, "bludgeoning": 0.4},
            "mundane_weapon": False,
            "mana_infused": True,
        }
    if "after-school tinkerer" in cls_low:
        return {
            "name": "Modified Gauss Coil-Carbine",
            "atk_bonus": atk_bonus + 1,
            "matk_bonus": matk_bonus + 1,
            "damage_types": {"piercing": 0.5, "shock": 0.5},
            "mundane_weapon": False,
            "mana_infused": True,
        }
    if "class sharpshooter" in cls_low:
        return {
            "name": "Folding Takedown Marksman Carbine",
            "atk_bonus": atk_bonus + 2,
            "matk_bonus": matk_bonus + 1,
            "damage_types": {"piercing": 0.7, "magical": 0.3},
            "mundane_weapon": False,
            "mana_infused": True,
        }
    if "monastic" in cls_low or "exorcist" in cls_low or "shrine" in cls_low:
        return {
            "name": "Sanctified Shakujo & Ofuda Blade",
            "atk_bonus": atk_bonus,
            "matk_bonus": matk_bonus + 2,
            "damage_types": {"holy": 0.6, "slashing": 0.4},
            "mundane_weapon": False,
            "mana_infused": True,
        }
    if "cult" in cls_low or "ritual" in cls_low:
        return {
            "name": "Sacrificial Obsidian Athame",
            "atk_bonus": atk_bonus - 1,
            "matk_bonus": matk_bonus + 3,
            "damage_types": {"dark": 0.7, "piercing": 0.3},
            "mundane_weapon": False,
            "mana_infused": True,
        }
    if "clandestine" in cls_low or "assassin" in cls_low or "ronin" in cls_low:
        return {
            "name": "Phase-Edge Relic Wakizashi",
            "atk_bonus": atk_bonus + 2,
            "matk_bonus": matk_bonus,
            "damage_types": {"slashing": 0.6, "magical": 0.4},
            "mundane_weapon": False,
            "mana_infused": True,
        }
    if any(k in cls_low for k in (
        "private_agency_2", "surplus", "trouble-shooter", "storefront", "aftermarket",
        "licensed field", "close-quarters entry", "private case", "countermeasure tech", "containment escort",
    )):
        return {
            "name": "Custom Ward-Tuned Entry Shotgun",
            "atk_bonus": atk_bonus + 2,
            "matk_bonus": matk_bonus,
            "damage_types": {"piercing": 0.6, "shock": 0.4},
            "mundane_weapon": False,
            "mana_infused": True,
        }
    if any(k in cls_low for k in (
        "private", "corporate", "proprietary", "contractor", "sniper",
        "asset recovery", "applied ordnance", "executive containment", "overwatch telemetry", "loss-prevention",
    )):
        return {
            "name": "VX-4 Gauss Carbine",
            "atk_bonus": atk_bonus + 2,
            "matk_bonus": matk_bonus + 1,
            "damage_types": {"piercing": 0.5, "shock": 0.5},
            "mundane_weapon": False,
            "mana_infused": True,
        }
    if "freelancer" in cls_low or "hex" in cls_low:
        return {
            "name": "Custom Rune-Etched Revolver",
            "atk_bonus": atk_bonus + 1,
            "matk_bonus": matk_bonus + 1,
            "damage_types": {"piercing": 0.5, "magical": 0.5},
            "mundane_weapon": False,
            "mana_infused": True,
        }
    return {
        "name": "Bureau Resonance Suppressor Sidearm",
        "atk_bonus": atk_bonus + 1,
        "matk_bonus": matk_bonus + 1,
        "damage_types": {"piercing": 0.5, "magical": 0.5},
        "mundane_weapon": False,
        "mana_infused": True,
    }


def resolve_civilian_weapon_profile(role_text: str, seed_str: str = "") -> Dict[str, Any]:
    """
    Assigns a mundane role-appropriate or improvised weapon when a Civilian is forced to fight.
    Civilians have 0 MP and lack mana infusion, so mundane weapons deal normal damage to humans
    and reduced chip damage against supernatural Anomalous Entities.
    """
    low = str(role_text or "").lower()
    h = _stable_hash(seed_str or low or "civilian")

    if any(k in low for k in ("police", "cop", "detective", "officer", "swat", "sheriff", "marshal")):
        return {
            "name": "Service Pistol",
            "atk_bonus": 6,
            "matk_bonus": 0,
            "damage_types": {"piercing": 1.0},
            "is_armed_role": True,
            "mundane_weapon": True,
            "mana_infused": False,
        }
    if any(k in low for k in ("security", "guard", "watchman", "bodyguard", "bouncer", "warden")):
        return {
            "name": "Tactical Baton",
            "atk_bonus": 5,
            "matk_bonus": 0,
            "damage_types": {"bludgeoning": 1.0},
            "is_armed_role": True,
            "mundane_weapon": True,
            "mana_infused": False,
        }
    if any(k in low for k in ("thug", "gang", "mugger", "delinquent", "hooligan", "enforcer", "grunt", "raider", "criminal")):
        if h % 2 == 0:
            return {
                "name": "Concealed Switchblade",
                "atk_bonus": 5,
                "matk_bonus": 0,
                "damage_types": {"slashing": 1.0},
                "is_armed_role": True,
                "mundane_weapon": True,
                "mana_infused": False,
            }
        return {
            "name": "Weighted Steel Pipe",
            "atk_bonus": 5,
            "matk_bonus": 0,
            "damage_types": {"bludgeoning": 1.0},
            "is_armed_role": True,
            "mundane_weapon": True,
            "mana_infused": False,
        }
    if any(k in low for k in ("chef", "cook", "butcher", "baker")):
        return {
            "name": "Kitchen Cleaver",
            "atk_bonus": 4,
            "matk_bonus": 0,
            "damage_types": {"slashing": 1.0},
            "is_armed_role": False,
            "mundane_weapon": True,
            "mana_infused": False,
        }
    if any(k in low for k in ("mechanic", "janitor", "custodian", "engineer", "worker", "dockworker")):
        return {
            "name": "Heavy Pipe Wrench",
            "atk_bonus": 4,
            "matk_bonus": 0,
            "damage_types": {"bludgeoning": 1.0},
            "is_armed_role": False,
            "mundane_weapon": True,
            "mana_infused": False,
        }
    if any(k in low for k in ("quartermaster", "armorer")):
        return {
            "name": "Depot Sidearm",
            "atk_bonus": 6,
            "matk_bonus": 0,
            "damage_types": {"piercing": 1.0},
            "is_armed_role": True,
            "mundane_weapon": True,
            "mana_infused": False,
        }

    improvised_pool = [
        ("Pepper Spray Canister", 2, {"bludgeoning": 1.0}),
        ("Improvised Metal Chair", 3, {"bludgeoning": 1.0}),
        ("Improvised Glass Bottle", 3, {"slashing": 1.0}),
        ("Desperate Unarmed Swings", 2, {"bludgeoning": 1.0}),
    ]
    w_name, w_atk, w_dmg = improvised_pool[h % len(improvised_pool)]
    return {
        "name": w_name,
        "atk_bonus": w_atk,
        "matk_bonus": 0,
        "damage_types": w_dmg,
        "is_armed_role": False,
        "mundane_weapon": True,
        "mana_infused": False,
    }


def compute_special_agent_combat_stats(
    agent_tier: int = 1,
    player_level: int = 1,
    agent_class: str = "",
    faction_id: str = "",
    is_party_companion: bool = False,
    seed_str: str = "",
    *,
    world_seed: int = 0,
    npc_id: str = "",
    race: str = "human",
    age_group: str = "",
    traits: Tuple[str, ...] | List[str] = (),
    override_intrinsic_profile: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Computes unified intrinsic Level, 1-10 Core Attributes, role-scaled HP/MP,
    and level-scaled virtual weapon/armor profiles for a Special Agent.
    """
    tier_clamped = max(1, min(5, int(agent_tier or 1)))
    lvl_clamped = max(1, int(player_level or 1))
    eff_npc_id = str(npc_id or seed_str or f"{faction_id}:{agent_class}:{tier_clamped}").strip().lower()
    eff_age = str(age_group or "").strip() or derive_age_group(
        role=agent_class,
        agent_tier=tier_clamped,
        scen_key="anomalous_incursions",
    )

    if (
        isinstance(override_intrinsic_profile, dict)
        and isinstance(override_intrinsic_profile.get("stats"), dict)
        and override_intrinsic_profile.get("intrinsic_level")
    ):
        base_prof = dict(override_intrinsic_profile)
    else:
        base_prof = generate_npc_intrinsic_profile(
            eff_npc_id,
            world_seed=int(world_seed or 0),
            role=agent_class or "Special Agent",
            agent_tier=tier_clamped,
            age_group=eff_age,
            race=str(race or "human"),
            traits=tuple(traits or ()),
            entity_type="special_agent",
            scenario="anomalous_incursions",
            long_lived_race_tokens=LONG_LIVED_RACE_TOKENS,
        )

    intrinsic_level = max(1, int(base_prof["intrinsic_level"]))
    intrinsic_stats: Dict[str, int] = {
        str(k): int(v) for k, v in dict(base_prof["stats"]).items()
    }

    if is_party_companion and lvl_clamped > intrinsic_level:
        effective_level = lvl_clamped
        scaled_prof = generate_npc_intrinsic_profile(
            eff_npc_id,
            world_seed=int(world_seed or 0),
            role=agent_class or "Special Agent",
            agent_tier=tier_clamped,
            age_group=eff_age,
            race=str(race or "human"),
            traits=tuple(traits or ()),
            entity_type="special_agent",
            scenario="anomalous_incursions",
            override_level=effective_level,
            long_lived_race_tokens=LONG_LIVED_RACE_TOKENS,
        )
        stats: Dict[str, int] = {str(k): int(v) for k, v in dict(scaled_prof["stats"]).items()}
    else:
        effective_level = intrinsic_level
        stats = dict(intrinsic_stats)

    max_hp, max_mp = compute_role_vitals(
        effective_level,
        stats,
        role_tier="special_agent",
    )
    weapon = resolve_special_agent_weapon_profile(
        faction_id,
        agent_class,
        tier_clamped,
        _stable_hash(seed_str or eff_npc_id),
    )
    v_loadout = scale_virtual_loadout(
        agent_class or "Special Agent",
        effective_level,
        tier_rank=tier_clamped,
        base_profile=weapon,
        is_special_agent=True,
    )
    weapon["atk_bonus"] = int(v_loadout["atk_bonus"])
    weapon["matk_bonus"] = int(v_loadout["matk_bonus"])
    weapon["armor_pen"] = float(v_loadout["armor_penetration"])
    armor_profile = {
        "base_dt": int(v_loadout["base_dt"]),
        "base_magic_dt": int(v_loadout["base_magic_dt"]),
        "armor_class": "Tactical",
    }

    return {
        "hp": max_hp,
        "max_hp": max_hp,
        "mp": max_mp,
        "max_mp": max_mp,
        "level": effective_level,
        "intrinsic_level": intrinsic_level,
        "intrinsic_stats": intrinsic_stats,
        "role_tier": "special_agent",
        "stats": stats,
        "weapon_profile": weapon,
        "armor_profile": armor_profile,
    }


def compute_civilian_combat_stats(
    role_text: str = "",
    seed_str: str = "",
    *,
    world_seed: int = 0,
    npc_id: str = "",
    race: str = "human",
    age_group: str = "",
    traits: Tuple[str, ...] | List[str] = (),
    override_intrinsic_profile: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Computes unified Civilian vitals (0 MP, role_tier == 'civilian'),
    1-10 Core Attributes, and level-scaled mundane loadout.
    """
    weapon = resolve_civilian_weapon_profile(role_text, seed_str=seed_str)
    eff_npc_id = str(npc_id or seed_str or role_text or "civilian").strip().lower()
    eff_age = str(age_group or "").strip() or derive_age_group(
        role=role_text,
        scen_key="anomalous_incursions",
    )

    if (
        isinstance(override_intrinsic_profile, dict)
        and isinstance(override_intrinsic_profile.get("stats"), dict)
        and override_intrinsic_profile.get("intrinsic_level")
    ):
        prof = dict(override_intrinsic_profile)
    else:
        prof = generate_npc_intrinsic_profile(
            eff_npc_id,
            world_seed=int(world_seed or 0),
            role=role_text,
            age_group=eff_age,
            race=str(race or "human"),
            traits=tuple(traits or ()),
            entity_type="civilian",
            scenario="anomalous_incursions",
            long_lived_race_tokens=LONG_LIVED_RACE_TOKENS,
        )

    lvl = max(1, int(prof["intrinsic_level"]))
    stats: Dict[str, int] = {str(k): int(v) for k, v in dict(prof["stats"]).items()}
    max_hp, max_mp = compute_role_vitals(
        lvl,
        stats,
        role_tier="civilian",
        is_civilian=True,
        is_mundane=True,
    )
    v_loadout = scale_virtual_loadout(
        "Civilian",
        lvl,
        tier_rank=1,
        base_profile=weapon,
        is_civilian=True,
    )
    weapon["atk_bonus"] = int(v_loadout["atk_bonus"])
    weapon["matk_bonus"] = 0
    armor_profile = {
        "base_dt": int(v_loadout["base_dt"]),
        "base_magic_dt": int(v_loadout["base_magic_dt"]),
        "armor_class": "Unarmored",
    }
    return {
        "hp": max_hp,
        "max_hp": max_hp,
        "mp": max_mp,
        "max_mp": max_mp,
        "level": lvl,
        "intrinsic_level": lvl,
        "intrinsic_stats": dict(stats),
        "role_tier": "civilian",
        "stats": stats,
        "weapon_profile": weapon,
        "armor_profile": armor_profile,
        "innate_abilities": [],
    }


def format_innate_ability_details(innate_abilities: List[Any]) -> List[Dict[str, Any]]:
    """Resolves spell IDs or dicts into rich UI/dossier metadata."""
    if not innate_abilities:
        return []
    from mechanics.magic.spells.registry import get_spell
    details: List[Dict[str, Any]] = []
    for item in innate_abilities:
        sp = get_spell(item) if isinstance(item, str) else (item if isinstance(item, dict) else None)
        if not isinstance(sp, dict):
            if isinstance(item, str) and item.strip():
                details.append({
                    "id": item,
                    "name": item.replace("_", " ").title(),
                    "emoji": "⚡",
                    "mp_cost": 8,
                    "tier": 3,
                    "tier_name": "Tactical",
                    "is_ultimate": False,
                    "description": "Innate anomalous field ability.",
                })
            continue
        tier_num = int(sp.get("tier", 3) or 3)
        is_ult = bool(sp.get("is_ultimate") or tier_num == 1 or "ultimate" in str(sp.get("name", "")).lower())
        raw_mp = sp.get("mp_cost", 0 if is_ult else 8)
        details.append({
            "id": str(sp.get("id") or item),
            "name": str(sp.get("name") or item),
            "emoji": str(sp.get("emoji") or ("🌟" if is_ult else "⚡")),
            "mp_cost": int(raw_mp) if raw_mp is not None else (0 if is_ult else 8),
            "pip_cost": int(sp.get("pip_cost", 3 if is_ult else 0) or 0),
            "slot_tier": str(sp.get("slot_tier") or ("ultimate" if is_ult else "tactical")),
            "tier": tier_num,
            "tier_name": "Signature Ultimate" if is_ult else str(sp.get("tier_name") or "Tactical"),
            "discipline": str(sp.get("discipline") or "attack"),
            "target_type": str(sp.get("target_type") or "single"),
            "is_ultimate": is_ult,
            "description": str(sp.get("description") or ""),
        })
    return details


def format_anomalous_tag_label(tag: str | None) -> str:
    """Return the canonical display label for an Anomalous Incursions NPC tag."""
    key = str(tag or "").strip().lower()
    key = _TAG_ALIASES.get(key, key)
    if key == TAG_SPECIAL_AGENT:
        return "Awakened"
    if key == TAG_FOLKLORE_LOCAL:
        return "Spirit Resident"
    if key == TAG_FOLKLORE_VILLAGER:
        return "Folklore Spirit"
    if key == TAG_ANOMALY_ENTITY:
        return "Anomaly"
    return "Unawakened"


def hydrate_anomalous_npc_profile(
    entity: Dict[str, Any],
    session_id: int = 0,
    scen_key: str = "anomalous_incursions",
    player_level: int = 1,
    is_party_companion: bool = False,
    *,
    read_only: bool = False,
    preloaded_agent_roster: Optional[List[Dict[str, Any]]] = None,
    preloaded_session: Optional[Dict[str, Any]] = None,
    contact_record: Any = _UNSET,
    lore_record: Any = _UNSET,
) -> Dict[str, Any]:
    """
    Produces a complete normalized profile for any NPC in Anomalous Incursions,
    whether a pre-seeded Special Agent, an emergent Special Agent, or a Civilian.
    """
    name = str(entity.get("name") or entity.get("title") or "Unknown").strip()
    basic = _extract_basic_info(entity)
    tag = classify_anomalous_npc_tag(
        entity,
        session_id=session_id,
        scen_key=scen_key,
        contact_record=contact_record,
        lore_record=lore_record,
        read_only=read_only,
        preloaded_agent_roster=preloaded_agent_roster,
        preloaded_session=preloaded_session,
    )
    role_text = str(
        entity.get("role")
        or entity.get("occupation")
        or basic.get("role")
        or basic.get("occupation")
        or ""
    ).strip()

    w_seed = db.get_session_world_seed(session_id, session=preloaded_session) if session_id else 0
    npc_id_val = str(entity.get("npc_id") or name or "").strip().lower().replace(" ", "_")
    race_val = str(entity.get("race") or basic.get("race") or "human").strip() or "human"
    age_val = str(entity.get("age_group") or basic.get("age_group") or "").strip()
    cached_ip = basic.get("intrinsic_profile") if isinstance(basic.get("intrinsic_profile"), dict) else None
    traits_val = list(entity.get("traits") or entity.get("unlocked_traits") or basic.get("traits") or ())

    if tag == TAG_FOLKLORE_LOCAL:
        fl_stats = compute_civilian_combat_stats(
            role_text=role_text,
            seed_str=f"{session_id}:{name.lower()}",
            world_seed=w_seed,
            npc_id=npc_id_val,
            race=race_val,
            age_group=age_val,
            traits=traits_val,
            override_intrinsic_profile=cached_ip,
        )
        return {
            "anomalous_npc_tag": TAG_FOLKLORE_LOCAL,
            "anomalous_tag_label": format_anomalous_tag_label(TAG_FOLKLORE_LOCAL),
            "is_special_agent": False,
            "is_folklore_villager": False,
            "is_folklore_local": True,
            "can_recruit_companion": False,
            "agent_tier": 0,
            "rank_title": role_text or format_anomalous_tag_label(TAG_FOLKLORE_LOCAL),
            "agent_class": "",
            "faction_id": "",
            "faction_name": "",
            "innate_abilities": [],
            "innate_ability_details": [],
            **fl_stats,
        }

    if tag == TAG_FOLKLORE_VILLAGER:
        from mechanics.characters.rosters.folklore_roster import get_folklore_villager_spec, is_myobu_fox_race
        fk_spec = (
            get_folklore_villager_spec(
                session_id,
                name,
                session=preloaded_session,
                persist_db=False,
                read_only=read_only,
            )
            if (session_id and name)
            else None
        ) or {}
        fk_tier = int(entity.get("agent_tier") or basic.get("agent_tier") or fk_spec.get("agent_tier") or 3)
        fk_village = str(
            entity.get("folklore_village")
            or basic.get("folklore_village")
            or fk_spec.get("folklore_village")
            or ("kitsune" if "kitsune" in str(entity.get("race") or basic.get("race") or "").lower() else "bunian")
        ).strip().lower()
        fk_race = str(entity.get("race") or basic.get("race") or fk_spec.get("race") or "").strip().lower()
        fk_role = str(role_text or fk_spec.get("role") or "Folklore Guardian")
        fk_rank = str(entity.get("rank_title") or basic.get("rank_title") or fk_spec.get("rank_title") or fk_role)
        fk_abils = list(entity.get("innate_abilities") or basic.get("innate_abilities") or fk_spec.get("innate_abilities") or [])
        fk_stats = dict(entity.get("stats") or basic.get("stats") or fk_spec.get("stats") or {"STR": 16, "PER": 18, "END": 16, "CHA": 18, "INT": 18, "AGI": 19, "LUK": 16})
        fk_hp = int(entity.get("max_hp") or (70 + fk_tier * 25))
        fk_mp = int(entity.get("max_mp") or (50 + fk_tier * 20))
        fk_is_fox = is_myobu_fox_race(fk_race)
        fk_attr = "fire" if (fk_is_fox or fk_village == "kitsune") else "aether"
        if fk_is_fox:
            fk_weapon = {
                "name": "Sacred Kitsunebi Fangs & Claws",
                "damage_dice": "2d8",
                "damage_type": "fire",
                "atk_bonus": 6 + fk_tier * 3,
                "matk_bonus": 8 + fk_tier * 3,
                "is_mana_infused": True,
                "mundane_weapon": False,
            }
        elif fk_village == "kitsune":
            fk_weapon = {
                "name": "Inari Kagura Spirit-Fan & Ofuda",
                "damage_dice": "2d8",
                "damage_type": "fire",
                "atk_bonus": 6 + fk_tier * 3,
                "matk_bonus": 8 + fk_tier * 3,
                "is_mana_infused": True,
                "mundane_weapon": False,
            }
        else:
            fk_weapon = {
                "name": "Kayangan Pamor Keris",
                "damage_dice": "2d8",
                "damage_type": "aether",
                "atk_bonus": 6 + fk_tier * 3,
                "matk_bonus": 8 + fk_tier * 3,
                "is_mana_infused": True,
                "mundane_weapon": False,
            }
        return {
            "anomalous_npc_tag": TAG_FOLKLORE_VILLAGER,
            "anomalous_tag_label": "Folklore Spirit",
            "is_special_agent": False,
            "is_folklore_villager": True,
            "is_beast_companion": fk_is_fox,
            "folklore_village": fk_village,
            "can_recruit_companion": True,
            "agent_tier": fk_tier,
            "attribute": fk_attr,
            "rank_title": fk_rank,
            "agent_class": fk_role,
            "faction_id": "kitsune_enclave" if fk_village == "kitsune" else "bunian_enclave",
            "faction_name": "Sato-no-Inari Kitsune Enclave" if fk_village == "kitsune" else "Kampung Kayangan Bunian",
            "innate_abilities": fk_abils,
            "innate_ability_details": format_innate_ability_details(fk_abils),
            "hp": fk_hp,
            "max_hp": fk_hp,
            "mp": fk_mp,
            "max_mp": fk_mp,
            "level": max(int(player_level or 1), fk_tier),
            "stats": fk_stats,
            "weapon_profile": fk_weapon,
        }

    if tag == TAG_SPECIAL_AGENT:
        sp_agent = None
        if name:
            if preloaded_agent_roster is not None:
                try:
                    from mechanics.characters.rosters.agent_roster import match_special_agent_in_roster
                    sp_agent = match_special_agent_in_roster(preloaded_agent_roster, name)
                except Exception:
                    sp_agent = None
            elif session_id and not read_only:
                try:
                    from mechanics.characters.rosters.agent_roster import find_special_agent_by_name
                    sp_agent = find_special_agent_by_name(session_id, name, scen_key=scen_key)
                except Exception:
                    sp_agent = None

        seed_val = _stable_hash(f"{session_id}:{name.lower()}")
        inf_fid, inf_fname, inf_cls, inf_tier = _infer_emergent_agent_faction_and_class(
            f"{role_text} {basic.get('description', '')} {entity.get('description', '')}",
            seed_val,
        )

        faction_id = str(
            (sp_agent or {}).get("faction_id")
            or entity.get("faction_id")
            or basic.get("faction_id")
            or inf_fid
        ).strip()
        faction_name = str(
            (sp_agent or {}).get("faction_name")
            or entity.get("faction_name")
            or basic.get("faction")
            or inf_fname
        ).strip()
        agent_tier = int(
            (sp_agent or {}).get("agent_tier")
            or entity.get("agent_tier")
            or basic.get("agent_tier")
            or inf_tier
        )
        agent_class = str(
            (sp_agent or {}).get("agent_class")
            or entity.get("agent_class")
            or basic.get("agent_class")
            or inf_cls
        ).strip()
        rank_title = str(
            (sp_agent or {}).get("rank_title")
            or entity.get("rank_title")
            or basic.get("rank_title")
            or ("Independent Hunter" if faction_id == "freelancer" else f"Tier {agent_tier} Operative")
        ).strip()

        from mechanics.magic.spells.awakened_kits import (
            build_awakened_kit_ids,
            derive_default_3axis,
            normalize_anomalous_attribute,
        )
        def_attr, def_arch, def_med = derive_default_3axis(
            char_class=f"{agent_class} {role_text}",
            faction_id=faction_id,
            seed=f"{session_id}:{name.lower()}",
        )
        raw_attr = (sp_agent or {}).get("attribute") or entity.get("attribute") or basic.get("attribute") or def_attr
        attribute = normalize_anomalous_attribute(raw_attr, fallback=def_attr)
        combat_archetype = str(
            (sp_agent or {}).get("combat_archetype")
            or entity.get("combat_archetype")
            or basic.get("combat_archetype")
            or def_arch
        ).strip().lower()
        ability_medium = str(
            (sp_agent or {}).get("ability_medium")
            or entity.get("ability_medium")
            or basic.get("ability_medium")
            or def_med
        ).strip().lower()

        innate_abilities = list(
            (sp_agent or {}).get("innate_abilities")
            or entity.get("innate_abilities")
            or basic.get("innate_abilities")
            or []
        )
        if not innate_abilities:
            innate_abilities = build_awakened_kit_ids(attribute, combat_archetype, ability_medium)

        pact_id = str((sp_agent or {}).get("pact_id") or entity.get("pact_id") or basic.get("pact_id") or "").strip()
        pact_name = str((sp_agent or {}).get("pact_name") or entity.get("pact_name") or basic.get("pact_name") or "").strip()
        pact_tier = int((sp_agent or {}).get("pact_tier") or entity.get("pact_tier") or basic.get("pact_tier") or 0)
        pact_spell_id = str((sp_agent or {}).get("pact_spell_id") or entity.get("pact_spell_id") or basic.get("pact_spell_id") or "").strip()
        pact_tell = str((sp_agent or {}).get("pact_tell") or entity.get("pact_tell") or basic.get("pact_tell") or "").strip()
        pact_ability_details = format_innate_ability_details([pact_spell_id]) if pact_spell_id else []

        sa_cached_ip = (
            cached_ip
            if (isinstance(cached_ip, dict) and str(cached_ip.get("role_tier") or "").strip().lower() == "special_agent")
            else None
        )
        combat_stats = compute_special_agent_combat_stats(
            agent_tier=agent_tier,
            player_level=player_level,
            agent_class=agent_class,
            faction_id=faction_id,
            is_party_companion=is_party_companion,
            seed_str=f"{session_id}:{name.lower()}",
            world_seed=w_seed,
            npc_id=npc_id_val,
            race=race_val,
            age_group=age_val,
            traits=traits_val,
            override_intrinsic_profile=sa_cached_ip,
        )
        return {
            "anomalous_npc_tag": TAG_SPECIAL_AGENT,
            "anomalous_tag_label": "Awakened",
            "is_special_agent": True,
            "can_recruit_companion": True,
            "agent_tier": agent_tier,
            "rank_title": rank_title,
            "agent_class": agent_class,
            "faction_id": faction_id,
            "faction_name": faction_name,
            "attribute": attribute,
            "combat_archetype": combat_archetype,
            "ability_medium": ability_medium,
            "has_entity_contract": bool(pact_id),
            "pact_id": pact_id,
            "pact_name": pact_name,
            "pact_tier": pact_tier,
            "pact_spell_id": pact_spell_id,
            "pact_tell": pact_tell,
            "pact_ability_detail": pact_ability_details[0] if pact_ability_details else None,
            "innate_abilities": innate_abilities,
            "innate_ability_details": format_innate_ability_details(innate_abilities),
            **combat_stats,
        }

    # Civilian Branch
    civ_stats = compute_civilian_combat_stats(
        role_text=role_text,
        seed_str=f"{session_id}:{name.lower()}",
        world_seed=w_seed,
        npc_id=npc_id_val,
        race=race_val,
        age_group=age_val,
        traits=traits_val,
        override_intrinsic_profile=cached_ip,
    )
    return {
        "anomalous_npc_tag": TAG_CIVILIAN,
        "anomalous_tag_label": "Unawakened",
        "is_special_agent": False,
        "can_recruit_companion": False,
        "agent_tier": 0,
        "rank_title": role_text or "Unawakened",
        "agent_class": "",
        "faction_id": "",
        "faction_name": "",
        "innate_abilities": [],
        "innate_ability_details": [],
        **civ_stats,
    }


def is_supernatural_anomalous_entity(target: Dict[str, Any]) -> bool:
    """
    Returns True if a combatant is a supernatural Anomalous Entity (rather than a human
    Civilian, Special Agent, or mundane/humanoid faction operative). Used for:
    1. Civilian mundane weapon Unawakened damage reduction (lack of mana infusion).
    2. Civilian permadeath trigger when slain by a hostile Anomalous Entity.
    """
    if not isinstance(target, dict):
        return False
    basic = _extract_basic_info(target)
    t_tag = str(target.get("anomalous_npc_tag") or basic.get("anomalous_npc_tag") or "").strip().lower()
    if (
        t_tag in (TAG_CIVILIAN, TAG_SPECIAL_AGENT, TAG_FOLKLORE_VILLAGER, TAG_FOLKLORE_LOCAL)
        or bool(target.get("is_human_npc"))
        or bool(target.get("is_human_operative"))
        or bool(basic.get("is_human_operative"))
        or bool(target.get("is_folklore_villager"))
        or bool(basic.get("is_folklore_villager"))
        or bool(target.get("is_folklore_local"))
        or bool(basic.get("is_folklore_local"))
    ):
        return False
    try:
        from mechanics.characters.rosters.folklore_roster import npc_is_folklore_villager
        if npc_is_folklore_villager(target):
            return False
    except Exception:
        pass
    if (
        bool(target.get("anomaly_blueprint"))
        or bool(target.get("is_supernatural_anomaly"))
        or bool(target.get("is_anomalous_entity"))
        or bool(target.get("incursion_id"))
        or bool(target.get("category_tag"))
        or bool(target.get("requires_non_lethal_subdue"))
    ):
        return True

    cats: set[str] = set()
    for key in ("category", "categories", "enemy_type"):
        raw_val = target.get(key)
        if isinstance(raw_val, str):
            tok = raw_val.strip().lower()
            if tok:
                cats.add(tok)
        elif isinstance(raw_val, (list, tuple, set, frozenset)):
            for item in raw_val:
                tok = str(item or "").strip().lower()
                if tok:
                    cats.add(tok)

    if any(
        c in (
            "anomaly",
            "anomalous",
            "aberration",
            "spirit",
            "phantom",
            "wraith",
            "spectral_echo",
            "cognitohazard",
            "spatial_warp",
            "bio_aberration",
            "cursed_relic",
        )
        for c in cats
    ):
        return True

    physiology = target.get("physiology") if isinstance(target.get("physiology"), dict) else {}
    lineage = str(physiology.get("lineage") or target.get("lineage") or "").strip().lower()
    essence = str(physiology.get("essence") or target.get("essence") or "").strip().lower()

    if lineage in ("spirit", "aberration", "demon", "fae", "undead", "void", "anomaly", "eldritch", "spectral"):
        return True
    if essence in ("ethereal", "anomalous", "eldritch", "void", "spectral"):
        return True

    name_low = str(target.get("name") or "").lower()
    arch_low = str(target.get("archetype") or "").lower()
    human_words = (
        "thug", "guard", "police", "cop", "officer", "agent", "operative", "mercenary",
        "bandit", "bouncer", "cultist", "fanatic", "enforcer", "grunt", "citizen", "civilian",
        "assassin", "scribe", "netrunner", "exorcist", "smuggler", "zealot", "contractor",
        "arsonist", "gang", "raider", "sniper", "soldier",
    )
    human_essences = ("biological", "mundane", "technological", "cybernetic", "")
    is_humanoid_cat = ("humanoid" in cats) or (lineage in ("humanoid", "cyborg", "human"))
    if is_humanoid_cat and essence in human_essences:
        return False
    if lineage in ("humanoid", "human") and any(w in name_low or w in arch_low for w in human_words):
        return False
    if any(w in name_low for w in ("street thug", "security guard", "police officer", "syndicate grunt")):
        return False
    if ("humanoid" in cats or not cats) and essence in human_essences and any(w in name_low or w in arch_low for w in human_words):
        return False

    return True


def is_civilian_forced_to_fight_as_ally(npc: Dict[str, Any], session: Optional[Dict[str, Any]] = None) -> bool:
    """
    Determines whether a friendly/neutral Civilian present in `current_npcs` fights alongside
    the player during combat (as a temporary non-party scene ally) vs. taking cover off-stage:
    - Armed mundane personnel (police, security guards, bodyguards, thugs) fight.
    - Explicitly cornered / forced civilians or active dialogue partners caught directly
      in an ambush fight in self-defense.
    - Unarmed background bystanders take cover unless targeted.
    """
    if not isinstance(npc, dict):
        return False
    basic = _extract_basic_info(npc)
    if basic.get("deceased") or npc.get("deceased") or npc.get("is_dead"):
        return False
    if npc.get("forced_to_fight") or npc.get("cornered"):
        return True

    role_text = str(npc.get("role") or npc.get("occupation") or basic.get("role") or basic.get("occupation") or "")
    weapon = npc.get("weapon_profile") or resolve_civilian_weapon_profile(role_text, seed_str=str(npc.get("name") or ""))
    if weapon.get("is_armed_role"):
        return True

    # If the player was actively conversing with this contact right when an ambush/incursion erupted, they are cornered with the player
    if isinstance(session, dict):
        dps: set[str] = set()
        for dp_key in ("dialogue_partner", "active_dialogue_partner", "dialogue_partners"):
            raw_dp = session.get(dp_key)
            if isinstance(raw_dp, str) and raw_dp.strip():
                for part in raw_dp.split(","):
                    if part.strip():
                        dps.add(part.strip().lower())
            elif isinstance(raw_dp, list):
                for part in raw_dp:
                    if part and str(part).strip():
                        dps.add(str(part).strip().lower())
        try:
            from game_engine.npcs import get_session_dialogue_partners
            for p in (get_session_dialogue_partners(session) or []):
                if p and str(p).strip():
                    dps.add(str(p).strip().lower())
        except Exception:
            pass
        n_name = str(npc.get("name") or "").strip().lower()
        if n_name and n_name in dps:
            return True
    return False


def build_anomalous_human_combatant_enemy(
    entity: Dict[str, Any],
    session_id: int = 0,
    scen_key: str = "anomalous_incursions",
) -> Dict[str, Any]:
    """
    Hydrates a hostile human NPC (either a provoked/hostile Civilian or a rival Special Agent)
    into a deterministic combat enemy statblock for `nearby_enemies`.
    """
    prof = hydrate_anomalous_npc_profile(
        entity,
        session_id=session_id,
        scen_key=scen_key,
        player_level=1,
        is_party_companion=False,
    )
    name = str(entity.get("name") or "Hostile Individual").strip()
    tag = prof["anomalous_npc_tag"]
    weapon = prof["weapon_profile"]

    if tag in (TAG_SPECIAL_AGENT, TAG_FOLKLORE_VILLAGER):
        tier = int(prof.get("agent_tier", 2) or 2)
        return {
            "name": name,
            "archetype": prof.get("agent_class") or ("Folklore Guardian" if tag == TAG_FOLKLORE_VILLAGER else "Special Agent"),
            "level": prof["level"],
            "tier_rank": max(2, min(5, tier)),
            "hp": prof["hp"],
            "max_hp": prof["max_hp"],
            "mp": prof["mp"],
            "max_mp": prof["max_mp"],
            "stats": prof["stats"],
            "anomalous_npc_tag": tag,
            "is_special_agent": tag == TAG_SPECIAL_AGENT,
            "is_folklore_villager": tag == TAG_FOLKLORE_VILLAGER,
            "is_human_npc": True,
            "agent_tier": tier,
            "agent_class": prof.get("agent_class", "Special Agent"),
            "faction_id": prof.get("faction_id", ""),
            "faction_name": prof.get("faction_name", ""),
            "has_entity_contract": prof.get("has_entity_contract", False),
            "pact_id": prof.get("pact_id", ""),
            "pact_name": prof.get("pact_name", ""),
            "pact_tier": prof.get("pact_tier", 0),
            "pact_spell_id": prof.get("pact_spell_id", ""),
            "pact_tell": prof.get("pact_tell", ""),
            "innate_abilities": prof.get("innate_abilities", []),
            "weapon_profile": weapon,
            "intent": f"Channeling anomalous resonance through {weapon['name']}",
            "status_effects": list(entity.get("status_effects") or []),
            "weaknesses": [],
            "resistances": ["magical"] if tier >= 3 else [],
            "immunities": [],
            "affixes": [],
        }

    _fallback_civ_hp = derive_hp(1, int(prof.get("level") or 1))
    return {
        "name": name,
        "archetype": "Unawakened Combatant",
        "level": int(prof.get("level") or 1),
        "tier_rank": 1,
        "hp": int(prof.get("hp") or _fallback_civ_hp),
        "max_hp": int(prof.get("max_hp") or _fallback_civ_hp),
        "mp": 0,
        "max_mp": 0,
        "stats": prof["stats"],
        "anomalous_npc_tag": TAG_CIVILIAN,
        "is_special_agent": False,
        "is_human_npc": True,
        "innate_abilities": [],
        "weapon_profile": weapon,
        "armor_profile": dict(prof.get("armor_profile") or {"base_dt": 2, "base_magic_dt": 2, "armor_class": "Unarmored"}),
        "intent": f"Brandishing {weapon['name']} in mundane combat",
        "status_effects": list(entity.get("status_effects") or []),
        "weaknesses": [],
        "resistances": [],
        "immunities": [],
        "affixes": [],
    }


def apply_civilian_permadeath(
    session_id: int,
    session: Optional[Dict[str, Any]],
    npc_name: Any,
    killer_name: str = "anomalous entity",
    defer_db: bool = False,
) -> Dict[str, Any]:
    """
    Executes permanent death for a friendly Civilian slain by a hostile Anomalous Entity
    (due to lacking a mana barrier):
    1. Marks `deceased: True` and `status_effects: ["Deceased"]` in `contacts` (preserving memorial record).
    2. Updates `lorebook` (`person`) status/description with permanent death record.
    3. Removes the slain Civilian from `session["current_npcs"]` and `db.update_session_npcs`.
    When `defer_db=True`, database commits are deferred until turn outcome application succeeds.
    """
    if isinstance(npc_name, dict):
        if classify_anomalous_npc_tag(npc_name, session_id=session_id) == TAG_SPECIAL_AGENT:
            return {"deceased": False, "permadeath": False}
        clean_name = str(npc_name.get("name") or "").strip()
    else:
        clean_name = str(npc_name or "").strip()
        if clean_name and classify_anomalous_npc_tag(clean_name, session_id=session_id) == TAG_SPECIAL_AGENT:
            return {"deceased": False, "permadeath": False}
    if not clean_name:
        return {"deceased": False, "permadeath": False}

    if session_id and not defer_db:
        try:
            with db.get_conn() as conn:
                rows = conn.execute(
                    "SELECT id, basic_info_json FROM contacts WHERE session_id=? AND LOWER(name)=LOWER(?)",
                    (session_id, clean_name),
                ).fetchall()
                for r in rows:
                    try:
                        b_info = json.loads(r["basic_info_json"] or "{}")
                    except Exception:
                        b_info = {}
                    if not isinstance(b_info, dict):
                        b_info = {}
                    b_info["anomalous_npc_tag"] = TAG_CIVILIAN
                    b_info["deceased"] = True
                    b_info["cause_of_death"] = f"Slain by {killer_name} (unprotected civilian — no mana barrier)"
                    b_info["status_effects"] = ["Deceased"]
                    conn.execute(
                        "UPDATE contacts SET basic_info_json=? WHERE id=?",
                        (json.dumps(b_info), r["id"]),
                    )
        except Exception:
            pass

        try:
            lore_ent = db.get_lorebook_entity(session_id, clean_name)
            prev_desc = str((lore_ent or {}).get("description") or "Civilian resident.").strip()
            death_note = f" [DECEASED: Slain by {killer_name} during an anomaly breach.]"
            if "[DECEASED:" not in prev_desc:
                prev_desc = f"{prev_desc}{death_note}"
            db.upsert_lorebook_entity(
                session_id=session_id,
                entity_type="person",
                name=clean_name,
                description=prev_desc,
                disposition="dead",
                status="deceased",
            )
        except Exception:
            pass

        try:
            cur_day_pd = int((session or {}).get("current_day") or (db.get_session_time(session_id)[0] if session_id else 1) or 1)
            cur_turn_pd = max(1, int((session or {}).get("turn_count") or 1))
            db.mark_world_roster_staff_status(session_id, clean_name, "dead", day_changed=cur_day_pd, turn_number=cur_turn_pd)
            from mechanics.social.factions.factions_engine import reconcile_faction_officer_binding
            reconcile_faction_officer_binding(
                session_id,
                npc_id=clean_name,
                event="casualty",
                current_day=cur_day_pd,
                turn_number=cur_turn_pd,
            )
        except Exception:
            pass

    if isinstance(session, dict):
        curr = session.get("current_npcs") or []
        filtered = [
            n for n in curr
            if (str(n.get("name") or "") if isinstance(n, dict) else str(n)).strip().lower() != clean_name.lower()
        ]
        session["current_npcs"] = filtered
        if "party_npcs" in session and isinstance(session["party_npcs"], list):
            session["party_npcs"] = [
                n for n in session["party_npcs"]
                if (str(n.get("name") or "") if isinstance(n, dict) else str(n)).strip().lower() != clean_name.lower()
            ]
        if session_id and not defer_db:
            try:
                db.update_session_npcs(session_id, filtered)
            except Exception:
                pass

    return {
        "deceased": True,
        "npc_name": clean_name,
        "killer_name": killer_name,
    }


def apply_breach_civilian_round_rules(
    session: Optional[Dict[str, Any]],
    scen_key: str,
    stage_info: Optional[Dict[str, Any]] = None,
) -> Tuple[int, List[str]]:
    """
    Round-1 Civilian Breach Stakes & Round-2+ Scatter rule for Anomalous combat:
    - Round 1: Retains present un-pinned TAG_CIVILIAN bystanders with `civilian_in_danger=True`.
    - Round 2+: Scatters un-pinned/un-rescued bystanders off-stage to perimeter safety.
    """
    if not isinstance(session, dict) or not scenario_data.is_anomalous_incursions_scenario(scen_key or ""):
        return 0, []
    hostiles = [e for e in (session.get("nearby_enemies") or []) if isinstance(e, dict) and int(e.get("hp", 1) or 0) > 0]
    if not hostiles and not session.get("in_combat"):
        session["_anomalous_breach_combat_round"] = 0
        return 0, []

    breach_round = int(session.get("_anomalous_breach_combat_round") or 0) + 1
    session["_anomalous_breach_combat_round"] = breach_round

    sess_id = int(session.get("id") or 0) or None
    party_lows = {
        str(p.get("name") or "").strip().lower()
        for p in (session.get("party_npcs") or [])
        if isinstance(p, dict) and p.get("name")
    }
    stage_list = (
        list(stage_info["stage_npcs"])
        if isinstance(stage_info, dict) and isinstance(stage_info.get("stage_npcs"), list)
        else list(session.get("current_npcs") or [])
    )

    unpinned_civs: list[dict[str, Any]] = []
    scatter_names_low: set[str] = set()
    for npc in stage_list:
        if not isinstance(npc, dict) or not npc.get("name"):
            continue
        nm = str(npc["name"]).strip()
        if nm.lower() in party_lows or int(npc.get("presence_tier") or 5) in (1, 3):
            continue
        if npc.get("pinned_in_combat") or npc.get("is_quest_target"):
            continue
        if classify_anomalous_npc_tag(npc, session_id=sess_id, preloaded_session=session, read_only=True) != TAG_CIVILIAN:
            continue
        if is_civilian_forced_to_fight_as_ally(npc, session):
            continue
        unpinned_civs.append(npc)
        scatter_names_low.add(nm.lower())

    if not unpinned_civs:
        return breach_round, []

    civ_names = ", ".join(str(c["name"]) for c in unpinned_civs[:4])
    if breach_round == 1:
        for civ in unpinned_civs:
            civ["civilian_in_danger"] = True
            se = list(civ.get("status_effects") or [])
            if "In Danger" not in se:
                se.append("In Danger")
            civ["status_effects"] = se
        if isinstance(stage_info, dict) and isinstance(stage_info.get("stage_npcs"), list):
            stage_info["stage_npcs"] = stage_list
        session["current_npcs"] = stage_list
        return breach_round, [
            f"[CIVILIAN BREACH STAKES — ROUND 1]: Unprotected civilian(s) ({civ_names}) are caught near the breach! "
            f"Shield, cover, or evacuate them immediately before hostiles strike or they panic and bolt."
        ]

    kept = [
        n for n in stage_list
        if not (isinstance(n, dict) and str(n.get("name") or "").strip().lower() in scatter_names_low)
    ]
    if isinstance(stage_info, dict) and isinstance(stage_info.get("stage_npcs"), list):
        stage_info["stage_npcs"] = kept
    if isinstance(session.get("pre_turn_stage_npcs"), list):
        session["pre_turn_stage_npcs"] = [
            n for n in session["pre_turn_stage_npcs"]
            if not (isinstance(n, dict) and str(n.get("name") or "").strip().lower() in scatter_names_low)
        ]
    session["current_npcs"] = kept
    return breach_round, [
        f"[CIVILIAN BREACH SCATTER — ROUND {breach_round}]: Panicked bystander(s) ({civ_names}) scramble "
        f"behind perimeter cover, clearing the active combat floor."
    ]


def resolve_anomalous_ally_combat_action(
    comp: Dict[str, Any],
    living_enemies: List[Dict[str, Any]],
    living_allies: List[Dict[str, Any]],
    current_npcs: List[Dict[str, Any]],
    apply_damage_fn: Any,
    combat_log: List[str],
    rng: Optional[random.Random] = None,
) -> None:
    """
    Executes a Phase 2 combat action for an Anomalous Incursions ally:
    - `special_agent`: Actively spends MP to cast tactical abilities (heals, wards, debuffs,
      shikigami summons, elemental strikes) and their Signature Ultimate, or falls back to
      their mana-infused faction weapon.
    - `civilian`: Uses strictly their role-based mundane/improvised weapon (0 MP, no abilities),
      dealing normal damage to humans and reduced chip damage (0.45x) against supernatural Anomalous Entities.
    """
    if not living_enemies:
        return
    r = rng or random
    comp_name = str(comp.get("name") or "Ally")
    tag = str(
        comp.get("anomalous_npc_tag")
        or (
            TAG_FOLKLORE_VILLAGER
            if comp.get("is_folklore_villager")
            else (TAG_SPECIAL_AGENT if comp.get("is_special_agent") else TAG_CIVILIAN)
        )
    ).lower()
    comp_stats = comp.get("stats") if isinstance(comp.get("stats"), dict) else {}

    def _is_protected_capture(e_obj: Dict[str, Any]) -> bool:
        if not e_obj.get("requires_non_lethal_subdue"):
            return False
        if e_obj.get("is_breached") or int(e_obj.get("hp", 100) or 0) <= 1:
            return True
        sub_pct = float(e_obj.get("subdue_threshold_pct") or 0.35)
        return (int(e_obj.get("hp", 100) or 0) / max(1, int(e_obj.get("max_hp", 100) or 100))) <= sub_pct

    engageable_enemies = [e for e in living_enemies if int(e.get("hp", 0) or 0) > 0 and not _is_protected_capture(e)]

    # --- BRANCH A: CIVILIAN (Unified v5.0 Unawakened Combat Math in ally_turn.py) ---
    if tag == TAG_CIVILIAN:
        from mechanics.combat.ally_turn import resolve_civilian_unawakened_turn

        resolve_civilian_unawakened_turn(
            comp=comp,
            living_enemies=living_enemies,
            living_allies=living_allies,
            apply_damage_fn=apply_damage_fn,
            combat_log=combat_log,
            rng=rng,
        )
        return

    # --- BRANCH B: SPECIAL AGENT & FOLKLORE SPIRIT (MP-Driven Innate Abilities + Mana-Infused Weapon) ---
    from mechanics.magic.spells.registry import get_spell
    cur_mp = int(comp.get("mp", 0) or 0)
    agent_tier = max(1, int(comp.get("agent_tier", 1) or 1))
    raw_abilities = list(comp.get("innate_abilities") or [])
    ally_pact_sp_id = str(comp.get("pact_spell_id") or "").strip()
    if ally_pact_sp_id and ally_pact_sp_id not in raw_abilities:
        raw_abilities.append(ally_pact_sp_id)

    def _normalize_ally_ability_dict(sp_raw: Dict[str, Any]) -> Dict[str, Any]:
        norm = dict(sp_raw)
        ab_type = str(norm.get("type") or "").strip().lower()
        pwr = int(norm.get("power") or 0)
        if ab_type == "heal" and not norm.get("heal_amount"):
            norm["heal_amount"] = max(20, pwr)
            norm.setdefault("discipline", "heal")
            norm.setdefault("tier", 2)
            norm.setdefault("emoji", "💚")
        elif ab_type == "buff":
            norm.setdefault("discipline", "support")
            norm.setdefault("buff_pct", max(15, pwr))
            norm.setdefault("temp_hp_shield", max(14, pwr))
            norm.setdefault("tier", 2)
            norm.setdefault("emoji", "🛡️")
        elif ab_type == "debuff":
            norm.setdefault("discipline", "curse")
            norm.setdefault("tier", 2)
            norm.setdefault("emoji", "🧠")
        elif ab_type == "ultimate" or norm.get("is_ultimate"):
            norm["is_ultimate"] = True
            norm.setdefault("discipline", "attack")
            norm.setdefault("tier", 1)
            norm.setdefault("power_mult", round(max(2.2, pwr / 20.0), 2) if pwr > 0 else 2.6)
            norm.setdefault("emoji", "🌟")
        elif ab_type == "offensive":
            norm.setdefault("discipline", "attack")
            norm.setdefault("tier", 2)
            norm.setdefault("power_mult", round(max(1.2, pwr / 20.0), 2) if pwr > 0 else 1.4)
            norm.setdefault("emoji", "🦊" if comp.get("folklore_village") == "kitsune" else "✨")
        return norm

    resolved_spells = []
    for ab in raw_abilities:
        sp = get_spell(ab) if isinstance(ab, str) else (_normalize_ally_ability_dict(ab) if isinstance(ab, dict) else None)
        if isinstance(sp, dict):
            resolved_spells.append(sp)

    # 1. Check Emergency Heal if an ally is < 55% HP
    wounded_allies = [
        a for a in living_allies
        if a.get("hp", 0) > 0 and (a.get("hp", 100) / max(1, a.get("max_hp", 100))) < 0.55
    ]
    heal_spells = [s for s in resolved_spells if int(s.get("heal_amount", 0) or 0) > 0 and cur_mp >= int(s.get("mp_cost", 8))]
    if wounded_allies and heal_spells:
        sp = heal_spells[0]
        cost = int(sp.get("mp_cost", 8))
        comp["mp"] = max(0, cur_mp - cost)
        heal_target = min(wounded_allies, key=lambda a: a.get("hp", 100) / max(1, a.get("max_hp", 100)))
        heal_amt = int(sp.get("heal_amount", 28)) + agent_tier * 4
        t_max = int(heal_target.get("max_hp", 100))
        heal_target["hp"] = min(t_max, int(heal_target.get("hp", 1)) + heal_amt)
        combat_log.append(
            f"{sp.get('emoji', '💚')} **{comp_name}** cast **{sp['name']}** (-{cost} MP), restoring **+{heal_amt} HP** to **{heal_target.get('name', 'Ally')}**!"
        )
        return

    # Smart Capture Ceasefire: never strike protected <=35% HP / 1 HP / Breached non-lethal capture targets!
    if not engageable_enemies:
        support_spells = [
            s for s in resolved_spells
            if s.get("discipline") == "support" and not s.get("is_ultimate") and cur_mp >= int(s.get("mp_cost", 8))
        ]
        if support_spells:
            sp = support_spells[0]
            cost = int(sp.get("mp_cost", 8))
            comp["mp"] = max(0, cur_mp - cost)
            for ally in living_allies:
                if ally.get("hp", 0) > 0:
                    ally["temp_hp"] = max(int(ally.get("temp_hp", 0) or 0), int(sp.get("temp_hp_shield", 16) or 16))
            combat_log.append(
                f"🛡️ **{comp_name}** holds fire on the weakened capture target and casts **{sp['name']}** (-{cost} MP) to fortify the squad!"
            )
        else:
            held_name = living_enemies[0].get("name", "the specimen")
            comp["temp_hp"] = max(int(comp.get("temp_hp", 0) or 0), 12)
            combat_log.append(
                f"🛡️ **{comp_name}** ceases lethal fire on **{held_name}** and maintains a containment guard perimeter!"
            )
        return

    from mechanics.combat.awakened_resonance import (
        apply_stability_and_break,
        compute_stability_shred,
    )
    from mechanics.magic.spells.awakened_kits import build_awakened_kit_ids, normalize_anomalous_attribute

    is_fk_ally = bool(tag == TAG_FOLKLORE_VILLAGER or comp.get("is_folklore_villager"))
    fk_default_attr = (
        "fire"
        if (is_fk_ally and (comp.get("is_beast_companion") or str(comp.get("folklore_village") or "").lower() == "kitsune"))
        else ("aether" if is_fk_ally else "physical")
    )
    comp_attr = normalize_anomalous_attribute(comp.get("attribute"), fallback=fk_default_attr)
    comp_arch = str(comp.get("combat_archetype") or "vanguard").strip().lower()
    comp_med = str(comp.get("ability_medium") or "direct_manifestation").strip().lower()
    if not resolved_spells:
        for ab_id in build_awakened_kit_ids(comp_attr, comp_arch, comp_med):
            sp_obj = get_spell(ab_id)
            if isinstance(sp_obj, dict):
                resolved_spells.append(sp_obj)

    def _pick_role_target(pool: List[Dict[str, Any]]) -> Dict[str, Any]:
        weak_matches = [
            e for e in pool
            if comp_attr in [normalize_anomalous_attribute(w) for w in (e.get("weaknesses") or [])]
        ]
        if weak_matches:
            return max(weak_matches, key=lambda e: int(e.get("stability", 0) or 0))
        if comp_arch == "breaker":
            return max(pool, key=lambda e: int(e.get("stability", 0) or 0))
        return max(pool, key=lambda e: int(e.get("hp", 0) or 0))

    # 2. Check Signature Ultimate (Tier 1 / is_ultimate, 1/combat, 0 MP on Awakened kits)
    ult_spells = [
        s for s in resolved_spells
        if (s.get("is_ultimate") or int(s.get("tier", 3) or 3) == 1 or "ultimate" in str(s.get("name", "")).lower())
        and cur_mp >= int(s.get("mp_cost", 0) if s.get("mp_cost") is not None else 28)
    ]
    high_threat = any(int(e.get("tier_rank", 2) or 2) >= 3 or int(e.get("hp", 0)) >= 110 for e in engageable_enemies)
    self_low = (comp.get("hp", 100) / max(1, comp.get("max_hp", 100))) <= 0.50
    if ult_spells and not comp.get("_used_ultimate_this_combat") and (high_threat or self_low):
        sp = ult_spells[0]
        raw_ucost = sp.get("mp_cost", 0)
        cost = int(raw_ucost) if raw_ucost is not None else 0
        comp["mp"] = max(0, cur_mp - cost)
        comp["_used_ultimate_this_combat"] = True
        p_mult = float(sp.get("power_mult", 3.0) or 3.0)
        int_stat = max(comp_stats.get("INT", 5), comp_stats.get("PER", 5), comp_stats.get("STR", 5))
        base_power = 18 + agent_tier * 6 + int_stat * 2
        targets = list(engageable_enemies) if sp.get("target_type") == "aoe" else [_pick_role_target(engageable_enemies)]
        total_dealt = 0
        hit_names = []
        for tm in targets:
            if tm.get("hp", 0) <= 0:
                continue
            dmg = max(18, min(tm.get("hp", 100), int(round(base_power * p_mult * (0.75 if len(targets) > 1 else 1.0)))))
            apply_damage_fn(tm, dmg)
            if tm.get("hp", 0) > 0 and int(tm.get("max_stability", 0) or 0) > 0:
                u_shred = compute_stability_shred(int(sp.get("stability_shred", 50) or 50), comp_attr, comp_arch, comp_attr, tm)
                apply_stability_and_break(tm, u_shred, comp_attr, base_power, combat_log)
            total_dealt += dmg
            hit_names.append(f"{tm['name']} ({dmg} dmg)")
            if sp.get("status_ailment"):
                tm.setdefault("status_effects", []).append(f"{sp['status_ailment']} [2 turns]")
        if "vampiric" in (sp.get("affixes") or []) and total_dealt > 0:
            leech = max(4, int(total_dealt * 0.25))
            comp["hp"] = min(comp.get("max_hp", 130), comp.get("hp", 1) + leech)
        combat_log.append(
            f"{sp.get('emoji', '🌟')} **{comp_name}** unleashed Signature Ultimate **{sp['name']}** (-{cost} MP) -> {', '.join(hit_names)}!"
        )
        return

    # 3. Tactical Ability Cast (Tier 2 / Tier 3 offensive, curse, ward, or summon)
    tactical_spells = [
        s for s in resolved_spells
        if int(s.get("tier", 3) or 3) > 1
        and int(s.get("heal_amount", 0) or 0) == 0
        and cur_mp >= int(s.get("mp_cost", 6))
    ]
    if tactical_spells and r.random() < 0.72:
        sp = r.choice(tactical_spells)
        cost = int(sp.get("mp_cost", 6))
        disc = str(sp.get("discipline") or "attack")
        if sp.get("is_pact_skill") and int(comp.get("hp", 20)) > 12:
            hp_toll = max(4, int(comp.get("max_hp", 130) * 0.08))
            comp["hp"] = max(1, int(comp.get("hp", 20)) - hp_toll)
            cost_note = f"-{hp_toll} HP, 0 MP"
        else:
            comp["mp"] = max(0, cur_mp - cost)
            cost_note = f"-{cost} MP"

        if disc == "summon":
            has_summon = any(n.get("is_summon") and n.get("summoner") == comp_name for n in current_npcs)
            if not has_summon:
                hound_hp = 35 + agent_tier * 10
                current_npcs.append({
                    "name": f"{comp_name.split()[0]}'s Shikigami Hound",
                    "role": "Shikigami Construct",
                    "archetype": "Stalker",
                    "level": max(1, agent_tier * 2),
                    "hp": hound_hp,
                    "max_hp": hound_hp,
                    "is_summon": True,
                    "summoner": comp_name,
                    "summon_duration": int(sp.get("summon_duration", 3) or 3),
                    "stats": {"STR": 4 + agent_tier, "AGI": 5 + agent_tier, "PER": 5, "END": 3, "INT": 3, "CHA": 1, "LUK": 4},
                })
                combat_log.append(
                    f"{sp.get('emoji', '🐺')} **{comp_name}** cast **{sp['name']}** (-{cost} MP), conjuring a Shikigami Hound into the fray!"
                )
                return

        if disc == "support" and sp.get("buff_pct"):
            for ally in living_allies:
                if ally.get("hp", 0) > 0:
                    ally["temp_hp"] = max(int(ally.get("temp_hp", 0) or 0), 10 + agent_tier * 4)
            combat_log.append(
                f"{sp.get('emoji', '🛡️')} **{comp_name}** deployed **{sp['name']}** (-{cost} MP), projecting a protective containment ward over the party!"
            )
            return

        if disc == "curse":
            target_m = _pick_role_target(engageable_enemies)
            eff = "Weakened [-20% ATK] [2 turns]"
            if eff not in (target_m.get("status_effects") or []):
                target_m.setdefault("status_effects", []).append(eff)
            chip = max(6, min(target_m.get("hp", 100), 8 + agent_tier * 3))
            apply_damage_fn(target_m, chip)
            combat_log.append(
                f"{sp.get('emoji', '🧠')} **{comp_name}** cast **{sp['name']}** (-{cost} MP) on **{target_m['name']}**: Dealt **{chip} damage** and suppressed its attack power!"
            )
            return

        # Offensive single/AoE spell
        p_mult = float(sp.get("power_mult", 1.35) or 1.35)
        int_stat = max(comp_stats.get("INT", 5), comp_stats.get("PER", 5), comp_stats.get("AGI", 5))
        base_power = 12 + agent_tier * 5 + int_stat * 2
        targets = list(engageable_enemies) if sp.get("target_type") == "aoe" else [_pick_role_target(engageable_enemies)]
        hit_parts = []
        total_dealt = 0
        for tm in targets:
            if tm.get("hp", 0) <= 0:
                continue
            dmg = max(10, min(tm.get("hp", 100), int(round(base_power * p_mult * (0.75 if len(targets) > 1 else 1.0)))))
            apply_damage_fn(tm, dmg)
            if tm.get("hp", 0) > 0 and int(tm.get("max_stability", 0) or 0) > 0:
                t_shred = compute_stability_shred(int(sp.get("stability_shred", 20) or 20), comp_attr, comp_arch, comp_attr, tm)
                apply_stability_and_break(tm, t_shred, comp_attr, base_power, combat_log)
            total_dealt += dmg
            hit_parts.append(f"**{tm['name']}** (**{dmg} damage**)")
            if sp.get("status_ailment"):
                tm.setdefault("status_effects", []).append(f"{sp['status_ailment']} [2 turns]")
        if "vampiric" in (sp.get("affixes") or []) and total_dealt > 0:
            comp["hp"] = min(comp.get("max_hp", 130), comp.get("hp", 1) + max(3, int(total_dealt * 0.25)))
        if hit_parts:
            combat_log.append(
                f"{sp.get('emoji', '⚡')} **{comp_name}** cast **{sp['name']}** ({cost_note}) -> {', '.join(hit_parts)}."
            )
            return

    # 4. Mana-Infused Faction / Folklore Spirit Weapon Fallback (when conserving or out of MP)
    target_m = _pick_role_target(engageable_enemies)
    weapon = comp.get("weapon_profile")
    if not weapon:
        if is_fk_ally:
            from mechanics.characters.rosters.folklore_roster_lifecycle import _build_folklore_weapon_profile
            weapon = _build_folklore_weapon_profile(
                str(comp.get("race") or ""),
                str(comp.get("folklore_village") or ""),
                agent_tier,
            )
        else:
            weapon = resolve_special_agent_weapon_profile(
                str(comp.get("faction_id") or ""),
                str(comp.get("agent_class") or ""),
                agent_tier,
            )
    from mechanics.enemies.taxonomy import is_incorporeal_combatant

    w_name = str(weapon.get("name") or "Resonance Weapon")
    is_target_incorp = is_incorporeal_combatant(target_m)
    if is_target_incorp and comp_attr == "physical":
        target_m["spotter_marked"] = True
        comp["temp_hp"] = max(int(comp.get("temp_hp", 0) or 0), 10)
        combat_log.append(
            f"🛡️ **{comp_name}**'s physical strike with **{w_name}** phases through non-corporeal **{target_m['name']}** (0 dmg) — shifts to projecting a **Resonance Containment Anchor** (+1 containment bonus)!"
        )
        return
    best_stat = max(["STR", "AGI", "INT", "PER"], key=lambda s: comp_stats.get(s, 5))
    stat_val = int(comp_stats.get(best_stat, 5))
    m_def = int((target_m.get("stats") or {}).get("END", 3) or 3)
    hit_chance = max(35, min(92, 62 + (stat_val - m_def) * 6))
    if r.randint(1, 100) <= hit_chance:
        dmg = max(10, min(target_m.get("hp", 100), r.randint(10, 18) + int(weapon.get("atk_bonus", 8)) + stat_val))
        apply_damage_fn(target_m, dmg)
        elem_tag = f" ({comp_attr.title()} Resonance)" if is_target_incorp else ""
        combat_log.append(
            f"⚔️ **{comp_name}** struck **{target_m['name']}** with **{w_name}**{elem_tag}: Dealt **{dmg} damage**."
        )
    else:
        combat_log.append(
            f"⚔️ **{comp_name}** attacked **{target_m['name']}** with **{w_name}**, but it was deflected."
        )


def resolve_hostile_special_agent_ability_modifier(
    enemy: Dict[str, Any],
    combat_log: List[str],
    rng: Optional[random.Random] = None,
) -> Optional[Dict[str, Any]]:
    """
    Allows a hostile Special Agent in `nearby_enemies` to spend MP on their innate abilities
    or Signature Ultimate during Phase 3 enemy counter-attacks.
    Returns an optional spell override dict `{"spell": sp, "damage_mult": float}` or heals/buffs directly.
    """
    if str(enemy.get("anomalous_npc_tag") or "").lower() != TAG_SPECIAL_AGENT:
        return None
    cur_mp = int(enemy.get("mp", 0) or 0)

    from mechanics.magic.spells.registry import get_spell
    r = rng or random
    resolved = []
    cand_abilities = list(enemy.get("innate_abilities") or [])
    enemy_pact_sp_id = str(enemy.get("pact_spell_id") or "").strip()
    if enemy_pact_sp_id and enemy_pact_sp_id not in cand_abilities:
        cand_abilities.append(enemy_pact_sp_id)
    for ab in cand_abilities:
        sp = get_spell(ab) if isinstance(ab, str) else (ab if isinstance(ab, dict) else None)
        if isinstance(sp, dict):
            raw_c = sp.get("mp_cost", 6)
            req_mp = int(raw_c) if raw_c is not None else 6
            if cur_mp >= req_mp:
                resolved.append(sp)
    if not resolved:
        return None

    hp_ratio = enemy.get("hp", 100) / max(1, enemy.get("max_hp", 100))
    # Emergency self-heal
    heals = [s for s in resolved if int(s.get("heal_amount", 0) or 0) > 0 and not s.get("is_ultimate")]
    if hp_ratio < 0.45 and heals and r.random() < 0.65:
        sp = heals[0]
        cost = int(sp.get("mp_cost", 8))
        enemy["mp"] = max(0, cur_mp - cost)
        heal_amt = int(sp.get("heal_amount", 28)) + int(enemy.get("agent_tier", 2)) * 4
        enemy["hp"] = min(enemy.get("max_hp", 150), enemy.get("hp", 1) + heal_amt)
        combat_log.append(
            f"{sp.get('emoji', '💚')} **{enemy['name']}** cast **{sp['name']}** (-{cost} MP), restoring **+{heal_amt} HP**!"
        )
        return {"skip_attack": True}

    # Signature Ultimate when wounded <= 55% HP (1/combat, 0 MP on Awakened kits)
    ults = [s for s in resolved if s.get("is_ultimate") or int(s.get("tier", 3) or 3) == 1]
    if hp_ratio <= 0.55 and ults and not enemy.get("_used_ultimate_this_combat"):
        sp = ults[0]
        raw_uc = sp.get("mp_cost", 0)
        cost = int(raw_uc) if raw_uc is not None else 0
        if sp.get("is_pact_skill") and int(enemy.get("hp", 20)) > 15:
            hp_toll = max(4, int(enemy.get("max_hp", 140) * 0.08))
            enemy["hp"] = max(1, int(enemy.get("hp", 20)) - hp_toll)
        else:
            enemy["mp"] = max(0, cur_mp - cost)
        enemy["_used_ultimate_this_combat"] = True
        return {"spell": sp, "damage_mult": 1.65, "is_ultimate": True, "cost": cost}

    # Tactical offensive ability (60% chance)
    attacks = [s for s in resolved if int(s.get("tier", 3) or 3) > 1 and sp_is_offensive(s)]
    if attacks and r.random() < 0.60:
        sp = r.choice(attacks)
        cost = int(sp.get("mp_cost", 6))
        if sp.get("is_pact_skill") and int(enemy.get("hp", 20)) > 15:
            hp_toll = max(4, int(enemy.get("max_hp", 140) * 0.08))
            enemy["hp"] = max(1, int(enemy.get("hp", 20)) - hp_toll)
        else:
            enemy["mp"] = max(0, cur_mp - cost)
        return {"spell": sp, "damage_mult": 1.25, "is_ultimate": False, "cost": cost}

    return None


def sp_is_offensive(sp: Dict[str, Any]) -> bool:
    return str(sp.get("discipline") or "attack") in ("attack", "curse")
