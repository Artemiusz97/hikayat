"""Procedural faction leadership rosters, rank promotions, social modifiers, and LLM context.

Belongs here: leadership roster generation, promotion trials, affiliation odds, and prompt formatting.
Does not belong here: starter faction seeding (`factions_rosters.py`) or DB reputation state (`factions_anomalous.py`).
"""
from __future__ import annotations

import random
from typing import Any, Dict, List, Optional

from catalogs import scenario_data
from .factions_access import infer_anomalous_faction_archetype
from .factions_catalog import (
    FACTION_HIERARCHIES,
    get_faction_tier,
    get_hierarchy,
    get_rank_title,
    guess_hierarchy_template,
)


# ---------------------------------------------------------------- Procedural Leadership Roster Generator
def _random_npc_name(used: set, scen_key: str = "") -> str:
    """Generate a unique scenario-accurate NPC name not already in `used`."""
    from catalogs import namegen
    for _ in range(50):
        name = namegen.generate_person_name(scen_key or "fantasy")
        if name not in used:
            return name
    return namegen.generate_person_name(scen_key or "fantasy")


def generate_procedural_leadership_roster(arg1: str, arg2: str = "",
                                          arg3: str = "") -> List[Dict[str, Any]]:
    """
    Lazily generate a full leadership roster with unique random NPC names for each rank tier.
    Accepts (template, scen_key), (faction_name, template, scen_key), or keyword arguments.
    Returns list ordered rank 4 (leader) down to rank 1 (entry).
    Each entry: {rank, title, name, is_player, is_vacant}
    """

    # Disambiguate arguments
    template = ""
    scen_key = ""
    faction_name = ""

    known_templates = set(FACTION_HIERARCHIES.keys())
    known_scenarios = set(scenario_data.load_scenarios().keys())
    args = [a for a in (arg1, arg2, arg3) if a]

    for a in args:
        if a in known_templates and not template:
            template = a
        elif a in known_scenarios:
            scen_key = a
        elif not faction_name:
            faction_name = a

    if not template:
        if faction_name:
            template = guess_hierarchy_template(faction_name, scen_key)
        else:
            template = "default"

    tiers = get_hierarchy(template)
    used_names: set = set()
    roster = []
    for tier in reversed(tiers):  # Build from highest rank first
        name = _random_npc_name(used_names, scen_key)
        used_names.add(name)
        roster.append({
            "rank": tier["rank"],
            "title": tier["title"],
            "name": name,
            "is_player": False,
            "is_vacant": False,
        })
    roster.sort(key=lambda x: x["rank"], reverse=True)
    return roster


def promote_player_in_roster(roster: List[Dict[str, Any]], player_name: str,
                              new_rank: int, template: str) -> List[Dict[str, Any]]:
    """
    Usurp the NPC at new_rank, place the player there, and shift the displaced NPC down.
    Returns the updated roster.
    """
    new_title = get_rank_title(template, new_rank)
    displaced_npc = None

    updated = []
    for entry in roster:
        if entry["rank"] == new_rank:
            displaced_npc = entry.get("name") if not entry.get("is_player") else None
            updated.append({
                "rank": new_rank,
                "title": new_title,
                "name": player_name,
                "is_player": True,
                "is_vacant": False,
            })
        else:
            updated.append(dict(entry))

    # Shift displaced NPC to rank - 1 if a slot exists and is held by an NPC
    if displaced_npc:
        lower_rank = new_rank - 1
        if lower_rank >= 1:
            for entry in updated:
                if entry["rank"] == lower_rank and not entry.get("is_player"):
                    entry["name"] = displaced_npc
                    break

    updated.sort(key=lambda x: x["rank"], reverse=True)
    return updated


def remove_player_from_roster(roster: List[Dict[str, Any]], player_name: str,
                               template: str, scen_key: str = "") -> List[Dict[str, Any]]:
    """Remove the player from the roster and replace their slot with a new procedural NPC."""
    used = {e["name"] for e in roster if not e.get("is_player")}
    updated = []
    for entry in roster:
        if entry.get("is_player") and entry.get("name") == player_name:
            new_name = _random_npc_name(used, scen_key)
            used.add(new_name)
            updated.append({
                "rank": entry["rank"],
                "title": entry["title"],
                "name": new_name,
                "is_player": False,
                "is_vacant": False,
            })
        else:
            updated.append(dict(entry))
    updated.sort(key=lambda x: x["rank"], reverse=True)
    return updated


def get_incumbent_at_rank(roster: List[Dict[str, Any]], target_rank: int) -> Optional[str]:
    """Return the name of whoever currently holds target_rank, or None if vacant/player."""
    for entry in roster:
        if entry["rank"] == target_rank:
            return entry.get("name") if not entry.get("is_player") else None
    return None


# ---------------------------------------------------------------- Promotion Trial Directives
def get_promotion_trial_directive(current_rank: int, target_rank: int,
                                  incumbent_name: str, faction_name: str,
                                  template: str, scen_key: str) -> str:
    """Build the LLM system directive string for a promotion trial scene."""
    from catalogs.scenario_data import has_tag
    from mechanics.world.locations.seeds import is_school_scenario
    target_title = get_rank_title(template, target_rank)
    is_top = any(t.get("is_leader") and t["rank"] == target_rank for t in get_hierarchy(template))
    inc = incumbent_name or "the current holder"

    if template in ("alchemy", "academy"):
        if is_top:
            trial_desc = (
                f"{inc} challenges the player to a Masterwork Symposium Defense. The player must synthesize "
                f"or defend an unprecedented alchemical formula or academic magnum opus before the senior council."
            )
            choices_note = (
                "Generate 3 choices: (1) precision distillation or formula proof [INT 9], "
                "(2) experimental catalyst discovery [PER 8], (3) symposium defense rhetoric [CHA 7]."
            )
        else:
            trial_desc = (
                f"{inc} (current {get_rank_title(template, current_rank + 1)}) challenges the player "
                f"to formulate a complex experimental elixir or solve an advanced scholarly treatise."
            )
            choices_note = (
                "Generate 3 choices: (1) rigorous analytical synthesis [INT 7], "
                "(2) rare reagent extraction [PER 7], (3) hazardous distillation endurance [END 6]."
            )
    elif template == "union":
        if is_top:
            trial_desc = (
                f"{inc} challenges the player to a Master Machining & Pressure Overhaul before the union delegates. "
                f"The player must repair a catastrophic steam boiler failure and win the assembly vote."
            )
            choices_note = (
                "Generate 3 choices: (1) thermodynamic schematic redesign [INT 9], "
                "(2) high-pressure manual valve overhaul [STR 8], (3) union floor rally speech [CHA 7]."
            )
        else:
            trial_desc = (
                f"{inc} (current {get_rank_title(template, current_rank + 1)}) demands the player "
                f"forge an intricate precision mechanism or resolve an industrial plant bottleneck."
            )
            choices_note = (
                "Generate 3 choices: (1) precision lathe machining [INT 7], "
                "(2) furnace heat endurance [END 7], (3) mechanical repair [STR 6]."
            )
    elif template == "fleet":
        if is_top:
            trial_desc = (
                f"{inc} challenges the player to a Flagship Tactical Simulation Drill. The player must navigate "
                f"a catastrophic fleet ambush and out-maneuver the incumbent's battle formation."
            )
            choices_note = (
                "Generate 3 choices: (1) tactical spatial navigation [INT 9], "
                "(2) precision evasive helm maneuvers [PER 8], (3) fleet-wide command presence [CHA 7]."
            )
        else:
            trial_desc = (
                f"{inc} (current {get_rank_title(template, current_rank + 1)}) challenges the player "
                f"to pilot a high-risk reconnaissance run through dangerous turbulence or hostile patrol grids."
            )
            choices_note = (
                "Generate 3 choices: (1) high-speed evasive piloting [AGI 7], "
                "(2) long-range sensor analysis [PER 7], (3) engine power rerouting [INT 6]."
            )
    elif template == "merchant":
        if is_top:
            trial_desc = (
                f"{inc} challenges the player to a High-Stakes Bourse Auction & Trade Monopoly Play. "
                f"The player must corner the market and negotiate dominant commercial terms before the merchant council."
            )
            choices_note = (
                "Generate 3 choices: (1) ruthless market rhetoric & bluff [CHA 9], "
                "(2) speculative arbitrage calculations [INT 8], (3) appraisal of hidden counterfeit assets [PER 7]."
            )
        else:
            trial_desc = (
                f"{inc} (current {get_rank_title(template, current_rank + 1)}) demands the player "
                f"secure a lucrative new trade contract or resolve an escalating tariff dispute."
            )
            choices_note = (
                "Generate 3 choices: (1) commercial persuasion [CHA 7], "
                "(2) ledger audit & fiscal analysis [INT 7], (3) cargo inspection [PER 6]."
            )
    elif template == "inquisition":
        if is_top:
            trial_desc = (
                f"{inc} convenes a High Inquisitorial Tribunal & Trial of Purity. The player must root out "
                f"a hidden heresy within the chapterhouse and withstand the sacred rite of unyielding conviction."
            )
            choices_note = (
                "Generate 3 choices: (1) canonical theological interrogation [INT 9], "
                "(2) uncovering hidden unholy marks [PER 8], (3) endurance against demonic psychic taint [END 7]."
            )
        else:
            trial_desc = (
                f"{inc} (current {get_rank_title(template, current_rank + 1)}) challenges the player "
                f"to track down a fugitive rogue occultist or cleanse an active defiled site."
            )
            choices_note = (
                "Generate 3 choices: (1) tracking occult residue [PER 7], "
                "(2) rite of banishment [INT 7], (3) combat purge of monstrosities [STR 7]."
            )
    elif template == "cult":
        if is_top:
            trial_desc = (
                f"{inc} challenges the player to a Forbidden Rite of Ascension before the dark entity. "
                f"The player must commune directly with the abyss and assert psychic dominance over the covenant."
            )
            choices_note = (
                "Generate 3 choices: (1) forbidden eldritch incantations [INT 9], "
                "(2) psychic will against eldritch madness [END 8], (3) commanding the lesser acolytes [CHA 7]."
            )
        else:
            trial_desc = (
                f"{inc} (current {get_rank_title(template, current_rank + 1)}) demands the player "
                f"harvest a sacred blood essence or decipher an ancient cursed tablet."
            )
            choices_note = (
                "Generate 3 choices: (1) occult cipher translation [INT 7], "
                "(2) shadow stealth infiltration [AGI 7], (3) relic attunement [PER 6]."
            )
    elif template == "scavenger":
        if is_top:
            trial_desc = (
                f"{inc} challenges the player to a High-Danger Salvage Run in a collapsing pre-war ruin or derelict core. "
                f"The player must extract a legendary intact power reactor before rival scavengers or lethal hazards."
            )
            choices_note = (
                "Generate 3 choices: (1) structural hazard appraisal [PER 9], "
                "(2) navigating lethal radiation debris [AGI 8], (3) prying loose heavy bulkhead salvage [STR 8]."
            )
        else:
            trial_desc = (
                f"{inc} (current {get_rank_title(template, current_rank + 1)}) challenges the player "
                f"to recover, diagnose, and field-repair a severely damaged piece of advanced machinery."
            )
            choices_note = (
                "Generate 3 choices: (1) scrap jury-rigging [INT 7], "
                "(2) component scavenging [PER 7], (3) heavy scrap hauling [STR 6]."
            )
    elif is_school_scenario(scen_key):
        if is_top:
            trial_desc = (
                f"{inc} refuses to step down without a fight. They challenge the player to a full "
                f"student-body election or public showcase debate in front of the entire school."
            )
            choices_note = (
                "Generate 3 choices: (1) rhetoric speech [CHA 9], "
                "(2) logic argument [INT 8], (3) improvised performance [PER 7]."
            )
        else:
            trial_desc = (
                f"{inc} (current {get_rank_title(template, current_rank + 1)}) challenges the player "
                f"to prove their competence by managing a campus emergency or event crisis."
            )
            choices_note = (
                "Generate 3 choices: (1) organizational task [INT 7], "
                "(2) social diplomacy [CHA 8], (3) creative solution [PER 6]."
            )
    elif has_tag(scen_key, "fantasy") or has_tag(scen_key, "grimdark") or has_tag(scen_key, "dark_fantasy") or has_tag(scen_key, "steampunk"):
        if is_top:
            trial_desc = (
                f"{inc} steps into the sacred arena for a formal honor sparring duel — non-lethal, "
                f"the loser yields at 0 HP. Set `sparring: true` in the combat entity."
            )
            choices_note = (
                "Generate 3 combat choices: (1) strength assault [STR 9], "
                "(2) agility counter [AGI 8], (3) tactical feint [INT 7]."
            )
        else:
            trial_desc = (
                f"{inc} demands the player complete a dangerous field test that previously stumped them."
            )
            choices_note = (
                "Generate 3 choices: (1) endurance [END 7], (2) perception [PER 7], (3) strength [STR 8]."
            )
    elif has_tag(scen_key, "cyberpunk") or has_tag(scen_key, "space") or has_tag(scen_key, "sci_fi"):
        if is_top:
            trial_desc = (
                f"{inc} refuses to relinquish authority. The player must outmaneuver them in a boardroom "
                f"power play using leverage, data, or allies to force a resignation."
            )
            choices_note = (
                "Generate 3 choices: (1) present data leverage [INT 9], "
                "(2) persuade stakeholders [CHA 8], (3) hack private files [AGI 8]."
            )
        else:
            trial_desc = (
                f"{inc} sets up a live field contract — the player must complete it faster and cleaner."
            )
            choices_note = (
                "Generate 3 choices: (1) netrunning [INT 7], (2) stealth [AGI 7], (3) social engineering [CHA 7]."
            )
    else:
        trial_desc = (
            f"{inc} issues a formal challenge to prove the player's merit for "
            f"the position of {target_title} in {faction_name}."
        )
        choices_note = (
            "Generate 3 distinct skill check choices across STR, CHA, and INT. "
            "All represent different approaches to prove worthiness for this promotion."
        )

    return (
        f"FACTION PROMOTION TRIAL DIRECTIVE:\n"
        f"- Player challenges for rank [{target_title}] in [{faction_name}].\n"
        f"- Incumbent: {inc} (current holder of rank {target_rank}).\n"
        f"- Trial: {trial_desc}\n"
        f"- {choices_note}\n"
        f"- On success: narrate {inc} conceding defeat and the promotion being formally granted. "
        f"Set `faction_promotion_result` to 'success' in JSON outcome.\n"
        f"- On failure: {inc} retains rank. Tell the player to train harder and return. "
        f"Set `faction_promotion_result` to 'failure'. No permanent rep penalty on failure."
    )


# ---------------------------------------------------------------- NPC Affiliation
def get_npc_affiliation_chance(scen_key: str) -> float:
    """Return probability (0.0-1.0) that a newly generated NPC belongs to a faction."""
    from mechanics.world.locations.seeds import is_school_scenario
    if is_school_scenario(scen_key) or scenario_data.is_anomalous_high_school_scenario(scen_key):
        return 0.75
    return 0.40


def should_npc_have_faction(scen_key: str) -> bool:
    """Roll against faction affiliation probability for a newly generated NPC."""
    return random.random() < get_npc_affiliation_chance(scen_key)


# ---------------------------------------------------------------- Social Modifiers
def get_player_faction_social_modifier(player_faction_id: str, npc_faction_id: str,
                                       player_rep_score: int, is_rival: bool = False) -> int:
    """
    Return the social check modifier when interacting with an NPC based on faction alignment.
    Same faction: +2 | Rival faction: -2 to -3 | Unrelated: 0
    """
    if not player_faction_id or not npc_faction_id:
        return 0
    pid = (player_faction_id or "").strip().lower()
    nid = (npc_faction_id or "").strip().lower()
    if pid == nid:
        return 2
    if is_rival:
        tier_level = get_faction_tier(player_rep_score)["tier_level"]
        return -3 if tier_level <= -3 else -2
    return 0


# ---------------------------------------------------------------- LLM Context Formatting
def format_llm_faction_context(factions: List[Dict[str, Any]], max_items: int = 6,
                                player_faction_id: str = "", player_rank: int = 0,
                                player_title: str = "", include_standing: bool = True) -> str:
    """Compact FACTIONS block.

    include_standing=False drops the reputation tier/score and membership tag so the
    result is a stable roster (leaders / officers / rivals) suitable for the cached
    WORLD CANON prompt zone; pair it with `format_llm_faction_standings` in the
    volatile scene zone.
    """
    if not factions:
        return ""

    # Build a name lookup for compact rival display
    fac_name_map = {f.get("faction_id", ""): f.get("name", "") for f in factions}

    entries = []
    for f in factions[:max_items]:
        score = f.get("reputation_score", 0)
        tier = get_faction_tier(score)
        fname = f.get("name", "Unknown Faction")
        fid = f.get("faction_id", "")

        membership_str = ""
        if include_standing and player_faction_id and fid == player_faction_id and player_rank > 0:
            title = player_title or get_rank_title(f.get("hierarchy_template", "default"), player_rank)
            membership_str = f"|MEMBER:{title}"

        # Embed Rank-4 (top leader) and key officers globally — prevents LLM hallucination of leaders
        leader_str = ""
        officers_str = ""
        from mechanics.characters.races import format_race_display
        roster = f.get("leadership_roster") or []
        rank4_members = [r for r in roster if r.get("rank") == 4 and r.get("name") and not r.get("is_player")]
        if rank4_members:
            l_mem = rank4_members[0]
            l_race = f" ({format_race_display(l_mem['race'])})" if l_mem.get("race") else ""
            leader_str = f"|Leader:{l_mem['name']}{l_race}"
        sub_officers = []
        # Sort roster entries deterministically by rank desc, then name asc
        sorted_roster = sorted(
            [r for r in roster if r.get("rank") in (3, 2) and r.get("name") and not r.get("is_player") and not r.get("is_vacant")],
            key=lambda x: (-int(x.get("rank", 0)), str(x.get("name", "")).lower())
        )
        for r in sorted_roster:
            r_race = f", {format_race_display(r['race'])}" if r.get("race") else ""
            sub_officers.append(f"{r['name']} ({r.get('title', 'Officer')}{r_race})")
        if sub_officers:
            officers_str = "|Officers:" + ", ".join(sub_officers[:2])

        # Embed rival faction names compactly (up to 2) for diplomatic grounding
        rival_ids = f.get("rival_faction_ids") or []
        rival_names = [fac_name_map[r] for r in rival_ids[:2] if r in fac_name_map and fac_name_map[r]]
        rival_str = ("|Rivals:" + ",".join(rival_names)) if rival_names else ""

        if include_standing:
            entries.append(f"{fname} [{tier['name']}|{score:+d}{membership_str}{leader_str}{officers_str}{rival_str}]")
        else:
            details = f"{leader_str}{officers_str}{rival_str}".lstrip("|")
            entries.append(f"{fname} [{details}]" if details else fname)

    return "FACTIONS: " + "; ".join(entries)


def format_llm_faction_standings(factions: List[Dict[str, Any]], max_items: int = 10,
                                 player_faction_id: str = "", player_rank: int = 0,
                                 player_title: str = "") -> str:
    """Live reputation standings only (tier|score|membership) for the volatile scene zone."""
    if not factions:
        return ""
    entries = []
    for f in factions[:max_items]:
        score = f.get("reputation_score", 0)
        tier = get_faction_tier(score)
        membership_str = ""
        if player_faction_id and f.get("faction_id", "") == player_faction_id and player_rank > 0:
            title = player_title or get_rank_title(f.get("hierarchy_template", "default"), player_rank)
            membership_str = f"|MEMBER:{title}"
        entries.append(f"{f.get('name', 'Unknown Faction')} [{tier['name']}|{score:+d}{membership_str}]")
    return "FACTION STANDINGS: " + "; ".join(entries)


def format_llm_player_faction_block(faction: Dict[str, Any], player_rank: int,
                                    player_title: str) -> str:
    """Format a compact block about the player's pledged faction for injection into GM prompt."""
    if not faction or player_rank == 0:
        return ""
    fname = faction.get("name", "Unknown")
    score = faction.get("reputation_score", 0)
    tier = get_faction_tier(score)
    hq = faction.get("hq_location_id", "")
    hq_str = f" | HQ: {hq}" if hq else ""
    arch = infer_anomalous_faction_archetype(faction)
    tone_line = ""
    if arch == "cult_faction":
        tone_line = (
            "\nOUTLAW FACTION TONE DIRECTIVE (OCCULT CULT): Municipal officials, police, and licensed containment agents "
            "treat the player with guarded suspicion or outright hostility; keep Bureau doors shut unless masked by pretext. "
            "Among Cult initiates, adopt an esoteric liturgical and vessel-communion register, and treat Syndicate relic traffickers as profane rivals."
        )
    elif arch == "clandestine_faction":
        tone_line = (
            "\nOUTLAW FACTION TONE DIRECTIVE (CLANDESTINE SYNDICATE): Municipal officials, police, and licensed containment agents "
            "treat the player as an unlicensed black-market operator; keep Bureau channels hostile unless handled off-the-books. "
            "Among Syndicate personnel, use a clipped, transactional noir register focused on leverage, cutouts, and custody, treating Cult zealots as dangerous liabilities."
        )
    return (
        f"PLAYER FACTION MEMBERSHIP: {fname} [{tier['name']}|{score:+d}] "
        f"Rank {player_rank}: {player_title}{hq_str}{tone_line}"
    )
