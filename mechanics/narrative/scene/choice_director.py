"""Layer-2 deterministic Choice Director.

Owns zero-digit Z3 ``[CHOICE FOCUS]`` prompt guidance, soft build-synergy
extraction, stat-aware multilingual recent-action near-repeat detection, and
contextual Band 3 dialogue utility gating and capping.

Pure Layer 2: stdlib + ``typing`` + ``dataclasses`` + ``re`` only.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Mapping, Sequence

_VALID_PACINGS: tuple[str, ...] = ("concise", "adaptive", "novelistic")
_PACING_ALIASES: dict[str, str] = {
    "balanced": "adaptive",
    "default": "adaptive",
    "standard": "adaptive",
    "direct": "concise",
}
_TARGET_CHOICE_RANGES: dict[str, str] = {
    "concise": "compact reactive set",
    "adaptive": "focused story-first set",
    "novelistic": "varied scene-rich set",
}

_VALID_FRICTION_EVENTS = frozenset({
    "none",
    "reset",
    "warning",
    "pressure",
    "scene_breach",
})

_ATTR_ORDER: tuple[str, ...] = ("STR", "PER", "END", "CHA", "INT", "AGI", "LUK")
_ATTR_CUES_COMBAT: dict[str, str] = {
    "STR": "might/leverage",
    "PER": "keen observation",
    "END": "endurance/composure",
    "CHA": "charm/poise",
    "INT": "deduction/wit",
    "AGI": "agility/sleight",
    "LUK": "bold gambles",
}
_ATTR_CUES_NON_COMBAT: dict[str, str] = {
    "STR": "grit/physical poise",
    "PER": "keen observation",
    "END": "endurance/composure",
    "CHA": "charm/poise",
    "INT": "deduction/wit",
    "AGI": "quick reflex",
    "LUK": "bold gambles",
}

_TRASH_TYPES = frozenset({
    "trash",
    "junk",
    "scrap",
    "rubbish",
    "garbage",
    "debris",
    "vendor_trash",
})
_TRASH_NAME_RE = re.compile(
    r"\b(?:trash|junk|rubbish|garbage|lint|broken shard|bent nail|torn rag|"
    r"scrap|debris|muddy pebble|empty bottle|useless|worthless)\b",
    re.IGNORECASE,
)

_COMBAT_GEAR_TYPES = frozenset({
    "weapon",
    "weapons",
    "main_weapon",
    "off_hand_weapon",
    "main_hand",
    "off_hand",
    "shield",
    "armor",
    "armour",
    "chest",
    "breastplate",
    "cuirass",
    "helmet",
    "helm",
    "greaves",
    "gauntlets",
    "plate",
    "chainmail",
    "firearm",
    "gun",
    "combat_gear",
    "combat_only",
})
_COMBAT_GEAR_NAME_RE = re.compile(
    r"\b(?:sword|greatsword|longsword|broadsword|shortsword|katana|rapier|"
    r"scimitar|dagger|knife|blade|cleaver|axe|hatchet|hammer|warhammer|mace|"
    r"club|spear|halberd|lance|pike|trident|bow|crossbow|longbow|shortbow|"
    r"gun|pistol|revolver|rifle|shotgun|blaster|cannon|shield|buckler|aegis|"
    r"armor|armour|breastplate|cuirass|chainmail|ringmail|scalemail|platemail|"
    r"pauldron|greaves|gauntlets?|weapon)\b",
    re.IGNORECASE,
)

_UTILITY_ITEM_TYPES = frozenset({
    "key",
    "key_item",
    "quest",
    "quest_item",
    "tool",
    "utility",
    "gadget",
    "consumable",
    "keepsake",
    "clue",
    "document",
    "instrument",
})
_UTILITY_ITEM_NAME_RE = re.compile(
    r"\b(?:key|keycard|lockpick|kit|lens|magnifier|compass|journal|notebook|"
    r"sketchbook|diary|badge|pass|permit|scroll|tome|letter|note|map|lantern|"
    r"torch|rope|hook|charm|talisman|amulet|signet|ring|watch|camera|phone|"
    r"cyberdeck|scanner|flask|tonic|salve|tea|ticket|seal|relic|flute|bell|"
    r"quill|mirror|vial|herb|incense|umbrella|glasses|spectacles|grapple)\b",
    re.IGNORECASE,
)

_OFFENSIVE_SPELL_TAGS = frozenset({
    "attack",
    "damage",
    "offensive",
    "combat",
    "combat_only",
    "aoe",
    "nuke",
    "strike",
    "blast",
    "destructive",
})
_OFFENSIVE_SPELL_NAME_RE = re.compile(
    r"\b(?:fireball|lightning bolt|ice shard|meteor|slash|smite|"
    r"arcane missile|eldritch blast|elder blast|thunderwave|hellfire|"
    r"flame strike|frostbite|magic missile|shadow bolt|bolt|blast|beam)\b",
    re.IGNORECASE,
)
_UTILITY_SPELL_TAGS = frozenset({
    "utility",
    "non_combat",
    "divination",
    "illusion",
    "exploration",
    "social",
    "detection",
    "stealth",
    "ward",
    "light",
    "charm",
    "mending",
    "support",
    "control",
    "calm",
})
_UTILITY_SPELL_NAME_RE = re.compile(
    r"\b(?:detect|whisper|ward|warding|light|lantern|glow|reveal|scry|sense|"
    r"unlock|disguise|calm|soothe|translate|identify|mend|mending|link|"
    r"clairvoyance|telekinesis|feather|silence|veil|pulse)\b",
    re.IGNORECASE,
)

_INTERNAL_JSON_TAG_START_RE = re.compile(
    r"\[(?:GEAR|ITEM|CONSUMABLE|SPELLBOOK)_JSON\b",
    re.IGNORECASE,
)
_INTERNAL_JSON_WORD_RE = re.compile(
    r"\b(?:GEAR_JSON|ITEM_JSON|CONSUMABLE_JSON|SPELLBOOK_JSON)\b",
    re.IGNORECASE,
)
_FORBIDDEN_UPPER_TOKEN_RE = re.compile(r"\b(?:HP|MP|DC)\b")
_FORBIDDEN_UPPER_ANY_RE = re.compile(r"(?:HP|MP|DC)")

_LATIN_TOKEN_RE = re.compile(r"[a-z\u00c0-\u024f]+")
_CJK_RUN_RE = re.compile(r"[\u4e00-\u9fff]+")
_NORM_STRIP_RE = re.compile(r"[^\w\u4e00-\u9fff]+")

_STOPWORDS = frozenset({
    "about",
    "after",
    "again",
    "against",
    "before",
    "behind",
    "below",
    "between",
    "carefully",
    "closely",
    "could",
    "down",
    "from",
    "have",
    "into",
    "just",
    "more",
    "near",
    "over",
    "quietly",
    "should",
    "some",
    "still",
    "that",
    "their",
    "them",
    "then",
    "there",
    "these",
    "they",
    "this",
    "through",
    "under",
    "very",
    "what",
    "when",
    "where",
    "which",
    "while",
    "will",
    "with",
    "would",
    "your",
    "once",
    "back",
})

_EXCLUDED_FREE_INTENTS = frozenset({
    "movement",
    "dialogue_exit",
    "redress",
    "pickup_item",
})
_PRIVACY_SUB_INTENTS = frozenset({
    "privacy_nudge",
    "relocate_discreet",
    "relocate_private",
})
_REPEAT_OVERLAP_MIN = 2
_REPEAT_OVERLAP_RATIO = 0.70
_AVOID_MAX_HINTS = 2
_AVOID_MAX_CHARS = 44


@dataclass(frozen=True)
class ChoiceFocusProfile:
    """Deterministic choice-focus profile emitted into Z3 closing reminders."""

    focus_mode: str
    outcome_reaction: str
    friction_event: str
    build_synergy_hint: str
    avoid_repeat_hints: tuple[str, ...]
    target_choice_range: str
    compact_directive: str


def _read_attr_or_key(obj: Any, key: str, default: Any = None) -> Any:
    if obj is None:
        return default
    if isinstance(obj, Mapping):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _safe_int(val: Any, default: int = 0) -> int:
    if val is None or isinstance(val, bool):
        return default
    try:
        return int(val)
    except (TypeError, ValueError, OverflowError):
        return default


def _safe_float(val: Any, default: float | None = None) -> float | None:
    if val is None or isinstance(val, bool):
        return default
    try:
        return float(val)
    except (TypeError, ValueError, OverflowError):
        return default


def _normalize_pacing(raw: str | None) -> str:
    val = str(raw or "").strip().lower()
    val = _PACING_ALIASES.get(val, val)
    return val if val in _VALID_PACINGS else "adaptive"


def _normalize_tier(raw: Any) -> str:
    cleaned = str(raw or "").strip().lower().replace("-", "_").replace(" ", "_")
    if cleaned in ("crit_success", "critical_success"):
        return "crit_success"
    if cleaned in ("crit_fail", "critical_failure", "critical_fail"):
        return "crit_fail"
    if cleaned in ("fail", "failure"):
        return "fail"
    if cleaned in ("partial_success", "pyrrhic_success", "mixed_success"):
        return "partial_success"
    if cleaned == "success":
        return "success"
    if cleaned == "free":
        return "free"
    return ""


def _strip_tagged_json_blocks(text: str) -> str:
    """Remove bracketed ``[ITEM_JSON...]`` / ``[GEAR_JSON...]`` / ``[SPELLBOOK_JSON...]`` blocks."""
    out: list[str] = []
    pos = 0
    length = len(text)
    while pos < length:
        match = _INTERNAL_JSON_TAG_START_RE.search(text, pos)
        if match is None:
            out.append(text[pos:])
            break
        out.append(text[pos : match.start()])
        depth = 0
        idx = match.start()
        while idx < length:
            ch = text[idx]
            if ch == "[":
                depth += 1
            elif ch == "]":
                depth -= 1
                if depth == 0:
                    idx += 1
                    break
            idx += 1
        out.append(" ")
        pos = idx
    return "".join(out)


def _sanitize_plain_text(raw: Any, *, strip_brackets: bool = True) -> str:
    """Strip internal JSON tags, digits, %, and HP/MP/DC tokens cleanly."""
    if raw is None:
        return ""
    text = _strip_tagged_json_blocks(str(raw))
    text = _INTERNAL_JSON_WORD_RE.sub(" ", text)
    if strip_brackets:
        text = text.replace("[", " ").replace("]", " ")
    text = re.sub(r"\d+", " ", text)
    text = text.replace("%", " ")
    text = _FORBIDDEN_UPPER_TOKEN_RE.sub(" ", text)
    text = _FORBIDDEN_UPPER_ANY_RE.sub("", text)
    text = re.sub(r"\(\s*\)", " ", text)
    text = re.sub(r"\s+", " ", text).strip(" ,;:-/|")
    return text


def _collect_string_tags(entry: Mapping[str, Any]) -> set[str]:
    tags: set[str] = set()
    for key in ("category", "item_type", "type", "slot", "equip_slot", "rarity", "school", "kind", "role", "usage"):
        val = entry.get(key)
        if isinstance(val, str) and val.strip():
            tags.add(val.strip().lower().replace("-", "_").replace(" ", "_"))
    raw_tags = entry.get("tags")
    if isinstance(raw_tags, Sequence) and not isinstance(raw_tags, (str, bytes)):
        for tag in raw_tags:
            if isinstance(tag, str) and tag.strip():
                tags.add(tag.strip().lower().replace("-", "_").replace(" ", "_"))
    return tags


def _extract_vocation(char: Mapping[str, Any]) -> str:
    for key in ("char_class", "class", "vocation", "archetype", "background", "occupation", "role"):
        raw = char.get(key)
        if isinstance(raw, str) and raw.strip():
            cleaned = _sanitize_plain_text(raw)
            if cleaned:
                return cleaned
    return ""


def _extract_top_stat_cue(char: Mapping[str, Any], *, is_non_combat: bool) -> str:
    stats_source: Mapping[str, Any] = char
    raw_stats = char.get("stats")
    if isinstance(raw_stats, Mapping) and raw_stats:
        stats_source = raw_stats

    lowered_map: dict[str, Any] = {}
    for k, v in stats_source.items():
        if isinstance(k, str):
            lowered_map[k.strip().upper()] = v

    best_attr = ""
    best_val: float = 0.0
    for attr in _ATTR_ORDER:
        val = _safe_float(lowered_map.get(attr), None)
        if val is not None and val > best_val:
            best_val = val
            best_attr = attr

    if not best_attr:
        return ""
    table = _ATTR_CUES_NON_COMBAT if is_non_combat else _ATTR_CUES_COMBAT
    return table.get(best_attr, "")


def _extract_item_name(item: Any) -> str:
    if isinstance(item, str):
        return item
    if isinstance(item, Mapping):
        for key in ("name", "label", "title", "item_name"):
            val = item.get(key)
            if isinstance(val, str) and val.strip():
                return val
    return ""


def _select_synergy_items(
    inventory: Sequence[Any] | None,
    *,
    is_non_combat: bool,
    max_items: int,
) -> list[str]:
    eff_max = max(0, _safe_int(max_items, 2))
    if not inventory or eff_max == 0:
        return []

    ranked: list[tuple[int, int, str]] = []
    seen: set[str] = set()
    for idx, item in enumerate(inventory):
        if item is None:
            continue
        raw_name = _extract_item_name(item)
        if not raw_name:
            continue

        tags: set[str] = set()
        if isinstance(item, Mapping):
            if bool(item.get("is_trash")) or bool(item.get("trash")):
                continue
            tags = _collect_string_tags(item)

        clean_name = _sanitize_plain_text(raw_name)
        if not clean_name:
            continue
        if (tags & _TRASH_TYPES) or _TRASH_NAME_RE.search(clean_name):
            continue
        if is_non_combat and ((tags & _COMBAT_GEAR_TYPES) or _COMBAT_GEAR_NAME_RE.search(clean_name)):
            continue

        dedupe_key = clean_name.lower()
        if dedupe_key in seen:
            continue
        seen.add(dedupe_key)

        is_utility = bool(
            (isinstance(item, Mapping) and (item.get("is_key_item") or item.get("is_utility")))
            or (tags & _UTILITY_ITEM_TYPES)
            or _UTILITY_ITEM_NAME_RE.search(clean_name)
        )
        priority = 0 if is_utility else 1
        ranked.append((priority, idx, clean_name))

    ranked.sort(key=lambda tup: (tup[0], tup[1]))
    return [name for _, _, name in ranked[:eff_max]]


def _has_nonzero_damage(raw: Any) -> bool:
    if raw is None or isinstance(raw, bool):
        return False
    if isinstance(raw, (int, float)):
        return float(raw) > 0.0
    if isinstance(raw, str):
        cleaned = raw.strip().lower()
        if cleaned in ("", "0", "0.0", "none", "null", "false"):
            return False
        parsed = _safe_float(cleaned, None)
        return (parsed > 0.0) if parsed is not None else True
    return False


def _select_utility_spell(spells: Sequence[Any] | None) -> str:
    if not spells:
        return ""

    candidates: list[tuple[int, int, str]] = []
    for idx, spell in enumerate(spells):
        if spell is None:
            continue
        if isinstance(spell, str):
            raw_name = spell
            tags: set[str] = set()
            explicit_utility = False
            explicit_combat = False
            has_damage = False
        elif isinstance(spell, Mapping):
            raw_name = str(spell.get("name") or spell.get("label") or spell.get("title") or "")
            tags = _collect_string_tags(spell)
            explicit_utility = bool(spell.get("is_utility") or spell.get("non_combat"))
            explicit_combat = bool(spell.get("is_combat") or spell.get("combat_only"))
            has_damage = _has_nonzero_damage(spell.get("damage")) or _has_nonzero_damage(
                spell.get("base_damage")
            )
        else:
            continue

        clean_name = _sanitize_plain_text(raw_name)
        if not clean_name:
            continue
        if explicit_combat:
            continue
        if not explicit_utility and (has_damage or (tags & _OFFENSIVE_SPELL_TAGS) or _OFFENSIVE_SPELL_NAME_RE.search(clean_name)):
            continue

        is_marked_utility = bool(
            explicit_utility
            or (tags & _UTILITY_SPELL_TAGS)
            or _UTILITY_SPELL_NAME_RE.search(clean_name)
        )
        candidates.append((0 if is_marked_utility else 1, idx, clean_name))

    if not candidates:
        return ""
    candidates.sort(key=lambda tup: (tup[0], tup[1]))
    return candidates[0][2]


def extract_soft_build_synergy(
    char: Mapping[str, Any] | None,
    inventory: Sequence[Any] | None = None,
    *,
    spells: Sequence[Any] | None = None,
    is_non_combat: bool = False,
    max_items: int = 2,
) -> str:
    """Extract a concise, zero-digit qualitative build-synergy hint."""
    if not isinstance(char, Mapping) or not char:
        return ""

    vocation = _extract_vocation(char)
    stat_cue = _extract_top_stat_cue(char, is_non_combat=is_non_combat)
    items = _select_synergy_items(inventory, is_non_combat=is_non_combat, max_items=max_items)
    utility_spell = _select_utility_spell(spells)

    parts: list[str] = []
    if vocation and stat_cue:
        parts.append(f"{vocation} ({stat_cue})")
    elif vocation:
        parts.append(vocation)
    elif stat_cue:
        parts.append(stat_cue)
    if items:
        parts.append(f"gear: {', '.join(items)}")
    if utility_spell:
        parts.append(f"spell: {utility_spell}")
    return "; ".join(parts)


def _sanitize_avoid_hints(recent_actions: Sequence[str] | None) -> tuple[str, ...]:
    if not recent_actions:
        return ()
    hints: list[str] = []
    seen: set[str] = set()
    for raw in recent_actions:
        if not isinstance(raw, str):
            continue
        cleaned = _sanitize_plain_text(raw)
        if not cleaned:
            continue
        if len(cleaned) > _AVOID_MAX_CHARS:
            clipped = cleaned[:_AVOID_MAX_CHARS].rsplit(" ", 1)[0].strip()
            cleaned = clipped if clipped else cleaned[:_AVOID_MAX_CHARS].strip()
        key = cleaned.lower()
        if not key or key in seen:
            continue
        seen.add(key)
        hints.append(cleaned)
        if len(hints) >= _AVOID_MAX_HINTS:
            break
    return tuple(hints)


def _sanitize_cost_tag(raw: Any) -> str:
    if not isinstance(raw, str):
        return ""
    cleaned = _sanitize_plain_text(raw).lower()
    cleaned = re.sub(r"[^a-z_+ ]+", "", cleaned).strip()
    return "" if cleaned in ("", "none") else cleaned


def _finalize_directive(inner_parts: Sequence[str]) -> str:
    inner = " | ".join(p for p in inner_parts if p)
    inner = _sanitize_plain_text(inner)
    if not inner:
        inner = "mode=open"
    return f"[CHOICE FOCUS: {inner}]"


def build_choice_focus_directive(
    *,
    outcome_resolution: Any = None,
    recent_actions: Sequence[str] | None = None,
    char: Mapping[str, Any] | None = None,
    inventory: Sequence[Any] | None = None,
    spells: Sequence[Any] | None = None,
    is_non_combat: bool = False,
    scene_mode: str = "exploration",
    pacing: str = "adaptive",
    in_active_intimacy: bool = False,
    in_combat: bool = False,
    is_desire_setup: bool = False,
    is_retry: bool = False,
) -> ChoiceFocusProfile:
    """Build a deterministic zero-digit Z3 ``[CHOICE FOCUS]`` profile."""
    _ = is_retry
    eff_pacing = _normalize_pacing(pacing)
    target_range = _TARGET_CHOICE_RANGES[eff_pacing]
    norm_scene_mode = str(scene_mode or "exploration").strip().lower()
    if norm_scene_mode == "dialogue":
        focus_mode = "dialogue"
    elif norm_scene_mode == "opening":
        focus_mode = "opening"
    else:
        focus_mode = "open"

    if in_combat or in_active_intimacy or is_desire_setup:
        return ChoiceFocusProfile(
            focus_mode=focus_mode,
            outcome_reaction="none",
            friction_event="none",
            build_synergy_hint="",
            avoid_repeat_hints=(),
            target_choice_range=target_range,
            compact_directive="",
        )

    raw_tier = _read_attr_or_key(outcome_resolution, "primary_tier", "")
    primary_tier = _normalize_tier(raw_tier)
    is_pyrrhic = bool(_read_attr_or_key(outcome_resolution, "is_pyrrhic", False)) or (
        primary_tier == "partial_success"
    )
    raw_friction = str(_read_attr_or_key(outcome_resolution, "friction_event", "") or "").strip().lower()
    friction_event = raw_friction if raw_friction in _VALID_FRICTION_EVENTS else "none"
    cost_tag = _sanitize_cost_tag(_read_attr_or_key(outcome_resolution, "cost_summary_tag", ""))

    if friction_event == "scene_breach":
        outcome_reaction = "scene_breach"
        reaction_cue = "crisis pivot — contain breach, escape, bargain, or exploit distraction; no casual repeat attempts"
    elif is_pyrrhic:
        outcome_reaction = "pyrrhic_success"
        reaction_cue = "cost-reactive follow-up — address active setback, press earned win, or shift approach"
    elif primary_tier in ("fail", "crit_fail"):
        outcome_reaction = "fail_forward"
        reaction_cue = "pivot-angle fail-forward — change approach, use another prop or tool, de-escalate, or disengage; do not repeat the failed angle verbatim"
    else:
        outcome_reaction = "hook_forward"
        reaction_cue = "build directly on the fresh hook opened in the current scene"

    build_hint = extract_soft_build_synergy(
        char,
        inventory,
        spells=spells,
        is_non_combat=is_non_combat,
    )
    avoid_hints: tuple[str, ...] = ()
    if focus_mode != "dialogue":
        avoid_hints = _sanitize_avoid_hints(recent_actions)

    parts: list[str] = [
        f"mode={focus_mode}",
        f"set={target_range}",
        f"react={outcome_reaction} ({reaction_cue})",
    ]
    if cost_tag and outcome_reaction != "hook_forward":
        parts.append(f"cost={cost_tag}")
    if focus_mode == "dialogue" and (is_pyrrhic or friction_event == "scene_breach"):
        parts.append(
            "seed_tint=tint dealt topic_id seed labels with the fresh concession, tension, or setback while keeping exact topic_id and category metadata"
        )
    if build_hint:
        parts.append(f"build=let one fitting option lean on {build_hint} when natural")
    if focus_mode != "dialogue" and avoid_hints:
        parts.append(f"avoid={'; '.join(avoid_hints)}")

    return ChoiceFocusProfile(
        focus_mode=focus_mode,
        outcome_reaction=outcome_reaction,
        friction_event=friction_event,
        build_synergy_hint=build_hint,
        avoid_repeat_hints=avoid_hints,
        target_choice_range=target_range,
        compact_directive=_finalize_directive(parts),
    )


def _normalize_label_for_eq(text: str) -> str:
    return _NORM_STRIP_RE.sub(" ", str(text or "").strip().lower()).strip()


def _prepare_ignore_names(ignore_names: Sequence[str]) -> tuple[list[str], set[str]]:
    cleaned_names: list[str] = []
    ignore_tokens: set[str] = set()
    for raw in ignore_names or ():
        if not isinstance(raw, str):
            continue
        norm = raw.strip().lower()
        if not norm:
            continue
        cleaned_names.append(norm)
        for tok in _LATIN_TOKEN_RE.findall(norm):
            if len(tok) >= 2:
                ignore_tokens.add(tok)
    cleaned_names.sort(key=len, reverse=True)
    return cleaned_names, ignore_tokens


def _strip_ignored_names(text_low: str, names_sorted: Sequence[str]) -> str:
    result = text_low
    for name_low in names_sorted:
        if _CJK_RUN_RE.search(name_low):
            result = result.replace(name_low, " ")
        else:
            pattern = rf"(?<!\w){re.escape(name_low)}(?!\w)"
            result = re.sub(pattern, " ", result)
    return result


def _tokenize_for_repeat(
    text: str,
    names_sorted: Sequence[str],
    ignore_tokens: set[str],
) -> set[str]:
    stripped = _strip_ignored_names(str(text or "").strip().lower(), names_sorted)
    tokens: set[str] = set()
    for word in _LATIN_TOKEN_RE.findall(stripped):
        if len(word) >= 4 and word not in _STOPWORDS and word not in ignore_tokens:
            tokens.add(word)
    for run in _CJK_RUN_RE.findall(stripped):
        if len(run) >= 2:
            for idx in range(len(run) - 1):
                tokens.add(run[idx : idx + 2])
    return tokens


def _normalize_stat(raw: Any) -> str:
    return str(raw or "").strip().upper()


def is_near_repeat_of_recent_action(
    candidate_label: str,
    recent_entries: Sequence[Mapping[str, Any] | str],
    *,
    candidate_stat: str = "",
    ignore_names: Sequence[str] = (),
) -> bool:
    """Return True when ``candidate_label`` repeats a recent action without a permitted pivot."""
    cand_eq = _normalize_label_for_eq(candidate_label)
    if not cand_eq or not recent_entries:
        return False

    names_sorted, ignore_tokens = _prepare_ignore_names(ignore_names)
    cand_tokens = _tokenize_for_repeat(candidate_label, names_sorted, ignore_tokens)
    cand_stat = _normalize_stat(candidate_stat)

    for entry in recent_entries:
        if isinstance(entry, str):
            entry_label = entry
            entry_stat = ""
            entry_tier = ""
            entry_intent = ""
        elif isinstance(entry, Mapping):
            entry_label = str(entry.get("label") or entry.get("action") or entry.get("text") or "")
            entry_stat = _normalize_stat(entry.get("stat"))
            raw_tier = entry.get("tier")
            if not raw_tier:
                raw_tier = _read_attr_or_key(entry.get("check"), "tier", "")
            entry_tier = _normalize_tier(raw_tier)
            entry_intent = str(entry.get("intent") or entry.get("sub_intent") or "").strip().lower()
        else:
            continue

        entry_eq = _normalize_label_for_eq(entry_label)
        if not entry_eq:
            continue

        if (
            entry_stat in ("NONE", "FREE", "")
            and entry_tier in ("", "free")
            and entry_intent in _EXCLUDED_FREE_INTENTS
        ):
            continue

        is_similar = False
        if cand_eq == entry_eq:
            is_similar = True
        elif cand_tokens:
            entry_tokens = _tokenize_for_repeat(entry_label, names_sorted, ignore_tokens)
            if entry_tokens:
                overlap = cand_tokens & entry_tokens
                denom = max(1, min(len(cand_tokens), len(entry_tokens)))
                if len(overlap) >= _REPEAT_OVERLAP_MIN and (len(overlap) / denom) >= _REPEAT_OVERLAP_RATIO:
                    is_similar = True

        if not is_similar:
            continue

        if entry_tier in ("fail", "crit_fail"):
            if not cand_stat or not entry_stat or cand_stat == entry_stat:
                return True
            continue

        return True

    return False


def _classify_dialogue_utility(choice: Mapping[str, Any]) -> dict[str, bool]:
    intent = str(choice.get("intent") or "").strip().lower()
    sub_intent = str(choice.get("sub_intent") or "").strip().lower()
    departure_action = str(choice.get("departure_action") or "").strip().lower()
    is_anomalous_recruit = bool(choice.get("_anomalous_approved_recruit"))
    return {
        "convince_stay": bool(choice.get("_convince_stay") or departure_action == "convince_stay"),
        "epistemic": intent == "epistemic_containment" or sub_intent == "epistemic_containment",
        "accept_bid": bool(choice.get("_accept_active_bid") or choice.get("accept_active_bid")),
        "join_activity": intent == "join_activity" or sub_intent == "join_activity",
        "walk_along": bool(
            choice.get("_walk_along_offer")
            or intent == "walk_along"
            or sub_intent == "walk_along"
        ),
        "anomalous_recruit": is_anomalous_recruit,
        "contact": intent == "phone_contact_exchange" or sub_intent == "phone_contact_exchange",
        "privacy": bool(
            choice.get("_privacy_nudge")
            or choice.get("is_privacy_nudge")
            or intent in _PRIVACY_SUB_INTENTS
            or sub_intent in _PRIVACY_SUB_INTENTS
        ),
        "recruit": intent == "party_recruit" or sub_intent == "party_recruit",
        "secret_privacy": bool(choice.get("_secret_privacy_context")),
    }


def should_surface_dialogue_utility(
    choice: Mapping[str, Any],
    *,
    score: int = 0,
    track: str = "",
    vibe_tier: str = "",
    vibe_score: int = 0,
    composure_state: str = "",
    dialogue_turns_with_partner: int = 0,
    in_stage_1: bool = False,
    is_warm_wrapup: bool = False,
    is_hostile: bool = False,
    has_active_bid: bool = False,
    has_quest_hook: bool = False,
    is_private_meetup: bool = False,
) -> bool:
    """Gate Band 3 dialogue utilities in strict exemption -> hostile -> LLM -> threshold order."""
    _ = composure_state
    flags = _classify_dialogue_utility(choice)

    # 1. Urgent / exempt allowlist.
    if flags["convince_stay"] and in_stage_1:
        return True
    if flags["epistemic"]:
        return True
    if flags["accept_bid"]:
        return True
    if flags["join_activity"]:
        return True
    if flags["walk_along"] and (is_warm_wrapup or is_private_meetup):
        return True
    if flags["anomalous_recruit"]:
        return True

    # 2. Hostile block runs BEFORE the LLM-authored allowlist.
    if is_hostile and (
        flags["contact"]
        or flags["privacy"]
        or (flags["recruit"] and not flags["anomalous_recruit"])
    ):
        return False

    # 3. Non-hostile LLM-authored allowlist.
    if not choice.get("_server_stamped"):
        return True

    # 4. Contextual thresholds for server-stamped utilities.
    if flags["convince_stay"] and not in_stage_1:
        return False
    if flags["walk_along"] and not (is_warm_wrapup or is_private_meetup):
        return False

    safe_score = _safe_int(score, 0)
    safe_vibe = _safe_int(vibe_score, 0)
    safe_turns = _safe_int(dialogue_turns_with_partner, 0)
    track_low = str(track or "").strip().lower()
    vibe_low = str(vibe_tier or "").strip().lower()

    if flags["contact"]:
        return bool(
            safe_score >= 15
            or vibe_low in ("warm", "clicking")
            or safe_vibe >= 2
            or safe_turns >= 2
            or is_private_meetup
            or has_quest_hook
            or is_warm_wrapup
        )

    if flags["privacy"]:
        return bool(
            track_low == "romantic"
            or safe_score >= 30
            or vibe_low in ("warm", "clicking")
            or has_active_bid
            or is_private_meetup
            or flags["secret_privacy"]
        )

    if flags["recruit"]:
        return bool(
            safe_score >= 30
            or track_low in ("romantic", "close_friend", "ally")
            or has_quest_hook
            or is_private_meetup
        )

    return True


def _utility_retention_priority(choice: Mapping[str, Any]) -> int:
    flags = _classify_dialogue_utility(choice)
    if flags["convince_stay"] or flags["epistemic"] or flags["accept_bid"]:
        return 0
    if flags["walk_along"] or flags["recruit"]:
        return 1
    if flags["privacy"] or flags["join_activity"]:
        return 2
    if flags["contact"]:
        return 3
    return 2


def cap_dialogue_utilities(
    utilities: Sequence[dict[str, Any]],
    *,
    has_urgent: bool = False,
    base_cap: int = 2,
    urgent_cap: int = 3,
) -> list[dict[str, Any]]:
    """Retain highest-priority dialogue utilities while preserving original relative order."""
    eff_cap = max(0, _safe_int(urgent_cap if has_urgent else base_cap, 2))
    if eff_cap == 0 or not utilities:
        return []
    if len(utilities) <= eff_cap:
        return list(utilities)

    ranked_indices = sorted(
        range(len(utilities)),
        key=lambda idx: (_utility_retention_priority(utilities[idx]), idx),
    )
    keep = set(ranked_indices[:eff_cap])
    return [item for idx, item in enumerate(utilities) if idx in keep]


__all__ = [
    "ChoiceFocusProfile",
    "build_choice_focus_directive",
    "cap_dialogue_utilities",
    "extract_soft_build_synergy",
    "is_near_repeat_of_recent_action",
    "should_surface_dialogue_utility",
]
