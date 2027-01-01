"""Post-turn entity creation/sync, legacy gift events, and smartphone media capture reducers.

Belongs here: `_reduce_entities_and_gifts` and `_reduce_media_capture`.
Does not belong here: intimacy/wardrobe state transitions (`physical_*.py`) or HP/MP/inventory accounting (`vitals_factions.py`).
"""
from __future__ import annotations

import db
from content import scenario_data
from mechanics.narrative.scene.events import ItemGiftedEvent, bus

from ..helpers import get_combined_narrative


def _reduce_entities_and_gifts(session_id: int, session: dict, outcome: dict, party: list, actions: list, is_combat: bool, scen_key: str, deferred_regen_targets: list | None = None):
    """Extracted Phase 2B Reducer for New Entities, Gifts, and Passive Regen."""
    from mechanics.intimacy import normalize_appearance
    from mechanics.characters.races import normalize_race
    # 1. Process pre-turn resolved gifts first (single-source-of-truth)
    pre_gifted = (outcome.get("_pre_turn_gifted") if isinstance(outcome, dict) else None) or []
    if pre_gifted:
        for g_entry in pre_gifted:
            if isinstance(g_entry, dict) and g_entry.get("user_id") and g_entry.get("item_name"):
                bus.publish(ItemGiftedEvent(
                    session_id=session_id,
                    user_id=g_entry["user_id"],
                    npc_name=g_entry.get("npc_name") or "NPC",
                    item_name=g_entry["item_name"],
                ))
    elif actions:
        # Legacy fallback when called outside pre-turn pipeline
        from mechanics.narrative.scene.intent import classify_action_intent, IntentCategory
        for act in actions:
            if not isinstance(act, dict):
                continue
            act_label = act.get("label") or act.get("action", "")
            check_obj = act.get("check")
            check_succeeded = check_obj.succeeded if hasattr(check_obj, "succeeded") else (isinstance(check_obj, dict) and check_obj.get("succeeded", True) if check_obj else True)
            if not check_succeeded:
                continue
            parsed_intent = classify_action_intent(act_label)
            if parsed_intent.category == IntentCategory.GIFT_OFFER:
                u_id = act.get("user_id") or (party[0][0]["user_id"] if party else 0)
                gift_item_cand = parsed_intent.sub_target or parsed_intent.metadata.get("item_name", "")
                if u_id and gift_item_cand and gift_item_cand.lower() not in ("gift", "present"):
                    user_inv = db.get_inventory(u_id) or []
                    for inv_it in user_inv:
                        it_name = str(inv_it.get("name", "")).lower()
                        if gift_item_cand.lower() in it_name or it_name in gift_item_cand.lower():
                            bus.publish(ItemGiftedEvent(
                                session_id=session_id,
                                user_id=u_id,
                                npc_name=parsed_intent.target_entity or "NPC",
                                item_name=inv_it["name"]
                            ))
                            break
  
    # Anyone not mentioned still gets their passive regen during non-combat exploration.
    if not is_combat:
        mentioned = {co.get("name", "").lower() for co in outcome.get("character_outcomes", []) or [] if isinstance(co, dict)}
        for char, _ in party:
            if char["name"].lower() not in mentioned:
                if deferred_regen_targets is not None:
                    deferred_regen_targets.append((char["user_id"], None, None))
                else:
                    db.apply_turn_regen(char["user_id"])
  
    first_char_id = party[0][0]["id"] if party else 0
    first_char_name = party[0][0].get("name", "Player") if party else "Player"
    # Build enemy exclusion set so combat foes and pending surrendered captives never leak into Known Characters.
    _combat_enemy_names_low: set[str] = set()
    _cbt_res_ent = outcome.get("_combat_result") if isinstance(outcome, dict) and isinstance(outcome.get("_combat_result"), dict) else {}
    for _e_src in (
        (session.get("nearby_enemies") if isinstance(session, dict) else None),
        (outcome.get("nearby_enemies") if isinstance(outcome, dict) else None),
        _cbt_res_ent.get("surviving_enemies"),
        _cbt_res_ent.get("dead_enemy_dicts"),
        _cbt_res_ent.get("surrendered_enemy_dicts"),
        _cbt_res_ent.get("fled_enemy_dicts"),
    ):
        for _ee in (_e_src or ()):
            if isinstance(_ee, dict):
                _enm = str(_ee.get("name") or _ee.get("display_name") or "").strip().lower()
                if _enm:
                    _combat_enemy_names_low.add(_enm)
    for _en_list in (_cbt_res_ent.get("dead_enemies"), _cbt_res_ent.get("surrendered_enemies")):
        for _en_s in (_en_list or ()):
            if isinstance(_en_s, str) and _en_s.strip():
                _combat_enemy_names_low.add(_en_s.strip().lower())
    for _sc_n in ((session.get("current_npcs") if isinstance(session, dict) else None) or ()):
        if isinstance(_sc_n, dict) and _sc_n.get("pending_enemy_promotion"):
            _pnm = str(_sc_n.get("name") or "").strip().lower()
            if _pnm:
                _combat_enemy_names_low.add(_pnm)
    # scen_key already fetched
    _new_entities_list = outcome.get("new_entities", []) or []
    _ent_coat_counts: dict | None = None

    for entity in _new_entities_list:
        if not entity or not isinstance(entity, dict):
            continue
        ent_type = str(entity.get("type", "person") or "person")
        ent_name = str(entity.get("name", "") or "").strip()
        if not ent_name or ent_name.lower() == "none":
            continue
        if (
            entity.get("is_anomalous_entity")
            or str(entity.get("npc_type") or "").lower() == "anomaly"
            or str(entity.get("anomalous_npc_tag") or "").lower() == "anomaly_entity"
        ):
            ent_type = "anomaly"
        elif scenario_data.is_anomalous_incursions_scenario(scen_key):
            try:
                from mechanics.world.events.anomalous import is_anomalous_scene_entity
                if is_anomalous_scene_entity(ent_name, session=session, current_npcs=outcome.get("npcs_present") if isinstance(outcome, dict) else None):
                    ent_type = "anomaly"
            except Exception:
                pass
        from content import namegen
        if not namegen.is_valid_entity_name(ent_name) or namegen.is_collective_entity_name(ent_name):
            continue
        if ent_type.lower() == "person" and (
            ent_name.lower() in _combat_enemy_names_low
            or namegen.is_generic_enemy_name_v2(ent_name)
        ):
            continue
        import mechanics.characters.rosters.roster_tags as _rt_ent

        raw_race = str(entity.get("race") or "").strip() if ent_type.lower() == "person" else ""
        if ent_type.lower() == "person":
            raw_species = str(entity.get("species") or "").strip()
            if raw_species:
                norm_r_tok = raw_race.lower().replace("-", "_")
                if not raw_race:
                    raw_race = f"beastfolk:{raw_species}"
                elif norm_r_tok in ("beastfolk", "anthro", "furry", "half_beast", "hybrid", "demi_human", "beastkin"):
                    raw_race = f"{raw_race}:{raw_species}"
        norm_race = normalize_race(raw_race, scen_key=scen_key) if raw_race else raw_race
        if _ent_coat_counts is None and ent_type.lower() == "person":
            from mechanics.characters.persona import is_beast_race, is_half_beast_race
            _chk_r = norm_race or "human"
            if is_beast_race(_chk_r) and not is_half_beast_race(_chk_r):
                from mechanics.characters.rosters.population_seeder import collect_session_species_coat_counts
                _ent_coat_counts = collect_session_species_coat_counts(int(session_id)) if session_id else {}
        raw_app = entity.get("appearance", {}) if ent_type.lower() == "person" else {}
        gender = entity.get("gender", "")
        ent_age_group = ""
        eff_age_group = ""
        if ent_type.lower() == "person":
            raw_ent_ag = entity.get("age_group") or (raw_app.get("age_group") if isinstance(raw_app, dict) else None)
            ent_age_group = _rt_ent.normalize_age_group(raw_ent_ag)
            if not ent_age_group and entity.get("age") not in (None, "", "None", "Unknown"):
                ent_age_group = _rt_ent.age_group_from_numeric_age(
                    entity.get("age"),
                    race=norm_race or "",
                    raw_race=raw_race or "",
                )
            eff_age_group = ent_age_group or _rt_ent.derive_age_group(
                grade=str(entity.get("grade") or ""),
                role=str(entity.get("role") or entity.get("occupation") or ""),
                scen_key=scen_key,
            )
        norm_app = normalize_appearance(
            raw_app,
            gender=gender,
            race=norm_race or "human",
            scen_key=scen_key,
            desc=str(entity.get("description") or ""),
            name=ent_name,
            age_group=eff_age_group,
            used_coat_counts=_ent_coat_counts,
        )
  
        import mechanics.characters.persona as persona
        clean_desc = persona.sanitize_npc_description(entity.get("description", ""), norm_app)
        raw_turn_narrative = get_combined_narrative(outcome)
  
        disp_val = str(entity.get("disposition", "neutral")).lower()
        ent_faction = entity.get("faction") or entity.get("club") or ""
        db.upsert_lorebook_entity(
            session_id,
            ent_type,
            ent_name,
            clean_desc,
            disp_val,
            faction=ent_faction,
            traits=entity.get("traits", []),
            motivation=entity.get("motivation", ""),
            mannerisms=entity.get("mannerisms", ""),
            race=norm_race,
            appearance=norm_app,
        )
        if ent_type.lower() == "person" and ent_name:
            existing_c = db.get_contact(session_id, ent_name, first_char_id)
            party_npcs = db.get_session_party_npcs(session_id)
            party_names = {p.get("name", "").lower() for p in (party_npcs or [])}
            is_party = ent_name.lower() in party_names
            # Only existing contacts or party members get contacts table updates.
            # Ambient strangers and unrecruited NPCs remain in lorebook (World Codex) only.
            if existing_c or is_party:
                ent_binfo = {}
                if clean_desc:
                    ent_binfo["description"] = clean_desc
                if ent_age_group:
                    ent_binfo["age_group"] = ent_age_group
                for k in ("role", "occupation", "faction", "club", "club_role", "grade", "clique", "age", "location", "motivation", "mannerisms", "disposition"):
                    val = entity.get(k)
                    if val not in (None, "", "None", "Unknown", [], {}):
                        ent_binfo[k] = val
                db.upsert_contact(
                    session_id=session_id,
                    character_id=first_char_id,
                    npc_id=ent_name,
                    name=ent_name,
                    basic_info=ent_binfo if ent_binfo else None,
                    delta_score=0,
                    new_traits=entity.get("traits", []),
                    new_preferences=entity.get("preferences", []),
                    race=norm_race,
                    gender=gender,
                    appearance=norm_app,
                    narrative_text=raw_turn_narrative,
                )

def _reduce_media_capture(session_id: int, session: dict, party: list, outcome: dict, actions: list, scen_key: str, items_gained_by_user: dict):
    """Extracted Phase 2B Reducer for Smartphone Media Capture."""
    from mechanics.phone import scenario_has_smartphone
    from mechanics.narrative.scene.intent import classify_action_intent, IntentCategory, IntentContext
    from mechanics.items import create_digital_media_item
    if not scenario_has_smartphone(scen_key):
        return

    pre_media = (outcome.get("_pre_turn_media_captured") if isinstance(outcome, dict) else None) or []
    if pre_media:
        for m_entry in pre_media:
            if not isinstance(m_entry, dict):
                continue
            user_id = m_entry.get("user_id") or (party[0][0]["user_id"] if party else 0)
            if not user_id:
                continue
            media_type = str(m_entry.get("media_type") or "photo")
            subject = str(m_entry.get("subject") or "Scene")
            already_added = any(
                subject.lower() in str(it).lower()
                or any(mk in str(it).lower() for mk in ("photo", "selfie", "video", "snapshot", "recording", "clip", "saved to photo vault"))
                for it in items_gained_by_user.get(user_id, [])
            )
            if not already_added:
                outcome_nar = outcome.get("outcome_narrative") or outcome.get("next_narrative") or f"Captured {media_type} of {subject}"
                caption_text = str(outcome_nar).split("\n")[0][:250].strip()
                item_id = create_digital_media_item(
                    user_id=user_id,
                    contact_name=subject,
                    media_type=media_type,
                    caption=caption_text,
                    subject=m_entry.get("location") or session.get("current_location", "Local Area"),
                    tags=["misc", "digital", "story"],
                    session_id=session_id,
                )
                if item_id:
                    media_label = f"📸 Photo: {subject}" if "photo" in media_type else f"📹 Video: {subject}"
                    items_gained_by_user.setdefault(user_id, []).append(f"{media_label} (Saved to Photo Vault)")
        return

    # Legacy fallback when called outside pre-turn pipeline
    if actions:
        for act in actions:
            if not isinstance(act, dict):
                continue
            act_label = act.get("label") or act.get("action", "")
            check_obj = act.get("check")
            check_succeeded = check_obj.succeeded if hasattr(check_obj, "succeeded") else (isinstance(check_obj, dict) and check_obj.get("succeeded", True) if check_obj else True)
            if not check_succeeded:
                continue
  
            ctx = IntentContext(
                current_zone=session.get("current_location", ""),
                present_npcs=[n.get("name", "") for n in outcome.get("npcs_present", []) if isinstance(n, dict)],
                scenario=scen_key
            )
            parsed_intent = classify_action_intent(act_label, context=ctx)
            if parsed_intent.category == IntentCategory.MEDIA_CAPTURE:
                user_id = act.get("user_id") or (party[0][0]["user_id"] if party else 0)
                if user_id:
                    media_type = parsed_intent.metadata.get("media_type", "photo")
                    subject = parsed_intent.target_entity or "Scene"
                    already_added = any(
                subject.lower() in str(it).lower()
                or any(mk in str(it).lower() for mk in ("photo", "selfie", "video", "snapshot", "recording", "clip", "saved to photo vault"))
                for it in items_gained_by_user.get(user_id, [])
            )
                    if not already_added:
                        outcome_nar = outcome.get("outcome_narrative") or outcome.get("next_narrative") or act_label
                        caption_text = outcome_nar.split("\n")[0][:250].strip()
                        item_id = create_digital_media_item(
                            user_id=user_id,
                            contact_name=subject,
                            media_type=media_type,
                            caption=caption_text,
                            subject=session.get("current_location", "Local Area"),
                            tags=["misc", "digital", "story"],
                            session_id=session_id,
                        )
                        if item_id:
                            media_label = f"📸 Photo: {subject}" if "photo" in media_type else f"📹 Video: {subject}"
                            items_gained_by_user.setdefault(user_id, []).append(f"{media_label} (Saved to Photo Vault)")
