"""Procedural faction generators, starter faction lineups, and scenario NPC profile builders.

Belongs here: scenario faction name rolling, starter faction specs, and scenario-skewed NPC profiles. Does not belong here: top-level `mechanics` or `db` imports.
"""
from __future__ import annotations

import random
from typing import Any

from .orgs_urban import (
    format_org_acronym,
    generate_agency_name,
    generate_clandestine_syndicate_name,
    generate_exorcist_order_name,
    generate_occult_cult_name,
    generate_private_agency_name,
)
from .person_generator import (
    _classify_namegen_gender,
    generate_person_name,
)
from .person_names import _DATA


def generate_faction_name(scenario: str, category: str = "") -> str:
    """Roll a thematic procedural faction name from namegen_data.json based on scenario and category."""
    from content import scenario_data
    from mechanics.world.locations.seeds import is_school_scenario
    scen_key = scenario or "fantasy"

    # Map scenario tags
    pool_key = "fantasy"
    if is_school_scenario(scen_key):
        pool_key = "high_school_drama"
    elif scenario_data.has_tag(scen_key, "cyberpunk"):
        pool_key = "cyberpunk"
    elif scenario_data.has_tag(scen_key, "steampunk"):
        pool_key = "steampunk"
    elif scenario_data.has_tag(scen_key, "post_apocalypse") or "apocalypse" in scen_key.lower():
        pool_key = "nuclear_post_apocalypse"
    elif scenario_data.has_tag(scen_key, "space") or scenario_data.has_tag(scen_key, "sci_fi"):
        pool_key = "sci_fi"
    elif scenario_data.has_tag(scen_key, "dark_fantasy") or scenario_data.has_tag(scen_key, "grimdark"):
        pool_key = "dark_fantasy"
    elif scenario_data.has_tag(scen_key, "isekai") or scenario_data.has_tag(scen_key, "isekai_fantasy"):
        pool_key = "isekai_fantasy"
    elif scen_key in _DATA:
        pool_key = scen_key

    fac_pools = _DATA.get(pool_key, {}).get("factions", {})
    if not fac_pools:
        fac_pools = _DATA.get("fantasy", {}).get("factions", {})

    if category and category in fac_pools and fac_pools[category]:
        return random.choice(fac_pools[category])

    # Fallback across all available categories in the pool
    all_names = []
    for cat_list in fac_pools.values():
        if isinstance(cat_list, list):
            all_names.extend(cat_list)

    if all_names:
        return random.choice(all_names)

    return f"The {category.capitalize() or 'Regional'} Syndicate"


def get_scenario_starter_factions(scenario: str, is_nsfw: bool = False, hash_val: int = None) -> list[dict]:
    """
    Returns the list of pre-discovered starter factions for a scenario with
    fixed anchors for institutional factions and dynamic procedural names for gangs,
    secret societies, megacorps, and orders.
    """
    from content import scenario_data
    from mechanics.world.locations.seeds import is_school_scenario
    scen_key = scenario or "fantasy"
    factions: list[dict] = []
    used_names = set()

    def _unique_name(cat: str, target_scen: str = scen_key) -> str:
        for _ in range(20):
            candidate = generate_faction_name(target_scen, cat)
            if candidate not in used_names:
                used_names.add(candidate)
                return candidate
        return generate_faction_name(target_scen, cat)

    # 1. High School Drama / Slice of Life
    if is_school_scenario(scen_key):
        factions.append({
            "name": "Student Council",
            "hierarchy_template": "council",
            "category": "council",
            "club_tier": "major",
            "hq_zone_id": "zone_school_main",
            "hq_node_id": "loc_student_council_facility",
            "hq_location_id": "Student Council Office",
            "notes": "The executive student governing body overseeing school affairs, budget allocation, campus events, and discipline policies."
        })
        factions.append({
            "name": "Drama Club",
            "hierarchy_template": "club",
            "category": "club",
            "club_tier": "major",
            "hq_zone_id": "zone_school_main",
            "hq_node_id": "loc_drama_club_facility",
            "hq_location_id": "Campus Auditorium & Drama Theater",
            "notes": "The theatrical club known for dramatic stage productions, expressive personalities, and lively campus social gossip."
        })
        factions.append({
            "name": "Varsity Athletic Directorate",
            "hierarchy_template": "council",
            "category": "sports",
            "club_tier": "major",
            "hq_zone_id": "zone_school_main",
            "hq_node_id": "bld_school_athletics",
            "hq_location_id": "Varsity Athletic Directorate & Gymnasium",
            "notes": "The competitive varsity athletics committee coordinating inter-school tournaments, team training regimens, and sports facility access."
        })
        factions.append({
            "name": "Occult & Mystery Club",
            "hierarchy_template": "club",
            "category": "club",
            "club_tier": "minor",
            "hq_zone_id": "zone_school_main",
            "hq_node_id": "loc_old_storage_3b",
            "hq_location_id": "Old Storage Room 3-B",
            "notes": "An eccentric student club researching urban legends, campus ghost rumors, and unsolved school mysteries."
        })
        factions.append({
            "name": "Esports & Gaming Club",
            "hierarchy_template": "club",
            "category": "club",
            "club_tier": "minor",
            "hq_zone_id": "zone_school_main",
            "hq_node_id": "loc_gaming_clubroom",
            "hq_location_id": "Esports & Gaming Clubroom",
            "notes": "A competitive student club hosting LAN tournaments, retro arcade nights, and strategy scrimmages inside the General Student Clubroom Wing."
        })
        gang_name = _unique_name("delinquents", "high_school_drama")
        gang_2_name = _unique_name("delinquents", "high_school_drama")
        if gang_2_name == gang_name:
            gang_2_name = "Boiler Room Strays"
            used_names.add(gang_2_name)
        factions.append({
            "name": gang_name,
            "hierarchy_template": "delinquents",
            "category": "delinquents",
            "club_tier": "minor",
            "hq_zone_id": "zone_school_main",
            "hq_node_id": "loc_behind_gym_sheds",
            "hq_location_id": "Behind Gym Storage Sheds",
            "notes": "A streetwise group of rebellious students and brawlers claiming the sheds behind the athletics complex and fiercely rivaling the abandoned-wing gang."
        })
        factions.append({
            "name": gang_2_name,
            "hierarchy_template": "delinquents",
            "category": "delinquents",
            "club_tier": "minor",
            "hq_zone_id": "zone_school_main",
            "hq_node_id": "loc_delinquent_boiler_den",
            "hq_location_id": "Abandoned Wing Boiler-Room Den",
            "notes": "A rival gang of outcasts and street brawlers entrenched in the Abandoned Old Campus Wing boiler room, locked in constant turf rivalry with the gym-shed crew."
        })
        if is_nsfw or scenario_data.is_nsfw_scenario(scen_key):
            nsfw_name = _unique_name("nsfw", "high_school_drama")
            factions.append({
                "name": nsfw_name,
                "hierarchy_template": "club",
                "category": "nsfw_club",
                "club_tier": "major",
                "nsfw_only": True,
                "hq_zone_id": "zone_school_main",
                "hq_node_id": "loc_nsfw_club_facility",
                "hq_location_id": "Velvet Basement Salon",
                "notes": "A hidden underground campus circle gathering inside the Velvet Basement Salon beneath the campus for decadent secret rites and intimate trysts."
            })

    # 1.5A Anomalous Incursions (6 Fixed Archetype Factions with Procedural Names)
    elif scenario_data.is_anomalous_incursions_scenario(scen_key):
        agency_name = generate_agency_name(scen_key, hash_val=hash_val)
        priv_1_name = generate_private_agency_name(scen_key, hash_val=hash_val, agency_index=1)
        priv_2_name = generate_private_agency_name(scen_key, hash_val=hash_val, agency_index=2)
        if priv_2_name == priv_1_name:
            priv_2_name = generate_private_agency_name(scen_key, hash_val=(int(hash_val or 7) + 99), agency_index=3)
        exorcist_order = generate_exorcist_order_name(scen_key, hash_val=hash_val)
        cult_name = generate_occult_cult_name(scen_key, hash_val=hash_val)
        syndicate_name = generate_clandestine_syndicate_name(scen_key, hash_val=hash_val)

        # Deterministic zone selection for Private Agency #1 and #2 among City Center, Downtown, Uptown
        urban_core_zones = ["zone_city_center", "zone_downtown", "zone_uptown"]
        h_int = int(hash_val if hash_val is not None else 1)
        p1_zone = urban_core_zones[h_int % 3]
        p2_zone = urban_core_zones[(h_int + 1) % 3]
        cult_zone = "zone_undercity"
        synd_zone = "zone_industrial"

        priv_1_acr = format_org_acronym(priv_1_name)
        priv_1_hq = f"{priv_1_acr} Tower HQ" if priv_1_acr else f"{priv_1_name} Tower HQ"
        priv_2_acr = format_org_acronym(priv_2_name)
        priv_2_hq = f"{priv_2_acr} Field Office HQ" if priv_2_acr else f"{priv_2_name} Office HQ"

        factions.extend([
            {
                "name": agency_name,
                "archetype_key": "public_agency",
                "hierarchy_template": "bureau",
                "category": "public_agency",
                "joinable": True,
                "diplomatic_stance": "friendly",
                "hq_zone_id": "zone_city_center",
                "hq_node_id": "loc_agency_hq",
                "hq_location_id": "Executive & Tactical Dispatch Wing",
                "notes": "The primary state-sanctioned paranormal investigation and containment organization. Agents receive a daily taxpayer-funded salary and a 50% HQ requisition discount, but must surrender all official bounty payouts and anomaly loot to the Bureau.",
            },
            {
                "name": priv_1_name,
                "archetype_key": "private_agency_1",
                "hierarchy_template": "corpo",
                "category": "private_agency",
                "joinable": True,
                "diplomatic_stance": "friendly",
                "hq_zone_id": p1_zone,
                "hq_node_id": "loc_private_hq_1",
                "hq_location_id": priv_1_hq,
                "notes": "A multi-billion-credit defense and containment conglomerate operating out of a gleaming downtown glass tower. Operatives receive no base salary, keep 100% of contract payouts and anomaly loot, and deploy with serialized smart-linked weapons, cryo-containment cells, and ballisticweave armor.",
            },
            {
                "name": priv_2_name,
                "archetype_key": "private_agency_2",
                "hierarchy_template": "small_agency",
                "category": "private_agency",
                "joinable": True,
                "diplomatic_stance": "friendly",
                "hq_zone_id": p2_zone,
                "hq_node_id": "loc_private_hq_2",
                "hq_location_id": priv_2_hq,
                "notes": "An independent partner-owned private investigation and containment firm operating out of a renovated brick commercial suite. Specialists receive no base salary, keep 100% of contract retainers and recovered relics, and deploy with custom-tuned firearms, fitted ballistic vests, and calibrated ward instruments.",
            },
            {
                "name": exorcist_order,
                "archetype_key": "monastic_order",
                "hierarchy_template": "order",
                "category": "monastic_order",
                "joinable": True,
                "diplomatic_stance": "friendly",
                "hq_zone_id": "zone_eastern_sanctuary",
                "hq_node_id": "loc_eastern_temple",
                "hq_location_id": "Eastern Grand Temple & Sanctuary",
                "notes": "An ancient Eastern monastic exorcist clan and shrine order maintaining sacred seals at the Grand Temple. Initiates receive no salary or order bounty fees, but keep combat spoils and receive 2-3 sacred items completely free each day.",
            },
            {
                "name": cult_name,
                "archetype_key": "cult_faction",
                "hierarchy_template": "order",
                "category": "cult_faction",
                "joinable": True,
                "diplomatic_stance": "distrusted",
                "hq_zone_id": cult_zone,
                "hq_node_id": "loc_cult_sanctum_hq",
                "hq_location_id": f"{cult_name} Hidden Sanctum",
                "notes": "A secretive, distrusted occult congregation practicing controlled vessel-communion and fracture subjugation rather than surrender to the World-Ending Anomaly. Viewed with deep suspicion or outright hostility by all licensed containment organizations.",
            },
            {
                "name": syndicate_name,
                "archetype_key": "clandestine_faction",
                "hierarchy_template": "syndicate",
                "category": "clandestine_faction",
                "joinable": True,
                "diplomatic_stance": "distrusted",
                "hq_zone_id": synd_zone,
                "hq_node_id": "loc_clandestine_syndicate_hq",
                "hq_location_id": f"{syndicate_name} Shadow Exchange HQ",
                "notes": "A shadowy, distrusted clandestine syndicate trafficking uncatalogued anomalous relics, weaponized cognitohazards, and black-budget research behind the scenes.",
            },
        ])

        if scenario_data.is_anomalous_high_school_scenario(scen_key):
            gang_name = _unique_name("delinquents", "high_school_drama")
            gang_2_name = _unique_name("delinquents", "high_school_drama")
            if gang_2_name == gang_name:
                gang_2_name = "Boiler Room Strays"
                used_names.add(gang_2_name)
            factions.extend([
                {
                    "name": "Student Council",
                    "hierarchy_template": "council",
                    "category": "council",
                    "club_tier": "major",
                    "faction_domain": "school_club",
                    "hq_zone_id": "zone_school_campus",
                    "hq_node_id": "loc_student_council_facility",
                    "hq_location_id": "Student Council Office",
                    "notes": "The executive student governing body overseeing school affairs, budget allocation, campus events, and discreet after-hours patrol logistics.",
                },
                {
                    "name": "Drama Club",
                    "hierarchy_template": "club",
                    "category": "club",
                    "club_tier": "major",
                    "faction_domain": "school_club",
                    "hq_zone_id": "zone_school_campus",
                    "hq_node_id": "loc_drama_club_facility",
                    "hq_location_id": "Campus Auditorium & Drama Theater",
                    "notes": "The theatrical club known for dramatic stage productions, expressive personalities, and campus social intelligence.",
                },
                {
                    "name": "Varsity Athletic Directorate",
                    "hierarchy_template": "council",
                    "category": "sports",
                    "club_tier": "major",
                    "faction_domain": "school_club",
                    "hq_zone_id": "zone_school_campus",
                    "hq_node_id": "loc_school_athletics",
                    "hq_location_id": "Varsity Athletic Directorate & Gymnasium",
                    "notes": "The competitive varsity athletics committee coordinating inter-school tournaments, physical conditioning, and sports facility access.",
                },
                {
                    "name": "Occult & Mystery Club",
                    "hierarchy_template": "club",
                    "category": "club",
                    "club_tier": "minor",
                    "faction_domain": "school_club",
                    "hq_zone_id": "zone_school_campus",
                    "hq_node_id": "loc_old_storage_3b",
                    "hq_location_id": "Old Storage Room 3-B",
                    "notes": "An eccentric student society cataloging campus ghost rumors, folklore wards, and after-hours anomalous phenomena.",
                },
                {
                    "name": "Esports & Gaming Club",
                    "hierarchy_template": "club",
                    "category": "club",
                    "club_tier": "minor",
                    "faction_domain": "school_club",
                    "hq_zone_id": "zone_school_campus",
                    "hq_node_id": "loc_gaming_clubroom",
                    "hq_location_id": "Esports & Gaming Clubroom",
                    "notes": "A competitive student club hosting LAN tournaments, retro arcade nights, and digital signal monitoring inside the General Student Clubroom Wing.",
                },
                {
                    "name": gang_name,
                    "hierarchy_template": "delinquents",
                    "category": "delinquents",
                    "club_tier": "minor",
                    "faction_domain": "school_club",
                    "hq_zone_id": "zone_school_campus",
                    "hq_node_id": "loc_behind_gym_sheds",
                    "hq_location_id": "Behind Gym Storage Sheds",
                    "notes": "A streetwise group of rebellious students and brawlers operating from behind the gymnasium sheds and feuding constantly with the abandoned-wing gang.",
                },
                {
                    "name": gang_2_name,
                    "hierarchy_template": "delinquents",
                    "category": "delinquents",
                    "club_tier": "minor",
                    "faction_domain": "school_club",
                    "hq_zone_id": "zone_school_campus",
                    "hq_node_id": "loc_delinquent_boiler_den",
                    "hq_location_id": "Abandoned Wing Boiler-Room Den",
                    "notes": "A rival delinquent crew entrenched in the Abandoned Old Campus Wing boiler room, locked in constant turf rivalry with the gym-shed gang.",
                },
            ])
            if is_nsfw or scenario_data.is_nsfw_scenario(scen_key):
                nsfw_name = _unique_name("nsfw", "high_school_drama")
                factions.append({
                    "name": nsfw_name,
                    "hierarchy_template": "club",
                    "category": "nsfw_club",
                    "club_tier": "major",
                    "nsfw_only": True,
                    "faction_domain": "school_club",
                    "hq_zone_id": "zone_school_campus",
                    "hq_node_id": "loc_nsfw_club_facility",
                    "hq_location_id": "Velvet Basement Salon",
                    "notes": "A hidden underground campus circle gathering inside the Velvet Basement Salon beneath the campus for secret rites and intimate trysts.",
                })

    # 1.5B Generic Urban Fantasy (Non-Anomalous Incursions)
    elif scenario_data.has_tag(scen_key, "urban_fantasy"):
        agency_name = generate_agency_name(scen_key)
        exorcist_order = generate_exorcist_order_name(scen_key)
        factions.append({
            "name": agency_name,
            "hierarchy_template": "corpo",
            "category": "agency",
            "hq_location_id": "loc_hq_executive_dispatch",
            "notes": "The state-sanctioned paranormal investigation and containment organization responsible for responding to anomalous manifestations."
        })
        factions.append({
            "name": exorcist_order,
            "hierarchy_template": "order",
            "category": "order",
            "hq_location_id": "loc_et_main_sanctuary",
            "notes": "An ancient Eastern monastic exorcist clan and shrine order maintaining sacred seals, protective talismans, and spirit pacification rites at the Grand Temple."
        })
        factions.append({
            "name": "Underground Occult Exchange",
            "hierarchy_template": "syndicate",
            "category": "syndicate",
            "hq_location_id": "loc_occult_curio_shop",
            "notes": "A clandestine black-market network trafficking uncatalogued anomalous relics, forbidden talismans, and unauthorized containment bypasses."
        })
        factions.append({
            "name": "Metropolitan Civil Defense League",
            "hierarchy_template": "guild",
            "category": "guild",
            "hq_location_id": "loc_metro_transit_terminal",
            "notes": "A citywide coalition of licensed anomaly contractors, private wardens, and auxiliary volunteer dispatchers assisting during breaches."
        })

    # 2. Cyberpunk
    elif scenario_data.has_tag(scen_key, "cyberpunk"):
        corp1 = _unique_name("corpo", "cyberpunk")
        corp2 = _unique_name("corpo", "cyberpunk")
        syn = _unique_name("syndicate", "cyberpunk")
        gang = _unique_name("delinquents", "cyberpunk")
        factions.extend([
            {
                "name": corp1,
                "hierarchy_template": "corpo",
                "category": "corpo",
                "hq_node_id": "loc_corp_tower",
                "hq_location_id": "Corporate Plaza Tower",
                "notes": "A multi-trillion credit megacorporation controlling military cyberware, drone surveillance, and urban real estate."
            },
            {
                "name": corp2,
                "hierarchy_template": "corpo",
                "category": "corpo",
                "hq_node_id": "loc_trauma_clinic_uptown",
                "hq_location_id": "Biotech Research Complex",
                "notes": "A premier neuro-engineering and medical biotechnology conglomerate with immense political influence."
            },
            {
                "name": syn,
                "hierarchy_template": "syndicate",
                "category": "syndicate",
                "hq_node_id": "loc_nightclub",
                "hq_location_id": "Subnet Data Haven",
                "notes": "An underground netrunner syndicate fighting corporate data monopolies and surveillance grids."
            },
            {
                "name": gang,
                "hierarchy_template": "delinquents",
                "category": "delinquents",
                "hq_node_id": "loc_neon_alley",
                "hq_location_id": "Neon Alley Hideout",
                "notes": "A heavily augmented street gang running the lower district black markets and smuggling corridors."
            }
        ])

    # 3. Steampunk
    elif scenario_data.has_tag(scen_key, "steampunk"):
        guild = _unique_name("guild", "steampunk")
        luddite = _unique_name("delinquents", "steampunk")
        union = _unique_name("syndicate", "steampunk")
        factions.extend([
            {
                "name": guild,
                "hierarchy_template": "guild",
                "category": "guild",
                "hq_node_id": "loc_mechanist_vaults",
                "hq_location_id": "Grand Aether Observatory",
                "notes": "The premier society of steam mechanists, dirigible captains, and clockwork inventors."
            },
            {
                "name": luddite,
                "hierarchy_template": "delinquents",
                "category": "delinquents",
                "hq_node_id": "loc_furnace_complex",
                "hq_location_id": "Abandoned Boiler Cellar",
                "notes": "A radical anti-automation movement protesting mechanization and industrial boiler smog."
            },
            {
                "name": union,
                "hierarchy_template": "syndicate",
                "category": "syndicate",
                "hq_node_id": "loc_automaton_yard",
                "hq_location_id": "Foundry Workers Hall",
                "notes": "An organized labor confederation representing steamfitters, smelters, and locomotive workers."
            }
        ])

    # 4. Post-Apocalypse
    elif scenario_data.has_tag(scen_key, "post_apocalypse") or "apocalypse" in scen_key.lower():
        settle = _unique_name("settlement", "nuclear_post_apocalypse")
        raider = _unique_name("delinquents", "nuclear_post_apocalypse")
        trader = _unique_name("guild", "nuclear_post_apocalypse")
        factions.extend([
            {
                "name": settle,
                "hierarchy_template": "settlement",
                "category": "settlement",
                "hq_node_id": "loc_scavenger_bazaar",
                "hq_location_id": "Fortified Water Well Central",
                "notes": "A fortified survivor bastion organized around clean water, scrap defense, and agriculture."
            },
            {
                "name": raider,
                "hierarchy_template": "delinquents",
                "category": "delinquents",
                "hq_node_id": "loc_gladiator_pit",
                "hq_location_id": "Scrapyard Stronghold",
                "notes": "A ruthless motorized warband plundering scrap, fuel, and supplies along the wasteland highways."
            },
            {
                "name": trader,
                "hierarchy_template": "guild",
                "category": "guild",
                "hq_node_id": "loc_red_rocket_truckstop",
                "hq_location_id": "Trading Post Crossroads",
                "notes": "A network of roaming traders bartering ammunition, salvaged pre-war tech, and water rations."
            }
        ])

    # 5. Space / Sci-Fi
    elif scenario_data.has_tag(scen_key, "space") or scenario_data.has_tag(scen_key, "sci_fi"):
        fleet = _unique_name("corpo", "sci_fi")
        miners = _unique_name("syndicate", "sci_fi")
        pirates = _unique_name("delinquents", "sci_fi")
        factions.extend([
            {
                "name": fleet,
                "hierarchy_template": "corpo",
                "category": "corpo",
                "hq_node_id": "loc_station_promenade",
                "hq_location_id": "Orbital Command Station",
                "notes": "The central fleet command managing interstellar jumpgates, orbital defense, and system patrols."
            },
            {
                "name": miners,
                "hierarchy_template": "syndicate",
                "category": "syndicate",
                "hq_node_id": "loc_asteroid_colony",
                "hq_location_id": "Asteroid Belt Outpost",
                "notes": "An independent guild of deep space asteroid miners and planetary prospectors."
            },
            {
                "name": pirates,
                "hierarchy_template": "delinquents",
                "category": "delinquents",
                "hq_node_id": "loc_claim_beacon_wreck",
                "hq_location_id": "Hidden Nebula Base",
                "notes": "A notorious syndicate of space corsairs and starship raiders targeting unescorted freighters."
            }
        ])

    # 5.5 Slice of Life (contemporary district circles)
    elif scenario_data.has_tag(scen_key, "slice_of_life") or "slice_of_life" in scen_key.lower():
        factions.extend([
            {
                "name": "Arcade Row Merchants Association",
                "hierarchy_template": "merchant",
                "category": "merchant",
                "hq_node_id": "loc_sol_roastery",
                "hq_location_id": "Roastery & Artisanal Café",
                "notes": "Neighborhood café roasters, booksellers, and shopkeepers coordinating street festivals and shared storefront upkeep."
            },
            {
                "name": "Bayfront Creative Co-op",
                "hierarchy_template": "guild",
                "category": "guild",
                "hq_node_id": "loc_sol_cowork_loft",
                "hq_location_id": "Creative Studio & Co-Working Loft",
                "notes": "An independent collective of freelance designers, photographers, and indie musicians sharing loft studio space."
            },
            {
                "name": "Harborfront Boxing & Athletics Association",
                "hierarchy_template": "guild",
                "category": "guild",
                "hq_node_id": "loc_sol_boxing_gym",
                "hq_location_id": "Neighborhood Boxing & Martial Arts Gym",
                "notes": "A gritty community gym hosting amateur sparring nights, youth mentoring, and district charity bouts."
            }
        ])

    # 5.8 Dark Fantasy
    elif scenario_data.has_tag(scen_key, "dark_fantasy") or scenario_data.has_tag(scen_key, "grimdark"):
        guild_name = _unique_name("guild", "dark_fantasy")
        clergy_name = _unique_name("order", "dark_fantasy")
        inquisition_name = _unique_name("order", "dark_fantasy")
        factions.extend([
            {
                "name": guild_name,
                "hierarchy_template": "guild",
                "category": "guild",
                "hq_node_id": "loc_grim_tavern",
                "hq_location_id": "The Weeping Hound Tavern",
                "notes": "A scarred coalition of bounty hunters, grave-robbers, and sellswords trading contracts over watered ale."
            },
            {
                "name": clergy_name,
                "hierarchy_template": "order",
                "category": "order",
                "hq_node_id": "loc_stained_nave",
                "hq_location_id": "Shattered Stained-Glass Nave",
                "notes": "An austere order of vigil priests and relic-keepers tending cursed wards beneath broken rose glass."
            },
            {
                "name": inquisition_name,
                "hierarchy_template": "order",
                "category": "order",
                "hq_node_id": "loc_dungeon_keep",
                "hq_location_id": "Torturer's Dungeon Keep",
                "notes": "The iron-fisted inquisitorial garrison enforcing curfews, plague edicts, and witch trials from the Black-Iron Citadel."
            }
        ])

    # 5.9 Isekai Fantasy
    elif scenario_data.has_tag(scen_key, "isekai") or scenario_data.has_tag(scen_key, "isekai_fantasy"):
        arcane = _unique_name("order", "isekai_fantasy")
        knights = _unique_name("order", "isekai_fantasy")
        factions.extend([
            {
                "name": "Adventurers Guild",
                "hierarchy_template": "guild",
                "category": "guild",
                "hq_node_id": "loc_guild_hall_isekai",
                "hq_location_id": "Guildmaster's Hall",
                "notes": "The central hub for mercenary contracts, monster bounties, and dungeon exploration."
            },
            {
                "name": arcane,
                "hierarchy_template": "order",
                "category": "order",
                "hq_node_id": "loc_elven_sanctuary_isekai",
                "hq_location_id": "High Arcane Spire",
                "notes": "An ancient circle of leyline mages, spirit scholars, and sanctuary wardens preserving magical equilibrium."
            },
            {
                "name": knights,
                "hierarchy_template": "order",
                "category": "order",
                "hq_node_id": "loc_summoning_chamber",
                "hq_location_id": "Citadel of the Sunlit Keep",
                "notes": "A royal chivalric order guarding the summoning cathedral and defending the realm against demonic incursions."
            }
        ])

    # 6. Fantasy (Default)
    else:
        arcane = _unique_name("order", scen_key if scen_key in _DATA else "fantasy")
        knights = _unique_name("order", scen_key if scen_key in _DATA else "fantasy")
        factions.append({
            "name": "Adventurers Guild",
            "hierarchy_template": "guild",
            "category": "guild",
            "hq_node_id": "loc_guild_hall",
            "hq_location_id": "Guildmaster's Hall",
            "notes": "The central hub for mercenary contracts, monster bounties, and dungeon exploration."
        })
        factions.append({
            "name": arcane,
            "hierarchy_template": "order",
            "category": "order",
            "hq_node_id": "loc_forest_outpost",
            "hq_location_id": "High Arcane Spire",
            "notes": "An ancient order of mages, scholars, and spellcraft researchers maintaining magical equilibrium."
        })
        factions.append({
            "name": knights,
            "hierarchy_template": "order",
            "category": "order",
            "hq_node_id": "loc_imperial_palace",
            "hq_location_id": "Citadel of the Sunlit Keep",
            "notes": "A righteous chivalric order sworn to protect the realm, defend the weak, and enforce the law."
        })

    return factions


def generate_name_for_scenario(
    scenario: str = "fantasy",
    gender: str = "",
    player_gender: str = "",
    female_ratio: float | None = None,
    rng: Any = None,
    **kwargs: Any,
) -> str:
    """Generate a character name appropriate for the given scenario and gender skew constraints."""
    return generate_person_name(
        scenario=scenario,
        gender=gender,
        player_gender=player_gender,
        female_ratio=female_ratio,
        rng=rng,
        **kwargs,
    )


def generate_npc_profile(
    scenario: str = "fantasy",
    gender: str = "",
    player_gender: str = "",
    female_ratio: float | None = None,
    rng: Any = None,
    **kwargs: Any,
) -> dict:
    """Generate an NPC name and resolved gender dictionary matching scenario skew constraints."""
    if rng is None:
        rng = random
    if not gender:
        from content import scenario_data
        resolved_gender = scenario_data.resolve_scenario_npc_gender(
            scenario, player_gender_or_char=player_gender, rng=rng
        )
    else:
        is_f, is_m = _classify_namegen_gender(gender)
        if is_f:
            resolved_gender = "female"
        elif is_m:
            resolved_gender = "male"
        else:
            resolved_gender = gender

    name = generate_person_name(
        scenario=scenario,
        gender=resolved_gender,
        player_gender=player_gender,
        female_ratio=female_ratio,
        rng=rng,
        **kwargs,
    )
    return {
        "name": name,
        "gender": resolved_gender,
        "scenario": scenario,
    }
