from __future__ import annotations

import logging
from typing import Any, Mapping, Type

import db
from mechanics.narrative.scene.events import (
    bus,
    CombatEndedEvent,
    CombatRoundResolvedEvent,
    CombatStartedEvent,
    LocationChangedEvent,
    NPCSpawnedEvent,
    NPCStatusChangedEvent,
    ItemGiftedEvent,
    ItemGainedEvent,
    FactionLeadershipChangedEvent,
    QuestCompletedEvent,
)

log = logging.getLogger("hikayat.event_handlers")

def handle_location_changed(event: LocationChangedEvent):
    # This might trigger passive encounters, but for now we just log it or handle specific hooks.
    log.info(f"Session {event.session_id} party moved from {event.old_location} to {event.new_location}")
    try:
        from game_engine.quests.quest_engine import evaluate_quest_state_predicates, trigger_pending_retaliation_if_eligible
        evaluate_quest_state_predicates(event.session_id, user_id=event.party_uids[0] if event.party_uids else None)
        sess = db.get_session_meta(event.session_id)
        if sess:
            trigger_pending_retaliation_if_eligible(event.session_id, event.new_location, session=sess)
    except Exception as e:
        log.warning(f"Error evaluating quest predicates on location changed: {e}")

def handle_npc_spawned(event: NPCSpawnedEvent):
    db.upsert_lorebook_entity(
        session_id=event.session_id,
        entity_type="person",
        name=event.name.strip(),
        description=event.description,
        disposition=event.disposition,
        faction=event.faction,
        traits=event.traits or [],
        motivation=event.motivation,
        mannerisms=event.mannerisms,
        race=event.race,
        appearance=event.appearance
    )

def handle_npc_status_changed(event: NPCStatusChangedEvent):
    db.upsert_lorebook_entity(
        session_id=event.session_id,
        entity_type="person",
        name=event.name.strip(),
        status=event.status
    )
    try:
        from game_engine.quests.quest_engine import evaluate_quest_state_predicates
        evaluate_quest_state_predicates(
            event.session_id,
            event_info={"type": "NPCStatusChanged", "name": event.name, "status": event.status}
        )
    except Exception as e:
        log.warning(f"Error evaluating quest predicates on npc status changed: {e}")

def handle_item_gifted(event: ItemGiftedEvent):
    # Lookup item metadata before removing from user inventory so wearable gifts equip cleanly
    char = db.get_character(event.user_id, session_id=event.session_id)
    char_id = char["id"] if char else 0
    inv = db.get_inventory(event.user_id, char=char, session_id=event.session_id) or []
    gifted_obj = next(
        (it for it in inv if isinstance(it, dict) and str(it.get("name", "")).lower() == str(event.item_name or "").lower()),
        None,
    )
    db.remove_item_by_name(event.user_id, event.item_name, char=char)
    npc_clean = (event.npc_name or "NPC").strip()
    db.upsert_contact(
        session_id=event.session_id,
        npc_id=npc_clean.lower().replace(" ", "_"),
        name=npc_clean,
        character_id=char_id,
        delta_score=2,  # Gifting gives +2 disposition
    )
    try:
        from mechanics.characters.physical_state import apply_wearable_gift_to_npc
        apply_wearable_gift_to_npc(
            session_id=event.session_id,
            character_id=char_id,
            npc_name=npc_clean,
            item_dict=gifted_obj,
            item_name=event.item_name,
        )
    except Exception as e:
        log.warning(f"Error equipping wearable gift on {npc_clean}: {e}")
    try:
        from game_engine.quests.quest_engine import evaluate_quest_state_predicates
        evaluate_quest_state_predicates(event.session_id, user_id=event.user_id)
    except Exception as e:
        log.warning(f"Error evaluating quest predicates on item gifted: {e}")

def handle_item_gained(event: ItemGainedEvent):
    db.add_item(event.user_id, event.item_name, event.source, event.item_desc)
    try:
        from game_engine.quests.quest_engine import evaluate_quest_state_predicates
        evaluate_quest_state_predicates(event.session_id, user_id=event.user_id)
    except Exception as e:
        log.warning(f"Error evaluating quest predicates on item gained: {e}")

def handle_faction_leadership_changed(event: FactionLeadershipChangedEvent):
    db.update_faction_leadership_roster(event.session_id, event.faction_id, event.new_roster)
    db.set_character_faction_membership(event.character_id, event.faction_id, 3, event.title) # 3 is leader rank
    db.update_session(event.session_id, extra={"pending_promotion": None})

def handle_quest_completed(event: QuestCompletedEvent):
    if not getattr(event, "persist_db", True):
        event.result = {"claimed": False, "dry_run": True}
        return
    event.result = db.claim_quest_reward(event.session_id, event.quest_id, event.party_uids)
    if event.result and event.result.get("claimed"):
        try:
            from mechanics.world.events import on_quest_or_bounty_completed
            on_quest_or_bounty_completed(
                event.session_id,
                event.quest_id,
                quest_type=str(event.result.get("quest_type") or "bounty"),
                is_story_quest=bool(event.result.get("is_story_quest")),
            )
        except Exception as e:
            log.warning(f"Error handling world event completion for quest {event.quest_id}: {e}")

def handle_combat_started(event: CombatStartedEvent) -> None:
    log.info(
        "Combat started in session %s turn %s at %s (ambushed=%s, enemies=%s)",
        event.session_id,
        event.turn,
        event.location_node_id,
        event.ambushed,
        event.enemy_names,
    )


def handle_combat_round_resolved(event: CombatRoundResolvedEvent) -> None:
    log.debug(
        "Combat round %s resolved in session %s turn %s (noise=%s)",
        event.round_number,
        event.session_id,
        event.turn,
        event.noise_level,
    )


def handle_combat_ended(event: CombatEndedEvent) -> None:
    """Handle post-combat side effects (B17 witnesses, pocket evidence, quest/bounty hooks).

    Skips all DB reads and mutations whenever `persist_db=False`.
    """
    if not getattr(event, "persist_db", True):
        return
    sid = int(event.session_id or 0)
    if sid <= 0:
        return

    report = event.combat_report if isinstance(event.combat_report, Mapping) else {}
    defeated_npcs = list(report.get("defeated_npcs") or report.get("defeated_enemies") or ())
    killed_npcs = list(report.get("killed_npcs") or report.get("killed_enemies") or ())
    turn_num = int(event.turn or 0)
    loc_node_id = str(event.location_node_id or "").strip()
    cur_loc = str(report.get("current_location") or "").strip()

    # 1. B17 Witness Neutralization (skip when apply_outcome already neutralized this turn)
    if not report.get("b17_already_neutralized") and (defeated_npcs or killed_npcs):
        try:
            from mechanics.social.epistemic.epistemic_engine import (
                neutralize_witnesses_from_combat_or_skill,
            )

            witness_updates = neutralize_witnesses_from_combat_or_skill(
                sid,
                defeated_npcs=defeated_npcs,
                killed_npcs=killed_npcs,
                present_witnesses=event.surviving_witnesses or (),
                turn=turn_num,
                location_node_id=loc_node_id,
                mode=str(report.get("mode") or "combat"),
            )
            if isinstance(event.combat_report, dict) and witness_updates:
                event.combat_report["witness_updates"] = witness_updates
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception as e:
            log.warning("Error neutralizing combat witnesses for session %s: %s", sid, e)

    # 2. Fail-Forward Suspect Pocket Evidence Recovery (A14; skip when reconcile already extracted)
    if (
        not report.get("evidence_already_extracted")
        and (event.outcome == "victory" or report.get("extract_evidence"))
        and (defeated_npcs or killed_npcs)
    ):
        try:
            import game_engine

            seen_names: set[str] = set()
            recovered: list[dict[str, Any]] = []
            for entry in list(defeated_npcs) + list(killed_npcs):
                ent_name = str(entry.get("name") if isinstance(entry, Mapping) else entry).strip()
                if not ent_name:
                    continue
                low_name = ent_name.lower()
                if low_name in seen_names:
                    continue
                seen_names.add(low_name)
                ev_res = game_engine.check_and_extract_defeated_suspect_evidence(
                    sid,
                    ent_name,
                    cur_loc=cur_loc,
                )
                if ev_res and ev_res.get("title"):
                    recovered.append(ev_res)
            if isinstance(event.combat_report, dict) and recovered:
                event.combat_report["evidence_recovered"] = recovered
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception as e:
            log.warning("Error extracting pocket evidence for session %s: %s", sid, e)

    # 3. Quest / Bounty Completion Hooks
    quest_ids: list[str] = []
    raw_qids = report.get("completed_quest_ids")
    if isinstance(raw_qids, (list, tuple, set)):
        quest_ids.extend(str(q).strip() for q in raw_qids if str(q or "").strip())
    single_qid = str(report.get("quest_id") or "").strip()
    if single_qid:
        quest_ids.append(single_qid)
    seen_qids: set[str] = set()
    for qid in quest_ids:
        if qid in seen_qids:
            continue
        seen_qids.add(qid)
        try:
            from mechanics.world.events import on_quest_or_bounty_completed

            on_quest_or_bounty_completed(
                sid,
                qid,
                turn_number=turn_num if turn_num > 0 else None,
                quest_type=str(report.get("quest_type") or "bounty"),
                is_story_quest=bool(report.get("is_story_quest")),
            )
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception as e:
            log.warning("Error resolving quest/bounty completion %s for session %s: %s", qid, sid, e)


def _subscribe_default_handler(event_type: Type[Any], handler: Any) -> None:
    """Register a module handler once, replacing stale references on module reload."""
    existing = bus._handlers.get(event_type, [])
    bus._handlers[event_type] = [
        fn
        for fn in existing
        if not (getattr(fn, "__module__", None) == __name__ and getattr(fn, "__name__", None) == handler.__name__)
    ]
    bus.subscribe(event_type, handler)


# Register Handlers
_subscribe_default_handler(LocationChangedEvent, handle_location_changed)
_subscribe_default_handler(NPCSpawnedEvent, handle_npc_spawned)
_subscribe_default_handler(NPCStatusChangedEvent, handle_npc_status_changed)
_subscribe_default_handler(ItemGiftedEvent, handle_item_gifted)
_subscribe_default_handler(ItemGainedEvent, handle_item_gained)
_subscribe_default_handler(FactionLeadershipChangedEvent, handle_faction_leadership_changed)
_subscribe_default_handler(QuestCompletedEvent, handle_quest_completed)
_subscribe_default_handler(CombatStartedEvent, handle_combat_started)
_subscribe_default_handler(CombatRoundResolvedEvent, handle_combat_round_resolved)
_subscribe_default_handler(CombatEndedEvent, handle_combat_ended)
