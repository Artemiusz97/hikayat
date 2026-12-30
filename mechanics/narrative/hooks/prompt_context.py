"""System-aware Zone-3 opening prompt sections and choice directives for Living Starting Hooks."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
import re
from typing import Any

from content.scenario_data import is_non_combat_scenario, is_student_academic_session
from mechanics.narrative.hooks.personalizer import strip_stat_and_tag_leaks
from mechanics.narrative.hooks.schema import HydratedOpeningHook
from mechanics.narrative.scene.choice_director import extract_soft_build_synergy
from mechanics.phone.branding import scenario_has_smartphone

_OPENING_PACING_ALIASES: dict[str, str] = {
    "balanced": "adaptive",
    "default": "adaptive",
    "standard": "adaptive",
    "direct": "concise",
}
_OPENING_PACING_CUES: dict[str, str] = {
    "concise": "Keep choice labels brisk, scannable, and punchy—short concrete actions.",
    "adaptive": "Keep choice labels clear, evocative, and easy to scan—distinct concrete actions.",
    "novelistic": "Let choice labels carry vivid sensory tone and distinct voice while staying decisive and scannable.",
}

_BUILD_ANGLE_CUES: dict[str, str] = {
    "melee": "Favor close-quarters positioning, leverage, and physical presence.",
    "ranged": "Favor sightlines, distance control, and crisp cover-to-cover framing.",
    "magic": "Favor arcane/technical awareness, anomalies, and clever tactical manipulation.",
    "stealth": "Favor shadows, footing, eavesdropping, and low-profile escape routes.",
    "social": "Favor body language, subtext, leverage, and conversational momentum.",
}


def _extract_origin_mode(session: Mapping[str, Any]) -> str:
    direct = str(session.get("origin_mode") or "").strip()
    if direct:
        return direct
    extra = session.get("extra")
    if isinstance(extra, Mapping):
        return str(extra.get("origin_mode") or "").strip()
    return ""


def _resolve_starting_minute(hook_ctx: Mapping[str, Any], session: Mapping[str, Any]) -> int | None:
    for raw in (hook_ctx.get("starting_minute"), session.get("current_minute")):
        if isinstance(raw, bool) or raw is None:
            continue
        try:
            return int(raw) % 1440
        except (TypeError, ValueError):
            continue
    return None


def _phone_allowed(scen_key: str) -> bool:
    scen_clean = str(scen_key or "").strip()
    if not scen_clean:
        return True
    try:
        return bool(scenario_has_smartphone(scen_clean))
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        return True


def _format_live_threads_lines(live_threads: Any) -> list[str]:
    lines: list[str] = []
    if isinstance(live_threads, Mapping):
        labels: tuple[tuple[str, str], ...] = (
            ("macro_conflict", "Macro tension"),
            ("world_rumor", "Current rumor"),
            ("active_flashpoint", "Flashpoint"),
            ("weather_line", "Weather"),
            ("comfort_note", "Atmosphere"),
            ("festival_line", "Observance"),
            ("birthday_line", "Personal date"),
            ("semester_arc_line", "Campus arc"),
            ("class_countdown_line", "Schedule"),
            ("awakened_omen_line", "Underlying omen"),
        )
        for key, label in labels:
            val = strip_stat_and_tag_leaks(str(live_threads.get(key) or ""))
            if val:
                lines.append(f"- {label}: {val}")
    elif isinstance(live_threads, Sequence) and not isinstance(live_threads, (str, bytes)):
        for entry in live_threads:
            val = strip_stat_and_tag_leaks(str(entry or ""))
            if val:
                lines.append(f"- {val}")
    return lines


def _format_party_summary(party: Sequence[Any]) -> str:
    entries: list[str] = []
    for member in party or ():
        if not isinstance(member, Mapping):
            continue
        name = strip_stat_and_tag_leaks(str(member.get("name") or "").strip())
        if not name:
            continue
        role = strip_stat_and_tag_leaks(
            str(member.get("char_class") or member.get("class_name") or member.get("role") or "").strip()
        )
        entries.append(f"{name} ({role})" if role else name)
    return ", ".join(entries)


def build_opening_prompt_sections(
    hook_ctx: Mapping[str, Any],
    hydrated: HydratedOpeningHook,
    *,
    session: Mapping[str, Any],
    party: Sequence[Any],
) -> str:
    """Assemble concise, stat-free Zone-3 prompt sections from a hydrated opening hook."""
    sections: list[str] = []
    archetype = strip_stat_and_tag_leaks(str(hook_ctx.get("archetype") or "hub_launchpad").strip().lower())
    hook_text = strip_stat_and_tag_leaks(str(hook_ctx.get("hook") or ""))
    directive = strip_stat_and_tag_leaks(str(hook_ctx.get("directive") or ""))
    focal_point = strip_stat_and_tag_leaks(str(hook_ctx.get("focal_point") or ""))

    opening_lines: list[str] = [f"OPENING HOOK ({archetype.replace('_', ' ')}):"]
    if hook_text:
        opening_lines.append(f"- Premise: {hook_text}")
    if focal_point:
        opening_lines.append(f"- Focal point: {focal_point}")
    if directive:
        opening_lines.append(f"- Framing: {directive}")
    party_line = _format_party_summary(party)
    if party_line:
        opening_lines.append(f"- Lead & party: {party_line}")
    sections.append("\n".join(opening_lines))

    if hydrated.cast_bindings:
        cast_lines = ["HOOK CAST STAGING:"]
        for binding in hydrated.cast_bindings:
            nm = strip_stat_and_tag_leaks(binding.npc_name or binding.role or "Unnamed figure")
            role_txt = strip_stat_and_tag_leaks(binding.role or "")
            stage_txt = strip_stat_and_tag_leaks(binding.stage_role or "")
            detail_parts = [p for p in (role_txt, stage_txt) if p]
            line = f"- {nm}"
            if detail_parts:
                line += f" ({', '.join(detail_parts)})"
            mem_txt = strip_stat_and_tag_leaks(binding.memory_fact or "")
            if mem_txt:
                line += f" — {mem_txt}"
            cast_lines.append(line)
        sections.append("\n".join(cast_lines))

    granted_props = [p for p in hydrated.prop_results if p.granted and p.name]
    if granted_props:
        prop_lines = ["STARTING PROPS:"]
        for prop in granted_props:
            p_name = strip_stat_and_tag_leaks(prop.name)
            p_kind = strip_stat_and_tag_leaks(prop.kind.replace("_", " "))
            if p_name:
                prop_lines.append(f"- {p_name} ({p_kind})")
        if len(prop_lines) > 1:
            sections.append("\n".join(prop_lines))

    tactical = hydrated.tactical
    if tactical and str(tactical.mode or "none").strip().lower() != "none":
        tac_mode = strip_stat_and_tag_leaks(str(tactical.mode).replace("_", " "))
        tac_lines = [f"TACTICAL OPENING ({tac_mode}):"]
        if tactical.cover_prop:
            cover = strip_stat_and_tag_leaks(tactical.cover_prop)
            tier = strip_stat_and_tag_leaks(tactical.cover_tier)
            tac_lines.append(f"- Nearby cover: {cover} ({tier})" if tier else f"- Nearby cover: {cover}")
        if tactical.non_lethal_default:
            tac_lines.append("- Stakes: Keep confrontation non-lethal unless the player escalates.")
        if tactical.round1_intel_topic:
            tac_lines.append(f"- Observable tell: {strip_stat_and_tag_leaks(tactical.round1_intel_topic)}")
        if tactical.enemies:
            enemy_labels = [
                strip_stat_and_tag_leaks(str(e.get("name") or e.get("role") or e.get("template_hint") or "threat"))
                for e in tactical.enemies
                if isinstance(e, Mapping)
            ]
            enemy_labels = [lbl for lbl in enemy_labels if lbl]
            if enemy_labels:
                tac_lines.append(f"- Opposition present: {', '.join(enemy_labels)}")
        sections.append("\n".join(tac_lines))

    social = hydrated.social_summary if isinstance(hydrated.social_summary, Mapping) else {}
    scen_key = str((session or {}).get("scenario") or hook_ctx.get("scenario") or "").strip()
    social_lines: list[str] = []
    sms_count = int(social.get("sms_count") or 0)
    gossip_count = int(social.get("gossip_count") or 0)
    if sms_count > 0 and _phone_allowed(scen_key):
        social_lines.append("- Incoming message waiting for attention.")
    if gossip_count > 0:
        social_lines.append("- Fresh local chatter is already circulating.")
    if social.get("chemistry_applied"):
        social_lines.append("- Mutual spark and tension are already present in the air.")
    commitment_title = strip_stat_and_tag_leaks(str(social.get("commitment_title") or ""))
    if commitment_title:
        social_lines.append(f"- Upcoming commitment: {commitment_title}")
    if social_lines:
        sections.append("SOCIAL MOMENTUM:\n" + "\n".join(social_lines))

    thread_lines = _format_live_threads_lines(hydrated.live_threads)
    if thread_lines:
        sections.append("LIVE WORLD THREADS:\n" + "\n".join(thread_lines))

    phys = hydrated.initial_physical_state if isinstance(hydrated.initial_physical_state, Mapping) else {}
    phys_bits: list[str] = []
    for key, label in (("posture", "posture"), ("holding", "holding"), ("stance", "stance")):
        val = strip_stat_and_tag_leaks(str(phys.get(key) or ""))
        if val:
            phys_bits.append(f"{label}: {val}")
    if phys.get("is_wet"):
        phys_bits.append("damp from weather")
    if phys_bits:
        sections.append(f"OPENING PHYSICAL STATE:\n- {'; '.join(phys_bits)}")

    angle_key = str(hydrated.build_angle or "social").strip().lower()
    angle_cue = _BUILD_ANGLE_CUES.get(angle_key, _BUILD_ANGLE_CUES["social"])
    sections.append(f"BUILD LENS ({angle_key}): {angle_cue}")

    clean_cues = strip_stat_and_tag_leaks(str(hydrated.sanitized_visual_cues or ""))
    if clean_cues:
        sections.append(f"VISUAL CONTINUITY: {clean_cues}")

    sections.append("PROSE RULE: Depict stakes, gear, and tension purely through sensory detail with zero numeric mechanics or tags.")
    return "\n\n".join(sections)


def build_opening_choice_directive(
    hook_ctx: Mapping[str, Any],
    hydrated: HydratedOpeningHook,
    *,
    session: Mapping[str, Any],
    scen_key: str,
    pacing: str = "adaptive",
    char: Mapping[str, Any] | None = None,
    inventory: Sequence[Any] | None = None,
    spells: Sequence[Any] | None = None,
) -> str:
    """Build a system-aware directive guiding opening player choices without leaking stats or tags."""
    sess_map = session if isinstance(session, Mapping) else {}
    safe_scen = str(scen_key or sess_map.get("scenario") or "").strip()
    origin_mode = _extract_origin_mode(sess_map)
    angle_key = str(hydrated.build_angle or "social").strip().lower()
    tactical = hydrated.tactical
    tac_mode = str(tactical.mode or "none").strip().lower() if tactical else "none"
    social = hydrated.social_summary if isinstance(hydrated.social_summary, Mapping) else {}
    raw_pacing = str(pacing or "adaptive").strip().lower()
    eff_pacing = _OPENING_PACING_ALIASES.get(raw_pacing, raw_pacing)
    if eff_pacing not in _OPENING_PACING_CUES:
        eff_pacing = "adaptive"

    is_non_combat = False
    if safe_scen:
        try:
            is_non_combat = bool(is_non_combat_scenario(safe_scen))
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            is_non_combat = False

    directives: list[str] = [
        f"Tailor opening choices to a {angle_key} lead ({_BUILD_ANGLE_CUES.get(angle_key, _BUILD_ANGLE_CUES['social'])}).",
        "Offer four to five distinct strategic approaches grounded in the immediate scene (such as a bold move, a careful observation, a social exchange, a tactical maneuver, or a disengage angle).",
        "Obey the anti-directory rule: never emit bare 'Speak with' listings—every option must state a concrete stance, inquiry, proposal, or action.",
        _OPENING_PACING_CUES[eff_pacing],
    ]

    synergy_hint = extract_soft_build_synergy(
        char,
        inventory,
        spells=spells,
        is_non_combat=is_non_combat,
    )
    if synergy_hint:
        directives.append(f"Let one fitting option naturally reflect the lead's edge ({synergy_hint}).")

    if tac_mode == "tension_standoff":
        cover = strip_stat_and_tag_leaks(str(tactical.cover_prop or "nearby cover"))
        directives.append(
            f"Include a parley/de-escalation choice, a tactical move to take cover behind {cover}, and an observant probe or bold opening move."
        )
    elif tac_mode == "active_skirmish":
        cover = strip_stat_and_tag_leaks(str(tactical.cover_prop or "nearby cover"))
        if tactical.non_lethal_default:
            directives.append(
                f"Offer an immediate non-lethal strike or restraint, a move to take cover behind {cover}, and a parley or disengage option."
            )
        else:
            directives.append(
                f"Offer an immediate decisive action, a move to take cover behind {cover}, and a tactical parley, flank, or disengage option."
            )

    if int(social.get("sms_count") or 0) > 0 and _phone_allowed(safe_scen):
        directives.append("Include a choice to check or reply to the incoming SMS/message.")
    if int(social.get("gossip_count") or 0) > 0:
        directives.append("Include a choice to inspect or follow up on the circulating rumor.")

    granted_props = [p for p in hydrated.prop_results if p.granted and p.name]
    if granted_props:
        first_prop = strip_stat_and_tag_leaks(granted_props[0].name)
        if first_prop:
            directives.append(f"Include a choice that puts {first_prop} to immediate use.")

    if bool(hook_ctx.get("mature_only")) or bool(social.get("chemistry_applied")):
        directives.append(
            "Include a flirt/chemistry escalation choice or an option to relocate somewhere discreet with a willing adult partner."
        )

    is_academic = False
    try:
        is_academic = bool(is_student_academic_session(safe_scen, origin_mode))
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        is_academic = False
    if is_academic:
        start_min = _resolve_starting_minute(hook_ctx, sess_map)
        if start_min is not None and 420 <= start_min <= 540:
            directives.append(
                "Include a choice to head toward homeroom or check today's timetable before the bell."
            )
        else:
            directives.append("Keep an option tied to checking the class timetable or upcoming school schedule.")

    directives.append("Keep every choice grounded in the current scene with zero numeric stat, difficulty, or tag leaks.")
    cleaned = strip_stat_and_tag_leaks(" ".join(directives))
    cleaned = re.sub(r"\d+", "", cleaned)
    cleaned = cleaned.replace("%", "")
    cleaned = re.sub(r"(?:HP|MP|DC)", "", cleaned)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip()
    cleaned = re.sub(r"\s+([.,;:])", r"\1", cleaned)
    return cleaned


__all__ = [
    "build_opening_choice_directive",
    "build_opening_prompt_sections",
]
