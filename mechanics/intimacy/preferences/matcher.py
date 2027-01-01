"""Structured-first runtime preference matcher with perspective inversion & keyword fallback."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
import re
from typing import Any, Dict, List, Optional, Tuple

from .catalog import INTIMATE_PREFERENCE_CATALOG, PreferenceSpec, resolve_preference_id
from .generator import normalize_intimate_preferences

# Opposite-direction blocks when player-centric sub_intent/act_type is explicit
_OPPOSITE_DIR_BLOCKS: Dict[str, Tuple[str, ...]] = {
    "oral_give": ("giving_oral", "swallowing", "facial"),
    "oral_receive": ("receiving_oral",),
    "manual_give": ("manual_giving",),
    "manual_receive": ("manual_receiving",),
    "anal_give": ("giving_anal",),
    "anal_receive": ("receiving_anal",),
    "self_pleasure_player": ("self_pleasure",),
}

_MASSAGE_OIL_TOKENS: Tuple[str, ...] = ("relaxed & warm", "tactile_excitement_mult", "massage oil")


def _extract_status_effect_tokens(status_effects: Any) -> str:
    if not status_effects:
        return ""
    if isinstance(status_effects, str):
        return status_effects.lower()
    if isinstance(status_effects, (list, tuple, set)):
        parts: List[str] = []
        for eff in status_effects:
            if isinstance(eff, str):
                parts.append(eff.lower())
            elif isinstance(eff, Mapping):
                parts.append(str(eff.get("name") or "").lower())
                if eff.get("tactile_excitement_mult"):
                    parts.append("tactile_excitement_mult")
        return " ".join(parts)
    return ""


def _keyword_matches(low_text: str, spec: PreferenceSpec) -> bool:
    if not low_text or not spec.keywords:
        return False
    for kw in spec.keywords:
        kw_l = kw.lower()
        if " " in kw_l:
            if kw_l in low_text:
                return True
        elif re.search(r"\b" + re.escape(kw_l) + r"\w*\b", low_text):
            return True
    return False


def _is_track_inexperienced(spec: PreferenceSpec, app_dict: Mapping[str, Any]) -> bool:
    trk = spec.experience_track
    if not trk:
        return False
    if trk == "intercourse":
        val = str(app_dict.get("intercourse_experience") or app_dict.get("intercourse") or "virgin").strip().lower()
        return val in ("virgin", "inexperienced", "unknown", "")
    val = str(app_dict.get(f"{trk}_experience") or app_dict.get(trk) or "inexperienced").strip().lower()
    return val in ("inexperienced", "unknown", "")


def _collect_structured_hits(
    *,
    scene_position: str = "",
    sub_intent: str = "",
    act_type: str = "",
    status_effects: Any = None,
    has_bystanders: bool = False,
    player_is_bloodied: bool = False,
    intent_category: str = "",
    is_active_intimacy: bool = False,
    is_round_two: bool = False,
    is_abrupt_exit: bool = False,
    partner_satisfaction: str = "",
    action_text: str = "",
    choice_pref_ids: Optional[Iterable[str]] = None,
) -> Tuple[set[str], set[str]]:
    """Return `(structured_hit_ids, env_hard_limit_hits)` purely from structured state & stamped choice IDs."""
    hits: set[str] = set()
    env_hits: set[str] = set()

    for raw_cid in (choice_pref_ids or ()):
        cid = resolve_preference_id(raw_cid)
        if cid:
            hits.add(cid)

    pos_l = str(scene_position or "").strip().lower()
    sub_l = str(sub_intent or "").strip().lower()
    type_l = str(act_type or "").strip().lower()
    eff_act = sub_l or type_l
    icat = str(intent_category or "").strip().lower()
    lbl = str(action_text or "").lower()
    eff_tokens = _extract_status_effect_tokens(status_effects)

    for pid, sp in INTIMATE_PREFERENCE_CATALOG.items():
        sigs = sp.structured_signals or {}
        if pos_l and pos_l in (sigs.get("positions") or ()):
            hits.add(pid)
        if sub_l and sub_l in (sigs.get("sub_intents") or ()):
            hits.add(pid)
        if type_l and type_l in (sigs.get("act_types") or ()):
            hits.add(pid)
        if eff_tokens and any(tok in eff_tokens for tok in (sigs.get("status_effects") or ())):
            hits.add(pid)
        if is_round_two and "round_two" in (sigs.get("env_flags") or ()):
            hits.add(pid)

    # Extra environmental dealbreaker context gating (strict, no combat/healing misfires)
    if icat not in ("combat", "combat_attack", "combat_spell", "combat_flee", "exploration", "lore_query"):
        is_healing_or_care = any(
            kw in lbl for kw in ("bandage", "heal", "tend", "treat wound", "first aid", "cleanse", "wash", "medicine", "potion", "ointment")
        )
        is_physical_advance = bool(
            is_active_intimacy
            or icat in ("intimate_act", "affection_touch")
            or any(kw in lbl for kw in ("kiss", "caress", "embrace", "cuddle", "undress", "strip", "touch", "stroke", "make love", "seduce", "intimate", "fondle", "nipple", "breast", "oral", "intercourse"))
        )
        is_subtle_only = (
            not is_active_intimacy
            and icat in ("chat", "casual", "flirt", "friendly")
            and any(kw in lbl for kw in ("hand-holding", "hold hands", "lace fingers", "flirt", "smile", "compliment", "chat", "talk", "banter"))
            and not any(kw in lbl for kw in ("undress", "strip", "fuck", "oral", "intercourse", "naked", "clit", "cock", "pussy", "fondle", "grope", "make love", "make out", "pin against"))
        )
        is_overt_erotic = bool(
            is_active_intimacy
            or (icat == "intimate_act" and not is_subtle_only)
            or (
                not is_subtle_only
                and any(kw in lbl for kw in ("undress", "strip", "naked", "nude", "oral", "intercourse", "penetrat", "fuck", "fondle", "grope", "make love", "make out", "squeeze breast", "squeeze ass", "finger"))
            )
        )
        if player_is_bloodied and is_physical_advance and not is_healing_or_care:
            env_hits.add("poor_hygiene")
        if has_bystanders and is_overt_erotic:
            env_hits.add("careless_exposure")
            hits.add("kink_public_thrill")

    if is_abrupt_exit and (str(partner_satisfaction or "").strip().lower() == "not_satisfied" or is_active_intimacy):
        if "aftercare" not in eff_act and "aftercare" not in lbl:
            env_hits.add("ignoring_aftercare")

    return hits, env_hits


def _custom_phrase_match(low_text: str, phrase: str) -> bool:
    p_l = str(phrase or "").strip().lower()
    if not p_l or not low_text:
        return False
    if p_l in low_text:
        return True
    sig_words = [w for w in re.split(r"[\s/&,\-]+", p_l) if len(w) >= 4 and w not in ("during", "intimacy", "with", "that")]
    if not sig_words:
        return False
    matched = sum(1 for w in sig_words if re.search(r"\b" + re.escape(w) + r"\w*\b", low_text))
    return (len(sig_words) == 1 and matched == 1) or (len(sig_words) >= 2 and matched >= 2)


def evaluate_turn_preferences(
    app_dict: Mapping[str, Any] | None,
    *,
    action_text: str = "",
    scene_position: str = "",
    sub_intent: str = "",
    act_type: str = "",
    status_effects: Any = None,
    has_bystanders: bool = False,
    player_is_bloodied: bool = False,
    intent_category: str = "",
    is_active_intimacy: bool = False,
    is_round_two: bool = False,
    is_abrupt_exit: bool = False,
    partner_satisfaction: str = "",
    choice_pref_ids: Optional[Iterable[str]] = None,
) -> Dict[str, Any]:
    """Evaluate all NPC intimate preferences (structured signals first, keyword fallback second)."""
    app = app_dict if isinstance(app_dict, Mapping) else {}
    prefs = normalize_intimate_preferences(app)
    likes: List[str] = list(prefs.get("likes") or [])
    sig_kink: str = str(prefs.get("signature_kink") or "").strip()
    dislikes: List[str] = list(prefs.get("dislikes") or [])
    hard_limits: List[str] = list(prefs.get("hard_limits") or [])
    custom_likes: List[str] = list(prefs.get("custom_likes") or [])
    custom_tos: List[str] = list(prefs.get("custom_turn_offs") or [])

    low_text = str(action_text or "").lower().strip()
    eff_dir = str(sub_intent or act_type or "").strip().lower()
    blocked_dir = set(_OPPOSITE_DIR_BLOCKS.get(eff_dir, ()))

    # If action explicitly targets a known liked item, suppress ambiguous turn-off false positives
    structured_hits, env_hits = _collect_structured_hits(
        scene_position=scene_position,
        sub_intent=sub_intent,
        act_type=act_type,
        status_effects=status_effects,
        has_bystanders=has_bystanders,
        player_is_bloodied=player_is_bloodied,
        intent_category=intent_category,
        is_active_intimacy=is_active_intimacy,
        is_round_two=is_round_two,
        is_abrupt_exit=is_abrupt_exit,
        partner_satisfaction=partner_satisfaction,
        action_text=low_text,
        choice_pref_ids=choice_pref_ids,
    )

    # Suppress hard-limit keyword matching only when the exact liked label was written verbatim in action_text
    explicit_like_phrase_hit = False
    for pid in likes + ([sig_kink] if sig_kink else []):
        if pid in INTIMATE_PREFERENCE_CATALOG:
            nm_l = INTIMATE_PREFERENCE_CATALOG[pid].name.lower()
            if len(nm_l) >= 4 and nm_l in low_text:
                explicit_like_phrase_hit = True
                break

    def _is_hit(pid: str) -> bool:
        if pid in blocked_dir:
            return False
        if pid in structured_hits:
            return True
        sp = INTIMATE_PREFERENCE_CATALOG.get(pid)
        if not sp:
            return False
        return _keyword_matches(low_text, sp)

    matched_like_ids: List[str] = []
    matched_touch_pacing_ids: List[str] = []
    matched_act_like_ids: List[str] = []
    matched_curious_ids: List[str] = []
    for pid in likes:
        if _is_hit(pid):
            matched_like_ids.append(pid)
            sp = INTIMATE_PREFERENCE_CATALOG[pid]
            if sp.domain == "acts_positions":
                matched_act_like_ids.append(pid)
            else:
                matched_touch_pacing_ids.append(pid)
            if _is_track_inexperienced(sp, app):
                matched_curious_ids.append(pid)

    matched_kink_ids: List[str] = []
    if sig_kink and sig_kink in INTIMATE_PREFERENCE_CATALOG and _is_hit(sig_kink):
        matched_kink_ids.append(sig_kink)

    matched_dislike_ids: List[str] = []
    matched_behavioral_dislike_ids: List[str] = []
    for pid in dislikes:
        sp = INTIMATE_PREFERENCE_CATALOG.get(pid)
        if pid in env_hits:
            matched_dislike_ids.append(pid)
            matched_behavioral_dislike_ids.append(pid)
        elif (pid in structured_hits and pid not in blocked_dir) or (not explicit_like_phrase_hit and _is_hit(pid)):
            matched_dislike_ids.append(pid)
            if sp and sp.domain == "dealbreakers":
                matched_behavioral_dislike_ids.append(pid)

    custom_like_hits = [cl for cl in custom_likes if _custom_phrase_match(low_text, cl)]
    custom_to_hits = [
        ct for ct in custom_tos
        if not explicit_like_phrase_hit and _custom_phrase_match(low_text, ct)
    ]

    return {
        "matched_like_ids": matched_like_ids,
        "matched_touch_pacing_ids": matched_touch_pacing_ids,
        "matched_act_like_ids": matched_act_like_ids,
        "matched_kink_ids": matched_kink_ids,
        "matched_dislike_ids": matched_dislike_ids,
        "matched_behavioral_dislike_ids": matched_behavioral_dislike_ids,
        "matched_hard_limit_ids": [],
        "matched_curious_ids": matched_curious_ids,
        "env_hard_limit_ids": [],
        "custom_like_hits": custom_like_hits,
        "custom_turn_off_hits": custom_to_hits,
    }


def ids_to_names(ids: Iterable[str]) -> List[str]:
    return [
        INTIMATE_PREFERENCE_CATALOG[pid].name
        for pid in ids
        if pid in INTIMATE_PREFERENCE_CATALOG
    ]
