from __future__ import annotations

"""Unified Social Energy, Vibe, Staleness, Soft Daily Taper & Milestone Gate Engine.

Manages:
1. Per-NPC Social Energy (trait-, comfort-, and context-driven capacity; persists across same-block exits;
   +50% block recovery; 100% overnight reset; once-per-day +35% Second Wind; Warm Wrap-Up vs Awkward Burnout
   with Cold Shoulder shield for duty/quest/non-contact NPCs and Focus on the Road for party members).
2. Conversation Vibe Momentum Track (awkward/casual/warm/clicking; [-10, +12]).
3. Category Staleness Escalation (last 4 social categories; k=0/1/2+ drain & affinity rules) while retiring
   legacy 8h/24h success cooldowns and depth_tier score lockouts (preserving 24h fail & 60h crit_fail lockouts).
4. Soft Daily Affinity Taper (100%/65%/35%/15%, floor +1; pierced by confession & 1st liked gift/day)
   and Upper-Tier Milestone Gates (Gate 1 at 150, Gate 2 at 200).
"""

import json
from typing import TYPE_CHECKING, Any, Mapping, Sequence

import db
from mechanics.world.presence.schedules import (
    BLOCK_BOUNDARIES,
    get_detailed_npc_time_phase,
    get_time_block_key,
)

if TYPE_CHECKING:
    from mechanics.social.conversation.social_profile import NpcSocialProfile

DEFAULT_MAX_COMPOSURE: int = 100
DAILY_DIGESTION_CAP_STANDARD: int = 18
DAILY_DIGESTION_CAP_DATE: int = 30

DEPTH_TIER_2_MIN_SCORE: int = 50
DEPTH_TIER_3_MIN_SCORE: int = 100

DEEPENING_TOPIC_CATEGORIES: frozenset[str] = frozenset(
    {"get_to_know", "flirt_chemistry", "callbacks_history", "friction_rivalry"}
)
CIRCADIAN_TOPIC_CATEGORIES: frozenset[str] = frozenset(
    {"friendly_situational", "humor_banter"}
)

VIBE_MIN: int = -10
VIBE_MAX: int = 12

GATE_1_SCORE: int = 150
GATE_2_SCORE: int = 200

STANDARD_TAPER_BRACKETS: tuple[tuple[int | None, float], ...] = (
    (15, 1.00),
    (28, 0.65),
    (42, 0.35),
    (None, 0.15),
)
DATE_TAPER_BRACKETS: tuple[tuple[int | None, float], ...] = (
    (28, 1.00),
    (45, 0.65),
    (65, 0.35),
    (None, 0.15),
)

_NON_STALENESS_CATEGORIES: frozenset[str] = frozenset({"quest", "utility", "exit"})
_FAIL_OUTCOMES: frozenset[str] = frozenset({"fail", "failure", "crit_fail", "critical_failure"})


def _canon_social_category(raw_cat: str) -> str:
    from mechanics.social.conversation.social_profile import canonicalize_social_category

    return canonicalize_social_category(raw_cat)


def _derive_vibe_tier(vibe_score: int) -> str:
    vs = max(VIBE_MIN, min(VIBE_MAX, int(vibe_score or 0)))
    if vs <= -3:
        return "awkward"
    if vs <= 2:
        return "casual"
    if vs <= 6:
        return "warm"
    return "clicking"


def _parse_json_dict(raw: Any) -> dict[str, Any]:
    if isinstance(raw, Mapping):
        return dict(raw)
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                return parsed
        except (ValueError, TypeError):
            return {}
    return {}


def parse_recent_categories(raw: Any) -> list[str]:
    """Parse `recent_categories_json` into a list of up to 4 canonical category tokens."""
    if isinstance(raw, list):
        items = raw
    elif isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
            items = parsed if isinstance(parsed, list) else []
        except (ValueError, TypeError):
            items = []
    else:
        items = []
    return [str(x).strip().lower() for x in items if str(x or "").strip()][-4:]


def count_category_staleness(recent_categories: Sequence[str], category: str) -> int:
    """Count occurrences of `category` in the last 3 turns (`friendly` exempt until k >= 2)."""
    cat = _canon_social_category(category)
    if cat in _NON_STALENESS_CATEGORIES:
        return 0
    window = [str(x).strip().lower() for x in recent_categories][-3:]
    raw_k = sum(1 for item in window if item == cat)
    if cat == "friendly" and raw_k == 1:
        return 0
    return raw_k


def _resolve_taper_mult(daily_earned: int, *, is_on_date: bool) -> float:
    earned = max(0, int(daily_earned or 0))
    brackets = DATE_TAPER_BRACKETS if is_on_date else STANDARD_TAPER_BRACKETS
    for upper, mult in brackets:
        if upper is None or earned <= upper:
            return mult
    return 0.15


def _evaluate_milestone_gates(
    session_id: int,
    npc_name: str,
    *,
    is_confession: bool = False,
    milestone_ctx: Mapping[str, Any] | None = None,
) -> tuple[bool, bool]:
    """Evaluate Gate 1 (150: Close Friend/Dating) and Gate 2 (200: Confidant/Devoted Lovers)."""
    comp_row: dict[str, Any] = {}
    if session_id and npc_name:
        try:
            comp_row = db.get_npc_social_composure(session_id, npc_name) or {}
        except Exception:
            comp_row = {}
    flags = _parse_json_dict(comp_row.get("milestone_flags_json"))
    m_ctx = dict(milestone_ctx or {})

    raw_days = m_ctx.get("distinct_days_met")
    if raw_days is None:
        raw_days = comp_row.get("distinct_days_met")
    distinct_days = int(raw_days or 0)

    track = str(m_ctx.get("track") or m_ctx.get("relationship_track") or "").strip().lower()
    is_romantic = bool(track == "romantic" or m_ctx.get("is_romantic") or is_confession)
    shared_intimate = int(m_ctx.get("shared_intimate_count") or 0)

    completed_date = bool(m_ctx.get("completed_date") or flags.get("completed_date"))
    completed_date_after_confession = bool(
        m_ctx.get("completed_date_after_confession") or flags.get("completed_date_after_confession")
    )
    completed_npc_quest = bool(m_ctx.get("completed_npc_quest") or flags.get("completed_npc_quest"))
    completed_story_quest = bool(m_ctx.get("completed_story_quest") or flags.get("completed_story_quest"))
    recruited_party = bool(m_ctx.get("recruited_party") or flags.get("recruited_party"))

    raw_gifts = m_ctx.get("gifts_given")
    if raw_gifts is None:
        raw_gifts = flags.get("gifts_given")
    gifts_given = int(raw_gifts or 0)

    if session_id and npc_name and not completed_date:
        try:
            appts = db.get_phone_appointments(session_id, status="completed") or []
            nid = db.canon_social_npc_id(npc_name)
            for ap in appts:
                if not isinstance(ap, Mapping):
                    continue
                ap_nid = db.canon_social_npc_id(str(ap.get("npc_id") or ap.get("npc_name") or ""))
                if ap_nid and ap_nid == nid:
                    completed_date = True
                    break
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            pass

    gate1_met = bool(
        completed_date
        or is_romantic
        or completed_npc_quest
        or completed_story_quest
        or recruited_party
        or distinct_days >= 3
    )
    gate2_met = bool(
        (is_romantic and (shared_intimate >= 1 or completed_date_after_confession))
        or completed_story_quest
        or (distinct_days >= 6 and (gifts_given >= 1 or completed_date))
    )
    return gate1_met, gate2_met


def resolve_schedule_block(
    current_minute: int,
    current_day: int = 1,
    scenario: str = "fantasy",
) -> str:
    safe_min = int(current_minute or 0) % 1440
    try:
        return str(
            get_detailed_npc_time_phase(
                safe_min,
                current_day=int(current_day or 1),
                scen_key=str(scenario or "fantasy"),
            )
        )
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        return str(get_time_block_key(safe_min))


def next_schedule_boundary_minute(current_minute: int) -> tuple[int, int]:
    """Returns (day_offset, boundary_minute) for the next daily block boundary."""
    safe_min = int(current_minute or 0) % 1440
    for b_min, _ in BLOCK_BOUNDARIES:
        if int(b_min) > safe_min:
            return 0, int(b_min)
    return 1, 420


def derive_mood_and_dc_mod(
    current_composure: int,
    max_composure: int = DEFAULT_MAX_COMPOSURE,
    composure_state: str = "composed",
    clear_the_air_required: bool = False,
) -> tuple[str, int]:
    st = str(composure_state or "composed").strip().lower()
    if clear_the_air_required:
        return "Upset", 2
    if st == "cold_shoulder":
        return "Upset", 3
    if st == "walked_away":
        return "Upset", 2
    if st == "focus_on_road":
        return "Drained", 2
    if st == "warm_wrapup":
        return "Drained", 1

    max_c = max(1, int(max_composure or DEFAULT_MAX_COMPOSURE))
    cur_c = max(0, min(max_c, int(current_composure)))
    pct = (cur_c * 100) // max_c
    if pct <= 25:
        return "Drained", 2
    if pct <= 55:
        return "Guarded", 1
    return "Engaged", 0


def derive_energy_band_and_vibe(
    current_energy: int,
    max_energy: int,
    vibe_score: int,
    composure_state: str,
    clear_the_air_required: bool = False,
) -> dict[str, Any]:
    """Compute qualitative Energy band, percentage, Vibe tier, and general DC modifier."""
    max_c = max(1, int(max_energy or DEFAULT_MAX_COMPOSURE))
    cur_c = max(0, min(max_c, int(current_energy if current_energy is not None else max_c)))
    energy_pct = (cur_c * 100) // max_c
    if energy_pct >= 75:
        energy_band = "Lively"
    elif energy_pct >= 45:
        energy_band = "Engaged"
    elif energy_pct >= 15:
        energy_band = "Winding Down"
    else:
        energy_band = "Drained"

    v_score = max(VIBE_MIN, min(VIBE_MAX, int(vibe_score or 0)))
    vibe_tier = _derive_vibe_tier(v_score)

    st = str(composure_state or "composed").strip().lower()
    if clear_the_air_required:
        dc_mod = 2
    elif st == "cold_shoulder":
        dc_mod = 3
    elif st in ("walked_away", "focus_on_road"):
        dc_mod = 2
    elif vibe_tier == "awkward":
        dc_mod = 1
    elif vibe_tier == "clicking":
        dc_mod = -1
    else:
        dc_mod = 0

    return {
        "energy_band": energy_band,
        "energy_pct": energy_pct,
        "vibe_score": v_score,
        "vibe_tier": vibe_tier,
        "dc_mod": dc_mod,
    }


def is_composure_locked_out(
    comp_row: dict[str, Any] | None,
    current_day: int,
    current_minute: int,
) -> bool:
    if not comp_row:
        return False
    lock_day = int(comp_row.get("lockout_until_day") or 0)
    lock_min = int(comp_row.get("lockout_until_minute") or 0)
    if lock_day <= 0:
        return False
    cur_d = int(current_day or 1)
    cur_m = int(current_minute or 0)
    return (cur_d < lock_day) or (cur_d == lock_day and cur_m < lock_min)


def _compute_hangout_start_vibe(
    *,
    clear_req: bool,
    relationship_score: int,
    is_on_date: bool,
    ambient_vibe_lift: int,
) -> int:
    if clear_req or int(relationship_score or 0) < 0:
        base_v = -3
    elif is_on_date or int(relationship_score or 0) >= GATE_1_SCORE:
        base_v = 2
    else:
        base_v = 0
    return max(VIBE_MIN, min(VIBE_MAX, base_v + int(ambient_vibe_lift or 0)))


def _set_pending_hangout_vibe(raw_drive_json: Any, pending: bool) -> str:
    data = _parse_json_dict(raw_drive_json)
    if pending:
        data["pending_hangout_vibe"] = True
    else:
        data.pop("pending_hangout_vibe", None)
    return json.dumps(data, sort_keys=True)


def _has_pending_hangout_vibe(raw_drive_json: Any) -> bool:
    return bool(_parse_json_dict(raw_drive_json).get("pending_hangout_vibe"))


def sync_and_get_composure(
    session_id: int,
    npc_name: str,
    *,
    current_day: int = 1,
    current_minute: int = 480,
    scenario: str = "fantasy",
    max_composure: int = DEFAULT_MAX_COMPOSURE,
    social_energy_bonus: int = 0,
    is_on_date: bool = False,
    ambient_vibe_lift: int = 0,
    relationship_score: int = 0,
    apply_hangout_start_vibe: bool = False,
    turn_updated: int = 0,
    persist_db: bool = True,
) -> dict[str, Any]:
    """Reads NPC Social Energy and applies deterministic block (+50%) or overnight (100%) recovery."""
    cur_d = int(current_day or 1)
    cur_m = int(current_minute or 0) % 1440
    cur_block = resolve_schedule_block(cur_m, current_day=cur_d, scenario=scenario)
    max_composure = max(1, int(max_composure or DEFAULT_MAX_COMPOSURE)) + max(0, int(social_energy_bonus or 0))
    existing = db.get_npc_social_composure(session_id, npc_name)

    if not existing:
        start_vibe = (
            _compute_hangout_start_vibe(
                clear_req=False,
                relationship_score=relationship_score,
                is_on_date=is_on_date,
                ambient_vibe_lift=ambient_vibe_lift,
            )
            if apply_hangout_start_vibe
            else 0
        )
        start_tier = _derive_vibe_tier(start_vibe)
        start_band = derive_energy_band_and_vibe(
            max_composure, max_composure, start_vibe, "composed", clear_the_air_required=False
        )
        drive_json = _set_pending_hangout_vibe("{}", not apply_hangout_start_vibe)
        if not persist_db:
            return {
                "session_id": session_id,
                "npc_id": str(npc_name or "").strip().lower(),
                "current_composure": max_composure,
                "max_composure": max_composure,
                "composure_state": "composed",
                "mood": "Engaged",
                "mood_dc_mod": start_band["dc_mod"],
                "last_schedule_block": cur_block,
                "last_interaction_day": cur_d,
                "last_interaction_minute": cur_m,
                "lockout_until_day": 0,
                "lockout_until_minute": 0,
                "clear_the_air_required": 0,
                "clear_the_air_reason": "",
                "drive_state_json": drive_json,
                "vibe_score": start_vibe,
                "vibe_tier": start_tier,
                "recent_categories_json": "[]",
                "second_wind_used_day": 0,
                "distinct_days_met": 1,
                "last_counted_day": cur_d,
                "milestone_flags_json": "{}",
                "turn_updated": turn_updated,
                "is_new_hangout": True,
            }
        saved = db.upsert_npc_social_composure(
            session_id,
            npc_name,
            current_composure=max_composure,
            max_composure=max_composure,
            composure_state="composed",
            mood="Engaged",
            mood_dc_mod=start_band["dc_mod"],
            last_schedule_block=cur_block,
            last_interaction_day=cur_d,
            last_interaction_minute=cur_m,
            lockout_until_day=0,
            lockout_until_minute=0,
            clear_the_air_required=0,
            clear_the_air_reason="",
            drive_state_json=drive_json,
            vibe_score=start_vibe,
            vibe_tier=start_tier,
            recent_categories_json="[]",
            distinct_days_met=1,
            last_counted_day=cur_d,
            turn_updated=turn_updated,
        )
        out_new = dict(saved)
        out_new["is_new_hangout"] = True
        return out_new

    raw_existing_max = max(1, int(existing.get("max_composure") or max_composure))
    max_c = (
        max(raw_existing_max, max_composure)
        if int(social_energy_bonus or 0) > 0
        else raw_existing_max
    )
    cur_c = max(
        0,
        min(
            max_c,
            int(existing.get("current_composure") if existing.get("current_composure") is not None else max_c),
        ),
    )
    last_d = int(existing.get("last_interaction_day") or cur_d)
    last_m = int(existing.get("last_interaction_minute") or 0)
    last_block = str(existing.get("last_schedule_block") or cur_block)
    state = str(existing.get("composure_state") or "composed")
    clear_req = bool(existing.get("clear_the_air_required"))
    clear_reason = str(existing.get("clear_the_air_reason") or "")
    lock_day = int(existing.get("lockout_until_day") or 0)
    lock_min = int(existing.get("lockout_until_minute") or 0)
    vibe_score = max(VIBE_MIN, min(VIBE_MAX, int(existing.get("vibe_score") or 0)))
    vibe_tier = _derive_vibe_tier(vibe_score)
    recent_json = str(existing.get("recent_categories_json") or "[]")
    drive_json = str(existing.get("drive_state_json") or "{}")
    eff_last_d = last_d
    eff_last_m = last_m
    eff_last_block = last_block

    locked = is_composure_locked_out(existing, cur_d, cur_m)
    changed = max_c > raw_existing_max
    is_new_hangout = _has_pending_hangout_vibe(drive_json) and not locked

    if cur_d > last_d:
        if not locked:
            cur_c = max_c
            state = "composed"
            lock_day = 0
            lock_min = 0
            recent_json = "[]"
            vibe_score = -3 if clear_req else 0
            vibe_tier = _derive_vibe_tier(vibe_score)
            eff_last_d = cur_d
            eff_last_m = cur_m
            eff_last_block = cur_block
            is_new_hangout = True
            changed = True
    elif cur_d == last_d and cur_block != last_block and cur_m > last_m:
        if not locked:
            cur_c = min(max_c, cur_c + (max_c // 2))
            lock_day = 0
            lock_min = 0
            recent_json = "[]"
            state = "strained" if cur_c <= (max_c // 2) else "composed"
            vibe_score = -3 if clear_req else int(vibe_score / 2)
            vibe_tier = _derive_vibe_tier(vibe_score)
            eff_last_d = cur_d
            eff_last_m = cur_m
            eff_last_block = cur_block
            is_new_hangout = True
            changed = True
    elif not locked:
        eff_last_d = cur_d
        eff_last_m = cur_m
        eff_last_block = cur_block

    if is_new_hangout:
        if apply_hangout_start_vibe:
            vibe_score = _compute_hangout_start_vibe(
                clear_req=clear_req,
                relationship_score=relationship_score,
                is_on_date=is_on_date,
                ambient_vibe_lift=ambient_vibe_lift,
            )
            vibe_tier = _derive_vibe_tier(vibe_score)
            if _has_pending_hangout_vibe(drive_json):
                drive_json = _set_pending_hangout_vibe(drive_json, False)
            changed = True
        elif not _has_pending_hangout_vibe(drive_json):
            drive_json = _set_pending_hangout_vibe(drive_json, True)
            changed = True

    mood, _legacy_dc_mod = derive_mood_and_dc_mod(cur_c, max_c, state, clear_the_air_required=clear_req)
    band_info = derive_energy_band_and_vibe(cur_c, max_c, vibe_score, state, clear_the_air_required=clear_req)
    dc_mod = band_info["dc_mod"]
    if (
        changed
        or mood != existing.get("mood")
        or int(existing.get("mood_dc_mod") or 0) != dc_mod
        or vibe_tier != str(existing.get("vibe_tier") or "")
    ):
        if not persist_db:
            snap = dict(existing)
            snap.update(
                {
                    "current_composure": cur_c,
                    "max_composure": max_c,
                    "composure_state": state,
                    "mood": mood,
                    "mood_dc_mod": dc_mod,
                    "last_schedule_block": eff_last_block,
                    "last_interaction_day": eff_last_d,
                    "last_interaction_minute": eff_last_m,
                    "lockout_until_day": lock_day,
                    "lockout_until_minute": lock_min,
                    "clear_the_air_required": 1 if clear_req else 0,
                    "clear_the_air_reason": clear_reason,
                    "drive_state_json": drive_json,
                    "vibe_score": vibe_score,
                    "vibe_tier": vibe_tier,
                    "recent_categories_json": recent_json,
                    "turn_updated": int(turn_updated or existing.get("turn_updated") or 0),
                    "is_new_hangout": is_new_hangout,
                }
            )
            return snap
        saved = db.upsert_npc_social_composure(
            session_id,
            npc_name,
            current_composure=cur_c,
            max_composure=max_c,
            composure_state=state,
            mood=mood,
            mood_dc_mod=dc_mod,
            last_schedule_block=eff_last_block,
            last_interaction_day=eff_last_d,
            last_interaction_minute=eff_last_m,
            lockout_until_day=lock_day,
            lockout_until_minute=lock_min,
            clear_the_air_required=1 if clear_req else 0,
            clear_the_air_reason=clear_reason,
            drive_state_json=drive_json,
            vibe_score=vibe_score,
            vibe_tier=vibe_tier,
            recent_categories_json=recent_json,
            turn_updated=int(turn_updated or existing.get("turn_updated") or 0),
        )
        out_saved = dict(saved)
        out_saved["is_new_hangout"] = is_new_hangout
        return out_saved
    out_ex = dict(existing)
    out_ex["is_new_hangout"] = is_new_hangout
    return out_ex


def compute_social_energy_drain(
    *,
    outcome_tier: str,
    category: str,
    profile: NpcSocialProfile,
    vibe_tier: str = "casual",
    staleness_count: int = 0,
    topic_alignment: str = "neutral",
    stance_delta: int = 0,
    is_common_ground: bool = False,
    is_steered_reply: bool = False,
    privacy_drain_mult: float = 1.0,
    ambient_weather_mult: float = 1.0,
    social_drain_mult: float = 1.0,
    banter_social_energy_mult: float = 1.0,
    is_dm: bool = False,
    is_exempt: bool = False,
    is_magic_backfire: bool = False,
    is_cha_cushion: bool = False,
    is_free_hostile: bool = False,
    is_disliked_gift: bool = False,
) -> dict[str, Any]:
    """Compute dynamic Social Energy drain per Spec §3.2 in deterministic order."""
    if is_exempt:
        return {
            "drain": 0,
            "is_spark_zero": False,
            "is_stale": False,
            "affinity_stale_mult": 1.0,
        }

    cat = _canon_social_category(category)
    tier = str(outcome_tier or "").strip().lower()
    is_crit_success = tier in ("crit_success", "critical_success")
    is_success = tier in ("success", "partial_success", "mixed_success")
    is_fail = tier in ("fail", "failure")
    is_crit_fail = tier in ("crit_fail", "critical_failure")
    is_free = not (is_crit_success or is_success or is_fail or is_crit_fail)

    if is_magic_backfire:
        base = 60.0
    elif is_disliked_gift:
        return {
            "drain": 25,
            "is_spark_zero": False,
            "is_stale": False,
            "affinity_stale_mult": 1.0,
        }
    elif is_crit_success:
        base = 4.0
    elif is_success:
        base = 12.0
    elif is_fail:
        base = 20.0 if is_cha_cushion else 24.0
    elif is_crit_fail:
        base = 42.0
    elif is_free_hostile:
        base = 26.0
    else:
        base = 10.0

    k = max(0, int(staleness_count or 0))
    t_align = str(topic_alignment or "neutral").strip().lower()
    is_liked = t_align in ("liked", "like", "hobby")
    is_disliked = t_align in ("disliked", "dislike")

    # One-shot "caught a spark" on fresh crit_success matching liked topic/hobby or steered pass.
    if (
        not is_magic_backfire
        and not is_disliked_gift
        and is_crit_success
        and k == 0
        and (is_liked or is_steered_reply)
    ):
        return {
            "drain": 0,
            "is_spark_zero": True,
            "is_stale": False,
            "affinity_stale_mult": 1.0,
        }

    val = base
    if is_liked and not is_disliked_gift and (is_crit_success or is_success or is_free) and not is_free_hostile:
        val *= 0.50
    elif is_disliked and not is_disliked_gift:
        val *= 1.85 if (is_fail or is_crit_fail) else 1.65

    val = max(0.0, val + float(stance_delta or 0))

    raw_trait_mult = float((profile.category_drain_mults or {}).get(cat, 1.0) or 1.0)
    val *= max(0.65, min(1.55, raw_trait_mult))

    is_stale = False
    aff_stale_mult = 1.0
    if k == 1:
        val *= 1.40
    elif k >= 2:
        val *= 2.00
        is_stale = True
        aff_stale_mult = 0.6

    val *= max(0.5, float(ambient_weather_mult if ambient_weather_mult is not None else 1.0))

    v_tier = str(vibe_tier or "casual").strip().lower()
    vibe_mult = {"clicking": 0.80, "warm": 0.90, "casual": 1.00, "awkward": 1.30}.get(v_tier, 1.00)
    val *= vibe_mult

    if is_common_ground:
        val *= 0.80
    if is_steered_reply:
        val *= 0.65

    val *= max(0.5, float(privacy_drain_mult if privacy_drain_mult is not None else 1.0))
    val *= max(0.5, min(1.0, float(social_drain_mult if social_drain_mult is not None else 1.0)))
    if cat in ("funny", "humor", "humor_banter"):
        val *= max(0.5, min(1.0, float(banter_social_energy_mult if banter_social_energy_mult is not None else 1.0)))

    if is_dm:
        dm_mult = max(0.65, min(1.25, float(profile.dm_drain_mult or 1.0)))
        val *= 0.60 * dm_mult

    drain = int(round(val))
    if k >= 2:
        drain = max(12, drain)
    elif k == 1:
        drain = max(6, drain)
    else:
        drain = max(2, drain)

    return {
        "drain": drain,
        "is_spark_zero": False,
        "is_stale": is_stale,
        "affinity_stale_mult": aff_stale_mult,
    }


def apply_social_energy_and_vibe_turn(
    session_id: int,
    npc_name: str,
    *,
    drain: int,
    vibe_delta: int,
    category: str,
    profile: NpcSocialProfile,
    current_day: int,
    current_minute: int,
    scenario: str,
    outcome_tier: str,
    is_quest_stationed_here: bool = False,
    is_party_member: bool = False,
    is_duty_or_non_contact: bool = False,
    cannot_walk_away: bool = False,
    harsh_rebuke: bool = False,
    is_romantic_continuity: bool = False,
    is_free_hostile: bool = False,
    is_on_date: bool = False,
    ambient_vibe_lift: int = 0,
    relationship_score: int = 0,
    is_new_hangout: bool | None = None,
    social_energy_bonus: int = 0,
    turn_updated: int = 0,
) -> dict[str, Any]:
    """Persist one turn's Social Energy drain, Vibe shift, staleness history, and zero-energy exit state."""
    cur_d = max(1, int(current_day or 1))
    cur_m = int(current_minute or 0) % 1440
    cur_block = resolve_schedule_block(cur_m, current_day=cur_d, scenario=scenario)
    max_c = max(55, min(165, int(profile.max_social_energy or DEFAULT_MAX_COMPOSURE))) + max(0, int(social_energy_bonus or 0))
    existing = db.get_npc_social_composure(session_id, npc_name)

    clear_req = bool((existing or {}).get("clear_the_air_required"))
    clear_reason = str((existing or {}).get("clear_the_air_reason") or "")
    lock_day = int((existing or {}).get("lockout_until_day") or 0)
    lock_min = int((existing or {}).get("lockout_until_minute") or 0)
    prev_state = str((existing or {}).get("composure_state") or "composed")
    prev_vibe = max(VIBE_MIN, min(VIBE_MAX, int((existing or {}).get("vibe_score") or 0)))
    recent_cats = parse_recent_categories((existing or {}).get("recent_categories_json"))
    drive_json = str((existing or {}).get("drive_state_json") or "{}")
    distinct_days_met = int(
        (existing or {}).get("distinct_days_met")
        if (existing and existing.get("distinct_days_met") is not None)
        else 0
    )
    last_counted_day = int((existing or {}).get("last_counted_day") or 0)
    eff_last_d = cur_d
    eff_last_m = cur_m
    eff_last_block = cur_block
    detected_new_hangout = False

    if not existing:
        cur_c = max_c
        prev_state = "composed"
        detected_new_hangout = True
        distinct_days_met = 1
        last_counted_day = cur_d
    else:
        old_max = max(1, int(existing.get("max_composure") or max_c))
        raw_cur = existing.get("current_composure")
        cur_c = max(0, min(max_c, int(raw_cur if raw_cur is not None else old_max)))
        last_d = int(existing.get("last_interaction_day") or cur_d)
        last_m = int(existing.get("last_interaction_minute") or 0)
        last_block = str(existing.get("last_schedule_block") or cur_block)
        locked = is_composure_locked_out(existing, cur_d, cur_m)

        if cur_d > last_d:
            if not locked:
                detected_new_hangout = True
                recent_cats = []
                cur_c = max_c
                prev_state = "composed"
                lock_day = 0
                lock_min = 0
            else:
                eff_last_d = last_d
                eff_last_m = last_m
                eff_last_block = last_block
        elif cur_d == last_d and cur_block != last_block and cur_m > last_m:
            if not locked:
                detected_new_hangout = True
                recent_cats = []
                cur_c = min(max_c, cur_c + (max_c // 2))
                prev_state = "strained" if cur_c <= (max_c // 2) else "composed"
                lock_day = 0
                lock_min = 0
            else:
                eff_last_d = last_d
                eff_last_m = last_m
                eff_last_block = last_block
        elif _has_pending_hangout_vibe(drive_json) and not locked:
            detected_new_hangout = True

        if cur_d > last_counted_day:
            distinct_days_met = max(1, distinct_days_met + 1)
            last_counted_day = cur_d
        elif distinct_days_met <= 0:
            distinct_days_met = 1
            last_counted_day = cur_d

    eff_new_hangout = detected_new_hangout if is_new_hangout is None else bool(is_new_hangout)
    if eff_new_hangout:
        prev_vibe = _compute_hangout_start_vibe(
            clear_req=clear_req,
            relationship_score=relationship_score,
            is_on_date=is_on_date,
            ambient_vibe_lift=ambient_vibe_lift,
        )
    if _has_pending_hangout_vibe(drive_json):
        drive_json = _set_pending_hangout_vibe(drive_json, False)

    new_c = max(0, min(max_c, cur_c - max(0, int(drain or 0))))
    new_vibe = max(VIBE_MIN, min(VIBE_MAX, prev_vibe + int(vibe_delta or 0)))
    new_vibe_tier = _derive_vibe_tier(new_vibe)

    cat_c = _canon_social_category(category)
    if cat_c not in _NON_STALENESS_CATEGORIES:
        recent_cats = (recent_cats + [cat_c])[-4:]

    tier = str(outcome_tier or "").strip().lower()
    is_crit_fail = tier in ("crit_fail", "critical_failure")
    is_fail = tier in ("fail", "failure")
    is_bad_exit = bool(new_vibe_tier == "awkward" or is_crit_fail or harsh_rebuke or is_free_hostile)

    if new_c <= 0:
        if (
            is_romantic_continuity
            and prev_state == "warm_wrapup"
            and not is_crit_fail
            and not harsh_rebuke
            and not is_free_hostile
            and not (is_fail and new_vibe_tier == "awkward")
        ):
            new_state = "warm_wrapup"
        elif not is_bad_exit:
            new_state = "warm_wrapup"
            d_off, b_min = next_schedule_boundary_minute(cur_m)
            lock_day = cur_d + d_off
            lock_min = b_min
        else:
            if is_crit_fail or harsh_rebuke:
                lock_day = cur_d + 1
                lock_min = 420
                clear_req = True
                clear_reason = clear_reason or ("harsh_rebuke" if harsh_rebuke else "crit_fail_walkaway")
            else:
                d_off, b_min = next_schedule_boundary_minute(cur_m)
                lock_day = cur_d + d_off
                lock_min = b_min

            if cannot_walk_away or is_quest_stationed_here or is_duty_or_non_contact:
                new_state = "cold_shoulder"
            elif is_party_member:
                new_state = "focus_on_road"
            else:
                new_state = "walked_away"
    else:
        new_state = "strained" if new_c <= (max_c // 2) else "composed"

    mood, _legacy_dc_mod = derive_mood_and_dc_mod(
        new_c, max_c, new_state, clear_the_air_required=clear_req
    )
    band_info = derive_energy_band_and_vibe(
        new_c, max_c, new_vibe, new_state, clear_the_air_required=clear_req
    )
    row = db.upsert_npc_social_composure(
        session_id,
        npc_name,
        current_composure=new_c,
        max_composure=max_c,
        composure_state=new_state,
        mood=mood,
        mood_dc_mod=band_info["dc_mod"],
        last_schedule_block=eff_last_block,
        last_interaction_day=eff_last_d,
        last_interaction_minute=eff_last_m,
        lockout_until_day=lock_day,
        lockout_until_minute=lock_min,
        clear_the_air_required=1 if clear_req else 0,
        clear_the_air_reason=clear_reason,
        drive_state_json=drive_json,
        vibe_score=new_vibe,
        vibe_tier=new_vibe_tier,
        recent_categories_json=json.dumps(recent_cats),
        distinct_days_met=distinct_days_met,
        last_counted_day=last_counted_day,
        turn_updated=int(turn_updated or (existing or {}).get("turn_updated") or 0),
    )
    out = dict(row)
    out["energy_band"] = band_info["energy_band"]
    out["energy_pct"] = band_info["energy_pct"]
    out["vibe_dc_mod"] = band_info["dc_mod"]
    return out


def grant_second_wind(
    session_id: int,
    npc_name: str,
    *,
    current_day: int,
    current_minute: int,
    scenario: str,
    turn_updated: int = 0,
) -> dict[str, Any]:
    """Once per NPC per day, restore +35% Social Energy and clear warm_wrapup/staleness."""
    cur_d = max(1, int(current_day or 1))
    cur_m = int(current_minute or 0) % 1440
    cur_block = resolve_schedule_block(cur_m, current_day=cur_d, scenario=scenario)
    existing = sync_and_get_composure(
        session_id,
        npc_name,
        current_day=cur_d,
        current_minute=cur_m,
        scenario=scenario,
        turn_updated=turn_updated,
    )
    if int(existing.get("second_wind_used_day") or 0) == cur_d:
        return {
            "granted": False,
            "reason": "already_used_today",
            "restored": 0,
            "state": existing,
        }

    prev_state = str(existing.get("composure_state") or "composed")
    v_tier = str(existing.get("vibe_tier") or _derive_vibe_tier(int(existing.get("vibe_score") or 0))).lower()
    if (
        v_tier == "awkward"
        or prev_state in ("walked_away", "cold_shoulder", "focus_on_road")
        or bool(existing.get("clear_the_air_required"))
    ):
        return {
            "granted": False,
            "reason": "awkward_or_locked",
            "restored": 0,
            "state": existing,
        }

    max_c = max(1, int(existing.get("max_composure") or DEFAULT_MAX_COMPOSURE))
    raw_cur = existing.get("current_composure")
    prev_c = max(0, min(max_c, int(raw_cur if raw_cur is not None else max_c)))
    restore_amt = max(1, round(max_c * 0.35))
    new_c = min(max_c, prev_c + restore_amt)
    actual_restored = new_c - prev_c

    new_state = "strained" if new_c <= (max_c // 2) else "composed"
    lock_day = 0 if prev_state == "warm_wrapup" else int(existing.get("lockout_until_day") or 0)
    lock_min = 0 if prev_state == "warm_wrapup" else int(existing.get("lockout_until_minute") or 0)
    vibe_score = max(VIBE_MIN, min(VIBE_MAX, int(existing.get("vibe_score") or 0)))
    mood, _legacy_dc_mod = derive_mood_and_dc_mod(new_c, max_c, new_state, clear_the_air_required=False)
    band_info = derive_energy_band_and_vibe(new_c, max_c, vibe_score, new_state, clear_the_air_required=False)
    updated = db.upsert_npc_social_composure(
        session_id,
        npc_name,
        current_composure=new_c,
        max_composure=max_c,
        composure_state=new_state,
        mood=mood,
        mood_dc_mod=band_info["dc_mod"],
        last_schedule_block=cur_block,
        last_interaction_day=cur_d,
        last_interaction_minute=cur_m,
        lockout_until_day=lock_day,
        lockout_until_minute=lock_min,
        vibe_score=vibe_score,
        vibe_tier=_derive_vibe_tier(vibe_score),
        recent_categories_json="[]",
        second_wind_used_day=cur_d,
        turn_updated=int(turn_updated or existing.get("turn_updated") or 0),
    )
    out_state = dict(updated)
    out_state["energy_band"] = band_info["energy_band"]
    out_state["energy_pct"] = band_info["energy_pct"]
    out_state["vibe_dc_mod"] = band_info["dc_mod"]
    return {
        "granted": True,
        "reason": "second_wind",
        "restored": actual_restored,
        "current_composure": new_c,
        "max_composure": max_c,
        "state": out_state,
    }


def compute_turn_composure_delta(
    outcome_tier: str,
    *,
    category: str = "",
    stat: str = "",
    is_bold_or_prying: bool = False,
    is_magic_backfire: bool = False,
) -> int:
    tier = str(outcome_tier or "").strip().lower()
    cat = str(category or "").strip().lower()
    st = str(stat or "").strip().upper()

    if is_magic_backfire:
        return -65
    if tier in ("crit_success", "critical_success"):
        return -10
    if tier in ("success", "partial_success", "mixed_success"):
        return -20 if (is_bold_or_prying or cat in ("flirt_chemistry", "friction_rivalry")) else -15
    if tier in ("crit_fail", "critical_failure"):
        return -50
    if tier in ("fail", "failure"):
        return -20 if st == "CHA" else -28
    return -12


def apply_composure_delta(
    session_id: int,
    npc_name: str,
    *,
    delta: int,
    current_day: int = 1,
    current_minute: int = 480,
    scenario: str = "fantasy",
    outcome_tier: str = "",
    is_quest_stationed_here: bool = False,
    is_party_member: bool = False,
    cannot_walk_away: bool = False,
    turn_updated: int = 0,
) -> dict[str, Any]:
    synced = sync_and_get_composure(
        session_id,
        npc_name,
        current_day=current_day,
        current_minute=current_minute,
        scenario=scenario,
        turn_updated=turn_updated,
    )
    max_c = max(1, int(synced.get("max_composure") or DEFAULT_MAX_COMPOSURE))
    prev_c = int(synced.get("current_composure") if synced.get("current_composure") is not None else max_c)
    new_c = max(0, min(max_c, prev_c + int(delta)))

    cur_d = int(current_day or 1)
    cur_m = int(current_minute or 0) % 1440
    cur_block = resolve_schedule_block(cur_m, current_day=cur_d, scenario=scenario)
    tier = str(outcome_tier or "").strip().lower()

    clear_req = bool(synced.get("clear_the_air_required"))
    clear_reason = str(synced.get("clear_the_air_reason") or "")
    lock_day = int(synced.get("lockout_until_day") or 0)
    lock_min = int(synced.get("lockout_until_minute") or 0)

    if new_c <= 0:
        if cannot_walk_away:
            new_state = "cold_shoulder"
        else:
            if tier in ("crit_fail", "critical_failure"):
                lock_day = cur_d + 1
                lock_min = 420
                clear_req = True
                clear_reason = clear_reason or "crit_fail_walkaway"
            else:
                d_off, b_min = next_schedule_boundary_minute(cur_m)
                lock_day = cur_d + d_off
                lock_min = b_min

            if is_quest_stationed_here:
                new_state = "cold_shoulder"
            elif is_party_member:
                new_state = "focus_on_road"
            else:
                new_state = "walked_away"
    else:
        new_state = "strained" if new_c <= (max_c // 2) else "composed"

    mood, dc_mod = derive_mood_and_dc_mod(new_c, max_c, new_state, clear_the_air_required=clear_req)
    return db.upsert_npc_social_composure(
        session_id,
        npc_name,
        current_composure=new_c,
        max_composure=max_c,
        composure_state=new_state,
        mood=mood,
        mood_dc_mod=dc_mod,
        last_schedule_block=cur_block,
        last_interaction_day=cur_d,
        last_interaction_minute=cur_m,
        lockout_until_day=lock_day,
        lockout_until_minute=lock_min,
        clear_the_air_required=1 if clear_req else 0,
        clear_the_air_reason=clear_reason,
        turn_updated=int(turn_updated or synced.get("turn_updated") or 0),
    )


def apply_soft_daily_affinity_taper(
    session_id: int,
    character_id: int,
    npc_name: str,
    *,
    raw_delta: int,
    current_score: int,
    current_day: int = 1,
    is_on_date: bool = False,
    is_gift: bool = False,
    is_confession: bool = False,
    milestone_ctx: Mapping[str, Any] | None = None,
    turn_updated: int = 0,
) -> dict[str, Any]:
    """Apply soft diminishing returns (100%/65%/35%/15%, floor +1) plus Gate 1 (150) & Gate 2 (200)."""
    cur_d = int(current_day or 1)
    cid = int(character_id or 0)
    existing = db.get_character_social_daily(session_id, cid, npc_name, current_day=cur_d)

    eff_on_date = bool(is_on_date or (existing and existing.get("is_on_date")))
    daily_cap = DAILY_DIGESTION_CAP_DATE if eff_on_date else DAILY_DIGESTION_CAP_STANDARD
    earned = int((existing or {}).get("daily_affinity_earned") or 0)
    gift_used = bool((existing or {}).get("gift_given_today"))
    conf_used = bool((existing or {}).get("confession_given_today"))

    r_val = int(raw_delta or 0)
    if r_val <= 0:
        db.upsert_character_social_daily(
            session_id,
            cid,
            npc_name,
            current_day=cur_d,
            daily_affinity_earned=earned,
            is_on_date=eff_on_date,
            gift_given_today=gift_used,
            confession_given_today=conf_used,
            turn_updated=int(turn_updated or (existing or {}).get("turn_updated") or 0),
        )
        return {
            "applied_delta": r_val,
            "capped": False,
            "tapered": False,
            "taper_mult": 1.0,
            "pierced": False,
            "milestone_gate": None,
            "daily_earned": earned,
            "daily_cap": daily_cap,
        }

    pierces_taper = bool(is_confession) or (bool(is_gift) and not gift_used)
    new_gift_used = gift_used or bool(is_gift)
    new_conf_used = conf_used or bool(is_confession)

    if pierces_taper:
        taper_mult = 1.0
        tapered = False
        applied = r_val
    else:
        taper_mult = _resolve_taper_mult(earned, is_on_date=eff_on_date)
        tapered = taper_mult < 1.0
        applied = max(1, round(r_val * taper_mult))

    milestone_gate: str | None = None
    cur_s = int(current_score or 0)
    if applied > 0 and (cur_s + applied >= GATE_1_SCORE):
        gate1_met, gate2_met = _evaluate_milestone_gates(
            session_id,
            npc_name,
            is_confession=bool(is_confession),
            milestone_ctx=milestone_ctx,
        )
        if cur_s < GATE_1_SCORE and (cur_s + applied) >= GATE_1_SCORE and not gate1_met:
            applied = max(0, (GATE_1_SCORE - 1) - cur_s)
            milestone_gate = "milestone_gate_close_friend"
        elif cur_s < GATE_2_SCORE and (cur_s + applied) >= GATE_2_SCORE and not gate2_met:
            applied = max(0, (GATE_2_SCORE - 1) - cur_s)
            milestone_gate = "milestone_gate_confidant"

    new_earned = earned if pierces_taper else (earned + applied)
    db.upsert_character_social_daily(
        session_id,
        cid,
        npc_name,
        current_day=cur_d,
        daily_affinity_earned=new_earned,
        is_on_date=eff_on_date,
        gift_given_today=new_gift_used,
        confession_given_today=new_conf_used,
        turn_updated=int(turn_updated or (existing or {}).get("turn_updated") or 0),
    )
    return {
        "applied_delta": applied,
        "capped": bool(tapered or milestone_gate is not None),
        "tapered": tapered,
        "taper_mult": taper_mult,
        "pierced": pierces_taper,
        "milestone_gate": milestone_gate,
        "daily_earned": new_earned,
        "daily_cap": daily_cap,
    }


def apply_shared_daily_digestion(
    session_id: int,
    character_id: int,
    npc_name: str,
    *,
    raw_delta: int,
    current_day: int = 1,
    is_on_date: bool = False,
    is_gift: bool = False,
    is_confession: bool = False,
    current_score: int = 0,
    milestone_ctx: Mapping[str, Any] | None = None,
    turn_updated: int = 0,
) -> dict[str, Any]:
    """Backward-compatible wrapper delegating to `apply_soft_daily_affinity_taper`."""
    return apply_soft_daily_affinity_taper(
        session_id,
        character_id,
        npc_name,
        raw_delta=raw_delta,
        current_score=current_score,
        current_day=current_day,
        is_on_date=is_on_date,
        is_gift=is_gift,
        is_confession=is_confession,
        milestone_ctx=milestone_ctx,
        turn_updated=turn_updated,
    )


def record_topic_resolution(
    session_id: int,
    character_id: int,
    npc_name: str,
    *,
    topic_id: str,
    category: str = "",
    outcome_tier: str = "success",
    current_day: int = 1,
    current_minute: int = 480,
    venue_leaf: str = "",
    turn_updated: int = 0,
) -> dict[str, Any]:
    """Persist fail (24h) and crit_fail (60h) lockouts while retiring success cooldowns."""
    cid = int(character_id or 0)
    t_key = str(topic_id or "").strip()
    if not t_key:
        return {}

    cat = str(category or (t_key.split(":", 1)[0] if ":" in t_key else "friendly_situational")).strip().lower()
    tier = str(outcome_tier or "success").strip().lower()
    cur_d = int(current_day or 1)
    cur_m = int(current_minute or 0) % 1440
    now_total = cur_d * 1440 + cur_m

    states = db.get_social_topic_states(session_id, cid, npc_name)
    prev = states.get(t_key)
    prev_depth = int((prev or {}).get("depth_tier") or 1)

    if tier in ("crit_fail", "critical_failure"):
        until_total = now_total + (60 * 60)
        cd_day, cd_min = until_total // 1440, until_total % 1440
        next_depth = prev_depth
    elif tier in ("fail", "failure"):
        until_total = now_total + (24 * 60)
        cd_day, cd_min = until_total // 1440, until_total % 1440
        next_depth = prev_depth
    else:
        # Spec §3.2: 8h/24h success cooldowns and depth_tier gates retired; track depth as flavor only.
        cd_day, cd_min = 0, 0
        next_depth = min(4, prev_depth + 1) if cat in DEEPENING_TOPIC_CATEGORIES else prev_depth

    return db.upsert_social_topic_state(
        session_id,
        cid,
        npc_name,
        t_key,
        category=cat,
        depth_tier=next_depth,
        last_outcome=tier,
        cooldown_until_day=cd_day,
        cooldown_until_minute=cd_min,
        last_venue_leaf=str(venue_leaf or "").strip(),
        turn_updated=turn_updated,
    )


def is_topic_available(
    session_id: int,
    character_id: int,
    npc_name: str,
    topic_id: str,
    *,
    category: str = "",
    current_day: int = 1,
    current_minute: int = 480,
    venue_leaf: str = "",
    relationship_score: int = 0,
    preloaded_states: dict[str, dict[str, Any]] | None = None,
    intimacy_stage: str = "",
    partner_drive: str = "",
    romantic_engaged: bool | None = None,
) -> bool:
    """Check whether a topic_id is free of active fail (24h) / crit_fail (60h) lockouts."""
    del venue_leaf, relationship_score  # Retired with success cooldowns & depth_tier score gates.
    t_key = str(topic_id or "").strip()
    if not t_key:
        return True

    states = (
        preloaded_states
        if preloaded_states is not None
        else db.get_social_topic_states(session_id, int(character_id or 0), npc_name)
    )
    st = states.get(t_key)
    if not st:
        return True

    last_out = str(st.get("last_outcome") or "").strip().lower()
    if last_out not in _FAIL_OUTCOMES:
        return True

    cat = str(category or st.get("category") or (t_key.split(":", 1)[0] if ":" in t_key else "")).strip().lower()
    cur_d = int(current_day or 1)
    cur_m = int(current_minute or 0) % 1440
    cd_day = int(st.get("cooldown_until_day") or 0)
    cd_min = int(st.get("cooldown_until_minute") or 0)

    stage_u = str(intimacy_stage or "").strip().upper()
    drive_l = str(partner_drive or "").strip().lower()
    eff_engaged = True if (romantic_engaged is None and drive_l in ("wants_romance", "lustful")) else bool(romantic_engaged)
    flirt_stage_exempt = (
        cat == "flirt_chemistry"
        and last_out not in ("crit_fail", "critical_failure")
        and (
            stage_u in ("S1", "S2")
            or (drive_l in ("wants_romance", "lustful") and eff_engaged)
        )
    )

    if cd_day > 0 and ((cur_d < cd_day) or (cur_d == cd_day and cur_m < cd_min)):
        if not flirt_stage_exempt:
            return False

    return True
