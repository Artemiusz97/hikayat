from __future__ import annotations

import asyncio
import json
from content import character_data as cd
import db
from db import adb
import game_engine
from content import scenario_data
from mechanics.economy.merchant import apply_merchant_encounter_result
from mechanics.system.text_bounds import MAX_ACTIVE_SESSION_SLOTS
from typing import Any, Callable, Dict, List, Optional
from .models import _get_turn_service, active_turn_timer, log, logger

async def start_adventure(
    user_id: int,
    *,
    character_id: Optional[int] = None,
    scenario: Optional[str] = None,
    tags: Optional[Any] = None,
    mode: str = "solo",
    capacity: Optional[int] = None,
    slot: Optional[int] = 1,
    char_class: Optional[str] = None,
    class_description: Optional[str] = None,
    weapon_name: Optional[str] = None,
    weapon_description: Optional[str] = None,
    weapon_archetype_override: Optional[str] = None,
    starting_hook_id: Optional[str] = None,
    starter_loadout: Optional[Dict[str, Any]] = None,
    starter_loadout_builder: Optional[Callable[..., Any]] = None,
    starting_faction: Optional[str] = None,
    origin_mode: Optional[str] = None,
    student_grade: Optional[str] = None,
    attribute: Optional[str] = None,
    combat_archetype: Optional[str] = None,
    ability_medium: Optional[str] = None,
    stats_override: Optional[Dict[str, Optional[int]]] = None,
    appearance: Optional[Dict[str, Any]] = None,
    stature: Optional[str] = None,
    physique: Optional[str] = None,
    breast_size: Optional[str] = None,
    penis_size: Optional[str] = None,
    asset_texture: Optional[str] = None,
    rear_size: Optional[str] = None,
    rear_texture: Optional[str] = None,
    birthday_season: Optional[str] = None,
    birthday_day: Optional[int] = None,
    birthday_origin_season_length: Optional[int] = None,
    schedule_chapter_plan: bool = True,
    is_public: bool = False,
    skip_prologue: bool = False,
) -> Dict[str, Any]:
    """Shared headless new-adventure embarkation pipeline used by HTTP API and playthrough sweeps."""
    canonical_id = await adb(db.resolve_canonical_user_id, user_id)
    char = None
    if character_id is not None:
        char = await adb(db.get_character_by_id, int(character_id))
        if not char:
            raise LookupError("Character not found. Create a character first!")
        if int(char.get("user_id") or 0) != int(canonical_id):
            raise PermissionError("Forbidden: character belongs to another user.")
        if not char.get("is_active"):
            switched = await adb(db.switch_character, canonical_id, int(char["id"]))
            if switched:
                char = switched
    if not char:
        char = await adb(db.get_character, canonical_id)
    if not char:
        raise LookupError("Character not found. Create a character first!")

    pre_embark_snap = await adb(db.snapshot_embark_rollback_state, char["id"])
    prev_active_sid = char.get("active_session_id")
    if slot is None:
        target_slot = 1
    else:
        if isinstance(slot, bool):
            raise ValueError(f"Invalid campaign slot (must be 1–{MAX_ACTIVE_SESSION_SLOTS}).")
        try:
            target_slot = int(slot)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Invalid campaign slot (must be 1–{MAX_ACTIVE_SESSION_SLOTS}).") from exc
        if not (1 <= target_slot <= MAX_ACTIVE_SESSION_SLOTS):
            raise ValueError(f"Invalid campaign slot (must be 1–{MAX_ACTIVE_SESSION_SLOTS}).")
    existing_in_slot = await adb(db.get_character_session_in_slot, char["id"], target_slot)

    eff_mode = (mode or "solo").lower()
    if eff_mode == "multi":
        eff_mode = "turn"
    if eff_mode not in ["solo", "turn", "sync"]:
        eff_mode = "solo"

    from game_engine.prompts.narration_contract import resolve_style_and_pacing

    user_settings = await adb(db.get_user_settings, canonical_id)
    verbosity, narrative_pacing, dialogue_mode = resolve_style_and_pacing(
        user_settings,
        verbosity=user_settings.get("verbosity", "normal"),
        narrative_pacing=user_settings.get("narrative_pacing", "adaptive"),
        dialogue_mode=user_settings.get("dialogue_mode", "natural"),
    )
    image_gen_enabled = user_settings.get("image_gen_enabled", 0)
    show_percentages = user_settings.get("show_percentages", 1)
    language = user_settings.get("narration_language") or user_settings.get("language", "en")
    narration_language = language
    from mechanics.world.calendar import normalize_season_length
    season_length = normalize_season_length(user_settings.get("season_length"))

    raw_scen = scenario or (char.get("scenario") if isinstance(char, dict) else None)
    scenario_key = scenario_data.resolve_scenario_key(raw_scen)
    if tags:
        from content.scenario_data import resolve_scenario_or_custom_key
        scenario_key = resolve_scenario_or_custom_key(tags)

    session_id: Optional[int] = None
    try:
        await adb(db.reset_character_for_new_adventure, canonical_id, scenario_key, False)

        is_anomalous_scen = scenario_data.is_anomalous_incursions_scenario(scenario_key)
        is_anom_hs = scenario_data.is_anomalous_high_school_scenario(scenario_key)
        char_app = char.get("appearance") or {}
        if isinstance(char_app, str):
            try:
                char_app = json.loads(char_app)
            except Exception:
                char_app = {}
        eff_origin = (origin_mode or char_app.get("origin_mode") or "").lower()
        eff_student_grade = student_grade or char_app.get("student_grade") or "Sophomore"
        if is_anom_hs and (eff_origin == "student" or (starting_faction or "").strip() in ("student_freelancer", "student")):
            chosen_starting_faction = "student_freelancer"
        else:
            chosen_starting_faction = (starting_faction or "public_agency").strip() if is_anomalous_scen else ""

        if is_anomalous_scen:
            scen_templates = await adb(cd.get_class_templates, scenario_key, chosen_starting_faction) or {}
        else:
            scen_templates = await adb(cd.get_class_templates, scenario_key) or {}
        safe_default_class = (
            (next(iter(scen_templates.keys())) if scen_templates else "Public Safety Field Hunter")
            if is_anomalous_scen
            else (
                "Student"
                if scenario_data.is_school_scenario(scenario_key)
                else (next(iter(scen_templates.keys())) if scen_templates else "Adventurer")
            )
        )
        existing_char_class = char.get("char_class")
        if char_class:
            eff_char_class = char_class
        elif not class_description and (not existing_char_class or existing_char_class not in scen_templates):
            eff_char_class = safe_default_class
        else:
            eff_char_class = existing_char_class or safe_default_class

        from mechanics.characters.rosters.origin_mode import is_child_player_profile
        from mechanics.characters.rosters.roster_tags import (
            AGE_GROUP_YOUNG_ADULT,
            PLAYER_ADULT_AGE_GROUPS,
            normalize_age_group,
        )
        from mechanics.items.equipment.slots import is_undergarment_slots_enabled

        merged_app_for_age = {**char_app, **(dict(appearance) if isinstance(appearance, dict) else {})}
        coerce_adult_agent_age = bool(
            is_anom_hs
            and eff_origin == "adult"
            and normalize_age_group(merged_app_for_age.get("age_group") or char.get("age_group"))
            not in PLAYER_ADULT_AGE_GROUPS
        )
        if coerce_adult_agent_age:
            merged_app_for_age["age_group"] = AGE_GROUP_YOUNG_ADULT
        char_for_age = {**dict(char), "appearance": merged_app_for_age}
        session_stub = {
            "scenario": scenario_key,
            "origin_mode": eff_origin,
            "player_age_group": (
                AGE_GROUP_YOUNG_ADULT
                if coerce_adult_agent_age
                else (user_settings.get("player_age_group") or merged_app_for_age.get("age_group"))
            ),
        }
        is_child_embark = is_child_player_profile(session_stub, char_for_age)
        is_nsfw_embark = is_undergarment_slots_enabled(scenario_key, is_child=is_child_embark)

        if eff_char_class:
            clean_w_name = str(weapon_name or "").strip()
            clean_w_desc = str(weapon_description or "").strip()
            clean_w_arch = str(weapon_archetype_override or "").strip()
            clean_c_desc = str(class_description or "").strip()
            is_custom_weapon_build = bool(clean_w_name or clean_w_desc or clean_w_arch)
            if isinstance(starter_loadout, dict) and len(starter_loadout) > 0 and callable(starter_loadout_builder):
                loadout_input = dict(starter_loadout)
                if clean_w_name and not scenario_data.is_non_combat_scenario(scenario_key):
                    existing_w = loadout_input.get("Main Weapon") or loadout_input.get("Weapon")
                    existing_w_name = (
                        str(existing_w.get("name") or "").strip()
                        if isinstance(existing_w, dict)
                        else str(existing_w or "").strip()
                    )
                    if existing_w_name != clean_w_name or clean_w_desc or clean_w_arch:
                        loadout_input["Main Weapon"] = {
                            **(dict(existing_w) if isinstance(existing_w, dict) else {}),
                            "name": clean_w_name,
                            **({"description": clean_w_desc} if clean_w_desc else {}),
                        }
                        loadout_input.pop("Weapon", None)
                eff_loadout = await adb(
                    db.call_with_supported_kwargs,
                    starter_loadout_builder,
                    loadout_input,
                    scenario_key,
                    eff_char_class,
                    char.get("gender", "Male"),
                    char.get("race", "Human"),
                    chosen_starting_faction,
                    class_description=clean_c_desc,
                    weapon_description=clean_w_desc,
                    weapon_archetype_override=clean_w_arch,
                    is_custom_weapon=is_custom_weapon_build,
                    is_child=is_child_embark,
                )
            else:
                eff_loadout = None
            if not eff_loadout:
                eff_loadout = await adb(
                    db.call_with_supported_kwargs,
                    cd.generate_starter_equipment_loadout,
                    scenario_key,
                    eff_char_class,
                    char.get("gender", "Male"),
                    char.get("race", "Human"),
                    clean_w_name,
                    3,
                    chosen_starting_faction,
                    class_description=clean_c_desc,
                    weapon_description=clean_w_desc,
                    weapon_archetype_override=clean_w_arch,
                    is_nsfw=is_nsfw_embark,
                    is_child=is_child_embark,
                )
            eff_starting_items = await adb(
                cd.get_starting_items,
                scenario_key,
                eff_char_class,
                chosen_starting_faction,
            )
            await adb(
                db.call_with_supported_kwargs,
                db.apply_adventure_loadout,
                canonical_id,
                scenario_key,
                eff_char_class,
                class_description or "",
                clean_w_name,
                clean_w_desc,
                eff_loadout,
                eff_starting_items,
                attribute,
                combat_archetype,
                ability_medium,
                weapon_archetype_override=clean_w_arch or None,
                is_child=is_child_embark,
            )

        if (
            stats_override
            and any(v is not None for v in stats_override.values())
            and str(user_settings.get("debug_stat_mode") or "off").lower() == "off"
        ):
            raw_stats_row = await adb(db.get_raw_character_stats, char["id"])
            raw_defaults = {
                "str": int(raw_stats_row.get("str_") or cd.BASE_STAT_VALUE),
                "per": int(raw_stats_row.get("per_") or cd.BASE_STAT_VALUE),
                "end": int(raw_stats_row.get("end_") or cd.BASE_STAT_VALUE),
                "cha": int(raw_stats_row.get("cha") or cd.BASE_STAT_VALUE),
                "int": int(raw_stats_row.get("int_") or cd.BASE_STAT_VALUE),
                "agi": int(raw_stats_row.get("agi") or cd.BASE_STAT_VALUE),
                "luk": int(raw_stats_row.get("luk") or cd.BASE_STAT_VALUE),
            }
            stats = {
                k: int(stats_override[k]) if stats_override.get(k) is not None else raw_defaults[k]
                for k in ("str", "per", "end", "cha", "int", "agi", "luk")
            }
            for sv in stats.values():
                if sv < cd.BASE_STAT_VALUE or sv > cd.MAX_STAT_VALUE:
                    raise ValueError(
                        f"Each stat must be between {cd.BASE_STAT_VALUE} and {cd.MAX_STAT_VALUE}."
                    )
            base_budget = len(cd.STATS) * cd.BASE_STAT_VALUE + cd.POINT_BUY_POOL
            allowed_budget = max(base_budget, sum(raw_defaults.values()))
            if sum(stats.values()) > allowed_budget:
                raise ValueError("Stat allocation exceeds maximum allowed points!")
            if hasattr(db, "update_character_stats"):
                await adb(db.update_character_stats, canonical_id, stats)

        app_update = dict(appearance or {})
        if (
            is_anom_hs
            and eff_origin == "adult"
            and normalize_age_group(
                app_update.get("age_group") or char_app.get("age_group") or char.get("age_group")
            )
            not in PLAYER_ADULT_AGE_GROUPS
        ):
            app_update["age_group"] = AGE_GROUP_YOUNG_ADULT
        if stature is not None and str(stature).strip().lower() not in ("auto", "__auto__"):
            app_update["stature"] = str(stature).strip()
        if physique is not None and str(physique).strip().lower() not in ("auto", "__auto__"):
            app_update["physique"] = str(physique).strip()
        if scenario_data.is_nsfw_scenario(scenario_key):
            if breast_size is not None:
                app_update["breast_size"] = breast_size
            if penis_size is not None:
                app_update["penis_size"] = penis_size
            if asset_texture is not None:
                app_update["asset_texture"] = asset_texture
            if rear_size is not None:
                app_update["rear_size"] = rear_size
            if rear_texture is not None:
                app_update["rear_texture"] = rear_texture
        else:
            for anatomy_key in ("breast_size", "penis_size", "asset_texture", "rear_size", "rear_texture"):
                app_update.pop(anatomy_key, None)
        if birthday_season is not None or birthday_day is not None or birthday_origin_season_length is not None:
            from mechanics.world.calendar import DEFAULT_SEASON_LENGTH, sanitize_player_birthday

            eff_b_slen = (
                birthday_origin_season_length
                if birthday_origin_season_length is not None
                else int(user_settings.get("season_length") or DEFAULT_SEASON_LENGTH)
            )
            bday_clean = sanitize_player_birthday(
                birthday_season,
                birthday_day,
                eff_b_slen,
                strict=True,
            )
            if bday_clean:
                app_update.update(bday_clean)
        if app_update:
            await adb(db.update_character_appearance, char["id"], app_update)

        eff_academic_origin = eff_origin or (chosen_starting_faction if is_anom_hs else "")
        cal_anchor = (
            {"anchor_day": 1, "year": 1, "season_index": 2, "day_of_season": 1}
            if scenario_data.is_student_academic_session(scenario_key, origin_mode=eff_academic_origin)
            else None
        )

        default_cap = 1 if eff_mode == "solo" else max(2, capacity or 4)
        session_id = await adb(
            db.create_session,
            mode=eff_mode,
            capacity=default_cap if eff_mode != "solo" else (capacity or 1),
            host_user_id=canonical_id,
            scenario=scenario_key,
            verbosity=verbosity,
            dialogue_mode=dialogue_mode,
            image_gen_enabled=image_gen_enabled,
            show_percentages=show_percentages,
            language=language,
            narration_language=narration_language,
            character_id=char["id"],
            slot=target_slot,
            narrative_pacing=narrative_pacing,
            show_enemy_hp=int(user_settings.get("show_enemy_hp", 1)),
            show_enemy_intent=int(user_settings.get("show_enemy_intent", 1)),
            is_public=1 if (is_public and eff_mode != "solo") else 0,
            season_length=season_length,
            seasonal_mechanics_intensity=user_settings.get("seasonal_mechanics_intensity", "balanced"),
            calendar_anchor=cal_anchor,
        )

        await adb(db.add_session_member, session_id, canonical_id)
        await adb(db.set_session_active, session_id, [canonical_id])

        clean_hook_id = str(starting_hook_id or "").strip()[:80]
        clean_hook_low = clean_hook_id.lower()
        is_random_archetype_req = clean_hook_low.startswith("random:")
        is_explicit_hook_req = bool(clean_hook_id and clean_hook_low != "random" and not is_random_archetype_req)
        if is_explicit_hook_req:
            await adb(db.update_session, session_id, extra={"selected_starting_hook_id": clean_hook_id})
        elif is_random_archetype_req:
            await adb(db.update_session, session_id, extra={"selected_starting_hook_id": clean_hook_low})

        session_row = await adb(db.get_session, session_id)
        session = dict(session_row)
        if eff_origin and not session.get("origin_mode"):
            session["origin_mode"] = eff_origin

        # Step 3: Seed factions and spatial graph before resolving the hook.
        from mechanics.social.factions.factions_engine import (
            bind_starter_faction_officers_to_world_roster,
            ensure_session_factions_seeded,
        )
        from mechanics.world.locations.graph_seeder import ensure_session_spatial_graph_seeded
        await adb(ensure_session_factions_seeded, session_id, scenario_key)
        await adb(ensure_session_spatial_graph_seeded, session_id, scenario_key, char_name=char.get("name", ""))
        await adb(bind_starter_faction_officers_to_world_roster, session_id, scenario_key)

        # Step 4: Resolve and lock opening hook ONCE.
        from mechanics.narrative.hooks import hydrate_opening_hook, resolve_and_lock_opening_hook
        hook_ctx = await adb(
            resolve_and_lock_opening_hook,
            session,
            scenario_key=scenario_key,
            char_name=char.get("name", ""),
            faction_key=chosen_starting_faction or None,
            hook_id=clean_hook_id if is_explicit_hook_req else (clean_hook_low if is_random_archetype_req else None),
            is_child=is_child_embark,
            persist_db=True,
        )

        # Step 4b: Lock campaign_phase BEFORE Anomalous bootstrap so Day-1 MAND-/Watch SMS defer cleanly during Prologue.
        eff_skip_prologue = bool(skip_prologue)
        if not eff_skip_prologue:
            pro_extra = {
                "campaign_phase": "prologue",
                "chapter_bridge": None,
                "campaign_end_goals_veiled": True,
            }
            await adb(db.update_session, session_id, extra=pro_extra)
            session.update(pro_extra)
            if not isinstance(session.get("extra"), dict):
                session["extra"] = {}
            session["extra"].update(pro_extra)
        else:
            skip_extra = {
                "campaign_phase": "chapter_active",
                "chapter_bridge": None,
                "campaign_end_goals_veiled": False,
                "pending_ch1_threat_clock_delta": None,
            }
            await adb(db.update_session, session_id, extra=skip_extra)
            session.update(skip_extra)
            if isinstance(session.get("extra"), dict):
                session["extra"].update(skip_extra)

        # Step 5: Anomalous bootstrap reuses the locked hook_ctx (no double-roll).
        if is_anomalous_scen:
            from mechanics.world.events.anomalous import bootstrap_anomalous_session
            await adb(
                db.call_with_supported_kwargs,
                bootstrap_anomalous_session,
                session_id,
                scenario_key,
                canonical_id,
                chosen_starting_faction,
                char.get("name", ""),
                eff_origin,
                eff_student_grade,
                starting_hook_id=hook_ctx.get("hook_id") or hook_ctx.get("id") or (clean_hook_id if is_explicit_hook_req else None),
                hook_ctx=hook_ctx,
            )
            await adb(bind_starter_faction_officers_to_world_roster, session_id, scenario_key)

        char_row = await adb(db.get_character, canonical_id, settings=user_settings)
        inv = await adb(db.get_inventory, canonical_id, char=char_row) if char_row else []
        party = [(dict(char_row), inv)] if char_row else []
        session_row = await adb(db.get_session, session_id)
        session = dict(session_row)
        if eff_origin and not session.get("origin_mode"):
            session["origin_mode"] = eff_origin

        # Step 6: Seed world population (Turn 0) & forge macro world state.
        from mechanics.characters.rosters.population_seeder import (
            ensure_world_population_seeded,
            is_population_seeding_supported,
        )
        if is_population_seeding_supported(scenario_key):
            await adb(ensure_world_population_seeded, session_id, scenario_key, session=session, turn_number=0)
        if scenario_data.is_school_scenario(scenario_key) or is_anom_hs:
            def _seed_eager_staff_room_sync() -> None:
                if db.get_world_node(session_id, "loc_staff_room"):
                    from mechanics.world import ensure_venue_staff_seeded

                    ensure_venue_staff_seeded(
                        session_id,
                        "loc_staff_room",
                        scen_key=scenario_key,
                        current_day=1,
                        turn_number=0,
                        session=session,
                    )

            await adb(_seed_eager_staff_room_sync)
        from mechanics.world.venues.world_forge_seeder import forge_world_state
        await forge_world_state(session, party)

        # Step 7: Seed academics using locked hook starting_minute (not hardcoded 480).
        if cal_anchor is not None:
            def _seed_academic_session_sync() -> None:
                from mechanics.academics import attendance as _acad_attendance

                acad_party: List[Dict[str, Any]] = []
                for _pc_entry in (party or ()):
                    _pc_row = _pc_entry[0] if isinstance(_pc_entry, (tuple, list)) and _pc_entry else _pc_entry
                    if isinstance(_pc_row, dict):
                        _p_uid = _pc_row.get("user_id") if _pc_row.get("user_id") is not None else canonical_id
                        acad_party.append({
                            "user_id": int(_p_uid),
                            "actor_key": f"player:{int(_p_uid)}",
                            "display_name": str(_pc_row.get("name") or "Student"),
                            "name": str(_pc_row.get("name") or "Student"),
                            "char_id": _pc_row.get("id"),
                        })
                _start_min = (
                    int(hook_ctx["starting_minute"])
                    if hook_ctx.get("starting_minute") is not None
                    else int(session.get("current_minute") if session.get("current_minute") is not None else 480)
                )
                with db.UnitOfWork():
                    _init_res = _acad_attendance.initialize_academic_session(
                        session_id,
                        scenario_key,
                        eff_academic_origin,
                        acad_party,
                        _start_min,
                        turn_number=0,
                    )
                    if _init_res and _init_res.get("initialized"):
                        import localization as _emb_loc
                        _emb_lang = str(session.get("narration_language") or session.get("language") or "en")
                        db.upsert_quest(
                            session_id,
                            quest_id=f"acad_main_{session_id}",
                            quest_type=_emb_loc.get_academic_string("academic_main_badge", language=_emb_lang),
                            title=_emb_loc.get_academic_string("academic_year_title", language=_emb_lang),
                            objective="Complete all four school terms from Autumn Term 1 through the Final Exam in Term 4.",
                            progress="Term 1 Autumn",
                            status="Active",
                            reward_xp=250,
                            reward_gold=100,
                            is_story_quest=0,
                            clues_required=0,
                            sub_objectives=[
                                {"id": 1, "label": "Term 1 Autumn", "status": "active", "completed": False},
                                {"id": 2, "label": "Term 2 Winter", "status": "pending", "completed": False},
                                {"id": 3, "label": "Term 3 Spring", "status": "pending", "completed": False},
                                {"id": 4, "label": "Term 4 Final Exam", "status": "pending", "completed": False},
                            ],
                        )

            await adb(_seed_academic_session_sync)

        # Idempotent re-bind so Special Cast rosters seeded in Steps 5-7 bind canonical npc_ids
        if is_population_seeding_supported(scenario_key) or cal_anchor is not None:
            await adb(bind_starter_faction_officers_to_world_roster, session_id, scenario_key)

        # Step 8: Hydrate opening hook deterministically inside one UnitOfWork.
        hydrated = await adb(
            hydrate_opening_hook,
            session,
            party,
            hook_ctx,
            is_child=is_child_embark,
            persist_db=True,
        )
        if is_random_archetype_req:
            await adb(db.update_session, session_id, extra={"selected_starting_hook_id": clean_hook_low})
            if not isinstance(session.get("extra"), dict):
                session["extra"] = {}
            session["extra"]["selected_starting_hook_id"] = clean_hook_low
            session["selected_starting_hook_id"] = clean_hook_low
        elif not is_explicit_hook_req:
            await adb(db.update_session, session_id, extra={"selected_starting_hook_id": None})
            session.pop("selected_starting_hook_id", None)
            if isinstance(session.get("extra"), dict):
                session["extra"].pop("selected_starting_hook_id", None)
        if hydrated.prop_results and char_row:
            inv = await adb(db.get_inventory, canonical_id, char=char_row)
            party = [(dict(char_row), inv)]

        pending_tc_delta = int(getattr(getattr(hydrated, "tactical", None), "threat_clock_delta_pending", 0) or 0)
        opening_weather_policy = str(hook_ctx.get("weather_policy") or "live")

        async def _run_eager_ch1_plan(sq_qid: str) -> Any:
            try:
                from mechanics.narrative.quests.chapter_plan import compile_or_apply_eager_quest_plan
                return await compile_or_apply_eager_quest_plan(
                    session_id, sq_qid, timeout_seconds=25.0, defer_apply=True
                )
            except Exception as _bg_plan_err:
                log.debug("Ch.1 eager ChapterPlan skipped: %s", _bg_plan_err)
                return None

        # Step 9 + 9b + 10: Prologue (default) or Chapter 1 Story Quest, threat clock delta, opening scene generation.
        if not eff_skip_prologue:
            from game_engine.quests import quest_lifecycle as _ql_mod
            from mechanics.narrative.quests.prologue_compiler import (
                compile_prologue_dossier,
                polish_prologue_beats,
            )

            # Register default deferred Anomalous Watch hook when no explicit hook is configured.
            if _ql_mod.get_post_prologue_promotion_hook() is None:
                _ql_mod.register_post_prologue_promotion_hook(_ql_mod.run_deferred_anomalous_watch_roll)

            # Defer opening hook Threat Clock delta until Prologue -> Chapter 1 promotion.
            pending_extra = {
                "campaign_phase": "prologue",
                "campaign_end_goals_veiled": True,
                "pending_ch1_threat_clock_delta": pending_tc_delta if pending_tc_delta > 0 else None,
            }
            await adb(db.update_session, session_id, extra=pending_extra)
            session.update(pending_extra)
            if not isinstance(session.get("extra"), dict):
                session["extra"] = {}
            session["extra"].update(pending_extra)

            pro_dossier = await adb(
                compile_prologue_dossier,
                session_id,
                session,
                hook_ctx,
                hydrated=hydrated,
                lang=narration_language,
                turn_number=0,
            )
            pro_qid = str((pro_dossier or {}).get("quest_id") or "")

            if schedule_chapter_plan and pro_qid:
                from services.task_supervisor import task_supervisor

                with active_turn_timer(None):
                    polish_task = task_supervisor.spawn(
                        polish_prologue_beats(
                            session_id,
                            pro_qid,
                            pro_dossier,
                            hook_ctx,
                            timeout_seconds=12.0,
                            max_tokens=700,
                        ),
                        name=f"polish_prologue_{session_id}",
                        drain_on_shutdown=False,
                    )
                    prewarm_task = task_supervisor.spawn(
                        _ql_mod.prewarm_chapter_ahead(
                            session_id,
                            current_chapter=0,
                            target_chapter=1,
                        ),
                        name=f"prewarm_ch1_from_prologue_{session_id}",
                        drain_on_shutdown=False,
                    )
                    _ = prewarm_task
                try:
                    scene = await game_engine.generate_opening_scene(
                        session, party, hook_ctx=hook_ctx, hydrated=hydrated
                    )
                    try:
                        await polish_task
                    except Exception as _pol_err:
                        log.debug("Prologue beat polish skipped: %s", _pol_err)
                finally:
                    if not polish_task.done():
                        polish_task.cancel()
                        await asyncio.gather(polish_task, return_exceptions=True)
            else:
                scene = await game_engine.generate_opening_scene(
                    session, party, hook_ctx=hook_ctx, hydrated=hydrated
                )
        elif schedule_chapter_plan:
            sq_ch1 = await adb(game_engine.ensure_story_quest_exists, session)
            sq_qid = str((sq_ch1 or {}).get("quest_id") or "")
            if pending_tc_delta > 0 and sq_ch1:
                from mechanics.narrative.quests.heat_engine import apply_opening_hook_heat_delta
                await adb(
                    apply_opening_hook_heat_delta,
                    session_id,
                    pending_tc_delta,
                    current_day=int(session.get("current_day") or 1),
                    current_minute=int(session.get("current_minute") or 480),
                )
            if sq_qid:
                from services.task_supervisor import task_supervisor
                with active_turn_timer(None):
                    eager_task = task_supervisor.spawn(
                        _run_eager_ch1_plan(sq_qid),
                        name=f"eager_ch1_plan_{session_id}",
                        drain_on_shutdown=False,
                    )
                try:
                    scene = await game_engine.generate_opening_scene(
                        session, party, hook_ctx=hook_ctx, hydrated=hydrated
                    )
                    eager_plan = await eager_task
                finally:
                    if not eager_task.done():
                        eager_task.cancel()
                        await asyncio.gather(eager_task, return_exceptions=True)
                if eager_plan:
                    try:
                        if isinstance(eager_plan, dict) and eager_plan.get("_kind") == "situation_phrasing" and isinstance(eager_plan.get("plan"), dict):
                            from mechanics.narrative.quests.situation_phrasing import persist_situation_phrasing_plan_sync
                            await adb(
                                persist_situation_phrasing_plan_sync,
                                session_id,
                                sq_qid,
                                eager_plan["plan"],
                                preserve_non_generic_title=True,
                            )
                        else:
                            from mechanics.narrative.quests.chapter_plan import apply_chapter_plan_to_dossier
                            await adb(
                                apply_chapter_plan_to_dossier,
                                session_id,
                                sq_qid,
                                eager_plan,
                                preserve_non_generic_title=True,
                            )
                    except Exception as _apply_plan_err:
                        log.debug("Ch.1 eager ChapterPlan apply skipped: %s", _apply_plan_err)
            else:
                scene = await game_engine.generate_opening_scene(
                    session, party, hook_ctx=hook_ctx, hydrated=hydrated
                )
        else:
            scene = await game_engine.generate_opening_scene(
                session, party, hook_ctx=hook_ctx, hydrated=hydrated
            )
            if pending_tc_delta > 0:
                from mechanics.narrative.quests.heat_engine import apply_opening_hook_heat_delta
                await adb(
                    apply_opening_hook_heat_delta,
                    session_id,
                    pending_tc_delta,
                    current_day=int(session.get("current_day") or 1),
                    current_minute=int(session.get("current_minute") or 480),
                )
        # Step 11: Commit opening scene preserving authoritative enemies, cast, and weather policy.
        committed = await _get_turn_service().commit_opening_scene(
            session_id,
            session,
            party,
            scene,
            char_row=char_row,
            scenario_key=scenario_key,
            weather_policy=opening_weather_policy,
        )
        scene = committed["scene"]
        if existing_in_slot:
            await adb(
                db.finalize_overwritten_slot_session,
                existing_in_slot["id"],
                session_id,
                canonical_id,
            )
    except Exception as e:
        log.error("Error generating opening scene: %s", e)
        try:
            if session_id is not None:
                await adb(db.delete_session, session_id)
            if pre_embark_snap is not None:
                await adb(db.restore_embark_rollback_state, pre_embark_snap)
            if prev_active_sid:
                prev_sess = await adb(db.get_session, prev_active_sid)
                if prev_sess and prev_sess.get("status") in ("active", "waiting"):
                    await adb(db.set_character_active_session, char["id"], prev_active_sid)
        except Exception as cleanup_err:
            logger.warning("Failed pruning aborted Turn-0 session %s: %s", session_id, cleanup_err)
        if isinstance(e, (ValueError, LookupError, PermissionError)):
            raise
        raise RuntimeError(f"Failed to generate scene: {str(e)}") from e

    updated_session = await adb(db.get_session, session_id)
    return {
        "session_id": session_id,
        "session": updated_session,
        "scene": scene,
        "character": char_row,
        "canonical_user_id": canonical_id,
        "scenario_key": scenario_key,
    }


async def commit_opening_scene(
    session_id: int,
    session: Dict[str, Any],
    party: List[Any],
    scene: Any,
    *,
    char_row: Optional[Dict[str, Any]] = None,
    scenario_key: Optional[str] = None,
    weather_policy: Optional[str] = None,
) -> Dict[str, Any]:
    """Single source of truth for persisting a Turn-0 opening scene (embark and retry)."""
    if getattr(scene, "model_dump", None):
        scene = scene.model_dump(exclude_unset=False)
    if not isinstance(scene, dict):
        scene = {}

    sess_dict = session if isinstance(session, dict) else {}
    eff_scenario = str(scenario_key or sess_dict.get("scenario") or "fantasy")

    await adb(game_engine.apply_quest_update, session_id, scene)

    raw_choices, narrative, scene_title, partner_arg, npcs_arg = game_engine.extract_scene_fields(
        scene, session=sess_dict
    )
    deduped_npcs: List[Any] = []
    seen_npc_names: set[str] = set()
    for npc_item in (npcs_arg or []):
        npc_nm = str(game_engine._get_npc_name(npc_item) or "").strip()
        npc_key = npc_nm.lower()
        if npc_key and npc_key in seen_npc_names:
            continue
        if npc_key:
            seen_npc_names.add(npc_key)
        deduped_npcs.append(npc_item)
    npcs_arg = deduped_npcs

    is_non_combat = bool(scenario_data.is_non_combat_scenario(eff_scenario))
    seeded_enemies = list(sess_dict.get("nearby_enemies") or []) if not is_non_combat else []
    scene_enemies = scene.get("nearby_enemies")
    if scene_enemies and not is_non_combat:
        eff_enemies = list(scene_enemies)
    elif seeded_enemies:
        eff_enemies = seeded_enemies
        scene["nearby_enemies"] = eff_enemies
    else:
        eff_enemies = []

    location = scene.get("location") or sess_dict.get("current_location") or ""
    _open_partners = (
        [partner_arg]
        if isinstance(partner_arg, str) and partner_arg.strip()
        else (list(partner_arg) if isinstance(partner_arg, list) else [])
    )
    raw_choices = await adb(
        game_engine.build_hybrid_turn_choices,
        raw_choices,
        session=sess_dict,
        party=party,
        result={
            **scene,
            "location": location,
            "npcs_present": npcs_arg,
            "dialogue_partners": _open_partners,
        },
    )
    init_node_id = scene.get("current_node_id")
    if not init_node_id and location:
        init_node_id = await adb(db.resolve_node_id_from_location, session_id, location)
    if not init_node_id:
        init_node_id = sess_dict.get("current_node_id")
    if init_node_id:
        try:
            from mechanics.world.locations.realms import discover_realm, get_node_realm_id
            _init_realm_id = await adb(get_node_realm_id, session_id, str(init_node_id))
            if _init_realm_id:
                await adb(discover_realm, session_id, _init_realm_id, 1)
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception as exc:
            logger.warning("Initial realm discovery failed for session %s node %s: %s", session_id, init_node_id, exc)

    await adb(
        db.save_session_scene,
        session_id,
        scene_title,
        narrative,
        raw_choices,
        [],
        location=location,
        nearby_enemies=eff_enemies,
        current_npcs=npcs_arg,
        dialogue_partner=partner_arg,
        current_node_id=init_node_id,
        focal_point=scene.get("focal_point", ""),
    )

    eff_weather_policy = str(
        weather_policy
        or scene.get("weather_policy")
        or sess_dict.get("weather_policy")
        or (sess_dict.get("extra") if isinstance(sess_dict.get("extra"), dict) else {}).get("weather_policy")
        or "live"
    ).strip().lower()
    if eff_weather_policy != "indoor_sheltered":
        try:
            from mechanics.system.calendar_context import sync_scene_outdoor_wetness

            _wet_sess = dict(sess_dict)
            _wet_sess["current_location"] = location
            if init_node_id:
                _wet_sess["current_node_id"] = init_node_id
            await adb(
                sync_scene_outdoor_wetness,
                session_id,
                _wet_sess,
                party=party,
                present_npcs=npcs_arg or [],
                in_combat=bool(eff_enemies),
                persist_db=True,
            )
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception as _emb_wet_err:
            logger.debug("Turn-0 outdoor wetness sync skipped for session %s: %s", session_id, _emb_wet_err)

    lead_char = char_row if isinstance(char_row, dict) else (party[0][0] if party and isinstance(party[0][0], dict) else {})
    char_id = int(lead_char.get("id") or 0) if isinstance(lead_char, dict) else 0
    enemy_names = {
        game_engine._get_npc_name(e).lower()
        for e in eff_enemies
        if e
    }
    open_party_names: set[str] = set()
    for sc_p in (sess_dict.get("party") or []):
        sp_obj = sc_p[0] if isinstance(sc_p, (list, tuple)) and sc_p else sc_p
        if isinstance(sp_obj, dict) and sp_obj.get("name") and not sp_obj.get("user_id"):
            open_party_names.add(str(sp_obj["name"]).strip().lower())
    if isinstance(lead_char, dict) and lead_char.get("name"):
        open_party_names.discard(str(lead_char["name"]).strip().lower())

    await adb(
        db.batch_commit_opening_npcs,
        session_id,
        char_id,
        npcs_arg or [],
        location=location,
        scenario_key=eff_scenario,
        enemy_names=enemy_names,
        open_party_names=open_party_names,
        narrative=narrative,
    )
    merchant = None
    if "merchant_encounter" in scene:
        merchant = await adb(apply_merchant_encounter_result, session_id, scene.get("merchant_encounter"))
    return {
        "scene": scene,
        "scene_title": scene_title,
        "narrative": narrative,
        "choices": raw_choices,
        "npcs": npcs_arg,
        "dialogue_partner": partner_arg,
        "location": location,
        "current_node_id": init_node_id,
        "merchant": merchant,
    }
