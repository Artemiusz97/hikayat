"""Layer-2 Arcane Arts taxonomy, genre display skins, and spell-system mode resolution."""
from __future__ import annotations

import re
from typing import Any, Literal, Mapping

from content.scenario_data import (
    TAG_ALIASES,
    get_scenario_tags,
    is_anomalous_incursions_scenario,
    load_genres,
    resolve_scenario_key,
    resolve_tag_keys,
)

SpellSystemMode = Literal["anomalous", "arcane", "tech_protocol", "none"]

ARCANE_ARTS: tuple[str, ...] = (
    "conduit",
    "bastion",
    "bane",
    "noetics",
    "calling",
    "flux",
)

LEGACY_SCHOOL_TO_ART: dict[str, str] = {
    "evocation": "conduit",
    "conjuration": "calling",
    "abjuration": "bastion",
    "necromancy": "bane",
    "illusion": "noetics",
    "divination": "noetics",
    "enchantment": "noetics",
    "transmutation": "flux",
}

_ART_DISPLAY_KEYS: dict[str, dict[str, str]] = {
    "arcane": {
        "conduit": "arts.conduit",
        "bastion": "arts.bastion",
        "bane": "arts.bane",
        "noetics": "arts.noetics",
        "calling": "arts.calling",
        "flux": "arts.flux",
    },
    "steampunk": {
        "conduit": "arts.aetherics",
        "bastion": "arts.stabilizer",
        "bane": "arts.corrosive",
        "noetics": "arts.mesmerics",
        "calling": "arts.automata",
        "flux": "arts.chrono_steam",
    },
    "tech_protocol": {
        "conduit": "arts.overload",
        "bastion": "arts.firewall",
        "bane": "arts.malware",
        "noetics": "arts.neural",
        "calling": "arts.proxies",
        "flux": "arts.overclock",
    },
}

_ANOMALOUS_TOKEN_SET: frozenset[str] = frozenset({
    "anomalous",
    "anomalous_incursions",
    "anomalous_high_school",
    "nsfw_gore_anomalous_incursions",
    "furry_anomalous_incursions",
    "nsfw_furry_gore_anomalous_incursions",
    "nsfw_gore_anomalous_high_school",
    "furry_anomalous_high_school",
    "nsfw_furry_gore_anomalous_high_school",
    "urban_anomalies",
})

_ARCANE_MODE_TOKENS: frozenset[str] = frozenset({
    "fantasy",
    "dark_fantasy",
    "isekai",
    "isekai_fantasy",
    "nsfw_isekai_fantasy",
    "urban_fantasy",
    "steampunk",
    "magical_academy",
    "academy",
})

_TECH_PROTOCOL_MODE_TOKENS: frozenset[str] = frozenset({
    "cyberpunk",
    "sci_fi",
    "space",
    "scifi",
    "sci-fi",
    "science_fiction",
    "space_frontier",
})

_NULL_SCENARIO_STRINGS: frozenset[str] = frozenset({"", "none", "null", "undefined"})


def canonicalize_art(art_id: str | None) -> str:
    """Resolve an Arcane Art ID or legacy school name onto one of the 6 Arcane Arts."""
    raw = str(art_id or "").strip().lower()
    if raw in ARCANE_ARTS:
        return raw
    if raw in LEGACY_SCHOOL_TO_ART:
        return LEGACY_SCHOOL_TO_ART[raw]
    return raw or "conduit"


def _collect_raw_tokens(raw_tags: Any, out: set[str]) -> bool:
    """Collect normalized tag/key tokens and return True if an explicit anomalous token is found."""
    if not raw_tags:
        return False
    items: list[str]
    if isinstance(raw_tags, str):
        items = [tok for tok in re.split(r"[\s,+\-]+", raw_tags.strip().lower()) if tok]
    elif isinstance(raw_tags, (list, tuple, set, frozenset)):
        items = [str(item).strip().lower() for item in raw_tags if item is not None and str(item).strip()]
    else:
        return False

    genres_data = load_genres()
    for item in items:
        norm = item.replace("-", "_").replace(" ", "_")
        if norm in _ANOMALOUS_TOKEN_SET:
            return True
        if norm in genres_data or norm in TAG_ALIASES:
            out.add(norm)
            if norm in TAG_ALIASES:
                out.add(TAG_ALIASES[norm])
            for resolved in resolve_tag_keys(norm):
                out.add(resolved)
            continue
        if is_anomalous_incursions_scenario(norm):
            return True
        out.add(norm)
    return False


def _collect_custom_combinator_tokens(raw_val: str, tokens: set[str]) -> bool:
    """Parse ``custom_combinator_*`` tokens with delimiter boundaries; return True if anomalous."""
    part = str(raw_val or "").strip().lower()
    if part.startswith("custom_combinator_"):
        part = part[len("custom_combinator_"):]
    if not part:
        return False

    for anom_tok in _ANOMALOUS_TOKEN_SET:
        variants = (anom_tok, anom_tok.replace("_", " "), anom_tok.replace("_", "-"))
        if any(re.search(rf"(?:^|[_\-\s,+]){re.escape(v)}(?:$|[_\-\s,+])", part) for v in variants):
            return True

    genres_data = load_genres()
    known_keys = set(genres_data.keys()) | set(TAG_ALIASES.keys())
    for k in known_keys:
        variants = {k, k.replace("_", " "), k.replace("_", "-")}
        if any(re.search(rf"(?:^|[_\-\s,+]){re.escape(v)}(?:$|[_\-\s,+])", part) for v in variants):
            tokens.add(TAG_ALIASES.get(k, k))
    return False


def _is_steampunk_scenario(scenario: Any) -> bool:
    if isinstance(scenario, Mapping):
        for field in ("key", "scenario", "base_scenario", "genre"):
            val = str(scenario.get(field) or "").strip().lower()
            if "steampunk" in val or "clockwork" in val:
                return True
        for field in ("tags", "combinator_genres"):
            raw = scenario.get(field)
            if isinstance(raw, str) and "steampunk" in raw.lower():
                return True
            if isinstance(raw, (list, tuple, set, frozenset)):
                if any("steampunk" in str(t).lower() for t in raw):
                    return True
        return False
    raw = str(scenario or "").strip().lower()
    if "steampunk" in raw or "clockwork" in raw:
        return True
    if raw and raw not in _NULL_SCENARIO_STRINGS and not raw.startswith("custom_combinator_"):
        return "steampunk" in get_scenario_tags(resolve_scenario_key(raw))
    return False


def resolve_spell_system_mode(scenario: Any) -> SpellSystemMode:
    """Resolve scenario spell-system mode with strict precedence:
    ``anomalous > arcane > tech_protocol > none``.

    Checks Anomalous presets and tokens *before* ``urban_fantasy`` so Anomalous
    scenarios (which carry ``urban_fantasy`` tags) always stay in ``"anomalous"``.
    """
    if scenario is None:
        return "arcane"

    if isinstance(scenario, str):
        raw = scenario.strip().lower()
        if raw in _NULL_SCENARIO_STRINGS:
            return "arcane"
        norm_raw = raw.replace("-", "_").replace(" ", "_")
        if norm_raw in _ARCANE_MODE_TOKENS or TAG_ALIASES.get(raw) in _ARCANE_MODE_TOKENS or TAG_ALIASES.get(norm_raw) in _ARCANE_MODE_TOKENS:
            return "arcane"
        if norm_raw in _TECH_PROTOCOL_MODE_TOKENS or TAG_ALIASES.get(raw) in _TECH_PROTOCOL_MODE_TOKENS or TAG_ALIASES.get(norm_raw) in _TECH_PROTOCOL_MODE_TOKENS:
            return "tech_protocol"
        genres_data = load_genres()
        if (
            (norm_raw in genres_data or raw in TAG_ALIASES or norm_raw in TAG_ALIASES)
            and norm_raw not in _ANOMALOUS_TOKEN_SET
        ):
            return "none"
        if is_anomalous_incursions_scenario(scenario):
            return "anomalous"
        tokens: set[str] = set()
        if raw.startswith("custom_combinator_"):
            if _collect_custom_combinator_tokens(raw, tokens):
                return "anomalous"
        else:
            resolved = resolve_scenario_key(raw)
            if is_anomalous_incursions_scenario(resolved):
                return "anomalous"
            tokens.add(raw)
            tokens.add(resolved)
            tokens.update(get_scenario_tags(resolved))
    elif isinstance(scenario, Mapping):
        if is_anomalous_incursions_scenario(scenario):
            return "anomalous"
        genres_data = load_genres()
        tokens = set()
        for field in ("key", "scenario", "base_scenario", "genre"):
            val = str(scenario.get(field) or "").strip().lower()
            if not val:
                continue
            if val.startswith("custom_combinator_"):
                if _collect_custom_combinator_tokens(val, tokens):
                    return "anomalous"
                continue
            norm_val = val.replace("-", "_").replace(" ", "_")
            if norm_val in _ANOMALOUS_TOKEN_SET:
                return "anomalous"
            if norm_val in genres_data or norm_val in TAG_ALIASES or val in TAG_ALIASES:
                tokens.add(norm_val)
                tokens.add(TAG_ALIASES.get(val, TAG_ALIASES.get(norm_val, norm_val)))
                continue
            if is_anomalous_incursions_scenario(val):
                return "anomalous"
            tokens.add(val)
            resolved = resolve_scenario_key(val)
            if is_anomalous_incursions_scenario(resolved):
                return "anomalous"
            tokens.add(resolved)
            tokens.update(get_scenario_tags(resolved))
        for field in ("tags", "combinator_genres"):
            if _collect_raw_tokens(scenario.get(field), tokens):
                return "anomalous"
    else:
        return "arcane"

    if tokens & _ARCANE_MODE_TOKENS:
        return "arcane"
    if tokens & _TECH_PROTOCOL_MODE_TOKENS:
        return "tech_protocol"
    return "none"


def get_art_display_key(art_id: str, scenario: Any = None) -> str:
    """Return the genre-skinned localization key for an Arcane Art ID or legacy school."""
    canon_art = canonicalize_art(art_id)
    mode = resolve_spell_system_mode(scenario)
    if mode == "tech_protocol":
        bucket = "tech_protocol"
    elif mode == "arcane" and _is_steampunk_scenario(scenario):
        bucket = "steampunk"
    else:
        bucket = "arcane"
    return _ART_DISPLAY_KEYS[bucket].get(canon_art, f"arts.{canon_art}")


__all__ = [
    "ARCANE_ARTS",
    "LEGACY_SCHOOL_TO_ART",
    "SpellSystemMode",
    "canonicalize_art",
    "get_art_display_key",
    "resolve_spell_system_mode",
]
