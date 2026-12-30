"""mechanics/combat/enemy_profiles.py

Archetype armor/weapon combat profiles (including tuned schoolyard brawl DT/ATK)
and Anomalous Incursions conditional danger-zone encounter rules.
"""
from __future__ import annotations

from typing import Any, Tuple

from mechanics.attributes import scale_virtual_loadout


def get_enemy_armor_profile(archetype: str) -> dict:
    """Returns the default armor class, protection types, additive_v2 base DT/magic DT, and signed type DT deltas."""
    arch = (archetype or "").strip()
    if arch in ("Guardian", "Heavy Mech", "Heavy Borg", "Cursed Construct"):
        return {
            "dt_model": "additive_v2",
            "armor_type": "heavy",
            "protection_types": ["physical", "ballistic"],
            "base_dt": 20,
            "base_magic_dt": 8,
            "type_dt": {
                "physical": 4, "slashing": 6, "stabbing": -2, "blunt": -6,
                "ballistic": 4, "rifle_round": -4, "pistol_round": 2, "high_caliber_round": -10,
                "bolt": -4, "electric": -8, "fire": -2, "ice": 2,
                "earth": 4, "wind": 2,
            },
            "block_chance": 20,
        }
    elif arch in ("Brute", "Rad-Mutant", "Bio-Horror Brute"):
        return {
            "dt_model": "additive_v2",
            "armor_type": "medium",
            "protection_types": ["physical"],
            "base_dt": 12,
            "base_magic_dt": 4,
            "type_dt": {
                "physical": 2, "slashing": 4, "stabbing": -2, "blunt": -4,
                "bolt": -4, "pistol_round": -6, "rifle_round": -8,
                "arcane": 2, "electric": -4, "ice": 2, "earth": 2,
            },
            "block_chance": 0,
        }
    elif arch in ("Campus Bully", "Hall Monitor"):
        return {
            "dt_model": "additive_v2",
            "armor_type": "light",
            "protection_types": ["physical"],
            "base_dt": 7,
            "base_magic_dt": 4,
            "type_dt": {
                "physical": 1, "slashing": 1,
            },
            "block_chance": 10 if arch == "Hall Monitor" else 0,
        }
    elif arch in ("Rival Debater", "Gossip Monger"):
        return {
            "dt_model": "additive_v2",
            "armor_type": "light",
            "protection_types": ["physical"],
            "base_dt": 4,
            "base_magic_dt": 6,
            "type_dt": {
                "physical": 1, "blunt": 1,
            },
            "block_chance": 0,
        }
    elif arch in ("Caster", "Psionic Alien", "Netrunner Spec-Op", "Cognitohazard Caster"):
        return {
            "dt_model": "additive_v2",
            "armor_type": "magic_robe",
            "protection_types": ["magical"],
            "base_dt": 2,
            "base_magic_dt": 12,
            "type_dt": {
                "arcane": 4, "holy": 2, "dark": 2, "bio": -2,
                "energy": 12, "energy_cell": 12, "physical": -1,
            },
            "block_chance": 0,
        }
    elif arch in ("Security Drone", "Corporate Operative"):
        return {
            "dt_model": "additive_v2",
            "armor_type": "kevlar",
            "protection_types": ["ballistic", "physical"],
            "base_dt": 10,
            "base_magic_dt": 2,
            "type_dt": {
                "ballistic": 12, "pistol_round": 14, "scatter_shot": 10, "slashing": 2,
                "rifle_round": -2, "arrow": -4, "electric": 2, "earth": 1,
            },
            "block_chance": 0,
        }
    elif arch in ("Skirmisher", "Stalker", "Chrome Cyberhound", "Feral Beast", "Void Swarm", "Spatial Stalker"):
        return {
            "dt_model": "additive_v2",
            "armor_type": "light",
            "protection_types": ["physical"],
            "base_dt": 6,
            "base_magic_dt": 2,
            "type_dt": {
                "slashing": 2, "ballistic": -2, "arrow": 2, "pistol_round": -2, "rifle_round": -4,
                "arcane": 1, "ice": 1, "earth": 1, "wind": 1,
            },
            "eva_bonus": 8,
            "block_chance": 0,
        }
    return {
        "dt_model": "additive_v2",
        "armor_type": "medium",
        "protection_types": ["physical"],
        "base_dt": 8,
        "base_magic_dt": 4,
        "type_dt": {
            "physical": 2, "slashing": 2, "pistol_round": -4,
        },
        "block_chance": 0,
    }


def get_scaled_enemy_loadout(
    archetype: str,
    level: int,
    tier_rank: int = 2,
    *,
    is_civilian: bool = False,
    is_special_agent: bool = False,
) -> dict[str, Any]:
    """Bridge enemy archetype base profiles onto `mechanics.attributes.scale_virtual_loadout`."""
    armor_base = get_enemy_armor_profile(archetype)
    base_profile: dict[str, Any] = {
        "base_dt": armor_base.get("base_dt", 0),
        "base_magic_dt": armor_base.get("base_magic_dt", 0),
    }
    return scale_virtual_loadout(
        archetype,
        level,
        tier_rank=tier_rank,
        base_profile=base_profile,
        is_civilian=is_civilian,
        is_special_agent=is_special_agent,
    )


# Tier-calibrated symmetric offense bonus offsets: (flat_offset, arch_bonus_mult)
# Tuned so level-1 enemies land in minion 6-10%, elite 12-18%, and boss 22-32% net vs END=2 (400 HP).
TIER_OFFENSE_BONUS_TABLE: dict[int, tuple[int, float]] = {
    1: (0, 0.0),    # minion
    2: (0, 1.00),   # standard
    3: (30, 0.25),  # elite
    4: (56, 0.45),  # miniboss
    5: (92, 0.50),  # boss
}


def get_enemy_weapon_profile(archetype: str, tier_rank: int = 2) -> dict:
    """Returns the default weapon attack types and tier-scaled damage profile for an enemy archetype."""
    arch = (archetype or "").strip()
    eff_tier = max(1, min(5, int(tier_rank if tier_rank is not None else 2)))
    if arch in ("Caster", "Psionic Alien", "Netrunner Spec-Op", "Cognitohazard Caster"):
        profile = {
            "attack_types": ["ranged"],
            "damage_types": {"magical": 1.0},
            "matk_bonus": 15,
        }
    elif arch in ("Security Drone", "Corporate Operative"):
        if arch == "Security Drone":
            proj = "rifle_round"
        else:
            proj = "rifle_round" if eff_tier >= 3 else "pistol_round"
        profile = {
            "attack_types": ["ranged"],
            "damage_types": {"ballistic": 1.0},
            "projectile_type": proj,
            "atk_bonus": 14,
        }
    elif arch == "Scrap-Scavenger":
        profile = {
            "attack_types": ["ranged"],
            "damage_types": {"ballistic": 1.0},
            "projectile_type": "scatter_shot" if eff_tier >= 3 else "pistol_round",
            "atk_bonus": 12,
        }
    elif arch in ("Brute", "Rad-Mutant", "Bio-Horror Brute"):
        profile = {
            "attack_types": ["slash", "blunt"],
            "damage_types": {"physical": 1.0},
            "atk_bonus": 12,
        }
    elif arch in ("Guardian", "Heavy Mech", "Heavy Borg", "Cursed Construct"):
        profile = {
            "attack_types": ["blunt", "hack"],
            "damage_types": {"physical": 1.0},
            "atk_bonus": 16,
        }
    elif arch in ("Campus Bully", "Hall Monitor"):
        profile = {
            "attack_types": ["blunt"],
            "damage_types": {"physical": 1.0},
            "atk_bonus": 10,
        }
    elif arch in ("Rival Debater", "Gossip Monger"):
        profile = {
            "attack_types": ["blunt"],
            "damage_types": {"physical": 1.0},
            "atk_bonus": 8,
        }
    elif arch in ("Skirmisher", "Stalker", "Chrome Cyberhound", "Feral Beast", "Spatial Stalker"):
        profile = {
            "attack_types": ["slash", "thrust"],
            "damage_types": {"physical": 1.0},
            "atk_bonus": 12,
        }
    else:
        profile = {
            "attack_types": ["slash", "blunt"],
            "damage_types": {"physical": 1.0},
            "atk_bonus": 10,
        }

    eff_tier = max(1, min(5, int(tier_rank if tier_rank is not None else 2)))
    flat_offset, arch_mult = TIER_OFFENSE_BONUS_TABLE[eff_tier]
    if "atk_bonus" in profile:
        profile["atk_bonus"] = int(round(flat_offset + profile["atk_bonus"] * arch_mult))
    if "matk_bonus" in profile:
        profile["matk_bonus"] = int(round(flat_offset + profile["matk_bonus"] * arch_mult))
    return profile


# ---------------------------------------------------------------------------
# Anomalous Incursions Conditional Random Encounter Rules
# ---------------------------------------------------------------------------

ANOMALOUS_TIER2_FACILITY_IDS = {
    "loc_platform_zero",
    "loc_inverted_skybridge",
    "loc_endless_dept_store",
    "loc_static_cinema",
    "loc_whispering_paleontology",
    "loc_weeping_crypt",
    "loc_crimson_auction_house",
    "loc_glass_mirage_estate",
    "loc_liminal_residential",
    "loc_flesh_sewer_junction",
    "loc_subterranean_bunker",
    "loc_reactor_silo_7",
    "loc_ghost_freighter",
    "loc_abyssal_drydock",
    "loc_cul_de_sac_9",
    "loc_hilltop_shrine",
    "loc_haunted_manor",
    "loc_abandoned_school_wing",
    "loc_13th_stairwell",
    "loc_fog_lighthouse",
    "loc_singing_sea_grotto",
    "loc_crooked_monolith",
    "loc_woods_staircase",
    "loc_et_weeping_statues",
    "loc_ap_ghost_runway",
    "loc_ap_baggage_void",
    "loc_hosp_floor_13",
    "loc_hosp_theater_zero",
    "loc_uni_parapsych_lab",
    "loc_uni_escher_stairwell",
    "loc_ct_paper_opera",
    "loc_ct_blood_jade_vault",
    "loc_uc_ossuary_catacombs",
    "loc_uc_fault_monolith",
    "loc_bz_carnivorous_dome",
    "loc_bz_tank_nine",
    "loc_cult_sanctum_hq",
    "loc_clandestine_syndicate_hq",
    "sub_cult_entrance",
    "sub_cult_cloister",
    "sub_cult_altar",
    "sub_cult_cells",
    "sub_cult_reliquary",
    "sub_cult_armory",
    "sub_cult_vestments",
    "sub_cult_apotheca",
    "sub_cult_quarters",
    "sub_cult_sanctum",
    "sub_synd_entrance",
    "sub_synd_guardroom",
    "sub_synd_floor",
    "sub_synd_pens",
    "sub_synd_lab",
    "sub_synd_armory",
    "sub_synd_outfitter",
    "sub_synd_canteen",
    "sub_synd_quarters",
    "sub_synd_vault",
}

ANOMALOUS_FACILITY_NAME_KEYWORDS = (
    "anomaly", "quarantined", "platform zero", "inverted skybridge", "endless department",
    "static cinema", "whispering paleontology", "weeping bell-tower", "weeping crypt",
    "crimson masquerade", "glass mirage", "room 404", "flesh-stitched", "reactor silo",
    "ghost freighter", "abyssal drydock", "cul-de-sac no. 9", "haunted hill",
    "13th stairwell", "abandoned old campus", "fog-locked lighthouse", "singing sea grotto",
    "crooked monolith", "staircase in the woods", "weeping statues", "ghost flight",
    "endless baggage", "floor 13", "operating theater 0", "parapsychology lab",
    "non-euclidean", "paper-effigy", "blood-jade", "bone-ossuary", "obsidian monolith",
    "carnivorous flora", "tank 9",
)

_SAFE_EXCLUSION_KEYWORDS = (
    "containment & quarantine sector",
    "fox-spirit torii",
    "thousand-torii fox",
)

_THEME_PARK_ID_TOKENS = ("zone_theme_park", "loc_theme_park", "loc_tp_")
_THEME_PARK_NAME_TOKENS = (
    "theme park", "amusement park", "amusement resort", "carnival", "wonderland",
    "funfair", "ferris wheel", "roller coaster", "carousel", "midway",
    "hall of mirrors", "reversed calliope",
)
_THEME_PARK_EPICENTER_NAME_TOKENS = (
    "hall of mirrors", "mirror labyrinth", "reversed calliope", "midnight carousel",
)


def _is_theme_park_probe(loc_id_low: str, loc_name_low: str, session_id: int = 0, scen_key: str = "anomalous_incursions") -> bool:
    if any(k in loc_id_low for k in _THEME_PARK_ID_TOKENS):
        return True
    if any(k in loc_name_low for k in _THEME_PARK_NAME_TOKENS):
        return True
    if session_id:
        try:
            from mechanics.world.locations.seeds import get_session_urban_facility_name
            tp_name = get_session_urban_facility_name(
                session_id, "zone_seaside_beach", "loc_theme_park", "Theme Park & Amusement Resort", scen_key
            ).lower()
            if tp_name and tp_name in loc_name_low:
                return True
        except Exception:
            pass
    return False


def is_anomalous_danger_zone(
    location_name: str = "",
    location_id: str = "",
    current_minute: int = 720,
    session_id: int = 0,
    scen_key: str = "anomalous_incursions",
    turn_count: int | None = None,
) -> bool:
    """
    Return True ONLY when inside an active un-pacified anomalous danger zone
    (36 wild sites respecting schedule dormancy, 2 hostile HQs, or Theme Park
    during its 22:00–08:00 Anomalous Shift), excluding safe sanctuaries and Turn 1.
    """
    if turn_count is not None and int(turn_count) <= 1:
        return False

    loc_id_low = str(location_id or "").strip().lower()
    loc_name_low = str(location_name or "").strip().lower()
    tod = int(current_minute or 0) % 1440

    from mechanics.world.anomalies.sites.catalog import (
        AHS_PROTECTED_SUB_IDS,
        AHS_PROTECTED_SUB_NAME_TOKENS,
        SAFE_EXCLUSION_SITE_IDS,
        is_site_dormant_by_schedule,
        is_site_pacified,
        resolve_anomalous_site,
    )

    if loc_id_low in SAFE_EXCLUSION_SITE_IDS or loc_id_low in AHS_PROTECTED_SUB_IDS:
        return False
    if any(tok in loc_name_low for tok in AHS_PROTECTED_SUB_NAME_TOKENS) and not any(
        tok in loc_name_low for tok in ("sub_old_wing_doors", "sub_old_storage_3b", "sub_clock_tower_gears", "padlocked heritage wing", "dusty annex clockwork archive", "clock tower belfry", "13th stairwell")
    ):
        return False
    if any(ex in loc_name_low for ex in _SAFE_EXCLUSION_KEYWORDS):
        return False

    from mechanics.world.anomalies.sites.catalog import get_hq_membership_mode
    if get_hq_membership_mode(session_id, node_id=location_id, location_str=location_name) in ("open_threshold", "allied_hub"):
        return False

    # Theme Park complex: ALWAYS safe during daytime 08:00–21:59 (even inner rides with "Anomaly" in name).
    is_anomalous_shift = (tod >= 1320 or tod < 480)
    if _is_theme_park_probe(loc_id_low, loc_name_low, session_id=session_id, scen_key=scen_key):
        return is_anomalous_shift

    world_nodes = None
    if session_id:
        try:
            import db as _db
            world_nodes = _db.get_session_world_nodes(session_id) or []
        except Exception:
            world_nodes = None

    spec = resolve_anomalous_site(
        node_id=location_id,
        location_str=location_name,
        session_nodes=world_nodes,
    )
    if spec is not None:
        if is_site_dormant_by_schedule(spec, scen_key=scen_key, current_minute=current_minute, node_id=location_id):
            return False
        if session_id and is_site_pacified(
            session_id, site_id=spec["site_id"], location_name=location_name, node_id=location_id, world_nodes=world_nodes
        ):
            return False
        return True

    # Legacy/stateless fallback for synthetic test strings without seeded world_nodes
    is_ahs_campus_match = (
        any(fid in loc_id_low for fid in ("loc_abandoned_school_wing", "loc_13th_stairwell", "sub_old_wing", "sub_old_storage", "sub_clock_tower", "sub_4th_floor_landing", "sub_mirror_washroom", "sub_13th_step"))
        or any(kw in loc_name_low for kw in ("13th stairwell", "abandoned old campus", "mirror washroom", "clock tower belfry"))
    )
    if is_ahs_campus_match:
        try:
            from content.scenario_data import is_anomalous_high_school_scenario as _is_ahs
            if _is_ahs(scen_key) and (360 <= tod < 1200):
                return False
        except Exception:
            pass

    if any(fid in loc_id_low for fid in ANOMALOUS_TIER2_FACILITY_IDS):
        return True

    if any(kw in loc_name_low for kw in ANOMALOUS_FACILITY_NAME_KEYWORDS):
        return True

    if world_nodes:
        for n in world_nodes:
            nid = str(n.get("node_id") or "").lower()
            nname = str(n.get("name") or "").lower()
            pid = str(n.get("parent_id") or "").lower()
            if (nid in ANOMALOUS_TIER2_FACILITY_IDS or pid in ANOMALOUS_TIER2_FACILITY_IDS) and nname and nname in loc_name_low:
                return True

    return False


def should_allow_random_encounter(
    scen_key: str,
    location_name: str = "",
    location_id: str = "",
    current_minute: int = 720,
    session_id: int = 0,
    turn_count: int | None = None,
) -> Tuple[bool, float]:
    """Determines whether random encounters can occur and at what probability."""
    try:
        from content.scenario_data import is_anomalous_incursions_scenario
        if is_anomalous_incursions_scenario(scen_key):
            if turn_count is not None and int(turn_count) <= 1:
                return False, 0.0
            if session_id:
                try:
                    from mechanics.world.events.anomalous import get_active_incursion_at_location
                    if get_active_incursion_at_location(
                        session_id,
                        location_str=location_name,
                        node_id=location_id,
                    ):
                        return False, 0.0
                except Exception:
                    pass
            if is_anomalous_danger_zone(
                location_name=location_name,
                location_id=location_id,
                current_minute=current_minute,
                session_id=session_id,
                scen_key=scen_key,
                turn_count=turn_count,
            ):
                loc_id_low = str(location_id or "").strip().lower()
                loc_name_low = str(location_name or "").strip().lower()
                tod = int(current_minute or 0) % 1440
                if _is_theme_park_probe(loc_id_low, loc_name_low, session_id=session_id, scen_key=scen_key):
                    if 0 <= tod < 180:  # Witching Peak 00:00–03:00
                        return True, 0.40
                    if loc_id_low in ("loc_tp_mirror_labyrinth", "loc_tp_midnight_carousel") or any(
                        tok in loc_name_low for tok in _THEME_PARK_EPICENTER_NAME_TOKENS
                    ):
                        return True, 0.35
                    return True, 0.25
                return True, 0.25
            return False, 0.0
    except Exception:
        pass
    return True, 0.08


# ---------------------------------------------------------------------------
# Scenario Enemy Templates, Keywords & Key Resolution
# ---------------------------------------------------------------------------

SCENARIO_ENEMY_TEMPLATES = {
    "fantasy": [
        {"name": "Riftbound Gargoyle", "archetype": "Guardian", "category": ["construct", "demon"], "form": "corporeal", "essence": "arcane"},
        {"name": "Ward-Bound Shade Knight", "archetype": "Brute", "category": ["undead", "humanoid"], "form": "corporeal", "essence": "occult"},
        {"name": "Arcane Golem", "archetype": "Caster", "category": ["construct"], "form": "corporeal", "essence": "arcane"},
        {"name": "Corrupted Treant", "archetype": "Guardian", "category": ["plant", "aberration"], "form": "corporeal", "essence": "primal"},
        {"name": "Void Specter", "archetype": "Caster", "category": ["undead", "aberration"], "form": "incorporeal", "essence": "occult"},
        {"name": "Goblin Skirmisher", "archetype": "Skirmisher", "category": ["humanoid", "beast"], "form": "corporeal", "essence": "mundane"},
        {"name": "Orc Marauder", "archetype": "Brute", "category": ["humanoid"], "form": "corporeal", "essence": "mundane"},
        {"name": "Dark Elf Assassin", "archetype": "Stalker", "category": ["humanoid"], "form": "corporeal", "essence": "arcane"}
    ],
    "scifi": [
        {"name": "Void Parasite", "archetype": "Void Swarm", "category": ["alien", "beast"], "form": "swarm", "essence": "biological"},
        {"name": "Plasma Sentry Drone", "archetype": "Security Drone", "category": ["robot"], "form": "corporeal", "essence": "technological"},
        {"name": "Alien Swarm-Drone", "archetype": "Void Swarm", "category": ["alien", "robot"], "form": "swarm", "essence": "cybernetic"},
        {"name": "Rogue Security Mech", "archetype": "Heavy Mech", "category": ["construct", "robot"], "form": "corporeal", "essence": "technological"},
        {"name": "Xeno-Stalker", "archetype": "Security Drone", "category": ["alien"], "form": "corporeal", "essence": "biological"},
        {"name": "Cyborg Mercenary", "archetype": "Heavy Mech", "category": ["cyborg", "humanoid"], "form": "corporeal", "essence": "cybernetic"},
        {"name": "Nanite Swarm", "archetype": "Psionic Alien", "category": ["robot"], "form": "swarm", "essence": "nanotech"}
    ],
    "cyberpunk": [
        {"name": "Rogue Enforcer Drone", "archetype": "Security Drone", "category": ["robot"], "form": "corporeal", "essence": "technological"},
        {"name": "Chrome Cyberhound", "archetype": "Chrome Cyberhound", "category": ["cyborg", "beast"], "form": "corporeal", "essence": "cybernetic"},
        {"name": "Corporate Operative", "archetype": "Corporate Operative", "category": ["humanoid"], "form": "corporeal", "essence": "cybernetic"},
        {"name": "Street Samurai", "archetype": "Heavy Borg", "category": ["cyborg", "humanoid"], "form": "corporeal", "essence": "cybernetic"},
        {"name": "Netrunner Phantom", "archetype": "Netrunner Spec-Op", "category": ["humanoid"], "form": "incorporeal", "essence": "technological"},
        {"name": "Synth-Thug", "archetype": "Chrome Cyberhound", "category": ["android", "humanoid"], "form": "corporeal", "essence": "technological"},
        {"name": "Heavy Borg", "archetype": "Heavy Borg", "category": ["cyborg"], "form": "corporeal", "essence": "cybernetic"}
    ],
    "steampunk": [
        {"name": "Clockwork Automaton", "archetype": "Heavy Mech", "category": ["construct"], "form": "corporeal", "essence": "clockwork"},
        {"name": "Steam-Exo Enforcer", "archetype": "Brute", "category": ["humanoid", "cyborg"], "form": "corporeal", "essence": "steam_powered"},
        {"name": "Brass Gutter-Sniper", "archetype": "Stalker", "category": ["humanoid"], "form": "corporeal", "essence": "pneumatic"},
        {"name": "Aether Chemist", "archetype": "Caster", "category": ["humanoid"], "form": "corporeal", "essence": "alchemical"},
        {"name": "Pneumatic Smasher", "archetype": "Guardian", "category": ["construct", "robot"], "form": "corporeal", "essence": "pneumatic"},
        {"name": "Smog Specter", "archetype": "Void Swarm", "category": ["aberration"], "form": "incorporeal", "essence": "alchemical"}
    ],
    "dark_fantasy": [
        {"name": "Heresy Inquisitor", "archetype": "Guardian", "category": ["humanoid"], "form": "corporeal", "essence": "divine"},
        {"name": "Flayed Penitent", "archetype": "Skirmisher", "category": ["undead", "humanoid"], "form": "corporeal", "essence": "occult"},
        {"name": "Blood Hag", "archetype": "Caster", "category": ["humanoid", "demon"], "form": "corporeal", "essence": "occult"},
        {"name": "Grave Rotter", "archetype": "Brute", "category": ["undead"], "form": "corporeal", "essence": "occult"},
        {"name": "Flesh Abomination", "archetype": "Guardian", "category": ["aberration", "beast"], "form": "corporeal", "essence": "primal"},
        {"name": "Plague Swarm", "archetype": "Void Swarm", "category": ["beast", "insectoid"], "form": "swarm", "essence": "occult"}
    ],
    "isekai_fantasy": [
        {"name": "Demon Lord Vanguard", "archetype": "Brute", "category": ["demon", "humanoid"], "form": "corporeal", "essence": "arcane"},
        {"name": "Goblin Shaman", "archetype": "Caster", "category": ["humanoid"], "form": "corporeal", "essence": "primal"},
        {"name": "Horned Crimson Boar", "archetype": "Feral Beast", "category": ["beast"], "form": "corporeal", "essence": "mundane"},
        {"name": "Dire Slime King", "archetype": "Guardian", "category": ["aberration"], "form": "corporeal", "essence": "arcane"},
        {"name": "Cursed Marionette", "archetype": "Stalker", "category": ["construct"], "form": "corporeal", "essence": "occult"}
    ],
    "highschool": [
        {"name": "Rival Campus Debater", "archetype": "Rival Debater", "category": ["humanoid"], "form": "corporeal", "essence": "academic"},
        {"name": "Corrupted Mascot", "archetype": "Campus Bully", "category": ["humanoid", "beast"], "form": "corporeal", "essence": "athletic"},
        {"name": "Campus Bully", "archetype": "Campus Bully", "category": ["humanoid"], "form": "corporeal", "essence": "delinquent"},
        {"name": "Hall Monitor Drone", "archetype": "Hall Monitor", "category": ["robot"], "form": "corporeal", "essence": "technological"},
        {"name": "Enraged Teacher", "archetype": "Rival Debater", "category": ["humanoid"], "form": "corporeal", "essence": "bureaucratic"},
        {"name": "Possessed Gym Equipment", "archetype": "Campus Bully", "category": ["construct"], "form": "corporeal", "essence": "athletic"},
        {"name": "Gossip Monger", "archetype": "Gossip Monger", "category": ["humanoid"], "form": "corporeal", "essence": "academic"}
    ],
    "postapoc": [
        {"name": "Irradiated Mutant", "archetype": "Rad-Mutant", "category": ["mutant", "humanoid"], "form": "corporeal", "essence": "irradiated"},
        {"name": "Scrap-Metal Construct", "archetype": "Heavy Mech", "category": ["construct", "robot"], "form": "corporeal", "essence": "scrap_rigged"},
        {"name": "Feral Wastelander", "archetype": "Scrap-Scavenger", "category": ["humanoid"], "form": "corporeal", "essence": "feral"},
        {"name": "Rad-Scorpion", "archetype": "Feral Beast", "category": ["beast", "insectoid"], "form": "corporeal", "essence": "irradiated"},
        {"name": "Wasteland Raider", "archetype": "Rad-Mutant", "category": ["humanoid"], "form": "corporeal", "essence": "chem_fueled"},
        {"name": "Toxic Abomination", "archetype": "Toxic Abomination", "category": ["mutant", "aberration"], "form": "corporeal", "essence": "irradiated"},
        {"name": "Mutated Bear", "archetype": "Rad-Mutant", "category": ["beast", "mutant"], "form": "corporeal", "essence": "irradiated"}
    ],
    "slice_of_life": [
        {"name": "Back-Alley Street Thug", "archetype": "Brute", "category": ["humanoid"], "form": "corporeal", "essence": "mundane"},
        {"name": "Syndicate Debt Collector", "archetype": "Stalker", "category": ["humanoid"], "form": "corporeal", "essence": "mundane"},
        {"name": "Rowdy Nightclub Bouncer", "archetype": "Guardian", "category": ["humanoid"], "form": "corporeal", "essence": "mundane"},
        {"name": "Underpass Moto Punk", "archetype": "Skirmisher", "category": ["humanoid"], "form": "corporeal", "essence": "mundane"},
        {"name": "Billiards Hall Hustler", "archetype": "Skirmisher", "category": ["humanoid"], "form": "corporeal", "essence": "mundane"},
        {"name": "Rival Gym Brawler", "archetype": "Brute", "category": ["humanoid"], "form": "corporeal", "essence": "mundane"},
        {"name": "Stray Alley Hound", "archetype": "Feral Beast", "category": ["beast"], "form": "corporeal", "essence": "mundane"}
    ],
    "anomalous_incursions": [
        {"name": "Signal Choir Wraith", "archetype": "Cognitohazard Caster", "category": ["aberration", "incorporeal", "cognitohazard", "spectral_echo"], "form": "incorporeal", "essence": "psionic"},
        {"name": "Redacted Broadcast Phantom", "archetype": "Cognitohazard Caster", "category": ["undead", "aberration", "cognitohazard", "spectral_echo"], "form": "incorporeal", "essence": "occult"},
        {"name": "Non-Euclidean Stalker", "archetype": "Spatial Stalker", "category": ["aberration", "spatial_warp"], "form": "corporeal", "essence": "eldritch"},
        {"name": "Subway Rift Hound", "archetype": "Spatial Stalker", "category": ["aberration", "beast", "spatial_warp"], "form": "corporeal", "essence": "eldritch"},
        {"name": "Amalgamated Flesh Weaver", "archetype": "Bio-Horror Brute", "category": ["aberration", "demon", "bio_aberration"], "form": "corporeal", "essence": "biological"},
        {"name": "Parasitic Spore Swarm", "archetype": "Void Swarm", "category": ["aberration", "swarm", "bio_aberration"], "form": "swarm", "essence": "biological"},
        {"name": "Weeping Concrete Effigy", "archetype": "Cursed Construct", "category": ["construct", "cursed_relic"], "form": "corporeal", "essence": "occult"},
        {"name": "Animated Mannequin Collective", "archetype": "Cursed Construct", "category": ["construct", "undead", "cursed_relic"], "form": "corporeal", "essence": "occult"},
        {"name": "Rift-Cult Fanatic", "archetype": "Caster", "category": ["humanoid", "cognitohazard"], "form": "corporeal", "essence": "occult"},
        {"name": "Syndicate Relic Enforcer", "archetype": "Corporate Operative", "category": ["humanoid", "cursed_relic"], "form": "corporeal", "essence": "technological"}
    ]
}

SCENARIO_ENEMIES = {k: [(t["name"], t["archetype"]) for t in v] for k, v in SCENARIO_ENEMY_TEMPLATES.items()}


def _resolve_enemy_scenario_key(scenario: str) -> str:
    """Normalizes scenario names, variants, and custom combinator strings to SCENARIO_ENEMY_TEMPLATES keys."""
    scen = (scenario or "fantasy").lower().strip()
    if scen in SCENARIO_ENEMY_TEMPLATES:
        return scen
    try:
        from content.scenario_data import is_anomalous_incursions_scenario
        if is_anomalous_incursions_scenario(scen):
            return "anomalous_incursions"
    except Exception:
        pass
    try:
        from mechanics.enemies.catalog import resolve_enemy_genre_family

        family = resolve_enemy_genre_family(scen)
        if family == "sci_fi":
            return "scifi"
        if family in SCENARIO_ENEMY_TEMPLATES:
            return family
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        pass
    if any(w in scen for w in ("anomalous_incursions", "urban_anomalies", "urban_fantasy")):
        return "anomalous_incursions"
    if "slice_of_life" in scen or "slice" in scen:
        return "slice_of_life"
    if "dark_fantasy" in scen:
        return "dark_fantasy"
    if "isekai" in scen:
        return "isekai_fantasy"
    if "steampunk" in scen or "clockwork" in scen:
        return "steampunk"
    if "cyberpunk" in scen or "cyber" in scen:
        return "cyberpunk"
    if any(w in scen for w in ("sci_fi", "scifi", "space")):
        return "scifi"
    if any(w in scen for w in ("postapoc", "apocalypse", "wasteland", "nuclear")):
        return "postapoc"
    if any(w in scen for w in ("high_school", "highschool", "school", "academy")):
        return "highschool"
    return "fantasy"


GENERIC_ENEMY_KEYWORDS = {
    "raider", "skirmisher", "bandit", "soldier", "guard", "grunt", "minion", "cultist",
    "thug", "warrior", "archer", "mage", "drone", "scout", "sentry", "hound", "wolf",
    "goblin", "orc", "skeleton", "zombie", "mutant", "specter", "golem", "construct",
    "beast", "swarm", "spider", "mercenary", "trooper", "enforcer", "peasant", "brigand",
    "pirate", "scavenger", "assassin", "operative", "parasite", "shade", "knight", "crawler",
    "fiend", "ghoul", "slime", "elemental", "abomination", "creature", "monster", "cyberhound",
    "debater", "bully", "monitor", "monger", "mutated", "feral", "automaton", "inquisitor",
    "penitent", "shaman", "bouncer", "collector", "punk", "hustler", "brawler"
}
