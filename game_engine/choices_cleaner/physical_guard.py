"""Universal 5-locale, partner-aware post-turn physical, clothing, and posture continuity guard for player choices.

Belongs here: dropping choices repeating already-completed weapon/garment/posture actions (for player or active partner)
and sanitizing obvious stale modifiers (e.g. 'gloved palm' -> 'bare palm') across en/pl/ms/de/zh when gloves are removed.
Does not belong here: SQLite persistence (`db/`) or intimate excitement progression (`mechanics/intimacy/`).
"""
from __future__ import annotations

import functools
import re
from typing import Any, Dict, Iterable, Mapping, Set

from content.data_paths import (
    load_physical_continuity_lexicon,
    register_catalog_cache_clear_hook,
)
from mechanics.characters.physical_state import (
    STATE_NONE,
    STATE_REMOVED,
    classify_holding_kind,
    extract_base_posture,
    find_player_actor_key,
    match_actor_key,
    normalize_garment_state,
    normalize_holding_is_empty,
)


def _compile_union(tokens: Iterable[str], *, allow_regex: bool = False) -> re.Pattern[str]:
    latin_parts: list[str] = []
    cjk_parts: list[str] = []
    for raw in tokens:
        t = str(raw or "").strip()
        if not t:
            continue
        if any("\u4e00" <= ch <= "\u9fff" for ch in t):
            cjk_parts.append(re.escape(t))
        else:
            latin_parts.append(t if (allow_regex and ("\\" in t or "(" in t)) else re.escape(t))
    branches: list[str] = []
    if latin_parts:
        branches.append(r"\b(?:" + "|".join(latin_parts) + r")\b")
    if cjk_parts:
        branches.append("(?:" + "|".join(cjk_parts) + ")")
    if not branches:
        return re.compile(r"(?!x)x")
    return re.compile("|".join(branches), re.IGNORECASE)


@functools.lru_cache(maxsize=1)
def _get_guard_lexicon() -> Dict[str, Any]:
    raw = load_physical_continuity_lexicon() or {}
    verb_groups = raw.get("verb_groups") or {}
    remove_re = _compile_union(verb_groups.get("remove") or (), allow_regex=True)
    stow_re = _compile_union(verb_groups.get("stow") or (), allow_regex=True)
    weapon_re = _compile_union(raw.get("weapon_nouns") or ())
    portable_re = _compile_union(list(raw.get("portable_prop_nouns") or ()) + list(raw.get("umbrella_nouns") or ()))

    slot_res: dict[str, re.Pattern[str]] = {}
    for slot, kws in (raw.get("slot_keywords") or {}).items():
        slot_res[str(slot).strip().lower()] = _compile_union(kws or ())

    raw_postures = raw.get("posture_patterns") or {}
    stand_pats = raw_postures.get("standing") or []
    sit_pats = raw_postures.get("seated") or []
    kneel_pats = raw_postures.get("kneeling") or []

    def _anchored_posture(pats: list[str]) -> re.Pattern[str]:
        if not pats:
            return re.compile(r"(?!x)x")
        parts = [f"(?:{p})" for p in pats if str(p).strip()]
        return re.compile(r"^\s*(?:" + "|".join(parts) + r")", re.IGNORECASE)

    partner_re = _compile_union(raw.get("partner_pronouns") or ("her", "his", "their"))
    self_re = _compile_union(raw.get("self_pronouns") or ("your", "my", "the"))

    glove_rewrites: list[tuple[re.Pattern[str], str, bool]] = []
    for entry in (raw.get("stale_glove_rewrites") or ()):
        if not isinstance(entry, Mapping):
            continue
        pat_s = str(entry.get("pattern") or "")
        repl_s = str(entry.get("replacement") or "")
        if not pat_s or not repl_s:
            continue
        glove_rewrites.append((re.compile(pat_s, re.IGNORECASE), repl_s, bool(entry.get("case_preserve_first"))))

    return {
        "remove_re": remove_re,
        "stow_re": stow_re,
        "weapon_re": weapon_re,
        "portable_re": portable_re,
        "slot_res": slot_res,
        "stand_re": _anchored_posture(stand_pats),
        "sit_re": _anchored_posture(sit_pats),
        "kneel_re": _anchored_posture(kneel_pats),
        "partner_re": partner_re,
        "self_re": self_re,
        "glove_rewrites": tuple(glove_rewrites),
    }


register_catalog_cache_clear_hook(_get_guard_lexicon.cache_clear)

_MOVING_TO_PROP_TOKENS: tuple[str, ...] = (
    "walk to", "head to", "move to", "step over to", "cross to", "across the", "beside the",
    "podejdź do", "idź do", "przejdź do", "berjalan ke", "pergi ke", "gehe zu", "geh zu", "走向", "走到",
)


def _apply_glove_rewrites(text: str, glove_rewrites: tuple[tuple[re.Pattern[str], str, bool], ...]) -> str:
    out = text
    for pat, repl, case_preserve in glove_rewrites:
        if not pat.search(out):
            continue
        if case_preserve:
            def _case_fn(m: re.Match[str], _r: str = repl) -> str:
                src = m.group(0)
                rendered = m.expand(_r)
                if src and src[0].isupper() and rendered:
                    return rendered[0].upper() + rendered[1:]
                return rendered
            out = pat.sub(_case_fn, out)
        else:
            out = pat.sub(repl, out)
    return out


def _extract_removed_slots(actor: Mapping[str, Any]) -> Set[str]:
    removed: Set[str] = set()
    cloth = actor.get("clothing") if isinstance(actor.get("clothing"), Mapping) else {}
    for slot, val in cloth.items():
        if val is None:
            continue
        if isinstance(val, Mapping):
            st_raw = str(val.get("state") or "")
        else:
            st_raw = str(val)
        if normalize_garment_state(st_raw) in (STATE_REMOVED, STATE_NONE):
            removed.add(str(slot).strip().lower())
    posture = str(actor.get("posture") or "")
    if re.search(r"\b(?:bare\s+hands?|free\s+of\s+gloves?|gołymi\s+dłońmi|tangan\s+kosong|bloße[n]?\s+hände[n]?)\b|光着手|赤手", posture, re.IGNORECASE):
        removed.add("gloves")
    return removed


def _targets_actor_by_name(label_low: str, actor_name: str) -> bool:
    nm_low = str(actor_name or "").strip().lower()
    if not nm_low or nm_low in ("player", "you", "hero"):
        return False
    if nm_low in label_low:
        return True
    parts = [p for p in nm_low.split() if len(p) >= 3]
    if parts and any(re.search(rf"\b{re.escape(p)}\b", label_low) if p.isascii() else (p in label_low) for p in parts):
        return True
    return False


def _is_redundant_or_contradictory_choice(
    label: str,
    *,
    holding_empty: bool,
    holding_kind: str,
    removed_slots: Set[str],
    base_posture: str,
    partner_states: list[tuple[str, Set[str], bool]],
    lex: Mapping[str, Any],
) -> bool:
    if not label:
        return False

    low = label.lower()
    has_remove_verb = bool(lex["remove_re"].search(label))
    has_stow_verb = bool(lex["stow_re"].search(label))
    mentions_weapon = bool(lex["weapon_re"].search(label))
    mentions_portable = bool(lex["portable_re"].search(label))
    has_partner_pron = bool(lex["partner_re"].search(label))
    has_self_pron = bool(lex["self_re"].search(label))

    moving_to_prop = any(k in low for k in _MOVING_TO_PROP_TOKENS)
    if not moving_to_prop:
        if base_posture == "standing" and lex["stand_re"].search(label):
            return True
        if base_posture == "seated" and lex["sit_re"].search(label):
            return True
        if base_posture == "kneeling" and lex["kneel_re"].search(label):
            return True

    # Resolve whether choice targets a specific partner actor
    explicit_partner_hit: tuple[str, Set[str], bool] | None = None
    for p_entry in partner_states:
        if _targets_actor_by_name(low, p_entry[0]):
            explicit_partner_hit = p_entry
            break

    targets_partner = bool(
        explicit_partner_hit is not None
        or (has_partner_pron and not has_self_pron and len(partner_states) == 1)
    )

    if targets_partner:
        p_target = explicit_partner_hit or (partner_states[0] if partner_states else None)
        if p_target is not None:
            _, p_removed, p_holding_empty = p_target
            if p_holding_empty and has_stow_verb and mentions_weapon:
                return True
            if has_remove_verb:
                for slot, s_re in lex["slot_res"].items():
                    if slot in p_removed and s_re.search(label):
                        return True
        return False

    # Player-targeted checks
    if holding_empty and has_stow_verb and (mentions_weapon or (mentions_portable and holding_kind == "empty")):
        return True
    if has_remove_verb and not (has_partner_pron and not has_self_pron):
        for slot, s_re in lex["slot_res"].items():
            if slot in removed_slots and s_re.search(label):
                return True
    return False


def filter_and_sanitize_physical_choices(
    choices: list[Any],
    phys_state: Mapping[str, Any] | None,
    *,
    party: list | None = None,
    session_id: int = 0,
    dialogue_partners: Iterable[str] | None = None,
) -> list[Any]:
    """Drop physically contradictory/redundant choices (player & active partner) and rewrite stale glove modifiers."""
    if not choices or not isinstance(choices, list) or not isinstance(phys_state, Mapping):
        return choices
    actors = phys_state.get("actors")
    if not isinstance(actors, Mapping) or not actors:
        return choices
    p_key = find_player_actor_key(dict(actors), party=party, session_id=session_id)
    if not p_key or not isinstance(actors.get(p_key), Mapping):
        return choices

    lex = _get_guard_lexicon()
    glove_rewrites = lex["glove_rewrites"]
    player_act = actors[p_key]
    p_hold_raw = player_act.get("holding")
    holding_empty = normalize_holding_is_empty(p_hold_raw)
    holding_kind = classify_holding_kind(p_hold_raw)
    removed_slots = _extract_removed_slots(player_act)
    base_posture = extract_base_posture(player_act.get("posture"))
    gloves_removed = "gloves" in removed_slots

    # Gather active dialogue partner physical states (zero SQL)
    partner_states: list[tuple[str, Set[str], bool]] = []
    seen_p: set[str] = set()
    if dialogue_partners:
        for dp_nm in dialogue_partners:
            dp_s = str(dp_nm or "").strip()
            if not dp_s or dp_s.lower() == "none":
                continue
            mk = match_actor_key(dp_s, dict(actors))
            if mk and mk != p_key and mk not in seen_p and isinstance(actors.get(mk), Mapping):
                seen_p.add(mk)
                p_obj = actors[mk]
                partner_states.append((mk, _extract_removed_slots(p_obj), normalize_holding_is_empty(p_obj.get("holding"))))
    elif len(actors) == 2:
        for a_k, a_v in actors.items():
            if a_k != p_key and isinstance(a_v, Mapping):
                partner_states.append((a_k, _extract_removed_slots(a_v), normalize_holding_is_empty(a_v.get("holding"))))

    kept: list[Any] = []
    dropped_substantive: list[Any] = []
    substantive_kept = 0
    for c in choices:
        if not isinstance(c, dict):
            kept.append(c)
            continue
        is_exit = bool(
            c.get("ends_dialogue")
            or str(c.get("intent") or "").strip().lower() == "dialogue_exit"
            or c.get("quest_resolution_action")
            or c.get("_python_verified_quest")
        )
        raw_lbl = str(c.get("label") or c.get("text") or "")
        new_lbl = _apply_glove_rewrites(raw_lbl, glove_rewrites) if gloves_removed else raw_lbl
        if is_exit:
            if new_lbl != raw_lbl:
                c_up = dict(c)
                c_up["label"] = new_lbl
                kept.append(c_up)
            else:
                kept.append(c)
            continue

        c_copy: Dict[str, Any] = dict(c) if new_lbl != raw_lbl else c
        if new_lbl != raw_lbl:
            c_copy["label"] = new_lbl
            if "text" in c_copy:
                c_copy["text"] = _apply_glove_rewrites(str(c_copy["text"]), glove_rewrites)

        if _is_redundant_or_contradictory_choice(
            new_lbl,
            holding_empty=holding_empty,
            holding_kind=holding_kind,
            removed_slots=removed_slots,
            base_posture=base_posture,
            partner_states=partner_states,
            lex=lex,
        ):
            dropped_substantive.append(c_copy)
            continue
        kept.append(c_copy)
        substantive_kept += 1

    # Never leave the player with zero substantive choices if originals existed
    if substantive_kept == 0 and dropped_substantive:
        return kept + dropped_substantive[:1]
    return kept
