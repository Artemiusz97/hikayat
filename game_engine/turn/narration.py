from __future__ import annotations
import logging
from types import SimpleNamespace
from typing import Any

from config import LLM_PASS2_TIMEOUT, LLM_STREAM_TOTAL_DEADLINE
import db
from models.llm_schemas import DeterministicTurnNarration, DeterministicCombatNarration
import llm_client
from llm_client import GM_SHARED_RULES, call_llm_json, call_llm_json_stream
from content.scenario_data import is_nsfw_scenario, uses_nsfw_model
import game_engine
from game_engine.prompts.narration_contract import (
    build_role_separation_rules,
    resolve_style_and_pacing,
)
from mechanics.narrative import classify_turn_beat

log = logging.getLogger(__name__)


NARRATION_SYSTEM_PROMPT = f"""You are a highly skilled interactive fiction engine (the "Narrator").
Your ONLY job right now is to regenerate the prose (the narrative description of what just happened and what is happening next) and the next available choices.

You MUST NOT change the mechanical outcome of the turn. The facts provided in the user prompt's FROZEN STATE block are absolute and frozen. You are just describing them in second-person prose strictly obeying the active Narrative Style, Pacing, and Dialogue Style directives.

{build_role_separation_rules("turn")}

## YOUR TASK (OUTPUT USING SENTINEL SECTIONS — NO JSON OR CODE FENCES)
1. `@@TITLE: <2-5 word title>`: A short heading calibrated to the active Narrative Style on genuine scene pivots.
2. `@@OUTCOME`: Action & Direct Ripple (Player's Move) — narrate the immediate result of the NEW player action(s) strictly from the frozen mechanics, stopping once the direct consequence lands. NEVER repeat, re-state, or re-quote dialogue or events from previous turns.
3. `@@NEXT`: Storyteller / World's Move — build the next beat off what just happened (autonomous NPC behavior and spoken replies, present cast, world operation, and the hook leading into `@@CHOICES`). Never paraphrase or re-execute `@@OUTCOME`, and do NOT pre-execute the player's next gear/clothing/travel decision.
4. `@@META` (optional): Emit `pose: <Actor Name> | <posture> | <holding> | [optional: action=<brief concrete physical action> | anchor_prop=<slug_or_spot> | proximity=<tier>]`, `cloth: <Actor Name> | <slot>=<worn|disheveled|displaced|removed>`, or `memory: <1-sentence NPC memory fact>` lines only when warranted.
5. `@@CHOICES`: Propose 2-5 logical, contextual actions grounded strictly in the final state committed in `@@META` as `- STAT | DC | optional_meta | action text` lines (for example `- INT | 6 | Inspect the stairwell's packet trail`). Write STAT as plain uppercase letters (`STR`, `PER`, `END`, `CHA`, `INT`, `AGI`, `LUK`, `ITEM`, or `NONE`) and DC as a plain integer (`0`–`12`) — NEVER wrap STAT or DC in `< >` angle brackets! Optional metadata keys: `topic_id=<id> | category=<cat> | ends_dialogue=true | target=<Exact NPC Name> | target_prop_slug=<prop_slug> | prop_action=<move|hide|search|interact>`. When in active conversation with an NPC, keep choices in-conversation and include one `NONE | 0 | ends_dialogue=true | ...` exit option.

## GUIDELINES
- PROTAGONIST GENDER & PRONOUN FIDELITY: Never misgender the protagonist (he/him vs she/her); align romantic dialogue to the protagonist's canon gender.
- CANON RELATIONSHIP & VIRGINITY INTEGRITY: Speak truthfully about romance/ex-partner history (virgins with empty `ex_partners` never claim past boyfriends/suitors).
- SPECIES & BIOLOGY FIDELITY: Match canonical race/biology (human characters never show animal ears, tails, fur, or purring).
- STRICT PHYSICAL PRESENCE: ONLY depict characters physically present in the frozen state; never invent or stage absent NPCs.
- PROTAGONIST TITLE EXCLUSIVITY: Refer to the protagonist only as "you" or by name, never by their class/role title, and never apply it to an NPC.
- NO PHANTOM COMBAT WHEN NEARBY_ENEMIES IS EMPTY: If `Enemies present in the scene` is omitted/empty, do NOT narrate active combat or lunging monsters.
- NARRATOR RESTRAINT ON UNREVEALED INTIMATE TRAITS: Never reveal hidden intimate traits before player action, undressing, or intimacy progression.
- FORWARD TEMPORAL MOMENTUM: Start immediately from the player's new action and advance the scene—never recap earlier turns.
- Strictly obey the active Narrative Style, Pacing, and Dialogue Style directives; mention deaths or gained items naturally in prose.
- Output raw prose under `@@OUTCOME` and `@@NEXT` with NO JSON braces or markdown code blocks.
"""

_NARRATION_BEASTFOLK_RULE = (
    "- ANTHROPOMORPHIC & BEASTFOLK SPECIES DIVERSITY: In beastfolk and furry scenarios, ensure rich and varied "
    "species distribution across students, staff, and club members. Do NOT over-index on rabbits or mice; actively "
    "incorporate avians/birds, felines (cats, tigers, cheetahs, lions), canines (wolves, foxes, fennecs), bears, and reptiles."
)

_NARRATION_NSFW_UNDERGARMENT_RULE = (
    "- CANON UNDERGARMENT & COMMANDO FIDELITY: Strictly adhere to each character's canonical undergarment state. "
    "If a character is wearing NO underwear / panties (Commando) or NO bra (Bra-less), when their skirt, dress, pants, "
    "or shirt is lifted, parted, or removed, they are completely bare underneath! Third-person narration and dialogue "
    "MUST NEVER narrate peeling back, sliding aside, snapping, or removing phantom panties, bras, or underwear when the "
    "character is commando or bra-less."
)


def _build_narration_system_prompt(
    session: dict,
    *,
    is_combat_retry: bool,
    has_child_romance_block: bool,
) -> str:
    """Assemble the narration retry system prompt, scoping beastfolk/undergarment rules to matching scenarios."""
    if is_combat_retry:
        return COMBAT_NARRATION_SYSTEM_PROMPT
    from content import scenario_data

    raw_scen = session.get("scenario") if isinstance(session, dict) else ""
    scen_tags = {str(t).lower() for t in (scenario_data.get_scenario_tags(raw_scen) or [])}
    scen_low = str(raw_scen or "").lower()
    is_furry = bool(
        (scen_tags & {"furry", "beastfolk", "anthro"})
        or "furry" in scen_low
        or "beastfolk" in scen_low
    )
    is_nsfw_eff = (not has_child_romance_block) and is_nsfw_scenario(raw_scen)
    parts = [NARRATION_SYSTEM_PROMPT.rstrip()]
    if is_furry:
        parts.append(_NARRATION_BEASTFOLK_RULE)
    if is_nsfw_eff:
        parts.append(_NARRATION_NSFW_UNDERGARMENT_RULE)
    return "\n".join(parts) + "\n"

COMBAT_NARRATION_SYSTEM_PROMPT = """You are a highly skilled interactive fiction engine (the "Narrator") in active COMBAT ENCOUNTER mode.
Your ONLY job right now is to regenerate the battle prose (the immediate combat exchange and battlefield evolution) strictly matching the FROZEN STATE block.

You MUST NOT change mechanical damage, defeats, or positions. Do NOT emit `@@CHOICES` (tactical combat decks are supplied deterministically).

## YOUR TASK (OUTPUT USING SENTINEL SECTIONS — NO JSON OR CODE FENCES)
1. `@@TITLE: <2-5 word combat heading>`: A short heading calibrated to the active Narrative Style.
2. `@@OUTCOME`: Action & Direct Ripple (Player's Move) — depict the player's combat action and any enemy counter-attack strictly from frozen facts, stopping once the direct exchange lands. NEVER mention numeric HP, damage digits, or roll percentages in prose.
3. `@@NEXT`: Storyteller / World's Move — describe immediate battlefield evolution (shifted stances, wounded/enraged posture, pack coordination, tactical tension) without re-hashing `@@OUTCOME`.
4. `@@META` (optional): Emit `pose: <Actor Name> | <posture> | <holding> | [optional: action=<brief concrete physical action> | anchor_prop=<slug_or_spot> | proximity=<tier>]` or `memory: <1-sentence combat turning point>` lines if warranted.
- Strictly obey the active Narrative Style, Pacing, and Dialogue Style directives.
"""

def _describe_excitement_tier(meter: Any) -> str:
    try:
        m = int(round(float(meter or 0)))
    except (TypeError, ValueError):
        m = 0
    if m <= 0:
        return "calm"
    if m < 25:
        return "warming"
    if m < 50:
        return "aroused"
    if m < 75:
        return "heightened"
    if m < 95:
        return "near peak"
    return "at climax edge"


def _describe_affinity_tier(score: Any) -> str:
    try:
        s = int(round(float(score or 0)))
    except (TypeError, ValueError):
        s = 0
    if s <= -60:
        return "hostile"
    if s <= -20:
        return "cold"
    if s < 20:
        return "neutral"
    if s < 60:
        return "friendly"
    if s < 120:
        return "warm"
    if s < 200:
        return "close"
    return "devoted"


def _build_frozen_state_text(snapshot: dict, *, session: dict | None = None) -> str:
    lines = []
    applied = snapshot.get("applied", {})
    
    # Check outcomes
    char_outcomes = applied.get("character_outcomes", [])
    if char_outcomes:
        lines.append("Character Consequences:")
        for co in char_outcomes:
            c_dict = co if isinstance(co, dict) else co.__dict__
            c_name = c_dict.get("name", "Unknown")
            hp_c = c_dict.get("hp_change", 0)
            mp_c = c_dict.get("mp_change", 0)
            status = c_dict.get("status_effects_gained", [])
            cond = "critically wounded" if int(hp_c or 0) < -25 else ("severely injured" if int(hp_c or 0) < -10 else ("wounded" if int(hp_c or 0) < 0 else ("rejuvenated" if int(hp_c or 0) > 0 else "steady")))
            mp_desc = "drained of focus" if int(mp_c or 0) < -15 else ("exerted" if int(mp_c or 0) < 0 else ("energized" if int(mp_c or 0) > 0 else "steady"))
            lines.append(f" - {c_name}: physical condition is {cond}, magical focus is {mp_desc}, Status Effects: {status}")
            
    # Location
    loc = applied.get("location")
    if loc:
        lines.append(f"Current Location: {loc}")
        
    # Entities
    npcs = applied.get("npcs_present", [])
    if npcs:
        lines.append(f"NPCs present in the scene: {[n.get('name', '') if isinstance(n, dict) else n for n in npcs]}")
        
    enemies = applied.get("nearby_enemies", [])
    if enemies:
        enemy_descs: list[str] = []
        for e in enemies:
            if isinstance(e, dict):
                try:
                    desc = game_engine._describe_tracked_entity(e, is_hostile=True)
                except Exception:
                    desc = str(e.get("name") or "Enemy")
                if desc:
                    enemy_descs.append(desc)
            elif e:
                enemy_descs.append(str(e))
        if enemy_descs:
            lines.append("Enemies present in the scene:\n  * " + "\n  * ".join(enemy_descs))
        
    # Loot / XP
    loot = applied.get("items_gained", {})
    if any(loot.values()):
        lines.append(f"Loot gained: {loot}")
        
    xp = applied.get("xp_gained", {})
    if any(xp.values()):
        lines.append("Combat and adventuring experience was gained from the engagement.")
        
    # Time / Sleep
    t_info = applied.get("time_info", {})
    if t_info:
        lines.append(f"Time advanced. It is now day {t_info.get('day', '?')}, {t_info.get('time', '?')}")

    # Intimate & Physical State
    phys_st = applied.get("_physical_state") or {}
    ic_stage = phys_st.get("intimate_contact") if isinstance(phys_st, dict) else None
    if ic_stage and ic_stage != "none":
        lines.append(f"Intimate Contact Stage: {ic_stage}")
    int_up = applied.get("intimate_update")
    if isinstance(int_up, dict) and int_up.get("active"):
        p_meters = int_up.get("partner_meters") or []
        p_climaxes = int_up.get("partner_climaxes") or {}
        if isinstance(p_meters, list) and len(p_meters) >= 2:
            p_summary_str = ", ".join(
                f"{item.get('name', 'Partner')}={_describe_excitement_tier(item.get('meter', 0))} (Climaxed={bool(item.get('climaxed', p_climaxes.get(item.get('name', ''), False)))})"
                for item in p_meters
                if isinstance(item, dict)
            )
            lines.append(
                f"Intimate Act & Excitement: Act={int_up.get('act_type', 'none')}, "
                f"{int_up.get('player_name', 'Player')}={_describe_excitement_tier(int_up.get('player_meter', 0))}, "
                f"Partners=[{p_summary_str}], "
                f"Player Climaxed={int_up.get('player_climaxed', False)}, "
                f"Premature Finish={int_up.get('premature_finish', False)}"
            )
        elif isinstance(p_meters, dict) and len(p_meters) >= 2:
            p_summary_str = ", ".join(
                f"{p_n}={_describe_excitement_tier(p_v)} (Climaxed={bool(p_climaxes.get(p_n, False))})"
                for p_n, p_v in p_meters.items()
            )
            lines.append(
                f"Intimate Act & Excitement: Act={int_up.get('act_type', 'none')}, "
                f"{int_up.get('player_name', 'Player')}={_describe_excitement_tier(int_up.get('player_meter', 0))}, "
                f"Partners=[{p_summary_str}], "
                f"Player Climaxed={int_up.get('player_climaxed', False)}, "
                f"Premature Finish={int_up.get('premature_finish', False)}"
            )
        else:
            lines.append(
                f"Intimate Act & Excitement: Act={int_up.get('act_type', 'none')}, "
                f"{int_up.get('player_name', 'Player')}={_describe_excitement_tier(int_up.get('player_meter', 0))}, "
                f"{int_up.get('partner_name', 'Partner')}={_describe_excitement_tier(int_up.get('partner_meter', 0))}, "
                f"Partner Climaxed={int_up.get('partner_climaxed', False)}, "
                f"Player Climaxed={int_up.get('player_climaxed', False)}, "
                f"Premature Finish={int_up.get('premature_finish', False)}"
            )
        _p_just = bool(int_up.get("player_newly_climaxed"))
        _n_just_list = list(int_up.get("newly_climaxed_partners") or [])
        if _p_just and _n_just_list:
            lines.append(
                f"MUTUAL CLIMAX ANCHOR: Both {int_up.get('player_name', 'Player')} and {', '.join(str(x) for x in _n_just_list)} climaxed together in this beat; depict BOTH climaxes unmistakably in the active style."
            )

    if not lines:
        lines.append("(No significant mechanical changes)")
    lines.append("[PROSE GUARD]: Describe all physical and tactical consequences qualitatively; never mention numeric HP/MP numbers, percentages, affinity scores, or XP digits in story prose.")
        
    return "\n".join(lines)


_format_frozen_state_for_prompt = _build_frozen_state_text


async def run_narration_pass(session: dict, snapshot: dict, attempt: int = 1, stream_callback=None) -> dict:
    """
    Lightweight generation pass that ONLY rewrites narrative and choices,
    treating the provided snapshot's mechanical state as authoritative ground truth.
    """
    session_id = session.get("id", 0)
    
    raw_hist = list(session.get("history") or [])
    # CRITICAL: On a retry narration pass, the turn being retried is at history[-1],
    # so effective history leading up to the action must exclude it!
    effective_history = raw_hist[:-1] if raw_hist else []
    actions = snapshot.get("actions", [])
    action_lines = []
    for a in actions:
        tier_label = a.get("check", {}).get("tier_label", "Action") if isinstance(a.get("check"), dict) else getattr(a.get("check"), "tier_label", "Action")
        action_lines.append(f"[{tier_label}] {a.get('label')}")
    actions_text = "\n".join(action_lines)

    from game_engine.prompts import prompt_layout
    from mechanics.characters.genealogy import build_topic_aware_npc_context
    from mechanics.characters.physical_state import build_physical_prompt_block, is_erotic_intimate_contact
    from mechanics.system.memory.budget import DynamicTokenBudget, _is_intimate_turn

    applied_snap = snapshot.get("applied", {}) if isinstance(snapshot.get("applied"), dict) else {}
    frozen_present = list(applied_snap.get("npcs_present") or session.get("current_npcs") or [])
    present_npcs = frozen_present
    is_combat_retry = bool(applied_snap.get("nearby_enemies"))
    frozen_partners = list(
        applied_snap.get("dialogue_partners")
        if "dialogue_partners" in applied_snap
        else ([applied_snap["dialogue_partner"]] if applied_snap.get("dialogue_partner") else [])
    )
    _has_child_romance_block = any(
        isinstance(a, dict) and a.get("_child_romance_blocked")
        for a in (actions or [])
    )
    retry_lang = str(session.get("narration_language") or session.get("language") or "en")
    retry_in_stealth = prompt_layout.is_turn_in_stealth(session, actions)
    _retry_phys_state = (
        applied_snap.get("_physical_state")
        if isinstance(applied_snap.get("_physical_state"), dict)
        else (session.get("physical_state") if isinstance(session.get("physical_state"), dict) else {})
    )
    _retry_flow = (
        _retry_phys_state.get("intimacy_flow")
        if isinstance(_retry_phys_state, dict) and isinstance(_retry_phys_state.get("intimacy_flow"), dict)
        else {}
    )
    _retry_int_stage = str(_retry_flow.get("stage") or "").strip().upper()
    _retry_prev_stage = str(_retry_flow.get("previous_stage") or _retry_flow.get("prev_stage") or "").strip().upper()
    _retry_beat_intimate_stage = (
        f"{_retry_prev_stage}->{_retry_int_stage}"
        if (_retry_prev_stage and _retry_int_stage and _retry_prev_stage != _retry_int_stage)
        else _retry_int_stage
    )
    _retry_cr_in_int = bool(
        not _has_child_romance_block
        and (
            _retry_int_stage in ("S3", "S4", "S5")
            or (
                isinstance(_retry_phys_state, dict)
                and isinstance(_retry_phys_state.get("excitement"), dict)
                and _retry_phys_state["excitement"].get("active")
            )
        )
    )
    retry_in_intimate = (
        not _has_child_romance_block
        and (
            _retry_cr_in_int
            or is_erotic_intimate_contact(str((_retry_phys_state or {}).get("intimate_contact") or ""))
            or _is_intimate_turn(actions)
        )
    )
    if is_combat_retry:
        retry_scene_mode = "combat"
    elif retry_in_intimate:
        retry_scene_mode = "nsfw_intimate"
    elif frozen_partners:
        retry_scene_mode = "dialogue"
    else:
        retry_scene_mode = "exploration"

    _lead_char_hint = actions[0].get("char") if actions and isinstance(actions[0], dict) else None
    _retry_budget_party = [(_lead_char_hint, [])] if isinstance(_lead_char_hint, dict) else []
    retry_budget = DynamicTokenBudget.from_session(
        session,
        _retry_budget_party,
        actions,
        mode_override=retry_scene_mode,
    )

    def _build_retry_db_context() -> tuple[str, str, str, str, str, str, str, str, list]:
        with db.UnitOfWork():
            h_str = game_engine._history_text(
                effective_history,
                session_id=session_id,
                budget=retry_budget,
                session=session,
            )
            _kw_loc = str(applied_snap.get("location") or session.get("current_location") or "")
            _kw_npcs = present_npcs if present_npcs else (session.get("current_npcs") or [])
            kw_str = game_engine._known_world_text(
                session_id,
                _kw_loc,
                current_npcs=_kw_npcs,
                session=session,
            )
            kw_str = retry_budget.trim(kw_str, "lore")
            all_contacts_map = {
                str(c.get("name") or "").strip().lower(): c
                for c in (db.get_contacts(session_id, resolve_relations=False, ensure_scene=False) or [])
                if isinstance(c, dict) and c.get("name")
            }
            c_lines = []
            for n in present_npcs:
                n_name = n.get("name") if isinstance(n, dict) else str(n)
                if not n_name:
                    continue
                contact = all_contacts_map.get(n_name.strip().lower()) or db.get_contact(session_id, n_name, resolve_relations=False)
                if contact:
                    c_details = [
                        f"Track: {contact.get('track', 'platonic')}",
                        f"Bond: {_describe_affinity_tier(contact.get('relationship_score', 0))}",
                    ]
                    topic_ctx = build_topic_aware_npc_context(
                        contact,
                        actions=actions,
                        session_history=effective_history,
                        scenario=session.get("scenario", "fantasy"),
                    )
                    line = f"  * {n_name}: " + " | ".join(c_details)
                    if topic_ctx:
                        line += "\n" + topic_ctx
                    c_lines.append(line)
            c_block = "\n\nKNOWN CHARACTER CONTEXT & RELATIONSHIPS:\n" + "\n".join(c_lines) if c_lines else ""
            if c_block:
                if retry_budget.chars_for("dialogue") > 0:
                    c_block = retry_budget.trim(c_block, "dialogue")
                else:
                    from mechanics.system.memory.budget import _trim_text_head

                    c_block = _trim_text_head(
                        c_block,
                        min(1200, retry_budget.chars_for("lore") or 1200),
                    )

            p_block_str = ""
            try:
                lead_char_obj = actions[0].get("char") if actions and isinstance(actions[0], dict) else None
                party_for_phys = [(lead_char_obj, [])] if isinstance(lead_char_obj, dict) else []
                phys_block = build_physical_prompt_block(
                    session,
                    party_for_phys,
                    is_combat=is_combat_retry,
                    is_nsfw=(False if _has_child_romance_block else is_nsfw_scenario(session.get("scenario"))),
                    actions=actions,
                )
                if phys_block:
                    p_block_str = f"\n\n[ACTIVE PHYSICAL & INTIMATE STATE CONTINUITY]:\n{phys_block}"
            except Exception:
                pass

            ch_sheet_str = ""
            lead_char_obj = actions[0].get("char") if actions and isinstance(actions[0], dict) else None
            eff_uid = (
                (lead_char_obj.get("user_id") if isinstance(lead_char_obj, dict) else None)
                or session.get("user_id")
                or session.get("host_user_id")
            )
            if not isinstance(lead_char_obj, dict) and session.get("character_id"):
                try:
                    lead_char_obj = db.get_character_by_id(int(session["character_id"]))
                except Exception:
                    lead_char_obj = None
            if not isinstance(lead_char_obj, dict) and eff_uid:
                try:
                    lead_char_obj = db.get_character(int(eff_uid), session_id=session_id)
                except Exception:
                    lead_char_obj = None
            resolved_gender = ""
            inv: list = []
            if isinstance(lead_char_obj, dict):
                resolved_gender = str(lead_char_obj.get("gender") or "")
                inv_uid = eff_uid or lead_char_obj.get("user_id")
                if inv_uid:
                    try:
                        inv = db.get_inventory(int(inv_uid)) or []
                    except Exception:
                        inv = []
                ch_sheet_str = f"\n\nPROTAGONIST CHARACTER SHEET:\n{game_engine._character_sheet_text(lead_char_obj, inv, session=session, static_only=True)}"

            applied_ctx = applied_snap
            t_info_ctx = applied_ctx.get("time_info") if isinstance(applied_ctx.get("time_info"), dict) else {}
            eff_day_ctx = int(t_info_ctx.get("day") or session.get("current_day") or 1)
            raw_min_ctx = t_info_ctx.get("minute") if t_info_ctx.get("minute") is not None else session.get("current_minute")
            eff_min_ctx = int(480 if raw_min_ctx is None else raw_min_ctx) % 1440
            eff_loc_ctx = str(applied_ctx.get("location") or session.get("current_location") or "")
            eff_nid_ctx = str(applied_ctx.get("current_node_id") or session.get("current_node_id") or "").strip()
            curr_node_ctx = db.get_world_node(int(session_id), eff_nid_ctx) if (session_id and eff_nid_ctx) else None
            from mechanics.world.locations.realms.summary import build_session_realm_summary
            from mechanics.system.calendar_context import (
                build_seasonal_turn_prose_cue,
                has_child_npc_in_scene,
                resolve_session_festival_context,
                resolve_session_seasonal_mechanics_context,
            )
            from mechanics.system.time_engine import format_llm_time_context
            from mechanics.world.calendar import (
                is_scene_sheltered_or_indoor,
                normalize_season_length,
                resolve_current_weather,
            )

            realm_sum_ctx = build_session_realm_summary(int(session_id), eff_nid_ctx) if session_id else {}
            curr_r_ctx = realm_sum_ctx.get("current_realm") or {}
            realm_id_ctx = str(curr_r_ctx.get("realm_id") or "")
            ts_raw_ctx = curr_r_ctx.get("time_scale", 1.0)
            try:
                is_stasis_ctx = float(1.0 if ts_raw_ctx is None else ts_raw_ctx) <= 0.0
            except (TypeError, ValueError):
                is_stasis_ctx = False

            scen_ctx = str(session.get("scenario") or "fantasy")
            slen_ctx = normalize_season_length(session.get("season_length"))
            cal_state_ctx = (
                session.get("calendar_state")
                if isinstance(session.get("calendar_state"), dict)
                else session.get("calendar_state_json")
            )
            is_indoor_ctx = is_scene_sheltered_or_indoor(
                session,
                current_node=curr_node_ctx if isinstance(curr_node_ctx, dict) else session.get("current_world_node"),
                location=eff_loc_ctx,
                realm_id=realm_id_ctx,
            )
            weather_ctx = resolve_current_weather(
                int(session_id or 0),
                eff_day_ctx,
                eff_min_ctx,
                season_length=slen_ctx,
                calendar_state=cal_state_ctx,
                scenario_key=scen_ctx,
                realm_id=realm_id_ctx,
                is_temporal_stasis=is_stasis_ctx,
                is_indoor=is_indoor_ctx,
                lang=retry_lang,
            )
            sess_time_ctx = dict(session)
            sess_time_ctx["current_day"] = eff_day_ctx
            sess_time_ctx["current_minute"] = eff_min_ctx
            sess_time_ctx["current_location"] = eff_loc_ctx
            if eff_nid_ctx:
                sess_time_ctx["current_node_id"] = eff_nid_ctx
            if isinstance(curr_node_ctx, dict):
                sess_time_ctx["current_world_node"] = curr_node_ctx
            _retry_strip_nsfw_cal = _has_child_romance_block or has_child_npc_in_scene(
                present_npcs,
                contacts=list(all_contacts_map.values()),
                scen_key=scen_ctx,
            )
            from mechanics.system.calendar_context import build_session_festival_callback_cues

            fest_ctx_r = resolve_session_festival_context(
                int(session_id or 0),
                sess_time_ctx,
                current_day=eff_day_ctx,
                lang=retry_lang,
                contacts=list(all_contacts_map.values()),
                characters=None,
                strip_nsfw=_retry_strip_nsfw_cal,
                include_birthdays=True,
                include_player_birthdays=True,
                is_temporal_stasis=is_stasis_ctx,
                calendar_state=cal_state_ctx,
            )
            cal_date_ctx = fest_ctx_r["calendar_date"]
            retry_cb_cues = build_session_festival_callback_cues(
                int(session_id or 0),
                cal_state_ctx,
                cal_date_ctx,
                fest_ctx_r.get("festival_bundle"),
                contacts=list(all_contacts_map.values()),
                lang=retry_lang,
                is_temporal_stasis=is_stasis_ctx,
            )
            time_weather_str = format_llm_time_context(
                eff_day_ctx,
                eff_min_ctx,
                scen_ctx,
                session=sess_time_ctx,
                calendar_date=cal_date_ctx,
                weather_state=weather_ctx,
                is_indoor=is_indoor_ctx,
                transition_cue="",
                active_festivals=fest_ctx_r.get("festival_bundle"),
                active_birthdays=fest_ctx_r.get("active_birthdays"),
                active_player_birthdays=fest_ctx_r.get("active_player_birthdays"),
                festival_callback_cues=retry_cb_cues,
                has_child_romance_block=_retry_strip_nsfw_cal,
                scene_mode=retry_scene_mode,
                lang=retry_lang,
            )
            retry_sensory_cue = str(
                ((weather_ctx or {}).get("active") or {}).get("llm_indoor_cue" if is_indoor_ctx else "llm_outdoor_cue")
                or ""
            ).strip()
            retry_seasonal_cue = ""
            try:
                _sc_retry = resolve_session_seasonal_mechanics_context(
                    int(session_id or 0),
                    sess_time_ctx,
                    actor_char=lead_char_obj if isinstance(lead_char_obj, dict) else None,
                    present_npcs=present_npcs,
                    weather_payload=weather_ctx,
                    festival_ctx=fest_ctx_r,
                    is_indoor=is_indoor_ctx,
                    in_combat=is_combat_retry,
                    in_stealth=retry_in_stealth,
                    ambush_triggered=bool(applied_ctx.get("ambush_triggered")),
                    contacts=list(all_contacts_map.values()),
                    lang=retry_lang,
                )
                retry_seasonal_cue = build_seasonal_turn_prose_cue(
                    _sc_retry,
                    scene_npcs=list(present_npcs or ()),
                    physical_state=(
                        _retry_phys_state
                        if (_retry_phys_state or isinstance(applied_snap.get("_physical_state"), dict))
                        else (db.get_session_physical_state(int(session_id)) if session_id else None)
                    ),
                    sensory_cue=retry_sensory_cue,
                )
                if retry_seasonal_cue:
                    retry_seasonal_cue = retry_budget.trim(retry_seasonal_cue, "seasonal")
            except (NameError, UnboundLocalError, ImportError):
                raise
            except Exception:
                retry_seasonal_cue = ""

            return h_str, kw_str, c_block, p_block_str, ch_sheet_str, resolved_gender, time_weather_str, retry_seasonal_cue, inv

    history_str, known_world_str, contact_block, phys_block_str, char_sheet_str, resolved_lead_gender, time_weather_block, retry_seasonal_cue, hydrated_retry_inv = await db.adb(_build_retry_db_context)

    digest_part, history_part, commitments_part = prompt_layout.split_history_and_digest(history_str)
    trimmed_history_str = "\n\n".join(p for p in (digest_part, history_part, commitments_part) if p)

    # 3. Build frozen state text + D13 frozen deterministic stage plan
    frozen_state_text = _build_frozen_state_text(snapshot, session=session)
    from game_engine.npcs.cast_planner import CastPlan, render_stage_plan
    partner_lows = {str(p).strip().lower() for p in frozen_partners if p}
    frozen_bystanders = [
        (n.get("name") if isinstance(n, dict) else str(n)).strip()
        for n in present_npcs
        if n and (n.get("name") if isinstance(n, dict) else str(n)).strip().lower() not in partner_lows
    ]
    any_stealth_ok = any(
        isinstance(a, dict) and a.get("is_stealth") and (
            a.get("check", {}).get("succeeded", True) if isinstance(a.get("check"), dict) else getattr(a.get("check"), "succeeded", True)
        )
        for a in actions
    )
    frozen_cast_plan = CastPlan(
        present_npcs=[n if isinstance(n, dict) else {"name": str(n)} for n in present_npcs if n],
        dialogue_partners=frozen_partners,
        bystander_npcs=frozen_bystanders,
        departing_npcs=[],
        has_exited_convo=any(
            isinstance(a, dict) and (a.get("ends_dialogue") or a.get("intent") == "dialogue_exit")
            for a in actions
        ),
        stealth_active=any_stealth_ok,
    )
    stage_plan_block = render_stage_plan(frozen_cast_plan)
    frozen_state_text = f"{frozen_state_text}\n\n{stage_plan_block}"

    active_narration_prompt = _build_narration_system_prompt(
        session,
        is_combat_retry=is_combat_retry,
        has_child_romance_block=_has_child_romance_block,
    )
    narration_core_zone = f"{GM_SHARED_RULES}\n\n{active_narration_prompt}"

    # Ensure lead character gender is populated if available
    lead_char_obj = actions[0].get("char") if actions and isinstance(actions[0], dict) else None
    if not session.get("lead_character_gender"):
        if isinstance(lead_char_obj, dict) and lead_char_obj.get("gender"):
            session["lead_character_gender"] = lead_char_obj.get("gender", "male")
        elif resolved_lead_gender:
            session["lead_character_gender"] = resolved_lead_gender

    session_zone = prompt_layout.build_session_zone(session, kind="turn")
    sys_zones = tuple(z for z in (narration_core_zone, session_zone) if z)
    sys_prompt = prompt_layout.SEP.join(sys_zones)

    # Check for conversational exit intent in retry pass
    from mechanics.narrative.scene.intent import is_dialogue_exit_action
    has_exited_convo = any(is_dialogue_exit_action(a) for a in actions)
    departure_directive = ""
    if has_exited_convo:
        _retry_loc = str(session.get("current_location") or "the current room").strip()
        departure_directive = (
            "\n\n[CONVERSATIONAL END DIRECTIVE — STAY IN CURRENT ROOM]:\n"
            f"The player has explicitly concluded the conversation and stepped back while remaining inside {_retry_loc}.\n"
            "- In `@@OUTCOME`, narrate only the immediate parting gesture or stepping back inside this room. "
            "EVERY character present in the scene MUST STOP talking with the player! DO NOT reopen the conversation!\n"
            f"- In `@@NEXT`, remain strictly inside {_retry_loc} with quiet room atmosphere and ambient details. "
            "DO NOT step outside onto a street/bazaar, DO NOT imply the location changed, and DO NOT invent un-staged vendors or strangers.\n"
            "- In `@@CHOICES`, generate OPEN EXPLORATION or room inspection choices for this room. DO NOT generate active dialogue choices."
        )

    child_block_directive = ""
    if _has_child_romance_block:
        _child_blocked_npcs = [
            str(a.get("_child_romance_blocked_npc") or "a child character").strip()
            for a in (actions or [])
            if isinstance(a, dict) and a.get("_child_romance_blocked")
        ]
        _blocked_names = ", ".join(dict.fromkeys(_child_blocked_npcs))
        child_block_directive = (
            f"\n\n[PRE-TURN CHILD SAFETY BLOCK]: The player's romantic or intimate advance involving a child character ({_blocked_names}) "
            "was BLOCKED by the engine. Narrate an immediate, firm, strictly platonic deflection or mundane interruption. "
            "NEVER depict romantic, flirtatious, suggestive, or intimate behavior with a child, and generate only strictly platonic/exploration choices."
        )

    retry_cal_cue = str(applied_snap.get("calendar_transition_cue") or "").strip()
    retry_seasonal_note = (
        f"[SEASONAL ATMOSPHERE & COMFORT]: {retry_seasonal_cue}\n\n"
        if retry_seasonal_cue
        else ""
    )
    anatomy_dir = str(snapshot.get("anatomy_correction_directive") or "").strip() if isinstance(snapshot, dict) else ""
    anatomy_directive = (
        f"\n\n[ANATOMY CORRECTION]: {anatomy_dir} Rewrite the narration keeping every named canonical character's exact species ears and tail. "
        "Do NOT retcon an unrelated background character's species into a bystander's species."
        if anatomy_dir
        else ""
    )
    stationary_dir = str(snapshot.get("stationary_location_correction_directive") or "").strip() if isinstance(snapshot, dict) else ""
    stationary_directive = (
        f"\n\n[STATIONARY LOCATION CORRECTION]: {stationary_dir} Rewrite the narration staying strictly inside the current room without leaving through doors or entering another venue."
        if stationary_dir
        else ""
    )
    bridge_dir = str(snapshot.get("chapter_bridge_directive") or "").strip() if isinstance(snapshot, dict) else ""
    bridge_directive = f"\n\n{bridge_dir}" if bridge_dir else ""
    _retry_int_up = applied_snap.get("intimate_update") if isinstance(applied_snap.get("intimate_update"), dict) else {}
    _retry_is_climax_beat = bool(
        _retry_int_up.get("player_newly_climaxed") or _retry_int_up.get("newly_climaxed_partners")
    )
    _retry_beat_inputs = (
        applied_snap.get("beat_inputs")
        if isinstance(applied_snap.get("beat_inputs"), dict) and applied_snap.get("beat_inputs")
        else None
    )
    _retry_outcome_inputs = (
        applied_snap.get("outcome_inputs")
        if isinstance(applied_snap.get("outcome_inputs"), dict) and applied_snap.get("outcome_inputs")
        else None
    )
    _retry_outcome_stub = (
        SimpleNamespace(
            primary_tier=str(_retry_outcome_inputs.get("primary_tier") or "free"),
            is_pyrrhic=bool(_retry_outcome_inputs.get("is_pyrrhic")),
            friction_event=str(_retry_outcome_inputs.get("friction_event") or "none"),
            compact_directive=str(_retry_outcome_inputs.get("compact_directive") or ""),
        )
        if _retry_outcome_inputs is not None
        else None
    )
    _retry_outcome_directive = str(applied_snap.get("outcome_directive") or "").strip()
    if not _retry_outcome_directive and _retry_outcome_stub is not None:
        _retry_outcome_directive = str(_retry_outcome_stub.compact_directive or "").strip()
    _retry_choice_focus_directive = str(applied_snap.get("choice_focus_directive") or "").strip()
    _, _retry_eff_pacing, _retry_eff_dialogue = resolve_style_and_pacing(session)
    from game_engine.prompts.narration_contract import resolve_protagonist_voice as _resolve_retry_voice
    _retry_eff_voice = _resolve_retry_voice(session)
    if _retry_beat_inputs is not None:
        _r_q_flags = _retry_beat_inputs.get("quest_beat_flags") if isinstance(_retry_beat_inputs.get("quest_beat_flags"), dict) else {}
        _retry_beat_profile = classify_turn_beat(
            actions=actions,
            scene_mode=str(_retry_beat_inputs.get("scene_mode") or retry_scene_mode),
            pacing=_retry_eff_pacing,
            dialogue_mode=_retry_eff_dialogue,
            protagonist_voice=_retry_eff_voice,
            is_movement=bool(_retry_beat_inputs.get("is_movement")),
            has_exited_convo=bool(has_exited_convo),
            ambush_triggered=bool(_retry_beat_inputs.get("ambush_triggered")),
            cast_arrivals_count=int(_retry_beat_inputs.get("cast_arrivals_count") or 0),
            cast_departures_count=int(_retry_beat_inputs.get("cast_departures_count") or 0),
            has_quest_payoff=bool(_r_q_flags.get("has_payoff")),
            has_quest_closure=bool(_r_q_flags.get("has_closure")),
            has_quest_complication=bool(_r_q_flags.get("has_complication")),
            tension_register=str(_retry_beat_inputs.get("tension_register") or ""),
            in_active_intimacy=bool(retry_in_intimate),
            intimate_stage=_retry_beat_intimate_stage,
            is_climax_beat=_retry_is_climax_beat,
            is_desire_setup=bool(_retry_beat_inputs.get("is_desire_setup")),
            enemies_defeated_count=int(_retry_beat_inputs.get("enemies_defeated_count") or 0),
            is_combat_exchange=bool(is_combat_retry),
            is_major_milestone=bool(_retry_beat_inputs.get("is_major_milestone")),
            is_retry=True,
            outcome_resolution=_retry_outcome_stub,
        )
    else:
        _legacy_is_move = any(
            isinstance(_la, dict)
            and (
                str(_la.get("intent") or "").strip().lower() == "movement"
                or str(_la.get("sub_intent") or "").strip().lower() in ("move", "travel")
            )
            for _la in (actions or ())
        )
        _retry_beat_profile = classify_turn_beat(
            actions=actions,
            scene_mode=retry_scene_mode,
            pacing=_retry_eff_pacing,
            dialogue_mode=_retry_eff_dialogue,
            protagonist_voice=_retry_eff_voice,
            is_movement=_legacy_is_move,
            has_exited_convo=bool(has_exited_convo),
            ambush_triggered=bool(applied_snap.get("ambush_triggered")),
            cast_arrivals_count=0,
            cast_departures_count=0,
            in_active_intimacy=bool(retry_in_intimate),
            intimate_stage=_retry_beat_intimate_stage,
            is_climax_beat=_retry_is_climax_beat,
            is_desire_setup=False,
            enemies_defeated_count=len(applied_snap.get("dead_enemies") or ()),
            is_combat_exchange=bool(is_combat_retry),
            is_major_milestone=False,
            is_retry=True,
            outcome_resolution=_retry_outcome_stub,
        )
    closing_tail = game_engine.build_closing_reminder(
        session,
        in_active_intimacy=retry_in_intimate,
        intimate_stage=_retry_int_stage,
        beat_profile=_retry_beat_profile,
        outcome_directive=_retry_outcome_directive,
        choice_focus_directive=_retry_choice_focus_directive,
    )

    _retry_magic_cons_cue = ""
    try:
        from game_engine.turn.prompt_assembly import build_zone3_magic_and_consumable_cues

        _retry_party_cues = (
            [(lead_char_obj, hydrated_retry_inv)]
            if isinstance(lead_char_obj, dict)
            else []
        )
        _retry_magic_cons_cue = build_zone3_magic_and_consumable_cues(
            session,
            _retry_party_cues,
            actions=actions,
            current_npcs=present_npcs,
        )
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        _retry_magic_cons_cue = ""

    def _assemble_retry_user_prompt(
        kw_s: str,
        c_s: str,
        hist_s: str,
        seas_note_s: str,
    ) -> str:
        ctx_str = f"{kw_s}{char_sheet_str}{c_s}{phys_block_str}\n\nRECENT HISTORY:\n{hist_s}"
        cal_blk = f"{time_weather_block}\n" if time_weather_block else ""
        if retry_cal_cue:
            cal_blk += f"[SEASONAL / WEATHER TRANSITION]: {retry_cal_cue}\n\n"
        if str(seas_note_s or "").strip():
            cal_blk += f"{seas_note_s.rstrip()}\n\n"
        if _retry_magic_cons_cue:
            cal_blk += f"{_retry_magic_cons_cue}\n\n"
        frz_blk = (
            f"## FROZEN STATE (Authoritative Facts)\n"
            f"{cal_blk}"
            f"The player took the following action(s):\n{actions_text}\n\n"
            f"The engine already resolved the outcome and these are the unchangeable facts:\n{frozen_state_text}\n\n"
        )
        return (
            f"Context & Lore:\n{ctx_str}\n\n{frz_blk}"
            f"Please generate the narration and next choices now based strictly on the frozen mechanics.{departure_directive}{child_block_directive}{anatomy_directive}{stationary_directive}{bridge_directive}\n\n"
            f"{closing_tail}"
        )

    user_prompt = _assemble_retry_user_prompt(
        known_world_str,
        contact_block,
        trimmed_history_str,
        retry_seasonal_note,
    )
    shed_r_sections: list[str] = []
    if getattr(retry_budget, "max_prompt_chars", 0) > 0:
        retry_sheddable = {
            "lore": known_world_str,
            "digest": digest_part,
            "seasonal": retry_seasonal_note,
            "dialogue": contact_block,
            "history": history_part,
        }
        total_retry_chars = len(sys_prompt) + len(user_prompt)
        if total_retry_chars > retry_budget.max_prompt_chars:
            fixed_retry_chars = max(0, total_retry_chars - sum(len(v) for v in retry_sheddable.values()))
            shed_r_out, shed_r_sections = retry_budget.apply_global_ceiling(
                retry_sheddable, fixed_chars=fixed_retry_chars
            )
            if shed_r_sections:
                rebuilt_r_hist = "\n\n".join(
                    p for p in (shed_r_out["digest"], shed_r_out["history"], commitments_part) if p
                )
                user_prompt = _assemble_retry_user_prompt(
                    shed_r_out["lore"],
                    shed_r_out["dialogue"],
                    rebuilt_r_hist,
                    shed_r_out["seasonal"],
                )
                log.debug(
                    "Retry narration pass applied ceiling (%s/%s chars); shed=%s",
                    len(sys_prompt) + len(user_prompt),
                    retry_budget.max_prompt_chars,
                    shed_r_sections,
                )

    retry_total_chars = len(sys_prompt) + len(user_prompt)
    retry_est_tokens = retry_budget.estimate_tokens(retry_total_chars)
    log.debug(
        "retry_prompt_budget profile=%s mode=%s lang=%s total_chars=%d est_tokens=%d shed=%s",
        retry_budget.prompt_profile,
        retry_budget.mode.value if hasattr(retry_budget.mode, "value") else str(retry_budget.mode),
        retry_budget.lang,
        retry_total_chars,
        retry_est_tokens,
        shed_r_sections,
    )

    is_nsfw = False if _has_child_romance_block else uses_nsfw_model(session.get("scenario"))
    profile_params = llm_client.resolve_narration_sampling_params(session, is_nsfw=is_nsfw)
    # Temperature bump for manual retries (attempt 1 uses style profile temperature, attempt 2+ bumps above profile)
    retry_temp = None if attempt <= 1 else min(1.2, round(profile_params["temperature"] + (attempt - 1) * 0.15, 2))

    retry_schema = DeterministicCombatNarration if bool(snapshot.get("applied", {}).get("nearby_enemies")) else DeterministicTurnNarration

    llm_client.record_prompt_budget_metrics(
        retry_budget.prompt_profile, retry_est_tokens, shed_r_sections
    )
    try:
        with llm_client.narration_sampling_context(session, is_nsfw=is_nsfw):
            if stream_callback:
                result = await call_llm_json_stream(
                    system_prompt=sys_prompt,
                    user_prompt=user_prompt,
                    on_narrative_token=stream_callback,
                    temperature=retry_temp,
                    is_nsfw=is_nsfw,
                    timeout=LLM_STREAM_TOTAL_DEADLINE,
                    response_model=retry_schema,
                    system_zones=sys_zones,
                )
            else:
                result = await call_llm_json(
                    system_prompt=sys_prompt,
                    user_prompt=user_prompt,
                    temperature=retry_temp,
                    is_nsfw=is_nsfw,
                    timeout=LLM_PASS2_TIMEOUT,
                    response_model=retry_schema,
                    system_zones=sys_zones,
                )
    finally:
        llm_client.clear_prompt_budget_metrics()
    
    # Convert NarrationOutcome to dict
    raw_dict = dict(result) if hasattr(result, "keys") else (result.model_dump() if hasattr(result, "model_dump") else {})
    # Strict contract: narration pass only provides prose and choices, never alters mechanics or location
    allowed_keys = {"outcome_narrative", "next_narrative", "scene_title", "next_choices", "choices", "_is_fallback_narrative"}
    out = {k: v for k, v in raw_dict.items() if k in allowed_keys}
    split_out, split_nxt = game_engine.split_outcome_and_next_paragraphs(
        out.get("outcome_narrative") or "",
        out.get("next_narrative") or "",
    )
    if split_out != (out.get("outcome_narrative") or "").strip() or split_nxt != (out.get("next_narrative") or "").strip():
        out["outcome_narrative"] = split_out
        out["next_narrative"] = split_nxt

    lead_char_dict = actions[0].get("char", {}) if actions and isinstance(actions[0], dict) else {}
    session_for_echo = dict(session)
    session_for_echo["history"] = effective_history
    applied = snapshot.get("applied", {})
    party_for_retry = [(lead_char_dict, hydrated_retry_inv)] if isinstance(lead_char_dict, dict) and lead_char_dict else []

    game_engine.sanitize_narrator_prose(
        out,
        session=session_for_echo,
        party=party_for_retry,
        actions=actions,
        present_npcs=applied.get("npcs_present") or session.get("current_npcs"),
    )

    try:
        from game_engine.text.pronoun_resolver import tag_narrative_pronouns
        retry_npcs = applied.get("npcs_present") or session.get("current_npcs")
        retry_dp = None if applied.get("has_exited_convo") else (applied.get("dialogue_partner") or session.get("dialogue_partner"))
        for _p_key in ("outcome_narrative", "next_narrative"):
            if out.get(_p_key) and isinstance(out[_p_key], str):
                out[_p_key] = tag_narrative_pronouns(
                    out[_p_key],
                    session=session,
                    party=party_for_retry,
                    npcs_present=retry_npcs,
                    dialogue_partner=retry_dp,
                )
    except Exception:
        pass

    try:
        raw_retry_choices = out.get("next_choices") if out.get("next_choices") is not None else out.get("choices")
        merged_retry_state = dict(applied)
        cleaned_retry = game_engine.build_hybrid_turn_choices(
            raw_retry_choices or [],
            session=session,
            party=party_for_retry,
            result=merged_retry_state,
            actions=actions,
        )
        out["next_choices"] = cleaned_retry
        out["choices"] = cleaned_retry
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception as e:
        log.warning("Failed to clean retry choices: %s", e)
        fallback_choices = (
            []
            if is_combat_retry
            else [
                {
                    "label": "Look around and assess the situation",
                    "stat": "PER",
                    "requirement": 4,
                    "mp_cost": 0,
                }
            ]
        )
        out["next_choices"] = list(fallback_choices)
        out["choices"] = list(fallback_choices)

    return out

