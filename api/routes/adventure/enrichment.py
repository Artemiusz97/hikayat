from __future__ import annotations

import json
import re
import sqlite3
import db
import game_engine
from content import scenario_data
from content import character_data as cd
from typing import Any
from db import adb
from content.scenario_data import get_scenario_display_name
from mechanics.combat.loadouts import ensure_combatant_loadout
from mechanics.narrative.quests.campaign_spine import PLACEHOLDER_ACTOR_RE
from mechanics.narrative.scene.dossier_compiler import resolve_quest_npc_fallback_gender
from mechanics.characters.races import roll_scenario_npc_race
from mechanics.world import resolve_scene_merchant_ui_state
from mechanics.characters.rosters.origin_mode import is_child_player_profile
from mechanics.characters.rosters.roster_tags import is_child_record
from mechanics.characters.physical_state import (
    ACCESSORY_AND_OUTERWEAR_SLOTS as _HUD_ACC_SLOTS,
    actor_key_matches,
    compute_clothing_summary_badge,
    find_player_actor_key,
    match_actor_key,
)
from mechanics.intimacy.intimate_excitement import (
    derive_excitement_status_key,
    extract_worn_garment_summary,
    has_blocking_lower_garment,
    is_in_refractory_cooldown,
)
from mechanics.social.drives import (
    STAGE_KEY_MAP,
    STAGE_KEY_TO_CODE,
    get_visible_drive_tag,
    normalize_stage_code,
)
from ...deps import (
    enrich_choices_with_odds,
    logger,
    manager,
    project_campaign_bridge_fields,
    resolve_session_ui_language,
)
from .in_flight import (
    _LAST_TURN_ERRORS,
    _get_active_in_flight_turn,
)

_UNNAMED_ACTOR_TOKENS: frozenset[str] = frozenset(
    {
        "stranger", "crowd", "passerby", "bystander", "unknown", "someone", "figure",
        "somebody", "pedestrian", "onlooker", "shadow", "voice", "unnamed", "anonymous",
        "man", "woman", "boy", "girl", "person",
    }
)


def _is_unnamed_or_generic_actor(name: str, npc_dict: dict[str, Any]) -> bool:
    clean = str(name or "").strip()
    if not clean or PLACEHOLDER_ACTOR_RE.search(clean):
        return True
    if bool(
        npc_dict.get("is_monster")
        or npc_dict.get("is_enemy")
        or npc_dict.get("is_anomalous_entity")
        or npc_dict.get("npc_type") == "anomaly"
        or npc_dict.get("social_role_type") == "anomaly"
        or npc_dict.get("anomalous_npc_tag") == "anomaly_entity"
    ):
        return True
    low = clean.lower()
    if low.startswith(("a ", "an ", "the ", "unnamed ", "unknown ")):
        return True
    words = set(re.sub(r"[^a-z]+", " ", low).split())
    return bool(words & _UNNAMED_ACTOR_TOKENS)


def _sanitize_enemy_telegraph_view(e_view: dict) -> None:
    """Strips internal raw interrupt HP thresholds while keeping qualitative stagger_pct."""
    tel = e_view.get("telegraphed_skill")
    if isinstance(tel, dict) and tel:
        if "stagger_pct" not in e_view or e_view.get("stagger_pct") is None:
            thr = max(1, int(tel.get("interrupt_threshold", 1) or 1))
            acc = max(0, int(tel.get("accumulated_interrupt_damage", 0) or 0))
            e_view["stagger_pct"] = max(0, min(100, int(round((acc / float(thr)) * 100))))
        else:
            e_view["stagger_pct"] = max(0, min(100, int(e_view.get("stagger_pct", 0) or 0)))
        sanitized_tel = dict(tel)
        sanitized_tel.pop("interrupt_threshold", None)
        sanitized_tel.pop("accumulated_interrupt_damage", None)
        e_view["telegraphed_skill"] = sanitized_tel


def _clean_affinity_list(raw: Any) -> list[str]:
    if not isinstance(raw, (list, tuple, set)):
        return []
    out: list[str] = []
    seen: set[str] = set()
    for item in raw:
        val = str(item or "").strip()
        low = val.lower()
        if not val or val == "?" or low in seen:
            continue
        seen.add(low)
        out.append(val)
    return out


def _merge_affinity_lists(*sources: Any) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for src in sources:
        for val in _clean_affinity_list(src):
            low = val.lower()
            if low not in seen:
                seen.add(low)
                out.append(val)
    return out


def _resolve_localized_catalog_name(
    entry: dict[str, Any] | None,
    lang: str,
    fallback: str = "",
) -> str:
    if isinstance(entry, dict):
        locs = entry.get("locales") if isinstance(entry.get("locales"), dict) else {}
        loc_entry = locs.get(lang) or locs.get("en")
        if isinstance(loc_entry, dict) and loc_entry.get("name"):
            return str(loc_entry["name"]).strip()
        if entry.get("display_name"):
            return str(entry["display_name"]).strip()
    return str(fallback or "").strip()


def _sanitize_enemy_hud_view(
    raw_e: dict[str, Any],
    *,
    is_anom_hud: bool,
    debug_reveal_all: bool,
    show_enemy_intent: bool,
    hud_lang: str,
    bestiary_records: dict[str, dict[str, Any]],
    orig_enemy_weak_map: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Applies unified all-scenario Fog-of-War sanitization and UI field projection without mutating raw DB dicts."""
    from localization import translate_affix
    from mechanics.enemies.bestiary import compute_bestiary_stage
    from mechanics.enemies.catalog import get_role, get_species
    from mechanics.enemies.equipment import build_carried_consumable_cues, build_visible_gear_summary
    from mechanics.narrative.scene.choice_generator import extract_boss_overcast_telegraph

    raw_nm = str(raw_e.get("name") or "").strip()
    raw_w_clean = _clean_affinity_list(raw_e.get("weaknesses"))
    raw_r_clean = _clean_affinity_list(raw_e.get("resistances"))
    raw_i_clean = _clean_affinity_list(raw_e.get("immunities"))
    hid_w = str(raw_e.get("hidden_weakness") or "").strip()
    if raw_nm:
        orig_w_map = list(raw_w_clean)
        if hid_w and hid_w != "?" and hid_w.lower() not in {x.lower() for x in orig_w_map}:
            orig_w_map.append(hid_w)
        orig_enemy_weak_map[raw_nm] = {
            "weaknesses": orig_w_map,
            "resistances": list(raw_r_clean),
            "immunities": list(raw_i_clean),
        }

    e_view = dict(raw_e)
    if is_anom_hud:
        from mechanics.combat.awakened_resonance import init_enemy_stability_profile
        from mechanics.world.folklore.folklore_mechanics import get_enemy_tether_state

        if int(e_view.get("hp", 1) or 0) > 0 and e_view.get("max_stability") is None:
            init_enemy_stability_profile(e_view)
        e_view["is_breached"] = bool(e_view.get("is_breached"))
        e_view["breached_turns_left"] = int(e_view.get("breached_turns_left", 0) or 0)
        ts = get_enemy_tether_state(e_view)
        if ts:
            is_sealed = bool(ts.get("sealed") or e_view.get("tether_sealed"))
            e_view["tether_sealed"] = is_sealed
            bp_rev = bool((e_view.get("anomaly_blueprint") or {}).get("dossier_revealed"))
            if (
                e_view.get("dossier_revealed")
                or bp_rev
                or e_view.get("tether_reformed_once")
                or ts.get("reformed_once")
                or is_sealed
            ):
                e_view["tether_vessel_name"] = str(ts.get("vessel_name") or "")

    # Strip raw anomaly blueprint, taboo/protocol internals, and unrevealed tether_state under Fog-of-War.
    if not debug_reveal_all:
        for _secret_key in (
            "anomaly_blueprint",
            "taboo",
            "taboo_rule",
            "containment_protocol",
            "exploit_keywords",
            "tether_state",
        ):
            e_view.pop(_secret_key, None)

    # Capture visible gear & consumable cues from raw enemy before stripping internal JSON envelopes.
    raw_vg = raw_e.get("visible_gear")
    if isinstance(raw_vg, dict):
        visible_gear = {
            "weapon": str(raw_vg.get("weapon")).strip() if raw_vg.get("weapon") else None,
            "offhand": str(raw_vg.get("offhand")).strip() if raw_vg.get("offhand") else None,
            "armor": str(raw_vg.get("armor")).strip() if raw_vg.get("armor") else None,
        }
    else:
        visible_gear = build_visible_gear_summary(
            raw_e.get("equipped_items"),
            raw_e.get("weapon_profile"),
            raw_e.get("armor_profile"),
        )
    raw_cues = raw_e.get("carried_consumable_cues")
    if isinstance(raw_cues, list) and (raw_cues or not raw_e.get("carried_consumables")):
        consumable_cues = [str(c).strip() for c in raw_cues if str(c or "").strip()]
    else:
        consumable_cues = build_carried_consumable_cues(raw_e.get("carried_consumables"))

    # Strip internal raw gear/consumable envelopes and npc_identity.intrinsic_profile numbers.
    e_view.pop("equipped_items", None)
    e_view.pop("carried_consumables", None)
    raw_npc_id = e_view.get("npc_identity")
    if isinstance(raw_npc_id, dict):
        npc_id_copy = dict(raw_npc_id)
        npc_id_copy.pop("intrinsic_profile", None)
        e_view["npc_identity"] = npc_id_copy

    # Unified all-scenario Fog-of-War affinity projection.
    rev_w = _merge_affinity_lists(raw_e.get("revealed_weaknesses"), raw_e.get("discovered_weaknesses"))
    rev_r = _merge_affinity_lists(raw_e.get("revealed_resistances"), raw_e.get("discovered_resistances"))
    rev_i = _merge_affinity_lists(raw_e.get("revealed_immunities"), raw_e.get("discovered_immunities"))
    all_w_pool = list(raw_w_clean)
    if hid_w and hid_w != "?":
        is_hid_rev = bool(
            raw_e.get("hidden_weakness_revealed")
            or hid_w.lower() in {x.lower() for x in rev_w}
        )
        if hid_w.lower() not in {x.lower() for x in all_w_pool}:
            all_w_pool.append(hid_w)
        if is_hid_rev or debug_reveal_all:
            if hid_w.lower() not in {x.lower() for x in rev_w}:
                rev_w.append(hid_w)
        else:
            rev_w = [x for x in rev_w if x.lower() != hid_w.lower()]
            e_view["hidden_weakness"] = "?"

    if debug_reveal_all:
        disp_w = _merge_affinity_lists(rev_w, all_w_pool)
        disp_r = _merge_affinity_lists(rev_r, raw_r_clean)
        disp_i = _merge_affinity_lists(rev_i, raw_i_clean)
        e_view["weaknesses"] = list(disp_w)
        e_view["resistances"] = list(disp_r)
        e_view["immunities"] = list(disp_i)
        e_view["revealed_weaknesses"] = list(disp_w)
        e_view["revealed_resistances"] = list(disp_r)
        e_view["revealed_immunities"] = list(disp_i)
        e_view["discovered_weaknesses"] = list(disp_w)
        e_view["discovered_resistances"] = list(disp_r)
        e_view["discovered_immunities"] = list(disp_i)
    else:
        rev_w_low = {x.lower() for x in rev_w}
        rev_r_low = {x.lower() for x in rev_r}
        rev_i_low = {x.lower() for x in rev_i}
        unrev_w = sum(1 for x in all_w_pool if x.lower() not in rev_w_low)
        unrev_r = sum(1 for x in raw_r_clean if x.lower() not in rev_r_low)
        unrev_i = sum(1 for x in raw_i_clean if x.lower() not in rev_i_low)
        disp_w = list(rev_w) + (["?"] * unrev_w)
        disp_r = list(rev_r) + (["?"] * unrev_r)
        disp_i = list(rev_i) + (["?"] * unrev_i)
        e_view.pop("weaknesses", None)
        e_view.pop("resistances", None)
        e_view.pop("immunities", None)
        e_view["revealed_weaknesses"] = list(rev_w)
        e_view["revealed_resistances"] = list(rev_r)
        e_view["revealed_immunities"] = list(rev_i)
        if "discovered_weaknesses" in e_view:
            e_view["discovered_weaknesses"] = list(rev_w)
        if "discovered_resistances" in e_view:
            e_view["discovered_resistances"] = list(rev_r)
        if "discovered_immunities" in e_view:
            e_view["discovered_immunities"] = list(rev_i)

    e_view["display_weaknesses"] = disp_w
    e_view["display_resistances"] = disp_r
    e_view["display_immunities"] = disp_i

    _sanitize_enemy_telegraph_view(e_view)
    boss_overcast_tel = extract_boss_overcast_telegraph(e_view)
    e_view["boss_overcast_telegraph"] = boss_overcast_tel

    phys = raw_e.get("physiology") if isinstance(raw_e.get("physiology"), dict) else {}
    species_id = str(raw_e.get("species_id") or "").strip() or None
    role_id = str(raw_e.get("role_id") or "").strip() or None
    sp_entry = get_species(species_id) if species_id else None
    role_entry = get_role(role_id) if role_id else None

    e_view["species_id"] = species_id
    e_view["species_label"] = _resolve_localized_catalog_name(
        sp_entry,
        hud_lang,
        str(raw_e.get("species_label") or species_id or ""),
    )
    e_view["role_id"] = role_id
    e_view["role_label"] = _resolve_localized_catalog_name(
        role_entry,
        hud_lang,
        str(raw_e.get("role_label") or role_id or ""),
    )
    e_view["gear_mode"] = str(raw_e.get("gear_mode") or "armed").strip().lower()
    e_view["size_class"] = str(raw_e.get("size_class") or phys.get("size_class") or "medium").strip().lower()
    e_view["locomotion"] = str(raw_e.get("locomotion") or phys.get("locomotion") or "bipedal").strip().lower()
    e_view["appearance_cue"] = str(raw_e.get("appearance_cue") or "").strip()
    e_view["visible_gear"] = visible_gear
    e_view["carried_consumable_cues"] = consumable_cues

    raw_affixes = raw_e.get("affixes")
    if isinstance(raw_affixes, list) and raw_affixes:
        e_view["localized_affixes"] = [translate_affix(str(a), hud_lang) for a in raw_affixes if a]
    else:
        e_view["localized_affixes"] = [str(a) for a in (raw_e.get("localized_affixes") or ()) if a]

    tel_skill = e_view.get("telegraphed_skill")
    has_armed_boss_tel = bool(
        boss_overcast_tel
        or (isinstance(tel_skill, dict) and tel_skill)
        or e_view.get("supreme_skill_armed")
    )
    suppressed_dormant_intents: set[str] = set()
    if not has_armed_boss_tel:
        sup_name_low = str(raw_e.get("supreme_skill_name") or "").strip().lower()
        sup_label_low = str(raw_e.get("supreme_skill_label") or "").strip().lower()
        if sup_name_low:
            suppressed_dormant_intents.update((sup_name_low, f"charging {sup_name_low}"))
        if sup_label_low:
            suppressed_dormant_intents.add(sup_label_low)
        cur_intent_low = str(e_view.get("intent") or "").strip().lower()
        if cur_intent_low and cur_intent_low in suppressed_dormant_intents:
            e_view["intent"] = None
    telegraphed_move_name: str | None = None
    if show_enemy_intent or has_armed_boss_tel:
        candidates = (
            (tel_skill.get("skill_name") or tel_skill.get("name")) if isinstance(tel_skill, dict) else None,
            (boss_overcast_tel.get("skill_name") or boss_overcast_tel.get("name")) if isinstance(boss_overcast_tel, dict) else None,
            raw_e.get("telegraphed_move_name"),
            raw_e.get("intent") if show_enemy_intent else raw_e.get("supreme_skill_name"),
        )
        for cand in candidates:
            cand_str = str(cand or "").strip()
            if not cand_str:
                continue
            if suppressed_dormant_intents and cand_str.lower() in suppressed_dormant_intents:
                continue
            telegraphed_move_name = cand_str
            break
    e_view["telegraphed_move_name"] = telegraphed_move_name
    e_view["npc_capable"] = bool(raw_e.get("npc_capable"))
    e_view["bestiary_stage"] = (
        compute_bestiary_stage(bestiary_records.get(species_id))
        if species_id
        else "undiscovered"
    )
    e_view["threat_gap_tier"] = str(raw_e["threat_gap_tier"]) if raw_e.get("threat_gap_tier") else None
    return e_view


def heal_session_before_projection(
    session: dict | None,
    session_id: int | None = None,
) -> list | None:
    """Explicitly runs idempotent session self-healing writes (agent roster & starter quarters) outside ReadUnitOfWork."""
    if not session or not isinstance(session, dict):
        return None
    sid_val = int(session_id if session_id is not None else (session.get("id") or 0))
    if sid_val <= 0:
        return None

    pre_agent_roster = None
    if scenario_data.is_anomalous_incursions_scenario(session.get("scenario", "")):
        raw_r = session.get("anomalous_agent_roster")
        if not isinstance(raw_r, list) or not raw_r:
            try:
                from mechanics.characters.rosters.agent_roster import ensure_anomalous_agent_roster
                pre_agent_roster = ensure_anomalous_agent_roster(sid_val, str(session.get("scenario") or ""))
                if isinstance(pre_agent_roster, list):
                    session["anomalous_agent_roster"] = pre_agent_roster
            except Exception:
                pre_agent_roster = []
    try:
        from mechanics.characters.rosters.employment_policy import heal_invalid_teen_civilian_employment
        from mechanics.characters.rosters.roster_tags import is_school_scenario

        scen_str = str(session.get("scenario") or "")
        if is_school_scenario(scen_str):
            heal_invalid_teen_civilian_employment(sid_val, scen_key=scen_str, session=session)
    except Exception:
        pass
    try:
        from mechanics.characters.rosters.origin_mode import resolve_player_age_profile
        from mechanics.narrative.quests.bounty import cleanup_stale_adult_school_bounties
        from mechanics.phone.gossip_feed import cleanup_stale_campus_gossip_for_adult

        if not resolve_player_age_profile(session).get("is_student"):
            cleanup_stale_adult_school_bounties(sid_val, session=session)
            cleanup_stale_campus_gossip_for_adult(sid_val, session=session)
    except Exception:
        pass
    try:
        from mechanics.world.locations import is_anomalous_realty_scenario
        if is_anomalous_realty_scenario(str(session.get("scenario") or "")):
            if not any(p.get("is_starter") for p in db.get_player_properties(sid_val)):
                db.grant_or_relocate_starter_quarters(sid_val)
    except Exception:
        pass
    try:
        from mechanics.world.venues.venue_seeder import (
            ensure_roaming_merchants_seeded,
            ensure_venue_staff_seeded,
        )

        _heal_scen = str(session.get("scenario") or "")
        _heal_turn = int(session.get("turn_count") or 0)
        ensure_roaming_merchants_seeded(
            sid_val,
            scen_key=_heal_scen,
            turn_number=_heal_turn,
            session=session,
        )
        _heal_nid = str(session.get("current_node_id") or "").strip()
        if _heal_nid:
            ensure_venue_staff_seeded(
                sid_val,
                _heal_nid,
                scen_key=_heal_scen,
                current_day=int(session.get("current_day") or 1),
                turn_number=_heal_turn,
                session=session,
            )
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        pass
    return pre_agent_roster


def _flush_projection_pending_writes(session_id: int, pending_writes: dict[str, Any]) -> None:
    if session_id <= 0 or not pending_writes:
        return
    try:
        with db.UnitOfWork():
            if "choices" in pending_writes:
                db.update_session(session_id, choices=pending_writes["choices"])
            if "merchant" in pending_writes:
                db.save_merchant_state(session_id, pending_writes["merchant"])
    except Exception:
        pass


def enrich_session_for_client(
    session: dict,
    user_id: int,
    ui_lang: str | None = None,
    *,
    read_only: bool = False,
    preloaded_settings: dict | None = None,
    preloaded_char: dict | None = None,
    preloaded_inv: list | None = None,
    preloaded_pacts: list[dict] | None = None,
    preloaded_physical_state: dict | None = None,
    pre_agent_roster: list | None = None,
    pre_healed: bool = False,
    debug_reveal_all: bool = False,
    include_personal_calendar: bool = True,
) -> dict:
    """Enriches session payload under a single ReadUnitOfWork (pure when read_only=True)."""
    if not session or not isinstance(session, dict):
        return session

    sid_val = int(session.get("id") or 0)
    eff_agent_roster = pre_agent_roster
    if not read_only and sid_val > 0 and not pre_healed:
        healed_roster = heal_session_before_projection(session, sid_val)
        if eff_agent_roster is None:
            eff_agent_roster = healed_roster

    pending_writes: dict[str, Any] | None = None if read_only else {}
    with db.ReadUnitOfWork():
        enriched = _enrich_session_for_client_body(
            session,
            user_id,
            ui_lang=ui_lang,
            read_only=read_only,
            pre_agent_roster=eff_agent_roster,
            pending_writes=pending_writes,
            preloaded_settings=preloaded_settings,
            preloaded_char=preloaded_char,
            preloaded_inv=preloaded_inv,
            preloaded_pacts=preloaded_pacts,
            preloaded_physical_state=preloaded_physical_state,
            debug_reveal_all=debug_reveal_all,
            include_personal_calendar=include_personal_calendar,
        )

    if not read_only and sid_val > 0 and pending_writes:
        _flush_projection_pending_writes(sid_val, pending_writes)
    return enriched


_enrich_session_for_client = enrich_session_for_client


def _enrich_session_for_client_body(
    session: dict,
    user_id: int,
    ui_lang: str | None = None,
    *,
    read_only: bool = False,
    pre_agent_roster: list | None = None,
    pending_writes: dict[str, Any] | None = None,
    preloaded_settings: dict | None = None,
    preloaded_char: dict | None = None,
    preloaded_inv: list | None = None,
    preloaded_pacts: list[dict] | None = None,
    preloaded_physical_state: dict | None = None,
    debug_reveal_all: bool = False,
    include_personal_calendar: bool = True,
) -> dict:
    """Enriches session payload with odds, party vitals, combat state, formatted time, fallback flags, and categorized combat decks."""
    if not session or not isinstance(session, dict):
        return session

    session = dict(session)
    session.pop("prompt_epoch", None)
    uid = user_id or session.get("host_user_id") or 0

    from mechanics.combat import is_in_combat
    from mechanics.world.locations import location_has_faction_hq
    in_combat = bool(is_in_combat(session))
    session["is_in_combat"] = in_combat

    raw_choices = session.get("choices") or []
    user_settings = (
        dict(preloaded_settings)
        if preloaded_settings is not None
        else (db.get_settings(uid) if uid else {})
    )
    char = (
        dict(preloaded_char)
        if preloaded_char is not None
        else (db.get_character(uid, session_id=session.get("id"), settings=user_settings) if uid else None)
    )
    if preloaded_settings is None and char and char.get("user_id") and int(char["user_id"]) != int(uid):
        user_settings = db.get_settings(char["user_id"])
    try:
        from mechanics.characters.rosters.origin_mode import resolve_player_age_profile

        session["player_profile"] = resolve_player_age_profile(session, char)
    except Exception:
        pass
    char_inv = (
        [dict(it) if isinstance(it, dict) else it for it in preloaded_inv]
        if preloaded_inv is not None
        else ((db.get_inventory(uid, char=char) or []) if (uid and char) else [])
    )
    if not raw_choices or any(not isinstance(c, dict) for c in raw_choices):
        raw_choices = game_engine.sanitize_and_diversify_choices(
            raw_choices,
            scenario=scenario_data.resolve_scenario_key(session.get("scenario")),
            location=session.get("current_location", ""),
            char={**char, "_preloaded_inventory": char_inv} if char else None,
            dialogue_partner=session.get("dialogue_partner"),
            current_npcs=session.get("current_npcs", []),
            session_id=session.get("id"),
            session=session,
        )
    else:
        raw_choices = [dict(c) for c in raw_choices if isinstance(c, dict)]

    from mechanics.social.conversation.conversation_choices import (
        ensure_active_dialogue_exit_choice,
        has_dialogue_exit_choice,
    )
    had_exit = has_dialogue_exit_choice(raw_choices)
    if not had_exit:
        healed_choices = ensure_active_dialogue_exit_choice(raw_choices, session=session)
        if has_dialogue_exit_choice(healed_choices):
            if not read_only and session.get("id") and isinstance(pending_writes, dict):
                pending_writes["choices"] = healed_choices
            raw_choices = healed_choices

    session["choices"] = enrich_choices_with_odds(
        raw_choices,
        uid,
        session=session,
        char=char,
        user_settings=user_settings,
        inv=char_inv,
    )

    from mechanics.stealth import project_stealth_state_for_user, get_alert_badge_data
    st_client = project_stealth_state_for_user(session, uid)
    session["stealth_state"] = st_client
    session["stealth_badge"] = get_alert_badge_data(
        st_client.get("detection_meter", 0),
        is_hidden=st_client.get("is_hidden", False),
    )

    scen_key_check = scenario_data.resolve_scenario_key(session.get("scenario"))
    from content.scenario_data import is_nsfw_scenario, get_scenario_tags
    from mechanics.phone import get_phone_branding, scenario_has_smartphone
    session["is_nsfw"] = is_nsfw_scenario(scen_key_check)
    session["scenario_tags"] = get_scenario_tags(scen_key_check)
    session["scenario_display_name"] = get_scenario_display_name(scen_key_check)
    session["smartphone_available"] = bool(scenario_has_smartphone(scen_key_check))
    _ui_lang_check = str(
        (user_settings or {}).get("ui_language")
        or (user_settings or {}).get("language")
        or session.get("ui_language")
        or session.get("language")
        or "en"
    )
    _ph_branding_hint = get_phone_branding(scen_key_check, session=session, language=_ui_lang_check)
    session["phone_device_key"] = str(_ph_branding_hint.get("device_key") or "smartphone")
    session["phone_device_name"] = str(_ph_branding_hint.get("device_name") or "📱 Smartphone")
    current_loc_check = str(session.get("current_location") or "")
    from mechanics.system.time_engine import get_location_sleep_context
    session["sleep_context"] = get_location_sleep_context(
        current_loc_check,
        props=session.get("physical_state", {}).get("props") if isinstance(session.get("physical_state"), dict) else None,
        scenario=scen_key_check,
        session_id=session.get("id"),
    )
    sid_int = int(session.get("id") or 0)
    merchant_state = session.get("merchant") or {}
    if isinstance(merchant_state, dict) and merchant_state.get("is_faction_quartermaster") and sid_int > 0:
        at_faction_hq = bool(
            location_has_faction_hq(current_loc_check, session_id=sid_int)
            or db.get_faction_by_hq(sid_int, current_loc_check)
        )
        if not at_faction_hq:
            cleaned_merch = dict(merchant_state)
            cleaned_merch["is_faction_quartermaster"] = False
            cleaned_merch["active"] = False
            session["merchant"] = cleaned_merch
            if not read_only and isinstance(pending_writes, dict):
                pending_writes["merchant"] = cleaned_merch

    merch_ui = resolve_scene_merchant_ui_state(
        session,
        session_id=sid_int,
        in_combat=in_combat,
    )
    staff_keeper_name = str(((merch_ui.get("staff_npc") or {}).get("name")) or "").strip()

    session["merchant_available"] = bool(merch_ui["available"])
    session["merchant_action_label"] = str(merch_ui["action_label"])
    session["shop_closed_visible"] = bool(merch_ui["shop_closed_visible"])
    session["shop_closed_reason"] = str(merch_ui["shop_closed_reason"])
    session["shop_closed_message"] = str(merch_ui["shop_closed_message"])
    session["staff_keeper"] = staff_keeper_name

    _raw_day = session.get("current_day")
    if _raw_day is None or (isinstance(_raw_day, str) and not _raw_day.strip()):
        _raw_day = session.get("day", 1)
    day = int(_raw_day or 1)
    _raw_min = session.get("current_minute")
    if _raw_min is None or (isinstance(_raw_min, str) and not _raw_min.strip()):
        _raw_min = session.get("minute_of_day")
    try:
        minute = 480 if (_raw_min is None or (isinstance(_raw_min, str) and not _raw_min.strip())) else int(_raw_min)
    except (TypeError, ValueError):
        minute = 480
    from mechanics.world.presence.schedule_blocks import get_time_block_key
    _cur_drive_block = get_time_block_key(minute)
    try:
        from mechanics.system.time_engine import get_day_of_week, get_time_of_day_phase, resolve_session_season_key
        from mechanics.world.presence.world_schedule import is_weekend
        day_name = get_day_of_week(day)
        phase_name, _, _ = get_time_of_day_phase(minute, season=resolve_session_season_key(session, day))
        weekend_flag = bool(is_weekend(day))
    except Exception:
        _days = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
        _didx = max(0, day - 1) % 7
        day_name = _days[_didx]
        phase_name = "Day"
        weekend_flag = _didx in (5, 6)
    session["day_name"] = day_name
    session["is_weekend"] = weekend_flag
    session["time_of_day"] = phase_name
    session["formatted_time"] = f"{day_name} • {(minute // 60) % 24:02d}:{minute % 60:02d}"
    try:
        from mechanics.stealth import is_stealth_context_warranted
        session["stealth_available"] = bool(is_stealth_context_warranted(session))
    except Exception:
        session["stealth_available"] = True

    narr_lower = str(session.get("narrative") or "").lower()

    # Also inspect latest history entry for fallback markers
    hist = session.get("history") or []
    last_hist_narr = ""
    last_hist_is_fallback = False
    if hist and isinstance(hist[-1], dict):
        last_hist_narr = str(
            hist[-1].get("outcome_narrative")
            or hist[-1].get("narrative")
            or ""
        ).lower()
        last_hist_is_fallback = bool(
            hist[-1].get("is_fallback")
            or hist[-1].get("_is_fallback_narrative")
        )

    non_exit_choices = [
        c for c in (session.get("choices") or [])
        if isinstance(c, dict)
        and not c.get("_pinned_dialogue_exit")
        and c.get("intent") != "dialogue_exit"
    ]
    all_choices_fallback_on_empty_narr = bool(
        not narr_lower
        and not last_hist_narr
        and non_exit_choices
        and all(
            c.get("is_fallback") and not c.get("_deterministic_supplement")
            for c in non_exit_choices
        )
    )

    fallback_keywords = (
        "threads of fate shimmer",
        "temporary fallback",
        "fallback generation",
        "llm connection failed",
        "deliberate intent",
        "carefully observe the surroundings",
        "the atmosphere settles around",
    )
    has_fallback_narrative = any(
        phrase in narr_lower or phrase in last_hist_narr
        for phrase in fallback_keywords
    )
    session["is_fallback_generation"] = bool(
        session.get("is_fallback_generation")
        or last_hist_is_fallback
        or all_choices_fallback_on_empty_narr
        or has_fallback_narrative
    )

    # Heuristic truncation detection:
    # Flag turns where prose is unusually brief (< 180 chars with <= 1 sentence)
    # or ended abruptly without terminal punctuation, on turns with prior history.
    narr_clean = str(session.get("narrative") or "").strip()
    narr_plain = re.sub(r"<ref\b[^>]*>([\s\S]*?)</ref>", r"\1", narr_clean, flags=re.IGNORECASE).strip()
    narr_plain = re.sub(r"</?ref\b[^>]*$", "", narr_plain, flags=re.IGNORECASE).strip()
    is_truncated = False
    if narr_plain and len(hist) > 0 and not session["is_fallback_generation"]:
        sentences = [s for s in re.split(r'[.!?。！？]+', narr_plain) if s.strip()]
        if len(narr_plain) < 140 and len(sentences) <= 1 and narr_plain[-1] not in ('.', '!', '?', '…', '"', "'", '”', '’', '*', ')', ']', '。', '！', '？'):
            is_truncated = True
        elif len(narr_plain) >= 20 and narr_plain[-1] not in ('.', '!', '?', '…', '"', "'", '”', '’', '*', ')', ']', '。', '！', '？'):
            is_truncated = True
    session["is_truncated_generation"] = bool(session.get("is_truncated_generation") or is_truncated)

    scen_key_hud = scenario_data.resolve_scenario_key(session.get("scenario"))
    is_anom_hud = scenario_data.is_anomalous_incursions_scenario(scen_key_hud)
    hud_lang_early = resolve_session_ui_language(session, user_settings=user_settings, ui_lang=ui_lang)
    _raw_sei = (user_settings or {}).get("show_enemy_intent", 1)
    show_enemy_intent_hud = bool(int(1 if _raw_sei is None else _raw_sei))
    _orig_enemy_weak_map: dict[str, dict[str, Any]] = {}
    _bestiary_records_hud: dict[str, dict[str, Any]] = {}
    if sid_int > 0 and any(
        isinstance(raw_e, dict) and raw_e.get("species_id")
        for raw_e in (session.get("nearby_enemies") or ())
    ):
        _bestiary_records_hud = db.get_session_bestiary_records(sid_int)

    if is_anom_hud:
        from mechanics.combat.awakened_resonance import get_actor_resonance_pips
        session["ult_pips"] = get_actor_resonance_pips(session, uid)
        session["max_ult_pips"] = 3
        if uid and session.get("id"):
            try:
                from mechanics.magic.pacts import (
                    compute_tithe_status_for_contract,
                    get_pact_slot_capacity,
                    get_patron_by_id,
                    resolve_patron_dwelling_link,
                )
                _act_pacts = (
                    preloaded_pacts
                    if preloaded_pacts is not None
                    else db.get_player_active_pacts(int(session["id"]), int(uid))
                )
                _tithe_due_soon = False
                if _act_pacts:
                    _w_nodes_hud = db.get_session_world_nodes(int(session["id"])) or []
                    _inv_hud = db.get_inventory(int(uid)) or []
                    for _pr_hud in _act_pacts:
                        _pat_hud = get_patron_by_id(
                            str(_pr_hud.get("patron_id") or ""),
                            scenario_or_key=session.get("scenario"),
                            contained_records=list(session.get("contained_anomalies_log") or []),
                        )
                        if not _pat_hud:
                            continue
                        _ts_hud = compute_tithe_status_for_contract(
                            _pr_hud,
                            _pat_hud,
                            session,
                            char or {},
                            inventory=_inv_hud,
                            dwelling_link=resolve_patron_dwelling_link(
                                str(_pr_hud.get("patron_id") or ""),
                                _w_nodes_hud,
                                scenario_or_key=session.get("scenario"),
                            ),
                        )
                        if _ts_hud["needs_tribute"] and (
                            _ts_hud["is_overdue"]
                            or (_ts_hud["due_in_days"] is not None and _ts_hud["due_in_days"] <= 1)
                        ):
                            _tithe_due_soon = True
                            break
                session["contracts_hud"] = {
                    "enabled": True,
                    "slot_used": len(_act_pacts),
                    "slot_capacity": get_pact_slot_capacity(char or {}),
                    "has_breach": any(int(r.get("breach_stage") or 0) > 0 or int(r.get("unpaid_blood_debt") or 0) > 0 for r in _act_pacts),
                    "tithe_due_soon": _tithe_due_soon,
                }
            except Exception:
                pass
        session["player_3axis"] = (
            {
                "attribute": char.get("attribute") or None,
                "combat_archetype": char.get("combat_archetype") or None,
                "ability_medium": char.get("ability_medium") or None,
            }
            if char
            else ({"attribute": None, "combat_archetype": None, "ability_medium": None} if uid else None)
        )

        # Active Construct status pill
        construct_info = None
        for cand_npc in list(session.get("current_npcs") or []) + list(session.get("party_npcs") or []) + list(session.get("_active_constructs") or []):
            if isinstance(cand_npc, dict) and cand_npc.get("is_summon") and int(cand_npc.get("hp", 0) or 0) > 0:
                q_act = cand_npc.get("queued_windup") or cand_npc.get("queued_construct_action")
                construct_info = {
                    "name": str(cand_npc.get("name") or "Construct"),
                    "hp": int(cand_npc.get("hp", 0) or 0),
                    "max_hp": max(1, int(cand_npc.get("max_hp", 1) or 1)),
                    "windup_skill": (q_act.get("skill_name") or q_act.get("name")) if isinstance(q_act, dict) else None,
                }
                break
        session["construct_status"] = construct_info

    # Unified all-scenario enemy Fog-of-War sanitization & UI projection without mutating DB dicts.
    if isinstance(session.get("nearby_enemies"), list):
        session["nearby_enemies"] = [
            _sanitize_enemy_hud_view(
                raw_e,
                is_anom_hud=is_anom_hud,
                debug_reveal_all=bool(debug_reveal_all),
                show_enemy_intent=show_enemy_intent_hud,
                hud_lang=hud_lang_early,
                bestiary_records=_bestiary_records_hud,
                orig_enemy_weak_map=_orig_enemy_weak_map,
            )
            if isinstance(raw_e, dict)
            else raw_e
            for raw_e in session["nearby_enemies"]
        ]

    if isinstance(session.get("combat_boss_telegraph"), dict):
        scrubbed_bt: dict = {}
        for bt_k, bt_v in session["combat_boss_telegraph"].items():
            if isinstance(bt_v, dict):
                bt_copy = dict(bt_v)
                if "stagger_pct" not in bt_copy or bt_copy.get("stagger_pct") is None:
                    thr = max(1, int(bt_copy.get("interrupt_threshold", 1) or 1))
                    acc = max(0, int(bt_copy.get("accumulated_interrupt_damage", 0) or 0))
                    bt_copy["stagger_pct"] = max(0, min(100, int(round((acc / float(thr)) * 100))))
                else:
                    bt_copy["stagger_pct"] = max(0, min(100, int(bt_copy.get("stagger_pct", 0) or 0)))
                bt_copy.pop("interrupt_threshold", None)
                bt_copy.pop("accumulated_interrupt_damage", None)
                scrubbed_bt[bt_k] = bt_copy
            else:
                scrubbed_bt[bt_k] = bt_v
        session["combat_boss_telegraph"] = scrubbed_bt

    if in_combat and uid:
        from mechanics.combat import compute_hit_chance
        from mechanics.combat.attributes import build_equipment_by_slot, calculate_combat_attributes
        from mechanics.items.equipment import parse_equipment_metadata
        from mechanics.items.equipment.slots import compute_slot_states
        from mechanics.narrative.scene.choice_generator import (
            build_spell_deck_card,
            extract_boss_overcast_telegraph,
            generate_categorized_combat_actions,
        )
        from mechanics.magic.spells import canonicalize_spell_id, get_spell, resolve_spell_system_mode
        from mechanics.magic.spells.awakened_kits import get_actor_spell

        inv = char_inv if char else []
        party = [(dict(char), inv)] if char else []
        spell_mode_hud = resolve_spell_system_mode(session or scen_key_hud)
        learned_sids = list(db.get_learned_spells(uid, char=char) if char else [])
        if session.get("id") and spell_mode_hud != "none":
            try:
                from mechanics.magic.spells.spirit_court_perks import get_active_spirit_court_summon_spell_ids
                for _sc_sid in get_active_spirit_court_summon_spell_ids(int(session["id"])):
                    if _sc_sid not in learned_sids:
                        learned_sids.append(_sc_sid)
            except Exception:
                pass
        skill_prog_hud = db.get_skill_progress(char) if char else {}
        location = session.get("current_location") or "area"
        scen_key = session.get("scenario") or "fantasy"
        equipped_hud = [it for it in inv if isinstance(it, dict) and it.get("equipped")]
        if isinstance(char, dict) and "is_over_capacity" not in char:
            char["is_over_capacity"] = db.is_over_capacity_fast(uid, inv, char=char, session_id=sid_int or None)
        p_attrs_hud = calculate_combat_attributes(char, equipped_hud, allow_non_combat=True, session_id=sid_int or None) if char else {}
        eq_slots_hud = build_equipment_by_slot(equipped_hud, parse_equipment_metadata) if equipped_hud else {}
        _, c_stance_hud = compute_slot_states(eq_slots_hud)
        w_item_hud = eq_slots_hud.get("Off-Hand Weapon") if c_stance_hud == "offhand_only" and eq_slots_hud.get("Off-Hand Weapon") else eq_slots_hud.get("Main Weapon")
        w_meta_hud = parse_equipment_metadata(w_item_hud) if w_item_hud else {}
        macc_hud = float(p_attrs_hud.get("macc", 66) or 66)

        decks_by_target = {}
        first_deck = None
        first_overcast_tel = None
        enemies = session.get("nearby_enemies") or []

        for enemy in enemies:
            if not isinstance(enemy, dict):
                continue
            if int(enemy.get("hp", 1) or 0) <= 0:
                continue
            enemy_name = (enemy.get("name") or "Enemy").strip()
            from mechanics.stealth import is_actor_combat_vanished
            if party and party[0] and is_actor_combat_vanished(session, uid):
                party[0][0]["combat_vanished"] = True
            raw_deck = generate_categorized_combat_actions(
                party=party,
                monster=enemy,
                location=location,
                scenario=scen_key,
                session=session,
            ) or {}

            magic_list = list(raw_deck.get("magic") or [])
            if spell_mode_hud == "none":
                magic_list = []
            else:
                existing_sids = {
                    canonicalize_spell_id(str(m.get("spell_id") or ""))
                    for m in magic_list
                    if isinstance(m, dict) and m.get("spell_id")
                }
                ult_pips_now = int(session.get("ult_pips", 0) or 0)
                m_attrs_hud = calculate_combat_attributes(enemy.get("stats") or {})
                m_eva_hud = float(m_attrs_hud.get("eva", 11) or 11)
                m_hit_hud = compute_hit_chance(macc_hud, m_eva_hud)
                for sid in (learned_sids or []):
                    canon_sid = canonicalize_spell_id(str(sid or "").strip())
                    if not canon_sid or canon_sid in existing_sids:
                        continue
                    sp = get_actor_spell(sid, skill_prog_hud) or get_spell(sid)
                    if sp and char:
                        card_fb = build_spell_deck_card(
                            sp,
                            raw_spell_id=str(sid),
                            char=char,
                            p_attrs=p_attrs_hud,
                            m_eva=m_eva_hud,
                            m_hit_pct=m_hit_hud,
                            macc_val=macc_hud,
                            monster=enemy,
                            ult_pips=ult_pips_now,
                            is_anom_combat=is_anom_hud,
                            spell_mode=spell_mode_hud,
                            weapon_meta=w_meta_hud,
                            weapon_item=w_item_hud,
                            skill_prog=skill_prog_hud,
                        )
                        card_fb["combat_target"] = enemy_name
                        magic_list.append(card_fb)
                        existing_sids.add(canon_sid)

            attacks = enrich_choices_with_odds(
                raw_deck.get("attacks") or [],
                uid,
                session=session,
                char=char,
                user_settings=user_settings,
                inv=char_inv,
            )
            magic = enrich_choices_with_odds(
                magic_list,
                uid,
                session=session,
                char=char,
                user_settings=user_settings,
                inv=char_inv,
            )
            tactics = enrich_choices_with_odds(
                raw_deck.get("tactics") or [],
                uid,
                session=session,
                char=char,
                user_settings=user_settings,
                inv=char_inv,
            )
            for lst in (attacks, magic, tactics):
                for item in lst:
                    if isinstance(item, dict) and not item.get("combat_target"):
                        item["combat_target"] = enemy_name

            raw_flee = raw_deck.get("flee")
            if isinstance(raw_flee, dict):
                flee_enriched = enrich_choices_with_odds(
                    [raw_flee],
                    uid,
                    session=session,
                    char=char,
                    user_settings=user_settings,
                    inv=char_inv,
                )[0]
            else:
                flee_enriched = raw_flee

            deck_overcast_tel = raw_deck.get("boss_overcast_telegraph") or extract_boss_overcast_telegraph(enemy)
            if first_overcast_tel is None and deck_overcast_tel is not None:
                first_overcast_tel = deck_overcast_tel

            deck_entry = {
                "attacks": attacks,
                "spells": magic,
                "tactics": tactics,
                "flee": flee_enriched,
                "weapon_name": raw_deck.get("weapon_name", "Unarmed"),
                "combat_stance": raw_deck.get("combat_stance"),
                "stance_tags": list(raw_deck.get("stance_tags") or []),
                "equipped_weapon_summary": raw_deck.get("equipped_weapon_summary"),
                "target": enemy_name,
                "boss_overcast_telegraph": deck_overcast_tel,
            }
            decks_by_target[enemy_name] = deck_entry
            e_id = enemy.get("id") or enemy.get("enemy_id")
            if e_id is not None:
                decks_by_target[str(e_id)] = deck_entry
            if first_deck is None:
                first_deck = deck_entry

        session["combat_decks_by_target"] = decks_by_target
        session["combat_deck"] = first_deck
        session["combat_actions"] = first_deck
        session["boss_overcast_telegraph"] = first_overcast_tel
    else:
        session["combat_decks_by_target"] = {}
        session["combat_deck"] = None
        session["combat_actions"] = None
        session["boss_overcast_telegraph"] = None

    # Dynamic Clothing Status & Present NPC Enrichment
    phys_st: dict | None = preloaded_physical_state if isinstance(preloaded_physical_state, dict) else None
    try:
        phys_st = (
            preloaded_physical_state
            if preloaded_physical_state is not None
            else (db.get_session_physical_state(session.get("id")) if session.get("id") else None)
        )
        phys_actors = (phys_st.get("actors") or {}) if isinstance(phys_st, dict) else {}

        # 1. Player character clothing status
        sess_char = session.get("character") if isinstance(session.get("character"), dict) else {}
        char_dict = dict(char) if char else sess_char
        char_name = char_dict.get("name") if isinstance(char_dict, dict) else ""
        matched_p_key = find_player_actor_key(phys_actors, party=[(char_dict, [])], session_id=session.get("id")) or (match_actor_key(char_name, phys_actors) if char_name else "")
        if matched_p_key not in phys_actors and sess_char.get("name"):
            alt_key = find_player_actor_key(phys_actors, party=[(sess_char, [])], session_id=session.get("id")) or match_actor_key(str(sess_char["name"]), phys_actors)
            if alt_key in phys_actors:
                matched_p_key = alt_key
                char_dict = sess_char
                char_name = str(sess_char["name"])
        if char_name:
            p_act_data = phys_actors.get(matched_p_key) or {}
            p_cloth_badge = compute_clothing_summary_badge(p_act_data.get("clothing"), gender=char_dict.get("gender", "Male"))
            session["player_clothing_status"] = p_cloth_badge
            if isinstance(session.get("character"), dict):
                session["character"]["clothing_status"] = p_cloth_badge
            elif char:
                session["character"] = dict(char)
                session["character"]["clothing_status"] = p_cloth_badge

        # 2. Present NPCs & Party Companions clothing status & status effects
        raw_npcs = session.get("current_npcs") or []
        sess_id = session.get("id") or 0
        contacts_list = db.get_contacts(sess_id) or [] if sess_id else []
        contacts_by_name = {str(c.get("name", "")).strip().lower(): c for c in contacts_list if isinstance(c, dict)}
        comp_batch: dict[str, dict] = {}
        if sess_id and (raw_npcs or session.get("party_npcs")):
            try:
                comp_batch = db.get_npc_social_composure_batch(sess_id) or {}
            except sqlite3.Error:
                comp_batch = {}
        world_roster_by_name: dict[str, dict] = {}
        if sess_id and (raw_npcs or session.get("party_npcs")):
            try:
                wr_rows = db.get_world_roster(sess_id, include_legacy_rosters=False) or []
                world_roster_by_name = {
                    str(w.get("name") or "").strip().lower(): w
                    for w in wr_rows
                    if isinstance(w, dict) and w.get("name")
                }
            except Exception:
                world_roster_by_name = {}
        lore_data = db.get_lorebook(sess_id) or {} if sess_id else {}
        lore_characters = {}
        if isinstance(lore_data, dict):
            for l_cat in ("person", "characters", "npcs", "people"):
                for l_ent in (lore_data.get(l_cat) or []):
                    if isinstance(l_ent, dict):
                        l_name = str(l_ent.get("title") or l_ent.get("name") or "").strip().lower()
                        if l_name:
                            lore_characters[l_name] = l_ent

        is_anom_sess = scenario_data.is_anomalous_incursions_scenario(session.get("scenario", ""))
        agent_roster_names = None
        agent_roster_by_name: dict[str, dict] = {}
        if is_anom_sess:
            raw_roster = session.get("anomalous_agent_roster")
            if not isinstance(raw_roster, list) or not raw_roster:
                if pre_agent_roster is not None:
                    raw_roster = pre_agent_roster
                elif not read_only and sess_id:
                    try:
                        from mechanics.characters.rosters.agent_roster import ensure_anomalous_agent_roster
                        raw_roster = ensure_anomalous_agent_roster(sess_id, str(session.get("scenario") or ""))
                    except Exception:
                        raw_roster = []
                else:
                    raw_roster = []
            agent_roster_names = {
                str(r.get("name") or "").strip().lower()
                for r in raw_roster
                if isinstance(r, dict) and r.get("name")
            }
            agent_roster_by_name = {
                str(r.get("name") or "").strip().lower(): r
                for r in raw_roster
                if isinstance(r, dict) and r.get("name")
            }

        from mechanics.characters.rosters.roster_tags import (
            AGE_GROUP_TEEN,
            AGE_GROUP_YOUNG_ADULT,
            _is_hs_student_heal_target,
            age_group_from_numeric_age as _age_group_from_numeric_age,
            derive_age_group as _derive_age_group,
            is_school_scenario as _is_school_scenario,
            normalize_age_group as _normalize_age_group,
        )

        legacy_roster_by_name: dict[str, dict] | None = None
        quest_cast_by_name: dict[str, dict[str, Any]] | None = None

        def _clean_demo_str(val: Any) -> str:
            s = str(val or "").strip()
            if not s or s.lower() in ("unknown", "none", "null", "n/a"):
                return ""
            return s

        def _pick_demo_field(
            sources: list[dict | None],
            keys: tuple[str, ...],
            *,
            check_appearance: bool = False,
        ) -> str:
            for src in sources:
                if not isinstance(src, dict):
                    continue
                for k in keys:
                    v = _clean_demo_str(src.get(k))
                    if v:
                        return v
                bi = src.get("basic_info")
                if isinstance(bi, dict):
                    for k in keys:
                        v = _clean_demo_str(bi.get(k))
                        if v:
                            return v
                if check_appearance:
                    app = src.get("appearance")
                    if isinstance(app, dict):
                        for k in keys:
                            v = _clean_demo_str(app.get(k))
                            if v:
                                return v
            return ""

        def _enrich_npc_entry(npc_item):
            nonlocal legacy_roster_by_name, quest_cast_by_name
            if isinstance(npc_item, str):
                n_dict = {"name": npc_item.strip()}
            elif isinstance(npc_item, dict):
                n_dict = dict(npc_item)
            else:
                return None

            n_name = str(n_dict.get("name") or "").strip()
            if not n_name:
                return None

            matched_n_key = match_actor_key(n_name, phys_actors)
            n_act_data = phys_actors.get(matched_n_key) or {}
            matched_contact = contacts_by_name.get(n_name.lower())
            if not matched_contact and contacts_by_name:
                m_c_key = match_actor_key(n_name, contacts_by_name)
                matched_contact = contacts_by_name.get(m_c_key)
            matched_lore = lore_characters.get(n_name.lower()) if lore_characters else None
            if not matched_lore and lore_characters:
                m_l_key = match_actor_key(n_name, lore_characters)
                matched_lore = lore_characters.get(m_l_key)
            matched_wr = world_roster_by_name.get(n_name.lower()) if world_roster_by_name else None
            if not matched_wr and world_roster_by_name:
                m_w_key = match_actor_key(n_name, world_roster_by_name)
                matched_wr = world_roster_by_name.get(m_w_key)
            if isinstance(matched_wr, dict):
                for _wk in ("origin", "tier_status", "role", "gender", "race"):
                    if not n_dict.get(_wk) and matched_wr.get(_wk):
                        n_dict[_wk] = matched_wr.get(_wk)
                for _wbk in ("is_unique_proprietor", "met_in_person"):
                    if _wbk not in n_dict and _wbk in matched_wr:
                        n_dict[_wbk] = matched_wr.get(_wbk)
                if isinstance(matched_wr.get("basic_info"), dict):
                    _cur_bi = n_dict.get("basic_info") if isinstance(n_dict.get("basic_info"), dict) else {}
                    n_dict["basic_info"] = {**matched_wr["basic_info"], **_cur_bi}
                if isinstance(matched_wr.get("appearance"), dict) and matched_wr["appearance"]:
                    _cur_app = n_dict.get("appearance") if isinstance(n_dict.get("appearance"), dict) else {}
                    if not (_cur_app.get("eye_color") and _cur_app.get("hair_color")):
                        n_dict["appearance"] = {**matched_wr["appearance"], **_cur_app}
                if isinstance(matched_wr.get("traits"), list) and matched_wr["traits"]:
                    if not n_dict.get("traits"):
                        n_dict["traits"] = list(matched_wr["traits"])
                    if not n_dict.get("unlocked_traits"):
                        n_dict["unlocked_traits"] = list(matched_wr["traits"][:2])
            matched_agent = agent_roster_by_name.get(n_name.lower()) if agent_roster_by_name else None
            if not matched_agent and agent_roster_by_name:
                m_a_key = match_actor_key(n_name, agent_roster_by_name)
                matched_agent = agent_roster_by_name.get(m_a_key)
            c_rec = matched_contact or matched_lore
            demo_sources: list[dict | None] = [n_dict, c_rec, matched_wr, matched_agent]
            resolved_gender = _pick_demo_field(demo_sources, ("gender",), check_appearance=True)
            resolved_race = _pick_demo_field(demo_sources, ("race",), check_appearance=True)
            resolved_age_group = _pick_demo_field(demo_sources, ("age_group",), check_appearance=True)
            if sess_id and (not resolved_gender or not resolved_race or not resolved_age_group):
                if legacy_roster_by_name is None:
                    try:
                        legacy_rows = db.get_world_roster(sess_id, include_legacy_rosters=True) or []
                        legacy_roster_by_name = {
                            str(w.get("name") or "").strip().lower(): w
                            for w in legacy_rows
                            if isinstance(w, dict) and w.get("name")
                        }
                    except Exception:
                        legacy_roster_by_name = {}
                matched_legacy = None
                if legacy_roster_by_name:
                    matched_legacy = legacy_roster_by_name.get(n_name.lower())
                    if not matched_legacy:
                        m_leg_key = match_actor_key(n_name, legacy_roster_by_name)
                        matched_legacy = legacy_roster_by_name.get(m_leg_key)
                if isinstance(matched_legacy, dict):
                    demo_sources.append(matched_legacy)
                    if not resolved_gender:
                        resolved_gender = _pick_demo_field([matched_legacy], ("gender",), check_appearance=True)
                    if not resolved_race:
                        resolved_race = _pick_demo_field([matched_legacy], ("race",), check_appearance=True)
                    if not resolved_age_group:
                        resolved_age_group = _pick_demo_field([matched_legacy], ("age_group",), check_appearance=True)

            if (not resolved_gender or not resolved_race) and not _is_unnamed_or_generic_actor(n_name, n_dict):
                matched_qcast = None
                if sess_id:
                    if quest_cast_by_name is None:
                        quest_cast_by_name = {}
                        try:
                            for dos_q in (db.get_session_quest_dossiers(sess_id, status_stage="compiled") or []):
                                if not isinstance(dos_q, dict):
                                    continue
                                cb_q = dos_q.get("cast_bindings") or {}
                                if not isinstance(cb_q, dict):
                                    continue
                                for slot_q, bind_q in cb_q.items():
                                    if not isinstance(bind_q, dict):
                                        continue
                                    bq_name = str(bind_q.get("name") or "").strip()
                                    if bq_name and bq_name.lower() not in quest_cast_by_name:
                                        quest_cast_by_name[bq_name.lower()] = {
                                            **bind_q,
                                            "slot": str(slot_q or "").strip(),
                                        }
                        except Exception:
                            quest_cast_by_name = {}
                    matched_qcast = quest_cast_by_name.get(n_name.lower())
                if isinstance(matched_qcast, dict):
                    if not resolved_gender:
                        resolved_gender = _clean_demo_str(matched_qcast.get("gender")).lower()
                    if not resolved_race:
                        resolved_race = _clean_demo_str(matched_qcast.get("race"))
                    if not resolved_age_group:
                        resolved_age_group = _clean_demo_str(matched_qcast.get("age_group"))
                    if not n_dict.get("role"):
                        slot_q = str(matched_qcast.get("slot") or "").strip().lower()
                        fallback_q_role = {
                            "client": "Quest Patron",
                            "informant": "Informant",
                            "target": "Quest Target",
                            "accomplice": "Suspect Associate",
                        }.get(slot_q, "Quest Contact")
                        n_dict["role"] = str(matched_qcast.get("role") or fallback_q_role)
                alpha_words = [tok for tok in n_name.split() if any(ch.isalpha() for ch in tok)]
                if matched_qcast is not None or len(alpha_words) >= 2:
                    if not resolved_gender:
                        resolved_gender = resolve_quest_npc_fallback_gender(n_name, session_id=int(sess_id or 0))
                    if not resolved_race:
                        resolved_race = roll_scenario_npc_race(
                            str(session.get("scenario") or "fantasy"),
                            seed=f"quest_wp:{int(sess_id or 0)}:{n_name.lower()}",
                        )

            clothing_gender = resolved_gender or "Female"
            _n_cloth_dict = n_act_data.get("clothing") if isinstance(n_act_data, dict) else None
            n_dict["clothing_status"] = compute_clothing_summary_badge(_n_cloth_dict, gender=clothing_gender)
            from mechanics.characters.physical_state import is_actor_fully_clothed as _is_fc_enr
            n_dict["is_fully_clothed"] = _is_fc_enr(_n_cloth_dict, gender=clothing_gender)
            if isinstance(n_act_data, dict):
                _n_post_raw = str(n_act_data.get("posture") or "").strip()
                if not _n_post_raw:
                    try:
                        from mechanics.social.conversation.activity_tags import get_default_posture_for_activity as _get_def_p
                        _n_post_raw = _get_def_p(str(n_dict.get("activity_key") or ""))
                    except Exception:
                        _n_post_raw = ""
                n_dict["posture"] = _n_post_raw
                n_dict["action"] = str(n_act_data.get("current_action") or "").strip()

            # 1. Synchronize active status effects from all sources
            raw_effs = []
            if isinstance(c_rec, dict):
                c_effs = c_rec.get("status_effects")
                if isinstance(c_effs, list):
                    raw_effs.extend(c_effs)
                elif isinstance(c_effs, str) and c_effs:
                    try:
                        raw_effs.extend(json.loads(c_effs))
                    except Exception:
                        raw_effs.append(c_effs)
                b_effs = (c_rec.get("basic_info") or {}).get("status_effects")
                if isinstance(b_effs, list):
                    raw_effs.extend(b_effs)
                m_effs = (c_rec.get("metadata") or {}).get("status_effects")
                if isinstance(m_effs, list):
                    raw_effs.extend(m_effs)
            if isinstance(n_act_data, dict):
                a_effs = n_act_data.get("status_effects")
                if isinstance(a_effs, list):
                    raw_effs.extend(a_effs)
                comp_val = str(n_act_data.get("composure") or "").strip().lower()
                if comp_val and comp_val not in ("composed", "disheveled"):
                    raw_effs.append(comp_val.capitalize())
            if isinstance(n_dict.get("status_effects"), list):
                raw_effs.extend(n_dict.get("status_effects"))
            _cleaned_effs = cd.sanitize_status_effects(raw_effs)
            _act_strip_lows = {
                str(n_dict.get("activity_tag") or "").strip().lower(),
                str(n_dict.get("secondary_tag") or "").strip().lower(),
                "disheveled",
            } - {""}
            if _act_strip_lows:
                _cleaned_effs = [
                    eff for eff in _cleaned_effs
                    if (str(eff.get("name") or "") if isinstance(eff, dict) else str(eff or "")).strip().lower() not in _act_strip_lows
                ]
            n_dict["status_effects"] = _cleaned_effs

            # 2. Synchronize affinity / relationship score & track
            score = None
            if isinstance(c_rec, dict):
                score = c_rec.get("relationship_score")
                if score is None:
                    score = c_rec.get("affinity")
                if score is None and isinstance(c_rec.get("metadata"), dict):
                    score = c_rec["metadata"].get("relationship_score", c_rec["metadata"].get("affinity"))
            if score is None:
                score = n_dict.get(
                    "relationship_score",
                    n_dict.get(
                        "affinity",
                        n_dict.get("affinity_score", (matched_wr or {}).get("affinity_score", 0)),
                    ),
                )

            n_dict["relationship_score"] = int(score or 0)
            n_dict["affinity"] = int(score or 0)
            n_dict["track"] = (c_rec.get("track") if isinstance(c_rec, dict) else None) or n_dict.get("track", "platonic")

            # 3. Synchronize intimate excitement meter (when applicable)
            flow_root = (phys_st.get("intimacy_flow") or {}) if isinstance(phys_st, dict) else {}
            exc_root = (phys_st.get("excitement") or {}) if isinstance(phys_st, dict) else {}
            exc_actors = exc_root.get("actors") or {}
            matched_exc_key = match_actor_key(n_name, exc_actors) if exc_actors else ""
            exc_data = exc_actors.get(matched_exc_key) or {}
            _live_sess_stage = normalize_stage_code(
                exc_root.get("stage") or flow_root.get("stage"),
                default="",
            )
            _explicit_s0_cleared = bool(
                _live_sess_stage == "S0"
                and not exc_root.get("bar_visible")
                and not exc_root.get("active")
            )

            climax_st = (phys_st.get("climax_state") or {}) if isinstance(phys_st, dict) else {}
            partner_climaxes_map = (
                climax_st.get("partner_climaxes")
                if isinstance(climax_st.get("partner_climaxes"), dict)
                else {}
            )
            matched_clim_key = match_actor_key(n_name, partner_climaxes_map) if partner_climaxes_map else ""
            in_partner_climaxes = bool(partner_climaxes_map.get(matched_clim_key)) if matched_clim_key else False

            partner_meter_data = None
            hist_entries = session.get("history") or []
            last_intimate = None
            if not _explicit_s0_cleared:
                from mechanics.intimacy.desire_room import is_session_in_desire_room as _is_in_desire_npc_enr

                _in_desire_npc_enr = _is_in_desire_npc_enr(session)
                for h_entry in reversed(hist_entries[-3:]):
                    if isinstance(h_entry, dict):
                        if not _in_desire_npc_enr and h_entry.get("is_desire_room"):
                            continue
                        cand_iu = h_entry.get("intimate_update") or (
                            (h_entry.get("outcome") or {}).get("intimate_update")
                            if isinstance(h_entry.get("outcome"), dict)
                            else None
                        )
                        if isinstance(cand_iu, dict):
                            last_intimate = cand_iu
                            break

                if isinstance(last_intimate, dict) and (
                    last_intimate.get("active")
                    or last_intimate.get("bar_visible")
                    or last_intimate.get("turn_off_triggered")
                    or last_intimate.get("turn_off_terminated")
                ):
                    p_meters = last_intimate.get("partner_meters") or []
                    for pm in p_meters:
                        if isinstance(pm, dict):
                            pm_name = str(pm.get("name") or "").strip()
                            if pm_name and actor_key_matches(n_name, pm_name):
                                partner_meter_data = pm
                                break
                    if not partner_meter_data and last_intimate.get("partner_meter") is not None:
                        p_name = str(last_intimate.get("partner_name") or session.get("dialogue_partner") or "").strip()
                        if p_name and actor_key_matches(n_name, p_name):
                            partner_meter_data = {
                                "meter": last_intimate.get("partner_meter", 0),
                                "delta": last_intimate.get("partner_delta", 0),
                                "status": last_intimate.get("partner_status") or "",
                                "status_key": last_intimate.get("partner_status_key") or "",
                                "climaxed": bool(last_intimate.get("partner_climaxed", False)),
                            }

            exc_meter = None
            exc_delta = 0
            exc_status = ""
            exc_status_key = ""
            exc_climaxed = False
            exc_climaxes_count = 0
            exc_satisfaction = ""
            sat_map_root = exc_root.get("partner_satisfaction") if isinstance(exc_root.get("partner_satisfaction"), dict) else {}
            matched_sat_key = match_actor_key(n_name, sat_map_root) if sat_map_root else ""

            if exc_data:
                exc_meter = int(exc_data.get("meter", 0) or 0)
                raw_delta = exc_data.get("delta")
                if raw_delta is None and partner_meter_data:
                    raw_delta = partner_meter_data.get("delta", 0)
                exc_delta = int(raw_delta or 0)
                exc_status = str(exc_data.get("status") or "")
                exc_status_key = str(exc_data.get("status_key") or "") or derive_excitement_status_key(exc_status, exc_meter)
                exc_climaxes_count = int(exc_data.get("climaxes_count", 0) or 0)
                exc_satisfaction = str(
                    exc_data.get("satisfaction_state")
                    or (sat_map_root.get(matched_sat_key) if matched_sat_key else "")
                    or (partner_meter_data.get("satisfaction_state") if partner_meter_data else "")
                    or ""
                ).strip().lower()
                exc_climaxed = bool(
                    in_partner_climaxes
                    or exc_climaxes_count > 0
                    or exc_data.get("climaxed", False)
                    or (partner_meter_data is not None and bool(partner_meter_data.get("climaxed", False)))
                )
            elif partner_meter_data:
                exc_meter = int(partner_meter_data.get("meter", 0) or 0)
                exc_delta = int(partner_meter_data.get("delta", 0) or 0)
                exc_status = str(partner_meter_data.get("status") or "")
                exc_status_key = str(partner_meter_data.get("status_key") or "") or derive_excitement_status_key(exc_status, exc_meter)
                exc_climaxes_count = int(partner_meter_data.get("climaxes_count", 0) or 0)
                exc_satisfaction = str(
                    partner_meter_data.get("satisfaction_state")
                    or (sat_map_root.get(matched_sat_key) if matched_sat_key else "")
                    or ""
                ).strip().lower()
                exc_climaxed = bool(in_partner_climaxes or exc_climaxes_count > 0 or partner_meter_data.get("climaxed", False))
            if exc_climaxed and exc_climaxes_count <= 0:
                exc_climaxes_count = 1
            if exc_satisfaction not in ("satisfied", "not_satisfied"):
                exc_satisfaction = ""

            _dps_exc_low = {
                str(x).strip().lower()
                for x in ([session.get("dialogue_partner")] + list(session.get("dialogue_partners") or []))
                if x and str(x).strip().lower() != "none"
            }
            _is_dp_for_exc = n_name.lower() in _dps_exc_low
            _p_stages_enr_low = {
                str(_pk_e or "").strip().lower(): _pv_e
                for _pk_e, _pv_e in (flow_root.get("partner_stages") or {}).items()
                if str(_pk_e or "").strip()
            } if isinstance(flow_root.get("partner_stages"), dict) else {}
            _raw_stage_cand = (
                (exc_data.get("stage") if isinstance(exc_data, dict) else None)
                or _p_stages_enr_low.get(n_name.lower())
                or exc_root.get("stage")
                or flow_root.get("stage")
                or (last_intimate.get("stage") if isinstance(last_intimate, dict) else None)
                or n_dict.get("excitement_stage")
            )
            _raw_skey_cand = (
                (exc_data.get("stage_key") if isinstance(exc_data, dict) else None)
                or (STAGE_KEY_MAP.get(normalize_stage_code(_p_stages_enr_low[n_name.lower()], default="")) if n_name.lower() in _p_stages_enr_low else None)
                or exc_root.get("stage_key")
                or flow_root.get("stage_key")
                or (last_intimate.get("stage_key") if isinstance(last_intimate, dict) else None)
                or n_dict.get("excitement_stage_key")
            )
            resolved_stage = normalize_stage_code(_raw_stage_cand, default="") if _raw_stage_cand else ""
            if not resolved_stage and _raw_skey_cand:
                resolved_stage = STAGE_KEY_TO_CODE.get(str(_raw_skey_cand).strip().lower(), "")

            from mechanics.characters.rosters.roster_tags import is_child_record as _is_child_exc_rec
            _npc_is_underage_exc = bool(
                str(n_dict.get("age_group") or "").strip().lower() == "child"
                or _is_child_exc_rec(n_dict, scen_key=str(session.get("scenario") or ""))
            )
            if _explicit_s0_cleared or _npc_is_underage_exc:
                is_exc_participant = False
                exc_stage = None
                exc_stage_key = None
                exc_active = False
                exc_bar_visible = False
            else:
                is_exc_participant = bool(
                    exc_data
                    or partner_meter_data
                    or (_is_dp_for_exc and resolved_stage in ("S1", "S2", "S3", "S4", "S5", "S6"))
                )
                exc_stage = resolved_stage if (is_exc_participant and resolved_stage) else None
                exc_stage_key = STAGE_KEY_MAP.get(exc_stage) if exc_stage in STAGE_KEY_MAP else None

                if not is_exc_participant:
                    exc_active = False
                    exc_bar_visible = False
                else:
                    if exc_stage in ("S0", "S1", "S2", "S6"):
                        exc_active = False
                    elif exc_stage in ("S3", "S4", "S5"):
                        if exc_root.get("turn_off_terminated"):
                            exc_active = False
                        elif ("active" in exc_root) and (exc_root.get("active") is False) and (exc_root.get("bar_visible") is True):
                            exc_active = False
                        else:
                            exc_active = True
                    else:
                        if "active" in exc_root:
                            exc_active = bool(exc_root.get("active"))
                        elif partner_meter_data and isinstance(last_intimate, dict) and ("active" in last_intimate):
                            exc_active = bool(last_intimate.get("active"))
                        elif (exc_meter or 0) > 0:
                            if exc_root.get("bar_visible") is False:
                                exc_active = False
                            elif exc_root.get("bar_visible") is True and not exc_root.get("active"):
                                exc_active = False
                            else:
                                exc_active = True
                        else:
                            exc_active = False

                    _npc_refr_map = exc_root.get("refractory_partners") if isinstance(exc_root.get("refractory_partners"), dict) else {}
                    _npc_in_refr = bool(
                        _npc_refr_map.get(n_name)
                        or any(str(rk).strip().lower() == str(n_name).strip().lower() and bool(rv) for rk, rv in _npc_refr_map.items())
                    )
                    exc_bar_visible = bool(
                        ((exc_meter or 0) > 0)
                        or bool(exc_climaxed)
                        or _npc_in_refr
                    )
                    if exc_stage == "S0" and not exc_bar_visible and not exc_active:
                        exc_stage = None
                        exc_stage_key = None

            n_dict["excitement_bar_visible"] = bool(exc_bar_visible)
            n_dict["excitement_active"] = bool(exc_active)
            n_dict["excitement_stage"] = exc_stage
            n_dict["excitement_stage_key"] = exc_stage_key
            if (exc_bar_visible or exc_active) and exc_meter is not None:
                n_dict["excitement_meter"] = exc_meter
                n_dict["excitement_delta"] = exc_delta
                n_dict["excitement_status"] = exc_status
                n_dict["excitement_status_key"] = exc_status_key
                n_dict["excitement_climaxed"] = exc_climaxed
                n_dict["excitement_climaxes_count"] = exc_climaxes_count
                n_dict["excitement_satisfaction"] = exc_satisfaction
            elif not (exc_bar_visible or exc_active):
                for _stale_ek in (
                    "excitement_meter",
                    "excitement_delta",
                    "excitement_status",
                    "excitement_status_key",
                    "excitement_climaxed",
                    "excitement_climaxes_count",
                    "excitement_satisfaction",
                ):
                    n_dict.pop(_stale_ek, None)

            if is_anom_sess:
                try:
                    from mechanics.characters.rosters.anomalous_npc_tags import (
                        classify_anomalous_npc_tag,
                        format_anomalous_tag_label,
                    )
                    anom_source = dict(c_rec) if isinstance(c_rec, dict) else {}
                    anom_source.update(n_dict)
                    t_tag = classify_anomalous_npc_tag(
                        anom_source,
                        session_id=sess_id,
                        scen_key=str(session.get("scenario") or ""),
                        contact_record=matched_contact,
                        lore_record=matched_lore,
                        agent_roster_names=agent_roster_names,
                    )
                    n_dict["anomalous_npc_tag"] = t_tag
                    n_dict["anomalous_tag_label"] = format_anomalous_tag_label(t_tag)
                    n_dict["is_special_agent"] = (t_tag == "special_agent")
                    if isinstance(c_rec, dict) and (c_rec.get("basic_info") or {}).get("deceased"):
                        n_dict["deceased"] = True
                except Exception:
                    pass

            if resolved_gender:
                n_dict["gender"] = resolved_gender
            if resolved_race:
                n_dict["race"] = resolved_race

            is_anom_entity = bool(
                n_dict.get("is_anomalous_entity")
                or n_dict.get("npc_type") == "anomaly"
                or n_dict.get("social_role_type") == "anomaly"
                or n_dict.get("anomalous_npc_tag") == "anomaly_entity"
            )
            if not is_anom_entity:
                from mechanics.characters.physical_state import (
                    normalize_holding_is_empty as _npc_is_empty_hold,
                )

                _np_actors = (phys_st.get("actors") or {}) if isinstance(phys_st, dict) else {}
                _np_key = match_actor_key(n_name, _np_actors) if _np_actors else ""
                _np_act = _np_actors.get(_np_key) if (_np_key and isinstance(_np_actors.get(_np_key), dict)) else {}
                _np_wet = bool(_np_act.get("is_wet"))
                _np_bloodied = bool(_np_act.get("is_bloodied"))
                _np_hold = str(_np_act.get("holding") or "").strip()
                _np_hold_act = bool(
                    _np_hold
                    and _np_hold.lower() != "weapon"
                    and not _npc_is_empty_hold(_np_hold)
                )
                if _np_wet or _np_bloodied or _np_hold_act:
                    n_dict["physical_conditions"] = {
                        "is_wet": _np_wet,
                        "is_bloodied": _np_bloodied,
                        "holding": _np_hold if _np_hold_act else "",
                    }
                else:
                    n_dict.pop("physical_conditions", None)
            else:
                n_dict.pop("physical_conditions", None)
            if not is_anom_entity:
                scen_str = str(session.get("scenario") or "")
                eff_origin = _pick_demo_field([n_dict, matched_wr], ("origin",)).lower()
                eff_shift = _pick_demo_field(demo_sources, ("shift_profile",)).lower()
                eff_grade = _pick_demo_field(demo_sources, ("grade", "standing"))
                eff_grade_low = eff_grade.lower()
                eff_role = _pick_demo_field(demo_sources, ("role",))
                eff_occ = _pick_demo_field(demo_sources, ("occupation",))
                role_probe = (
                    f"{eff_role} {eff_occ}".strip()
                    if (eff_role and eff_occ and eff_occ.lower() not in eff_role.lower())
                    else (eff_role or eff_occ)
                )
                eff_srt = _pick_demo_field(demo_sources, ("social_role_type",))
                eff_tier: Any = 0
                is_fam = False
                is_student_flag = False
                is_sovereign = False
                is_royal_heir = False
                for _dsrc in demo_sources:
                    if not isinstance(_dsrc, dict):
                        continue
                    _dbi = _dsrc.get("basic_info") if isinstance(_dsrc.get("basic_info"), dict) else {}
                    if not eff_tier:
                        _tval = _dsrc.get("agent_tier") if _dsrc.get("agent_tier") is not None else _dbi.get("agent_tier")
                        if _tval:
                            eff_tier = _tval
                    if (
                        _dsrc.get("is_adult_family")
                        or _dbi.get("is_adult_family")
                        or _dsrc.get("household_role") in ("father", "mother", "guardian")
                    ):
                        is_fam = True
                    if (
                        _dsrc.get("is_student")
                        or _dbi.get("is_student")
                        or _dsrc.get("is_student_agent")
                        or _dbi.get("is_student_agent")
                        or _dsrc.get("is_student_operative")
                        or _dbi.get("is_student_operative")
                    ):
                        is_student_flag = True
                    if _dsrc.get("is_sovereign") or _dbi.get("is_sovereign"):
                        is_sovereign = True
                    if _dsrc.get("is_royal_heir") or _dbi.get("is_royal_heir"):
                        is_royal_heir = True

                final_age_group = ""
                if resolved_age_group:
                    final_age_group = _normalize_age_group(resolved_age_group)
                if not final_age_group:
                    raw_age = _pick_demo_field(demo_sources, ("age",), check_appearance=True)
                    if raw_age:
                        raw_race_probe = _pick_demo_field(
                            demo_sources,
                            ("raw_race", "species", "race_description", "race"),
                            check_appearance=True,
                        )
                        final_age_group = _age_group_from_numeric_age(
                            raw_age,
                            race=resolved_race,
                            raw_race=raw_race_probe,
                        )
                if final_age_group == AGE_GROUP_YOUNG_ADULT and _is_school_scenario(scen_str):
                    _heal_probe = {
                        "origin": eff_origin,
                        "social_role_type": eff_srt,
                        "grade": eff_grade,
                        "role": role_probe,
                        "is_adult_family": is_fam,
                        "is_student": is_student_flag,
                    }
                    if _is_hs_student_heal_target(_heal_probe, origin=eff_origin):
                        final_age_group = AGE_GROUP_TEEN
                if not final_age_group:
                    is_student_grade = any(
                        sg in eff_grade_low
                        for sg in ("freshman", "sophomore", "junior", "senior", "student", "youth peer")
                    ) and not eff_grade_low.startswith("tier ")
                    eff_srt_for_derive = eff_srt
                    if (
                        eff_origin in ("venue_seed", "replacement_hire", "district_merchant", "civic_staff", "roaming_merchant")
                        and eff_shift != "student"
                        and not is_student_grade
                        and not eff_srt_for_derive
                    ):
                        eff_srt_for_derive = "adult_service"
                    final_age_group = _derive_age_group(
                        grade=eff_grade,
                        role=role_probe,
                        social_role_type=eff_srt_for_derive,
                        scen_key=scen_str,
                        is_family=is_fam,
                        agent_tier=eff_tier,
                        is_sovereign=is_sovereign,
                        is_royal_heir=is_royal_heir,
                    )
                if final_age_group:
                    n_dict["age_group"] = final_age_group

            # Option A Visible NPC Drive State (never expose s0_drive or internal heat)
            for _priv_dk in ("s0_drive", "heat", "drive_heat", "drive_state", "drive_state_json"):
                n_dict.pop(_priv_dk, None)
            _canon_drive_id = db.canon_social_npc_id(
                str((c_rec.get("npc_id") if isinstance(c_rec, dict) else "") or n_dict.get("npc_id") or n_name)
            )
            _drive_comp_row = comp_batch.get(_canon_drive_id) or comp_batch.get(db.canon_social_npc_id(n_name))
            _persisted_drive: dict[str, Any] | None = None
            if isinstance(_drive_comp_row, dict):
                _raw_dsj = _drive_comp_row.get("drive_state_json")
                if isinstance(_raw_dsj, dict):
                    _persisted_drive = _raw_dsj
                elif isinstance(_raw_dsj, str) and _raw_dsj.strip():
                    try:
                        _parsed_dsj = json.loads(_raw_dsj)
                        if isinstance(_parsed_dsj, dict):
                            _persisted_drive = _parsed_dsj
                    except (TypeError, ValueError):
                        _persisted_drive = None
            _drive_disp = str(
                n_dict.get("disposition")
                or (c_rec.get("disposition") if isinstance(c_rec, dict) else "")
                or ((c_rec.get("basic_info") or {}).get("disposition") if isinstance(c_rec, dict) and isinstance(c_rec.get("basic_info"), dict) else "")
                or ""
            ).strip().lower()
            _drive_cta = int(
                (_drive_comp_row or {}).get("clear_the_air_required")
                or n_dict.get("clear_the_air_required")
                or 0
            ) == 1
            _drive_comp_st = str(
                (_drive_comp_row or {}).get("composure_state")
                or n_dict.get("composure_state")
                or "composed"
            ).strip().lower()
            _drive_is_child = bool(
                is_child_player_profile(session, char or {})
                or n_dict.get("age_group") == "child"
                or is_child_record(
                    {**(c_rec if isinstance(c_rec, dict) else {}), **n_dict},
                    scen_key=str(session.get("scenario") or ""),
                )
            )
            _c_bi_drive = (c_rec.get("basic_info") if isinstance(c_rec, dict) and isinstance(c_rec.get("basic_info"), dict) else {})
            _drive_is_anom = bool(
                is_anom_entity
                or n_dict.get("is_anomalous_npc")
                or (isinstance(c_rec, dict) and c_rec.get("is_anomalous_npc"))
                or _c_bi_drive.get("is_anomalous_npc")
            )
            _drive_elig_ok = not (
                in_combat
                or _drive_is_anom
                or _drive_is_child
                or _drive_disp == "hostile"
                or bool(n_dict.get("is_hostile"))
                or _drive_cta
                or _drive_comp_st in ("cold_shoulder", "walked_away")
            )
            _drive_is_current = True
            if isinstance(_persisted_drive, dict):
                _pd_day_raw = _persisted_drive.get("day")
                _pd_block_raw = str(_persisted_drive.get("block_key") or "").strip().lower()
                try:
                    _pd_day = int(_pd_day_raw) if _pd_day_raw not in (None, "") else 0
                except (TypeError, ValueError):
                    _pd_day = 0
                if _pd_day > 0 and _pd_day != day:
                    _drive_is_current = False
                elif _pd_block_raw and _pd_block_raw != _cur_drive_block:
                    _drive_is_current = False
            _drive_src = _persisted_drive if (_persisted_drive is not None and _drive_is_current) else None
            if _persisted_drive is None and n_dict.get("visible_drive_state") is not None:
                _drive_src = {"state": n_dict.get("visible_drive_state")}
            n_dict["visible_drive_state"] = get_visible_drive_tag(
                _drive_src,
                eligibility_ok=_drive_elig_ok,
            )

            # F1 Server-Side Fog-of-War: never serialize internal/unrevealed telltale tags or hidden secrets
            n_dict.pop("telltale_tag", None)
            n_dict.pop("cover_tag", None)
            n_dict.pop("epistemic_tag", None)
            n_dict.pop("spotted_fact_key", None)
            if not bool(n_dict.get("telltale_revealed")):
                n_dict.pop("visible_tell_text", None)
            if not bool(n_dict.get("hidden_secret_revealed")):
                for _hk in ("hidden_secret", "hidden_secret_telltale", "hidden_awakened", "secret_faction"):
                    n_dict.pop(_hk, None)
                if isinstance(n_dict.get("basic_info"), dict):
                    _bi_clean = dict(n_dict["basic_info"])
                    if not bool(_bi_clean.get("hidden_secret_revealed")):
                        for _hk in ("hidden_secret", "hidden_secret_telltale", "hidden_awakened", "secret_faction"):
                            _bi_clean.pop(_hk, None)
                    n_dict["basic_info"] = _bi_clean

            # Spotlight vs Bystander UI classification
            _adv_origin = str(n_dict.get("origin") or (c_rec.get("origin") if isinstance(c_rec, dict) else "") or "").strip().lower()
            _adv_tier = str(n_dict.get("tier_status") or "").strip().lower()
            _adv_dps = {
                str(x).strip().lower()
                for x in ([session.get("dialogue_partner")] + list(session.get("dialogue_partners") or []))
                if x
            }
            _is_background_roster = (
                _adv_tier == "seeded"
                or _adv_origin in ("roaming_citizen", "district_merchant", "civic_staff", "campus_seed", "roaming_merchant")
            )
            n_dict["is_spotlight"] = bool(
                matched_contact
                or n_name.lower() in _adv_dps
                or n_dict.get("presence_tier") in (1, 2, 3)
                or n_dict.get("met_in_person")
                or int(n_dict.get("affinity") or 0) != 0
                or n_dict.get("is_unique_proprietor")
                or n_dict.get("is_hostile")
                or n_dict.get("is_anomalous_entity")
                or not _is_background_roster
            )

            return n_dict

        enriched_npcs = []
        for npc in raw_npcs:
            enr = _enrich_npc_entry(npc)
            if enr:
                enriched_npcs.append(enr)
        session["current_npcs"] = enriched_npcs

        if isinstance(session.get("party_npcs"), list):
            enriched_party_npcs = []
            _party_scen = str(session.get("scenario") or "fantasy")
            for p_npc in session["party_npcs"]:
                enr_p = _enrich_npc_entry(p_npc)
                if enr_p:
                    ensure_combatant_loadout(enr_p, scenario_key=_party_scen)
                    enriched_party_npcs.append(enr_p)
            session["party_npcs"] = enriched_party_npcs
    except Exception as e:
        logger.debug(f"Could not enrich clothing status for session: {e}")

    # Normalize history intimate_update payloads so turnOutcomes[].intimateUpdate always exposes bar_visible, active (S3-S5 only), stage, stage_key
    if isinstance(session.get("history"), list):
        _norm_hist = []
        for _h_raw in session["history"]:
            if not isinstance(_h_raw, dict):
                _norm_hist.append(_h_raw)
                continue
            _h_copy = dict(_h_raw)
            for _iu_owner_k in ("root", "outcome"):
                _iu_raw = (
                    _h_copy.get("intimate_update")
                    if _iu_owner_k == "root"
                    else (
                        (_h_copy.get("outcome") or {}).get("intimate_update")
                        if isinstance(_h_copy.get("outcome"), dict)
                        else None
                    )
                )
                if not isinstance(_iu_raw, dict):
                    continue
                _iu = dict(_iu_raw)
                _iu_stage_raw = _iu.get("stage")
                _iu_skey_raw = _iu.get("stage_key")
                _iu_stage = normalize_stage_code(_iu_stage_raw, default="") if _iu_stage_raw else ""
                if not _iu_stage and _iu_skey_raw:
                    _iu_stage = STAGE_KEY_TO_CODE.get(str(_iu_skey_raw).strip().lower(), "")
                if not _iu_stage:
                    if "aftercare" in str(_iu.get("phase") or "").strip().lower():
                        _iu_stage = "S6"
                    elif _iu.get("active"):
                        _iu_act = str(_iu.get("act_type") or "").strip().lower()
                        if _iu_act in ("penetrative", "anal_give", "anal_receive"):
                            _iu_stage = "S5"
                        elif _iu_act in ("oral_give", "oral_receive", "oral_mutual", "manual_give", "manual_receive"):
                            _iu_stage = "S4"
                        else:
                            _iu_stage = "S3"
                    elif _iu.get("bar_visible") is True:
                        _iu_stage = "S1"
                    else:
                        _iu_stage = "S0"
                _iu_stage_key = STAGE_KEY_MAP.get(_iu_stage, "social")
                _iu_active = bool(
                    _iu_stage in ("S3", "S4", "S5")
                    and not _iu.get("turn_off_terminated")
                    and (_iu.get("active") is not False)
                )
                _iu_bar_visible = bool(
                    _iu.get("bar_visible", False)
                    or (_iu_stage in ("S1", "S2", "S3", "S4", "S5", "S6"))
                    or _iu_active
                )
                _iu["stage"] = _iu_stage
                _iu["stage_key"] = _iu_stage_key
                _iu["active"] = _iu_active
                _iu["bar_visible"] = _iu_bar_visible
                if _iu_owner_k == "root":
                    _h_copy["intimate_update"] = _iu
                else:
                    _out_copy = dict(_h_copy["outcome"])
                    _out_copy["intimate_update"] = _iu
                    _h_copy["outcome"] = _out_copy
            _norm_hist.append(_h_copy)
        session["history"] = _norm_hist

    # Player Excitement HUD Enrichment (strictly child-safe & combat-gated)
    session["player_excitement"] = None
    session["player_physical_state"] = None
    try:
        from mechanics.characters.physical_state import (
            is_default_standing_posture as _hud_is_def_stand,
            normalize_holding_is_empty as _hud_is_empty_hold,
        )

        _pp_phys = phys_st if isinstance(phys_st, dict) else {}
        _pp_actors = _pp_phys.get("actors") if isinstance(_pp_phys.get("actors"), dict) else {}
        _pp_char = dict(char) if isinstance(char, dict) else (
            dict(session["character"]) if isinstance(session.get("character"), dict) else {}
        )
        _pp_name = str(_pp_char.get("name") or "").strip()
        _pp_key = (
            find_player_actor_key(
                dict(_pp_actors),
                party=[(_pp_char, [])] if _pp_char else [],
                session_id=session.get("id"),
            )
            if _pp_actors
            else ""
        )
        if _pp_key not in _pp_actors and _pp_name:
            _pp_key = match_actor_key(_pp_name, _pp_actors)
        _pp_act = _pp_actors.get(_pp_key) if (_pp_key and isinstance(_pp_actors.get(_pp_key), dict)) else {}
        if _pp_act:
            _pp_posture = str(_pp_act.get("posture") or "").strip()
            _pp_pos_nd = bool(_pp_posture and not _hud_is_def_stand(_pp_posture))
            _pp_holding = str(_pp_act.get("holding") or "").strip()
            _pp_hold_act = bool(
                _pp_holding
                and _pp_holding.lower() != "weapon"
                and not _hud_is_empty_hold(_pp_holding)
            )
            _pp_stage_st = session.get("scene_stage_state") if isinstance(session.get("scene_stage_state"), dict) else {}
            _pp_pa_map = _pp_stage_st.get("player_anchors") if isinstance(_pp_stage_st.get("player_anchors"), dict) else {}
            _pp_in_cover = any(
                isinstance(_pa_v, dict) and bool(_pa_v.get("cover_active"))
                for _pa_v in _pp_pa_map.values()
            )
            _pp_wet = bool(_pp_act.get("is_wet"))
            _pp_bloodied = bool(_pp_act.get("is_bloodied"))
            _pp_cloth = _pp_act.get("clothing") if isinstance(_pp_act.get("clothing"), dict) else {}
            _pp_removed_acc = [
                _sl
                for _sl in _HUD_ACC_SLOTS
                if str(_pp_cloth.get(_sl) or "").strip().lower() == "removed"
                or str(_pp_cloth.get(_sl) or "").strip().lower().startswith("removed")
            ]
            session["player_physical_state"] = {
                "posture": _pp_posture if _pp_pos_nd else "",
                "posture_is_non_default": _pp_pos_nd,
                "holding": _pp_holding if _pp_hold_act else "",
                "holding_is_active": _pp_hold_act,
                "in_cover": _pp_in_cover,
                "is_wet": _pp_wet,
                "is_bloodied": _pp_bloodied,
                "removed_accessories": _pp_removed_acc,
                "has_non_default": bool(
                    _pp_pos_nd or _pp_hold_act or _pp_in_cover or _pp_wet or _pp_bloodied or bool(_pp_removed_acc)
                ),
            }
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception as _pp_err:
        logger.debug(f"Could not enrich player_physical_state: {_pp_err}")
    try:
        _hud_phys = phys_st if isinstance(phys_st, dict) else {}
        _hud_actors = _hud_phys.get("actors") if isinstance(_hud_phys.get("actors"), dict) else {}
        _hud_exc = _hud_phys.get("excitement") if isinstance(_hud_phys.get("excitement"), dict) else {}
        _hud_flow = _hud_phys.get("intimacy_flow") if isinstance(_hud_phys.get("intimacy_flow"), dict) else {}
        _hud_climax = _hud_phys.get("climax_state") if isinstance(_hud_phys.get("climax_state"), dict) else {}

        _hud_dps_low = {
            str(x).strip().lower()
            for x in ([session.get("dialogue_partner")] + list(session.get("dialogue_partners") or []))
            if x and str(x).strip().lower() != "none"
        }
        _hud_char = dict(char) if isinstance(char, dict) else (
            dict(session["character"]) if isinstance(session.get("character"), dict) else {}
        )
        _hud_child_blocked = bool(is_child_player_profile(session, _hud_char))
        if not _hud_child_blocked:
            for _cn in (session.get("current_npcs") or []):
                if not isinstance(_cn, dict):
                    continue
                _cn_nm = str(_cn.get("name") or "").strip().lower()
                if _cn_nm and (not _hud_dps_low or _cn_nm in _hud_dps_low):
                    if _cn.get("age_group") == "child" or is_child_record(_cn, scen_key=str(session.get("scenario") or "")):
                        _hud_child_blocked = True
                        break

        if not _hud_child_blocked and not in_combat:
            _hud_p_name = str(_hud_char.get("name") or "").strip()
            _hud_p_key = (
                find_player_actor_key(
                    dict(_hud_actors),
                    party=[(_hud_char, [])] if _hud_char else [],
                    session_id=session.get("id"),
                )
                if _hud_actors
                else ""
            )
            if _hud_p_key not in _hud_actors and _hud_p_name:
                _hud_p_key = match_actor_key(_hud_p_name, _hud_actors)
            _hud_p_act = _hud_actors.get(_hud_p_key) if (_hud_p_key and isinstance(_hud_actors.get(_hud_p_key), dict)) else {}

            _hud_exc_actors = _hud_exc.get("actors") if isinstance(_hud_exc.get("actors"), dict) else {}
            _hud_p_exc: dict[str, Any] = {}
            for _cand_pk in (_hud_p_key, _hud_p_name, "player", "you"):
                if _cand_pk and isinstance(_hud_exc_actors.get(_cand_pk), dict):
                    _hud_p_exc = _hud_exc_actors[_cand_pk]
                    break
            if not _hud_p_exc and _hud_p_name and _hud_exc_actors:
                _m_exc_pk = match_actor_key(_hud_p_name, _hud_exc_actors)
                if _m_exc_pk and isinstance(_hud_exc_actors.get(_m_exc_pk), dict):
                    _hud_p_exc = _hud_exc_actors[_m_exc_pk]

            from mechanics.intimacy.desire_room import is_session_in_desire_room as _is_in_desire_hud_enr

            _in_desire_hud_enr = _is_in_desire_hud_enr(session)
            _hud_last_iu: dict[str, Any] | None = None
            _hud_raw_hist = session.get("history") or []
            for _h_i in reversed(_hud_raw_hist[-3:]):
                if isinstance(_h_i, dict):
                    if not _in_desire_hud_enr and _h_i.get("is_desire_room"):
                        continue
                    _c_iu = _h_i.get("intimate_update") or (
                        (_h_i.get("outcome") or {}).get("intimate_update")
                        if isinstance(_h_i.get("outcome"), dict)
                        else None
                    )
                    if isinstance(_c_iu, dict):
                        _hud_last_iu = _c_iu
                        break

            _in_refr_hud, _refr_mins_hud = is_in_refractory_cooldown(session, _hud_phys)
            _p_in_refr_hud = bool(_in_refr_hud and _hud_exc.get("player_in_refractory") is not False)

            _raw_hud_stage = (
                _hud_exc.get("stage")
                or _hud_flow.get("stage")
                or (_hud_last_iu.get("stage") if isinstance(_hud_last_iu, dict) else "")
            )
            _hud_stage = normalize_stage_code(_raw_hud_stage, default="") if _raw_hud_stage else ""
            if not _hud_stage:
                _raw_hud_sk = (
                    _hud_exc.get("stage_key")
                    or _hud_flow.get("stage_key")
                    or (_hud_last_iu.get("stage_key") if isinstance(_hud_last_iu, dict) else "")
                )
                if _raw_hud_sk:
                    _hud_stage = STAGE_KEY_TO_CODE.get(str(_raw_hud_sk).strip().lower(), "")
            _hud_stage_key = STAGE_KEY_MAP.get(_hud_stage, "") if _hud_stage in STAGE_KEY_MAP else ""

            _p_s0_cleared = bool(
                _hud_stage == "S0"
                and not _hud_exc.get("bar_visible")
                and not _hud_exc.get("active")
                and not _p_in_refr_hud
            )
            if _p_s0_cleared:
                _hud_last_iu = None

            _raw_p_meter = (
                _hud_p_exc.get("meter")
                if _hud_p_exc.get("meter") is not None
                else (_hud_last_iu.get("player_meter") if isinstance(_hud_last_iu, dict) else 0)
            )
            _raw_p_delta = (
                _hud_p_exc.get("delta")
                if _hud_p_exc.get("delta") is not None
                else (_hud_last_iu.get("player_delta") if isinstance(_hud_last_iu, dict) else 0)
            )
            _p_meter_val = max(0, min(100, int(_raw_p_meter or 0)))
            _p_delta_val = int(_raw_p_delta or 0)
            _p_status_val = str(
                _hud_p_exc.get("status")
                or (_hud_last_iu.get("player_status") if isinstance(_hud_last_iu, dict) else "")
                or ""
            ).strip()
            _p_status_key = (
                str(
                    _hud_p_exc.get("status_key")
                    or (_hud_last_iu.get("player_status_key") if isinstance(_hud_last_iu, dict) else "")
                    or ""
                ).strip()
                or derive_excitement_status_key(_p_status_val, _p_meter_val)
            )
            _p_climaxes_count_val = int(
                _hud_p_exc.get("climaxes_count", 0)
                or (_hud_last_iu.get("player_climaxes_count", 0) if isinstance(_hud_last_iu, dict) else 0)
                or 0
            )
            _p_climaxed_val = bool(
                _hud_climax.get("player_climaxed")
                or _hud_p_exc.get("climaxed")
                or _p_climaxes_count_val > 0
                or (isinstance(_hud_last_iu, dict) and _hud_last_iu.get("player_climaxed"))
            )
            if _p_climaxed_val and _p_climaxes_count_val <= 0:
                _p_climaxes_count_val = 1
            _p_bar_visible = bool(
                not _p_s0_cleared
                and (
                    _p_meter_val > 0
                    or _p_in_refr_hud
                    or _p_climaxed_val
                )
            )
            _p_exc_visible = bool(
                not _p_s0_cleared
                and (
                    _p_bar_visible
                    or _hud_stage in ("S1", "S2", "S3", "S4", "S5", "S6")
                    or bool(_hud_exc.get("bar_visible"))
                )
            )

            if _p_exc_visible:
                _p_cloth_d = _hud_p_act.get("clothing") if isinstance(_hud_p_act.get("clothing"), dict) else {}
                _p_canon_d = _hud_p_act.get("canonical_outfit") if isinstance(_hud_p_act.get("canonical_outfit"), dict) else {}
                _p_gender_s = str(_hud_char.get("gender") or _hud_p_act.get("gender") or "Male")
                _p_ubot_s = str(_p_cloth_d.get("under_bottom") or "").lower()
                _p_utop_s = str(_p_cloth_d.get("under_top") or "").lower()
                session["player_excitement"] = {
                    "visible": _p_bar_visible,
                    "active": bool(_hud_stage in ("S3", "S4", "S5") and not _hud_exc.get("turn_off_terminated")),
                    "actor_name": _hud_p_name or "You",
                    "meter": _p_meter_val,
                    "delta": _p_delta_val,
                    "status": _p_status_val,
                    "status_key": _p_status_key,
                    "climaxed": _p_climaxed_val,
                    "climaxes_count": _p_climaxes_count_val,
                    "stage": _hud_stage,
                    "stage_key": _hud_stage_key,
                    "in_refractory": _p_in_refr_hud,
                    "refractory_remaining_minutes": int(_refr_mins_hud if _p_in_refr_hud else 0),
                    "posture": str(_hud_p_act.get("posture") or "").strip(),
                    "clothing_summary": compute_clothing_summary_badge(_p_cloth_d, gender=_p_gender_s) if _p_cloth_d else "",
                    "clothing_slots": extract_worn_garment_summary(_p_cloth_d, _p_canon_d),
                    "bottom_worn": has_blocking_lower_garment(_p_cloth_d, _p_canon_d),
                    "commando": ("commando" in _p_ubot_s),
                    "braless": ("bra-less" in _p_utop_s or "braless" in _p_utop_s),
                }
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception as _hud_exc_err:
        logger.debug(f"Could not enrich player_excitement: {_hud_exc_err}")

    # Unified Scene Actor State projection (single source for SceneStatusCard & PresentNpcsCard dedup)
    session["scene_actor_state"] = None
    try:
        from mechanics.characters.physical_state import (
            extract_tracked_garment_items as _extract_tracked_g,
            is_actor_fully_clothed as _is_fc_scene,
        )
        from mechanics.intimacy.intimate_excitement import (
            format_aroused_status_detail as _fmt_ar_detail,
            get_partner_aroused_dc_relief as _get_ar_dc,
            normalize_aroused_sources as _norm_ar_src,
            resolve_non_intimate_player_action as _res_ni_act,
        )

        _sas_phys = phys_st if isinstance(phys_st, dict) else {}
        _sas_actors = _sas_phys.get("actors") if isinstance(_sas_phys.get("actors"), dict) else {}
        _sas_exc = _sas_phys.get("excitement") if isinstance(_sas_phys.get("excitement"), dict) else {}
        _sas_flow = _sas_phys.get("intimacy_flow") if isinstance(_sas_phys.get("intimacy_flow"), dict) else {}
        _sas_climax = _sas_phys.get("climax_state") if isinstance(_sas_phys.get("climax_state"), dict) else {}
        _sas_char = dict(char) if isinstance(char, dict) else (
            dict(session["character"]) if isinstance(session.get("character"), dict) else {}
        )
        _sas_p_name = str(_sas_char.get("name") or "You").strip()
        _sas_p_key = (
            find_player_actor_key(
                dict(_sas_actors),
                party=[(_sas_char, [])] if _sas_char else [],
                session_id=session.get("id"),
            )
            if _sas_actors
            else ""
        )
        if _sas_p_key not in _sas_actors and _sas_p_name:
            _sas_p_key = match_actor_key(_sas_p_name, _sas_actors)
        _sas_p_act = _sas_actors.get(_sas_p_key) if (_sas_p_key and isinstance(_sas_actors.get(_sas_p_key), dict)) else {}
        _sas_p_cloth = _sas_p_act.get("clothing") if isinstance(_sas_p_act.get("clothing"), dict) else {}
        _sas_p_canon = _sas_p_act.get("canonical_outfit") if isinstance(_sas_p_act.get("canonical_outfit"), dict) else {}
        _sas_p_gender = str(_sas_char.get("gender") or _sas_p_act.get("gender") or "Male")

        _sas_child_blocked = bool(is_child_player_profile(session, _sas_char))
        _sas_dps_list = [
            str(x).strip()
            for x in (
                list(session.get("dialogue_partners") or [])
                if isinstance(session.get("dialogue_partners"), list) and session.get("dialogue_partners")
                else ([session.get("dialogue_partner")] if session.get("dialogue_partner") else [])
            )
            if str(x or "").strip() and str(x or "").strip().lower() != "none"
        ]
        _sas_dps_low = {d.lower() for d in _sas_dps_list}
        if not _sas_child_blocked:
            for _cn_s in (session.get("current_npcs") or []):
                if not isinstance(_cn_s, dict):
                    continue
                _cn_sn = str(_cn_s.get("name") or "").strip().lower()
                if _cn_sn and (not _sas_dps_low or _cn_sn in _sas_dps_low):
                    if _cn_s.get("age_group") == "child" or is_child_record(_cn_s, scen_key=str(session.get("scenario") or "")):
                        _sas_child_blocked = True
                        break

        _sas_stage_raw = str(_sas_exc.get("stage") or _sas_flow.get("stage") or "").strip().upper()
        _sas_in_intimate = bool(
            not _sas_child_blocked
            and not in_combat
            and (
                _sas_stage_raw in ("S3", "S4", "S5", "S6")
                or bool(_sas_exc.get("active"))
                or bool(_sas_exc.get("solo_mode"))
            )
        )
        _sas_mode = "intimate" if _sas_in_intimate else ("combat" if in_combat else "scene")
        _sas_stage_st = session.get("scene_stage_state") if isinstance(session.get("scene_stage_state"), dict) else {}
        _sas_pa_map = _sas_stage_st.get("player_anchors") if isinstance(_sas_stage_st.get("player_anchors"), dict) else {}
        _sas_in_cover = False
        _sas_focal = str(session.get("focal_point") or "").strip()
        for _pa_s in _sas_pa_map.values():
            if isinstance(_pa_s, dict) and _pa_s.get("cover_active"):
                _sas_in_cover = True
                if not _sas_focal:
                    _sas_focal = str(_pa_s.get("focal_point") or "").strip()
        _sas_stl = session.get("stealth_state") if isinstance(session.get("stealth_state"), dict) else {}
        _sas_is_stl = str(_sas_stl.get("stance") or "").strip().lower() == "stealth"
        _sas_cbt_tgt = str(_sas_phys.get("combat_focus") or "").strip()
        if _sas_cbt_tgt.lower() == "none":
            _sas_cbt_tgt = ""

        _DRIVE_STATE_DISPLAY = {
            "wants_romance": "Wants Romance",
            "lustful": "Lustful",
            "afterglow": "Afterglow",
        }
        _STAGE_ACTION_FALLBACKS = {
            "foreplay": "Kissing and caressing",
            "intercourse": "Moving together",
        }

        def _normalize_stage_action(raw_act: str) -> str:
            s_act = str(raw_act or "").strip()
            return _STAGE_ACTION_FALLBACKS.get(s_act.lower(), s_act)

        _sas_p_action = _normalize_stage_action(str(_sas_p_act.get("current_action") or "").strip())
        if not _sas_p_action and _sas_mode != "intimate":
            _sas_p_action = _res_ni_act(
                is_combat=bool(in_combat),
                combat_target=_sas_cbt_tgt,
                is_stealth=_sas_is_stl,
                cover_active=_sas_in_cover,
                dialogue_partners=_sas_dps_list,
            )

        _NEG_ST_TOKENS = (
            "bloodied", "exhausted", "bleed", "poison", "burn", "stun", "prone", "weaken",
            "wound", "curse", "drain", "freeze", "misfortune", "soaked", "chilled",
            "overheated", "exposed", "drunk", "drowsy", "shaken", "confused", "corroded",
            "put off",
        )
        _POS_ST_TOKENS = (
            "in cover", "focus", "shield", "buff", "bless", "haste", "regen", "inspire",
            "guard", "satisfied", "omikuji", "fortune", "warm", "cooling", "vigor", "cozy",
            "sheltered", "well-fed", "refreshed", "relaxed", "pheromone", "lucidity",
            "iron skin", "arcane surge", "fury", "reflex", "precision", "aegis",
        )
        _MOOD_ST_TOKENS = (
            "aroused", "flustered", "lustful", "wants romance",
        )
        _VIOLET_ST_TOKENS = (
            "hypersensitive", "afterglow",
        )
        _WARNING_ST_TOKENS = (
            "refractory",
        )
        _MOD_LABEL_MAP = {
            "int": "INT", "per": "PER", "str": "STR", "end": "END", "cha": "CHA",
            "agi": "AGI", "luk": "LUK", "init_mod": "INIT", "mp_regen": "MP/r", "hp_regen": "HP/r",
        }

        def _build_status_detail_entry(raw_entry: Any, *, default_polarity: str = "neutral") -> dict[str, Any] | None:
            if isinstance(raw_entry, dict):
                nm = str(raw_entry.get("name") or "").strip()
                if not nm:
                    return None
                meta = raw_entry.get("metadata") if isinstance(raw_entry.get("metadata"), dict) else {}
                raw_rem = raw_entry.get("remaining_duration")
                if raw_rem is None:
                    raw_rem = raw_entry.get("duration")
                dur = None
                try:
                    if raw_rem is not None and float(raw_rem) > 0:
                        dur = int(round(float(raw_rem)))
                except (TypeError, ValueError):
                    dur = None
                dur_unit = ""
                if dur is not None:
                    dur_unit = "m" if str(raw_entry.get("duration_type") or "").strip().lower() == "minutes" else "t"
                try:
                    stacks = max(1, int(raw_entry.get("intensity_stacks") or raw_entry.get("stacks") or 1))
                except (TypeError, ValueError):
                    stacks = 1
                mods = meta.get("modifiers") if isinstance(meta.get("modifiers"), dict) else {}
                mod_parts: list[str] = []
                for mk, mv in mods.items():
                    if isinstance(mv, bool) or not isinstance(mv, (int, float)) or mv == 0:
                        continue
                    mlbl = _MOD_LABEL_MAP.get(str(mk).lower(), str(mk).upper().replace("_", " "))
                    mval = int(mv) if float(mv).is_integer() else round(float(mv), 1)
                    sign = "+" if mval > 0 else ""
                    mod_parts.append(f"{sign}{mval} {mlbl}")
                detail = ", ".join(mod_parts)
                if not detail:
                    detail = str(meta.get("description") or raw_entry.get("description") or "").strip()
            else:
                nm = str(raw_entry or "").strip()
                if not nm:
                    return None
                dur = None
                dur_unit = ""
                stacks = 1
                detail = ""
            low = nm.lower()
            if "refractory recovery" in low:
                m_rm = re.search(r"\[(\d+)\s*min", nm, re.IGNORECASE)
                nm = "Refractory"
                low = "refractory"
                if m_rm and dur is None:
                    dur = int(m_rm.group(1))
                    dur_unit = "m"
            elif "put off" in low and dur is None:
                m_po = re.search(r"\[(\d+)\s*turn", nm, re.IGNORECASE)
                nm = "Put Off"
                low = "put off"
                if m_po:
                    dur = int(m_po.group(1))
                    dur_unit = "t"
            if any(tok in low for tok in _NEG_ST_TOKENS):
                pol = "negative"
            elif any(tok in low for tok in _VIOLET_ST_TOKENS):
                pol = "violet"
            elif any(tok in low for tok in _WARNING_ST_TOKENS):
                pol = "warning"
            elif any(tok in low for tok in _MOOD_ST_TOKENS):
                pol = "mood"
            elif any(tok in low for tok in _POS_ST_TOKENS):
                pol = "positive"
            else:
                pol = default_polarity
            return {
                "name": nm,
                "polarity": pol,
                "duration": dur,
                "duration_unit": dur_unit,
                "stacks": stacks,
                "detail": detail,
            }

        _sas_p_status_tags: list[str] = []
        _sas_p_status_details: list[dict[str, Any]] = []
        _sas_p_comp = str(_sas_p_act.get("composure") or "").strip().lower()
        if _sas_p_comp and _sas_p_comp not in ("composed", "disheveled"):
            _cp_lbl = _sas_p_comp.capitalize()
            _sas_p_status_tags.append(_cp_lbl)
            _ent = _build_status_detail_entry(_cp_lbl)
            if _ent:
                _sas_p_status_details.append(_ent)
        if _sas_p_act.get("is_wet"):
            _sas_p_status_tags.append("Wet")
            _ent = _build_status_detail_entry("Wet")
            if _ent:
                _sas_p_status_details.append(_ent)
        if _sas_p_act.get("is_bloodied"):
            _sas_p_status_tags.append("Bloodied")
            _ent = _build_status_detail_entry("Bloodied", default_polarity="negative")
            if _ent:
                _sas_p_status_details.append(_ent)
        if _sas_in_cover:
            _sas_p_status_tags.append("In Cover")
            _ent = _build_status_detail_entry("In Cover", default_polarity="positive")
            if _ent:
                _sas_p_status_details.append(_ent)
        _sas_p_has_afterglow = bool(_sas_stage_raw == "S6")
        for _se_p in (cd.sanitize_status_effects(_sas_char.get("status_effects") or []) or [])[:4]:
            _se_lbl = str(_se_p.get("name") or _se_p) if isinstance(_se_p, dict) else str(_se_p)
            _se_low = _se_lbl.strip().lower()
            if "aroused" in _se_low:
                continue
            if _sas_p_has_afterglow and _se_low.startswith("satisfied"):
                continue
            if _se_lbl and _se_lbl not in _sas_p_status_tags:
                _ent = _build_status_detail_entry(_se_p)
                if _ent:
                    _sas_p_status_tags.append(_ent["name"])
                    _sas_p_status_details.append(_ent)

        from mechanics.intimacy.desire_room import (
            is_desire_room_bystander as _sas_is_dr_bystander,
            is_session_in_desire_room as _sas_in_desire_room,
        )

        _sas_eff_stage = ""
        if _sas_stage_raw in ("S1", "S2", "S3", "S4", "S5", "S6"):
            _sas_eff_stage = _sas_stage_raw
        elif _sas_stage_raw == "S0" and _sas_in_desire_room(session):
            _sas_eff_stage = "S0"
        _sas_eff_stage_key = (
            STAGE_KEY_MAP.get(_sas_eff_stage, "social" if _sas_eff_stage == "S0" else "")
            if _sas_eff_stage
            else ""
        )

        _sas_p_tracked = (
            _extract_tracked_g(_sas_p_cloth, _sas_p_canon, gender=_sas_p_gender)
            if _sas_in_intimate
            else {"items": [], "commando": False, "braless": False, "is_fully_clothed": _is_fc_scene(_sas_p_cloth, gender=_sas_p_gender)}
        )
        _sas_p_exc_info = session.get("player_excitement") if isinstance(session.get("player_excitement"), dict) else None
        _sas_p_removed_acc = [
            _sl
            for _sl in _HUD_ACC_SLOTS
            if str(_sas_p_cloth.get(_sl) or "").strip().lower().startswith("removed")
        ]
        _sas_player_obj = {
            "name": _sas_p_name,
            "stage": _sas_eff_stage,
            "stage_key": _sas_eff_stage_key,
            "action": _sas_p_action,
            "posture": str(_sas_p_act.get("posture") or "").strip(),
            "holding": str(_sas_p_act.get("holding") or "").strip(),
            "status_effects": _sas_p_status_tags,
            "status_details": _sas_p_status_details,
            "clothing_summary": compute_clothing_summary_badge(_sas_p_cloth, gender=_sas_p_gender) if _sas_p_cloth else "",
            "removed_accessories": _sas_p_removed_acc,
            "is_fully_clothed": bool(_sas_p_tracked["is_fully_clothed"]),
            "clothing_items": _sas_p_tracked["items"] if _sas_in_intimate else [],
            "commando": bool(_sas_p_tracked["commando"]),
            "braless": bool(_sas_p_tracked["braless"]),
            "excitement": _sas_p_exc_info,
        }

        _sas_partners: list[dict[str, Any]] = []
        _sas_active_partner_names: list[str] = []
        _sas_solo = bool(_sas_exc.get("solo_mode"))
        if _sas_in_intimate and not _sas_solo:
            _sas_exc_actors = _sas_exc.get("actors") if isinstance(_sas_exc.get("actors"), dict) else {}
            _sas_p_stages = {
                str(_spk or "").strip().lower(): _spv
                for _spk, _spv in (_sas_flow.get("partner_stages") or {}).items()
                if str(_spk or "").strip()
            } if isinstance(_sas_flow.get("partner_stages"), dict) else {}
            _sas_p_clim = _sas_climax.get("partner_climaxes") if isinstance(_sas_climax.get("partner_climaxes"), dict) else {}
            _sas_curr_npcs_map = {
                str(n.get("name") or "").strip().lower(): n
                for n in (session.get("current_npcs") or [])
                if isinstance(n, dict) and str(n.get("name") or "").strip()
            }
            _sas_p_candidates: list[str] = []
            _sas_cand_seen: set[str] = set()
            for _cand_src in (
                list(_sas_exc.get("current_partners") or []),
                list(_sas_dps_list),
                [
                    str(_ek_cand).strip()
                    for _ek_cand in _sas_exc_actors.keys()
                    if str(_ek_cand or "").strip().lower() in _sas_curr_npcs_map
                ],
            ):
                for _cand_nm in _cand_src:
                    _c_clean = str(_cand_nm or "").strip()
                    _c_low = _c_clean.lower()
                    if not _c_clean or _c_low in _sas_cand_seen or _c_low == _sas_p_name.lower():
                        continue
                    _c_npc_rec = _sas_curr_npcs_map.get(_c_low)
                    if isinstance(_c_npc_rec, dict):
                        if _sas_is_dr_bystander(_c_npc_rec):
                            continue
                        if _c_npc_rec.get("age_group") == "child" or is_child_record(_c_npc_rec, scen_key=str(session.get("scenario") or "")):
                            continue
                    _sas_cand_seen.add(_c_low)
                    _sas_p_candidates.append(_c_clean)
            _sas_seen_p: set[str] = {_sas_p_name.lower()}
            for _pn_s in _sas_p_candidates:
                _pn_clean = str(_pn_s or "").strip()
                _pn_low = _pn_clean.lower()
                if not _pn_clean or _pn_low in _sas_seen_p:
                    continue
                _sas_seen_p.add(_pn_low)
                _pk_s = match_actor_key(_pn_clean, _sas_actors) if _sas_actors else ""
                _pa_s = _sas_actors.get(_pk_s) if (_pk_s and isinstance(_sas_actors.get(_pk_s), dict)) else {}
                _npc_s = _sas_curr_npcs_map.get(_pn_low) or {}
                _pc_s = _pa_s.get("clothing") if isinstance(_pa_s.get("clothing"), dict) else {}
                _pcan_s = _pa_s.get("canonical_outfit") if isinstance(_pa_s.get("canonical_outfit"), dict) else {}
                _pg_s = str(_npc_s.get("gender") or _pa_s.get("gender") or "Female")
                _p_tracked = _extract_tracked_g(_pc_s, _pcan_s, gender=_pg_s)
                _pe_s: dict[str, Any] = {}
                for _ek_s, _ev_s in _sas_exc_actors.items():
                    if isinstance(_ev_s, dict) and str(_ek_s).strip().lower() == _pn_low:
                        _pe_s = _ev_s
                        break
                _p_st_code = normalize_stage_code(
                    _pe_s.get("stage") or _sas_p_stages.get(_pn_low) or _sas_stage_raw or "S3",
                    default="S3",
                )
                _p_meter = max(0, min(100, int(_pe_s.get("meter", 0) or 0)))
                _p_st_txt = str(_pe_s.get("status") or "").strip()
                _p_st_key = str(_pe_s.get("status_key") or "").strip() or derive_excitement_status_key(_p_st_txt, _p_meter)
                _p_ar_sources = _norm_ar_src(_pe_s.get("aroused_sources"))
                _p_po_turns = max(0, int(_pe_s.get("put_off_turns", 0) or 0))
                _p_clim_cnt = int(_pe_s.get("climaxes_count", 0) or 0)
                _p_is_climaxed = bool(_sas_p_clim.get(_pn_clean) or _pe_s.get("climaxed") or _p_clim_cnt > 0)
                _p_refr_map_s = _sas_exc.get("refractory_partners") if isinstance(_sas_exc.get("refractory_partners"), dict) else {}
                _p_in_refr_s = bool(
                    _p_refr_map_s.get(_pn_clean)
                    or any(str(rk).strip().lower() == _pn_low and bool(rv) for rk, rv in _p_refr_map_s.items())
                )
                _p_is_fem_s = ("male" not in _pg_s.lower()) or ("female" in _pg_s.lower())
                _p_in_s6 = (_p_st_code == "S6" or _sas_stage_raw == "S6")
                _p_tags: list[str] = []
                _p_status_details: list[dict[str, Any]] = []
                _p_comp = str(_pa_s.get("composure") or "").strip().lower()
                if _p_comp and _p_comp not in ("composed", "disheveled"):
                    _p_cp_lbl = _p_comp.capitalize()
                    _p_tags.append(_p_cp_lbl)
                    _ent = _build_status_detail_entry(_p_cp_lbl)
                    if _ent:
                        _p_status_details.append(_ent)
                if _p_in_s6:
                    _p_tags.append("Afterglow")
                    _p_status_details.append({
                        "name": "Afterglow",
                        "polarity": "violet",
                        "duration": None,
                        "duration_unit": "",
                        "stacks": 1,
                        "detail": "",
                    })
                else:
                    _npc_drive = str(_npc_s.get("visible_drive_state") or "").strip().lower()
                    if _npc_drive in _DRIVE_STATE_DISPLAY and _npc_drive != "afterglow":
                        _drv_lbl = _DRIVE_STATE_DISPLAY[_npc_drive]
                        if _drv_lbl not in _p_tags:
                            _p_tags.append(_drv_lbl)
                            _p_status_details.append({
                                "name": _drv_lbl,
                                "polarity": "mood",
                                "duration": None,
                                "duration_unit": "",
                                "stacks": 1,
                                "detail": "",
                            })
                    if _p_ar_sources:
                        _ar_stacks = len(_p_ar_sources)
                        _ar_max_t = max(int(e["turns"]) for e in _p_ar_sources)
                        _p_tags.append(f"Aroused ×{_ar_stacks}")
                        _p_status_details.append({
                            "name": "Aroused",
                            "polarity": "mood",
                            "duration": _ar_max_t,
                            "duration_unit": "t",
                            "stacks": _ar_stacks,
                            "detail": _fmt_ar_detail(_p_ar_sources),
                            "aroused_sources": _p_ar_sources,
                            "aroused_bonus_pct": _ar_stacks * 15,
                            "aroused_dc_relief": _get_ar_dc(_ar_stacks),
                        })
                    if _p_po_turns > 0:
                        _p_tags.append("Put Off")
                        _p_status_details.append({
                            "name": "Put Off",
                            "polarity": "negative",
                            "duration": _p_po_turns,
                            "duration_unit": "t",
                            "stacks": 1,
                            "detail": "",
                        })
                    if _p_is_fem_s and _p_clim_cnt >= 1 and _p_st_code in ("S3", "S4", "S5"):
                        _p_tags.append("Hypersensitive")
                        _p_status_details.append({
                            "name": "Hypersensitive",
                            "polarity": "violet",
                            "duration": None,
                            "duration_unit": "",
                            "stacks": 1,
                            "detail": "",
                        })
                if _pa_s.get("is_wet"):
                    _p_tags.append("Wet")
                    _ent = _build_status_detail_entry("Wet")
                    if _ent:
                        _p_status_details.append(_ent)
                if _pa_s.get("is_bloodied"):
                    _p_tags.append("Bloodied")
                    _ent = _build_status_detail_entry("Bloodied", default_polarity="negative")
                    if _ent:
                        _p_status_details.append(_ent)
                _p_sat_str = str(_pe_s.get("satisfaction_state") or "").strip().lower()
                for _se_n in (cd.sanitize_status_effects(_npc_s.get("status_effects") or []) or [])[:4]:
                    _se_nl = str(_se_n.get("name") or _se_n) if isinstance(_se_n, dict) else str(_se_n)
                    _se_nlow = _se_nl.strip().lower()
                    if "aroused" in _se_nlow and (_p_ar_sources or _p_in_s6):
                        continue
                    if "put off" in _se_nlow and (_p_po_turns > 0 or _p_in_s6):
                        continue
                    if "hypersensitive" in _se_nlow and ((_p_is_fem_s and _p_clim_cnt >= 1) or _p_in_s6):
                        continue
                    if _se_nlow.startswith("satisfied") and (_p_in_s6 or _p_sat_str == "satisfied"):
                        continue
                    _ent = _build_status_detail_entry(_se_n)
                    if _ent and _ent["name"] not in _p_tags:
                        _p_tags.append(_ent["name"])
                        _p_status_details.append(_ent)

                _sas_active_partner_names.append(_pn_clean)
                _p_removed_acc = [
                    _sl
                    for _sl in _HUD_ACC_SLOTS
                    if str(_pc_s.get(_sl) or "").strip().lower().startswith("removed")
                ]
                _sas_partners.append({
                    "name": _pn_clean,
                    "stage": _p_st_code,
                    "stage_key": STAGE_KEY_MAP.get(_p_st_code, "early_intimacy"),
                    "action": _normalize_stage_action(str(_pa_s.get("current_action") or "").strip()),
                    "posture": str(_pa_s.get("posture") or "").strip(),
                    "status_effects": _p_tags,
                    "status_details": _p_status_details,
                    "clothing_summary": compute_clothing_summary_badge(_pc_s, gender=_pg_s) if _pc_s else str(_npc_s.get("clothing_status") or ""),
                    "removed_accessories": _p_removed_acc,
                    "is_fully_clothed": bool(_p_tracked["is_fully_clothed"]),
                    "clothing_items": _p_tracked["items"],
                    "commando": bool(_p_tracked["commando"]),
                    "braless": bool(_p_tracked["braless"]),
                    "excitement": {
                        "visible": bool(_p_meter > 0 or _p_is_climaxed or _p_in_refr_s),
                        "meter": _p_meter,
                        "delta": int(_pe_s.get("delta", 0) or 0),
                        "status": _p_st_txt,
                        "status_key": _p_st_key,
                        "climaxed": _p_is_climaxed,
                        "climaxes_count": _p_clim_cnt,
                        "in_refractory": _p_in_refr_s,
                        "satisfaction_state": str(_pe_s.get("satisfaction_state") or ""),
                        "aroused_sources": _p_ar_sources,
                        "aroused_stacks": len(_p_ar_sources),
                        "put_off_turns": _p_po_turns,
                    },
                })

        _sas_active_low = {nm.lower() for nm in _sas_active_partner_names}
        for _cn_mark in (session.get("current_npcs") or []):
            if isinstance(_cn_mark, dict):
                _cn_mark["is_active_intimate_partner"] = bool(
                    _sas_in_intimate and str(_cn_mark.get("name") or "").strip().lower() in _sas_active_low
                )

        from mechanics.world.locations import humanize_focal_point as _humanize_fp_sas
        _sas_focal_hum = _humanize_fp_sas(
            _sas_focal,
            session_id=sid_int,
            node_id=str(session.get("current_node_id") or ""),
            scenario_key=str(session.get("scenario") or ""),
            char_name=str((_sas_player_obj or {}).get("name") or ""),
        )
        session["scene_actor_state"] = {
            "mode": _sas_mode,
            "solo_mode": _sas_solo,
            "stage": _sas_eff_stage,
            "stage_key": _sas_eff_stage_key,
            "surface": str(_sas_phys.get("contact_surface") or _sas_flow.get("contact_surface") or "").strip(),
            "focal_point": _sas_focal_hum,
            "player": _sas_player_obj,
            "partners": _sas_partners,
            "active_partner_names": _sas_active_partner_names,
        }
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception as _sas_err:
        logger.debug(f"Could not enrich scene_actor_state: {_sas_err}")

    # Active Dialogue Mood & Social Energy/Vibe Enrichment (qualitative only; paused during combat or S3+ active erotic scenes)
    session["active_dialogue_mood"] = None
    session["active_dialogue_social"] = []
    try:
        from mechanics.characters.physical_state import is_session_in_erotic_dialogue as _adv_is_erotic
        _exc_st_enr = (phys_st.get("excitement") or {}) if isinstance(phys_st, dict) else {}
        _flow_st_enr = (phys_st.get("intimacy_flow") or {}) if isinstance(phys_st, dict) else {}
        _sess_stage_enr = normalize_stage_code(
            _exc_st_enr.get("stage") or _flow_st_enr.get("stage"),
            default="",
        )
        _any_npc_exc_active = any(
            isinstance(_nx, dict) and bool(_nx.get("excitement_active"))
            for _nx in (session.get("current_npcs") or [])
        )
        if _sess_stage_enr in ("S1", "S2", "S6"):
            _adv_erotic = _any_npc_exc_active
        elif _sess_stage_enr in ("S3", "S4", "S5"):
            _adv_erotic = not bool(_exc_st_enr.get("turn_off_terminated"))
        else:
            _adv_erotic = _adv_is_erotic(session) or _any_npc_exc_active
        if not in_combat and not _adv_erotic and session.get("id"):
            from mechanics.social.conversation import locales as _soc_locales
            from mechanics.social.conversation import pacing as _soc_pacing
            from mechanics.social.relationships import departure as _soc_dep
            _ui_lg = str(ui_lang or (user_settings or {}).get("ui_language") or session.get("language") or "en")
            _raw_dps = session.get("dialogue_partners")
            if isinstance(_raw_dps, list) and _raw_dps:
                _dp_names = [str(p).strip() for p in _raw_dps if str(p).strip() and str(p).strip().lower() != "none"]
            else:
                _single_dp = str(session.get("dialogue_partner") or "").strip()
                _dp_names = [_single_dp] if _single_dp and _single_dp.lower() != "none" else []
            if _dp_names:
                _dep_states = _soc_dep.get_npc_departure_states(session)
                _mood_by_low: dict[str, dict[str, Any]] = {}
                _social_by_low: dict[str, dict[str, Any]] = {}
                _social_list: list[dict[str, Any]] = []
                for _dp_nm in _dp_names:
                    _dep_key = re.sub(r"\s+", " ", _dp_nm.strip().lower())
                    _comp = _soc_pacing.sync_and_get_composure(
                        int(session["id"]),
                        _dp_nm,
                        current_day=day,
                        current_minute=minute,
                        scenario=str(session.get("scenario") or "fantasy"),
                        persist_db=(not read_only),
                    )
                    _cur_c_val = int(_comp.get("current_composure")) if _comp.get("current_composure") is not None else 100
                    _max_c_val = int(_comp.get("max_composure", 100) or 100)
                    _comp_state_val = str(_comp.get("composure_state") or "composed")
                    _vibe_score_val = int(_comp.get("vibe_score") or 0)
                    _clear_req_val = bool(int(_comp.get("clear_the_air_required") or 0) == 1)
                    _m_key, _ = _soc_pacing.derive_mood_and_dc_mod(
                        _cur_c_val,
                        _max_c_val,
                        _comp_state_val,
                        clear_the_air_required=_clear_req_val,
                    )
                    _m_obj = {
                        "npc_name": _dp_nm,
                        "mood_key": _m_key,
                        "mood_label": _soc_locales.get_mood_label(_m_key, lang=_ui_lg),
                    }
                    _mood_by_low[_dep_key] = _m_obj
                    if session["active_dialogue_mood"] is None:
                        session["active_dialogue_mood"] = _m_obj

                    _band_info = _soc_pacing.derive_energy_band_and_vibe(
                        _cur_c_val,
                        _max_c_val,
                        _vibe_score_val,
                        _comp_state_val,
                        clear_the_air_required=_clear_req_val,
                    )
                    _dep_st = _dep_states.get(_dep_key) or {}
                    _borrowed_turns: int | None = None
                    if (
                        str(_dep_st.get("stage") or "").strip().lower() == "extended_stay"
                        and _dep_st.get("turns_remaining") is not None
                    ):
                        _borrowed_turns = int(_dep_st["turns_remaining"])
                    _s_obj: dict[str, Any] = {
                        "npc_name": _dp_nm,
                        "energy_band": _band_info["energy_band"],
                        "energy_band_label": _soc_locales.get_energy_band_label(_band_info["energy_band"], lang=_ui_lg),
                        "energy_pct": int(_band_info["energy_pct"]),
                        "vibe_tier": _band_info["vibe_tier"],
                        "vibe_label": _soc_locales.get_vibe_label(_band_info["vibe_tier"], lang=_ui_lg),
                        "composure_state": _comp_state_val,
                        "borrowed_turns_remaining": _borrowed_turns,
                    }
                    _social_list.append(_s_obj)
                    _social_by_low[_dep_key] = _s_obj
                session["active_dialogue_social"] = _social_list
                for _list_k in ("current_npcs", "party_npcs"):
                    if isinstance(session.get(_list_k), list):
                        for _npc_item in session[_list_k]:
                            if isinstance(_npc_item, dict):
                                _nm_l = re.sub(r"\s+", " ", str(_npc_item.get("name") or "").strip().lower())
                                if _nm_l in _mood_by_low:
                                    _npc_item["dialogue_mood"] = _mood_by_low[_nm_l]
                                if _nm_l in _social_by_low:
                                    _npc_item["dialogue_social"] = _social_by_low[_nm_l]
                _sas_bf = session.get("scene_actor_state")
                if isinstance(_sas_bf, dict) and isinstance(_sas_bf.get("partners"), list):
                    for _sp_item in _sas_bf["partners"]:
                        if not isinstance(_sp_item, dict):
                            continue
                        _sp_l = re.sub(r"\s+", " ", str(_sp_item.get("name") or "").strip().lower())
                        _sp_mood = _mood_by_low.get(_sp_l)
                        if not isinstance(_sp_mood, dict):
                            continue
                        _m_lbl = str(_sp_mood.get("mood_label") or _sp_mood.get("mood_key") or "").strip()
                        if not _m_lbl:
                            continue
                        _sp_tags = _sp_item.setdefault("status_effects", [])
                        _sp_dets = _sp_item.setdefault("status_details", [])
                        if _m_lbl.lower() not in {str(x or "").strip().lower() for x in _sp_tags}:
                            _sp_tags.append(_m_lbl)
                            _sp_dets.append({
                                "name": _m_lbl,
                                "polarity": "mood",
                                "duration": None,
                                "duration_unit": "",
                                "stacks": 1,
                                "detail": "",
                            })
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception as _e_mood:
        logger.debug(f"Could not enrich active_dialogue_mood/social for session: {_e_mood}")

    if session.get("id"):
        try:
            from mechanics.world.events.engine import build_client_world_pulse_payload
            session["world_pulse"] = build_client_world_pulse_payload(int(session["id"]))
        except Exception as e_wp:
            logger.debug(f"Could not enrich world_pulse for session: {e_wp}")
        try:
            from mechanics.world.locations import is_anomalous_realty_scenario, build_realty_payload
            if is_anomalous_realty_scenario(str(session.get("scenario") or "")):
                session["realty"] = build_realty_payload(int(session["id"]), user_id, persist_db=False)
        except Exception as e_rl:
            logger.debug(f"Could not enrich realty for session: {e_rl}")

        # Epistemic Watch HUD disabled (replaced by lightweight eyewitness memories & gossip feed)
        session["epistemic_hud"] = None

        # Realm HUD (only surfaces badge when 2+ visible realms or player is outside primary realm)
        try:
            from mechanics.world.locations.realms import (
                build_session_realm_summary,
                check_realm_comms_available,
            )
            r_sum = build_session_realm_summary(int(session["id"]), session.get("current_node_id"))
            comms_snap = check_realm_comms_available(int(session["id"]), session.get("current_node_id"))
            curr_r = r_sum.get("current_realm")
            _curr_exit_mode = str((curr_r or {}).get("exit_mode") or "open")
            _curr_pacified = bool((curr_r or {}).get("pacified"))
            _lockdown_active = bool(_curr_exit_mode == "lockdown_until_cleared" and not _curr_pacified)
            session["lockdown_until_cleared"] = _lockdown_active
            _rh_isolated = bool(comms_snap.get("comms_isolated") or (curr_r or {}).get("comms_isolated"))
            _rh_spirit_relay = bool(
                comms_snap.get("supports_spirit_relay")
                or (curr_r or {}).get("supports_spirit_relay")
                or str((curr_r or {}).get("realm_id") or "") == "realm_veiled_spirit_world"
            )
            _rh_sig_state = (
                "spirit_relay"
                if (_rh_isolated and _rh_spirit_relay)
                else ("no_signal" if _rh_isolated else "connected")
            )
            session["realm_hud"] = {
                "show_realm_badge": bool(r_sum.get("show_realm_badge")),
                "visible_realm_count": int(r_sum.get("visible_realm_count") or 0),
                "realm_id": str((curr_r or {}).get("realm_id") or ""),
                "realm_name": str((curr_r or {}).get("name") or ""),
                "realm_kind": str((curr_r or {}).get("realm_kind") or "world"),
                "portal_icon": str((curr_r or {}).get("portal_icon") or ""),
                "comms_isolated": _rh_isolated,
                "supports_spirit_relay": _rh_spirit_relay,
                "signal_state": _rh_sig_state,
                "signal_source": str(comms_snap.get("signal_source") or "none"),
                "signal_reason": str(comms_snap.get("reason") or ""),
                "time_scale": float((curr_r or {}).get("time_scale", 1.0)),
                "is_mobile_vessel": bool((curr_r or {}).get("is_mobile_vessel")),
                "docked_realm_id": str((curr_r or {}).get("docked_realm_id") or ""),
                "docked_realm_name": str((curr_r or {}).get("docked_realm_name") or ""),
                "exit_mode": _curr_exit_mode,
                "pacified": _curr_pacified,
                "lockdown_until_cleared": _lockdown_active,
            }
        except Exception as e_rh:
            logger.debug(f"Could not enrich realm_hud for session: {e_rh}")

    # Calendar & Weather HUD (strictly read-only; skips contact/node reads in temporal stasis)
    try:
        from mechanics.system.calendar_context import (
            build_upcoming_7d_markers,
            resolve_session_festival_context,
            resolve_session_seasonal_mechanics_context,
        )
        from mechanics.system.time_engine import get_time_of_day_phase as _get_tod_phase
        from mechanics.world import resolve_today_and_tomorrow_operational_flags
        from mechanics.world.calendar import (
            build_calendar_hud_payload,
            build_weather_hud_payload,
            get_festival_discount_multiplier,
            get_festival_discounts_map,
            get_upcoming_festival_summary,
            is_scene_sheltered_or_indoor,
            normalize_season_length,
            resolve_calendar_date,
            resolve_current_weather,
            resolve_today_and_upcoming_7d_pins,
        )

        _rh_map = session.get("realm_hud") if isinstance(session.get("realm_hud"), dict) else {}
        _cal_realm_id = str(_rh_map.get("realm_id") or session.get("active_realm_id") or "").strip()
        _cal_realm_name = str(_rh_map.get("realm_name") or "").strip()
        _ts_raw = _rh_map.get("time_scale", 1.0)
        try:
            _cal_is_stasis = float(1.0 if _ts_raw is None else _ts_raw) <= 0.0
        except (TypeError, ValueError):
            _cal_is_stasis = False
        _cal_day = max(1, int(session.get("current_day", day) or 1))
        _raw_m_cal = session.get("current_minute")
        try:
            _cal_min = int(minute if _raw_m_cal is None else _raw_m_cal) % 1440
        except (TypeError, ValueError):
            _cal_min = minute % 1440
        _cal_slen = normalize_season_length(session.get("season_length"))
        _cal_state = (
            session.get("calendar_state")
            if isinstance(session.get("calendar_state"), dict)
            else session.get("calendar_state_json")
        )
        _cal_date = resolve_calendar_date(_cal_day, season_length=_cal_slen, calendar_state=_cal_state)
        _cal_indoor = is_scene_sheltered_or_indoor(
            session,
            current_node=(
                session.get("current_world_node")
                if isinstance(session.get("current_world_node"), dict)
                else None
            ),
            location=str(session.get("current_location") or ""),
            realm_id=_cal_realm_id,
        )
        _ui_lg_cal = str(ui_lang or (user_settings or {}).get("ui_language") or session.get("language") or "en")
        _cal_weather = resolve_current_weather(
            sid_int,
            _cal_day,
            _cal_min,
            season_length=_cal_slen,
            calendar_state=_cal_state,
            scenario_key=str(session.get("scenario") or "fantasy"),
            realm_id=_cal_realm_id,
            is_temporal_stasis=_cal_is_stasis,
            is_indoor=_cal_indoor,
            lang=_ui_lg_cal,
        )
        _cal_contacts = db.get_contacts(sid_int, ensure_scene=False) if (sid_int and not _cal_is_stasis) else []
        _cal_nodes = db.get_session_world_nodes(sid_int) if (sid_int and not _cal_is_stasis) else []
        _cal_scen = str(session.get("scenario") or "fantasy")
        _enr_chars = (db.get_session_characters(sid_int) or []) if sid_int else []
        _fest_ctx = resolve_session_festival_context(
            sid_int,
            session,
            current_day=_cal_day,
            lang=_ui_lg_cal,
            nodes=_cal_nodes,
            contacts=_cal_contacts,
            characters=_enr_chars,
            debug_reveal_all=bool(debug_reveal_all),
            include_player_birthdays=True,
            is_temporal_stasis=_cal_is_stasis,
            calendar_date=_cal_date,
            calendar_state=_cal_state,
        )
        _year_plans_cache = (
            {int(_cal_date["year"]): _fest_ctx["year_plan"]}
            if isinstance(_fest_ctx.get("year_plan"), dict)
            else {}
        )
        _upcoming = (
            get_upcoming_festival_summary(
                _cal_date,
                _cal_scen,
                is_adult_ahs=_fest_ctx["is_adult_ahs"],
                discovered_omens=_fest_ctx["discovered_omens"],
                discovered_villages=list(_fest_ctx["discovered_villages"]),
                spirit_realm_discovered=_fest_ctx["spirit_realm_discovered"],
                lang=_ui_lg_cal,
                debug_reveal_all=bool(debug_reveal_all),
                year_plan=_year_plans_cache.get(int(_cal_date["year"])),
            )
            if not _cal_is_stasis
            else {}
        )
        _markers_7d = build_upcoming_7d_markers(
            sid_int,
            _cal_date,
            _cal_slen,
            _fest_ctx["calendar_state"],
            _cal_scen,
            is_adult_ahs=_fest_ctx["is_adult_ahs"],
            discovered_omens=_fest_ctx["discovered_omens"],
            discovered_villages=_fest_ctx["discovered_villages"],
            spirit_realm_discovered=_fest_ctx["spirit_realm_discovered"],
            contacts=_cal_contacts,
            characters=_enr_chars,
            player_household_id=_fest_ctx["player_household_id"],
            lang=_ui_lg_cal,
            debug_reveal_all=bool(debug_reveal_all),
            is_temporal_stasis=_cal_is_stasis,
            year_plans=_year_plans_cache,
        )
        _raw_uid_cal = int(user_id or 0)
        _req_uid_cal = (
            int(db.resolve_canonical_user_id(_raw_uid_cal) or _raw_uid_cal)
            if (include_personal_calendar and _raw_uid_cal > 0)
            else 0
        )
        _today_pins_enr, _upcoming_pins_enr = resolve_today_and_upcoming_7d_pins(
            _fest_ctx["calendar_state"],
            _req_uid_cal,
            _cal_date,
            season_length=_cal_slen,
        )
        _pb_awarded_enr = (
            _fest_ctx["calendar_state"].get("player_birthday_awarded")
            if isinstance(_fest_ctx["calendar_state"].get("player_birthday_awarded"), dict)
            else {}
        )
        _pb_claimed_enr = bool(
            _req_uid_cal > 0
            and any(
                _pb_awarded_enr.get(f"{int(_cal_date['year'])}:{_req_uid_cal}:{ch}")
                for ch in ("dm", "treat", "gift")
            )
        )
        if _cal_is_stasis:
            _today_op_flags_enr: dict[str, Any] = {}
            _tomorrow_op_flags_enr: dict[str, Any] = {}
        else:
            _cal_node_nids = {str(n.get("node_id") or "").strip().lower() for n in (_cal_nodes or ()) if isinstance(n, dict)}
            _has_coastal_enr = bool(_cal_node_nids & {"loc_seaside_cafe", "loc_pool", "loc_sandy_beach", "loc_campsite", "loc_picnic_pavilions"}) if _cal_node_nids else None
            _w_act_enr = _cal_weather.get("active") if isinstance(_cal_weather.get("active"), dict) else {}
            _fc_list_enr = _cal_weather.get("forecast_7d") if isinstance(_cal_weather.get("forecast_7d"), list) else []
            _tmrw_weather_enr = _fc_list_enr[0] if (_fc_list_enr and isinstance(_fc_list_enr[0], dict)) else None
            _today_op_flags_enr, _tomorrow_op_flags_enr = resolve_today_and_tomorrow_operational_flags(
                curr_day=_cal_day,
                cal_date=_cal_date,
                season_length=_cal_slen,
                calendar_state=_fest_ctx["calendar_state"],
                scen_key=_cal_scen,
                fest_ctx=_fest_ctx,
                year_plans_cache=_year_plans_cache,
                weather_today_entry={
                    "archetype": _w_act_enr.get("archetype"),
                    "weather_front": _cal_weather.get("active_front"),
                },
                weather_tomorrow_entry=_tmrw_weather_enr,
                has_coastal_winter_venues=_has_coastal_enr,
                today_events_override=(_fest_ctx["festival_bundle"] or {}).get("all_events") or (),
                is_temporal_stasis=False,
                lang=_ui_lg_cal,
                debug_reveal_all=bool(debug_reveal_all),
            )

        session["calendar"] = build_calendar_hud_payload(
            _cal_date,
            is_temporal_stasis=_cal_is_stasis,
            realm_name=_cal_realm_name,
            arrival_toast=None,
            active_festivals=_fest_ctx["festival_bundle"],
            active_birthdays=_fest_ctx["active_birthdays"],
            active_player_birthdays=_fest_ctx.get("active_player_birthdays") or [],
            today_pins=_today_pins_enr,
            upcoming_7d_pins=_upcoming_pins_enr,
            today_operational_flags=_today_op_flags_enr,
            tomorrow_operational_flags=_tomorrow_op_flags_enr,
            player_birthday_claimed_this_year=_pb_claimed_enr,
            next_festival=_upcoming.get("next_festival"),
            upcoming_7d_markers=_markers_7d,
            has_occult_layer=bool((_fest_ctx["festival_bundle"] or {}).get("has_occult_layer")),
        )
        _disc_map_cal = get_festival_discounts_map()
        _cal_active_fests = session["calendar"].get("active_festivals")
        _active_disc_ids: list[str] = []
        if isinstance(_cal_active_fests, list):
            for _fev in _cal_active_fests:
                if not isinstance(_fev, dict) or _fev.get("is_masked_omen"):
                    continue
                _fid_c = str(_fev.get("id") or "").strip()
                if _fid_c:
                    _active_disc_ids.append(_fid_c)
                if _fid_c and _fid_c in _disc_map_cal and not _cal_is_stasis:
                    _fmult = _disc_map_cal[_fid_c]
                    _fev["festival_discount_multiplier"] = _fmult
                    _fev["discount_pct"] = int(round((1.0 - _fmult) * 100))
                    _fev["has_shop_discount"] = True
        session["festival_discount_multiplier"] = get_festival_discount_multiplier(
            _active_disc_ids,
            is_stasis=_cal_is_stasis,
        )
        session["weather"] = build_weather_hud_payload(_cal_weather, _cal_date)
        _eq_cal_enr = [
            it
            for it in (char_inv or ())
            if isinstance(it, dict) and (it.get("equipped") or it.get("is_equipped"))
        ]
        if session.get("seasonal_mechanics_intensity"):
            _sess_for_s3 = session
        else:
            _intens_hint = (
                (user_settings or {}).get("seasonal_mechanics_intensity")
                or "balanced"
            )
            _sess_for_s3 = {**session, "seasonal_mechanics_intensity": _intens_hint}
        _s3_ctx = resolve_session_seasonal_mechanics_context(
            sid_int,
            _sess_for_s3,
            user_id=uid,
            present_npcs=session.get("current_npcs") or [],
            is_indoor=_cal_indoor,
            in_combat=in_combat,
            lang=_ui_lg_cal,
            current_day=_cal_day,
            current_minute=_cal_min,
            equipped_items=_eq_cal_enr,
            inventory_items=char_inv,
            physical_state=phys_st if isinstance(phys_st, dict) else {},
            weather_payload=_cal_weather,
            festival_ctx=_fest_ctx,
            contacts=_cal_contacts,
            nodes=_cal_nodes,
            actor_char=char or {},
        )
        session["seasonal_mechanics_context"] = _s3_ctx
        session["active_conditions"] = _s3_ctx["active_conditions"]
        session["weather_comfort"] = {
            **_s3_ctx["player_comfort"],
            "intensity": _s3_ctx["intensity"],
            "duo_umbrella": _s3_ctx["duo_umbrella"],
        }
        session["seasonal_mechanics_intensity"] = _s3_ctx["intensity"]
        if uid and isinstance(session.get("choices"), list) and session["choices"]:
            session["choices"] = enrich_choices_with_odds(
                session["choices"],
                uid,
                session=session,
                char=char,
                user_settings=user_settings,
                inv=char_inv,
            )
        _cal_wday_name = str(_cal_date.get("weekday_name") or session.get("day_name") or "Monday")
        _cal_wday_idx = int(_cal_date.get("weekday_index") or 0)
        session["day_name"] = _cal_wday_name
        session["is_weekend"] = _cal_wday_idx in (5, 6)
        session["formatted_time"] = f"{_cal_wday_name} • {(_cal_min // 60) % 24:02d}:{_cal_min % 60:02d}"
        _s_phase_name, _, _ = _get_tod_phase(_cal_min, season=str(_cal_date.get("season") or "spring"))
        session["time_of_day"] = _s_phase_name
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception as e_cal:
        logger.debug(f"Could not enrich calendar/weather for session: {e_cal}")

    active_turn = _get_active_in_flight_turn(sid_int)
    if active_turn:
        session["in_flight_turn"] = {
            "turn_id": active_turn.get("turn_id"),
            "user_id": active_turn.get("user_id"),
            "status": active_turn.get("status", "resolving"),
            "action": active_turn.get("action"),
            "started_at": active_turn.get("started_at"),
        }
        session["last_turn_error"] = None
    else:
        session["in_flight_turn"] = None
        session["last_turn_error"] = _LAST_TURN_ERRORS.get(sid_int) if sid_int else None

    cs_raw = session.get("crowd_state")
    if isinstance(cs_raw, dict):
        session["crowd_state"] = {
            "density": str(cs_raw.get("density") or "empty"),
            "flavor": str(cs_raw.get("flavor") or ""),
            "overflow_count": int(cs_raw.get("overflow_count") or 0),
        }

    # Phase 1 Micro-Spatial HUD Payload (zero raw stat/cover integers)
    from mechanics.world.locations import humanize_focal_point
    _hud_scen = str(session.get("scenario") or "")
    curr_nid_hud = str(session.get("current_node_id") or "").strip()
    if not curr_nid_hud and sid_int and current_loc_check:
        try:
            curr_nid_hud = str(db.resolve_node_id_from_location(sid_int, current_loc_check) or "").strip()
        except Exception:
            curr_nid_hud = ""
    _hud_char_name = str(session.get("character_name") or "").strip()
    stage_st_raw = session.get("scene_stage_state") if isinstance(session.get("scene_stage_state"), dict) else {}
    raw_p_anchors = stage_st_raw.get("player_anchors") if isinstance(stage_st_raw.get("player_anchors"), dict) else {}
    clean_p_anchors: dict[str, dict[str, Any]] = {}
    for pk, pv in raw_p_anchors.items():
        if isinstance(pv, dict):
            raw_pv_fp = str(pv.get("focal_point") or "")
            pv_cname = str(pv.get("char_name") or (_hud_char_name if len(raw_p_anchors) <= 1 else "") or "").strip()
            _pv_entry: dict[str, Any] = {
                "focal_point": humanize_focal_point(
                    raw_pv_fp,
                    session_id=sid_int,
                    node_id=curr_nid_hud,
                    scenario_key=_hud_scen,
                    char_name=pv_cname,
                ),
                "anchor_prop_slug": str(pv.get("anchor_prop_slug") or ""),
                "cover_active": bool(pv.get("cover_active", False)),
            }
            if pv_cname:
                _pv_entry["char_name"] = pv_cname
            if pv.get("is_dialogue_focal"):
                _pv_entry["is_dialogue_focal"] = True
            clean_p_anchors[str(pk)] = _pv_entry
    raw_barrier = stage_st_raw.get("active_threshold_barrier")
    clean_barrier = None
    if isinstance(raw_barrier, dict) and (raw_barrier.get("barrier_node_id") or raw_barrier.get("label")):
        clean_barrier = {
            "barrier_node_id": str(raw_barrier.get("barrier_node_id") or ""),
            "label": str(raw_barrier.get("label") or ""),
            "reason_code": str(raw_barrier.get("reason_code") or ""),
            "node_name": str(raw_barrier.get("node_name") or ""),
        }
    raw_sess_fp = str(session.get("focal_point") or "")
    session["focal_point"] = humanize_focal_point(
        raw_sess_fp,
        session_id=sid_int,
        node_id=curr_nid_hud,
        scenario_key=_hud_scen,
        char_name=_hud_char_name,
    )
    session["player_anchors"] = clean_p_anchors
    session["active_threshold_barrier"] = clean_barrier

    anchored_by_slug: dict[str, list[str]] = {}
    for npc_hud in (session.get("current_npcs") or []):
        if not isinstance(npc_hud, dict):
            continue
        npc_nm_hud = str(npc_hud.get("name") or "").strip()
        if not npc_nm_hud:
            continue
        mb_hud = npc_hud.get("micro_blocking")
        if not isinstance(mb_hud, dict) and isinstance(stage_st_raw.get(npc_nm_hud.lower()), dict):
            mb_hud = stage_st_raw[npc_nm_hud.lower()].get("micro_blocking")
        if isinstance(mb_hud, dict) and mb_hud.get("anchor_prop_slug"):
            anchored_by_slug.setdefault(str(mb_hud["anchor_prop_slug"]).strip(), []).append(npc_nm_hud)

    room_props_hud: list[dict[str, Any]] = []
    if curr_nid_hud or current_loc_check:
        try:
            from mechanics.world.locations.seeds import (
                classify_node_prop as _cnp_hud,
                cover_tier_from_bonus as _ctb_hud,
                get_detailed_node_props as _gdnp_hud,
                get_room_contextual_props as _grcp_hud,
                slugify_location as _slug_hud,
            )
            cur_day_hud = int(session.get("current_day") or 1)
            raw_det_hud = (
                _gdnp_hud(
                    sid_int,
                    curr_nid_hud,
                    scenario_key=scen_key_check,
                    char_name=str((char or {}).get("name") or ""),
                    current_day=cur_day_hud,
                )
                if curr_nid_hud
                else [
                    {**_cnp_hud(p_lbl), "slug": _slug_hud(p_lbl), "is_searched": False, "is_looted": False, "cover_active": False, "disturbed": False}
                    for p_lbl in _grcp_hud(current_loc_check)
                ]
            )
            for rp in raw_det_hud:
                if not isinstance(rp, dict) or not rp.get("name"):
                    continue
                rp_slug = str(rp.get("slug") or _slug_hud(rp["name"])).strip()
                room_props_hud.append({
                    "slug": rp_slug,
                    "name": str(rp["name"]),
                    "archetype": str(rp.get("archetype") or "interactive"),
                    "is_hiding_spot": bool(rp.get("is_hiding_spot")),
                    "cover_tier": str(rp.get("cover_tier") or _ctb_hud(int(rp.get("cover_bonus") or 0))),
                    "is_searched": bool(rp.get("is_searched")),
                    "is_looted": bool(rp.get("is_looted")),
                    "cover_active": bool(rp.get("cover_active")),
                    "disturbed": bool(rp.get("disturbed")),
                    "anchored_npcs": list(anchored_by_slug.get(rp_slug, [])),
                })
        except Exception as e_rp:
            logger.debug(f"Could not enrich room_props for session: {e_rp}")
    session["room_props"] = room_props_hud
    from mechanics.combat.simulation_room import is_session_in_combat_sim
    from mechanics.intimacy.desire_room import (
        build_partner_tune_snapshot,
        get_desire_room_state,
        is_session_in_desire_room,
    )
    session["in_combat_sim"] = bool(is_session_in_combat_sim(session))
    _in_des_enrich = bool(is_session_in_desire_room(session))
    session["in_desire_room"] = _in_des_enrich
    _d_st_enrich = (
        get_desire_room_state(int(session.get("id") or 0), session=session)
        if _in_des_enrich
        else None
    )
    session["desire_room_state"] = _d_st_enrich
    if _in_des_enrich and isinstance(_d_st_enrich, dict) and _d_st_enrich.get("phase") == "active":
        _phys_en = session.get("physical_state") if isinstance(session.get("physical_state"), dict) else {}
        _flow_en = _phys_en.get("intimacy_flow") if isinstance(_phys_en.get("intimacy_flow"), dict) else {}
        session["desire_room_stage"] = str(_flow_en.get("stage") or "S1").strip().upper()
        session["desire_tune"] = build_partner_tune_snapshot(
            int(session.get("id") or 0),
            list(_d_st_enrich.get("partner_npc_ids") or []),
            current_npcs=session.get("current_npcs"),
        )
    else:
        session["desire_room_stage"] = None
        session["desire_tune"] = {} if _in_des_enrich else None
    session["is_non_combat"] = bool(scenario_data.is_non_combat_scenario(session.get("scenario")))

    from mechanics.academics import build_academics_hud, build_school_class_prompt
    _raw_acad_min = session.get("current_minute")
    try:
        _acad_min = int(minute if _raw_acad_min is None else _raw_acad_min) % 1440
    except (TypeError, ValueError):
        _acad_min = int(minute) % 1440
    try:
        session["academics_hud"] = build_academics_hud(session, uid) if uid else None
        session["school_class_prompt"] = (
            build_school_class_prompt(session, uid, _acad_min, in_combat)
            if uid
            else None
        )
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception as e_acad:
        logger.debug(f"Could not enrich academics state for session: {e_acad}")
        session["academics_hud"] = None
        session["school_class_prompt"] = None

    # Read-only combat report, modifier chips, and live initiative preview
    latest_report = session.get("latest_combat_report")
    if not isinstance(latest_report, dict):
        extra_map = session.get("extra")
        if isinstance(extra_map, dict) and isinstance(extra_map.get("latest_combat_report"), dict):
            latest_report = extra_map["latest_combat_report"]
        elif isinstance(session.get("extra_json"), str) and "latest_combat_report" in session["extra_json"]:
            try:
                parsed_ex = json.loads(session["extra_json"])
                if isinstance(parsed_ex, dict) and isinstance(parsed_ex.get("latest_combat_report"), dict):
                    latest_report = parsed_ex["latest_combat_report"]
            except (json.JSONDecodeError, TypeError, ValueError):
                latest_report = None
    if not session["in_combat_sim"] and isinstance(latest_report, dict) and latest_report.get("is_combat_sim"):
        latest_report = None
    session["latest_combat_report"] = latest_report if isinstance(latest_report, dict) else None

    if in_combat:
        from mechanics.combat.bridge import gather_combat_context
        from mechanics.combat.initiative import predict_initiative_order

        living_enemies_en = [
            dict(e)
            for e in (session.get("nearby_enemies") or ())
            if isinstance(e, dict) and int(e.get("hp", 1) or 0) > 0
        ]
        party_combatants_en: list[dict[str, Any]] = []
        if isinstance(char, dict):
            c_view = dict(char)
            c_view.setdefault("side", "player")
            party_combatants_en.append(c_view)
        for p_npc_en in (session.get("party_npcs") or ()):
            if isinstance(p_npc_en, dict) and int(p_npc_en.get("hp", 1) or 0) > 0:
                npc_view = dict(p_npc_en)
                npc_view.setdefault("side", "ally")
                party_combatants_en.append(npc_view)

        try:
            c_ctx_en = gather_combat_context(
                session,
                party_combatants_en,
                living_enemies_en,
                scenario_key=scen_key_check,
            )
            _ti_en = dict(c_ctx_en.target_intel)
            if _ti_en:
                for _se_en in (session.get("nearby_enemies") or ()):
                    if not isinstance(_se_en, dict):
                        continue
                    _en_nm = str(_se_en.get("name") or "").strip()
                    _ti_row = _ti_en.get(_en_nm)
                    if not isinstance(_ti_row, dict) or not _ti_row.get("matched"):
                        continue
                    _orig_t = _orig_enemy_weak_map.get(_en_nm) or {}
                    _full_w = list(dict.fromkeys([
                        str(w) for w in (list(_orig_t.get("weaknesses") or ()) + list(_ti_row.get("weaknesses") or ()))
                        if w and str(w) != "?"
                    ]))
                    _full_r = list(dict.fromkeys([
                        str(r) for r in (list(_orig_t.get("resistances") or ()) + list(_ti_row.get("resistances") or ()))
                        if r and str(r) != "?"
                    ]))
                    _full_i = list(dict.fromkeys([
                        str(i) for i in (list(_orig_t.get("immunities") or ()) + list(_ti_row.get("immunities") or ()))
                        if i and str(i) != "?"
                    ]))
                    if _full_w:
                        _se_en["revealed_weaknesses"] = _full_w
                        _se_en["discovered_weaknesses"] = _full_w
                        _se_en["display_weaknesses"] = _full_w
                        _se_en["weaknesses"] = _full_w
                        if _se_en.get("hidden_weakness"):
                            _se_en["hidden_weakness_revealed"] = True
                    if _full_r:
                        _se_en["revealed_resistances"] = _full_r
                        _se_en["discovered_resistances"] = _full_r
                        _se_en["display_resistances"] = _full_r
                    if _full_i:
                        _se_en["revealed_immunities"] = _full_i
                        _se_en["discovered_immunities"] = _full_i
                        _se_en["display_immunities"] = _full_i
                    _se_en["tactical_intel_active"] = True
                    _ti_row["weaknesses"] = _full_w
                    _ti_row["resistances"] = _full_r
                    _ti_row["immunities"] = _full_i
            session["combat_context"] = {
                "modifier_chips": c_ctx_en.serialized_modifier_chips(),
                "target_intel": _ti_en,
                "cover_by_actor": dict(c_ctx_en.cover_by_actor),
            }
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception as e_cctx:
            logger.debug(f"Could not enrich combat_context for session: {e_cctx}")
            session["combat_context"] = {"modifier_chips": [], "target_intel": {}, "cover_by_actor": {}}

        init_pool: list[dict[str, Any]] = list(party_combatants_en)
        for en_item in living_enemies_en:
            e_init = dict(en_item)
            e_init.setdefault("side", "enemy")
            init_pool.append(e_init)
        session["predicted_initiative"] = predict_initiative_order(init_pool)
    else:
        session["combat_context"] = None
        session["predicted_initiative"] = []

    _bridge_lang = resolve_session_ui_language(session, user_settings=user_settings, ui_lang=ui_lang)
    _bridge_fields = project_campaign_bridge_fields(
        session,
        scen_key=scen_key_check,
        lang=_bridge_lang,
    )
    session.update(_bridge_fields)
    from mechanics.world.locations import get_notice_board_label, location_has_bounty_board
    _nb_label, _nb_emoji = get_notice_board_label(scen_key_check)
    _is_student_enr = bool((session.get("player_profile") or {}).get("is_student"))
    if not _is_student_enr and any(tok in str(_nb_label or "").lower() for tok in ("campus", "school")):
        _nb_label = "Field Contract Board"
    session["has_bounty_board"] = bool(
        location_has_bounty_board(
            current_loc_check,
            scen_key=scen_key_check,
            session_id=sid_int,
            node_id=str(session.get("current_node_id") or "").strip(),
        )
    )
    session["notice_board_label"] = _nb_label
    session["notice_board_emoji"] = _nb_emoji
    if _bridge_fields["campaign_end_goals_veiled"]:
        session["campaign_end_goals"] = []
        if "campaign_end_goals_json" in session:
            session["campaign_end_goals_json"] = "[]"
    elif "campaign_end_goals" not in session and sid_int > 0:
        session["campaign_end_goals"] = list(db.get_session_campaign_goals(sid_int) or [])
    if isinstance(session.get("active_story_quest"), dict):
        _enr_asq = dict(session["active_story_quest"])
        _enr_asq["is_prologue"] = bool(game_engine.is_prologue_quest(_enr_asq))
        session["active_story_quest"] = _enr_asq

    return session


async def _trigger_scene_image_broadcast(
    session_id: int,
    scene_title: str = "",
    narrative: str = "",
    location: str = "",
    scenario: str = "",
    image_prompt: str | None = None,
    outcome: dict | None = None,
    action: dict | None = None,
    force: bool = False,
) -> str | None:
    """Generates a scene illustration in the background and broadcasts SCENE_IMAGE via WebSocket."""
    try:
        from media import image_client
        from media.image_prompt_composer import compose_turn_image_prompt

        sess = await adb(db.get_session, session_id)
        if not sess:
            return None

        # Check generation mode: auto (1, "auto", "1", True) vs on_demand (2, "on_demand", "2") vs disabled (0)
        img_mode = sess.get("image_gen_enabled")
        if not force and str(img_mode).lower() not in ("1", "auto", "true"):
            return None
        from mechanics.combat.simulation_room import is_session_in_combat_sim
        if not force and is_session_in_combat_sim(sess):
            return None

        # Fetch user settings before composing so SDXL intimate explicitness/framing preferences apply
        user_settings: dict[str, Any] = {}
        model_override = None
        if sess.get("host_user_id"):
            fetched_settings = await adb(db.get_settings, sess["host_user_id"])
            if isinstance(fetched_settings, dict):
                user_settings = fetched_settings
            model_override = user_settings.get("image_model") or None

        # Deterministically compose Danbooru / SDXL / Illustrious prompt and target aspect ratio
        composed = compose_turn_image_prompt(
            sess,
            outcome=outcome,
            action=action,
            user_settings=user_settings,
        )
        prompt = (image_prompt.strip() if image_prompt and "masterpiece" in image_prompt else composed.prompt)
        if image_prompt and "masterpiece" in image_prompt:
            from media.image_prompt_composer import _CHILD_NEGATIVE_EXTRA, _strip_child_nsfw_tags

            if _CHILD_NEGATIVE_EXTRA in (composed.negative_prompt or ""):
                prompt = _strip_child_nsfw_tags(prompt)
        target_size = composed.size
        negative_prompt = composed.negative_prompt

        image_url = await image_client.generate_scene_image(
            prompt,
            model=model_override,
            session_id=session_id,
            size=target_size,
            negative_prompt=negative_prompt,
        )
        if image_url:
            local_web_url = getattr(image_url, "local_url", str(image_url))
            await adb(db.update_session, session_id, scene_image_url=local_web_url)
            fresh_s = await adb(db.get_session, session_id)
            if fresh_s:
                raw_hist = list(fresh_s.get("history") or [])
                if raw_hist and isinstance(raw_hist[-1], dict):
                    raw_hist[-1]["scene_image_url"] = local_web_url
                    raw_hist[-1]["scene_image_orientation"] = composed.orientation
                    await adb(db.update_session, session_id, history_json=json.dumps(raw_hist, default=str))

            await manager.broadcast(session_id, {
                "type": "SCENE_IMAGE",
                "session_id": session_id,
                "image_url": local_web_url,
                "orientation": composed.orientation,
            })
            return local_web_url
    except Exception as e:
        logger.warning(f"Scene image generation failed for session {session_id}: {e}")
        return None
