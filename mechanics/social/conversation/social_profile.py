"""Unified NpcSocialProfile, 3-tier dialogue privacy matrix, and custom-action parity classifier.

Belongs here: pure Layer-2 social profile derivation, venue privacy modifier evaluation,
player common-ground checks, and word-boundary custom dialogue classification.
Does not belong here: SQLite mutations (`db/`), turn orchestration (`services/`), or FastAPI (`api/`).
"""
from __future__ import annotations

from dataclasses import dataclass, field
import json
from typing import Any, Iterable, Mapping, Sequence

from content.scenario_data import is_nsfw_scenario

SOCIAL_CATEGORIES: tuple[str, ...] = (
    "friendly",
    "funny",
    "deep",
    "flirty",
    "lewd",
    "bold",
    "quest",
    "utility",
    "exit",
)

LEGACY_TO_SOCIAL_CATEGORY: dict[str, str] = {
    "friendly_situational": "friendly",
    "humor_banter": "funny",
    "get_to_know": "deep",
    "callbacks_history": "deep",
    "flirt_chemistry": "flirty",
    "friction_rivalry": "bold",
    "lewd_explicit": "lewd",
    "clear_the_air": "utility",
}

_TRAIT_MOD_CATEGORIES: tuple[str, ...] = (
    "friendly",
    "funny",
    "deep",
    "flirty",
    "lewd",
    "bold",
)

_PROVOCATIVE_TAG_ORDER: tuple[str, ...] = (
    "candid",
    "bold",
    "provocateur",
    "shameless",
)

_PRIVACY_TIERS: tuple[str, ...] = ("public", "discreet", "private")

_LATE_NIGHT_SAFE_LOCATION_TOKENS: tuple[str, ...] = (
    "desire_room",
    "desire room",
    "bedroom",
    "residence",
    "dorm",
    "apartment",
    "home",
    "love_hotel",
    "love hotel",
)

_PUBLIC_THRILL_TOKENS: tuple[str, ...] = (
    "public_thrill",
    "public thrill",
    "risk of being caught",
    "exhibition",
)

_EXIT_KEYWORDS: tuple[str, ...] = (
    "goodbye",
    "good bye",
    "bye",
    "farewell",
    "leave conversation",
    "end conversation",
    "walk away",
    "heading out",
    "head out",
    "see you later",
    "catch you later",
    "gotta go",
    "have to go",
    "take care",
)

_UTILITY_KEYWORDS: tuple[str, ...] = (
    "apologize",
    "apology",
    "make amends",
    "clear the air",
    "own up",
    "my bad",
    "phone number",
    "contact info",
    "line id",
    "exchange numbers",
    "walk together",
    "walk with",
    "stroll with",
    "move somewhere quieter",
    "quieter spot",
    "private spot",
    "join my party",
    "come with me",
    "recruit",
    "convince to stay",
    "stay a little longer",
)

_QUEST_KEYWORDS: tuple[str, ...] = (
    "quest",
    "mission",
    "bounty",
    "contract",
    "clue",
    "clues",
    "evidence",
    "case file",
    "objective",
    "investigation",
    "investigate",
    "break the news",
    "report back",
    "mission briefing",
    "assignment brief",
)

LEWD_EXPLICIT_KEYWORDS: tuple[str, ...] = (
    "fuck",
    "fucking",
    "naked",
    "nude",
    "undress",
    "strip",
    "panties",
    "lingerie",
    "bra",
    "cock",
    "dick",
    "pussy",
    "clit",
    "tits",
    "boobs",
    "breasts",
    "ass",
    "oral",
    "blowjob",
    "lick",
    "moan",
    "turn on",
    "turn-on",
    "turn ons",
    "fetish",
    "kink",
    "kinky",
    "horny",
    "aroused",
    "hard for you",
    "sleep with me",
    "come to bed",
    "spend the night",
    "into bed",
    "make out",
    "sex",
    "sexual",
    "lewd",
    "dirty talk",
    "sensitive spot",
    "fondle",
    "grope",
    "seduce",
)
_LEWD_EXPLICIT_KEYWORDS = LEWD_EXPLICIT_KEYWORDS

_FLIRTY_KEYWORDS: tuple[str, ...] = (
    "flirt",
    "flirty",
    "wink",
    "charm",
    "charming",
    "gaze",
    "blush",
    "gorgeous",
    "handsome",
    "sexy",
    "cute",
    "kiss",
    "hold your hand",
    "lean close",
    "pull close",
    "romantic",
    "crush",
    "on a date",
    "date night",
    "chemistry",
    "seductive",
    "compliment",
    "sweetheart",
    "darling",
    "beautiful",
    "attracted to",
    "miss you",
    "heart skip",
)

_HOSTILE_PUSHY_KEYWORDS: tuple[str, ...] = (
    "insult",
    "mock",
    "humiliate",
    "belittle",
    "sneer",
    "pathetic",
    "worthless",
    "trash",
    "idiot",
    "stupid",
    "shut up",
    "threaten",
    "back off",
    "hate you",
    "jerk",
    "bastard",
    "bitch",
    "loser",
    "demand",
    "force you",
    "stop ignoring me",
    "answer me",
    "you owe me",
    "pushy",
    "creep",
)

_BOLD_KEYWORDS: tuple[str, ...] = (
    "challenge",
    "call out",
    "confront",
    "push back",
    "bluff",
    "stand firm",
    "rival",
    "wager",
    "bet you",
    "arm-wrestle",
    "dare",
    "prove it",
    "call your bluff",
    "argue",
    "debate",
    "disagree",
    "straight up",
    "cut the crap",
    "stop dodging",
)

_FUNNY_KEYWORDS: tuple[str, ...] = (
    "joke",
    "jokes",
    "pun",
    "puns",
    "funny",
    "laugh",
    "hilarious",
    "banter",
    "quip",
    "tease",
    "teasing",
    "meme",
    "sarcasm",
    "sarcastic",
    "prank",
    "kidding",
    "humor",
    "comedic",
    "ridiculous",
    "dry humor",
    "crack a",
    "silly",
)

_DEEP_KEYWORDS: tuple[str, ...] = (
    "dream",
    "dreams",
    "ambition",
    "ambitions",
    "future",
    "past",
    "childhood",
    "family",
    "parents",
    "fear",
    "fears",
    "regret",
    "believe",
    "belief",
    "philosophy",
    "meaning",
    "duty",
    "purpose",
    "secret",
    "secrets",
    "honest",
    "truth",
    "remember",
    "promise",
    "feelings",
    "why do you",
    "what matters",
    "open up",
    "confide",
    "hobby",
    "hobbies",
    "passion",
    "lore",
    "history",
    "backstory",
)

_WEATHER_COMMISERATION_KEYWORDS: tuple[str, ...] = (
    "rain",
    "raining",
    "storm",
    "thunder",
    "thunderstorm",
    "snow",
    "snowing",
    "blizzard",
    "cold",
    "freezing",
    "wind",
    "windy",
    "fog",
    "foggy",
    "heat",
    "heatwave",
    "humid",
    "muggy",
    "weather",
    "downpour",
    "pouring",
    "soaked",
    "drenched",
    "umbrella",
    "drizzle",
    "chilly",
    "hot out",
    "sunny",
    "cloud",
    "cloudy",
    "overcast",
)

@dataclass
class NpcSocialProfile:
    """Unified derived social, personality, taste, and privacy profile for one NPC."""

    npc_name: str
    max_social_energy: int
    dm_drain_mult: float
    category_dc_mods: dict[str, int]
    category_drain_mults: dict[str, float]
    category_aff_mults: dict[str, float]
    traits: tuple[str, ...]
    hobbies: tuple[str, ...]
    liked_topics: tuple[str, ...]
    disliked_topics: tuple[str, ...]
    liked_stances: tuple[str, ...]
    disliked_stances: tuple[str, ...]
    liked_season: str
    disliked_season: str
    liked_weather: str
    disliked_weather: str
    favorite_festival: str
    favorite_festival_title: str
    anomalous_tag: str
    openness_tier: str
    demeanor_id: str
    dynamic_id: str
    comfort_stage: str
    contrast_archetype: str
    provocative_tags: tuple[str, ...]
    provocative_voice_level: int
    discovered_facts: dict[str, set[str]] = field(default_factory=dict)
    has_public_thrill: bool = False
    faction_tags: tuple[str, ...] = ()
    outfit_energy_delta: int = 0
    outfit_vibe_delta: int = 0
    status_vibe_delta: int = 0
    liked_seasons: tuple[str, ...] = ()
    disliked_seasons: tuple[str, ...] = ()
    liked_weathers: tuple[str, ...] = ()
    disliked_weathers: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.liked_seasons and self.liked_season:
            self.liked_seasons = (self.liked_season,)
        elif self.liked_seasons and not self.liked_season:
            self.liked_season = self.liked_seasons[0]
        if not self.disliked_seasons and self.disliked_season:
            self.disliked_seasons = (self.disliked_season,)
        elif self.disliked_seasons and not self.disliked_season:
            self.disliked_season = self.disliked_seasons[0]
        if not self.liked_weathers and self.liked_weather:
            self.liked_weathers = (self.liked_weather,)
        elif self.liked_weathers and not self.liked_weather:
            self.liked_weather = self.liked_weathers[0]
        if not self.disliked_weathers and self.disliked_weather:
            self.disliked_weathers = (self.disliked_weather,)
        elif self.disliked_weathers and not self.disliked_weather:
            self.disliked_weather = self.disliked_weathers[0]


def _safe_int(val: Any, default: int = 0) -> int:
    if val is None or isinstance(val, bool):
        return default
    try:
        return int(float(val))
    except (TypeError, ValueError):
        return default


def _parse_json_mapping(raw: Any) -> dict[str, Any]:
    if isinstance(raw, Mapping):
        return dict(raw)
    if isinstance(raw, str) and raw.strip().startswith("{"):
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                return parsed
        except (ValueError, TypeError):
            return {}
    return {}


def _canonicalize_traits(
    ent: Mapping[str, Any],
    basic: Mapping[str, Any],
    *,
    trait_registry: Mapping[str, Mapping[str, Any]] | None = None,
) -> tuple[str, ...]:
    if trait_registry is None:
        from mechanics.characters.traits import TRAIT_REGISTRY

        trait_registry = TRAIT_REGISTRY
    label_to_id = {
        str(spec.get("label") or "").strip().lower(): tid
        for tid, spec in trait_registry.items()
    }
    raw_traits = ent.get("unlocked_traits") or ent.get("traits") or basic.get("traits") or ()
    if isinstance(raw_traits, str):
        raw_iter: Sequence[Any] = [p.strip() for p in raw_traits.split(",") if p.strip()]
    elif isinstance(raw_traits, Sequence):
        raw_iter = raw_traits
    else:
        raw_iter = ()
    out: list[str] = []
    seen: set[str] = set()
    for item in raw_iter:
        if isinstance(item, Mapping):
            raw_s = str(item.get("id") or item.get("name") or item.get("label") or "")
        else:
            raw_s = str(item or "")
        key = raw_s.strip().lower()
        if not key:
            continue
        if key in trait_registry:
            canon = key
        elif key in label_to_id:
            canon = label_to_id[key]
        else:
            slug = key.replace(" ", "_")
            canon = slug if slug in trait_registry else slug
        if canon and canon not in seen:
            seen.add(canon)
            out.append(canon)
    return tuple(out)


def _extract_stance_ids(
    raw_values: Any,
    registry: Mapping[str, Mapping[str, Any]],
) -> tuple[str, ...]:
    if isinstance(raw_values, str):
        items: Sequence[Any] = [p.strip() for p in raw_values.split(",") if p.strip()]
    elif isinstance(raw_values, Iterable) and not isinstance(raw_values, (bytes, Mapping)):
        items = list(raw_values)
    else:
        items = ()

    out: list[str] = []
    seen: set[str] = set()
    for item in items:
        low = str(item or "").strip().lower()
        if not low:
            continue
        matched_id = ""
        if low in registry:
            matched_id = low
        else:
            for sid, spec in registry.items():
                lbl = str(spec.get("label") or "").strip().lower()
                if lbl and (low == lbl or lbl in low):
                    matched_id = sid
                    break
        if matched_id and matched_id not in seen:
            seen.add(matched_id)
            out.append(matched_id)
    return tuple(out)


def _extract_faction_tags(entity: Mapping[str, Any], basic: Mapping[str, Any] | None = None) -> tuple[str, ...]:
    b = basic or {}
    raw_candidates: list[Any] = [
        entity.get("faction"),
        entity.get("faction_id"),
        entity.get("club"),
        entity.get("club_id"),
        entity.get("school_club"),
        b.get("faction"),
        b.get("faction_id"),
        b.get("club"),
        b.get("club_id"),
        b.get("school_club"),
    ]
    for list_key in ("factions", "clubs"):
        for src in (entity.get(list_key), b.get(list_key)):
            if isinstance(src, Iterable) and not isinstance(src, (str, bytes, Mapping)):
                raw_candidates.extend(src)

    out: list[str] = []
    seen: set[str] = set()
    for cand in raw_candidates:
        if isinstance(cand, Mapping):
            val = str(cand.get("id") or cand.get("name") or "").strip().lower()
        else:
            val = str(cand or "").strip().lower()
        if val and val not in ("none", "unknown", "unaffiliated") and val not in seen:
            seen.add(val)
            out.append(val)
    return tuple(out)


def _normalize_discoveries(discoveries: Any) -> dict[str, set[str]]:
    grouped: dict[str, set[str]] = {}
    if discoveries is None:
        return grouped
    if isinstance(discoveries, Mapping):
        for cat, vals in discoveries.items():
            c_key = str(cat or "").strip().lower()
            if not c_key:
                continue
            bucket = grouped.setdefault(c_key, set())
            if isinstance(vals, str):
                iter_vals: Iterable[Any] = [vals]
            elif isinstance(vals, Iterable) and not isinstance(vals, (bytes, Mapping)):
                iter_vals = vals
            else:
                iter_vals = ()
            for v in iter_vals:
                fk = str(v or "").strip().lower()
                if not fk:
                    continue
                bucket.add(fk)
                if ":" in fk:
                    prefix, suffix = fk.split(":", 1)
                    if prefix == c_key and suffix:
                        bucket.add(suffix)
        return grouped
    if isinstance(discoveries, Iterable) and not isinstance(discoveries, (str, bytes)):
        for row in discoveries:
            if not isinstance(row, Mapping):
                continue
            c_key = str(row.get("fact_category") or "").strip().lower()
            fk = str(row.get("fact_key") or "").strip().lower()
            if not c_key or not fk:
                continue
            bucket = grouped.setdefault(c_key, set())
            bucket.add(fk)
            if ":" in fk:
                prefix, suffix = fk.split(":", 1)
                if prefix == c_key and suffix:
                    bucket.add(suffix)
    return grouped


def _detect_public_thrill(app: Mapping[str, Any]) -> bool:
    chunks: list[str] = []
    for key in ("fetishes", "desires_and_kinks", "turn_ons"):
        raw = app.get(key)
        if isinstance(raw, str):
            chunks.append(raw.lower())
        elif isinstance(raw, Iterable) and not isinstance(raw, (bytes, Mapping)):
            for item in raw:
                if isinstance(item, Mapping):
                    chunks.append(str(item.get("id") or item.get("name") or "").lower())
                else:
                    chunks.append(str(item or "").lower())
    blob = " | ".join(chunks)
    return any(tok in blob for tok in _PUBLIC_THRILL_TOKENS)


def _comfort_energy_bonus(score: int) -> int:
    if score < 0:
        return -15
    if score < 50:
        return 0
    if score < 100:
        return 5
    if score < 150:
        return 10
    if score < 200:
        return 15
    return 20


def _is_late_night_penalty_applicable(
    current_minute: int,
    *,
    is_private_meetup: bool,
    session: Mapping[str, Any] | None,
) -> bool:
    if is_private_meetup:
        return False
    cur_m = _safe_int(current_minute, 480) % 1440
    if not (cur_m >= 1320 or cur_m < 360):
        return False
    if isinstance(session, Mapping):
        loc_probe = f"{session.get('current_node_id') or ''} {session.get('current_location') or ''}".lower()
        if any(tok in loc_probe for tok in _LATE_NIGHT_SAFE_LOCATION_TOKENS):
            return False
    return True


def _extract_player_stat(player_char: Mapping[str, Any], stat_key: str) -> int:
    sk = str(stat_key or "").strip().upper()
    if not sk:
        return 0
    low = sk.lower()
    stats_map = player_char.get("stats")
    if isinstance(stats_map, Mapping):
        for k in (sk, low, f"{low}_"):
            if k in stats_map and stats_map[k] is not None:
                return _safe_int(stats_map[k], 0)
    for k in (sk, low, f"{low}_"):
        if k in player_char and player_char[k] is not None:
            return _safe_int(player_char[k], 0)
    return 0


def canonicalize_social_category(raw_cat: str) -> str:
    """Map legacy `deck.py` category names into the 9 canonical `SOCIAL_CATEGORIES`."""
    key = str(raw_cat or "").strip().lower()
    if key in LEGACY_TO_SOCIAL_CATEGORY:
        return LEGACY_TO_SOCIAL_CATEGORY[key]
    if key in SOCIAL_CATEGORIES:
        return key
    return "friendly"


def resolve_npc_social_profile(
    contact_or_npc: Mapping[str, Any] | None,
    *,
    session: Mapping[str, Any] | None = None,
    discoveries: Any = None,
    is_nsfw: bool = False,
    allows_flirt: bool = False,
    is_private_meetup: bool = False,
    current_minute: int = 480,
    is_hurried: bool = False,
    player_equipped_items: Sequence[Mapping[str, Any]] | None = None,
    venue_context: Mapping[str, Any] | None = None,
    player_status_effects: Sequence[Any] | None = None,
) -> NpcSocialProfile:
    """Build a pure, deterministic `NpcSocialProfile` from an NPC/contact dict and context."""
    from mechanics.characters.rosters.anomalous_npc_tags import classify_anomalous_npc_tag
    from mechanics.characters.traits import (
        SOCIAL_STANCES_DISLIKES,
        SOCIAL_STANCES_LIKES,
        TRAIT_REGISTRY,
        derive_npc_hobbies_and_topics,
    )
    from mechanics.intimacy.logic import (
        compute_with_you_comfort,
        normalize_demeanor_id,
        normalize_dynamic_id,
        normalize_openness_tier,
        resolve_openness_contrast,
    )

    ent = dict(contact_or_npc) if isinstance(contact_or_npc, Mapping) else {}
    basic = _parse_json_mapping(ent.get("basic_info"))
    app = _parse_json_mapping(ent.get("appearance"))
    if not app:
        app = _parse_json_mapping(basic.get("appearance"))

    npc_name = str(ent.get("name") or ent.get("npc_name") or basic.get("name") or "").strip()
    scenario = str(
        (session.get("scenario") if isinstance(session, Mapping) and session.get("scenario") else None)
        or ent.get("scenario")
        or "fantasy"
    )
    eff_is_nsfw = bool(is_nsfw)
    eff_allows_flirt = bool(allows_flirt)

    score = _safe_int(ent.get("relationship_score", ent.get("score", 0)), 0)
    track = str(ent.get("relationship_track") or ent.get("track") or "platonic").strip().lower()
    is_hostile = str(ent.get("disposition") or "").strip().lower() == "hostile" or score <= -51

    canon_traits = _canonicalize_traits(ent, basic, trait_registry=TRAIT_REGISTRY)

    # Social Energy capacity (Spec §3.1)
    trait_energy_sum = sum(
        int(TRAIT_REGISTRY[t].get("social_energy_mod", 0))
        for t in canon_traits
        if t in TRAIT_REGISTRY
    )
    trait_energy_clamped = max(-35, min(35, trait_energy_sum))
    energy_total = 100 + trait_energy_clamped + _comfort_energy_bonus(score)
    if is_private_meetup:
        energy_total += 25
    if _is_late_night_penalty_applicable(
        current_minute,
        is_private_meetup=bool(is_private_meetup),
        session=session,
    ):
        energy_total -= 15
    if is_hurried:
        energy_total -= 15

    outfit_energy_delta = 0
    outfit_vibe_delta = 0
    status_vibe_delta = 0
    cohesion_res: Mapping[str, Any] | None = None
    if player_equipped_items is not None:
        from mechanics.items.clothing import evaluate_outfit_cohesion

        eff_venue = dict(venue_context) if isinstance(venue_context, Mapping) else {}
        if not eff_venue and isinstance(session, Mapping):
            eff_venue = {
                "location": session.get("current_location") or "",
                "node_id": session.get("current_node_id") or "",
            }
        cohesion_res = evaluate_outfit_cohesion(player_equipped_items, venue_context=eff_venue or None)
    elif isinstance(session, Mapping) and isinstance(session.get("_player_outfit_cohesion"), Mapping):
        cohesion_res = session.get("_player_outfit_cohesion")

    if isinstance(cohesion_res, Mapping):
        outfit_energy_delta = _safe_int(cohesion_res.get("social_energy_delta"), 0)
        outfit_vibe_delta = _safe_int(cohesion_res.get("vibe_delta"), 0)
        energy_total += outfit_energy_delta

    if player_equipped_items is not None:
        from mechanics.items.equipment.metadata import parse_equipment_metadata
        from mechanics.items.mods import resolve_item_mod_bonuses

        mod_social_delta = 0
        for eq_it in player_equipped_items:
            if not isinstance(eq_it, Mapping):
                continue
            if ("equipped" in eq_it or "is_equipped" in eq_it) and not (
                eq_it.get("equipped") or eq_it.get("is_equipped")
            ):
                continue
            eq_meta = parse_equipment_metadata(dict(eq_it))
            mod_social_delta += _safe_int(resolve_item_mod_bonuses(eq_meta)["social"]["impression_bonus"], 0)
        outfit_vibe_delta += mod_social_delta

    eff_player_statuses: Any = player_status_effects
    if eff_player_statuses is None and isinstance(session, Mapping):
        if session.get("player_status_effects") is not None:
            eff_player_statuses = session.get("player_status_effects")
        elif isinstance(session.get("character"), Mapping) and session["character"].get("status_effects") is not None:
            eff_player_statuses = session["character"].get("status_effects")
        elif isinstance(session.get("player_character"), Mapping) and session["player_character"].get("status_effects") is not None:
            eff_player_statuses = session["player_character"].get("status_effects")
    if isinstance(eff_player_statuses, str):
        s_raw = eff_player_statuses.strip()
        if s_raw.startswith("["):
            try:
                parsed_se = json.loads(s_raw)
                eff_player_statuses = parsed_se if isinstance(parsed_se, list) else []
            except (TypeError, ValueError):
                eff_player_statuses = []
        elif s_raw:
            eff_player_statuses = [s_raw]
        else:
            eff_player_statuses = []
    if isinstance(eff_player_statuses, Sequence) and not isinstance(eff_player_statuses, (str, bytes)):
        from mechanics.combat.status_effects import extract_status_effect_modifiers

        vibe_sum = 0
        for p_eff in eff_player_statuses:
            vibe_sum += _safe_int(extract_status_effect_modifiers(p_eff).get("vibe_bonus"), 0)
        if vibe_sum >= 10:
            status_vibe_delta = 2
        elif vibe_sum >= 1:
            status_vibe_delta = 1
        elif vibe_sum <= -10:
            status_vibe_delta = -2
        elif vibe_sum < 0:
            status_vibe_delta = -1
        outfit_vibe_delta += status_vibe_delta

    max_social_energy = max(55, min(165, energy_total))

    # DM drain multiplier & per-category trait modifiers (Spec §3.2, §5.2, §7.2)
    dm_mult = 1.0
    cat_dc: dict[str, int] = {cat: 0 for cat in _TRAIT_MOD_CATEGORIES}
    cat_drain: dict[str, float] = {cat: 1.0 for cat in _TRAIT_MOD_CATEGORIES}
    cat_aff: dict[str, float] = {cat: 1.0 for cat in _TRAIT_MOD_CATEGORIES}

    for tid in canon_traits:
        spec = TRAIT_REGISTRY.get(tid)
        if not spec:
            continue
        dm_mult *= float(spec.get("dm_drain_mult", 1.0))
        mods = spec.get("category_modifiers")
        if not isinstance(mods, Mapping):
            continue
        for cat in _TRAIT_MOD_CATEGORIES:
            c_mod = mods.get(cat)
            if not isinstance(c_mod, Mapping):
                continue
            dc_d = _safe_int(c_mod.get("dc", 0), 0)
            drain_m = float(c_mod.get("drain_mult", 1.0))
            aff_m = float(c_mod.get("aff_mult", 1.0))
            if tid == "guarded" and cat == "deep" and score >= 100:
                dc_d = max(0, dc_d - 1)
                drain_m = 1.0 + (drain_m - 1.0) * 0.5
            cat_dc[cat] += dc_d
            cat_drain[cat] *= drain_m
            cat_aff[cat] *= aff_m

    dm_drain_mult = round(max(0.65, min(1.25, dm_mult)), 3)
    category_dc_mods = {cat: max(-3, min(3, cat_dc[cat])) for cat in _TRAIT_MOD_CATEGORIES}
    category_drain_mults = {
        cat: round(max(0.65, min(1.55, cat_drain[cat])), 3) for cat in _TRAIT_MOD_CATEGORIES
    }
    category_aff_mults = {
        cat: round(max(0.70, min(1.45, cat_aff[cat])), 3) for cat in _TRAIT_MOD_CATEGORIES
    }

    # Anomalous tag & deterministic hobbies/topics/seasonal tastes (pure read-only)
    anomalous_tag = classify_anomalous_npc_tag(
        ent,
        session_id=0,
        scen_key=scenario,
        read_only=True,
    )
    derived_ht = derive_npc_hobbies_and_topics(
        ent,
        scenario=scenario,
        anomalous_tag=anomalous_tag,
    )

    # Social stances
    raw_likes = (
        ent.get("liked_stances")
        or ent.get("behavioral_likes")
        or ent.get("likes")
        or basic.get("likes")
        or ()
    )
    raw_dislikes = (
        ent.get("disliked_stances")
        or ent.get("behavioral_dislikes")
        or ent.get("dislikes")
        or basic.get("dislikes")
        or ()
    )
    liked_stances = _extract_stance_ids(raw_likes, SOCIAL_STANCES_LIKES)
    disliked_stances = _extract_stance_ids(raw_dislikes, SOCIAL_STANCES_DISLIKES)

    # Intimate axes, comfort stage, contrast archetype & provocative voice (Spec §8.3)
    openness_raw = app.get("erotic_openness") or app.get("openness") or ent.get("erotic_openness") or ent.get("openness")
    demeanor_raw = (
        app.get("intimate_demeanor")
        or app.get("demeanor")
        or ent.get("intimate_demeanor")
        or ent.get("demeanor")
    )
    dynamic_raw = (
        app.get("intimate_dynamic")
        or app.get("dynamic")
        or ent.get("intimate_dynamic")
        or ent.get("dynamic")
    )
    openness_tier = normalize_openness_tier(openness_raw, default="moderate")
    demeanor_id = normalize_demeanor_id(demeanor_raw, default="") if demeanor_raw else ""
    dynamic_id = normalize_dynamic_id(dynamic_raw, default="") if dynamic_raw else ""

    raw_events = ent.get("gameplay_intimate_events")
    if isinstance(raw_events, Sequence) and not isinstance(raw_events, (str, bytes)):
        shared_intimate_count = len(raw_events)
    else:
        shared_intimate_count = max(0, _safe_int(ent.get("shared_intimate_count"), 0))

    comfort_init = compute_with_you_comfort(
        openness_tier,
        relationship_score=score,
        relationship_track=track,
        shared_intimate_count=shared_intimate_count,
        is_hostile=is_hostile,
    )
    contrast_info = resolve_openness_contrast(
        openness_tier,
        demeanor_id,
        dynamic_id,
        intercourse_experience=str(app.get("intercourse_experience") or ent.get("intercourse_experience") or ""),
        shared_intimate_count=shared_intimate_count,
        comfort_stage=str(comfort_init.get("stage") or "guarded"),
        started_virgin=app.get("started_virgin") if isinstance(app.get("started_virgin"), bool) else None,
    )
    comfort_stage = str(comfort_init.get("stage") or "guarded")
    contrast_archetype = str(contrast_info.get("archetype") or "")

    raw_prov_set = {
        tag for tag in (openness_tier, demeanor_id, dynamic_id) if tag in _PROVOCATIVE_TAG_ORDER
    }
    if not eff_allows_flirt:
        provocative_tags: tuple[str, ...] = ()
        provocative_voice_level = 0
    elif not eff_is_nsfw:
        provocative_tags = ("candid",) if "candid" in raw_prov_set else ()
        provocative_voice_level = 0
    else:
        provocative_tags = tuple(tag for tag in _PROVOCATIVE_TAG_ORDER if tag in raw_prov_set)
        if not provocative_tags:
            provocative_voice_level = 0
        elif "shameless" in raw_prov_set or len(provocative_tags) >= 2:
            provocative_voice_level = 3
        elif "bold" in raw_prov_set or "provocateur" in raw_prov_set:
            provocative_voice_level = 2
        else:
            provocative_voice_level = 1

    return NpcSocialProfile(
        npc_name=npc_name,
        max_social_energy=max_social_energy,
        dm_drain_mult=dm_drain_mult,
        category_dc_mods=category_dc_mods,
        category_drain_mults=category_drain_mults,
        category_aff_mults=category_aff_mults,
        traits=canon_traits,
        hobbies=tuple(derived_ht.get("hobbies") or ()),
        liked_topics=tuple(derived_ht.get("liked_topics") or ()),
        disliked_topics=tuple(derived_ht.get("disliked_topics") or ()),
        liked_stances=liked_stances,
        disliked_stances=disliked_stances,
        liked_season=str(derived_ht.get("liked_season") or ""),
        disliked_season=str(derived_ht.get("disliked_season") or ""),
        liked_weather=str(derived_ht.get("liked_weather") or ""),
        disliked_weather=str(derived_ht.get("disliked_weather") or ""),
        liked_seasons=tuple(derived_ht.get("liked_seasons") or ()),
        disliked_seasons=tuple(derived_ht.get("disliked_seasons") or ()),
        liked_weathers=tuple(derived_ht.get("liked_weathers") or ()),
        disliked_weathers=tuple(derived_ht.get("disliked_weathers") or ()),
        favorite_festival=str(derived_ht.get("favorite_festival") or ""),
        favorite_festival_title=str(derived_ht.get("favorite_festival_title") or ""),
        anomalous_tag=anomalous_tag,
        openness_tier=openness_tier,
        demeanor_id=demeanor_id,
        dynamic_id=dynamic_id,
        comfort_stage=comfort_stage,
        contrast_archetype=contrast_archetype,
        provocative_tags=provocative_tags,
        provocative_voice_level=provocative_voice_level,
        discovered_facts=_normalize_discoveries(discoveries),
        has_public_thrill=_detect_public_thrill(app),
        faction_tags=_extract_faction_tags(ent, basic),
        outfit_energy_delta=outfit_energy_delta,
        outfit_vibe_delta=outfit_vibe_delta,
        status_vibe_delta=status_vibe_delta,
    )


def resolve_effective_dialogue_privacy(
    location_str: str = "",
    node_id: str = "",
    session_id: int = 0,
    *,
    bystander_count: int = 0,
) -> str:
    """Resolve 3-tier venue privacy degraded one step when non-partner bystanders are present."""
    from mechanics.characters.physical_state.venues_barriers import classify_venue_privacy_tier

    base_tier = str(classify_venue_privacy_tier(location_str, node_id, session_id) or "public").strip().lower()
    if base_tier not in _PRIVACY_TIERS:
        base_tier = "public"
    if _safe_int(bystander_count, 0) > 0:
        if base_tier == "private":
            return "discreet"
        if base_tier == "discreet":
            return "public"
    return base_tier


def evaluate_dialogue_privacy_modifiers(
    category: str,
    effective_privacy: str,
    profile: NpcSocialProfile,
) -> dict[str, Any]:
    """Evaluate exact Spec §8.1 DC, drain, vibe, drive heat, and harsh rebuke modifiers."""
    cat = canonicalize_social_category(category)
    priv = str(effective_privacy or "public").strip().lower()
    if priv not in _PRIVACY_TIERS:
        priv = "public"

    dc_mod = 0
    drain_mult = 1.0
    vibe_delta = 0
    drive_heat_bonus = 0
    harsh_rebuke = False

    trait_set = set(profile.traits)
    openness = str(profile.openness_tier or "moderate").strip().lower()
    demeanor = str(profile.demeanor_id or "").strip().lower()
    dynamic = str(profile.dynamic_id or "").strip().lower()
    comfort = str(profile.comfort_stage or "guarded").strip().lower()
    has_thrill = bool(profile.has_public_thrill)
    has_pub_embarrassment = "public_embarrassment" in set(profile.disliked_stances)

    if priv == "public":
        if cat == "deep":
            if (trait_set & {"guarded", "anxious"}) or has_pub_embarrassment:
                dc_mod = 1
                drain_mult = 1.15
        elif cat == "flirty":
            if openness == "prude" or demeanor == "bashful":
                dc_mod = 1
        elif cat == "lewd":
            if openness == "prude":
                dc_mod = 5
                drain_mult = 2.0
                vibe_delta = -5
                harsh_rebuke = True
            elif openness == "moderate":
                dc_mod = 3
                drain_mult = 1.6
            elif openness == "bold":
                dc_mod = 1
                drain_mult = 1.15
            elif openness == "shameless":
                dc_mod = -1 if has_thrill else 0
                drain_mult = 0.85
    elif priv == "discreet":
        if cat == "flirty":
            if openness in ("moderate", "bold", "shameless"):
                dc_mod = -1
        elif cat == "lewd":
            if openness in ("bold", "shameless") or dynamic == "provocateur" or has_thrill:
                dc_mod = -1
                drain_mult = 0.80
                drive_heat_bonus = 5
            elif openness == "prude":
                if comfort != "trusting_private":
                    dc_mod = 2
                    drain_mult = 1.35
    elif priv == "private":
        if cat in ("deep", "flirty"):
            dc_mod = -1
            drain_mult = 0.85
        elif cat == "lewd":
            if openness == "prude":
                if comfort == "trusting_private":
                    dc_mod = 0
                elif comfort == "warming_up":
                    dc_mod = 1
                else:
                    dc_mod = 3
            elif openness == "moderate":
                dc_mod = -1
            elif openness in ("bold", "shameless"):
                dc_mod = -2
                drain_mult = 0.70

    vibe_delta += _safe_int(getattr(profile, "outfit_vibe_delta", 0), 0)

    return {
        "dc_mod": dc_mod,
        "drain_mult": drain_mult,
        "vibe_delta": vibe_delta,
        "drive_heat_bonus": drive_heat_bonus,
        "harsh_rebuke": harsh_rebuke,
    }


_HOBBY_RESONANCE_ALIASES: dict[str, tuple[str, ...]] = {
    "sports": ("sports", "athletics_sparring", "sports_training"),
    "music": ("music", "music_performance", "art_music"),
    "art": ("art", "sketching_art", "art_music"),
    "photography": ("photography", "sketching_art", "stargazing_outdoors", "street_exploration", "art_music"),
}


def _collect_hobby_resonance_tokens(
    player_char: Mapping[str, Any],
    equipped_items: Sequence[Mapping[str, Any]] | None,
) -> set[str]:
    from mechanics.items.envelope import extract_item_envelope

    if equipped_items is not None:
        pool: Sequence[Any] = equipped_items
    else:
        raw_eq = (
            player_char.get("equipped_items")
            or player_char.get("equipment")
            or player_char.get("inventory")
            or ()
        )
        if isinstance(raw_eq, Mapping):
            pool = list(raw_eq.values())
        elif isinstance(raw_eq, Sequence) and not isinstance(raw_eq, (str, bytes)):
            pool = raw_eq
        else:
            pool = ()

    tokens: set[str] = set()
    for item in pool:
        if not isinstance(item, Mapping):
            continue
        if ("equipped" in item or "is_equipped" in item) and not (item.get("equipped") or item.get("is_equipped")):
            continue
        meta = item.get("metadata")
        if not isinstance(meta, Mapping) or not meta:
            meta = extract_item_envelope(item, merge_effect_and_metadata=True) if item.get("effect") else item
        raw_tags = (meta.get("utility_tags") if isinstance(meta, Mapping) else None) or item.get("utility_tags") or ()
        if isinstance(raw_tags, str):
            tag_iter: Sequence[Any] = [raw_tags]
        elif isinstance(raw_tags, Iterable) and not isinstance(raw_tags, (bytes, Mapping)):
            tag_iter = list(raw_tags)
        else:
            tag_iter = ()
        for tag in tag_iter:
            t_low = str(tag or "").strip().lower()
            if t_low.startswith("hobby_resonance:"):
                hid = t_low.split(":", 1)[1].strip()
                if hid:
                    tokens.add(hid)
                    tokens.update(_HOBBY_RESONANCE_ALIASES.get(hid, ()))
    return tokens


def evaluate_player_common_ground(
    player_char: Mapping[str, Any] | None,
    profile: NpcSocialProfile,
    *,
    topic_id: str = "",
    hobby_id: str = "",
    equipped_items: Sequence[Mapping[str, Any]] | None = None,
) -> bool:
    """Return True if player shares a mapped SPECIAL stat >= 7, faction/club, or equipped hobby_resonance with the NPC."""
    if not isinstance(player_char, Mapping):
        return False

    player_basic = _parse_json_mapping(player_char.get("basic_info"))
    player_factions = set(_extract_faction_tags(player_char, player_basic))
    if player_factions and profile.faction_tags and (player_factions & set(profile.faction_tags)):
        return True

    from mechanics.characters.traits import (
        CORE_TOPIC_CATALOG,
        GENRE_SUPERNATURAL_TOPICS,
        HOBBY_CATALOG,
        resolve_topic_id,
    )

    resonance_tokens = _collect_hobby_resonance_tokens(player_char, equipped_items)
    if resonance_tokens:
        for t_tok in list(resonance_tokens):
            h_entry = HOBBY_CATALOG.get(t_tok)
            if h_entry and h_entry.get("related_topic"):
                resonance_tokens.add(str(h_entry["related_topic"]).strip().lower())
        h_low = str(hobby_id or "").strip().lower()
        t_raw_low = str(topic_id or "").strip().lower()
        t_canon_low = str(resolve_topic_id(topic_id) or "").strip().lower() if topic_id else ""
        if h_low and h_low in resonance_tokens:
            return True
        if t_canon_low and t_canon_low in resonance_tokens:
            return True
        if t_raw_low and t_raw_low in resonance_tokens:
            return True
        if (not h_low and (not t_raw_low or t_raw_low.endswith(":custom_chat"))):
            npc_interests = {str(x).strip().lower() for x in (*profile.hobbies, *profile.liked_topics) if x}
            if resonance_tokens & npc_interests:
                return True

    mapped_stats: set[str] = set()
    if hobby_id:
        h_spec = HOBBY_CATALOG.get(str(hobby_id).strip().lower())
        if h_spec:
            mapped_stats.update(str(s).upper() for s in (h_spec.get("common_ground_stats") or ()))
    if topic_id:
        t_canon = resolve_topic_id(topic_id)
        t_spec = CORE_TOPIC_CATALOG.get(t_canon) or GENRE_SUPERNATURAL_TOPICS.get(t_canon)
        if t_spec:
            mapped_stats.update(str(s).upper() for s in (t_spec.get("common_ground_stats") or ()))

    for stat_key in mapped_stats:
        if _extract_player_stat(player_char, stat_key) >= 7:
            return True
    return False


def classify_custom_social_action(
    text: str,
    *,
    is_nsfw: bool = False,
    allows_flirt: bool = True,
    npc_profile: NpcSocialProfile | None = None,
    scenario: str = "fantasy",
) -> dict[str, Any]:
    """Classify freeform custom dialogue text with word-boundary parity against preset choices.

    When `allows_flirt=False`, `"lewd"` and `"flirty"` are never emitted.
    Note: `is_classified_anomaly_leak` is informational metadata only and must never incur a
    Veil-breach penalty on civilian casual banter (Spec §1.3 / §6.4).
    """
    raw = str(text or "").strip()
    eff_nsfw = bool(is_nsfw)
    eff_allows_flirt = bool(allows_flirt)
    if not raw:
        return {
            "social_category": "friendly",
            "matched_topics": [],
            "matched_hobbies": [],
            "matched_stances_like": [],
            "matched_stances_dislike": [],
            "is_weather_commiseration": False,
            "is_classified_anomaly_leak": False,
            "is_hostile_or_pushy": False,
        }

    from game_engine.text.matching import matches_keyword_boundary
    from mechanics.characters.rosters.anomalous_npc_tags import TAG_CIVILIAN
    from mechanics.characters.traits import (
        SOCIAL_STANCES_DISLIKES,
        SOCIAL_STANCES_LIKES,
        match_hobbies_and_topics_in_text,
        resolve_hobby_genre_family,
    )

    ht_hits = match_hobbies_and_topics_in_text(raw, scenario=scenario)
    matched_topics = list(ht_hits.get("topics") or [])
    matched_hobbies = list(ht_hits.get("hobbies") or [])

    matched_stances_like = [
        sid
        for sid, spec in SOCIAL_STANCES_LIKES.items()
        if matches_keyword_boundary(raw, spec.get("triggers") or (), allow_negated=False)
    ]
    matched_stances_dislike = [
        sid
        for sid, spec in SOCIAL_STANCES_DISLIKES.items()
        if matches_keyword_boundary(raw, spec.get("triggers") or (), allow_negated=False)
    ]

    is_weather = matches_keyword_boundary(raw, _WEATHER_COMMISERATION_KEYWORDS, allow_negated=True)
    is_hostile_or_pushy = matches_keyword_boundary(raw, _HOSTILE_PUSHY_KEYWORDS, allow_negated=False)
    is_classified_leak = bool(
        "anomalies_occult" in matched_topics
        and npc_profile is not None
        and npc_profile.anomalous_tag == TAG_CIVILIAN
        and resolve_hobby_genre_family(scenario) == "anomalous"
    )

    has_exit = matches_keyword_boundary(raw, _EXIT_KEYWORDS, allow_negated=False)
    has_utility = matches_keyword_boundary(raw, _UTILITY_KEYWORDS, allow_negated=False)
    has_quest = matches_keyword_boundary(raw, _QUEST_KEYWORDS, allow_negated=False)
    has_lewd = matches_keyword_boundary(raw, _LEWD_EXPLICIT_KEYWORDS, allow_negated=False)
    has_flirty = matches_keyword_boundary(raw, _FLIRTY_KEYWORDS, allow_negated=False)
    has_bold = matches_keyword_boundary(raw, _BOLD_KEYWORDS, allow_negated=False)
    has_funny = matches_keyword_boundary(raw, _FUNNY_KEYWORDS, allow_negated=False)
    has_deep = matches_keyword_boundary(raw, _DEEP_KEYWORDS, allow_negated=False)

    if has_exit:
        social_category = "exit"
    elif has_utility:
        social_category = "utility"
    elif has_quest:
        social_category = "quest"
    elif has_lewd:
        if eff_allows_flirt and eff_nsfw:
            social_category = "lewd"
        elif is_hostile_or_pushy or has_bold or not eff_allows_flirt:
            social_category = "bold"
        else:
            social_category = "flirty"
    elif has_flirty:
        if eff_allows_flirt:
            social_category = "flirty"
        elif is_hostile_or_pushy or has_bold:
            social_category = "bold"
        elif has_funny:
            social_category = "funny"
        elif has_deep:
            social_category = "deep"
        else:
            social_category = "friendly"
    elif is_hostile_or_pushy or has_bold:
        social_category = "bold"
    elif has_funny:
        social_category = "funny"
    elif has_deep:
        social_category = "deep"
    else:
        social_category = "friendly"

    return {
        "social_category": social_category,
        "matched_topics": matched_topics,
        "matched_hobbies": matched_hobbies,
        "matched_stances_like": matched_stances_like,
        "matched_stances_dislike": matched_stances_dislike,
        "is_weather_commiseration": is_weather,
        "is_classified_anomaly_leak": is_classified_leak,
        "is_hostile_or_pushy": is_hostile_or_pushy,
    }


def compute_vibe_leverage_shift(
    profile: Any,
    *,
    consumable_dc_mod: int = 0,
) -> int:
    """Convert outfit and status `vibe_bonus` into a negative-is-better DC leverage shift without double-counting."""
    if profile is None:
        return 0
    total_vibe = _safe_int(getattr(profile, "outfit_vibe_delta", 0), 0)
    stat_vibe = _safe_int(getattr(profile, "status_vibe_delta", 0), 0)
    pure_outfit_vibe = max(-2, min(2, total_vibe - stat_vibe))
    cons_mod = _safe_int(consumable_dc_mod, 0)
    extra_status_vibe = 0
    if stat_vibe > 0:
        already_counted = max(0, -cons_mod)
        extra_status_vibe = max(0, stat_vibe - already_counted)
    elif stat_vibe < 0:
        already_counted = max(0, cons_mod)
        extra_status_vibe = min(0, stat_vibe + already_counted)
    return max(-4, min(4, -pure_outfit_vibe - extra_status_vibe))


def resolve_npc_intrinsic_profile_safe(
    npc_or_contact: Mapping[str, Any] | str | None,
    *,
    session: Mapping[str, Any] | None = None,
    scenario: str = "",
    world_seed: int | None = None,
) -> dict[str, Any]:
    """Pure Layer-2 resolver for an NPC's intrinsic level/stats profile from dict, contact row, or name."""
    from mechanics.attributes import (
        BASE_STAT_VALUE,
        CORE_ATTRIBUTES,
        MAX_STAT_VALUE,
        STAT_COLUMN_MAP,
        generate_npc_intrinsic_profile,
    )
    import mechanics.characters.rosters.roster_tags as _rt

    def _is_valid_prof(cand: Any) -> bool:
        return (
            isinstance(cand, Mapping)
            and isinstance(cand.get("stats"), Mapping)
            and bool(cand.get("intrinsic_level"))
        )

    eff_scen = str(
        scenario
        or (session.get("scenario") if isinstance(session, Mapping) else "")
        or "fantasy"
    ).strip() or "fantasy"
    eff_seed = _safe_int(
        world_seed
        if world_seed is not None
        else (session.get("world_seed") if isinstance(session, Mapping) else 0),
        0,
    )

    if isinstance(npc_or_contact, Mapping):
        rec = dict(npc_or_contact)
        binfo = _parse_json_mapping(
            rec.get("basic_info") if rec.get("basic_info") is not None else rec.get("basic_info_json")
        )
        for cand in (binfo.get("intrinsic_profile"), rec.get("intrinsic_profile")):
            if _is_valid_prof(cand):
                out_prof = dict(cand)
                out_prof["stats"] = dict(cand["stats"])
                if isinstance(cand.get("cover_stats"), Mapping):
                    out_prof["cover_stats"] = dict(cand["cover_stats"])
                return out_prof

        raw_stats = rec.get("stats")
        raw_lvl = rec.get("intrinsic_level") or rec.get("level")
        if isinstance(raw_stats, Mapping) and raw_lvl is not None:
            norm_stats: dict[str, int] = {}
            found_any = False
            for st in CORE_ATTRIBUTES:
                col = STAT_COLUMN_MAP.get(st, st.lower())
                val = None
                for k in (st, st.lower(), col):
                    if raw_stats.get(k) is not None:
                        val = raw_stats.get(k)
                        found_any = True
                        break
                norm_stats[st] = max(BASE_STAT_VALUE, min(MAX_STAT_VALUE, _safe_int(val, BASE_STAT_VALUE)))
            if found_any:
                lvl_int = max(1, _safe_int(raw_lvl, 1))
                ranked = sorted(CORE_ATTRIBUTES, key=lambda s: (-norm_stats[s], CORE_ATTRIBUTES.index(s)))
                return {
                    "version": 1,
                    "intrinsic_level": lvl_int,
                    "stats": norm_stats,
                    "role_tier": str(rec.get("role_tier") or "civilian"),
                    "is_prodigy": bool(rec.get("is_prodigy")),
                    "stature_band": str(rec.get("stature_band") or ""),
                    "top_two_stats": ranked[:2],
                    "hidden_level_masked": bool(rec.get("hidden_level_masked")),
                    "cover_level": lvl_int,
                    "cover_stature_band": str(rec.get("cover_stature_band") or rec.get("stature_band") or ""),
                    "cover_stats": dict(norm_stats),
                }

        nm = str(rec.get("name") or rec.get("npc_name") or binfo.get("name") or "").strip()
        nid = str(rec.get("npc_id") or nm or "npc").strip().lower().replace(" ", "_")
        role = str(
            rec.get("role")
            or rec.get("occupation")
            or binfo.get("role")
            or binfo.get("occupation")
            or ""
        ).strip()
        grade = str(rec.get("grade") or binfo.get("grade") or "").strip()
        faction_rank = _safe_int(rec.get("faction_rank") or binfo.get("faction_rank"), 0)
        agent_tier = _safe_int(rec.get("agent_tier") or binfo.get("agent_tier"), 0)
        eff_race = str(rec.get("race") or binfo.get("race") or "human").strip() or "human"
        srt = str(rec.get("social_role_type") or binfo.get("social_role_type") or "").strip()
        is_fam = bool(rec.get("is_adult_family") or binfo.get("is_adult_family"))
        age_group = _rt.normalize_age_group(rec.get("age_group") or binfo.get("age_group")) or _rt.derive_age_group(
            grade=grade,
            role=role,
            social_role_type=srt,
            scen_key=eff_scen,
            is_family=is_fam,
            agent_tier=agent_tier,
        )
        tag_low = str(rec.get("anomalous_npc_tag") or binfo.get("anomalous_npc_tag") or "").strip().lower()
        is_sa = bool(
            agent_tier > 0
            or rec.get("is_special_agent")
            or binfo.get("is_special_agent")
            or tag_low == "special_agent"
        )
        is_anom_ent = bool(
            rec.get("is_anomalous_entity")
            or binfo.get("is_anomalous_entity")
            or tag_low == "anomaly_entity"
        )
        is_folk_loc = bool(
            rec.get("is_folklore_local")
            or binfo.get("is_folklore_local")
            or tag_low == "folklore_local"
        )
        entity_type = str(
            rec.get("entity_type")
            or binfo.get("entity_type")
            or ("special_agent" if is_sa else "civilian")
        ).strip().lower()
        if entity_type not in ("civilian", "special_agent", "minion", "standard", "elite", "miniboss", "boss"):
            entity_type = "special_agent" if is_sa else "civilian"
        raw_override = rec.get("override_level") or binfo.get("override_level")
        override_level = _safe_int(raw_override, 1) if raw_override is not None else None
        raw_traits = rec.get("traits") or rec.get("unlocked_traits") or binfo.get("traits") or ()
        if isinstance(raw_traits, str):
            try:
                parsed_t = json.loads(raw_traits) if raw_traits.strip().startswith("[") else [raw_traits]
                traits_tuple = tuple(str(t).strip() for t in parsed_t if str(t or "").strip())
            except (TypeError, ValueError):
                traits_tuple = ()
        elif isinstance(raw_traits, Sequence) and not isinstance(raw_traits, (str, bytes)):
            traits_tuple = tuple(str(t).strip() for t in raw_traits if str(t or "").strip())
        else:
            traits_tuple = ()
        return generate_npc_intrinsic_profile(
            nid,
            world_seed=eff_seed,
            role=role,
            grade=grade,
            faction_rank=faction_rank,
            agent_tier=agent_tier,
            age_group=age_group,
            race=eff_race,
            traits=traits_tuple,
            is_unique_proprietor=bool(rec.get("is_unique_proprietor") or binfo.get("is_unique_proprietor")),
            has_hidden_secret=bool(rec.get("has_hidden_secret") or binfo.get("hidden_secret") or binfo.get("has_hidden_secret")),
            is_hidden_awakened=bool(rec.get("is_hidden_awakened") or binfo.get("hidden_awakened") or binfo.get("is_hidden_awakened")),
            is_anomalous_entity=is_anom_ent,
            is_folklore_local=is_folk_loc,
            entity_type=entity_type,
            scenario=eff_scen,
            override_level=override_level,
            long_lived_race_tokens=_rt.LONG_LIVED_RACE_TOKENS,
        )

    needle = str(npc_or_contact or "npc").strip()
    nid_str = needle.lower().replace(" ", "_") or "npc"
    return generate_npc_intrinsic_profile(
        nid_str,
        world_seed=eff_seed,
        scenario=eff_scen,
        long_lived_race_tokens=_rt.LONG_LIVED_RACE_TOKENS,
    )


def is_scenario_nsfw_safe(scenario_or_key: dict[str, Any] | str | None) -> bool:
    """Thin Layer-1 wrapper delegating strictly to `content.scenario_data.is_nsfw_scenario`."""
    return is_nsfw_scenario(scenario_or_key)


__all__ = [
    "LEGACY_TO_SOCIAL_CATEGORY",
    "LEWD_EXPLICIT_KEYWORDS",
    "NpcSocialProfile",
    "SOCIAL_CATEGORIES",
    "canonicalize_social_category",
    "classify_custom_social_action",
    "compute_vibe_leverage_shift",
    "evaluate_dialogue_privacy_modifiers",
    "evaluate_player_common_ground",
    "is_scenario_nsfw_safe",
    "resolve_effective_dialogue_privacy",
    "resolve_npc_intrinsic_profile_safe",
    "resolve_npc_social_profile",
]
