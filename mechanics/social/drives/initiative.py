"""Multi-partner spotlight rotation and hybrid NPC initiative resolver (Layer 2)."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
import hashlib
from typing import Any

import db
from mechanics.intimacy import (
    normalize_demeanor_id,
    normalize_dynamic_id,
    normalize_openness_tier,
    resolve_openness_contrast,
)

from .constants import (
    CONFESSION_BID_MIN_AFFINITY,
    DISCREET_EXCEPTION_OPENNESS,
    DRIVE_STATES,
    DYNAMIC_DRIVE_WEIGHTS,
    MOOD_SUPPRESSING_S0,
    PUBLIC_S2_OPENNESS,
    ROMANTIC_TRACK_ALIASES,
    S0_DRIVE_CADENCE_MAX_TURNS,
    S0_DRIVE_CADENCE_MIN_TURNS,
    S0_SOCIAL_DRIVES,
    S5_SHAMELESS_BYPASS_OPENNESS,
    STAGE_CODES,
    STAGE_ORDER,
    SUPPRESSING_COMPOSURE_STATES,
    URGENT_QUEST_RE,
    is_combat_or_live_enemies,
    parse_json_mapping,
    safe_int,
)
from .wants import normalize_stage_code, select_current_want

_DYN_AGENCY_BONUS: dict[str, float] = {
    "voracious": 12.0,
    "commanding": 11.0,
    "provocateur": 9.0,
    "reciprocal": 6.0,
    "devoted": 5.0,
    "surrendering": 3.0,
    "unhurried": 2.0,
}

_OPEN_SPOTLIGHT_BONUS: dict[str, float] = {
    "shameless": 6.0,
    "bold": 4.0,
    "moderate": 2.0,
    "prude": 0.0,
}


@dataclass(frozen=True)
class _InitiativeContext:
    sess: dict[str, Any]
    contact: dict[str, Any]
    player_char: dict[str, Any]
    drive_state: dict[str, Any]
    elig: dict[str, Any]
    app: dict[str, Any]
    sid: int
    turn_number: int
    stage_code: str
    turn_mode: str
    npc_key: str
    drive: str
    s0_drive: str
    heat: int
    cur_day: int
    in_block_cooldown: bool
    conf_cool_day: int
    openness: str
    demeanor: str
    dynamic: str
    is_virgin: bool
    contrast: dict[str, Any]
    bluff_crack_active: bool
    bluff_cracked_now: bool
    has_careless_exposure: bool
    has_public_thrill: bool
    hard_excluded: bool
    blocked_ctx: bool
    allow_wants: bool
    allow_lust: bool
    allow_romantic_or_intimate: bool
    is_private_venue_now: bool
    is_discreet_venue_now: bool
    has_bystanders: bool
    node_id: str
    node_loc: str
    player_climaxed: bool
    partner_unfulfilled: bool
    player_in_refractory: bool
    desire_room_mode: bool = False
    last_act: str = ""
    partner_meter: int = 0
    player_meter: int = 0
    player_bottom_worn: bool = False
    partner_bottom_worn: bool = False
    discreet_node_id: str = ""
    discreet_node_loc: str = ""
    private_suite_fee: int = 0
    private_partner_treating: bool = False
    private_requires_unlock: bool = False
    private_fogged_npc: str = ""
    vibe_tier: str = ""
    npc_profile: Any = None
    is_nsfw: bool = False
    allows_flirt: bool = False
    effective_privacy: str = "public"
    mutual_ties: tuple[Mapping[str, Any], ...] = ()
    partner_just_climaxed: bool = False
    partner_climaxed: bool = False
    partner_satisfaction: str = ""

    def privacy_ok(self, target_stage: str) -> bool:
        """Return True when target_stage meets public/discreet/private venue rules."""
        return _is_stage_privacy_ok(
            target_stage,
            openness=self.openness,
            is_private_venue_now=self.is_private_venue_now,
            is_discreet_venue_now=self.is_discreet_venue_now,
            has_bystanders=self.has_bystanders,
            has_public_thrill_kink=self.has_public_thrill,
            has_careless_exposure_turn_off=self.has_careless_exposure,
        )

    def pick_want(
        self,
        target_stage: str,
        *,
        exclude_acts: Iterable[str] | None = None,
    ) -> dict[str, Any]:
        """Select a concrete stage-matched want payload for this partner."""
        return select_current_want(
            self.contact,
            stage=target_stage,
            drive_state=self.drive_state,
            player_char=self.player_char,
            session_id=self.sid,
            turn_number=self.turn_number,
            is_private_venue_now=self.is_private_venue_now,
            recent_want_ids=list(self.drive_state.get("recent_want_ids") or []),
            exclude_acts=exclude_acts,
            last_act=self.last_act,
            partner_meter=self.partner_meter,
            player_meter=self.player_meter,
            player_bottom_worn=self.player_bottom_worn,
            partner_bottom_worn=self.partner_bottom_worn,
            partner_just_climaxed=self.partner_just_climaxed,
            partner_climaxed=self.partner_climaxed,
            partner_satisfaction=self.partner_satisfaction,
        )

    def pick_safe_s0_want(self, safe_s0_drive: str) -> dict[str, Any]:
        """Select a strictly non-romantic S0 social want even when incoming drive_state carried stale romantic heat."""
        safe_ds = dict(self.drive_state)
        safe_ds["state"] = "neutral"
        safe_ds["s0_drive"] = safe_s0_drive
        return select_current_want(
            self.contact,
            stage="S0",
            drive_state=safe_ds,
            player_char=self.player_char,
            session_id=self.sid,
            turn_number=self.turn_number,
            is_private_venue_now=self.is_private_venue_now,
            recent_want_ids=list(self.drive_state.get("recent_want_ids") or []),
        )


def _lookup_partner_entry(mapping: Mapping[str, Any] | None, contact: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(mapping, Mapping):
        return {}
    candidates: list[str] = []
    for raw_k in (contact.get("name"), contact.get("npc_id"), contact.get("npc_key")):
        s = str(raw_k or "").strip()
        if s:
            candidates.extend([s, s.lower(), db.canon_social_npc_id(s)])
    for key in candidates:
        val = mapping.get(key)
        if isinstance(val, Mapping):
            return dict(val)
    low_map = {str(k).strip().lower(): v for k, v in mapping.items() if isinstance(v, Mapping)}
    for key in candidates:
        val = low_map.get(key.lower())
        if isinstance(val, Mapping):
            return dict(val)
    return {}


def select_spotlight_partner(
    partner_contacts: list[dict[str, Any]],
    *,
    last_spotlight_npc: str,
    drive_states: dict[str, dict[str, Any]],
    excitement_actors: dict[str, Any],
    player_climaxed: bool,
) -> dict[str, Any] | None:
    """Choose at most one active partner per turn, rotating away from last_spotlight_npc."""
    valid_partners = [
        dict(c) for c in (partner_contacts or []) if isinstance(c, Mapping) and str(c.get("name") or "").strip()
    ]
    if not valid_partners:
        return None

    non_blocked = [
        c
        for c in valid_partners
        if str(c.get("disposition") or "").strip().lower() != "hostile"
        and _is_composure_suppressed(str(c.get("composure_state") or "")) is False
        and safe_int(c.get("clear_the_air_required"), 0) != 1
    ]
    if not non_blocked:
        return None
    if len(non_blocked) == 1:
        return non_blocked[0]

    last_low = str(last_spotlight_npc or "").strip().lower()
    last_canon = db.canon_social_npc_id(last_low) if last_low else ""

    best_contact: dict[str, Any] | None = None
    best_score: float = -1e9
    for idx, c in enumerate(non_blocked):
        name = str(c.get("name") or "").strip()
        npc_canon = db.canon_social_npc_id(str(c.get("npc_id") or c.get("npc_key") or name))
        is_last = bool(last_low and (name.lower() == last_low or (last_canon and npc_canon == last_canon)))

        d_st = _lookup_partner_entry(drive_states, c)
        ex_st = _lookup_partner_entry(excitement_actors, c)
        app = parse_json_mapping(c.get("appearance") or c.get("appearance_json"))

        drive = str(d_st.get("state") or "neutral").strip().lower()
        dyn = normalize_dynamic_id(app.get("intimate_dynamic") or app.get("dynamic") or "", default="reciprocal")
        op = normalize_openness_tier(app.get("erotic_openness") or app.get("openness") or "moderate")

        climaxes = safe_int(ex_st.get("climaxes_count"), 0)
        already_climaxed = bool(ex_st.get("climaxed")) or climaxes > 0
        meter = max(0, safe_int(ex_st.get("meter"), 0))

        score = -100.0 if is_last else 0.0
        if player_climaxed and not already_climaxed:
            score += 45.0
        if drive == "lustful":
            score += 30.0
        elif drive == "wants_romance":
            score += 18.0
        elif drive == "afterglow":
            score += 4.0
        elif str(d_st.get("s0_drive") or "none").lower() != "none":
            score += 2.0

        score += _DYN_AGENCY_BONUS.get(dyn, 4.0) + _OPEN_SPOTLIGHT_BONUS.get(op, 2.0)
        if not already_climaxed:
            score += min(10.0, meter / 10.0)
        score += safe_int(c.get("relationship_score") or c.get("score"), 0) / 1000.0 - idx * 1e-4

        if score > best_score:
            best_score = score
            best_contact = c

    return best_contact


def _step_stage(stage_code: str, delta: int) -> str:
    idx = STAGE_ORDER.get(stage_code, 0)
    return STAGE_CODES[max(0, min(len(STAGE_CODES) - 1, idx + delta))]


def _is_stage_privacy_ok(
    target_stage: str,
    *,
    openness: str,
    is_private_venue_now: bool,
    is_discreet_venue_now: bool,
    has_bystanders: bool,
    has_public_thrill_kink: bool,
    has_careless_exposure_turn_off: bool,
) -> bool:
    idx = STAGE_ORDER.get(target_stage, 0)
    if idx <= 1:
        return True
    if idx == 2:
        if is_private_venue_now or is_discreet_venue_now or not has_bystanders:
            return True
        return openness in PUBLIC_S2_OPENNESS and not has_careless_exposure_turn_off
    if is_private_venue_now:
        return True
    if is_discreet_venue_now and (openness in DISCREET_EXCEPTION_OPENNESS or has_public_thrill_kink):
        return not has_careless_exposure_turn_off
    return False


def _extract_partner_mood(
    session: Mapping[str, Any],
    contact: Mapping[str, Any],
    drive_state: Mapping[str, Any],
    eligibility: Mapping[str, Any],
) -> str:
    for src in (contact, eligibility, drive_state):
        raw = str(src.get("mood") or src.get("dialogue_mood") or "").strip().lower()
        if raw:
            return raw
    adm = session.get("active_dialogue_mood")
    if isinstance(adm, Mapping):
        adm_npc = str(adm.get("npc_name") or "").strip().lower()
        c_name = str(contact.get("name") or "").strip().lower()
        if not adm_npc or adm_npc == c_name:
            return str(adm.get("mood") or "").strip().lower()
    return ""


def _is_composure_suppressed(raw_state: str) -> bool:
    st = str(raw_state or "").strip().lower()
    return st in SUPPRESSING_COMPOSURE_STATES or st == "focus_on_road"


def _is_post_combat_composure_active(session: Mapping[str, Any], turn_number: int) -> bool:
    """Return True during the 1-turn post-combat decompression buffer suppressing idle/flirt drives."""
    if not isinstance(session, Mapping):
        return False
    if bool(session.get("post_combat_composure_buffer")):
        return True
    raw_until = session.get("post_combat_composure_until_turn")
    if raw_until is None and isinstance(session.get("extra"), Mapping):
        raw_until = session["extra"].get("post_combat_composure_until_turn")
    until_turn = safe_int(raw_until, 0)
    return bool(until_turn > 0 and max(1, safe_int(turn_number, 1)) <= until_turn)


def select_steered_hook(
    contact: Mapping[str, Any] | None,
    *,
    vibe_tier: str,
    turn_number: int,
    session_id: int = 0,
    scenario: str = "",
    npc_profile: Any = None,
    is_nsfw: bool = False,
    allows_flirt: bool = False,
    effective_privacy: str = "public",
    mutual_ties: Iterable[Mapping[str, Any] | str] | None = None,
    recent_hook_keys: Iterable[str] | None = None,
) -> dict[str, Any] | None:
    """Deterministically pick an S0 `active_steered_hook` (Ruling 6 schema) at warm/clicking Vibe."""
    eff_vibe = str(vibe_tier or "").strip().lower()
    if eff_vibe not in ("warm", "clicking"):
        return None
    c_dict = dict(contact) if isinstance(contact, Mapping) else {}
    comp_state = str(c_dict.get("composure_state") or "").strip().lower()
    disp = str(c_dict.get("disposition") or "").strip().lower()
    if disp == "hostile" or _is_composure_suppressed(comp_state) or safe_int(c_dict.get("clear_the_air_required"), 0) == 1:
        return None

    from mechanics.characters.rosters.roster_tags import is_child_record
    from mechanics.characters.traits import CORE_TOPIC_CATALOG, GENRE_SUPERNATURAL_TOPICS, HOBBY_CATALOG

    scen_key = str(scenario or c_dict.get("scenario") or "").strip()
    is_child_npc = is_child_record(c_dict, scen_key=scen_key or "fantasy") if c_dict else False
    eff_allows_flirt = bool(allows_flirt) and not is_child_npc
    eff_nsfw = bool(is_nsfw) and eff_allows_flirt

    prof = npc_profile
    if prof is None:
        from mechanics.social.conversation.social_profile import resolve_npc_social_profile

        prof = resolve_npc_social_profile(
            c_dict,
            is_nsfw=eff_nsfw,
            allows_flirt=eff_allows_flirt,
        )

    candidates: list[tuple[str, str, str]] = []
    for hid in (getattr(prof, "hobbies", ()) or ()):
        h_key = str(hid or "").strip().lower()
        if not h_key:
            continue
        h_spec = HOBBY_CATALOG.get(h_key) or {}
        h_lbl = str(h_spec.get("label") or h_key.replace("_", " ").title()).strip()
        if h_lbl:
            candidates.append(("hobby", h_key, h_lbl))

    topic_catalog = {**CORE_TOPIC_CATALOG, **GENRE_SUPERNATURAL_TOPICS}
    for tid in (getattr(prof, "liked_topics", ()) or ()):
        t_key = str(tid or "").strip().lower()
        if not t_key:
            continue
        t_spec = topic_catalog.get(t_key) or {}
        t_lbl = str(t_spec.get("label") or t_key.replace("_", " ").title()).strip()
        if t_lbl:
            candidates.append(("liked_topic", t_key, t_lbl))

    for tid in (getattr(prof, "disliked_topics", ()) or ()):
        t_key = str(tid or "").strip().lower()
        if not t_key:
            continue
        t_spec = topic_catalog.get(t_key) or {}
        t_lbl = str(t_spec.get("label") or t_key.replace("_", " ").title()).strip()
        if t_lbl:
            candidates.append(("disliked_topic", t_key, t_lbl))

    raw_ties: list[Any] = list(mutual_ties or ())
    if not raw_ties and isinstance(c_dict.get("mutual_ties"), Iterable) and not isinstance(c_dict.get("mutual_ties"), (str, bytes, Mapping)):
        raw_ties = list(c_dict["mutual_ties"])
    for tie in raw_ties[:4]:
        if isinstance(tie, Mapping):
            t_nm = str(
                tie.get("other_display_name")
                or tie.get("display_name")
                or tie.get("name")
                or ""
            ).strip()
            if not t_nm:
                raw_k = str(tie.get("other_person_key") or "").strip()
                if raw_k and raw_k.lower() not in ("player", "none"):
                    t_nm = raw_k.replace("_", " ").title()
        else:
            t_nm = str(tie or "").strip()
        if t_nm and t_nm.lower() not in ("player", "none"):
            tie_key = db.canon_social_npc_id(t_nm)
            if tie_key:
                candidates.append(("mutual_tie", tie_key, t_nm))

    anom_tag = str(getattr(prof, "anomalous_tag", "") or "").strip().lower()
    prov_tags = {str(t).strip().lower() for t in (getattr(prof, "provocative_tags", ()) or ()) if str(t).strip()}
    prov_lvl = safe_int(getattr(prof, "provocative_voice_level", 0), 0)
    contrast_arch = str(getattr(prof, "contrast_archetype", "") or "").strip().lower()
    if (
        eff_nsfw
        and eff_allows_flirt
        and anom_tag not in ("anomaly", "anomaly_entity")
        and prov_lvl >= 1
        and prov_tags
        and (eff_vibe == "clicking" or prov_lvl >= 2 or "shameless" in prov_tags)
    ):
        priv_low = str(effective_privacy or "public").strip().lower()
        op_low = str(getattr(prof, "openness_tier", "") or "").strip().lower()
        if contrast_arch == "all_talk_tease" or ("provocateur" in prov_tags and op_low == "prude"):
            p_key, p_lbl = "bold_dare", "a bold teasing dare"
        elif priv_low == "public" and not ("shameless" in prov_tags and bool(getattr(prof, "has_public_thrill", False))):
            p_key, p_lbl = "cheeky_innuendo", "a cheeky double entendre"
        else:
            p_key, p_lbl = "risque_remark", "an unfiltered risqué remark"
        candidates.append(("provocative", p_key, p_lbl))

    if not candidates:
        return None

    recent_set = {str(k).strip().lower() for k in (recent_hook_keys or ()) if str(k).strip()}
    fresh = [c for c in candidates if f"{c[0]}:{c[1]}" not in recent_set and c[1] not in recent_set]
    pool = fresh if fresh else candidates

    npc_id = db.canon_social_npc_id(str(c_dict.get("npc_id") or c_dict.get("npc_key") or c_dict.get("name") or "partner"))
    t_num = max(1, safe_int(turn_number, 1))
    digest = hashlib.md5(f"steered_hook:{safe_int(session_id, 0)}:{npc_id}:{t_num}:{eff_vibe}".encode("utf-8")).hexdigest()
    hook_type, hook_key, hook_label = pool[int(digest[:8], 16) % len(pool)]
    return {
        "hook_type": hook_type,
        "key": hook_key,
        "label": hook_label,
        "turn_set": t_num,
    }


def _is_s0_suppressed_by_context(ctx: _InitiativeContext) -> bool:
    if (
        is_combat_or_live_enemies(ctx.sess)
        or ctx.elig.get("combat_suppressed")
        or _is_post_combat_composure_active(ctx.sess, ctx.turn_number)
    ):
        return True
    exc = str(ctx.elig.get("exclusion_reason") or "").strip().lower()
    if exc in ("hostile", "anomaly_or_nonsapient", "composure_gated"):
        return True
    if str(ctx.contact.get("disposition") or "").strip().lower() == "hostile":
        return True
    if safe_int(ctx.contact.get("clear_the_air_required"), 0) == 1:
        return True
    if _is_composure_suppressed(str(ctx.contact.get("composure_state") or "")):
        return True
    if _extract_partner_mood(ctx.sess, ctx.contact, ctx.drive_state, ctx.elig) in MOOD_SUPPRESSING_S0:
        return True
    if any(
        bool(ctx.sess.get(k))
        for k in ("urgent_quest_pressure", "has_urgent_stage1_quest", "urgent_travel", "in_urgent_travel")
    ):
        return True
    for q in (ctx.sess.get("active_quests") or []):
        if not isinstance(q, Mapping):
            continue
        if safe_int(q.get("stage_index") or q.get("current_stage") or q.get("stage"), 0) != 1:
            continue
        if bool(q.get("urgent") or q.get("is_urgent")):
            return True
        for qk in (q.get("urgency"), q.get("priority"), q.get("title"), q.get("stage_label")):
            if URGENT_QUEST_RE.search(str(qk or "")):
                return True
    return False


def _extract_relocation_target(nearby_private_node: Mapping[str, Any] | None) -> tuple[str, str]:
    if not isinstance(nearby_private_node, Mapping):
        return "", ""
    nid = str(
        nearby_private_node.get("node_id")
        or nearby_private_node.get("id")
        or nearby_private_node.get("target_node_id")
        or ""
    ).strip()
    loc = str(
        nearby_private_node.get("name")
        or nearby_private_node.get("location")
        or nearby_private_node.get("target_location")
        or ""
    ).strip()
    return nid, loc


def _build_initiative_result(
    *,
    mode: str = "none",
    bid_type: str = "",
    stage_target: str = "S0",
    want: dict[str, Any] | None = None,
    target_node_id: str = "",
    target_location: str = "",
    bluff_crack_triggered: bool = False,
    guaranteed_consent: bool = False,
    finish_me: bool = False,
    round_two: bool = False,
    s0_drive: str = "none",
    suite_fee: int = 0,
    partner_treating_love_hotel: bool = False,
    requires_residence_unlock: bool = False,
    fogged_residence_npc: str = "",
    active_steered_hook: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "mode": mode,
        "bid_type": bid_type,
        "stage_target": stage_target,
        "want": want,
        "target_node_id": target_node_id,
        "target_location": target_location,
        "bluff_crack_triggered": bluff_crack_triggered,
        "guaranteed_consent": guaranteed_consent,
        "finish_me": finish_me,
        "round_two": round_two,
        "s0_drive": s0_drive,
        "suite_fee": int(suite_fee or 0),
        "partner_treating_love_hotel": bool(partner_treating_love_hotel),
        "requires_residence_unlock": bool(requires_residence_unlock),
        "fogged_residence_npc": str(fogged_residence_npc or ""),
        "active_steered_hook": dict(active_steered_hook) if isinstance(active_steered_hook, Mapping) else None,
    }


def _try_relocate(ctx: _InitiativeContext, desired_stage: str, *, fallback_want_stage: str) -> dict[str, Any]:
    discreet_ok_for_stage = (not ctx.is_discreet_venue_now) and (
        desired_stage == "S2"
        or (
            desired_stage == "S3"
            and (ctx.openness in DISCREET_EXCEPTION_OPENNESS or ctx.has_public_thrill)
            and not ctx.has_careless_exposure
        )
    )
    if discreet_ok_for_stage and ctx.discreet_node_id:
        return _build_initiative_result(
            mode="bid",
            bid_type="relocate_discreet",
            stage_target=desired_stage,
            want=ctx.pick_want(ctx.stage_code),
            target_node_id=ctx.discreet_node_id,
            target_location=ctx.discreet_node_loc,
            bluff_crack_triggered=ctx.bluff_cracked_now,
            guaranteed_consent=True,
            s0_drive=ctx.s0_drive,
        )
    if ctx.node_id:
        return _build_initiative_result(
            mode="bid",
            bid_type="relocate_private",
            stage_target=desired_stage,
            want=ctx.pick_want(ctx.stage_code),
            target_node_id=ctx.node_id,
            target_location=ctx.node_loc,
            bluff_crack_triggered=ctx.bluff_cracked_now,
            guaranteed_consent=True,
            s0_drive=ctx.s0_drive,
            suite_fee=ctx.private_suite_fee,
            partner_treating_love_hotel=ctx.private_partner_treating,
            requires_residence_unlock=ctx.private_requires_unlock,
            fogged_residence_npc=ctx.private_fogged_npc,
        )
    if ctx.privacy_ok(fallback_want_stage):
        return _build_initiative_result(
            mode="bid",
            bid_type="want",
            stage_target=fallback_want_stage,
            want=ctx.pick_want(fallback_want_stage),
            bluff_crack_triggered=ctx.bluff_cracked_now,
            guaranteed_consent=True,
            s0_drive=ctx.s0_drive,
        )
    return _build_initiative_result(s0_drive=ctx.s0_drive)


def _maybe_partner_demand(ctx: _InitiativeContext) -> bool:
    from mechanics.intimacy.intimate_excitement.engine import roll_partner_demand

    return bool(
        roll_partner_demand(
            ctx.contact,
            has_bystanders=ctx.has_bystanders,
            session_id=ctx.sid,
            turn_number=ctx.turn_number,
            partner_id=ctx.npc_key,
        )
    )


def _s5_direct_allowed(ctx: _InitiativeContext) -> bool:
    return (not ctx.is_virgin) or (ctx.openness == S5_SHAMELESS_BYPASS_OPENNESS and ctx.drive == "lustful")


def _safe_s0_drive(ctx: _InitiativeContext, *, default: str = "companionship") -> str:
    raw = ctx.s0_drive if ctx.s0_drive in S0_SOCIAL_DRIVES else default
    if raw == "romantic_spark" and (
        ctx.blocked_ctx
        or not ctx.allow_romantic_or_intimate
        or ctx.in_block_cooldown
        or not ctx.elig.get("allow_s0_romantic_spark")
    ):
        return "curiosity" if default == "curiosity" else "companionship"
    return raw


def _resolve_ask_partner_desire(ctx: _InitiativeContext) -> dict[str, Any]:
    if ctx.hard_excluded:
        return _build_initiative_result(s0_drive="none")
    if ctx.blocked_ctx or not ctx.allow_romantic_or_intimate:
        if ctx.desire_room_mode or ctx.stage_code != "S0" or _is_s0_suppressed_by_context(ctx):
            return _build_initiative_result(mode="none", stage_target=ctx.stage_code, s0_drive="none")
        eff_s0 = _safe_s0_drive(ctx, default="curiosity")
        return _build_initiative_result(
            mode="bid",
            bid_type="social_s0",
            stage_target="S0",
            want=ctx.pick_safe_s0_want(eff_s0),
            guaranteed_consent=True,
            s0_drive=eff_s0,
        )
    if ctx.desire_room_mode and ctx.stage_code == "S6" and ctx.allow_lust:
        return _build_initiative_result(
            mode="bid",
            bid_type="round_two",
            stage_target="S3",
            want=ctx.pick_want("S3"),
            guaranteed_consent=True,
            round_two=True,
            s0_drive=ctx.s0_drive,
        )
    want_obj = ctx.pick_want(ctx.stage_code)
    return _build_initiative_result(
        mode="bid",
        bid_type="want",
        stage_target=want_obj.get("target_stage") or ctx.stage_code,
        want=want_obj,
        bluff_crack_triggered=ctx.bluff_cracked_now,
        guaranteed_consent=True,
        s0_drive=ctx.s0_drive,
    )


def _resolve_player_yielded(ctx: _InitiativeContext) -> dict[str, Any]:
    if ctx.blocked_ctx or not ctx.allow_romantic_or_intimate:
        if not ctx.desire_room_mode and ctx.stage_code == "S0" and not ctx.hard_excluded and not _is_s0_suppressed_by_context(ctx):
            eff_s0 = _safe_s0_drive(ctx, default="companionship")
            return _build_initiative_result(
                mode="bid",
                bid_type="social_s0",
                stage_target="S0",
                want=ctx.pick_safe_s0_want(eff_s0),
                guaranteed_consent=True,
                s0_drive=eff_s0,
            )
        safe_s0 = "none" if (ctx.blocked_ctx or ctx.desire_room_mode) else _safe_s0_drive(ctx, default="none")
        return _build_initiative_result(mode="none", stage_target=ctx.stage_code, s0_drive=safe_s0)

    if ctx.stage_code == "S6":
        if ctx.desire_room_mode:
            r2_capable = bool(ctx.allow_lust)
        else:
            r2_capable = (
                (ctx.partner_satisfaction == "not_satisfied" or ctx.dynamic == "voracious" or ctx.openness == "shameless")
                and ctx.allow_lust
                and not ctx.player_in_refractory
            )
        if r2_capable and (
            ctx.desire_room_mode
            or ctx.partner_satisfaction == "not_satisfied"
            or bool(ctx.drive_state.get("round_two_ready"))
            or ctx.drive == "lustful"
        ):
            return _build_initiative_result(
                mode="bid",
                bid_type="round_two",
                stage_target="S3",
                want=ctx.pick_want("S3"),
                guaranteed_consent=True,
                round_two=True,
                s0_drive=ctx.s0_drive,
            )
        return _build_initiative_result(
            mode="bid",
            bid_type="want",
            stage_target="S6",
            want=ctx.pick_want("S6"),
            guaranteed_consent=True,
            s0_drive=ctx.s0_drive,
        )

    if ctx.stage_code in ("S4", "S5") and ctx.partner_unfulfilled:
        return _build_initiative_result(
            mode="bid",
            bid_type="finish_me",
            stage_target="S4",
            want=ctx.pick_want("S4", exclude_acts={"giving_oral"}),
            guaranteed_consent=True,
            finish_me=True,
            s0_drive=ctx.s0_drive,
        )

    is_softer = ctx.dynamic in ("surrendering", "unhurried") or ctx.demeanor == "bashful" or ctx.bluff_crack_active
    is_high_agency = (not is_softer) and (
        ctx.dynamic in ("commanding", "voracious", "provocateur")
        or (ctx.drive == "lustful" and ctx.openness in ("bold", "shameless"))
    )

    if ctx.stage_code == "S5":
        want_s5 = ctx.pick_want("S5")
        if is_high_agency and _s5_direct_allowed(ctx):
            return _build_initiative_result(
                mode="direct_escalate",
                stage_target="S5",
                want=want_s5,
                guaranteed_consent=True,
                s0_drive=ctx.s0_drive,
            )
        return _build_initiative_result(
            mode="bid",
            bid_type="want",
            stage_target="S5",
            want=want_s5,
            bluff_crack_triggered=ctx.bluff_cracked_now,
            guaranteed_consent=True,
            s0_drive=ctx.s0_drive,
        )

    if ctx.stage_code == "S4":
        if not ctx.allow_lust and ctx.drive != "lustful" and ctx.openness == "prude":
            return _build_initiative_result(
                mode="bid",
                bid_type="want",
                stage_target="S4",
                want=ctx.pick_want("S4"),
                bluff_crack_triggered=ctx.bluff_cracked_now,
                guaranteed_consent=True,
                s0_drive=ctx.s0_drive,
            )
        if not ctx.privacy_ok("S5"):
            return _try_relocate(ctx, "S5", fallback_want_stage="S4")
        if is_high_agency and _s5_direct_allowed(ctx):
            return _build_initiative_result(
                mode="direct_escalate",
                stage_target="S5",
                want=ctx.pick_want("S5"),
                guaranteed_consent=True,
                s0_drive=ctx.s0_drive,
            )
        return _build_initiative_result(
            mode="bid",
            bid_type="escalate",
            stage_target="S5",
            want=ctx.pick_want("S5"),
            bluff_crack_triggered=ctx.bluff_cracked_now,
            guaranteed_consent=True,
            s0_drive=ctx.s0_drive,
        )

    jump = 2 if (is_high_agency and ctx.drive == "lustful" and ctx.stage_code in ("S0", "S1", "S2")) else 1
    target_st = _step_stage(ctx.stage_code, jump)
    if target_st == "S5" and not _s5_direct_allowed(ctx):
        target_st = "S4"
    if target_st in ("S3", "S4", "S5") and not ctx.privacy_ok(target_st):
        if STAGE_ORDER[ctx.stage_code] < 2 and ctx.privacy_ok("S2"):
            target_st = "S2"
        else:
            return _try_relocate(ctx, "S3", fallback_want_stage=ctx.stage_code if ctx.privacy_ok(ctx.stage_code) else "S1")
    if target_st == "S2" and not ctx.privacy_ok("S2"):
        return _try_relocate(ctx, "S2", fallback_want_stage="S1")

    if is_high_agency:
        return _build_initiative_result(
            mode="direct_escalate",
            stage_target=target_st,
            want=ctx.pick_want(target_st),
            guaranteed_consent=True,
            s0_drive=ctx.s0_drive,
        )
    return _build_initiative_result(
        mode="bid",
        bid_type="escalate" if target_st != ctx.stage_code else "want",
        stage_target=target_st,
        want=ctx.pick_want(target_st),
        bluff_crack_triggered=ctx.bluff_cracked_now,
        guaranteed_consent=True,
        s0_drive=ctx.s0_drive,
    )


def _resolve_escalated_pacing(ctx: _InitiativeContext) -> dict[str, Any]:
    s1_convert_ok = (
        ctx.stage_code == "S1"
        and ctx.drive == "lustful"
        and ctx.allow_lust
        and not ctx.bluff_crack_active
        and not ctx.in_block_cooldown
        and (ctx.openness in ("bold", "shameless") or ctx.dynamic == "voracious")
    )
    if s1_convert_ok:
        conv_target = "S3" if (ctx.dynamic in ("voracious", "commanding") and ctx.privacy_ok("S3") and ctx.openness == "shameless") else "S2"
        if ctx.privacy_ok(conv_target):
            return _build_initiative_result(
                mode="direct_escalate",
                stage_target=conv_target,
                want=ctx.pick_want(conv_target),
                guaranteed_consent=True,
                s0_drive=ctx.s0_drive,
            )
    if ctx.stage_code == "S2" and ctx.drive == "lustful" and ctx.allow_lust and not ctx.privacy_ok("S3") and (ctx.node_id or ctx.discreet_node_id) and not ctx.in_block_cooldown:
        return _try_relocate(ctx, "S3", fallback_want_stage="S2")
    return _build_initiative_result(
        mode="none",
        stage_target=ctx.stage_code,
        bluff_crack_triggered=ctx.bluff_cracked_now,
        s0_drive=("none" if ctx.blocked_ctx else _safe_s0_drive(ctx, default="none")),
    )


def _resolve_post_climax_or_s6(ctx: _InitiativeContext) -> dict[str, Any] | None:
    if ctx.allow_romantic_or_intimate and ctx.stage_code in ("S4", "S5") and ctx.partner_unfulfilled:
        if (
            ctx.partner_satisfaction == "not_satisfied"
            or _maybe_partner_demand(ctx)
            or (ctx.drive == "lustful" and ctx.dynamic in ("commanding", "voracious", "provocateur"))
        ):
            return _build_initiative_result(
                mode="bid",
                bid_type="finish_me",
                stage_target="S4",
                want=ctx.pick_want("S4", exclude_acts={"giving_oral"}),
                guaranteed_consent=True,
                finish_me=True,
                s0_drive=ctx.s0_drive,
            )
    if ctx.stage_code == "S6":
        if ctx.desire_room_mode:
            r2_eligible = ctx.allow_lust and not ctx.in_block_cooldown
        else:
            r2_eligible = (
                ctx.allow_lust
                and (ctx.partner_satisfaction == "not_satisfied" or ctx.dynamic == "voracious" or ctx.openness == "shameless")
                and not ctx.player_in_refractory
                and not ctx.in_block_cooldown
            )
        if r2_eligible:
            digest_r2 = hashlib.md5(f"round_two:{ctx.sid}:{ctx.turn_number}:{ctx.npc_key}".encode("utf-8")).hexdigest()
            if (
                ctx.partner_satisfaction == "not_satisfied"
                or bool(ctx.drive_state.get("round_two_ready"))
                or ((int(digest_r2[:8], 16) % 100) / 100.0) < 0.60
            ):
                return _build_initiative_result(
                    mode="bid",
                    bid_type="round_two",
                    stage_target="S3",
                    want=ctx.pick_want("S3"),
                    guaranteed_consent=True,
                    round_two=True,
                    s0_drive=ctx.s0_drive,
                )
        return _build_initiative_result(
            mode="none",
            stage_target="S6",
            s0_drive=("none" if ctx.blocked_ctx else _safe_s0_drive(ctx, default="none")),
        )
    return None


def _resolve_proactive_milestone_bid(ctx: _InitiativeContext) -> dict[str, Any] | None:
    if ctx.desire_room_mode:
        return None
    raw_track = str(ctx.contact.get("relationship_track") or ctx.contact.get("track") or "platonic").strip().lower()
    is_rom_track = bool(ctx.elig.get("is_romantic_track")) or raw_track in ROMANTIC_TRACK_ALIASES
    affinity = safe_int(
        ctx.elig.get("affinity")
        if ctx.elig.get("affinity") is not None
        else (ctx.contact.get("relationship_score") or ctx.contact.get("score")),
        0,
    )
    can_bid = (
        ctx.stage_code in ("S0", "S1", "S2")
        and ctx.allow_wants
        and not ctx.in_block_cooldown
        and not is_rom_track
        and bool(ctx.elig.get("allow_confession_bid"))
        and affinity >= CONFESSION_BID_MIN_AFFINITY
        and ctx.drive == "wants_romance"
        and ctx.conf_cool_day <= ctx.cur_day
    )
    if not can_bid:
        return None
    if bool(ctx.sess.get("is_on_date")) or affinity >= 100 or ctx.is_private_venue_now or ctx.dynamic in ("commanding", "voracious", "devoted"):
        chosen_bid = "romantic_confession"
    else:
        digest_m = hashlib.md5(f"milestone_bid:{ctx.sid}:{ctx.cur_day}:{ctx.turn_number}:{ctx.npc_key}".encode("utf-8")).hexdigest()
        chosen_bid = "romantic_confession" if (int(digest_m[:8], 16) % 2 == 0) else "date_invite"
    return _build_initiative_result(
        mode="bid",
        bid_type=chosen_bid,
        stage_target="S1" if ctx.stage_code == "S0" else ctx.stage_code,
        want=None,
        guaranteed_consent=True,
        s0_drive=ctx.s0_drive,
    )


def _resolve_active_drive_step(ctx: _InitiativeContext) -> dict[str, Any] | None:
    if not (ctx.allow_romantic_or_intimate and not ctx.in_block_cooldown and ctx.drive in ("wants_romance", "lustful")):
        return None
    is_softer = ctx.dynamic in ("surrendering", "unhurried") or ctx.demeanor == "bashful" or ctx.bluff_crack_active
    want_jump = 2 if (ctx.drive == "lustful" and not is_softer and ctx.dynamic in ("voracious", "commanding") and ctx.stage_code in ("S1", "S2")) else 1
    desired_stage = _step_stage(ctx.stage_code, want_jump) if ctx.stage_code != "S5" else "S5"
    if ctx.drive == "wants_romance" and STAGE_ORDER[desired_stage] >= 3 and ctx.heat < 50:
        desired_stage = ctx.stage_code

    if desired_stage in ("S3", "S4", "S5") and not ctx.privacy_ok(desired_stage):
        if ctx.drive == "lustful" or ctx.heat >= 50:
            return _try_relocate(ctx, "S3", fallback_want_stage=ctx.stage_code if ctx.privacy_ok(ctx.stage_code) else "S1")
        desired_stage = "S2" if ctx.privacy_ok("S2") else "S1"
    if desired_stage == "S2" and not ctx.privacy_ok("S2"):
        return _try_relocate(ctx, "S2", fallback_want_stage="S1")

    dyn_bias = DYNAMIC_DRIVE_WEIGHTS.get(ctx.dynamic, DYNAMIC_DRIVE_WEIGHTS["reciprocal"])["direct_escalate"]
    if ctx.contrast.get("archetype") == "hidden_fire" and ctx.contrast.get("mechanical_active"):
        dyn_bias += 0.10
    if ctx.openness == "shameless":
        dyn_bias += 0.10
    elif ctx.openness == "bold":
        dyn_bias += 0.05
    dyn_bias += 0.10 if ctx.drive == "lustful" else -0.28

    s5_blocked = desired_stage == "S5" and (ctx.stage_code not in ("S3", "S4") or not _s5_direct_allowed(ctx))
    if is_softer or ctx.bluff_crack_active or s5_blocked:
        dyn_bias = 0.0

    digest_init = hashlib.md5(f"initiative:{ctx.sid}:{ctx.turn_number}:{ctx.npc_key}".encode("utf-8")).hexdigest()
    roll_init = (int(digest_init[:8], 16) % 1000) / 1000.0
    act_threshold = 0.85 if ctx.drive == "lustful" else 0.55
    if roll_init >= act_threshold:
        return None
    if dyn_bias > 0.0 and roll_init < dyn_bias and desired_stage != ctx.stage_code:
        return _build_initiative_result(
            mode="direct_escalate",
            stage_target=desired_stage,
            want=ctx.pick_want(desired_stage),
            guaranteed_consent=True,
            s0_drive=ctx.s0_drive,
        )
    return _build_initiative_result(
        mode="bid",
        bid_type="escalate" if desired_stage != ctx.stage_code else "want",
        stage_target=desired_stage,
        want=ctx.pick_want(desired_stage),
        bluff_crack_triggered=ctx.bluff_cracked_now,
        guaranteed_consent=True,
        s0_drive=ctx.s0_drive,
    )


def _resolve_s0_cadence_bid(ctx: _InitiativeContext, last_s0_bid_turn: int) -> dict[str, Any] | None:
    if ctx.desire_room_mode or ctx.stage_code != "S0" or ctx.hard_excluded or _is_s0_suppressed_by_context(ctx):
        return None
    eff_s0 = _safe_s0_drive(ctx, default="none")
    if eff_s0 not in S0_SOCIAL_DRIVES:
        return None
    turns_since = ctx.turn_number - max(0, safe_int(last_s0_bid_turn, 0))
    if turns_since < S0_DRIVE_CADENCE_MIN_TURNS:
        return None
    digest_cad = hashlib.md5(f"s0_cadence:{ctx.sid}:{ctx.npc_key}:{last_s0_bid_turn}".encode("utf-8")).hexdigest()
    target_cadence = (
        S0_DRIVE_CADENCE_MIN_TURNS
        if (int(digest_cad[:8], 16) % 2 == 0 or ctx.demeanor in ("witty", "ardent", "candid"))
        else S0_DRIVE_CADENCE_MAX_TURNS
    )
    if turns_since < target_cadence:
        return None
    want_obj = ctx.pick_want("S0") if eff_s0 == "romantic_spark" else ctx.pick_safe_s0_want(eff_s0)
    steered_hook: dict[str, Any] | None = None
    if str(ctx.vibe_tier or "").strip().lower() in ("warm", "clicking"):
        prev_hooks = list(ctx.drive_state.get("recent_steered_hooks") or [])
        prev_active = ctx.drive_state.get("active_steered_hook")
        if isinstance(prev_active, Mapping) and prev_active.get("key"):
            prev_hooks.append(f"{prev_active.get('hook_type', '')}:{prev_active.get('key', '')}")
        steered_hook = select_steered_hook(
            ctx.contact,
            vibe_tier=ctx.vibe_tier,
            turn_number=ctx.turn_number,
            session_id=ctx.sid,
            scenario=str(ctx.sess.get("scenario") or ""),
            npc_profile=ctx.npc_profile,
            is_nsfw=ctx.is_nsfw,
            allows_flirt=ctx.allows_flirt,
            effective_privacy=ctx.effective_privacy,
            mutual_ties=ctx.mutual_ties,
            recent_hook_keys=prev_hooks,
        )
    return _build_initiative_result(
        mode="bid",
        bid_type="social_s0",
        stage_target="S0",
        want=want_obj,
        guaranteed_consent=True,
        s0_drive=eff_s0,
        active_steered_hook=steered_hook,
    )


def _build_initiative_context(
    session: dict[str, Any],
    contact: dict[str, Any],
    *,
    player_char: dict[str, Any],
    stage: str,
    drive_state: dict[str, Any],
    eligibility: dict[str, Any],
    player_turn_mode: str,
    is_private_venue_now: bool,
    is_discreet_venue_now: bool,
    has_bystanders: bool,
    nearby_private_node: dict[str, Any] | None,
    turn_number: int,
    desire_room_mode: bool = False,
    nearby_discreet_node: dict[str, Any] | None = None,
    vibe_tier: str = "",
    npc_profile: Any = None,
    is_nsfw: bool = False,
    allows_flirt: bool = False,
    effective_privacy: str = "public",
    mutual_ties: Iterable[Mapping[str, Any] | str] | None = None,
) -> _InitiativeContext:
    sess = dict(session) if isinstance(session, Mapping) else {}
    c_dict = dict(contact) if isinstance(contact, Mapping) else {}
    p_char = dict(player_char) if isinstance(player_char, Mapping) else {}
    d_state = dict(drive_state) if isinstance(drive_state, Mapping) else {}
    elig = dict(eligibility) if isinstance(eligibility, Mapping) else {}
    app = parse_json_mapping(c_dict.get("appearance") or c_dict.get("appearance_json"))

    stage_code = normalize_stage_code(stage, default="S0")
    turn_mode = str(player_turn_mode or "player_maintained_or_chatted").strip().lower()
    npc_name = str(c_dict.get("name") or "Partner").strip()
    npc_key = db.canon_social_npc_id(str(c_dict.get("npc_id") or c_dict.get("npc_key") or npc_name)) or "partner"

    drive = str(d_state.get("state") or "neutral").strip().lower()
    if drive not in DRIVE_STATES:
        drive = "neutral"
    s0_drive = str(d_state.get("s0_drive") or "none").strip().lower()

    cur_block = str(sess.get("block_key") or d_state.get("block_key") or "").strip().lower()
    cool_block = str(d_state.get("cooldown_until_block") or "").strip().lower()
    openness = normalize_openness_tier(elig.get("openness") or app.get("erotic_openness") or app.get("openness") or "moderate")
    demeanor = normalize_demeanor_id(elig.get("demeanor") or app.get("intimate_demeanor") or app.get("demeanor") or "tender")
    dynamic = normalize_dynamic_id(elig.get("dynamic") or app.get("intimate_dynamic") or app.get("dynamic") or "reciprocal")
    ic_exp = str(app.get("intercourse_experience") or app.get("predetermined_intercourse") or "").strip().lower()

    contrast = dict(elig.get("contrast")) if isinstance(elig.get("contrast"), Mapping) else {}
    if not contrast:
        contrast = resolve_openness_contrast(
            openness,
            demeanor,
            dynamic,
            intercourse_experience=ic_exp,
            shared_intimate_count=safe_int(elig.get("shared_intimate_count"), 0),
            comfort_stage=str(elig.get("comfort_stage") or "guarded"),
        )
    turn_offs_low = str(app.get("turn_offs") or app.get("aversions") or app.get("dislikes_intimate") or "").lower()
    fetishes_low = str(app.get("fetishes") or app.get("kinks") or "").lower()
    disposition = str(c_dict.get("disposition") or "").strip().lower()
    clear_air = safe_int(c_dict.get("clear_the_air_required"), 0) == 1
    comp_state = str(c_dict.get("composure_state") or "").strip().lower()
    hard_excl = (
        bool(elig.get("hard_excluded"))
        or (disposition == "hostile")
        or clear_air
        or _is_composure_suppressed(comp_state)
    )
    blocked_ctx = (
        hard_excl
        or bool(elig.get("fidelity_blocked"))
        or bool(elig.get("companion_suppressed"))
        or bool(elig.get("combat_suppressed"))
        or is_combat_or_live_enemies(sess)
    )
    allow_wants = bool(elig.get("allow_wants_romance")) and not blocked_ctx
    allow_lust = bool(elig.get("allow_lustful")) and not blocked_ctx

    bluff_active = bool(contrast.get("archetype") == "all_talk_tease" and contrast.get("bluff_crack_active")) and not blocked_ctx
    bluff_now = bool(
        bluff_active
        and not blocked_ctx
        and not hard_excl
        and (
            bool(d_state.get("bluff_cracked"))
            or (stage_code in ("S1", "S2", "S3") and turn_mode in ("bid_accepted", "player_escalated", "player_yielded", "ask_partner_desire"))
        )
    )

    ex_dict = sess.get("excitement") if isinstance(sess.get("excitement"), Mapping) else {}
    phys_s = sess.get("physical_state") if isinstance(sess.get("physical_state"), Mapping) else {}
    if not ex_dict and isinstance(phys_s.get("excitement"), Mapping):
        ex_dict = phys_s["excitement"]
    ex_actors = ex_dict.get("actors") if isinstance(ex_dict.get("actors"), Mapping) else {}
    p_name_low = str(p_char.get("name") or sess.get("player_name") or "").strip().lower()
    p_actor = ex_actors.get(p_char.get("name") or "") or next(
        (v for k, v in ex_actors.items() if isinstance(v, Mapping) and str(k).strip().lower() == p_name_low),
        {},
    )
    npc_ex = _lookup_partner_entry(ex_actors, c_dict)
    _ctx_last_act = str(ex_dict.get("last_act") or "").strip().lower()
    _ctx_p_meter = safe_int(p_actor.get("meter") if isinstance(p_actor, Mapping) else 0, 0)
    _ctx_n_meter = safe_int(npc_ex.get("meter") if isinstance(npc_ex, Mapping) else 0, 0)
    _ctx_p_bot_worn = False
    _ctx_n_bot_worn = False
    _phys_acts = phys_s.get("actors") if isinstance(phys_s.get("actors"), Mapping) else {}
    if _phys_acts:
        try:
            from mechanics.intimacy.intimate_excitement import has_blocking_lower_garment
            _npc_nm_low = str(c_dict.get("name") or "").strip().lower()
            for _ak_i, _av_i in _phys_acts.items():
                if not isinstance(_av_i, Mapping):
                    continue
                _ak_low = str(_ak_i).strip().lower()
                _cl_i = _av_i.get("clothing") if isinstance(_av_i.get("clothing"), dict) else None
                _co_i = _av_i.get("canonical_outfit") if isinstance(_av_i.get("canonical_outfit"), dict) else None
                if (p_name_low and _ak_low == p_name_low) or str(_av_i.get("actor_type") or "").lower() in ("pc", "player"):
                    _ctx_p_bot_worn = has_blocking_lower_garment(_cl_i, _co_i)
                elif _npc_nm_low and (_ak_low == _npc_nm_low or _npc_nm_low in _ak_low or _ak_low in _npc_nm_low):
                    _ctx_n_bot_worn = has_blocking_lower_garment(_cl_i, _co_i)
        except Exception:
            pass
    _sat_map_ctx = ex_dict.get("partner_satisfaction") if isinstance(ex_dict.get("partner_satisfaction"), Mapping) else {}
    _p_sat_ctx = str(
        (npc_ex.get("satisfaction_state") if isinstance(npc_ex, Mapping) else "")
        or _sat_map_ctx.get(npc_name)
        or ""
    ).strip().lower()
    if not _p_sat_ctx and _sat_map_ctx:
        for _sk_ctx, _sv_ctx in _sat_map_ctx.items():
            if str(_sk_ctx).strip().lower() == npc_name.lower():
                _p_sat_ctx = str(_sv_ctx or "").strip().lower()
                break
    _p_just_clim_ctx = bool(npc_ex.get("just_climaxed")) if isinstance(npc_ex, Mapping) else False
    _p_clim_ctx = bool(
        (isinstance(npc_ex, Mapping) and (npc_ex.get("climaxed") or safe_int(npc_ex.get("climaxes_count"), 0) > 0))
        or c_dict.get("climaxed")
    )
    p_climaxed = bool(sess.get("player_climaxed") or (isinstance(p_actor, Mapping) and safe_int(p_actor.get("climaxes_count"), 0) > 0))
    partner_unfulfilled = bool(
        sess.get("partner_unfulfilled")
        or _p_sat_ctx == "not_satisfied"
        or (p_climaxed and not _p_clim_ctx)
    )
    in_refractory = bool(sess.get("player_in_refractory") or (isinstance(p_actor, Mapping) and safe_int(p_actor.get("in_refractory"), 0) > 0))
    node_id, node_loc = _extract_relocation_target(nearby_private_node)
    disc_node_id, disc_node_loc = _extract_relocation_target(nearby_discreet_node)
    priv_map = nearby_private_node if isinstance(nearby_private_node, Mapping) else {}

    return _InitiativeContext(
        sess=sess,
        contact=c_dict,
        player_char=p_char,
        drive_state=d_state,
        elig=elig,
        app=app,
        sid=safe_int(sess.get("id"), 0),
        turn_number=max(1, safe_int(turn_number, 1)),
        stage_code=stage_code,
        turn_mode=turn_mode,
        npc_key=npc_key,
        drive=drive,
        s0_drive=s0_drive,
        heat=safe_int(d_state.get("heat"), 0),
        cur_day=max(1, safe_int(sess.get("current_day") or d_state.get("day"), 1)),
        in_block_cooldown=bool(cur_block and cool_block and cur_block == cool_block),
        conf_cool_day=safe_int(d_state.get("confession_cooldown_until_day"), 0),
        openness=openness,
        demeanor=demeanor,
        dynamic=dynamic,
        is_virgin=ic_exp == "virgin",
        contrast=contrast,
        bluff_crack_active=bluff_active,
        bluff_cracked_now=bluff_now,
        has_careless_exposure=("careless exposure" in turn_offs_low or "lack of discretion" in turn_offs_low or "careless_exposure" in turn_offs_low),
        has_public_thrill=("public thrill" in fetishes_low or "public_thrill" in fetishes_low or "risk of being caught" in fetishes_low),
        hard_excluded=hard_excl,
        blocked_ctx=blocked_ctx,
        allow_wants=allow_wants,
        allow_lust=allow_lust,
        allow_romantic_or_intimate=allow_wants or allow_lust,
        is_private_venue_now=is_private_venue_now,
        is_discreet_venue_now=is_discreet_venue_now,
        has_bystanders=has_bystanders,
        node_id=node_id,
        node_loc=node_loc,
        player_climaxed=p_climaxed,
        partner_unfulfilled=partner_unfulfilled,
        player_in_refractory=in_refractory,
        desire_room_mode=desire_room_mode,
        last_act=_ctx_last_act,
        partner_meter=_ctx_n_meter,
        player_meter=_ctx_p_meter,
        player_bottom_worn=_ctx_p_bot_worn,
        partner_bottom_worn=_ctx_n_bot_worn,
        discreet_node_id=disc_node_id,
        discreet_node_loc=disc_node_loc,
        private_suite_fee=safe_int(priv_map.get("suite_fee"), 0),
        private_partner_treating=bool(priv_map.get("partner_treating_love_hotel")),
        private_requires_unlock=bool(priv_map.get("requires_residence_unlock")),
        private_fogged_npc=str(priv_map.get("fogged_residence_npc") or ""),
        vibe_tier=str(vibe_tier or "").strip().lower(),
        npc_profile=npc_profile,
        is_nsfw=bool(is_nsfw),
        allows_flirt=bool(allows_flirt),
        effective_privacy=str(effective_privacy or "public").strip().lower() or "public",
        mutual_ties=tuple(mutual_ties or ()),
        partner_just_climaxed=_p_just_clim_ctx,
        partner_climaxed=_p_clim_ctx,
        partner_satisfaction=_p_sat_ctx,
    )


def resolve_npc_initiative(
    session: dict[str, Any],
    contact: dict[str, Any],
    *,
    player_char: dict[str, Any],
    stage: str,
    drive_state: dict[str, Any],
    eligibility: dict[str, Any],
    player_turn_mode: str,
    player_escalated: bool,
    is_private_venue_now: bool,
    is_discreet_venue_now: bool,
    has_bystanders: bool,
    nearby_private_node: dict[str, Any] | None,
    turn_number: int,
    last_s0_bid_turn: int = 0,
    desire_room_mode: bool = False,
    nearby_discreet_node: dict[str, Any] | None = None,
    vibe_tier: str = "",
    npc_profile: Any = None,
    is_nsfw: bool = False,
    allows_flirt: bool = False,
    effective_privacy: str = "public",
    mutual_ties: Iterable[Mapping[str, Any] | str] | None = None,
) -> dict[str, Any]:
    """Resolve hybrid NPC initiative ('none' | 'bid' | 'direct_escalate') honoring pacing, privacy, virginity, and S0 cadence."""
    ctx = _build_initiative_context(
        session,
        contact,
        player_char=player_char,
        stage=stage,
        drive_state=drive_state,
        eligibility=eligibility,
        player_turn_mode=player_turn_mode,
        is_private_venue_now=is_private_venue_now,
        is_discreet_venue_now=is_discreet_venue_now,
        has_bystanders=has_bystanders,
        nearby_private_node=nearby_private_node,
        turn_number=turn_number,
        desire_room_mode=desire_room_mode,
        nearby_discreet_node=nearby_discreet_node,
        vibe_tier=vibe_tier,
        npc_profile=npc_profile,
        is_nsfw=is_nsfw,
        allows_flirt=allows_flirt,
        effective_privacy=effective_privacy,
        mutual_ties=mutual_ties,
    )

    if is_combat_or_live_enemies(ctx.sess) or ctx.elig.get("combat_suppressed"):
        return _build_initiative_result(s0_drive="none")
    composure_buffer_active = _is_post_combat_composure_active(ctx.sess, ctx.turn_number)
    safe_s0 = "none" if (ctx.blocked_ctx or composure_buffer_active) else _safe_s0_drive(ctx, default="none")
    if ctx.turn_mode == "player_declined":
        return _build_initiative_result(s0_drive=safe_s0)
    if ctx.turn_mode == "bid_accepted":
        return _build_initiative_result(
            mode="none",
            stage_target=ctx.stage_code,
            bluff_crack_triggered=ctx.bluff_cracked_now,
            s0_drive=safe_s0,
        )
    if ctx.turn_mode == "ask_partner_desire":
        return _resolve_ask_partner_desire(ctx)
    if ctx.turn_mode == "player_yielded":
        return _resolve_player_yielded(ctx)
    if player_escalated:
        return _resolve_escalated_pacing(ctx)

    pc_res = _resolve_post_climax_or_s6(ctx)
    if pc_res is not None:
        return pc_res

    if not composure_buffer_active:
        for resolver_fn in (
            _resolve_proactive_milestone_bid,
            _resolve_active_drive_step,
        ):
            res = resolver_fn(ctx)
            if res is not None:
                return res

    s0_res = _resolve_s0_cadence_bid(ctx, last_s0_bid_turn)
    if s0_res is not None:
        return s0_res

    return _build_initiative_result(
        mode="none",
        stage_target=ctx.stage_code,
        bluff_crack_triggered=ctx.bluff_cracked_now,
        s0_drive=safe_s0,
    )
