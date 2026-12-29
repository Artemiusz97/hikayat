"""Zone 3 prompt directives and Option A visible drive label formatting (zero stat/enum leaks)."""
from __future__ import annotations

from collections.abc import Mapping
import re
from typing import Any

from mechanics.intimacy import normalize_demeanor_id, normalize_dynamic_id

from .constants import DEMEANOR_Z3_VOICES, DYNAMIC_Z3_STANCES, VISIBLE_DRIVE_STATES

_FORBIDDEN_Z3_TOKEN_RE = re.compile(
    r"\b(?:S[0-6]|wants_romance|lustful|afterglow|s0_drive|social_s0|relocate_private|relocate_discreet|"
    r"date_invite|romantic_confession|finish_me|round_two|direct_escalate|bluff_crack|DC|"
    r"warm_wrapup|cold_shoulder|focus_on_road|walked_away|active_steered_hook|all_talk_tease|"
    r"hook_type|vibe_tier|vibe_score|energy_band|provocative_voice_level|topic_stale|"
    r"liked_topic|disliked_topic|mutual_tie|sunny_clear|breeze_mild|fog_overcast|rain_storms|snow_cold)\b"
    r"|\b\d+(?:\.\d+)?%?",
    re.IGNORECASE,
)

_VISIBLE_DRIVE_FALLBACK_LABELS: dict[str, str] = {
    "wants_romance": "Wants Romance",
    "lustful": "Lustful",
    "afterglow": "Afterglow",
}

_S0_NATURAL_INTENT: dict[str, str] = {
    "curiosity": "strikes up curious conversation and asks a personal question about your past or thoughts",
    "companionship": "shares easy camaraderie, trading a warm remark or lighthearted anecdote about the day",
    "confiding": "lowers their guard slightly and confides a quiet worry or personal matter on their mind",
    "restless_activity": "gestures around with restless energy and suggests grabbing refreshments or doing something nearby together",
    "romantic_spark": "tests the waters with subtle, charged teasing and lingers noticeably closer than usual",
}


def _sanitize_z3_fragment(text: Any) -> str:
    cleaned = _FORBIDDEN_Z3_TOKEN_RE.sub("", str(text or ""))
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip(" :-,;.")
    return cleaned


def format_visible_drive_label(drive_state: Mapping[str, Any] | str | None) -> str:
    """Return UI Option-A pill label for visible romantic/intimate drives, or '' when hidden/neutral."""
    if isinstance(drive_state, Mapping):
        raw = str(drive_state.get("state") or "").strip().lower()
    else:
        raw = str(drive_state or "").strip().lower()
    if raw not in VISIBLE_DRIVE_STATES:
        return ""
    return _VISIBLE_DRIVE_FALLBACK_LABELS.get(raw, "")


_SCENE_POSITION_PROSE_MAP: dict[str, str] = {
    "oral_give_kneeling": "kneeling between their thighs",
    "oral_receive_kneeling": "kneeling before you",
    "oral_give_seated": "leaning back while receiving oral attention",
    "oral_mutual_69": "head-to-toe together",
    "manual_give_side": "close side-by-side",
    "cowgirl_riding": "straddling your lap",
    "seated_lap": "seated face-to-face on your lap",
    "missionary": "face-to-face with you above them",
    "from_behind_kneeling": "kneeling behind them",
    "from_behind_bent_over": "leaning over the surface from behind",
    "standing_from_behind": "standing closely behind them",
    "embrace_standing": "standing in a close embrace",
    "standing_close": "pressed close together standing",
    "side_by_side": "lying side by side",
    "reclining_foreplay": "reclining close together",
    "aftercare_cuddle": "resting together in close aftercare",
}


def format_stage_direction_z3(
    npc_name: str,
    *,
    stage_target: str,
    mode: str,
    want_label: str = "",
    scene_position: str = "",
) -> str:
    """Format a plain-prose [STAGE DIRECTION] cue when pre-turn initiative physically shifts scene closeness."""
    if mode != "direct_escalate":
        return ""
    safe_name = _sanitize_z3_fragment(npc_name) or "They"
    safe_want = _sanitize_z3_fragment(want_label)
    pos_phrase = _SCENE_POSITION_PROSE_MAP.get(str(scene_position or "").strip().lower(), "")
    pos_note = f" Reposition step-by-step into {pos_phrase} and emit an updated pose line." if pos_phrase else ""
    stage_key = str(stage_target or "").strip().upper()
    if stage_key == "S5":
        beat = (
            f"{safe_name} has already moved directly into active intercourse with mutual consent; "
            f"narrate that physical transition as happening right now while honoring player consent on the next turn.{pos_note}"
        )
    elif stage_key in ("S3", "S4"):
        beat = (
            f"{safe_name} has already taken physical initiative—closing distance, loosening layers, and guiding contact directly; "
            f"narrate the physical shift clearly in the present moment.{pos_note}"
        )
    else:
        beat = (
            f"{safe_name} closes the distance first with unmistakable romantic warmth and physical touch; "
            f"depict the shift directly in the present scene.{pos_note}"
        )
    if safe_want:
        beat = f"{beat} Concrete focus: {safe_want}."
    return f"[STAGE DIRECTION]: {beat}"


def format_drive_and_initiative_z3_directive(
    initiative_res: dict[str, Any],
    contact: dict[str, Any],
    *,
    stage: str,
    demeanor_id: str,
    dynamic_id: str,
    scene_position: str = "",
) -> str:
    """Format strictly Zone-3 natural prose framing using Demeanor voice, physical beat, and concrete want."""
    res = dict(initiative_res) if isinstance(initiative_res, Mapping) else {}
    c_dict = dict(contact) if isinstance(contact, Mapping) else {}
    npc_name = _sanitize_z3_fragment(c_dict.get("name") or "Partner") or "Partner"

    mode = str(res.get("mode") or "none").strip().lower()
    bid_type = str(res.get("bid_type") or "").strip().lower()
    bluff_crack = bool(res.get("bluff_crack_triggered"))
    want = res.get("want") if isinstance(res.get("want"), Mapping) else {}
    want_label = _sanitize_z3_fragment(want.get("want_label") or "")

    if mode == "none" and not bluff_crack and not want_label:
        return ""

    dem = normalize_demeanor_id(demeanor_id or "tender", default="tender")
    dyn = normalize_dynamic_id(dynamic_id or "reciprocal", default="reciprocal")
    voice_phrase = DEMEANOR_Z3_VOICES.get(dem, DEMEANOR_Z3_VOICES["tender"])
    stance_phrase = DYNAMIC_Z3_STANCES.get(dyn, DYNAMIC_Z3_STANCES["reciprocal"])

    target_loc = _sanitize_z3_fragment(res.get("target_location") or "")
    s0_key = str(res.get("s0_drive") or "").strip().lower()
    pos_phrase = _SCENE_POSITION_PROSE_MAP.get(str(scene_position or "").strip().lower(), "")
    stay_pos_note = (
        f" Keep {npc_name} grounded in the current position ({pos_phrase}) unless a coordinated transition is narrated."
        if (pos_phrase and mode != "direct_escalate")
        else ""
    )

    if mode == "direct_escalate":
        action_line = (
            f"{npc_name} takes decisive physical initiative right now—{stance_phrase}, "
            f"voiced through {voice_phrase}."
        )
    elif bid_type == "relocate_discreet":
        dest = target_loc or "a quieter corner nearby"
        action_line = (
            f"{npc_name} glances around at the nearby chatter and suggests slipping into {dest} for a quieter moment together, "
            f"speaking with {voice_phrase}."
        )
    elif bid_type == "relocate_private":
        dest = target_loc or "a quiet private room nearby"
        if res.get("partner_treating_love_hotel"):
            action_line = (
                f"{npc_name} draws close and insists on taking care of the room themselves so you can be truly alone at {dest}, "
                f"speaking with {voice_phrase}."
            )
        else:
            action_line = (
                f"{npc_name} draws close and invites you to slip away together to {dest} for privacy, "
                f"speaking with {voice_phrase}."
            )
    elif bid_type == "date_invite":
        action_line = (
            f"{npc_name} warmly invites you out for dedicated one-on-one time together, "
            f"expressed through {voice_phrase}."
        )
    elif bid_type == "romantic_confession":
        action_line = (
            f"{npc_name} earnestly confesses growing romantic feelings and opens the door for you to reciprocate, "
            f"conveyed with {voice_phrase}."
        )
    elif bid_type == "finish_me":
        action_line = (
            f"{npc_name} stays breathless and eager for their own release, guiding your hands, lips, or attention "
            f"while {stance_phrase} with {voice_phrase}.{stay_pos_note}"
        )
    elif bid_type == "round_two":
        action_line = (
            f"Still flushed from closeness, {npc_name} pulls back against you and hints at going again, "
            f"voiced with {voice_phrase}.{stay_pos_note}"
        )
    elif bid_type == "social_s0":
        natural_s0 = _S0_NATURAL_INTENT.get(s0_key, _S0_NATURAL_INTENT["companionship"])
        action_line = f"{npc_name} {natural_s0}, colored by {voice_phrase}."
    elif mode == "bid":
        action_line = (
            f"{npc_name} makes an unmistakable romantic or intimate invitation—{stance_phrase}, "
            f"expressed through {voice_phrase}.{stay_pos_note}"
        )
    else:
        action_line = f"{npc_name} reacts closely in the moment with {voice_phrase}.{stay_pos_note}"

    lines: list[str] = [f"[NPC DRIVE & INITIATIVE DIRECTIVE]: {action_line}"]

    if bluff_crack:
        lines.append(
            f"Under your direct response, {npc_name}'s bold bravado cracks into a hot blush and shy, flustered hesitation; "
            "soften their tempo into gentle, step-by-step closeness."
        )

    if mode == "direct_escalate":
        stage_dir = format_stage_direction_z3(
            npc_name,
            stage_target=str(res.get("stage_target") or stage),
            mode=mode,
            want_label=want_label,
            scene_position=scene_position,
        )
        if stage_dir:
            lines.append(stage_dir)

    if want_label:
        lines.append(f"[PARTNER CURRENT WANT]: {npc_name} — {want_label}")

    raw_hook = res.get("active_steered_hook")
    if isinstance(raw_hook, Mapping):
        h_type = str(raw_hook.get("hook_type") or "").strip().lower()
        h_label = _sanitize_z3_fragment(raw_hook.get("label") or "")
        if h_label:
            if h_type == "hobby":
                lines.append(
                    f"[STEERED TOPIC OPENING]: Have {npc_name} naturally steer toward their pastime ({h_label}) "
                    "and leave an inviting opening for you to catch the pass."
                )
            elif h_type == "disliked_topic":
                lines.append(
                    f"[STEERED TOPIC OPENING]: Have {npc_name} lightly vent about {h_label}, "
                    "inviting you to weigh in."
                )
            elif h_type == "mutual_tie":
                lines.append(
                    f"[STEERED TOPIC OPENING]: Have {npc_name} bring up someone you both know ({h_label}) "
                    "in passing and leave room to follow up."
                )
            elif h_type == "provocative":
                lines.append(
                    f"[STEERED TOPIC OPENING]: Have {npc_name} steer the banter with {h_label} "
                    "to playfully test your nerve."
                )
            else:
                lines.append(
                    f"[STEERED TOPIC OPENING]: Have {npc_name} bring up {h_label} enthusiastically "
                    "and ask for your take."
                )

    return "\n".join(lines)
