from __future__ import annotations
"""
Modular scenario definitions for Hikayat adventures.

Scenarios live in content/json/campaigns/scenarios.json and dictate narration tone, world
mechanics, and environmental hazards for a session's lifetime.
"""

import copy
import json
import logging
import random
import re
from typing import Any

from content.data_paths import (
    GENRES_PATH,
    SCENARIOS_PATH,
    load_starting_hooks_catalog,
    register_catalog_cache_clear_hook,
)

log = logging.getLogger(__name__)

DEFAULT_SCENARIO = "fantasy"

_REQUIRED_FIELDS = ("name", "description", "tone_guidelines", "tags")

_scenarios_cache: dict | None = None
_genres_cache: dict | None = None
_custom_scenarios_cache: dict[str, dict] = {}
_MAX_CUSTOM_SCENARIOS_CACHE = 128


def _store_custom_scenario(key: str, data: dict) -> dict:
    """Store a synthetic `custom_combinator_*` scenario in a bounded cache separate from `_scenarios_cache`."""
    if key not in _custom_scenarios_cache and len(_custom_scenarios_cache) >= _MAX_CUSTOM_SCENARIOS_CACHE:
        oldest_key = next(iter(_custom_scenarios_cache), None)
        if oldest_key is not None:
            _custom_scenarios_cache.pop(oldest_key, None)
    _custom_scenarios_cache[key] = data
    return data


def clear_scenario_caches(*, include_presets: bool = False) -> None:
    """Clear synthetic custom combinator scenario entries (and optionally preset/genre caches)."""
    global _scenarios_cache, _genres_cache
    _custom_scenarios_cache.clear()
    if include_presets:
        _scenarios_cache = None
        _genres_cache = None


register_catalog_cache_clear_hook(lambda: clear_scenario_caches(include_presets=True))

class ScenarioError(Exception):
    """Raised when scenario data is missing or invalid."""


def load_genres(*, reload: bool = False) -> dict[str, dict]:
    """Load genre and modifier definitions from disk. Cached after first call."""
    global _genres_cache
    if _genres_cache is not None and not reload:
        return _genres_cache

    if reload:
        load_starting_hooks_catalog.cache_clear()

    if not GENRES_PATH.is_file():
        raise ScenarioError(f"Genre file not found: {GENRES_PATH}")

    try:
        raw = json.loads(GENRES_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ScenarioError(f"Invalid JSON in {GENRES_PATH}: {exc}") from exc

    hooks_catalog = load_starting_hooks_catalog()
    parsed: dict[str, dict] = {}
    if isinstance(raw, dict):
        if "genres" in raw and isinstance(raw["genres"], dict):
            for k, v in raw["genres"].items():
                if not k.startswith("_") and isinstance(v, dict):
                    parsed[k] = v
            for sec_key in ("tone_and_modifiers", "modifiers"):
                if sec_key in raw and isinstance(raw[sec_key], dict):
                    for k, v in raw[sec_key].items():
                        if not k.startswith("_") and isinstance(v, dict):
                            parsed[k] = v
        else:
            for k, v in raw.items():
                if not k.startswith("_") and isinstance(v, dict):
                    parsed[k] = v

    for k, v in parsed.items():
        if v.get("category") == "genre" and k in hooks_catalog:
            v["starting_hooks"] = copy.deepcopy(hooks_catalog[k])

    _genres_cache = parsed
    return parsed


def _validate_entry(key: str, entry: dict) -> dict:
    if not isinstance(entry, dict):
        raise ScenarioError(f"Scenario '{key}' must be a JSON object.")
    missing = [field for field in _REQUIRED_FIELDS if field not in entry]
    if missing:
        raise ScenarioError(f"Scenario '{key}' is missing required fields: {', '.join(missing)}")
    tags = entry["tags"]
    if not isinstance(tags, list):
        raise ScenarioError(f"Scenario '{key}' must define a tags list.")
    return entry


def load_scenarios(*, reload: bool = False) -> dict[str, dict]:
    """Load and validate all scenarios from disk. Cached after first call."""
    global _scenarios_cache
    if _scenarios_cache is not None and not reload:
        return _scenarios_cache

    if reload:
        load_starting_hooks_catalog.cache_clear()

    if not SCENARIOS_PATH.is_file():
        raise ScenarioError(f"Scenario file not found: {SCENARIOS_PATH}")

    try:
        raw = json.loads(SCENARIOS_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ScenarioError(f"Invalid JSON in {SCENARIOS_PATH}: {exc}") from exc

    if not isinstance(raw, dict) or not raw:
        raise ScenarioError("Scenario file must be a non-empty JSON object.")

    hooks_catalog = load_starting_hooks_catalog()
    scenarios = {}
    for key, entry in raw.items():
        if not isinstance(key, str) or not key.strip():
            raise ScenarioError("Scenario keys must be non-empty strings.")
        clean_key = key.strip()
        validated = _validate_entry(key, entry)
        if clean_key in hooks_catalog:
            validated["starting_hooks"] = copy.deepcopy(hooks_catalog[clean_key])
        scenarios[clean_key] = validated

    if DEFAULT_SCENARIO not in scenarios:
        raise ScenarioError(
            f"Default scenario '{DEFAULT_SCENARIO}' is not defined in {SCENARIOS_PATH.name}."
        )

    _scenarios_cache = scenarios
    return scenarios


def scenario_keys() -> list[str]:
    return list(load_scenarios().keys())


TAG_ALIASES = {
    "sci_fi": "space",
    "sci-fi": "space",
    "science_fiction": "space",
    "space_frontier": "space",
    "dark_fantasy": "grimdark",
    "dark-fantasy": "grimdark",
    "isekai_fantasy": "isekai",
    "isekai-fantasy": "isekai",
    "high_school_drama": "high_school",
    "high-school-drama": "high_school",
    "high-school": "high_school",
    "slice-of-life": "slice_of_life",
    "post-apocalypse": "post_apocalypse",
    "nuclear_post_apocalypse": "post_apocalypse",
    "non-combat": "non_combat",
    "noncombat": "non_combat",
    "violent": "gore",
    "violence": "gore",
    "modern": "urban_fantasy",
    "urban-fantasy": "urban_fantasy",
    "urban_fantasy": "urban_fantasy",
    "urban": "urban_fantasy",
    "paranormal": "horror",
    "eldritch": "horror",
}


def resolve_tag_keys(raw_input: str | list[str] | None) -> list[str]:
    """Parses raw tag inputs (e.g. 'fantasy, + High School, + Slice of Life'
    or 'custom_combinator_fantasy_+ high school') into valid tag keys defined in content/json/campaigns/genres.json."""
    if not raw_input:
        return [DEFAULT_SCENARIO]

    if isinstance(raw_input, list):
        raw_str = ", ".join(str(item) for item in raw_input)
    else:
        raw_str = str(raw_input)

    cleaned_str = re.sub(r"\(.*?\)", "", raw_str).lower()
    genres_data = load_genres()
    all_lookup_keys = set(genres_data.keys()) | set(TAG_ALIASES.keys())
    all_sorted_keys = sorted(all_lookup_keys, key=lambda k: len(k), reverse=True)

    claimed_spans: list[tuple[int, int]] = []
    matches: list[tuple[int, str]] = []

    for key in all_sorted_keys:
        patterns = [
            re.escape(key),
            re.escape(key.replace("_", " ")),
            re.escape(key.replace("_", "-"))
        ]
        for pat in patterns:
            # First look for word-bounded matches
            for m in re.finditer(r"(?:^|[\s,_\-+])(" + pat + r")(?:$|[\s,_\-+])", cleaned_str):
                start, end = m.start(1), m.end(1)
                if not any(cs <= start < ce or cs < end <= ce or (start <= cs and ce <= end) for cs, ce in claimed_spans):
                    canonical_key = TAG_ALIASES.get(key, key)
                    if canonical_key in genres_data:
                        claimed_spans.append((start, end))
                        matches.append((start, canonical_key))
            # Also search direct pattern matches
            for m in re.finditer(pat, cleaned_str):
                start, end = m.start(), m.end()
                if not any(cs <= start < ce or cs < end <= ce or (start <= cs and ce <= end) for cs, ce in claimed_spans):
                    canonical_key = TAG_ALIASES.get(key, key)
                    if canonical_key in genres_data:
                        claimed_spans.append((start, end))
                        matches.append((start, canonical_key))

    matches.sort(key=lambda x: x[0])
    resolved = []
    for _, key in matches:
        if key not in resolved:
            resolved.append(key)

    return resolved if resolved else [DEFAULT_SCENARIO]


MAGIC_ENABLED_TAGS: frozenset[str] = frozenset({
    "fantasy",
    "isekai",
    "urban_fantasy",
    "steampunk",
})

NON_MAGIC_SCENARIO_KEYS: frozenset[str] = frozenset({
    "sci_fi",
    "cyberpunk",
    "nuclear_post_apocalypse",
    "high_school_drama",
    "nsfw_high_school_drama",
    "furry_high_school_drama",
    "nsfw_furry_high_school_drama",
    "slice_of_life",
})

MAGIC_SCENARIO_KEYS: frozenset[str] = frozenset({
    "fantasy",
    "dark_fantasy",
    "isekai_fantasy",
    "nsfw_isekai_fantasy",
    "urban_fantasy",
    "steampunk",
    "anomalous_incursions",
    "nsfw_gore_anomalous_incursions",
    "furry_anomalous_incursions",
    "nsfw_furry_gore_anomalous_incursions",
    "anomalous_high_school",
    "nsfw_gore_anomalous_high_school",
    "furry_anomalous_high_school",
    "nsfw_furry_gore_anomalous_high_school",
})


def is_magic_enabled_scenario(scenario_or_key: dict | str | None) -> bool:
    """Return True if magical, aetheric, or anomalous enhancements are enabled in this scenario."""
    if not scenario_or_key:
        return True

    if isinstance(scenario_or_key, dict):
        if scenario_or_key.get("is_combinator") or scenario_or_key.get("combinator_genres"):
            raw_comb_tags = scenario_or_key.get("tags") or scenario_or_key.get("combinator_genres")
            if raw_comb_tags:
                resolved_comb = resolve_tag_keys(raw_comb_tags)
                return any(t in MAGIC_ENABLED_TAGS for t in resolved_comb)
        dict_key = str(scenario_or_key.get("key") or scenario_or_key.get("scenario") or "").strip().lower()
        base_key = str(scenario_or_key.get("base_scenario") or "").strip().lower()
        for cand_key in (dict_key, base_key):
            if cand_key in NON_MAGIC_SCENARIO_KEYS:
                return False
            if cand_key in MAGIC_SCENARIO_KEYS:
                return True
        raw_tags = scenario_or_key.get("tags")
        if raw_tags:
            resolved_tags = resolve_tag_keys(raw_tags)
            return any(t in MAGIC_ENABLED_TAGS for t in resolved_tags)
        if dict_key:
            return is_magic_enabled_scenario(dict_key)
        return True

    raw = str(scenario_or_key).strip().lower()
    if not raw or raw in _NULL_SCENARIO_STRINGS:
        return True
    if raw in NON_MAGIC_SCENARIO_KEYS:
        return False
    if raw in MAGIC_SCENARIO_KEYS:
        return True

    aliased = COMMON_SCENARIO_ALIASES.get(raw)
    if aliased in NON_MAGIC_SCENARIO_KEYS:
        return False
    if aliased in MAGIC_SCENARIO_KEYS:
        return True

    if raw.startswith("custom_combinator_"):
        resolved_tags = resolve_tag_keys(raw[len("custom_combinator_"):])
        return any(t in MAGIC_ENABLED_TAGS for t in resolved_tags)

    resolved_key = resolve_scenario_key(raw)
    if resolved_key in NON_MAGIC_SCENARIO_KEYS:
        return False
    if resolved_key in MAGIC_SCENARIO_KEYS:
        return True
    tags = get_scenario_tags(resolved_key)
    return any(t in MAGIC_ENABLED_TAGS for t in tags)


def find_matching_preset_scenario(tag_keys: list[str]) -> str | None:
    """If the given set of tag keys exactly matches a preset scenario's tags, return the preset scenario key."""
    scenarios = load_scenarios()
    target_set = set(tag_keys)
    if not target_set:
        return None

    for key, scen in scenarios.items():
        if key.startswith("custom_combinator_"):
            continue
        scen_tags = set(scen.get("tags") or [])
        if scen_tags == target_set:
            return key

    return None


def resolve_scenario_or_custom_key(raw_input: str | list[str] | None) -> str:
    """Resolves tag input to a preset scenario key if tags match an existing scenario, otherwise returns a custom_combinator key."""
    valid_tags = resolve_tag_keys(raw_input)
    preset_key = find_matching_preset_scenario(valid_tags)
    if preset_key:
        return preset_key

    custom_key = "custom_combinator_" + "_".join(valid_tags)
    scenarios = load_scenarios()
    if custom_key not in scenarios and custom_key not in _custom_scenarios_cache:
        _store_custom_scenario(
            custom_key,
            build_custom_scenario(valid_tags, f"Custom ({', '.join(valid_tags)})"),
        )
    return custom_key


COMMON_SCENARIO_ALIASES = {
    "scifi": "sci_fi",
    "space": "sci_fi",
    "school": "high_school_drama",
    "highschool": "high_school_drama",
    "high_school": "high_school_drama",
    "academy": "magical_academy",
    "furry_school": "nsfw_furry_high_school_drama",
    "furry_high_school": "nsfw_furry_high_school_drama",
    "postapoc": "nuclear_post_apocalypse",
    "post_apoc": "nuclear_post_apocalypse",
    "post_apocalypse": "nuclear_post_apocalypse",
    "darkfantasy": "dark_fantasy",
    "isekai": "isekai_fantasy",
    "anomalies": "anomalous_incursions",
    "anomaly": "anomalous_incursions",
    "anomalous": "anomalous_incursions",
    "incursions": "anomalous_incursions",
    "incursion": "anomalous_incursions",
    "urban_anomalies": "anomalous_incursions",
    "mcb": "anomalous_incursions",
    "scp": "anomalous_incursions",
    "control": "anomalous_incursions",
    "anomalous_high": "anomalous_high_school",
    "anomalous_school": "anomalous_high_school",
    "anomaly_school": "anomalous_high_school",
    "anomalous_academy": "anomalous_high_school",
}


_NULL_SCENARIO_STRINGS = ("", "none", "null", "undefined")


def resolve_scenario_key(key: str | None) -> str:
    """Return a valid scenario key, falling back to DEFAULT_SCENARIO or dynamically building custom combinators."""
    if not key:
        return DEFAULT_SCENARIO
    clean_k = str(key).strip().lower()
    if clean_k in _NULL_SCENARIO_STRINGS:
        return DEFAULT_SCENARIO
    if clean_k in COMMON_SCENARIO_ALIASES:
        key = COMMON_SCENARIO_ALIASES[clean_k]
    scenarios = load_scenarios()
    if key in scenarios:
        return key
    if key.startswith("custom_combinator_"):
        raw_tags_part = key[len("custom_combinator_"):]
        valid_tags = resolve_tag_keys(raw_tags_part)
        preset_key = find_matching_preset_scenario(valid_tags)
        if preset_key:
            return preset_key
        clean_key = "custom_combinator_" + "_".join(valid_tags)
        if clean_key not in scenarios and clean_key not in _custom_scenarios_cache:
            _store_custom_scenario(
                clean_key,
                build_custom_scenario(valid_tags, f"Custom ({', '.join(valid_tags)})"),
            )
        return clean_key

    tag_preset = find_matching_preset_scenario([key])
    if tag_preset:
        return tag_preset

    for s_k, s_val in scenarios.items():
        if key in (s_val.get("tags") or []):
            return s_k

    log.warning("Unknown scenario '%s'; falling back to '%s'.", key, DEFAULT_SCENARIO)
    return DEFAULT_SCENARIO


def get_scenario(key: str | None) -> dict:
    """Return the scenario dict for `key`, or the default scenario."""
    resolved = resolve_scenario_key(key)
    scenarios = load_scenarios()
    if resolved in scenarios:
        return scenarios[resolved]
    custom = _custom_scenarios_cache.get(resolved)
    if custom is None and resolved.startswith("custom_combinator_"):
        valid_tags = resolve_tag_keys(resolved[len("custom_combinator_"):])
        custom = _store_custom_scenario(
            resolved,
            build_custom_scenario(valid_tags, f"Custom ({', '.join(valid_tags)})"),
        )
    if custom is not None:
        return custom
    return scenarios[DEFAULT_SCENARIO]


def get_scenario_tags(scenario_or_key: dict | str | None) -> list[str]:
    if not scenario_or_key:
        return []
    if isinstance(scenario_or_key, str) and scenario_or_key.strip().lower() in _NULL_SCENARIO_STRINGS:
        return []
    if isinstance(scenario_or_key, dict):
        scen = scenario_or_key
    else:
        try:
            scen = get_scenario(scenario_or_key)
        except Exception:
            return []
    return scen.get("tags") or []


def has_tag(scenario_or_key: dict | str | None, tag_name: str) -> bool:
    tags = get_scenario_tags(scenario_or_key)
    return tag_name in tags


def get_base_scenario_key(key: str | None) -> str:
    """Return the root base_scenario key or matching tag key for fallback data lookups."""
    scenarios = load_scenarios()
    base_resolved = resolve_scenario_key(key)
    curr_key = base_resolved
    visited = {curr_key}
    while True:
        scen = scenarios.get(curr_key) or _custom_scenarios_cache.get(curr_key) or {}
        base = scen.get("base_scenario")
        if base and base in scenarios and base not in visited:
            visited.add(base)
            curr_key = base
        else:
            break
    if curr_key != base_resolved:
        return curr_key
    scen = scenarios.get(base_resolved) or _custom_scenarios_cache.get(base_resolved)
    if scen is None:
        scen = get_scenario(base_resolved)
    tags = scen.get("tags") or []
    for tag in tags:
        if tag in scenarios:
            return tag
    return curr_key


def is_mechanic_enabled(scenario_or_key: dict | str | None, mechanic_name: str) -> bool:
    """Return True if `mechanic_name` is present in the scenario's genre allowed_mechanics list."""
    if mechanic_name == "tactical_combat" and (has_tag(scenario_or_key, "non_combat") or has_tag(scenario_or_key, "non-combat")):
        return False
    genres_data = load_genres()
    tags = get_scenario_tags(scenario_or_key)
    allowed = []
    for tag in tags:
        tag_data = genres_data.get(tag, {})
        if tag_data.get("category") == "genre":
            allowed.extend(tag_data.get("allowed_mechanics", []))
    return mechanic_name in set(allowed)


def is_nsfw_scenario(scenario_or_key: dict | str | None) -> bool:
    """Return True if the scenario is tagged as NSFW.

    Accepts either a scenario dict (as returned by get_scenario) or a scenario
    key string.  Returns False for unknown or None keys so callers never need
    to guard against exceptions.
    """
    return has_tag(scenario_or_key, "nsfw")


def is_gore_scenario(scenario_or_key: dict | str | None) -> bool:
    """Return True if the scenario is tagged with gore."""
    return has_tag(scenario_or_key, "gore")


def uses_nsfw_model(scenario_or_key: dict | str | None) -> bool:
    """Return True if LLM calls for this scenario should route to the NSFW/uncensored model chain."""
    return has_tag(scenario_or_key, "nsfw") or has_tag(scenario_or_key, "gore")


def is_non_combat_scenario(scenario_or_key: dict | str | None) -> bool:
    """Return True if the scenario is tagged as non_combat or has tactical_combat disabled."""
    if has_tag(scenario_or_key, "non_combat") or has_tag(scenario_or_key, "non-combat"):
        return True
    return not is_mechanic_enabled(scenario_or_key, "tactical_combat")


def is_combat_enabled(scenario_or_key: dict | str | None) -> bool:
    """Return True if tactical combat and combat attributes are active for this scenario."""
    return not is_non_combat_scenario(scenario_or_key)


def build_custom_scenario(tag_keys: list[str] | str, title: str = "") -> dict:
    valid_tags = resolve_tag_keys(tag_keys)
    genres_data = load_genres()
    tag_labels = [genres_data.get(t, {}).get("name", t.replace("_", " ").title()) for t in valid_tags]
    clean_display = f"Custom: {' • '.join(tag_labels)}" if tag_labels else "Custom Scenario"
    return {
        "name": title or clean_display,
        "display_name": clean_display,
        "emoji": "✨",
        "dropdown_label": clean_display,
        "tags": valid_tags,
        "description": "A custom adventure synthesized from multiple genres.",
        "tone_guidelines": "Blend the themes, aesthetics, and tones of the active tags into a cohesive narrative. Keep the setting consistent based on the primary genre elements selected."
    }


def normalize_locale_code(lang: str | None) -> str:
    code = str(lang or "en").strip().lower()
    if code in ("pl", "polish", "polski"):
        return "pl"
    if code in ("ms", "my", "malay", "melayu", "bm"):
        return "ms"
    if code in ("zh", "cn", "zh-cn", "zh_cn"):
        return "zh"
    if code in ("de", "german", "deutsch"):
        return "de"
    return code[:2] if len(code) >= 2 else "en"


def localize_scenario_entry(entry: dict, lang: str | None = None) -> dict:
    """Returns a shallow copy of `entry` with localized display fields overlaid when available."""
    if not isinstance(entry, dict):
        return {}
    out = dict(entry)
    out.setdefault("canonical_name", entry.get("name") or entry.get("display_name") or "")
    code = normalize_locale_code(lang)
    if code == "en":
        return out
    loc = (entry.get("locales") or {}).get(code)
    if isinstance(loc, dict):
        for field in ("display_name", "dropdown_label", "description"):
            if loc.get(field):
                out[field] = loc[field]
    return out


def localize_genre_entry(entry: dict, lang: str | None = None) -> dict:
    """Returns a shallow copy of a genre/modifier dict with localized `name` / `display_name` / `description`."""
    if not isinstance(entry, dict):
        return {}
    out = dict(entry)
    out["canonical_name"] = entry.get("name", "")
    out.setdefault("display_name", entry.get("name", ""))
    code = normalize_locale_code(lang)
    if code == "en":
        return out
    loc = (entry.get("locales") or {}).get(code)
    if isinstance(loc, dict):
        if loc.get("name"):
            out["name"] = loc["name"]
            out["display_name"] = loc["name"]
        elif loc.get("display_name"):
            out["name"] = loc["display_name"]
            out["display_name"] = loc["display_name"]
        if loc.get("description"):
            out["description"] = loc["description"]
    return out


def get_localized_scenarios(lang: str | None = None) -> dict[str, dict]:
    raw = load_scenarios()
    code = normalize_locale_code(lang)
    if code == "en":
        return {k: dict(v) for k, v in raw.items()}
    return {k: localize_scenario_entry(v, code) for k, v in raw.items()}


def get_localized_genres(lang: str | None = None) -> dict[str, dict]:
    raw = load_genres()
    code = normalize_locale_code(lang)
    if code == "en":
        return {k: dict(v) for k, v in raw.items()}
    return {k: localize_genre_entry(v, code) for k, v in raw.items()}


def get_scenario_display_name(scenario_or_key: dict | str | None, lang: str | None = None) -> str:
    """Returns the human-readable thematic display name for a scenario or custom combinator key."""
    code = normalize_locale_code(lang)
    custom_prefix = {"ms": "Tersuai", "pl": "Własny"}.get(code, "Custom")
    if not scenario_or_key or (isinstance(scenario_or_key, str) and scenario_or_key.strip().lower() in _NULL_SCENARIO_STRINGS):
        scen0 = localize_scenario_entry(get_scenario(DEFAULT_SCENARIO), code)
        return scen0.get("display_name", "Realms of Myth & Magic")
    if isinstance(scenario_or_key, dict):
        scen_loc = localize_scenario_entry(scenario_or_key, code)
        return scen_loc.get("display_name") or scen_loc.get("name") or "Realms of Myth & Magic"
    key_str = str(scenario_or_key).strip()
    if key_str.startswith("custom_combinator_"):
        valid_tags = resolve_tag_keys(key_str[len("custom_combinator_"):])
        preset_key = find_matching_preset_scenario(valid_tags)
        if preset_key:
            scen = localize_scenario_entry(get_scenario(preset_key), code)
            return scen.get("display_name") or scen.get("name") or preset_key
        genres_data = get_localized_genres(code)
        tag_labels = [genres_data.get(t, {}).get("name", t.replace("_", " ").title()) for t in valid_tags]
        return f"{custom_prefix}: {' • '.join(tag_labels)}" if tag_labels else f"{custom_prefix} Scenario"
    try:
        scen = localize_scenario_entry(get_scenario(key_str), code)
        return scen.get("display_name") or scen.get("name") or key_str
    except Exception:
        return key_str.replace("_", " ").title()


def get_scenario_dropdown_label(scenario_or_key: dict | str | None, lang: str | None = None) -> str:
    """Returns the dropdown label with genre/modifier hints (e.g., 'Realms of Myth & Magic [Fantasy]')."""
    code = normalize_locale_code(lang)
    if isinstance(scenario_or_key, dict):
        scen = localize_scenario_entry(scenario_or_key, code)
    else:
        scen = localize_scenario_entry(get_scenario(scenario_or_key), code)
    if scen.get("dropdown_label"):
        return scen["dropdown_label"]
    display = scen.get("display_name") or scen.get("name") or "Adventure"
    genres_data = get_localized_genres(code)
    tags = [t for t in (scen.get("tags") or []) if t != "non_combat"]
    tag_labels = [genres_data.get(t, {}).get("name", t.replace("_", " ").title()) for t in tags]
    if tag_labels and not display.startswith(("Custom:", "Tersuai:", "Własny:")):
        return f"{display} [{' • '.join(tag_labels)}]"
    return display


def scenario_prompt_block(scenario: dict | str | None, session_id: int = 0) -> str:
    """Format scenario data for injection into LLM user prompts."""
    if not isinstance(scenario, dict):
        scenario = get_scenario(scenario)

    tags_str = f" [Tags: {', '.join(scenario.get('tags', []))}]" if scenario.get("tags") else ""
    
    genres_data = load_genres()
    tags = scenario.get("tags", [])
    
    instructions = []
    active_mechanics = []
    for tag in tags:
        tag_data = genres_data.get(tag, {})
        instructions.extend(tag_data.get("prompt_instructions", []))
        if tag_data.get("category") == "genre":
            active_mechanics.extend(tag_data.get("allowed_mechanics", []))
        
    # Deduplicate mechanics and strip tactical_combat when non_combat modifier is active
    active_mechanics = list(dict.fromkeys(active_mechanics))
    if "non_combat" in tags or "non-combat" in tags:
        active_mechanics = [m for m in active_mechanics if m != "tactical_combat"]
    
    instructions_text = "\n".join(f"- {inst}" for inst in instructions) if instructions else "- None"
    mechanics_text = ", ".join(active_mechanics) or "none"
    scen_name = str(scenario.get("name", "Adventure"))
    scen_desc = str(scenario.get("description", ""))
    if "{" in scen_desc:
        from mechanics.world.locations.hierarchy import resolve_session_location_tokens
        scen_key_tok = str(scenario.get("key") or scenario.get("id") or "")
        scen_desc = resolve_session_location_tokens(int(session_id or 0), scen_desc, scenario_key=scen_key_tok)
    if str(scenario.get("key") or "").startswith("custom") or scen_name.startswith(("Custom:", "Tersuai:", "Własny:")):
        from mechanics.system.input_sanitizer import sanitize_character_name, wrap_custom_lore
        scen_name = sanitize_character_name(scen_name, max_len=80) or "Custom Adventure"
        scen_desc = wrap_custom_lore(scen_desc, max_len=2000) or scen_desc
    return (
        f"ACTIVE SCENARIO: {scen_name}{tags_str}\n"
        f"World: {scen_desc}\n"
        f"Tone: {scenario['tone_guidelines']}\n"
        f"Active Code Mechanics: {mechanics_text}\n"
        f"Special GM Instructions:\n{instructions_text}\n"
        f"Stay within this genre's technology, vocabulary, and threats — "
        f"do not drift into unrelated settings."
    )


def get_genre_tags() -> tuple[str, ...]:
    return tuple(k for k, v in load_genres().items() if v.get("category") == "genre")


def get_setting_tags() -> tuple[str, ...]:
    return get_genre_tags()


def get_modifier_tags() -> tuple[str, ...]:
    return tuple(k for k, v in load_genres().items() if v.get("category") == "modifier")


PRIMARY_SETTING_TAGS = get_genre_tags()

MODIFIER_TAGS = get_modifier_tags()

STARTING_ARCHETYPES = ("hub_launchpad", "in_media_res", "delve_threshold")

ANOMALOUS_ADULT_FACTION_KEYS: tuple[str, ...] = (
    "public_agency",
    "private_agency_1",
    "private_agency_2",
    "monastic_order",
    "cult_faction",
    "clandestine_faction",
    "freelancer",
)


def _format_hook_time_label(starting_minute: Any) -> str:
    """Format an integer minute-of-day (0..1439) as a UI-friendly 12-hour label like '09:00 AM'."""
    if starting_minute is None:
        return "08:00 AM"
    try:
        minutes_val = int(starting_minute) % 1440
    except (TypeError, ValueError):
        return "08:00 AM"
    hour24, minute = divmod(minutes_val, 60)
    ampm = "AM" if hour24 < 12 else "PM"
    hour12 = hour24 % 12
    if hour12 == 0:
        hour12 = 12
    return f"{hour12:02d}:{minute:02d} {ampm}"


def _normalize_hook_faction_key(faction_key: str | None) -> str:
    """Normalize faction filter aliases while preserving empty strings as no filter."""
    clean = str(faction_key or "").strip().lower()
    if not clean:
        return ""
    alias_map = {
        "private_agency": "private_agency_1",
        "private_1": "private_agency_1",
        "private_2": "private_agency_2",
        "student": "student_freelancer",
    }
    return alias_map.get(clean, clean)


def _hook_matches_faction(h_entry: Any, norm_fac: str) -> bool:
    """Return True if a starting hook dict belongs to `norm_fac`."""
    if not isinstance(h_entry, dict):
        return False
    h_fac = str(h_entry.get("faction") or "").strip().lower()
    h_facs = [str(x).strip().lower() for x in (h_entry.get("factions") or [])]
    return h_fac == norm_fac or norm_fac in h_facs


_HOOK_ARCHETYPE_ALIASES: dict[str, str] = {
    "hub_launchpad": "hub_launchpad",
    "open_hub": "hub_launchpad",
    "in_media_res": "in_media_res",
    "high_stakes": "in_media_res",
    "delve_threshold": "delve_threshold",
    "delve": "delve_threshold",
}

_HOOK_TEMPLATE_TOKEN_RE = re.compile(r"\{[^{}]*\}")


def _strip_hook_ui_tokens(text: Any) -> str:
    """Remove template placeholders and stray braces so UI summaries stay token-free."""
    raw = str(text or "")
    if "{" not in raw and "}" not in raw:
        return raw.strip()
    cleaned = _HOOK_TEMPLATE_TOKEN_RE.sub("", raw).replace("{", "").replace("}", "")
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip()
    return cleaned.strip("➔").strip()


def _is_mature_only_hook(entry: Any) -> bool:
    """Return True when a starting hook entry is marked `mature_only`."""
    return isinstance(entry, dict) and bool(entry.get("mature_only"))


def _localize_starting_hook_summary(
    entry: dict[str, Any],
    *,
    lang: str = "en",
    source_genre: str | None = None,
    scenario_key: str = "",
) -> dict[str, Any]:
    """Return a spoiler-free, UI-safe localized 10-key summary dict for a starting hook."""
    from mechanics.narrative.hooks import SPOILER_HOOK_KEYS, extract_hook_feature_badges

    code = normalize_locale_code(lang)
    title = str(entry.get("title") or "").strip()
    teaser = str(entry.get("teaser") or "").strip()
    preview_location = str(entry.get("preview_location") or "").strip()
    if code != "en":
        loc = (entry.get("locales") or {}).get(code)
        if isinstance(loc, dict):
            if loc.get("title"):
                title = str(loc["title"]).strip()
            if loc.get("teaser"):
                teaser = str(loc["teaser"]).strip()
            if loc.get("preview_location"):
                preview_location = str(loc["preview_location"]).strip()

    title = _strip_hook_ui_tokens(title)
    teaser = _strip_hook_ui_tokens(teaser)
    preview_location = _strip_hook_ui_tokens(preview_location)

    starting_min = entry.get("starting_minute")
    if starting_min is not None:
        try:
            starting_min = int(starting_min)
        except (TypeError, ValueError):
            starting_min = None

    eff_scen_key = str(scenario_key or source_genre or "").strip()
    feature_badges = extract_hook_feature_badges(
        entry,
        scenario_key=eff_scen_key,
        is_non_combat=is_non_combat_scenario(eff_scen_key) if eff_scen_key else False,
    )

    summary = {
        "id": str(entry.get("id") or ""),
        "archetype": str(entry.get("archetype") or "hub_launchpad"),
        "title": title,
        "teaser": teaser,
        "starting_minute": starting_min,
        "time_label": _format_hook_time_label(starting_min),
        "faction": entry.get("faction"),
        "source_genre": source_genre,
        "preview_location": preview_location,
        "feature_badges": feature_badges,
    }
    return {k: v for k, v in summary.items() if k not in SPOILER_HOOK_KEYS}


def _resolve_hook_scenario_context(
    scenario: dict | str | None,
    *,
    tags: list[str] | str | None = None,
) -> tuple[dict, str, list[tuple[dict, str | None]]]:
    """Resolve `(scen_dict, scen_key, pool)` where `pool` is `[(hook_dict, source_genre), ...]`."""
    hooks_catalog = load_starting_hooks_catalog()
    genres_data = load_genres()
    all_scens = load_scenarios()

    has_explicit_tags = bool(
        (isinstance(tags, list) and any(str(t).strip() for t in tags))
        or (isinstance(tags, str) and tags.strip())
    )
    raw_scen_str = str(scenario).strip() if isinstance(scenario, str) else ""
    raw_scen_low = raw_scen_str.lower()

    is_custom_mode = has_explicit_tags or raw_scen_low == "custom" or raw_scen_low.startswith("custom_combinator_")
    if isinstance(scenario, dict):
        dict_key = str(scenario.get("key") or scenario.get("scenario") or "").strip().lower()
        if dict_key == "custom" or dict_key.startswith("custom_combinator_"):
            is_custom_mode = True

    if is_custom_mode:
        if has_explicit_tags:
            valid_tags = resolve_tag_keys(tags)
        elif isinstance(scenario, dict) and scenario.get("tags"):
            valid_tags = resolve_tag_keys(scenario.get("tags"))
        elif raw_scen_low.startswith("custom_combinator_"):
            valid_tags = resolve_tag_keys(raw_scen_str[len("custom_combinator_"):])
        else:
            valid_tags = [DEFAULT_SCENARIO]

        scen_key = "custom_combinator_" + "_".join(valid_tags)
        scen_dict = scenario if isinstance(scenario, dict) else get_scenario(scen_key)
        candidate_tags = [t for t in valid_tags if t in PRIMARY_SETTING_TAGS]
        if not candidate_tags:
            candidate_tags = [t for t in valid_tags if t not in MODIFIER_TAGS] or [DEFAULT_SCENARIO]

        pool: list[tuple[dict, str | None]] = []
        seen_ids: set[str] = set()
        for tag in candidate_tags:
            tag_hooks = genres_data.get(tag, {}).get("starting_hooks") or hooks_catalog.get(tag) or []
            for h in tag_hooks:
                if not isinstance(h, dict):
                    continue
                hid = str(h.get("id") or "").strip()
                if hid and hid in seen_ids:
                    continue
                if hid:
                    seen_ids.add(hid)
                pool.append((h, tag))
        return scen_dict, scen_key, pool

    if raw_scen_low == "all":
        pool = []
        seen_ids = set()
        for tag in PRIMARY_SETTING_TAGS:
            tag_hooks = genres_data.get(tag, {}).get("starting_hooks") or hooks_catalog.get(tag) or []
            for h in tag_hooks:
                if not isinstance(h, dict):
                    continue
                hid = str(h.get("id") or "").strip()
                if hid and hid in seen_ids:
                    continue
                if hid:
                    seen_ids.add(hid)
                pool.append((h, tag))
        return get_scenario(DEFAULT_SCENARIO), "all", pool

    if isinstance(scenario, dict):
        scen_dict = scenario
        scen_key = str(scen_dict.get("key") or scen_dict.get("scenario") or "").strip()
        if not scen_key:
            for k, v in all_scens.items():
                if v.get("name") == scen_dict.get("name") or (scen_dict.get("tags") and v.get("tags") == scen_dict.get("tags")):
                    scen_key = k
                    break
        if not scen_key:
            dict_tags = scen_dict.get("tags") or [DEFAULT_SCENARIO]
            scen_key = resolve_scenario_key(dict_tags[0] if dict_tags else DEFAULT_SCENARIO)
    else:
        scen_dict = get_scenario(scenario)
        scen_key = resolve_scenario_key(scenario)

    # 1. Multi-hop base_scenario traversal for scenario-specific starting hooks
    scen_hooks: list[Any] = []
    curr_dict: dict | None = scen_dict
    visited_bases: set[str] = set()
    while curr_dict:
        cand_hooks = curr_dict.get("starting_hooks") or []
        if cand_hooks:
            scen_hooks = list(cand_hooks)
            break
        base_k = curr_dict.get("base_scenario")
        if not base_k or base_k in visited_bases:
            break
        visited_bases.add(base_k)
        curr_dict = all_scens.get(base_k, {})

    if not scen_hooks and scen_key in hooks_catalog:
        scen_hooks = list(hooks_catalog[scen_key])

    if scen_hooks:
        normalized_pool: list[tuple[dict, str | None]] = []
        for h in scen_hooks:
            if isinstance(h, dict):
                normalized_pool.append((h, None))
            elif isinstance(h, str):
                normalized_pool.append((
                    {
                        "archetype": "hub_launchpad",
                        "hook": h,
                        "suggested_location": "",
                        "directive": "",
                    },
                    None,
                ))
        return scen_dict, scen_key, normalized_pool

    # 2. Fallback: pool from primary genre tags
    scen_tags = scen_dict.get("tags", [])
    candidate_tags = [t for t in scen_tags if t in PRIMARY_SETTING_TAGS]
    if not candidate_tags:
        candidate_tags = [t for t in scen_tags if t not in MODIFIER_TAGS] or scen_tags

    pool = []
    seen_ids = set()
    for tag in candidate_tags:
        tag_hooks = genres_data.get(tag, {}).get("starting_hooks") or hooks_catalog.get(tag) or []
        for h in tag_hooks:
            if isinstance(h, dict):
                hid = str(h.get("id") or "").strip()
                if hid and hid in seen_ids:
                    continue
                if hid:
                    seen_ids.add(hid)
                pool.append((h, tag if len(candidate_tags) > 1 else None))
            elif isinstance(h, str):
                pool.append((
                    {
                        "archetype": "hub_launchpad",
                        "hook": h,
                        "suggested_location": "",
                        "directive": "",
                    },
                    tag if len(candidate_tags) > 1 else None,
                ))
    return scen_dict, scen_key, pool


def list_starting_hooks(
    scenario: dict | str | None,
    *,
    tags: list[str] | str | None = None,
    faction_key: str | None = None,
    lang: str = "en",
    is_child: bool = False,
) -> list[dict]:
    """Return UI-safe, spoiler-free localized starting hook summaries for a scenario or custom tag pool."""
    _, scen_key, raw_pool = _resolve_hook_scenario_context(scenario, tags=tags)
    norm_fac = _normalize_hook_faction_key(faction_key)
    if norm_fac:
        has_faction_hooks = any(h.get("faction") or h.get("factions") for h, _ in raw_pool)
        if has_faction_hooks:
            raw_pool = [(h, sg) for h, sg in raw_pool if _hook_matches_faction(h, norm_fac)]
    if is_child:
        raw_pool = [(h, sg) for h, sg in raw_pool if not _is_mature_only_hook(h)]
    return [
        _localize_starting_hook_summary(
            h,
            lang=lang,
            source_genre=sg,
            scenario_key=(sg or scen_key) if scen_key == "all" else scen_key,
        )
        for h, sg in raw_pool
    ]


def list_faction_starting_hooks(
    scenario: dict | str | None,
    *,
    lang: str = "en",
    is_child: bool = False,
) -> dict[str, list[dict]]:
    """Return per-faction starting hook lists for Anomalous scenarios (all 7 adult factions + student_freelancer for Anomalous High)."""
    if not is_anomalous_incursions_scenario(scenario):
        return {}
    faction_keys = list(ANOMALOUS_ADULT_FACTION_KEYS)
    if is_anomalous_high_school_scenario(scenario):
        faction_keys.append("student_freelancer")
    return {
        f_key: list_starting_hooks(scenario, faction_key=f_key, lang=lang, is_child=is_child)
        for f_key in faction_keys
    }


def get_dynamic_starting_hook(
    scenario: dict | str | None,
    session_id: int = 0,
    char_name: str = "",
    faction_key: str | None = None,
    preferred_location: str | None = None,
    hook_id: str | None = None,
    is_child: bool = False,
) -> dict:
    """Selects a map-anchored starting hook from active scenario or genre tags, supporting explicit `hook_id` selection.

    Archetypes:
    - hub_launchpad: Open Hub Exploration (Social / Investigative / Notice Board / Present NPCs)
    - in_media_res: High-Tension Crisis (Combat / Ambush / Alarms / Tactical Survival)
    - delve_threshold: Frontier / Ruin Threshold (Expedition / Scouting / Multi-Chamber Delves)

    Guarantees that the starting location is anchored directly to a seeded location on the world map.
    Returns a dict with archetype, hook_text, suggested_location, directive, hook_id, is_explicit_hook,
    and full normalized blueprint metadata for downstream hydration.
    """
    scen_dict, scen_key, raw_pool = _resolve_hook_scenario_context(scenario)
    unfiltered_hooks = [h for h, _ in raw_pool]

    norm_fac = _normalize_hook_faction_key(faction_key)
    has_faction_hooks = any(h.get("faction") or h.get("factions") for h in unfiltered_hooks)
    if norm_fac and has_faction_hooks:
        matched_fac_hooks = [h for h in unfiltered_hooks if _hook_matches_faction(h, norm_fac)]
        allowed_for_explicit = matched_fac_hooks
        candidate_hooks = matched_fac_hooks if matched_fac_hooks else unfiltered_hooks
    else:
        allowed_for_explicit = unfiltered_hooks
        candidate_hooks = unfiltered_hooks

    if is_child:
        allowed_for_explicit = [h for h in allowed_for_explicit if not _is_mature_only_hook(h)]
        candidate_hooks = [h for h in candidate_hooks if not _is_mature_only_hook(h)]

    clean_hook_id = str(hook_id or "").strip()
    clean_hook_low = clean_hook_id.lower()
    is_explicit_hook = False
    chosen_entry = None
    chosen_archetype = None
    requested_archetype: str | None = None

    if clean_hook_low.startswith("random:"):
        arch_token = clean_hook_low.split(":", 1)[1].strip()
        requested_archetype = _HOOK_ARCHETYPE_ALIASES.get(arch_token)
    elif clean_hook_id and clean_hook_low not in ("random", "none", "null", "undefined"):
        for cand in allowed_for_explicit:
            if str(cand.get("id") or "").strip() == clean_hook_id:
                chosen_entry = cand
                arch = str(cand.get("archetype") or "hub_launchpad")
                chosen_archetype = arch if arch in STARTING_ARCHETYPES else "hub_launchpad"
                is_explicit_hook = True
                break

    archetype_pools: dict[str, list[dict]] = {"hub_launchpad": [], "in_media_res": [], "delve_threshold": []}
    for h in candidate_hooks:
        arch = h.get("archetype", "hub_launchpad")
        if arch in archetype_pools:
            archetype_pools[arch].append(h)
        else:
            archetype_pools["hub_launchpad"].append(h)

    available_archetypes = [arch for arch, pool in archetype_pools.items() if pool]

    from mechanics.narrative.hooks import (
        is_hook_node_hidden_or_off_primary_realm,
        resolve_hook_location_node_tuple,
    )
    from mechanics.world.locations import get_archetype_starting_location, resolve_session_location_tokens

    if not available_archetypes and chosen_entry is None:
        chosen_archetype = "hub_launchpad"
        z, p, s = get_archetype_starting_location(
            session_id=session_id,
            scenario_key=scen_key,
            archetype=chosen_archetype,
            char_name=char_name
        )
        resolved_location = f"{z} ➔ {p} ➔ {s}"
        fallback_hook = scen_dict.get("starting_environment", f"in {p} as you begin your adventure")
        return {
            "hook_id": "",
            "is_explicit_hook": False,
            "archetype": chosen_archetype,
            "title": "",
            "teaser": "",
            "preview_location": "",
            "location_node_id": None,
            "mature_only": False,
            "weather_policy": "live",
            "weather_bias": None,
            "holding_policy": "scene_prop",
            "cast_slots": [],
            "social_seeds": None,
            "tactical_setup": None,
            "codex_seed": None,
            "hook_text": f"Begin {fallback_hook}.",
            "suggested_location": resolved_location,
            "directive": "Open Hub Exploration: Establish ambient surroundings, present NPCs, and open choices.",
            "starting_minute": 480,
            "focal_point": s or p,
            "scheduled_roles": [],
            "initial_physical_state": {},
            "starting_prop": None,
            "visual_cues": "",
        }

    if chosen_entry is None:
        random_pool_source = candidate_hooks
        if session_id and int(session_id or 0) > 0:
            visible_hooks = [
                h
                for h in candidate_hooks
                if not is_hook_node_hidden_or_off_primary_realm(int(session_id), h.get("location_node_id"))
            ]
            if visible_hooks:
                random_pool_source = visible_hooks
        rand_arch_pools: dict[str, list[dict]] = {"hub_launchpad": [], "in_media_res": [], "delve_threshold": []}
        for h in random_pool_source:
            arch_r = h.get("archetype", "hub_launchpad")
            if arch_r in rand_arch_pools:
                rand_arch_pools[arch_r].append(h)
            else:
                rand_arch_pools["hub_launchpad"].append(h)
        rand_available = [arch_r for arch_r, pool_r in rand_arch_pools.items() if pool_r]
        if requested_archetype and rand_arch_pools.get(requested_archetype):
            chosen_archetype = requested_archetype
        elif rand_available:
            chosen_archetype = random.choice(rand_available)
        else:
            chosen_archetype = random.choice(available_archetypes)
        chosen_pool = rand_arch_pools.get(chosen_archetype) or archetype_pools[chosen_archetype]
        if preferred_location and chosen_pool:
            norm_pref = str(preferred_location).strip().lower()
            for cand in chosen_pool:
                cand_raw = cand.get("suggested_location", "") or cand.get("location_hint", "")
                cand_res = resolve_session_location_tokens(session_id=session_id, template=cand_raw, scenario_key=scen_key, char_name=char_name).lower()
                if cand_res and (cand_res in norm_pref or norm_pref in cand_res or cand_res.split("➔")[-1].strip() == norm_pref.split("➔")[-1].strip()):
                    chosen_entry = cand
                    break
        if not chosen_entry:
            chosen_entry = random.choice(chosen_pool)

    # Prefer exact seeded `location_node_id` before falling back to fuzzy location hints
    explicit_node_id = str(chosen_entry.get("location_node_id") or "").strip() or None
    loc_tuple = None
    if session_id and explicit_node_id:
        loc_tuple = resolve_hook_location_node_tuple(session_id, explicit_node_id)

    if loc_tuple is not None:
        z, p, s, resolved_location = loc_tuple
    else:
        loc_hint = chosen_entry.get("suggested_location", "") or chosen_entry.get("location_hint", "")
        if loc_hint:
            loc_hint = resolve_session_location_tokens(session_id=session_id, template=loc_hint, scenario_key=scen_key, char_name=char_name)
        z, p, s = get_archetype_starting_location(
            session_id=session_id,
            scenario_key=scen_key,
            archetype=chosen_archetype,
            char_name=char_name,
            preferred_hint=loc_hint or preferred_location
        )
        resolved_location = f"{z} ➔ {p} ➔ {s}"

    hook_str = chosen_entry.get("hook", "")
    hook_str = hook_str.replace("{starting_zone}", z).replace("{starting_primary}", p).replace("{starting_sub}", s).replace("{starting_location}", resolved_location)
    hook_str = resolve_session_location_tokens(session_id=session_id, template=hook_str, scenario_key=scen_key, char_name=char_name)

    if not hook_str.lower().startswith("begin"):
        hook_text = f"Begin {hook_str}."
    else:
        hook_text = hook_str

    directive = chosen_entry.get("directive", "")
    if not directive:
        if chosen_archetype == "hub_launchpad":
            directive = "Open Hub Exploration: Establish ambient atmosphere, 2-3 present NPCs with motives, and open choices (talking to NPCs, inspecting notices, free roleplay actions, moving outside)."
        elif chosen_archetype == "in_media_res":
            directive = "In Media Res: Stage an immediate high-stakes crisis (weapons drawn, alarms blaring, ticking clock) with urgent tactical choices."
        else:
            directive = "Delve Threshold: Stage the mystery of the ancient frontier/ruin threshold, survival/scouting choices, deciphering clues, and preparing equipment."

    starting_min = chosen_entry.get("starting_minute")
    if starting_min is not None:
        try:
            starting_min = int(starting_min)
        except Exception:
            starting_min = None

    focal_point_str = chosen_entry.get("focal_point", "")
    if focal_point_str:
        focal_point_str = focal_point_str.replace("{starting_zone}", z).replace("{starting_primary}", p).replace("{starting_sub}", s).replace("{starting_location}", resolved_location)
        focal_point_str = resolve_session_location_tokens(session_id=session_id, template=focal_point_str, scenario_key=scen_key, char_name=char_name)
    else:
        focal_point_str = s or p

    scheduled_roles = chosen_entry.get("scheduled_roles", [])
    if isinstance(scheduled_roles, str):
        scheduled_roles = [scheduled_roles]
    elif isinstance(scheduled_roles, list):
        scheduled_roles = copy.deepcopy(scheduled_roles)
    else:
        scheduled_roles = []

    initial_physical_state = chosen_entry.get("initial_physical_state") or {}
    if not isinstance(initial_physical_state, dict):
        initial_physical_state = {}
    else:
        initial_physical_state = copy.deepcopy(initial_physical_state)

    starting_prop = chosen_entry.get("starting_prop")
    if isinstance(starting_prop, str):
        starting_prop = {"name": starting_prop, "item_type": "tool", "effect": ""}
    elif isinstance(starting_prop, dict):
        starting_prop = copy.deepcopy(starting_prop)
    else:
        starting_prop = None

    visual_cues = chosen_entry.get("visual_cues", "")
    if visual_cues:
        visual_cues = visual_cues.replace("{starting_zone}", z).replace("{starting_primary}", p).replace("{starting_sub}", s).replace("{starting_location}", resolved_location)
        visual_cues = resolve_session_location_tokens(session_id=session_id, template=visual_cues, scenario_key=scen_key, char_name=char_name)

    weather_policy = str(chosen_entry.get("weather_policy") or "").strip().lower() or "live"
    default_holding = "scene_prop" if chosen_archetype == "hub_launchpad" else "weapon_or_prop"
    holding_policy = str(chosen_entry.get("holding_policy") or "").strip().lower() or default_holding

    result = {
        "hook_id": str(chosen_entry.get("id") or ""),
        "is_explicit_hook": is_explicit_hook,
        "archetype": chosen_archetype,
        "title": str(chosen_entry.get("title") or "").strip(),
        "teaser": str(chosen_entry.get("teaser") or "").strip(),
        "preview_location": _strip_hook_ui_tokens(chosen_entry.get("preview_location") or ""),
        "location_node_id": explicit_node_id,
        "mature_only": bool(chosen_entry.get("mature_only")),
        "weather_policy": weather_policy,
        "weather_bias": copy.deepcopy(chosen_entry.get("weather_bias")) if isinstance(chosen_entry.get("weather_bias"), dict) else None,
        "holding_policy": holding_policy,
        "cast_slots": copy.deepcopy(chosen_entry.get("cast_slots")) if isinstance(chosen_entry.get("cast_slots"), list) else [],
        "social_seeds": copy.deepcopy(chosen_entry.get("social_seeds")) if isinstance(chosen_entry.get("social_seeds"), dict) else None,
        "tactical_setup": copy.deepcopy(chosen_entry.get("tactical_setup")) if isinstance(chosen_entry.get("tactical_setup"), dict) else None,
        "codex_seed": copy.deepcopy(chosen_entry.get("codex_seed")) if isinstance(chosen_entry.get("codex_seed"), dict) else None,
        "hook_text": hook_text,
        "suggested_location": resolved_location,
        "directive": directive,
        "starting_minute": starting_min,
        "focal_point": focal_point_str,
        "scheduled_roles": scheduled_roles,
        "initial_physical_state": initial_physical_state,
        "starting_prop": starting_prop,
        "visual_cues": visual_cues,
    }
    if chosen_entry.get("faction"):
        result["faction"] = str(chosen_entry["faction"]).strip()
    return result


def get_dynamic_starting_environment(scenario: dict | str | None, session_id: int = 0, char_name: str = "") -> str:
    hook_info = get_dynamic_starting_hook(scenario, session_id=session_id, char_name=char_name)
    return hook_info["hook_text"]


def opening_environment_note(scenario: dict | str | None, session_id: int = 0, char_name: str = "") -> str:
    hook_info = get_dynamic_starting_hook(scenario, session_id=session_id, char_name=char_name)
    arch_label = hook_info["archetype"].replace("_", " ").title()
    loc_note = f" (Suggested Location: {hook_info['suggested_location']})" if hook_info["suggested_location"] else ""
    return f"OPENING ENVIRONMENT [{arch_label}]: {hook_info['hook_text']}{loc_note}\nARCHETYPE DIRECTIVE: {hook_info['directive']}"



ANOMALOUS_HIGH_SCHOOL_SCENARIO_KEYS = frozenset({
    "anomalous_high_school",
    "nsfw_gore_anomalous_high_school",
    "furry_anomalous_high_school",
    "nsfw_furry_gore_anomalous_high_school",
})

# The Anomalous High hybrid inherits every Anomalous Incursions system (city map,
# awakened kits, rifts, bounties, quartermasters), so its keys are members here too.
ANOMALOUS_INCURSIONS_SCENARIO_KEYS = frozenset({
    "anomalous_incursions",
    "nsfw_gore_anomalous_incursions",
    "furry_anomalous_incursions",
    "nsfw_furry_gore_anomalous_incursions",
    "urban_anomalies",
}) | ANOMALOUS_HIGH_SCHOOL_SCENARIO_KEYS


def _scenario_key_of(scenario_or_key: dict | str | None) -> tuple[str, str]:
    """Returns (key, base_scenario) lowercased for a scenario dict or key string."""
    if isinstance(scenario_or_key, dict):
        k = str(scenario_or_key.get("key") or scenario_or_key.get("scenario") or "").strip().lower()
        base = str(scenario_or_key.get("base_scenario") or "").strip().lower()
        return k, base
    k = str(scenario_or_key or "").strip().lower()
    base = ""
    if k:
        scen_entry = load_scenarios().get(k) or _custom_scenarios_cache.get(k)
        if isinstance(scen_entry, dict):
            base = str(scen_entry.get("base_scenario") or "").strip().lower()
    return k, base


def is_anomalous_high_school_scenario(scenario_or_key: dict | str | None) -> bool:
    """Return True strictly for the 4 Anomalous High (academy + incursions) hybrid scenario keys."""
    if not scenario_or_key:
        return False
    if isinstance(scenario_or_key, str) and scenario_or_key.strip().lower() in _NULL_SCENARIO_STRINGS:
        return False
    k, base = _scenario_key_of(scenario_or_key)
    if k in ANOMALOUS_HIGH_SCHOOL_SCENARIO_KEYS or base in ANOMALOUS_HIGH_SCHOOL_SCENARIO_KEYS:
        return True
    if isinstance(scenario_or_key, dict):
        return "anomalous high" in str(scenario_or_key.get("name") or "").strip().lower()
    return False


def is_anomalous_incursions_scenario(scenario_or_key: dict | str | None) -> bool:
    """Return True strictly if the scenario is one of the 4 Anomalous Incursions preset scenarios
    (or legacy alias 'urban_anomalies'), keeping generic custom 'urban_fantasy' scenarios separate."""
    if not scenario_or_key:
        return False
    if isinstance(scenario_or_key, dict):
        k = str(scenario_or_key.get("key") or scenario_or_key.get("scenario") or "").strip().lower()
        base = str(scenario_or_key.get("base_scenario") or "").strip().lower()
        name = str(scenario_or_key.get("name") or "").strip().lower()
        if k in ANOMALOUS_INCURSIONS_SCENARIO_KEYS or base in ANOMALOUS_INCURSIONS_SCENARIO_KEYS:
            return True
        return "anomalous incursions" in name
    s = str(scenario_or_key).strip().lower()
    if s in _NULL_SCENARIO_STRINGS:
        return False
    if s in ANOMALOUS_INCURSIONS_SCENARIO_KEYS:
        return True
    if s.startswith("custom"):
        return False
    resolved = resolve_scenario_key(s)
    if resolved in ANOMALOUS_INCURSIONS_SCENARIO_KEYS:
        return True
    try:
        scen = get_scenario(s)
        return str(scen.get("base_scenario") or "").strip().lower() in ANOMALOUS_INCURSIONS_SCENARIO_KEYS
    except Exception:
        return False


def get_max_campaign_chapters(scenario_or_key: dict | str | None) -> int:
    """Universal 11-Chapter Arc across all scenarios (Chapters 1-10 Story + Chapter 11 Playable Epilogue)."""
    return 11


HIGH_SCHOOL_SCENARIO_KEYS = frozenset({
    "high_school_drama",
    "nsfw_high_school_drama",
    "furry_high_school_drama",
    "nsfw_furry_high_school_drama",
    "high_school",
    "highschool",
    "school",
})


def is_high_school_scenario(scenario_or_key: dict | str | None) -> bool:
    """Return True strictly if the scenario is one of the high school scenarios or carries high_school tags."""
    if not scenario_or_key:
        return False
    if isinstance(scenario_or_key, str) and scenario_or_key.strip().lower() in _NULL_SCENARIO_STRINGS:
        return False
    if has_tag(scenario_or_key, "high_school") or has_tag(scenario_or_key, "school"):
        return True
    if isinstance(scenario_or_key, dict):
        k = str(scenario_or_key.get("key") or scenario_or_key.get("scenario") or "").strip().lower()
        base = str(scenario_or_key.get("base_scenario") or "").strip().lower()
        name = str(scenario_or_key.get("name") or "").strip().lower()
        if k in HIGH_SCHOOL_SCENARIO_KEYS or base in HIGH_SCHOOL_SCENARIO_KEYS:
            return True
        return "high school" in name
    s = str(scenario_or_key).strip().lower()
    if s in HIGH_SCHOOL_SCENARIO_KEYS:
        return True
    if s.startswith("custom"):
        return False
    resolved = resolve_scenario_key(s)
    if resolved in HIGH_SCHOOL_SCENARIO_KEYS:
        return True
    try:
        scen = get_scenario(s)
        return str(scen.get("base_scenario") or "").strip().lower() in HIGH_SCHOOL_SCENARIO_KEYS or has_tag(scen, "high_school")
    except Exception:
        return False


def has_school_campus_mechanics(scenario_or_key: dict | str | None) -> bool:
    """Return True when campus systems (school roster, class schedules, gate lockdown, school clubs,
    campus gossip) should run: pure school scenarios plus the Anomalous High hybrid.

    `is_school_scenario()` stays False for the hybrid so that non-combat school rules and the
    school-only location seed never override the Anomalous Incursions city systems.
    """
    return is_anomalous_high_school_scenario(scenario_or_key) or is_school_scenario(scenario_or_key)


PRESET_HIGH_SCHOOL_KEYS = frozenset({
    "high_school_drama",
    "nsfw_high_school_drama",
    "furry_high_school_drama",
    "nsfw_furry_high_school_drama",
})


def is_preset_high_school_session(scenario_or_key: dict | str | None) -> bool:
    """Return True strictly for the 4 preset High School Drama scenarios (excluding custom/combinator/AHS)."""
    if not scenario_or_key:
        return False
    if isinstance(scenario_or_key, dict):
        if scenario_or_key.get("is_combinator") or scenario_or_key.get("combinator_genres"):
            return False
        raw_k = str(scenario_or_key.get("key") or scenario_or_key.get("scenario") or "").strip().lower()
    else:
        raw_k = str(scenario_or_key).strip().lower()
    if not raw_k or raw_k in _NULL_SCENARIO_STRINGS or raw_k.startswith("custom"):
        return False
    return raw_k in PRESET_HIGH_SCHOOL_KEYS or COMMON_SCENARIO_ALIASES.get(raw_k) in PRESET_HIGH_SCHOOL_KEYS


def is_student_academic_session(
    scenario_or_key: dict | str | None,
    origin_mode: str | None = None,
) -> bool:
    """Return True iff the session is a preset High School Drama or student-origin Anomalous High session."""
    if is_preset_high_school_session(scenario_or_key):
        return True
    if not is_anomalous_high_school_scenario(scenario_or_key):
        return False
    from mechanics.characters.rosters.origin_mode import normalize_origin_mode

    eff_origin = origin_mode
    if not eff_origin and isinstance(scenario_or_key, dict):
        eff_origin = scenario_or_key.get("origin_mode")
    return normalize_origin_mode(eff_origin) == "student"


def is_character_male(gender_or_char: Any) -> bool:
    """Returns True if the character or gender string represents a male character."""
    if not gender_or_char:
        return False
    if isinstance(gender_or_char, dict):
        g_val = str(
            gender_or_char.get("gender")
            or gender_or_char.get("player_gender")
            or gender_or_char.get("sex")
            or ""
        ).strip().lower()
    elif hasattr(gender_or_char, "gender"):
        g_val = str(getattr(gender_or_char, "gender") or "").strip().lower()
    elif hasattr(gender_or_char, "player_gender"):
        g_val = str(getattr(gender_or_char, "player_gender") or "").strip().lower()
    else:
        g_val = str(gender_or_char).strip().lower()

    if not g_val:
        return False

    # Exact fast paths
    if g_val in ("m", "male", "man", "boy", "guy", "masculine", "he", "him", "his"):
        return True
    if g_val in ("f", "female", "woman", "girl", "lady", "tomboy", "she", "her", "hers"):
        return False

    # Explicit rejection of female keywords first (handles "tomboy", "woman", etc.)
    if re.search(r"\b(female|woman|girl|lady|tomboy|she|her|hers)\b", g_val, re.IGNORECASE):
        return False

    # Explicit match on male keywords (avoiding single \bm\b which matches "'m" in "I'm")
    if re.search(r"\b(male|man|boy|guy|masculine|he|him|his)\b", g_val, re.IGNORECASE):
        return True

    return False


def should_skew_female_npcs(scenario_or_key: dict | str | None, player_gender_or_char: Any) -> bool:
    """
    Returns True if in High School or Anomalous Incursions scenario AND the player character is male,
    mandating an elevated female NPC generation rate (approx 2/3 female).
    For female or other player characters, returns False (standard balanced/random distribution).
    """
    if not is_character_male(player_gender_or_char):
        return False
    return is_high_school_scenario(scenario_or_key) or is_anomalous_incursions_scenario(scenario_or_key)


def get_npc_female_target_ratio(scenario_or_key: dict | str | None, player_gender_or_char: Any) -> float:
    """Returns 2/3 (0.6667) if scenario and player gender require female NPC skew, else 0.5."""
    if should_skew_female_npcs(scenario_or_key, player_gender_or_char):
        return 2.0 / 3.0
    return 0.5


def is_scenario_skewed_for_female_npcs(scenario_or_key: dict | str | None, player_gender_or_char: Any = None) -> bool:
    """
    Public contract alias: Returns True if in High School or Anomalous Incursions scenario
    AND the player character is male, mandating an elevated female NPC generation rate.
    """
    return should_skew_female_npcs(scenario_or_key, player_gender_or_char)


def resolve_scenario_npc_gender(
    scenario_or_key: dict | str | None,
    player_gender_or_char: Any = None,
    rng: Any = None,
) -> str:
    """
    Deterministically or randomly resolves an NPC's gender ('male' or 'female')
    based on scenario rules and player character gender.
    If skewed (High School or Anomalous Incursions with a male protagonist),
    female rate is ~2/3 (66.7%). Otherwise 50/50.
    """
    rand_fn = rng.random if rng is not None else random.random
    if should_skew_female_npcs(scenario_or_key, player_gender_or_char):
        return "female" if rand_fn() < (2.0 / 3.0) else "male"
    return "female" if rand_fn() < 0.5 else "male"


def is_school_scenario(scenario_key: str | dict | None) -> bool:
    """Re-export alias checking if scenario is a school/academy setting."""
    try:
        from mechanics.world.locations.seeds import is_school_scenario as _is_school
        if isinstance(scenario_key, dict):
            k = str(scenario_key.get("id") or scenario_key.get("name") or "")
        else:
            k = str(scenario_key or "")
        return _is_school(k)
    except Exception:
        s = str(scenario_key or "").lower()
        return any(x in s for x in ("school", "academy", "high_school"))


def get_scenario_currency(scenario_or_key: dict | str | None) -> dict[str, str]:
    """Return currency metadata (key, name, symbol, placement) matching web/src/utils/currency.js."""
    if isinstance(scenario_or_key, dict):
        raw = str(scenario_or_key.get("id") or scenario_or_key.get("name") or "fantasy")
    else:
        raw = str(scenario_or_key or "fantasy")
    key = raw.strip().lower()

    if "anomalous" in key or "sci_fi" in key or "scifi" in key or "sci-fi" in key or "space" in key:
        return {"key": "credits", "name": "Credits", "symbol": "₵", "placement": "prefix"}
    if "high_school" in key or "highschool" in key or "academy" in key or "school" in key:
        return {"key": "yen", "name": "Yen", "symbol": "¥", "placement": "prefix"}
    if "slice_of_life" in key or "modern" in key:
        return {"key": "dollars", "name": "Cash", "symbol": "$", "placement": "prefix"}
    if "cyberpunk" in key:
        return {"key": "eddies", "name": "Eurodollars", "symbol": "€$", "placement": "suffix"}
    if "steampunk" in key:
        return {"key": "sovereigns", "name": "Sovereigns", "symbol": "£", "placement": "prefix"}
    if "post_apocalypse" in key or "postapoc" in key or "post_apoc" in key or "wasteland" in key:
        return {"key": "caps", "name": "Caps", "symbol": "Caps", "placement": "suffix"}
    if "dark_fantasy" in key:
        return {"key": "crowns", "name": "Crowns", "symbol": "Crowns", "placement": "suffix"}
    return {"key": "gold", "name": "Gold", "symbol": "G", "placement": "suffix"}


def format_scenario_currency(
    amount: int | float | None,
    scenario_or_key: dict | str | None,
    *,
    include_name: bool = False,
) -> str:
    """Format an integer currency amount with the scenario's symbol/placement."""
    cur = get_scenario_currency(scenario_or_key)
    try:
        num = int(round(float(amount))) if amount is not None else 0
    except (TypeError, ValueError):
        num = 0
    formatted_abs = f"{abs(num):,}"
    sign = "-" if num < 0 else ""
    if cur["placement"] == "prefix":
        base = f"{sign}{cur['symbol']}{formatted_abs}"
    else:
        base = f"{sign}{formatted_abs} {cur['symbol']}"
    if include_name and cur["symbol"] != cur["name"]:
        return f"{base} ({cur['name']})"
    return base

