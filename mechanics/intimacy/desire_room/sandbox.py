"""Zero-LLM S1-S6 sandbox state switcher, partner tuning, and stage-matched choice builder for Room of Desires."""
from __future__ import annotations

import copy
import hashlib
import json
import re
from typing import Any

import db
from mechanics.characters.persona.core import is_female_gender
from mechanics.characters.physical_state import (
    SLOT_BOTTOM,
    SLOT_FOOTWEAR,
    SLOT_OUTERWEAR,
    SLOT_TOP,
    SLOT_UNDER_BOTTOM,
    SLOT_UNDER_TOP,
    STATE_DISHEVELED,
    STATE_DISPLACED,
    STATE_NONE,
    STATE_REMOVED,
    STATE_WORN,
    canonical_actor_key,
    match_actor_key,
    materialize_session_physical_state,
    normalize_garment_state,
    redress_actor_to_canonical,
)
from mechanics.characters.physical_state.venues_barriers import is_private_intimate_venue
from mechanics.intimacy.generation import generate_dynamic_desires_and_turn_offs
from mechanics.intimacy.intimate_excitement import (
    apply_s3_garment_loosening,
    build_intimate_choice_blueprints,
    calculate_refractory_duration,
    default_intimacy_flow,
    has_blocking_lower_garment,
    infer_last_act_from_state,
    resolve_live_intimate_ladder_flags,
)
from mechanics.intimacy.intimate_excitement.refractory_display import (
    format_partner_recovery_status_tag,
    format_refractory_status_tag,
)
from mechanics.intimacy.logic import (
    format_demeanor_display,
    format_dynamic_display,
    normalize_demeanor_id,
    normalize_dynamic_id,
    normalize_openness_tier,
)

from .constants import (
    DESIRE_ROOM_QUICK_PREF_IDS,
    build_desire_room_prelude_fallbacks,
)
from .partners import _sanitize_strict_discretion_attrs
from .venues import is_desire_room_bystander

DESIRE_ROOM_STAGE_SPECS: dict[str, dict[str, Any]] = {
    "S0": {
        "stage_key": "social",
        "bar_visible": False,
        "active": False,
        "meter": 0,
        "status": "Warming Up",
        "aroused_sources": [],
        "romantic_heat": 15,
        "contact_tpl": None,
        "garment_mode": "canonical",
        "is_wet": False,
        "posture": "sitting nearby",
        "action": "Talking closely",
        "climax": False,
        "drive_state": "neutral",
        "drive_heat": 20,
    },
    "S1": {
        "stage_key": "soft_romance",
        "bar_visible": True,
        "active": False,
        "meter": 0,
        "status": "Warming Up",
        "aroused_sources": [],
        "romantic_heat": 35,
        "contact_tpl": None,
        "garment_mode": "canonical",
        "is_wet": False,
        "posture": "sitting close together",
        "action": "Flirting closely",
        "climax": False,
        "drive_state": "wants_romance",
        "drive_heat": 45,
    },
    "S2": {
        "stage_key": "charged",
        "bar_visible": True,
        "active": False,
        "meter": 0,
        "status": "Warming Up",
        "aroused_sources": [{"source": "flirt_tease", "turns": 4}],
        "romantic_heat": 65,
        "contact_tpl": None,
        "garment_mode": "canonical",
        "is_wet": False,
        "posture": "leaning in close together",
        "action": "Sharing heated glances",
        "climax": False,
        "drive_state": "lustful",
        "drive_heat": 70,
    },
    "S3": {
        "stage_key": "early_intimacy",
        "bar_visible": True,
        "active": True,
        "meter": 0,
        "status": "Warming Up",
        "aroused_sources": [
            {"source": "flirt_tease", "turns": 3},
            {"source": "kissing", "turns": 4},
        ],
        "romantic_heat": 80,
        "contact_tpl": "early intimate encounter with {partners}",
        "garment_mode": "s3_loosen",
        "is_wet": False,
        "posture": "pressed close on the bed",
        "action": "Kissing and caressing",
        "climax": False,
        "drive_state": "lustful",
        "drive_heat": 75,
    },
    "S4": {
        "stage_key": "foreplay",
        "bar_visible": True,
        "active": True,
        "meter": 25,
        "status": "Rising Pleasure",
        "aroused_sources": [
            {"source": "flirt_tease", "turns": 2},
            {"source": "kissing", "turns": 3},
            {"source": "undressing", "turns": 4},
        ],
        "romantic_heat": 90,
        "contact_tpl": "active foreplay with {partners}",
        "garment_mode": "loosen_blocking",
        "is_wet": False,
        "posture": "entangled in heated foreplay",
        "action": "Intimate touching",
        "climax": False,
        "drive_state": "lustful",
        "drive_heat": 82,
    },
    "S5": {
        "stage_key": "intercourse",
        "bar_visible": True,
        "active": True,
        "meter": 60,
        "status": "Deepening Pleasure",
        "aroused_sources": [
            {"source": "flirt_tease", "turns": 2},
            {"source": "kissing", "turns": 3},
            {"source": "caress_touch", "turns": 3},
            {"source": "undressing", "turns": 4},
        ],
        "romantic_heat": 95,
        "contact_tpl": "active intercourse with {partners}",
        "garment_mode": "loosen_blocking",
        "is_wet": False,
        "posture": "entangled intimately on the bed",
        "action": "Moving together",
        "climax": False,
        "drive_state": "lustful",
        "drive_heat": 90,
    },
    "S6": {
        "stage_key": "aftercare",
        "bar_visible": True,
        "active": False,
        "meter": 0,
        "status": "Aftershocks",
        "aroused_sources": [],
        "status_male": "Climaxed (Spent)",
        "status_female": "Aftershocks",
        "romantic_heat": 20,
        "contact_tpl": "post-intimate aftercare with {partners}",
        "garment_mode": "loosen_blocking",
        "is_wet": False,
        "posture": "curled together in post-intimate afterglow",
        "action": "Cuddling in aftercare",
        "climax": True,
        "drive_state": "afterglow",
        "drive_heat": 20,
    },
}

_PRESET_PATCHES: dict[str, dict[str, str]] = {
    "hidden_fire": {
        "openness": "prude",
        "dynamic": "devoted",
        "demeanor": "bashful",
        "drive_state": "wants_romance",
        "experience_mode": "virgin",
    },
    "all_talk_tease": {
        "openness": "bold",
        "dynamic": "surrendering",
        "demeanor": "bashful",
        "drive_state": "lustful",
        "experience_mode": "virgin",
    },
    "shameless_initiator": {
        "openness": "shameless",
        "dynamic": "commanding",
        "demeanor": "sultry",
        "drive_state": "lustful",
        "experience_mode": "experienced",
        "turn_offs_mode": "none",
    },
}

_DRIVE_HEAT_BY_STATE: dict[str, int] = {
    "neutral": 10,
    "wants_romance": 50,
    "lustful": 80,
    "afterglow": 20,
}

_STRICT_DISCRETION_ITEM = "Lack of discretion & careless exposure"
_STRIP_UTILITY_SUB_INTENTS = frozenset(
    {
        "redress",
        "end_dialogue",
        "leave",
        "romantic_confession",
        "date_invite",
        "desire_room_exit",
        "desire_room_jump_high_heat",
        "desire_room_jump_aftercare",
        "desire_room_reset_stamina",
    }
)
_STAGE_ACT_FOR_BLUEPRINTS: dict[str, str] = {
    "S3": "foreplay_nongenital",
    "S4": "oral_give",
    "S5": "penetrative",
    "S6": "aftercare",
}


class _NullCtx:
    """No-op context manager wrapping an externally provided connection."""

    def __init__(self, obj: Any) -> None:
        self._obj = obj

    def __enter__(self) -> Any:
        return self._obj

    def __exit__(self, *args: Any) -> bool:
        return False


def normalize_desire_stage_target(target_stage: str) -> str:
    """Normalize a stage code (`S1`..`S6` or legacy jump key) into `S1`..`S6`."""
    raw = str(target_stage or "").strip().lower()
    if raw in ("high_heat", "desire_room_jump_high_heat"):
        return "S5"
    if raw in ("aftercare", "desire_room_jump_aftercare"):
        return "S6"
    upper = raw.upper()
    if upper in DESIRE_ROOM_STAGE_SPECS:
        return upper
    raise ValueError(f"Unsupported Desire Room stage target: {target_stage!r}")


def _clean_canon_slot_map(canon: dict[str, Any] | None) -> dict[str, Any] | None:
    """Normalize `canonical_outfit` so non-`none` entries restore cleanly into worn state."""
    if not isinstance(canon, dict) or not canon:
        return None
    cleaned: dict[str, Any] = {}
    for slot, val in canon.items():
        if isinstance(val, dict):
            item_nm = str(val.get("item_name") or "").strip()
            st_raw = str(val.get("state") or "").strip().lower()
            if st_raw == STATE_NONE or item_nm.lower().startswith("none"):
                cleaned[slot] = {"state": STATE_NONE, "item_name": item_nm or "none"}
            else:
                cleaned[slot] = {"state": STATE_WORN, "item_name": item_nm or "Clothed"}
        else:
            raw_s = str(val or "").strip()
            low_s = raw_s.lower()
            if not raw_s or low_s == STATE_NONE or low_s.startswith("none"):
                cleaned[slot] = raw_s or STATE_NONE
            elif low_s in (STATE_DISHEVELED, STATE_DISPLACED, STATE_REMOVED):
                cleaned[slot] = STATE_WORN
            else:
                m = re.match(r"^(?:disheveled|displaced|removed|worn)\s*\((.*)\)$", raw_s, re.IGNORECASE)
                cleaned[slot] = (m.group(1).strip() or STATE_WORN) if m else raw_s
    return cleaned


def _restore_actor_canonical_clothing(actor_data: dict[str, Any]) -> dict[str, Any]:
    """Restore an actor's clothing dict from `canonical_outfit` with all present layers worn."""
    cloth = dict(actor_data.get("clothing") or {}) if isinstance(actor_data.get("clothing"), dict) else {}
    canon = _clean_canon_slot_map(actor_data.get("canonical_outfit"))
    restored = redress_actor_to_canonical(cloth, canon)
    for slot in (
        SLOT_OUTERWEAR,
        SLOT_TOP,
        SLOT_BOTTOM,
        SLOT_UNDER_TOP,
        SLOT_UNDER_BOTTOM,
        SLOT_FOOTWEAR,
    ):
        if slot not in restored:
            continue
        raw_v = str(restored.get(slot) or "").strip()
        if not raw_v:
            continue
        st = normalize_garment_state(raw_v)
        if st in (STATE_DISHEVELED, STATE_DISPLACED, STATE_REMOVED):
            m = re.search(r"\((.*?)\)", raw_v)
            item_nm = m.group(1).strip() if m else ""
            if item_nm:
                restored[slot] = item_nm
            else:
                restored[slot] = STATE_NONE if slot in (SLOT_OUTERWEAR, SLOT_UNDER_TOP, SLOT_UNDER_BOTTOM) else STATE_WORN
    return restored


def _format_actor_garment_map(cloth: dict[str, Any] | None) -> dict[str, str]:
    """Ensure actor clothing uses display-ready strings with `worn`/`disheveled`/`removed` labels."""
    if not isinstance(cloth, dict):
        return {}
    out: dict[str, str] = {}
    for slot, val in cloth.items():
        if isinstance(val, dict):
            st = str(val.get("state") or STATE_WORN).strip().lower()
            nm = str(val.get("item_name") or "").strip()
            out[slot] = f"{st} ({nm})" if nm and st != STATE_WORN else (nm or st)
        else:
            out[slot] = str(val or "")
    return out


def _apply_stage_garments(actor_data: dict[str, Any], garment_mode: str) -> dict[str, Any]:
    """Apply canonical restoration, S3 loosening, or blocking-layer loosening cleanly."""
    from .lifecycle import _loosen_blocking_layers

    if garment_mode == "canonical":
        return _format_actor_garment_map(_restore_actor_canonical_clothing(actor_data))
    if garment_mode == "s3_loosen":
        cloth = _restore_actor_canonical_clothing(actor_data)
        apply_s3_garment_loosening(cloth)
        return _format_actor_garment_map(cloth)
    return _loosen_blocking_layers(_format_actor_garment_map(actor_data.get("clothing")))


def _clear_drive_cooldown_in_db(
    session_id: int,
    partner_npc_ids: list[str],
    *,
    conn: Any,
) -> None:
    """Clear `cooldown_until_block` inside `npc_social_composure` for Desire Room partners."""
    for raw_nid in partner_npc_ids or []:
        nid = str(raw_nid or "").strip()
        if not nid:
            continue
        row = conn.execute(
            "SELECT drive_state_json FROM npc_social_composure WHERE session_id = ? AND lower(npc_id) = ? LIMIT 1",
            (session_id, nid.lower()),
        ).fetchone()
        if not row:
            continue
        try:
            d_raw = json.loads(row["drive_state_json"] or "{}")
        except (json.JSONDecodeError, TypeError, ValueError):
            d_raw = {}
        if isinstance(d_raw, dict) and d_raw.get("cooldown_until_block"):
            d_raw["cooldown_until_block"] = ""
            conn.execute(
                "UPDATE npc_social_composure SET drive_state_json = ? WHERE session_id = ? AND lower(npc_id) = ?",
                (json.dumps(d_raw, default=str), session_id, nid.lower()),
            )


def _sync_stage_actors_to_physical_state(
    phys: dict[str, Any],
    *,
    stage_code: str,
    spec: dict[str, Any],
    p_name: str,
    p_gender: str,
    p_end: int,
    partner_names: list[str],
    partner_genders: dict[str, str],
    bystander_names_low: set[str],
    curr_day: int,
    curr_min: int,
    curr_turn: int,
    eff_sid: int,
    sess: dict[str, Any],
    pc: dict[str, Any] | None,
    c: Any,
) -> None:
    """Mutate physical_state actors, intimacy_flow, excitement, and climax_state for `stage_code`."""
    from .lifecycle import (
        _add_player_status_badge,
        _clear_refractory_badges_on_party,
        _collect_party_char_ids,
    )

    old_flow = phys.get("intimacy_flow") if isinstance(phys.get("intimacy_flow"), dict) else {}
    _base_flow = default_intimacy_flow()
    new_flow = copy.deepcopy(_base_flow)
    new_flow.update(copy.deepcopy(old_flow))
    for _stage_clr_k in ("current_want", "pending_want", "last_act", "scene_position", "contact_surface"):
        if _stage_clr_k in _base_flow:
            new_flow[_stage_clr_k] = copy.deepcopy(_base_flow[_stage_clr_k])
        else:
            new_flow.pop(_stage_clr_k, None)
    new_flow["stage"] = stage_code
    new_flow["stage_key"] = spec["stage_key"]
    new_flow["romantic_heat"] = spec["romantic_heat"]
    new_flow["active_bid"] = None
    new_flow["round_number"] = max(1, int(old_flow.get("round_number") or 1))
    new_flow["partner_stages"] = {pn.strip().lower(): stage_code for pn in partner_names}
    phys["intimacy_flow"] = new_flow
    phys.pop("scene_position", None)
    phys.pop("contact_surface", None)

    partner_label = ", ".join(partner_names) if partner_names else "your partner"
    if spec["contact_tpl"] is None:
        phys["intimate_contact"] = "none"
    else:
        phys["intimate_contact"] = spec["contact_tpl"].format(partners=partner_label)

    exc = phys.get("excitement") if isinstance(phys.get("excitement"), dict) else {}
    exc = copy.deepcopy(exc)
    exc["bar_visible"] = spec["bar_visible"]
    exc["active"] = spec["active"]
    exc["stage"] = stage_code
    exc["stage_key"] = spec["stage_key"]
    exc["current_partners"] = list(partner_names)
    exc["cooldown_notified"] = False
    exc["premature_finish"] = False
    exc["partner_demanded"] = False
    exc["unsatisfied_partner"] = ""
    exc["unsatisfied_partners"] = []
    exc.pop("last_act", None)

    is_fem_player = is_female_gender(p_gender)
    player_s6_status = spec.get("status_female", "Aftershocks") if is_fem_player else spec.get("status_male", "Climaxed (Spent)")

    exc_actors = exc.get("actors") if isinstance(exc.get("actors"), dict) else {}
    next_exc_actors: dict[str, dict[str, Any]] = {}
    player_exc_key = p_name or match_actor_key("player", exc_actors) or "Player"
    next_exc_actors[player_exc_key] = {
        "meter": spec["meter"],
        "delta": 0,
        "status": player_s6_status if stage_code == "S6" else spec["status"],
        "climaxes_count": 1 if stage_code == "S6" else 0,
        "just_climaxed": False,
        "satisfaction_state": "satisfied" if stage_code == "S6" else "",
        "aroused_sources": [],
        "aroused_stacks": 0,
        "aroused_turns": 0,
        "put_off_turns": 0,
    }
    seeded_partner_sources = [dict(s) for s in (spec.get("aroused_sources") or [])]
    seeded_max_turns = max((int(s.get("turns") or 0) for s in seeded_partner_sources), default=0)
    for pn in partner_names:
        pn_gen = partner_genders.get(pn.lower(), "female")
        pn_s6_status = (
            spec.get("status_female", "Aftershocks")
            if is_female_gender(pn_gen)
            else spec.get("status_male", "Climaxed (Spent)")
        )
        next_exc_actors[pn] = {
            "meter": spec["meter"],
            "delta": 0,
            "status": pn_s6_status if stage_code == "S6" else spec["status"],
            "climaxes_count": 1 if stage_code == "S6" else 0,
            "just_climaxed": False,
            "satisfaction_state": "satisfied" if stage_code == "S6" else "",
            "aroused_sources": [dict(s) for s in seeded_partner_sources],
            "aroused_stacks": len(seeded_partner_sources),
            "aroused_turns": seeded_max_turns,
            "put_off_turns": 0,
        }
    exc["actors"] = next_exc_actors
    exc["partner_satisfaction"] = {pn: "satisfied" for pn in partner_names} if stage_code == "S6" else {}

    actors = phys.get("actors") if isinstance(phys.get("actors"), dict) else {}
    actors = copy.deepcopy(actors)
    p_actor_key = (
        (match_actor_key(p_name, actors) if p_name else "")
        or match_actor_key("player", actors)
        or (p_name or "Player")
    )
    if p_actor_key not in actors or not isinstance(actors.get(p_actor_key), dict):
        actors[p_actor_key] = {"actor_type": "player", "clothing": {}}
    player_actor = actors[p_actor_key]
    player_actor["clothing"] = _apply_stage_garments(player_actor, spec["garment_mode"])
    player_actor["is_wet"] = spec["is_wet"]
    player_actor["posture"] = spec["posture"]
    player_actor["current_action"] = spec["action"]
    player_actor["composure"] = (
        "exhausted" if stage_code == "S6" else ("flustered" if stage_code == "S2" else "composed")
    )
    player_actor["climax_count"] = max(1, int(player_actor.get("climax_count") or 0)) if spec["climax"] else 0
    player_actor["in_refractory"] = bool(spec["climax"] and not is_fem_player)
    actor_actions_map = dict(phys.get("actor_actions") or {}) if isinstance(phys.get("actor_actions"), dict) else {}
    actor_actions_map[canonical_actor_key(p_actor_key)] = spec["action"]

    for pn in partner_names:
        a_key = match_actor_key(pn, actors) or pn
        if a_key not in actors or not isinstance(actors.get(a_key), dict):
            actors[a_key] = {"actor_type": "npc", "clothing": {}}
        part_actor = actors[a_key]
        part_actor["clothing"] = _apply_stage_garments(part_actor, spec["garment_mode"])
        part_actor["is_wet"] = spec["is_wet"]
        part_actor["posture"] = spec["posture"]
        part_actor["current_action"] = spec["action"]
        part_actor["composure"] = (
            "exhausted" if stage_code == "S6" else ("flustered" if stage_code == "S2" else "composed")
        )
        part_actor["climax_count"] = max(1, int(part_actor.get("climax_count") or 0)) if spec["climax"] else 0
        part_gen = partner_genders.get(pn.lower(), "female")
        part_actor["in_refractory"] = bool(spec["climax"] and not is_female_gender(part_gen))
        actor_actions_map[canonical_actor_key(a_key)] = spec["action"]
    phys["actor_actions"] = actor_actions_map

    # Never keep stale bystanders inside actors
    for ak in list(actors.keys()):
        if str(ak).strip().lower() in bystander_names_low:
            actors.pop(ak, None)
    phys["actors"] = actors

    if stage_code == "S6":
        dur = calculate_refractory_duration(p_end)
        target_abs = (curr_day * 1440) + curr_min + dur
        target_turn = curr_turn + max(2, dur // 10)
        exc["refractory_until_minute"] = target_abs
        exc["refractory_until_turn"] = target_turn
        exc["player_in_refractory"] = not is_fem_player
        phys["refractory_until_minute"] = target_abs
        phys["refractory_until_turn"] = target_turn
        refr_partners: dict[str, bool] = {}
        for pn in partner_names:
            refr_partners[pn] = True
        exc["refractory_partners"] = refr_partners
        phys["climax_state"] = {
            "player_climaxed": True,
            "partner_climaxed": True,
            "partner_climaxes": {pn: True for pn in partner_names},
        }
        badge_txt = format_refractory_status_tag(dur) if not is_fem_player else f"Satisfied [{max(1, dur)} min]"
        _add_player_status_badge(pc or {}, badge_txt, conn=c)
        for cid in _collect_party_char_ids(eff_sid, sess, conn=c):
            if pc and int(pc.get("id") or 0) == cid:
                continue
            ch_row = c.execute(
                "SELECT gender, status_effects FROM characters WHERE id = ?",
                (cid,),
            ).fetchone()
            if not ch_row:
                continue
            ch_effs = []
            try:
                raw_e = json.loads(ch_row["status_effects"] or "[]")
                if isinstance(raw_e, list):
                    ch_effs = [
                        e for e in raw_e if not str(e).lower().startswith(("refractory recovery", "satisfied"))
                    ]
            except (json.JSONDecodeError, TypeError, ValueError):
                ch_effs = []
            ch_badge = (
                format_refractory_status_tag(dur)
                if not is_female_gender(str(ch_row["gender"] or ""))
                else f"Satisfied [{max(1, dur)} min]"
            )
            ch_effs.append(ch_badge)
            c.execute(
                "UPDATE characters SET status_effects = ? WHERE id = ?",
                (json.dumps(ch_effs, default=str), cid),
            )
    else:
        exc["refractory_until_minute"] = None
        exc["refractory_until_turn"] = 0
        exc["player_in_refractory"] = False
        exc["refractory_partners"] = {}
        phys["refractory_until_minute"] = None
        phys["refractory_until_turn"] = 0
        phys["climax_state"] = {
            "player_climaxed": False,
            "partner_climaxed": False,
            "partner_climaxes": {pn: False for pn in partner_names},
        }
        _clear_refractory_badges_on_party(eff_sid, sess, pc, conn=c)

    phys["excitement"] = exc


def apply_desire_room_stage_switch(
    session_id: int,
    target_stage: str,
    *,
    player_char: dict[str, Any] | None = None,
    session: dict[str, Any] | None = None,
    conn: Any = None,
) -> dict[str, Any]:
    """Deterministically switch an active Room of Desires session to stage `S1`..`S6`."""
    from .lifecycle import (
        _load_primary_player_char,
        _parse_json_field,
        _persist_phys_state_full,
        _sync_desire_partner_drives,
        get_desire_room_state,
        is_session_in_desire_room,
    )

    eff_sid = int(session_id or 0)
    if eff_sid <= 0:
        raise ValueError("Valid session_id required for stage switch.")
    stage_code = normalize_desire_stage_target(target_stage)
    spec = DESIRE_ROOM_STAGE_SPECS[stage_code]

    def _run(c: Any) -> dict[str, Any]:
        row = c.execute("SELECT * FROM sessions WHERE id = ?", (eff_sid,)).fetchone()
        if not row:
            raise LookupError(f"Session {eff_sid} not found.")
        sess = dict(row)
        d_state = get_desire_room_state(eff_sid, session=sess, conn=c)
        if not is_session_in_desire_room(sess, session_id=eff_sid) and not d_state.get("phase"):
            raise ValueError("Session is not inside the Room of Desires.")

        curr_npcs = _parse_json_field(sess.get("current_npcs_json"), [])
        bystander_names_low = {
            str(n.get("name") or "").strip().lower()
            for n in curr_npcs
            if isinstance(n, dict) and is_desire_room_bystander(n)
        }
        partner_names = [
            str(n).strip()
            for n in (d_state.get("partner_names") or [])
            if str(n).strip() and str(n).strip().lower() not in bystander_names_low
        ]
        partner_npc_ids = [str(nid).strip() for nid in (d_state.get("partner_npc_ids") or []) if str(nid).strip()]
        partner_genders: dict[str, str] = {}
        for item in curr_npcs:
            if isinstance(item, dict) and not is_desire_room_bystander(item):
                inm = str(item.get("name") or "").strip().lower()
                if inm:
                    partner_genders[inm] = str(item.get("gender") or "female")
        for pn in partner_names:
            if pn.lower() not in partner_genders:
                c_row = c.execute(
                    "SELECT gender FROM contacts WHERE session_id = ? AND lower(name) = ? LIMIT 1",
                    (eff_sid, pn.lower()),
                ).fetchone()
                partner_genders[pn.lower()] = str((c_row["gender"] if c_row else "") or "female")

        pc = player_char if isinstance(player_char, dict) else None
        if pc is None:
            pc = _load_primary_player_char(eff_sid, sess, conn=c)
        p_name = str(pc.get("name") or "").strip()
        p_gender = str(pc.get("gender") or d_state.get("player_gender") or "male")
        p_end = int(pc.get("end_") or pc.get("endurance") or 10)

        curr_day = int(sess.get("current_day") or 1)
        curr_min_raw = sess.get("current_minute")
        curr_min = int(480 if curr_min_raw is None else curr_min_raw)
        curr_turn = int(sess.get("turn_count") or 1)

        phys = materialize_session_physical_state(eff_sid, conn=c)
        if not isinstance(phys, dict):
            phys = {}
        phys = copy.deepcopy(phys)

        _sync_stage_actors_to_physical_state(
            phys,
            stage_code=stage_code,
            spec=spec,
            p_name=p_name,
            p_gender=p_gender,
            p_end=p_end,
            partner_names=partner_names,
            partner_genders=partner_genders,
            bystander_names_low=bystander_names_low,
            curr_day=curr_day,
            curr_min=curr_min,
            curr_turn=curr_turn,
            eff_sid=eff_sid,
            sess=sess,
            pc=pc,
            c=c,
        )

        _sync_desire_partner_drives(
            eff_sid,
            partner_npc_ids,
            partner_names,
            target_state=spec["drive_state"],
            heat=int(spec["drive_heat"]),
            sess=sess,
            turn_updated=curr_turn,
            conn=c,
        )
        _clear_drive_cooldown_in_db(eff_sid, partner_npc_ids, conn=c)

        updated_npcs: list[Any] = []
        for item in curr_npcs:
            if isinstance(item, dict) and not is_desire_room_bystander(item):
                copy_n = copy.deepcopy(item)
                copy_n["visible_drive_state"] = spec["drive_state"]
                if stage_code == "S6":
                    dur = calculate_refractory_duration(p_end)
                    n_gen = str(copy_n.get("gender") or (copy_n.get("appearance") or {}).get("gender") or "female")
                    effs = [
                        e
                        for e in (copy_n.get("status_effects") or [])
                        if not str(e).lower().startswith(("refractory recovery", "satisfied"))
                    ]
                    effs.append(format_partner_recovery_status_tag(dur, n_gen))
                    copy_n["status_effects"] = effs
                elif isinstance(copy_n.get("status_effects"), list):
                    copy_n["status_effects"] = [
                        e
                        for e in copy_n["status_effects"]
                        if not str(e).lower().startswith(("refractory recovery", "satisfied", "aroused"))
                    ]
                updated_npcs.append(copy_n)
            else:
                updated_npcs.append(item)

        c.execute(
            "UPDATE sessions SET current_npcs_json = ? WHERE id = ?",
            (json.dumps(updated_npcs, default=str), eff_sid),
        )
        _persist_phys_state_full(eff_sid, phys, conn=c)
        db.uow_cache_set(("phys_state", eff_sid), phys)

        return {
            "stage": stage_code,
            "stage_key": spec["stage_key"],
            "drive_state": spec["drive_state"],
            "physical_state": phys,
            "current_npcs": updated_npcs,
            "partner_names": partner_names,
        }

    with _NullCtx(conn) if conn is not None else db.UnitOfWork() as c_uow:
        return _run(c_uow)


def reset_desire_room_stamina_sandbox(
    session_id: int,
    *,
    player_char: dict[str, Any] | None = None,
    session: dict[str, Any] | None = None,
    conn: Any = None,
) -> dict[str, Any]:
    """Reset climax, refractory timers/badges, meters (`0`), and outfits cleanly to entry stage."""
    from .lifecycle import _persist_phys_state_full, get_desire_room_state

    eff_sid = int(session_id or 0)
    if eff_sid <= 0:
        raise ValueError("Valid session_id required to reset Desire Room stamina.")

    def _run(c: Any) -> dict[str, Any]:
        row = c.execute("SELECT * FROM sessions WHERE id = ?", (eff_sid,)).fetchone()
        if not row:
            raise LookupError(f"Session {eff_sid} not found.")
        sess = dict(row)
        d_state = get_desire_room_state(eff_sid, session=sess, conn=c)
        reset_stage = "S1"

        res = apply_desire_room_stage_switch(
            eff_sid,
            reset_stage,
            player_char=player_char,
            session=sess,
            conn=c,
        )
        phys = res["physical_state"]
        flow = phys.get("intimacy_flow") if isinstance(phys.get("intimacy_flow"), dict) else default_intimacy_flow()
        flow["round_number"] = 1
        phys["intimacy_flow"] = flow
        exc = phys.get("excitement") if isinstance(phys.get("excitement"), dict) else {}
        exc["active"] = False
        for ad in (exc.get("actors") or {}).values():
            if isinstance(ad, dict):
                ad["meter"] = 0
                ad["delta"] = 0
                ad["status"] = "Warming Up"
                ad["climaxes_count"] = 0
                ad["just_climaxed"] = False
                ad["satisfaction_state"] = ""
        exc["partner_satisfaction"] = {}

        partner_npc_ids = [str(nid).strip() for nid in (d_state.get("partner_npc_ids") or []) if str(nid).strip()]
        _clear_drive_cooldown_in_db(eff_sid, partner_npc_ids, conn=c)
        _persist_phys_state_full(eff_sid, phys, conn=c)
        db.uow_cache_set(("phys_state", eff_sid), phys)
        res["physical_state"] = phys
        return res

    with _NullCtx(conn) if conn is not None else db.UnitOfWork() as c_uow:
        return _run(c_uow)


def _apply_experience_mode(
    app: dict[str, Any],
    prof: dict[str, Any],
    *,
    mode: str,
    gender: str,
    intercourse_only: bool = False,
) -> None:
    """Apply virgin vs experienced track states consistently onto `appearance` & `intimate_profile`."""
    if mode == "virgin":
        app["predetermined_intercourse"] = "virgin"
        app["intercourse_experience"] = "virgin"
        prof["predetermined_intercourse"] = "virgin"
        prof["intercourse_experience"] = "virgin"
        tracks = dict(prof.get("predetermined_tracks") or {})
        tracks["intercourse"] = "virgin"
        if not intercourse_only:
            app["oral_experience"] = "inexperienced"
            app["manual_experience"] = "inexperienced"
            app["anal_experience"] = "inexperienced"
            prof["oral_experience"] = "inexperienced"
            prof["manual_experience"] = "inexperienced"
            prof["anal_experience"] = "inexperienced"
            tracks.update({"oral": "inexperienced", "manual": "inexperienced", "anal": "inexperienced"})
        prof["predetermined_tracks"] = tracks
        return

    anal_exp = "has_received_anal" if is_female_gender(gender) else "has_done_and_received_anal"
    app["predetermined_intercourse"] = "non_virgin"
    app["intercourse_experience"] = "non_virgin"
    app["oral_experience"] = "has_done_and_received_oral"
    app["manual_experience"] = "has_done_and_received_manual"
    app["anal_experience"] = anal_exp
    prof["predetermined_intercourse"] = "non_virgin"
    prof["intercourse_experience"] = "non_virgin"
    prof["oral_experience"] = "has_done_and_received_oral"
    prof["manual_experience"] = "has_done_and_received_manual"
    prof["anal_experience"] = anal_exp
    prof["predetermined_tracks"] = {
        "intercourse": "non_virgin",
        "oral": "has_done_and_received_oral",
        "manual": "has_done_and_received_manual",
        "anal": anal_exp,
    }


def _apply_turn_offs_mode(
    app: dict[str, Any],
    prof: dict[str, Any],
    *,
    mode: str,
    eff_sid: int,
    partner_npc_id: str,
    race: str,
    dynamic_label: str,
    openness_tier: str,
) -> None:
    """Apply `none`, `strict_discretion`, or regenerated `default` turn-offs onto partner JSON blobs."""
    if mode == "none":
        for d in (app, prof):
            d["turn_offs"] = "None"
            d["act_dislikes"] = ""
            d["body_dislikes"] = []
            d["custom_turn_offs"] = []
            d["zero_intimate_dislikes"] = True
            if isinstance(d.get("intimate_preferences"), dict):
                _ip_n = dict(d["intimate_preferences"])
                _ip_n["dislikes"] = []
                _ip_n["hard_limits"] = []
                _ip_n["custom_turn_offs"] = []
                d["intimate_preferences"] = _ip_n
        return

    if mode == "strict_discretion":
        combined = {
            "turn_offs": prof.get("turn_offs") or app.get("turn_offs") or "",
            "fetishes": prof.get("fetishes") or app.get("fetishes") or "",
            "desires_and_kinks": prof.get("desires_and_kinks") or app.get("desires_and_kinks") or "",
            "turn_ons": prof.get("turn_ons") or app.get("turn_ons") or "",
            "act_likes": prof.get("act_likes") or app.get("act_likes") or "",
            "act_dislikes": prof.get("act_dislikes") or app.get("act_dislikes") or "",
            "body_likes": prof.get("body_likes") or app.get("body_likes") or [],
            "body_dislikes": prof.get("body_dislikes") or app.get("body_dislikes") or [],
            "custom_turn_ons": prof.get("custom_turn_ons") or app.get("custom_turn_ons") or [],
            "custom_turn_offs": prof.get("custom_turn_offs") or app.get("custom_turn_offs") or [],
            "intimate_preferences": (
                copy.deepcopy(prof["intimate_preferences"])
                if isinstance(prof.get("intimate_preferences"), dict)
                else (
                    copy.deepcopy(app["intimate_preferences"])
                    if isinstance(app.get("intimate_preferences"), dict)
                    else None
                )
            ),
        }
        _sanitize_strict_discretion_attrs(combined)
        for d in (app, prof):
            d["turn_offs"] = combined["turn_offs"]
            d["fetishes"] = combined["fetishes"]
            d["desires_and_kinks"] = combined["desires_and_kinks"]
            d["turn_ons"] = combined["turn_ons"]
            d["zero_intimate_dislikes"] = False
            if isinstance(combined.get("intimate_preferences"), dict):
                d["intimate_preferences"] = copy.deepcopy(combined["intimate_preferences"])
        return

    seed_h = int(hashlib.md5(f"desire_tune:{eff_sid}:{partner_npc_id}".encode("utf-8")).hexdigest()[:12], 16)
    _, _, toff_str = generate_dynamic_desires_and_turn_offs(
        seed_h,
        race=race,
        dynamic=dynamic_label,
        openness=openness_tier,
    )
    is_none = toff_str.strip().lower() in ("", "none")
    from mechanics.intimacy.preferences import normalize_intimate_preferences, resolve_preference_id

    _new_limits: list[str] = []
    if not is_none:
        for _raw_t in toff_str.split(","):
            _cid = resolve_preference_id(_raw_t.strip())
            if _cid and _cid not in _new_limits:
                _new_limits.append(_cid)
    for d in (app, prof):
        d["turn_offs"] = toff_str or "None"
        d["zero_intimate_dislikes"] = is_none
        _ip_cur = normalize_intimate_preferences(d)
        _ip_cur["hard_limits"] = []
        if is_none:
            _ip_cur["dislikes"] = []
        else:
            _existing_d = [
                x for x in (_ip_cur.get("dislikes") or [])
                if x not in _new_limits
            ]
            from mechanics.intimacy.preferences import INTIMATE_PREFERENCE_CATALOG as _IPC_DR
            _keep_acts = [x for x in _existing_d if x in _IPC_DR and _IPC_DR[x].domain != "dealbreakers"]
            _ip_cur["dislikes"] = list(_keep_acts) + [x for x in _new_limits if x not in _keep_acts]
        d["intimate_preferences"] = _ip_cur


def tune_desire_room_partner(
    session_id: int,
    partner_npc_id: str,
    *,
    drive_state: str | None = None,
    openness: str | None = None,
    demeanor: str | None = None,
    dynamic: str | None = None,
    experience_mode: str | None = None,
    turn_offs_mode: str | None = None,
    preset: str | None = None,
    preference_overrides: dict[str, str] | None = None,
    player_char: dict[str, Any] | None = None,
    session: dict[str, Any] | None = None,
    conn: Any = None,
) -> dict[str, Any]:
    """Live zero-LLM tuning of an active Desire Room partner's drive, 4/7/7 axes, experience, and turn-offs."""
    from .lifecycle import _parse_json_field, get_desire_room_state

    _ = player_char, session
    eff_sid = int(session_id or 0)
    nid_clean = str(partner_npc_id or "").strip()
    if eff_sid <= 0 or not nid_clean:
        raise ValueError("Valid session_id and partner_npc_id required.")

    preset_key = str(preset or "").strip().lower()
    if preset_key and preset_key not in _PRESET_PATCHES:
        raise ValueError(f"Unsupported Desire Room preset: {preset!r}")

    merged: dict[str, Any] = dict(_PRESET_PATCHES.get(preset_key, {}))
    for k, v in (
        ("drive_state", drive_state),
        ("openness", openness),
        ("demeanor", demeanor),
        ("dynamic", dynamic),
        ("experience_mode", experience_mode),
        ("turn_offs_mode", turn_offs_mode),
    ):
        if v is not None and str(v).strip():
            merged[k] = str(v).strip().lower()

    def _run(c: Any) -> dict[str, Any]:
        row = c.execute("SELECT * FROM sessions WHERE id = ?", (eff_sid,)).fetchone()
        if not row:
            raise LookupError(f"Session {eff_sid} not found.")
        sess = dict(row)
        d_state = get_desire_room_state(eff_sid, session=sess, conn=c)
        active_ids = {str(x).strip().lower() for x in (d_state.get("partner_npc_ids") or []) if str(x).strip()}
        if nid_clean.lower() not in active_ids:
            raise ValueError(f"Partner {nid_clean!r} is not an active Desire Room partner.")

        curr_npcs = _parse_json_field(sess.get("current_npcs_json"), [])
        for npc_item in curr_npcs:
            if isinstance(npc_item, dict) and str(npc_item.get("npc_id") or "").strip().lower() == nid_clean.lower():
                if is_desire_room_bystander(npc_item):
                    raise ValueError("Ambient Lounge bystanders cannot be tuned as Desire Room partners.")

        c_rows = c.execute(
            "SELECT * FROM contacts WHERE session_id = ? AND lower(npc_id) = ? ORDER BY character_id DESC",
            (eff_sid, nid_clean.lower()),
        ).fetchall()
        if not c_rows:
            raise LookupError(f"Contact row for {nid_clean!r} not found.")

        primary = dict(c_rows[0])
        actual_npc_id = str(primary.get("npc_id") or nid_clean)
        partner_name = str(primary.get("name") or "")
        partner_race = str(primary.get("race") or "Human")
        partner_gender = str(primary.get("gender") or "female")

        app = _parse_json_field(primary.get("appearance_json"), {})
        prof = _parse_json_field(primary.get("intimate_profile_json"), {})

        if "openness" in merged:
            op_tier = normalize_openness_tier(merged["openness"], default="moderate")
            app["erotic_openness"] = op_tier
            prof["erotic_openness"] = op_tier
        if "demeanor" in merged:
            dem_id = normalize_demeanor_id(merged["demeanor"], default="tender")
            dem_disp = format_demeanor_display(dem_id)
            app["intimate_demeanor"] = dem_disp
            prof["intimate_demeanor"] = dem_disp
        if "dynamic" in merged:
            dyn_id = normalize_dynamic_id(merged["dynamic"], default="reciprocal")
            dyn_disp = format_dynamic_display(dyn_id)
            app["intimate_dynamic"] = dyn_disp
            prof["intimate_dynamic"] = dyn_disp

        if "experience_mode" in merged:
            exp_mode = merged["experience_mode"]
            _apply_experience_mode(
                app,
                prof,
                mode=exp_mode,
                gender=partner_gender,
                intercourse_only=(preset_key == "all_talk_tease" and experience_mode is None),
            )

        if "turn_offs_mode" in merged:
            op_now = normalize_openness_tier(prof.get("erotic_openness") or app.get("erotic_openness"), default="moderate")
            dyn_now = str(prof.get("intimate_dynamic") or app.get("intimate_dynamic") or "Reciprocal")
            _apply_turn_offs_mode(
                app,
                prof,
                mode=merged["turn_offs_mode"],
                eff_sid=eff_sid,
                partner_npc_id=actual_npc_id,
                race=partner_race,
                dynamic_label=dyn_now,
                openness_tier=op_now,
            )

        if preference_overrides:
            from mechanics.intimacy.preferences import (
                INTIMATE_PREFERENCE_CATALOG,
                normalize_intimate_preferences,
                project_preferences_to_legacy_fields,
            )

            ip_cur = normalize_intimate_preferences(prof if prof.get("intimate_preferences") else app)
            likes = [x for x in (ip_cur.get("likes") or []) if x in INTIMATE_PREFERENCE_CATALOG]
            dislikes = [x for x in (ip_cur.get("dislikes") or []) if x in INTIMATE_PREFERENCE_CATALOG]
            for raw_pid, raw_state in preference_overrides.items():
                pid = str(raw_pid or "").strip()
                st = str(raw_state or "").strip().lower()
                if pid not in INTIMATE_PREFERENCE_CATALOG:
                    raise ValueError(f"Unknown intimate preference id: {pid!r}")
                if st not in ("like", "neutral", "dislike"):
                    raise ValueError(f"Invalid preference override state for {pid!r}: {st!r}")
                likes = [x for x in likes if x != pid]
                dislikes = [x for x in dislikes if x != pid]
                _spec_po = INTIMATE_PREFERENCE_CATALOG[pid]
                if st == "like":
                    if _spec_po.is_kink:
                        if not ip_cur.get("signature_kink"):
                            ip_cur["signature_kink"] = pid
                        elif ip_cur["signature_kink"] != pid:
                            likes.append(pid)
                    else:
                        likes.append(pid)
                elif st == "dislike":
                    dislikes.append(pid)
                if st in ("neutral", "dislike") and ip_cur.get("signature_kink") == pid:
                    ip_cur["signature_kink"] = ""
                    _other_kink = next(
                        (x for x in likes if x in INTIMATE_PREFERENCE_CATALOG and INTIMATE_PREFERENCE_CATALOG[x].is_kink),
                        "",
                    )
                    if _other_kink:
                        ip_cur["signature_kink"] = _other_kink
                        likes = [x for x in likes if x != _other_kink]
            ip_cur["likes"] = likes
            ip_cur["dislikes"] = dislikes
            ip_cur["hard_limits"] = []
            legacy_fields = project_preferences_to_legacy_fields(ip_cur)
            for d in (app, prof):
                d["intimate_preferences"] = copy.deepcopy(ip_cur)
                d.update(legacy_fields)
                d["zero_intimate_dislikes"] = not bool(dislikes)

        app_json = json.dumps(app, default=str)
        prof_json = json.dumps(prof, default=str)
        for cr in c_rows:
            c.execute(
                "UPDATE contacts SET appearance_json = ?, intimate_profile_json = ? WHERE id = ?",
                (app_json, prof_json, int(cr["id"])),
            )

        next_drive_state: str | None = merged.get("drive_state")
        if next_drive_state:
            from mechanics.world.presence.schedule_blocks import get_time_block_key

            curr_day = int(sess.get("current_day") or 1)
            curr_min_raw = sess.get("current_minute")
            curr_min = int(480 if curr_min_raw is None else curr_min_raw)
            curr_turn = int(sess.get("turn_count") or 1)
            comp_row = c.execute(
                "SELECT drive_state_json FROM npc_social_composure WHERE session_id = ? AND lower(npc_id) = ? LIMIT 1",
                (eff_sid, actual_npc_id.lower()),
            ).fetchone()
            existing_drive = _parse_json_field(comp_row["drive_state_json"], {}) if comp_row else {}
            drive_payload = {
                **existing_drive,
                "state": next_drive_state,
                "s0_drive": "none",
                "day": curr_day,
                "block_key": get_time_block_key(curr_min),
                "heat": _DRIVE_HEAT_BY_STATE.get(next_drive_state, 60),
                "cooldown_until_block": "",
            }
            db.upsert_npc_drive_state(
                eff_sid,
                actual_npc_id,
                drive_payload,
                turn_updated=curr_turn,
                conn=c,
            )

        updated_npcs: list[Any] = []
        for item in curr_npcs:
            if isinstance(item, dict) and str(item.get("npc_id") or "").strip().lower() == actual_npc_id.lower():
                copy_n = copy.deepcopy(item)
                copy_n["appearance"] = app
                if next_drive_state:
                    copy_n["visible_drive_state"] = next_drive_state
                updated_npcs.append(copy_n)
            else:
                updated_npcs.append(item)

        c.execute(
            "UPDATE sessions SET current_npcs_json = ? WHERE id = ?",
            (json.dumps(updated_npcs, default=str), eff_sid),
        )
        db.invalidate_uow_cache()

        snapshot = build_partner_tune_snapshot(
            eff_sid,
            [actual_npc_id],
            current_npcs=updated_npcs,
            conn=c,
        )
        return {
            "partner_npc_id": actual_npc_id,
            "partner_name": partner_name,
            "current_npcs": updated_npcs,
            "tune_state": snapshot.get(actual_npc_id, {}),
        }

    with _NullCtx(conn) if conn is not None else db.UnitOfWork() as c_uow:
        return _run(c_uow)


def build_partner_tune_snapshot(
    session_id: int,
    partner_npc_ids: list[str],
    *,
    current_npcs: list[Any] | None = None,
    conn: Any = None,
) -> dict[str, dict[str, Any]]:
    """Build compact per-partner tuning state snapshot for API enrichment and UI popover sync."""
    from .lifecycle import _parse_json_field

    eff_sid = int(session_id or 0)
    if eff_sid <= 0 or not partner_npc_ids:
        return {}

    visible_by_id: dict[str, str] = {}
    for item in current_npcs or []:
        if isinstance(item, dict) and not is_desire_room_bystander(item):
            nid_l = str(item.get("npc_id") or "").strip().lower()
            v_drv = str(item.get("visible_drive_state") or "").strip()
            if nid_l and v_drv:
                visible_by_id[nid_l] = v_drv

    out: dict[str, dict[str, Any]] = {}
    with _NullCtx(conn) if conn is not None else db.get_conn() as c_read:
        for raw_nid in partner_npc_ids:
            nid = str(raw_nid or "").strip()
            if not nid:
                continue
            nid_low = nid.lower()
            c_row = c_read.execute(
                "SELECT npc_id, name, appearance_json, intimate_profile_json FROM contacts "
                "WHERE session_id = ? AND lower(npc_id) = ? ORDER BY character_id DESC LIMIT 1",
                (eff_sid, nid_low),
            ).fetchone()
            if not c_row:
                continue
            app = _parse_json_field(c_row["appearance_json"], {})
            prof = _parse_json_field(c_row["intimate_profile_json"], {})
            comp_row = c_read.execute(
                "SELECT drive_state_json FROM npc_social_composure WHERE session_id = ? AND lower(npc_id) = ? LIMIT 1",
                (eff_sid, nid_low),
            ).fetchone()
            drv_dict = _parse_json_field(comp_row["drive_state_json"], {}) if comp_row else {}
            drive_now = str(drv_dict.get("state") or visible_by_id.get(nid_low) or "lustful")

            opn_now = normalize_openness_tier(
                prof.get("erotic_openness") or app.get("erotic_openness"),
                default="moderate",
            )
            dem_now = normalize_demeanor_id(
                prof.get("intimate_demeanor") or app.get("intimate_demeanor"),
                default="tender",
            )
            dyn_now = normalize_dynamic_id(
                prof.get("intimate_dynamic") or app.get("intimate_dynamic"),
                default="reciprocal",
            )
            intercourse_val = str(
                prof.get("intercourse_experience")
                or prof.get("predetermined_intercourse")
                or app.get("intercourse_experience")
                or "virgin"
            ).strip().lower()
            exp_mode = "experienced" if intercourse_val == "non_virgin" else "virgin"

            raw_toffs = str(prof.get("turn_offs") or app.get("turn_offs") or "")
            if prof.get("zero_intimate_dislikes") or raw_toffs.strip().lower() in ("", "none"):
                toff_mode = "none"
            elif _STRICT_DISCRETION_ITEM.lower() in raw_toffs.lower():
                toff_mode = "strict_discretion"
            else:
                toff_mode = "default"

            from mechanics.intimacy.preferences import normalize_intimate_preferences

            norm_prefs = normalize_intimate_preferences(prof if prof.get("intimate_preferences") else app)
            likes_set = set(norm_prefs.get("likes") or [])
            if norm_prefs.get("signature_kink"):
                likes_set.add(str(norm_prefs["signature_kink"]))
            dislikes_set = set(norm_prefs.get("dislikes") or [])
            pref_states = {
                pid: ("like" if pid in likes_set else ("dislike" if pid in dislikes_set else "neutral"))
                for pid in DESIRE_ROOM_QUICK_PREF_IDS
            }

            actual_nid = str(c_row["npc_id"] or nid)
            out[actual_nid] = {
                "npc_id": actual_nid,
                "name": str(c_row["name"] or ""),
                "drive_state": drive_now,
                "openness": opn_now,
                "demeanor": dem_now,
                "dynamic": dyn_now,
                "experience_mode": exp_mode,
                "turn_offs_mode": toff_mode,
                "preference_states": pref_states,
            }
    return out


def _clean_stage_choice_list(choices: list[dict[str, Any]], *, partner_name: str) -> list[dict[str, Any]]:
    """Filter out exit/utility/non-dream items while preserving overhaul flags and target_npc."""
    cleaned: list[dict[str, Any]] = []
    seen: set[str] = set()
    for c in choices or []:
        if not isinstance(c, dict):
            continue
        lbl = str(c.get("label") or "").strip()
        if not lbl:
            continue
        sub = str(c.get("sub_intent") or "").strip().lower()
        if c.get("ends_dialogue") is True or sub in _STRIP_UTILITY_SUB_INTENTS:
            continue
        lk = lbl.lower()
        if lk in seen:
            continue
        seen.add(lk)
        item = dict(c)
        if not item.get("target_npc") and partner_name:
            item["target_npc"] = partner_name
        item["_server_stamped"] = True
        cleaned.append(item)
    return cleaned


def build_desire_room_stage_choices(
    session_id: int,
    *,
    session: dict[str, Any] | None = None,
    player_char: dict[str, Any] | None = None,
    physical_state: dict[str, Any] | None = None,
    language: str = "en",
    conn: Any = None,
) -> list[dict[str, Any]]:
    """Generate 5-6 stage-matched player choices (`S1`..`S6`) for the active Room of Desires."""
    from .lifecycle import _load_primary_player_char, _parse_json_field, get_desire_room_state

    _ = language
    eff_sid = int(session_id or 0)
    if eff_sid <= 0:
        return build_desire_room_prelude_fallbacks([])

    with _NullCtx(conn) if conn is not None else db.get_conn() as c_read:
        sess = dict(session) if isinstance(session, dict) else None
        if sess is None:
            s_row = c_read.execute("SELECT * FROM sessions WHERE id = ?", (eff_sid,)).fetchone()
            sess = dict(s_row) if s_row else {}
        d_state = get_desire_room_state(eff_sid, session=sess, conn=c_read)

        pc = dict(player_char) if isinstance(player_char, dict) else None
        if pc is None:
            pc = _load_primary_player_char(eff_sid, sess, conn=c_read)
        pc_id = int(pc.get("id") or 0)

        phys = (
            copy.deepcopy(physical_state)
            if isinstance(physical_state, dict)
            else materialize_session_physical_state(eff_sid, conn=c_read)
        )
        if not isinstance(phys, dict):
            phys = {}
        flow = phys.get("intimacy_flow") if isinstance(phys.get("intimacy_flow"), dict) else {}
        stage_u = str(flow.get("stage") or "S1").strip().upper()
        if stage_u not in DESIRE_ROOM_STAGE_SPECS:
            stage_u = "S1"

        raw_npcs = sess.get("current_npcs")
        if not isinstance(raw_npcs, list):
            raw_npcs = _parse_json_field(sess.get("current_npcs_json"), [])
        bystander_low = {
            str(n.get("name") or "").strip().lower()
            for n in raw_npcs
            if isinstance(n, dict) and is_desire_room_bystander(n)
        }
        partner_names = [
            str(n).strip()
            for n in (d_state.get("partner_names") or [])
            if str(n).strip() and str(n).strip().lower() not in bystander_low
        ]
        if not partner_names:
            partner_names = [
                str(n.get("name") or "").strip()
                for n in raw_npcs
                if isinstance(n, dict) and not is_desire_room_bystander(n) and str(n.get("name") or "").strip()
            ]
        p_primary = partner_names[0] if partner_names else "your partner"

        active_bid = flow.get("active_bid") if isinstance(flow.get("active_bid"), dict) else None
        cur_want = flow.get("current_want") if isinstance(flow.get("current_want"), dict) else None

        if stage_u in ("S0", "S1", "S2"):
            from mechanics.social.conversation.band_fallbacks import build_s0_s2_romantic_ladder_choices
            from mechanics.social.conversation.conversation_choices import resolve_partner_conversation_profile

            profile = resolve_partner_conversation_profile(sess, p_primary)
            curr_loc = str(sess.get("current_location") or "")
            curr_nid = str(sess.get("current_node_id") or "")
            profile["is_private_venue"] = bool(is_private_intimate_venue(curr_loc, curr_nid, session_id=eff_sid))
            drive_row = None
            p_nid_list = [str(x).strip() for x in (d_state.get("partner_npc_ids") or []) if str(x).strip()]
            if p_nid_list:
                d_r = c_read.execute(
                    "SELECT drive_state_json FROM npc_social_composure WHERE session_id = ? AND lower(npc_id) = ? LIMIT 1",
                    (eff_sid, p_nid_list[0].lower()),
                ).fetchone()
                if d_r:
                    drive_row = _parse_json_field(d_r["drive_state_json"], {})
            pace_ctx = {
                "stage": stage_u,
                "active_bid": active_bid,
                "romantic_engaged": True,
                "drive_state": drive_row or {},
            }
            raw_ladder = build_s0_s2_romantic_ladder_choices(
                profile=profile,
                session=sess,
                pace_ctx=pace_ctx,
                existing_band2=[],
                desired_min_b2=5,
                desired_max_b2=6,
                lead_char=pc,
                allows_flirt=True,
            )
            choices = _clean_stage_choice_list(raw_ladder, partner_name=p_primary)
        else:
            contacts = db.get_contacts(eff_sid, character_id=pc_id, resolve_relations=False, ensure_scene=False) or []
            climax = phys.get("climax_state") if isinstance(phys.get("climax_state"), dict) else {}
            exc = phys.get("excitement") if isinstance(phys.get("excitement"), dict) else {}
            exc_actors = exc.get("actors") if isinstance(exc.get("actors"), dict) else {}
            p_name = str(pc.get("name") or "").strip()
            p_meter = int((exc_actors.get(p_name) or exc_actors.get("Player") or {}).get("meter") or 0)
            part_meter = int((exc_actors.get(p_primary) or {}).get("meter") or 0)

            partner_actor_list: list[dict[str, Any]] = []
            primary_gender = "Female"
            for pn in partner_names:
                c_match = next(
                    (c for c in contacts if isinstance(c, dict) and str(c.get("name") or "").strip().lower() == pn.lower()),
                    {},
                )
                g_val = str(c_match.get("gender") or "Female")
                if pn == p_primary:
                    primary_gender = g_val
                partner_actor_list.append({"name": pn, "gender": g_val})

            allow_r2, unlocked_vars, _hint, disc = resolve_live_intimate_ladder_flags(
                phys_st=phys,
                climax_st=climax,
                flow_st=flow,
                active_bid=active_bid,
                partners_list=partner_names,
                contacts_list=contacts,
                session_id=eff_sid,
                character_id=pc_id,
                player_in_refractory=bool(exc.get("player_in_refractory")),
                allow_round_two_override=True if stage_u == "S6" else None,
            )
            phys_actors_sb = phys.get("actors") if isinstance(phys.get("actors"), dict) else {}
            p_actor_sb = phys_actors_sb.get(p_name) if p_name else None
            if not isinstance(p_actor_sb, dict):
                p_actor_sb = next(
                    (
                        v for k, v in phys_actors_sb.items()
                        if isinstance(v, dict) and (v.get("actor_type") == "player" or str(k).lower() == p_name.lower())
                    ),
                    {},
                )
            part_actor_sb = phys_actors_sb.get(p_primary)
            if not isinstance(part_actor_sb, dict):
                part_actor_sb = next(
                    (
                        v for k, v in phys_actors_sb.items()
                        if isinstance(v, dict) and str(k).lower() == p_primary.lower()
                    ),
                    {},
                )
            inferred_act = infer_last_act_from_state(phys)
            if inferred_act in ("", "none", "foreplay_nongenital") and stage_u in ("S4", "S5"):
                eff_last_act = _STAGE_ACT_FOR_BLUEPRINTS.get(stage_u, "foreplay_nongenital")
            else:
                eff_last_act = inferred_act or _STAGE_ACT_FOR_BLUEPRINTS.get(stage_u, "foreplay_nongenital")
            bp_res = build_intimate_choice_blueprints(
                p_primary,
                last_act=eff_last_act,
                player_posture=str(p_actor_sb.get("posture") or ""),
                partner_posture=str(part_actor_sb.get("posture") or ""),
                player_meter=p_meter,
                partner_meter=part_meter,
                partner_climaxed=(stage_u == "S6" or bool(climax.get("partner_climaxed"))),
                player_climaxed=(stage_u == "S6" or bool(climax.get("player_climaxed"))),
                partner_actors=partner_actor_list,
                partner_gender=primary_gender,
                discovered_intimate=disc,
                stage=stage_u,
                active_bid=active_bid,
                current_want=cur_want,
                allow_round_two=True if stage_u == "S6" else allow_r2,
                unlocked_variations=unlocked_vars,
                player_bottom_worn=has_blocking_lower_garment(
                    p_actor_sb.get("clothing") if isinstance(p_actor_sb.get("clothing"), dict) else None,
                    p_actor_sb.get("canonical_outfit") if isinstance(p_actor_sb.get("canonical_outfit"), dict) else None,
                ),
                partner_bottom_worn=has_blocking_lower_garment(
                    part_actor_sb.get("clothing") if isinstance(part_actor_sb.get("clothing"), dict) else None,
                    part_actor_sb.get("canonical_outfit") if isinstance(part_actor_sb.get("canonical_outfit"), dict) else None,
                ),
            )
            choices = _clean_stage_choice_list(bp_res.get("choices") or [], partner_name=p_primary)

        # Ensure essential stage controls & minimum 5 choices without leaving Desire Room
        subs = {str(c.get("sub_intent") or "").lower() for c in choices}
        if "ask_partner_desire" not in subs and len(choices) < 6:
            choices.append(
                {
                    "label": f"Ask {p_primary} what they want next",
                    "stat": "NONE",
                    "requirement": 0,
                    "mp_cost": 0,
                    "sub_intent": "ask_partner_desire",
                    "intent": "affection_touch",
                    "target_npc": p_primary,
                    "_server_stamped": True,
                }
            )
        if stage_u == "S6" and "round_two" not in subs:
            choices.insert(
                0,
                {
                    "label": f"Ignite a second wind and pull {p_primary} back in for Round 2",
                    "stat": "END",
                    "requirement": 6,
                    "mp_cost": 0,
                    "round_two": True,
                    "sub_intent": "round_two",
                    "intent": "intimate_act",
                    "target_npc": p_primary,
                    "_server_stamped": True,
                },
            )
        if stage_u in ("S3", "S4", "S5") and "player_yielded" not in subs and len(choices) < 6:
            choices.append(
                {
                    "label": f"Let {p_primary} take the lead",
                    "stat": "NONE",
                    "requirement": 0,
                    "mp_cost": 0,
                    "sub_intent": "player_yielded",
                    "intent": "intimate_act",
                    "target_npc": p_primary,
                    "_server_stamped": True,
                }
            )
        if stage_u in ("S2", "S3", "S4", "S5") and "slow_down" not in subs and len(choices) < 6:
            choices.append(
                {
                    "label": "Slow down and keep the pace gentle",
                    "stat": "NONE",
                    "requirement": 0,
                    "mp_cost": 0,
                    "sub_intent": "slow_down",
                    "intent": "affection_touch",
                    "target_npc": p_primary,
                    "_free_bid": True,
                    "_server_stamped": True,
                }
            )
        if stage_u == "S6" and len(choices) < 5:
            extra_s6 = [
                {
                    "label": f"Trace lingering circles over {p_primary}'s shoulder as breathing slows",
                    "stat": "CHA",
                    "requirement": 5,
                    "mp_cost": 0,
                    "sub_intent": "aftercare",
                    "intent": "affection_touch",
                    "target_npc": p_primary,
                    "_server_stamped": True,
                },
                {
                    "label": f"Kiss {p_primary}'s temple tenderly and pull the warm sheet closer",
                    "stat": "CHA",
                    "requirement": 5,
                    "mp_cost": 0,
                    "sub_intent": "aftercare",
                    "intent": "affection_touch",
                    "target_npc": p_primary,
                    "_server_stamped": True,
                },
                {
                    "label": f"Let {p_primary} rest against your chest in unhurried closeness",
                    "stat": "NONE",
                    "requirement": 0,
                    "mp_cost": 0,
                    "sub_intent": "aftercare",
                    "intent": "affection_touch",
                    "target_npc": p_primary,
                    "_server_stamped": True,
                },
            ]
            seen_lbls = {str(c.get("label") or "").lower() for c in choices}
            for item in extra_s6:
                if len(choices) >= 5:
                    break
                if item["label"].lower() not in seen_lbls:
                    seen_lbls.add(item["label"].lower())
                    choices.append(item)

        if len(choices) < 5:
            seen_lbls = {str(c.get("label") or "").lower() for c in choices}
            for fb in build_desire_room_prelude_fallbacks(partner_names):
                if len(choices) >= 5:
                    break
                if str(fb.get("label") or "").lower() not in seen_lbls:
                    seen_lbls.add(str(fb.get("label") or "").lower())
                    choices.append(fb)

        return choices[:6]


__all__ = [
    "DESIRE_ROOM_STAGE_SPECS",
    "normalize_desire_stage_target",
    "apply_desire_room_stage_switch",
    "reset_desire_room_stamina_sandbox",
    "tune_desire_room_partner",
    "build_partner_tune_snapshot",
    "build_desire_room_stage_choices",
]
