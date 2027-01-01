from __future__ import annotations

"""Dynamic Social Seed Dealer for Hikayat.

Deals server-authoritative topic seeds (`topic_id`, `category`, `stat`, `dc`, `target_npc`, `is_direct_reply`, `prompt_cue`)
across 6 core social categories + ambient world-event gossip, enforcing:
- Fixed World/NPC-driven DCs (DC 3-12; zero player-stat rubber-banding)
- Full 7-stat SPECIAL matrix with >=1 top non-CHA wildcard slot
- Reply-First 2-3 answer split when an NPC ends their turn asking a direct question/challenge
- Turn 1 Clear-the-Air gate after flaked commitments or crit_fail walk-aways
- <=1 optional MP/class ability slot in Fantasy/Anomaly/Sci-Fi
- Merchant/Faculty/Clerk role filtering & full pause during active erotic scenes
- Round-robin target_npc split in 2+ NPC group conversations
"""

import hashlib
import json
import re
from typing import Any, Mapping

import db
from content.scenario_data import is_nsfw_scenario
from mechanics.characters.traits.core import is_gift_item
from mechanics.combat.status_effects import extract_status_effect_modifiers
from mechanics.social.conversation import pacing
from mechanics.characters.physical_state import is_session_in_erotic_dialogue
from mechanics.social.relationships.relationships_engine import is_contact_eligible
from mechanics.world.events.social_hooks import (
    is_npc_aware_of_event,
    is_npc_aware_of_minor_event,
)

SPECIAL_STATS: tuple[str, ...] = ("STR", "PER", "END", "CHA", "INT", "AGI", "LUK")
NON_CHA_STATS: tuple[str, ...] = ("STR", "PER", "END", "INT", "AGI", "LUK")

CONSUMABLE_SOCIAL_DC_MIN = -2
CONSUMABLE_SOCIAL_DC_MAX = 2
CONSUMABLE_INTERROGATION_DC_MIN = -3
CONSUMABLE_CHA_BONUS_CAP = 4

_CONSUMABLE_CHA_STATUS_NAMES: frozenset[str] = frozenset({
    "well-fed", "refreshed", "focused", "tipsy", "drunk",
    "pheromone aura", "relaxed & warm", "aroused", "loosened",
})
_CONSUMABLE_CHA_SLOTS: frozenset[str] = frozenset({
    "meal", "drink", "elixir", "coating", "narrative",
})
_INTERROGATION_TOPIC_TOKENS: tuple[str, ...] = (
    "interrogat", "epistemic", "secret", "truth", "confess", "call_bluff",
)

ROLE_NO_FLIRT_TOKENS: tuple[str, ...] = (
    "parent",
    "mother",
    "father",
    "mom",
    "dad",
    "stepmother",
    "stepfather",
    "guardian",
    "grandmother",
    "grandfather",
    "grandparent",
    "grandma",
    "grandpa",
)

SUPERNATURAL_OR_TECH_SCENARIOS: tuple[str, ...] = (
    "fantasy",
    "anomalous",
    "anomaly",
    "sci_fi",
    "scifi",
    "cyberpunk",
    "dungeon",
    "isekai",
)

WILDCARD_STAT_ANGLES: dict[str, tuple[str, str]] = {
    "STR": ("friendly_situational", "Offer grounded, practical physical help with something right here in the scene (do not invent a walk or destination)"),
    "PER": ("get_to_know", "Notice a subtle detail in their expression, gear, or posture and ask about the story behind it"),
    "END": ("friendly_situational", "Share a grounded, patient perspective on enduring long hours or tough pressure"),
    "INT": ("get_to_know", "Connect an insightful observation about their craft, studies, or local affairs"),
    "AGI": ("humor_banter", "Match their tempo with quick reflexes, light physical timing, or a deft situational gesture"),
    "LUK": ("humor_banter", "Toss out an unexpectedly lucky guess or offbeat icebreaker that catches them off guard"),
}

CATEGORY_TEMPLATES: list[dict[str, Any]] = [
    {
        "category": "get_to_know",
        "subtopics": [
            ("interests", "PER", 4, "Ask about their personal interests, favorite pastimes, or what they genuinely enjoy"),
            ("ambitions", "INT", 6, "Ask about their goals, craft, or what drives them when nobody is watching"),
            ("peeves", "CHA", 5, "Lightly ask what habits or situations get under their skin"),
            ("routine", "END", 4, "Ask how they usually spend their days around here and where they unwind"),
        ],
    },
    {
        "category": "friendly_situational",
        "subtopics": [
            ("room_prop", "PER", 3, "Comment naturally on something immediate in the surroundings or what they are doing right now"),
            ("lend_hand", "STR", 4, "Offer a practical, low-key hand with something right here in front of them (do not assume you are walking somewhere together)"),
            ("unwind", "END", 4, "Share a calm, relatable remark about the pace of the day and taking a breather"),
        ],
    },
    {
        "category": "humor_banter",
        "subtopics": [
            ("witty_remark", "INT", 5, "Make a dry, observational quip about the current situation"),
            ("playful_tease", "CHA", 6, "Offer a light, good-natured tease without crossing into cruelty"),
            ("lucky_riff", "LUK", 5, "Try an off-the-cuff, charmingly improvised joke to spark a laugh"),
            ("deft_bit", "AGI", 5, "Play off the moment with quick timing and nimble banter"),
        ],
    },
    {
        "category": "flirt_chemistry",
        "subtopics": [
            ("subtle_charm", "CHA", 7, "Pay a warm, attentive compliment with unmistakable romantic undertone"),
            ("lingering_gaze", "PER", 8, "Notice something striking about them up close and let the tension linger"),
            ("bold_chemistry", "LUK", 9, "Take a bold, playful romantic gamble to test mutual spark"),
        ],
    },
    {
        "category": "friction_rivalry",
        "subtopics": [
            ("friendly_challenge", "STR", 7, "Issue a direct, spirited challenge that tests their pride or competitive streak"),
            ("sharp_pushback", "END", 8, "Stand your ground and push back firmly on their stance or attitude"),
            ("call_bluff", "PER", 8, "Call out what they are holding back behind their guarded front"),
        ],
    },
    {
        "category": "callbacks_history",
        "subtopics": [
            ("shared_moment", "CHA", 4, "Bring up what you have been through recently or check in on how they are holding up since last time"),
            ("mutual_ties", "INT", 5, "Ask after mutual acquaintances, local ties, or unfinished business between you"),
        ],
    },
]


ROLE_FAMILY_TOKENS: tuple[str, ...] = (
    "parent",
    "mother",
    "father",
    "mom",
    "dad",
    "sister",
    "brother",
    "sibling",
    "guardian",
    "daughter",
    "son",
    "aunt",
    "uncle",
    "grandmother",
    "grandfather",
    "grandma",
    "grandpa",
    "cousin",
    "stepmother",
    "stepfather",
    "stepsister",
    "stepbrother",
)

LEWD_EXPLICIT_TEMPLATE: dict[str, Any] = {
    "category": "lewd_explicit",
    "subtopics": [
        ("risque_tease", "CHA", 8, "Drop a suggestive remark or brazen double entendre to test their reaction"),
        ("intimate_curiosity", "PER", 9, "Candidly ask about their intimate tastes, turn-ons, or private fantasies"),
        ("bold_proposition", "LUK", 10, "Make a direct sensual proposition to slip somewhere more discreet or private"),
    ],
}

def _clamp_dc(val: int, max_dc: int = 14) -> int:
    return max(1, min(int(max_dc), int(val)))


def _extract_player_stat_val(player_char: Mapping[str, Any] | None, stat_key: str, default: int = 1) -> int:
    if not isinstance(player_char, Mapping):
        return int(default)
    st = str(stat_key or "CHA").strip().upper()
    if st == "LUCK":
        st = "LUK"
    col = db.STAT_COLUMN.get(st, st.lower())
    raw_stats = player_char.get("stats")
    if isinstance(raw_stats, Mapping):
        for k in (st, st.lower(), col):
            v = raw_stats.get(k)
            if v is not None:
                try:
                    return int(v)
                except (TypeError, ValueError):
                    pass
    for k in (col, st, st.lower()):
        v = player_char.get(k)
        if v is not None:
            try:
                return int(v)
            except (TypeError, ValueError):
                pass
    return int(default)


def _resolve_deck_npc_intrinsic_profile(
    npc_obj: Mapping[str, Any] | None,
    contact_obj: Mapping[str, Any] | None,
    *,
    session_id: int = 0,
    scenario: str = "",
) -> dict[str, Any]:
    from mechanics.social.conversation.social_profile import resolve_npc_intrinsic_profile_safe

    merged: dict[str, Any] = {}
    if isinstance(npc_obj, Mapping):
        merged.update(npc_obj)
    if isinstance(contact_obj, Mapping):
        m_basic = dict(merged.get("basic_info") or {}) if isinstance(merged.get("basic_info"), Mapping) else {}
        if isinstance(contact_obj.get("basic_info"), Mapping):
            m_basic.update(contact_obj["basic_info"])
        merged.update(contact_obj)
        if m_basic:
            merged["basic_info"] = m_basic
    if session_id:
        try:
            prof = db.resolve_npc_intrinsic_profile(int(session_id), merged, scenario=scenario, persist=False)
            if isinstance(prof, Mapping) and isinstance(prof.get("stats"), Mapping):
                return dict(prof)
        except Exception:
            pass
    return resolve_npc_intrinsic_profile_safe(merged, scenario=scenario)


def _resolve_top_non_cha_stat(stats: dict[str, Any]) -> str:
    best_stat = "PER"
    best_val = -999
    for st in NON_CHA_STATS:
        try:
            v = int(stats.get(st, 5))
        except (TypeError, ValueError):
            v = 5
        if v > best_val:
            best_val = v
            best_stat = st
    return best_stat


def _ends_with_npc_question_or_challenge(last_narrative: str) -> bool:
    text = str(last_narrative or "").strip()
    if not text:
        return False
    tail = text[-320:]
    quotes = re.findall(r'["“]([^"”]{4,240})["”]', tail)
    if quotes and "?" in quotes[-1]:
        return True
    last_sent = re.split(r"(?<=[.!?])\s+", tail)[-1].strip()
    return last_sent.endswith("?")


def _parse_drive_state(
    composure_row: dict[str, Any] | None,
    session_id: int = 0,
    partner_name: str = "",
    session: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Extracts partner NPC drive state from in-turn session cache, preloaded composure, or DB."""
    if isinstance(session, dict) and isinstance(session.get("npc_drives"), dict) and partner_name:
        p_low = partner_name.strip().lower()
        for k, v in session["npc_drives"].items():
            if str(k or "").strip().lower() == p_low and isinstance(v, dict):
                return dict(v)
    if isinstance(composure_row, dict):
        raw = composure_row.get("drive_state_json")
        if isinstance(raw, dict):
            return dict(raw)
        if isinstance(raw, str) and raw.strip():
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    return parsed
            except Exception:
                pass
    if session_id > 0 and partner_name:
        try:
            d = db.get_npc_drive_state(int(session_id), partner_name)
            if isinstance(d, dict):
                return d
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            pass
    return {}


def extract_romantic_pacing_context(
    session: dict[str, Any] | None,
    partner_name: str = "",
    *,
    composure_row: dict[str, Any] | None = None,
    contact_obj: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Computes S0-S6 stage, matched active_bid, partner drive state, and romantic engagement."""
    sess = session if isinstance(session, dict) else {}
    phys = sess.get("physical_state")
    if isinstance(phys, str) and phys.strip():
        try:
            phys = json.loads(phys)
        except Exception:
            phys = {}
    if not isinstance(phys, dict):
        phys = {}

    flow = phys.get("intimacy_flow") if isinstance(phys.get("intimacy_flow"), dict) else {}
    flow_stage = str(flow.get("stage") or "S0").strip().upper() or "S0"
    if flow_stage not in ("S0", "S1", "S2", "S3", "S4", "S5", "S6"):
        flow_stage = "S0"
    romantic_heat = int(flow.get("romantic_heat") or 0)

    raw_bid = flow.get("active_bid") if isinstance(flow.get("active_bid"), dict) else None
    matched_bid: dict[str, Any] | None = None
    p_low = str(partner_name or "").strip().lower()
    if raw_bid:
        bid_npc = str(raw_bid.get("npc_name") or "").strip().lower()
        if not p_low or not bid_npc or bid_npc == p_low:
            matched_bid = dict(raw_bid)

    sid = int(sess.get("id") or 0)
    drive_state = _parse_drive_state(composure_row, session_id=sid, partner_name=partner_name, session=sess)
    partner_drive = str(drive_state.get("state") or "neutral").strip().lower()
    s0_drive = str(drive_state.get("s0_drive") or "none").strip().lower()
    drive_heat = int(drive_state.get("heat") or 0)
    track = str((contact_obj or {}).get("track") or "").strip().lower()

    romantic_engaged = bool(
        flow_stage in ("S1", "S2")
        or (
            partner_drive in ("wants_romance", "lustful")
            and (
                romantic_heat > 0
                or matched_bid is not None
                or track == "romantic"
                or s0_drive == "romantic_spark"
                or drive_heat > 0
            )
        )
    )
    return {
        "stage": flow_stage,
        "romantic_heat": romantic_heat,
        "active_bid": matched_bid,
        "drive_state": drive_state,
        "partner_drive": partner_drive,
        "s0_drive": s0_drive,
        "romantic_engaged": romantic_engaged,
    }


def _is_anomaly_entity(
    npc_obj: dict[str, Any] | None,
    contact_obj: dict[str, Any] | None,
) -> bool:
    for cand in (npc_obj, contact_obj):
        if not isinstance(cand, dict):
            continue
        basic = cand.get("basic_info") if isinstance(cand.get("basic_info"), dict) else {}
        for src in (cand, basic):
            if src.get("is_anomalous_entity") or src.get("is_patron_entity") or src.get("is_astral_communion"):
                return True
            if str(src.get("npc_type") or "").strip().lower() == "anomaly":
                return True
            if str(src.get("social_role_type") or "").strip().lower() == "anomaly":
                return True
            if str(src.get("anomalous_npc_tag") or "").strip().lower() == "anomaly_entity":
                return True
    return False


_SIBLING_FAMILY_TOKENS: frozenset[str] = frozenset({
    "sister",
    "brother",
    "sibling",
    "twin",
    "stepsister",
    "stepbrother",
})


def _is_family_entity(
    npc_obj: dict[str, Any] | None,
    contact_obj: dict[str, Any] | None,
    *,
    exclude_siblings: bool = False,
) -> bool:
    # Note: contacts.household_role defaults to 'child' in SQLite schema for every NPC's own
    # family household, so only explicit player-family flags/roles (never bare 'child') match.
    explicit_family_hh_roles = set(ROLE_FAMILY_TOKENS)
    if exclude_siblings:
        explicit_family_hh_roles -= _SIBLING_FAMILY_TOKENS
    for cand in (npc_obj, contact_obj):
        if not isinstance(cand, dict):
            continue
        basic = cand.get("basic_info") if isinstance(cand.get("basic_info"), dict) else {}
        rel = cand.get("relations") if isinstance(cand.get("relations"), dict) else {}
        p_kin = str(rel.get("player_kinship") or rel.get("kinship_to_player") or "").strip().lower()
        for src in (cand, basic):
            if src.get("is_adult_family"):
                return True
            if src.get("is_family"):
                h_check = str(src.get("household_role") or p_kin or "").strip().lower()
                if exclude_siblings and h_check and any(tok in h_check for tok in _SIBLING_FAMILY_TOKENS):
                    continue
                return True
            h_role = str(src.get("household_role") or "").strip().lower()
            if h_role and h_role in explicit_family_hh_roles:
                return True
            for txt_key in ("role", "occupation", "relationship"):
                raw_val = str(src.get(txt_key) or "").strip().lower()
                if raw_val and any(re.search(rf"\b{re.escape(tok)}\b", raw_val) for tok in explicit_family_hh_roles):
                    return True
    return False


def _npc_allows_flirt(
    npc_name: str,
    npc_obj: dict[str, Any] | None,
    contact_obj: dict[str, Any] | None,
    scenario: str,
    *,
    session: dict[str, Any] | None = None,
    session_id: int = 0,
    player_char: dict[str, Any] | None = None,
) -> bool:
    from mechanics.characters.rosters.origin_mode import is_child_player_profile
    from mechanics.characters.rosters.roster_tags import is_child_record

    scen_key = str((session.get("scenario") if isinstance(session, dict) and session.get("scenario") else None) or scenario or "fantasy")
    if is_child_player_profile(session, player_char):
        return False
    if npc_obj and is_child_record(npc_obj, scen_key=scen_key):
        return False
    if contact_obj and is_child_record(contact_obj, scen_key=scen_key):
        return False
    if _is_anomaly_entity(npc_obj, contact_obj):
        return False
    basic = (contact_obj or {}).get("basic_info") if isinstance((contact_obj or {}).get("basic_info"), dict) else {}
    role_parts = [
        str((npc_obj or {}).get("role") or ""),
        str((npc_obj or {}).get("occupation") or ""),
        str((npc_obj or {}).get("grade") or ""),
        str(basic.get("role") or ""),
        str(basic.get("occupation") or ""),
        str(basic.get("grade") or ""),
    ]
    joined_role = " ".join(p for p in role_parts if p).strip()
    low_role = joined_role.lower()
    if any(tok in low_role for tok in ROLE_NO_FLIRT_TOKENS):
        return False
    eff_sid = int(session_id or (session.get("id") if isinstance(session, dict) else 0) or 0)
    target_ref: str | dict[str, Any] = npc_name
    for cand in (contact_obj, npc_obj):
        if isinstance(cand, dict) and cand.get("name"):
            target_ref = dict(cand)
            break
    return bool(
        is_contact_eligible(
            target_ref,
            role=joined_role,
            scenario=scen_key,
            session_id=eff_sid,
            preloaded_session=session,
            skip_session_lookup=not bool(eff_sid),
        )
    )


def _npc_allows_lewd(
    npc_name: str,
    npc_obj: dict[str, Any] | None,
    contact_obj: dict[str, Any] | None,
    scenario: str,
    *,
    session: dict[str, Any] | None = None,
    session_id: int = 0,
    player_char: dict[str, Any] | None = None,
    composure_row: dict[str, Any] | None = None,
) -> bool:
    """Strict Spec §8.2 visibility gate for `lewd_explicit` / `lewd` dialogue choices."""
    scen_key = str((session.get("scenario") if isinstance(session, dict) and session.get("scenario") else None) or scenario or "")
    if not is_nsfw_scenario(scen_key):
        return False
    if _is_family_entity(npc_obj, contact_obj, exclude_siblings=True):
        return False
    if _is_anomaly_entity(npc_obj, contact_obj):
        return False
    c_basic = (contact_obj or {}).get("basic_info") if isinstance((contact_obj or {}).get("basic_info"), dict) else {}
    n_basic = (npc_obj or {}).get("basic_info") if isinstance((npc_obj or {}).get("basic_info"), dict) else {}
    score = int((contact_obj or {}).get("relationship_score") or 0)
    disp = str(
        (contact_obj or {}).get("disposition")
        or c_basic.get("disposition")
        or (npc_obj or {}).get("disposition")
        or n_basic.get("disposition")
        or ""
    ).strip().lower()
    if score <= -51 or disp == "hostile":
        return False
    if isinstance(composure_row, dict):
        c_state = str(composure_row.get("composure_state") or "").strip().lower()
        if c_state in ("cold_shoulder", "walked_away", "focus_on_road"):
            return False
        if int(composure_row.get("clear_the_air_required") or 0) == 1:
            return False
    return _npc_allows_flirt(
        npc_name,
        npc_obj,
        contact_obj,
        scen_key,
        session=session,
        session_id=session_id,
        player_char=player_char,
    )


def compute_discovered_resonance(
    choice_or_seed: dict[str, Any] | None,
    npc_profile: Any = None,
) -> str | None:
    """Return `'like'`, `'dislike'`, or `None` strictly from `npc_profile.discovered_facts` (zero Fog-of-War leak)."""
    if not isinstance(choice_or_seed, dict) or npc_profile is None:
        return None
    disc = getattr(npc_profile, "discovered_facts", None)
    if not isinstance(disc, dict) or not disc:
        return None

    from mechanics.characters.traits import map_weather_to_group, resolve_topic_id

    raw_tid = str(choice_or_seed.get("social_topic_id") or "").strip().lower()
    if not raw_tid:
        full_tid = str(choice_or_seed.get("topic_id") or "").strip().lower()
        if ":" in full_tid:
            suffix = full_tid.split(":", 1)[1].strip()
            if suffix.startswith("topic_"):
                raw_tid = suffix[6:]
            elif suffix.startswith("hobby_"):
                raw_tid = suffix[6:]
            elif suffix.startswith("calendar_"):
                raw_tid = suffix
            else:
                raw_tid = suffix

    hobby_id = str(choice_or_seed.get("_hobby_id") or choice_or_seed.get("hobby_id") or "").strip().lower()
    if hobby_id:
        disc_hobbies = disc.get("hobby") or set()
        if hobby_id in disc_hobbies and hobby_id in set(getattr(npc_profile, "hobbies", ()) or ()):
            return "like"

    if raw_tid.startswith("calendar_weather_"):
        arch = raw_tid[len("calendar_weather_"):].strip()
        wg = map_weather_to_group(arch)
        if wg:
            _lw_set = set(getattr(npc_profile, "liked_weathers", ()) or ())
            if not _lw_set and getattr(npc_profile, "liked_weather", ""):
                _lw_set.add(getattr(npc_profile, "liked_weather"))
            _dw_set = set(getattr(npc_profile, "disliked_weathers", ()) or ())
            if not _dw_set and getattr(npc_profile, "disliked_weather", ""):
                _dw_set.add(getattr(npc_profile, "disliked_weather"))
            if wg in _lw_set and wg in (disc.get("liked_weather") or set()):
                return "like"
            if wg in _dw_set and wg in (disc.get("disliked_weather") or set()):
                return "dislike"
    elif raw_tid.startswith("calendar_season_"):
        season = raw_tid[len("calendar_season_"):].strip()
        _ls_set = set(getattr(npc_profile, "liked_seasons", ()) or ())
        if not _ls_set and getattr(npc_profile, "liked_season", ""):
            _ls_set.add(getattr(npc_profile, "liked_season"))
        _ds_set = set(getattr(npc_profile, "disliked_seasons", ()) or ())
        if not _ds_set and getattr(npc_profile, "disliked_season", ""):
            _ds_set.add(getattr(npc_profile, "disliked_season"))
        if season in _ls_set and season in (disc.get("liked_season") or set()):
            return "like"
        if season in _ds_set and season in (disc.get("disliked_season") or set()):
            return "dislike"
    elif raw_tid.startswith(("calendar_upcoming_fest_", "calendar_past_fest_", "calendar_fest_")):
        for pref in ("calendar_upcoming_fest_", "calendar_past_fest_", "calendar_fest_"):
            if raw_tid.startswith(pref):
                fid = raw_tid[len(pref):].strip()
                fav_fid = str(getattr(npc_profile, "favorite_festival", "") or "").strip().lower()
                if fav_fid and fid == fav_fid and fav_fid in (disc.get("favorite_festival") or set()):
                    return "like"
                break

    if raw_tid:
        canon_tid = resolve_topic_id(raw_tid)
        if canon_tid in set(getattr(npc_profile, "liked_topics", ()) or ()) and canon_tid in (disc.get("liked_topic") or set()):
            return "like"
        if canon_tid in set(getattr(npc_profile, "disliked_topics", ()) or ()) and canon_tid in (disc.get("disliked_topic") or set()):
            return "dislike"
        if canon_tid in (disc.get("hobby") or set()) and canon_tid in set(getattr(npc_profile, "hobbies", ()) or ()):
            return "like"

    stance_id = str(choice_or_seed.get("_stance_id") or "").strip().lower()
    if stance_id:
        if stance_id in set(getattr(npc_profile, "liked_stances", ()) or ()) and stance_id in ((disc.get("like") or set()) | (disc.get("liked_stance") or set())):
            return "like"
        if stance_id in set(getattr(npc_profile, "disliked_stances", ()) or ()) and stance_id in ((disc.get("dislike") or set()) | (disc.get("disliked_stance") or set())):
            return "dislike"

    turn_on_id = str(choice_or_seed.get("_turn_on_id") or "").strip().lower()
    if turn_on_id:
        if turn_on_id in ((disc.get("turn_on") or set()) | (disc.get("turn_ons") or set())):
            return "like"
        if turn_on_id in ((disc.get("turn_off") or set()) | (disc.get("turn_offs") or set())):
            return "dislike"

    return None


def _coerce_status_effects_list(raw_effects: Any) -> list[Any]:
    if isinstance(raw_effects, (list, tuple, set)):
        return list(raw_effects)
    if isinstance(raw_effects, str):
        stripped = raw_effects.strip()
        if not stripped:
            return []
        if stripped.startswith("["):
            try:
                parsed = json.loads(stripped)
                if isinstance(parsed, list):
                    return parsed
            except (ValueError, TypeError):
                pass
        return [p.strip() for p in stripped.split(",") if p.strip()]
    return []


def _is_consumable_cha_status(eff: Any, clean_name: str) -> bool:
    if isinstance(eff, Mapping):
        meta = eff.get("metadata") if isinstance(eff.get("metadata"), Mapping) else {}
        slot = str(meta.get("consumable_slot") or "").strip().lower()
        src = str(eff.get("source") or "").strip().lower()
        cat = str(eff.get("category") or "").strip().lower()
        if slot in _CONSUMABLE_CHA_SLOTS or src == "consumable" or cat in ("meal", "drink", "intimate"):
            return True
    return clean_name in _CONSUMABLE_CHA_STATUS_NAMES


def compute_consumable_social_modifiers(
    player_status_effects: Any = (),
    target_status_effects: Any = (),
    category: str = "friendly",
    *,
    topic_id: str = "",
    clear_the_air_required: bool = False,
    is_guarded_prude: bool = False,
) -> dict[str, int]:
    """Compute consumable social/flirty/interrogation DC shifts and capped +CHA bonus (Spec §4.4)."""
    from mechanics.social.conversation.social_profile import canonicalize_social_category

    raw_cat_low = str(category or "friendly").strip().lower()
    canon_cat = canonicalize_social_category(raw_cat_low)
    topic_low = str(topic_id or "").strip().lower()
    is_deep_or_interrogation = bool(
        canon_cat == "deep"
        or raw_cat_low in ("deep", "deep_philosophical", "get_to_know", "callbacks_history")
        or any(tok in topic_low for tok in _INTERROGATION_TOPIC_TOKENS)
    )

    player_list = _coerce_status_effects_list(player_status_effects)
    target_list = _coerce_status_effects_list(target_status_effects)

    raw_cha_sum = 0
    social_shift = 0
    flirty_shift = 0
    interrogation_shift = 0

    for eff in player_list:
        mods = extract_status_effect_modifiers(eff)
        clean_nm = str(mods.get("name") or "").strip().lower()
        if _is_consumable_cha_status(eff, clean_nm):
            sp = mods.get("special_deltas") or {}
            raw_cha_sum += int(sp.get("CHA", 0) or 0)

        p_soc = int(mods.get("social_dc_mod", 0) or 0)
        p_flirt = int(mods.get("flirty_dc_mod", 0) or 0)
        social_shift += p_soc
        if canon_cat in ("flirty", "lewd") and not is_guarded_prude:
            flirty_shift += p_flirt
        if canon_cat == "friendly" and bool(mods.get("morale_boost")):
            social_shift -= 1
        if clean_nm == "tipsy" and p_soc == 0 and p_flirt == 0:
            if canon_cat == "friendly":
                social_shift -= 1
            elif canon_cat == "flirty" and not is_guarded_prude:
                flirty_shift -= 1
        if clean_nm == "aroused" and p_flirt == 0 and canon_cat in ("flirty", "lewd") and not is_guarded_prude:
            flirty_shift -= 1

    for eff in target_list:
        mods = extract_status_effect_modifiers(eff)
        clean_nm = str(mods.get("name") or "").strip().lower()
        t_soc = int(mods.get("social_dc_mod", 0) or 0)
        t_flirt = int(mods.get("flirty_dc_mod", 0) or 0)
        social_shift += t_soc
        if canon_cat in ("flirty", "lewd") and not is_guarded_prude:
            flirty_shift += t_flirt
        if clean_nm == "tipsy" and t_soc == 0 and t_flirt == 0:
            if canon_cat == "friendly":
                social_shift -= 1
            elif canon_cat == "flirty" and not is_guarded_prude:
                flirty_shift -= 1
        if clean_nm == "aroused" and t_flirt == 0 and canon_cat in ("flirty", "lewd") and not is_guarded_prude:
            flirty_shift -= 1
        if is_deep_or_interrogation:
            t_interrog = int(mods.get("interrogation_dc_mod", 0) or 0)
            if clean_nm == "loosened" and t_interrog == 0:
                t_interrog = -2
            interrogation_shift += t_interrog

    capped_cha = min(CONSUMABLE_CHA_BONUS_CAP, raw_cha_sum) if raw_cha_sum > 0 else raw_cha_sum
    if clear_the_air_required or raw_cat_low == "clear_the_air":
        return {
            "dc_mod": 0,
            "consumable_cha_bonus": capped_cha,
            "raw_consumable_cha_bonus": raw_cha_sum,
            "interrogation_dc_mod": 0,
        }

    base_shift = max(CONSUMABLE_SOCIAL_DC_MIN, min(CONSUMABLE_SOCIAL_DC_MAX, social_shift + flirty_shift))
    if interrogation_shift < 0:
        dc_mod = max(CONSUMABLE_INTERROGATION_DC_MIN, min(CONSUMABLE_SOCIAL_DC_MAX, base_shift + interrogation_shift))
    else:
        dc_mod = max(CONSUMABLE_SOCIAL_DC_MIN, min(CONSUMABLE_SOCIAL_DC_MAX, base_shift + interrogation_shift))

    return {
        "dc_mod": dc_mod,
        "consumable_cha_bonus": capped_cha,
        "raw_consumable_cha_bonus": raw_cha_sum,
        "interrogation_dc_mod": interrogation_shift,
    }


def _compute_opposed_npc_social_check(
    contact_obj: dict[str, Any] | None,
    composure_row: dict[str, Any] | None,
    category: str,
    *,
    approach_stat: str = "CHA",
    npc_profile: Any = None,
    effective_privacy: str = "public",
    has_civilian_bystanders: bool = False,
    topic_id: str = "",
    vibe_tier: str = "",
    player_char: dict[str, Any] | None = None,
    npc_obj: dict[str, Any] | None = None,
    session_id: int = 0,
    scenario: str = "",
    intrinsic_profile: Mapping[str, Any] | None = None,
    extra_dc_shift: int = 0,
) -> dict[str, Any]:
    from mechanics.attributes import compute_opposed_edge_hint, compute_opposed_social_target
    from mechanics.characters.traits import resolve_topic_id
    from mechanics.social.conversation.social_profile import (
        canonicalize_social_category,
        compute_vibe_leverage_shift,
        evaluate_dialogue_privacy_modifiers,
        resolve_npc_social_profile,
    )

    canon_cat = canonicalize_social_category(category)
    opp_cat = "call_bluff" if ("call_bluff" in str(topic_id or "").lower() or str(category or "").strip().lower() == "call_bluff") else (
        "clear_the_air" if str(category or "").strip().lower() == "clear_the_air" else canon_cat
    )
    prof = npc_profile
    if prof is None:
        prof = resolve_npc_social_profile(contact_obj or npc_obj or {})

    score = int((contact_obj or {}).get("relationship_score") or (npc_obj or {}).get("relationship_score") or 0)
    track = str((contact_obj or {}).get("track") or (npc_obj or {}).get("track") or "").strip().lower()
    comp_state = str((composure_row or {}).get("composure_state") or "composed").strip().lower()
    clear_req = bool(int((composure_row or {}).get("clear_the_air_required") or 0) == 1)
    is_warm_flirt = bool(score >= 50 or track == "romantic")

    # Cold flirt (+2) and deep (+1) offsets live inside OPPOSED_CATEGORY_OFFSETS so they are never double-counted.
    rel_mod = 0
    if category in ("flirt_chemistry", "lewd_explicit") or canon_cat in ("flirty", "lewd"):
        if canon_cat == "flirty":
            if score >= 160:
                rel_mod = -2
            elif score >= 100:
                rel_mod = -1
        op_t_dc = str(getattr(prof, "openness_tier", "moderate") or "moderate").strip().lower()
        comf_stage = str(getattr(prof, "comfort_stage", "guarded") or "guarded").strip().lower()
        if op_t_dc == "shameless":
            rel_mod -= 2
        elif op_t_dc == "bold":
            rel_mod -= 1
        elif op_t_dc == "prude" and canon_cat == "flirty":
            if comf_stage == "guarded":
                rel_mod += 2
            elif comf_stage == "warming_up":
                rel_mod += 1
    elif category in ("get_to_know", "callbacks_history"):
        if score >= 120:
            rel_mod = -1

    trait_mod = int((getattr(prof, "category_dc_mods", None) or {}).get(canon_cat, 0) or 0)

    if clear_req or comp_state in ("cold_shoulder", "walked_away", "focus_on_road"):
        vibe_dc_mod = int((composure_row or {}).get("mood_dc_mod") or 0)
    else:
        eff_vibe = str(vibe_tier or "").strip().lower()
        if not eff_vibe and isinstance(composure_row, dict):
            if composure_row.get("vibe_tier"):
                eff_vibe = str(composure_row.get("vibe_tier") or "").strip().lower()
            elif composure_row.get("vibe_score") is not None:
                eff_vibe = str(
                    pacing.derive_energy_band_and_vibe(
                        int(composure_row.get("current_composure") if composure_row.get("current_composure") is not None else 100),
                        int(composure_row.get("max_composure") or 100),
                        int(composure_row.get("vibe_score") or 0),
                        comp_state,
                        clear_the_air_required=clear_req,
                    )["vibe_tier"]
                )
        if not eff_vibe:
            eff_vibe = "casual"
        if eff_vibe == "warm":
            vibe_dc_mod = -1 if canon_cat in ("deep", "flirty") else 0
        elif eff_vibe == "clicking":
            vibe_dc_mod = -1 if canon_cat in ("friendly", "funny", "deep", "flirty", "lewd") else 0
        elif eff_vibe == "awkward":
            vibe_dc_mod = 1 if canon_cat in ("deep", "flirty", "lewd") else 0
        else:
            vibe_dc_mod = 0

    priv_eval = evaluate_dialogue_privacy_modifiers(canon_cat, effective_privacy, prof)
    priv_dc_mod = int(priv_eval.get("dc_mod") or 0)

    veil_dc_mod = 0
    if topic_id and resolve_topic_id(topic_id) == "anomalies_occult":
        if str(effective_privacy or "public").strip().lower() == "public" and has_civilian_bystanders:
            veil_dc_mod = 2

    is_guarded_prude = bool(
        str(getattr(prof, "openness_tier", "moderate") or "moderate").strip().lower() == "prude"
        and str(getattr(prof, "comfort_stage", "guarded") or "guarded").strip().lower() == "guarded"
    )
    npc_effs = _coerce_status_effects_list((npc_obj or {}).get("status_effects"))
    contact_effs = _coerce_status_effects_list((contact_obj or {}).get("status_effects"))
    target_effs = npc_effs if npc_effs else contact_effs
    if npc_effs and contact_effs and contact_effs is not npc_effs:
        seen_names = {str(extract_status_effect_modifiers(e).get("name") or "") for e in npc_effs}
        for c_eff in contact_effs:
            if str(extract_status_effect_modifiers(c_eff).get("name") or "") not in seen_names:
                target_effs.append(c_eff)

    cons_mods = compute_consumable_social_modifiers(
        (player_char or {}).get("status_effects"),
        target_effs,
        category,
        topic_id=topic_id,
        clear_the_air_required=clear_req,
        is_guarded_prude=is_guarded_prude,
    )
    vibe_lev = 0 if clear_req else compute_vibe_leverage_shift(prof, consumable_dc_mod=int(cons_mods["dc_mod"]))
    bp_social_dc_red = 0
    if isinstance(player_char, Mapping):
        try:
            from mechanics.attributes import evaluate_attribute_passives
            from mechanics.combat.attributes import compute_effective_special_modifiers

            _dk_eq = [
                it for it in (player_char.get("_preloaded_inventory") or player_char.get("equipped_items") or ())
                if isinstance(it, Mapping) and (it.get("equipped") or it.get("is_equipped") or "equipped" not in it)
            ]
            _dk_spec = compute_effective_special_modifiers(player_char, _dk_eq)
            _dk_eff = _dk_spec.get("effective") or {}
            _dk_base = (
                player_char.get("_base_stats")
                if isinstance(player_char.get("_base_stats"), Mapping)
                else (_dk_spec.get("base") or {})
            )
            _dk_nc = evaluate_attribute_passives(_dk_eff, _dk_base, actor_role="player", is_non_combat=True).get("non_combat_mods") or {}
            if clear_req or str(category or "").strip().lower() == "clear_the_air":
                _dk_cha_no_cons = max(
                    1,
                    int(_dk_eff.get("CHA", 1) or 1)
                    - int((_dk_spec.get("status_deltas") or {}).get("CHA", 0) or 0),
                )
                _dk_cta_nc = evaluate_attribute_passives(
                    {**_dk_eff, "CHA": _dk_cha_no_cons},
                    _dk_base,
                    actor_role="player",
                    is_non_combat=True,
                ).get("non_combat_mods") or {}
                bp_social_dc_red += int(_dk_cta_nc.get("clear_the_air_dc_reduction", 0) or 0)
            _dk_lead_blob = f"{category or ''} {topic_id or ''}".lower()
            if any(tok in _dk_lead_blob for tok in ("leader", "club", "council", "command")):
                bp_social_dc_red += int(_dk_nc.get("leadership_dc_reduction", 0) or 0)
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            bp_social_dc_red = 0
    raw_social_mod = (
        rel_mod + trait_mod + vibe_dc_mod + priv_dc_mod + veil_dc_mod + int(cons_mods["dc_mod"]) + vibe_lev + int(extra_dc_shift or 0) - bp_social_dc_red
    )

    if isinstance(intrinsic_profile, Mapping) and isinstance(intrinsic_profile.get("stats"), Mapping):
        npc_stats = dict(intrinsic_profile["stats"])
    else:
        resolved_intr = _resolve_deck_npc_intrinsic_profile(
            npc_obj,
            contact_obj,
            session_id=session_id,
            scenario=scenario,
        )
        npc_stats = dict(resolved_intr.get("stats") or {})

    opp_res = compute_opposed_social_target(
        opp_cat,
        npc_stats,
        approach_stat=approach_stat,
        raw_social_mod=raw_social_mod,
        is_warm_flirt=is_warm_flirt,
    )
    eff_player_stat = _extract_player_stat_val(player_char, approach_stat, default=1)
    if str(approach_stat or "CHA").strip().upper() == "CHA":
        eff_player_stat = max(1, eff_player_stat + int(cons_mods["consumable_cha_bonus"]))
    edge_hint = compute_opposed_edge_hint(eff_player_stat, opp_res["effective_target"])
    return {
        "npc_defending_stat": int(opp_res["npc_defending_stat"]),
        "category_offset": int(opp_res["category_offset"]),
        "leverage_shift": int(opp_res["leverage_shift"]),
        "effective_target": int(opp_res["effective_target"]),
        "raw_social_mod": int(raw_social_mod),
        "consumable_cha_bonus": int(cons_mods["consumable_cha_bonus"]),
        "edge_hint": edge_hint,
    }


def _compute_npc_dc_modifiers(
    contact_obj: dict[str, Any] | None,
    composure_row: dict[str, Any] | None,
    category: str,
    *,
    npc_profile: Any = None,
    effective_privacy: str = "public",
    has_civilian_bystanders: bool = False,
    topic_id: str = "",
    vibe_tier: str = "",
    player_char: dict[str, Any] | None = None,
    npc_obj: dict[str, Any] | None = None,
    session_id: int = 0,
    scenario: str = "",
    intrinsic_profile: Mapping[str, Any] | None = None,
) -> int:
    opp = _compute_opposed_npc_social_check(
        contact_obj,
        composure_row,
        category,
        npc_profile=npc_profile,
        effective_privacy=effective_privacy,
        has_civilian_bystanders=has_civilian_bystanders,
        topic_id=topic_id,
        vibe_tier=vibe_tier,
        player_char=player_char,
        npc_obj=npc_obj,
        session_id=session_id,
        scenario=scenario,
        intrinsic_profile=intrinsic_profile,
    )
    return int(opp["leverage_shift"])


def _build_clear_the_air_seeds(
    npc_name: str,
    reason: str,
    top_non_cha: str,
    has_gift_item: bool,
    desired_count: int,
    protocol: Any = None,
) -> list[dict[str, Any]]:
    reason_raw = str(reason or "prior tension").strip().lower()
    reason_clean = reason_raw.replace("_", " ")
    hon = ""
    if protocol is not None and getattr(protocol, "address_forms", None):
        hon = str(protocol.address_forms[0] or "").strip()

    if reason_raw == "etiquette_breach":
        addr_hint = f" as '{hon}'" if hon else ""
        stances = [
            {
                "topic_id": "clear_the_air:etiquette_formal_apology",
                "category": "clear_the_air",
                "stat": "CHA",
                "dc": 7,
                "target_npc": npc_name,
                "is_direct_reply": True,
                "prompt_cue": f"Address {npc_name}{addr_hint} with a solemn formal apology for your prior breach of protocol",
            },
            {
                "topic_id": "clear_the_air:etiquette_humble_deference",
                "category": "clear_the_air",
                "stat": "END",
                "dc": 7,
                "target_npc": npc_name,
                "is_direct_reply": True,
                "prompt_cue": f"Offer a humble bow or salute to {npc_name}{addr_hint} and accept their reprimand with quiet dignity",
            },
            {
                "topic_id": "clear_the_air:etiquette_diplomatic_amend",
                "category": "clear_the_air",
                "stat": "INT",
                "dc": 8,
                "target_npc": npc_name,
                "is_direct_reply": True,
                "prompt_cue": f"Clarify your intentions respectfully before {npc_name}{addr_hint} and pledge proper decorum going forward",
            },
            {
                "topic_id": "clear_the_air:etiquette_tribute" if has_gift_item else "clear_the_air:etiquette_formal_oath",
                "category": "clear_the_air",
                "stat": "LUK" if has_gift_item else (top_non_cha if top_non_cha not in ("CHA", "END", "INT") else "STR"),
                "dc": 6 if has_gift_item else 8,
                "target_npc": npc_name,
                "is_direct_reply": True,
                "item_offer": bool(has_gift_item),
                "prompt_cue": (
                    f"Present a respectful token of amends to {npc_name}{addr_hint}"
                    if has_gift_item
                    else f"Stand respectfully at attention and pledge earnest restitution to {npc_name}{addr_hint}"
                ),
            },
        ]
    else:
        stances = [
            {
                "topic_id": "clear_the_air:sincere_apology",
                "category": "clear_the_air",
                "stat": "CHA",
                "dc": 7,
                "target_npc": npc_name,
                "is_direct_reply": True,
                "prompt_cue": f"Own up sincerely and apologize to {npc_name} regarding the {reason_clean} without making excuses",
            },
            {
                "topic_id": "clear_the_air:steady_accountability",
                "category": "clear_the_air",
                "stat": "END",
                "dc": 7,
                "target_npc": npc_name,
                "is_direct_reply": True,
                "prompt_cue": f"Take their frustration squarely on the chin and promise {npc_name} concrete follow-through",
            },
            {
                "topic_id": "clear_the_air:plausible_explanation",
                "category": "clear_the_air",
                "stat": "INT",
                "dc": 8,
                "target_npc": npc_name,
                "is_direct_reply": True,
                "prompt_cue": f"Explain the circumstances behind the {reason_clean} calmly so {npc_name} sees the full picture",
            },
            {
                "topic_id": "clear_the_air:peace_offering" if has_gift_item else "clear_the_air:stand_ground",
                "category": "clear_the_air",
                "stat": "LUK" if has_gift_item else (top_non_cha if top_non_cha not in ("CHA", "END", "INT") else "STR"),
                "dc": 6 if has_gift_item else 9,
                "target_npc": npc_name,
                "is_direct_reply": True,
                "item_offer": bool(has_gift_item),
                "prompt_cue": (
                    f"Offer a thoughtful peace offering to {npc_name} to break the ice"
                    if has_gift_item
                    else f"Address the {reason_clean} directly without backing down, challenging {npc_name} to hear you out"
                ),
            },
        ]
    count = max(3, min(len(stances), int(desired_count or 4)))
    out = stances[:count]
    if not any(s["stat"] == top_non_cha for s in out):
        out[-1] = dict(out[-1], stat=top_non_cha)
    return out


def _build_steered_reply_seed(
    partner_name: str,
    drive_state: dict[str, Any],
    *,
    npc_profile: Any,
    allows_flirt: bool,
    allows_lewd: bool,
    contact_obj: dict[str, Any] | None,
    composure_row: dict[str, Any] | None,
    effective_privacy: str,
    has_civilian_bystanders: bool,
    player_char: dict[str, Any] | None = None,
    npc_obj: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Build a `_steered_reply=True` seed from `drive_state_json['active_steered_hook']` (Ruling 6)."""
    hook = drive_state.get("active_steered_hook") if isinstance(drive_state, dict) else None
    if not isinstance(hook, dict):
        return None
    hook_type = str(hook.get("hook_type") or "").strip().lower()
    hook_key = str(hook.get("key") or "").strip().lower()
    hook_label = str(hook.get("label") or hook_key.replace("_", " ") or "").strip()
    if not hook_label:
        return None

    social_topic_id = ""
    hobby_id = ""
    if hook_type == "provocative":
        if allows_lewd:
            legacy_cat = "lewd_explicit"
            stat = "CHA"
            base_dc = 7
        elif allows_flirt:
            legacy_cat = "flirt_chemistry"
            stat = "CHA"
            base_dc = 6
        else:
            legacy_cat = "friction_rivalry"
            stat = "CHA"
            base_dc = 6
        cue = f"Catch {partner_name}'s bold opening and reply directly to '{hook_label}'"
    elif hook_type == "disliked_topic":
        legacy_cat = "get_to_know"
        stat = "INT"
        base_dc = 5
        social_topic_id = hook_key
        cue = f"Follow up on {partner_name} bringing up '{hook_label}' and hear out their perspective"
    elif hook_type == "mutual_tie":
        legacy_cat = "callbacks_history"
        stat = "CHA"
        base_dc = 4
        cue = f"Pick up {partner_name}'s thread about '{hook_label}' and ask how things stand"
    elif hook_type == "hobby":
        legacy_cat = "get_to_know"
        stat = "PER"
        base_dc = 4
        hobby_id = hook_key
        social_topic_id = hook_key
        cue = f"Catch the pass and engage with {partner_name} about '{hook_label}'"
    else:
        legacy_cat = "get_to_know"
        stat = "CHA"
        base_dc = 4
        social_topic_id = hook_key
        cue = f"Catch the pass and keep talking with {partner_name} about '{hook_label}'"

    dc_mod = _compute_npc_dc_modifiers(
        contact_obj,
        composure_row,
        legacy_cat,
        npc_profile=npc_profile,
        effective_privacy=effective_privacy,
        has_civilian_bystanders=has_civilian_bystanders,
        topic_id=social_topic_id,
        player_char=player_char,
        npc_obj=npc_obj,
    )
    max_dc = 14 if legacy_cat == "lewd_explicit" else 12
    seed: dict[str, Any] = {
        "topic_id": f"steered_reply:{hook_type}_{hook_key or 'pass'}",
        "category": legacy_cat,
        "stat": stat,
        "dc": _clamp_dc(base_dc + dc_mod, max_dc=max_dc),
        "target_npc": partner_name,
        "is_direct_reply": True,
        "_steered_reply": True,
        "steered_hook_type": hook_type,
        "steered_hook_key": hook_key,
        "social_topic_id": social_topic_id,
        "prompt_cue": cue,
    }
    if hobby_id:
        seed["_hobby_id"] = hobby_id
    return seed


def _stamp_seed_metadata(
    seed: dict[str, Any],
    npc_profile: Any,
    *,
    consumable_cha_bonus: int = 0,
    intrinsic_profile: Mapping[str, Any] | None = None,
    player_char: dict[str, Any] | None = None,
    contact_obj: dict[str, Any] | None = None,
    composure_row: dict[str, Any] | None = None,
    effective_privacy: str = "public",
    has_civilian_bystanders: bool = False,
    npc_obj: dict[str, Any] | None = None,
    session_id: int = 0,
    scenario: str = "",
    apply_opposed: bool = False,
) -> dict[str, Any]:
    """Ensure every seed carries canonical `social_category`, `social_topic_id`, `discovered_resonance`, opposed target fields, `edge_hint`, and `_steered_reply`."""
    from mechanics.attributes import compute_opposed_edge_hint
    from mechanics.social.conversation.social_profile import canonicalize_social_category

    out = dict(seed)
    raw_cat = str(out.get("social_category") or out.get("category") or "friendly_situational")
    out["social_category"] = canonicalize_social_category(raw_cat)

    s_tid = str(out.get("social_topic_id") or "").strip()
    if not s_tid:
        full_tid = str(out.get("topic_id") or "").strip()
        if ":" in full_tid:
            suffix = full_tid.split(":", 1)[1].strip()
            if suffix.startswith("topic_"):
                s_tid = suffix[6:]
            elif suffix.startswith("hobby_"):
                s_tid = suffix[6:]
            elif suffix.startswith("calendar_"):
                s_tid = suffix
    out["social_topic_id"] = s_tid
    out["discovered_resonance"] = compute_discovered_resonance(out, npc_profile)
    out["_steered_reply"] = bool(out.get("_steered_reply"))
    eff_cha_bonus = int(consumable_cha_bonus or 0)
    if eff_cha_bonus > 0:
        out["consumable_cha_bonus"] = eff_cha_bonus

    seed_stat = str(out.get("stat") or "CHA").strip().upper()
    if apply_opposed and seed_stat not in ("NONE", "FREE", "ITEM"):
        opp_cat = str(out.get("category") or out["social_category"])
        extra_surcharge = max(0, int(out.get("_scandal_dc_surcharge") or 0))
        opp = _compute_opposed_npc_social_check(
            contact_obj,
            composure_row,
            opp_cat,
            approach_stat=seed_stat,
            npc_profile=npc_profile,
            effective_privacy=effective_privacy,
            has_civilian_bystanders=has_civilian_bystanders,
            topic_id=str(out.get("topic_id") or s_tid),
            player_char=player_char,
            npc_obj=npc_obj,
            session_id=session_id,
            scenario=scenario,
            intrinsic_profile=intrinsic_profile,
        )
        max_cap = 18 if (extra_surcharge and out["social_category"] == "lewd") else (16 if extra_surcharge else 14)
        final_dc = _clamp_dc(int(opp["effective_target"]) + extra_surcharge, max_dc=max_cap)
        out["dc"] = final_dc
        out["npc_defending_stat"] = int(opp["npc_defending_stat"])
        out["category_offset"] = int(opp["category_offset"])
        out["leverage_shift"] = int(opp["leverage_shift"])
        if extra_surcharge > 0:
            eff_p_stat = _extract_player_stat_val(player_char, seed_stat, default=1)
            if seed_stat == "CHA":
                eff_p_stat = max(1, eff_p_stat + int(opp["consumable_cha_bonus"]))
            out["edge_hint"] = compute_opposed_edge_hint(eff_p_stat, final_dc)
        else:
            out["edge_hint"] = opp["edge_hint"]
    elif seed_stat not in ("NONE", "FREE", "ITEM") and not out.get("edge_hint"):
        eff_p_stat = _extract_player_stat_val(player_char, seed_stat, default=1)
        if seed_stat == "CHA":
            eff_p_stat = max(1, eff_p_stat + eff_cha_bonus)
        out["edge_hint"] = compute_opposed_edge_hint(eff_p_stat, int(out.get("dc") or 6))
    return out


def deal_social_deck_seeds(
    session: dict[str, Any],
    partners: list[str],
    party: list[tuple[dict[str, Any], list[Any]]] | None = None,
    current_npcs: list[dict[str, Any]] | None = None,
    desired_count: int = 4,
    last_narrative: str = "",
    protocol: Any = None,
) -> list[dict[str, Any]]:
    """Deterministically deals 3-4 varied contextual social topic seeds across 4 context layers."""
    if not isinstance(session, dict) or not partners:
        return []
    if is_session_in_erotic_dialogue(session):
        return []

    clean_partners = [str(p).strip() for p in partners if str(p).strip()]
    if not clean_partners:
        return []

    from mechanics.characters.rosters.anomalous_npc_tags import (
        TAG_CIVILIAN,
        TAG_FOLKLORE_VILLAGER,
        TAG_SPECIAL_AGENT,
        classify_anomalous_npc_tag,
    )
    from mechanics.characters.traits import (
        GENRE_SUPERNATURAL_TOPICS,
        HOBBY_CATALOG,
        get_hobby_display_label,
        get_season_display_label,
        get_topic_display_label,
        resolve_topic_id,
    )
    from mechanics.social.conversation.social_profile import (
        resolve_effective_dialogue_privacy,
        resolve_npc_social_profile,
    )

    sid = int(session.get("id") or 0)
    scen_key = str(session.get("scenario") or "fantasy").strip().lower()
    is_nsfw = bool(is_nsfw_scenario(scen_key))
    cur_day = int(session.get("current_day") or 1)
    cur_min = int(session.get("current_minute") or 480)
    cur_loc = str(session.get("current_location") or "")
    cur_node_id = str(session.get("current_node_id") or "")
    venue_leaf = cur_loc.split("➔")[-1].strip() if cur_loc else ""
    turn_num = len(session.get("history") or [])

    player_char: dict[str, Any] = {}
    inv_items: list[Any] = []
    if party and isinstance(party, list) and len(party) > 0 and isinstance(party[0], (list, tuple)):
        player_char = dict(party[0][0] or {})
        inv_items = list(party[0][1] or []) if len(party[0]) > 1 else []
    elif sid and session.get("character_id"):
        try:
            c_found = db.get_character_by_id(int(session["character_id"]))
            if c_found:
                player_char = dict(c_found)
        except Exception:
            player_char = {}

    char_id = int(player_char.get("id") or session.get("character_id") or 0)
    raw_stats = player_char.get("stats") if isinstance(player_char.get("stats"), dict) else {}
    top_non_cha = _resolve_top_non_cha_stat(raw_stats)
    has_gift = any(
        is_gift_item(str(it.get("item_name") or it.get("name") or "") if isinstance(it, dict) else str(it))
        for it in inv_items
    )

    scene_list = current_npcs if current_npcs is not None else (session.get("current_npcs") or [])
    npc_by_low: dict[str, dict[str, Any]] = {
        str(n.get("name") or "").strip().lower(): n
        for n in scene_list
        if isinstance(n, dict) and str(n.get("name") or "").strip()
    }
    partner_low_set = {p.lower() for p in clean_partners}
    non_partner_npcs = [
        n
        for n in scene_list
        if isinstance(n, dict)
        and str(n.get("name") or "").strip()
        and str(n.get("name") or "").strip().lower() not in partner_low_set
    ]
    bystander_count = len(non_partner_npcs)
    effective_privacy = resolve_effective_dialogue_privacy(
        cur_loc, cur_node_id, sid, bystander_count=bystander_count
    )
    has_civilian_bystanders = any(
        classify_anomalous_npc_tag(n, session_id=0, scen_key=scen_key, read_only=True) == TAG_CIVILIAN
        for n in non_partner_npcs
    )

    contacts_by_canon: dict[str, dict[str, Any]] = {}
    composure_by_canon: dict[str, dict[str, Any]] = {}
    topics_by_canon: dict[str, dict[str, dict[str, Any]]] = {}
    discoveries_by_canon: dict[str, list[dict[str, Any]]] = {}
    active_events: list[dict[str, Any]] = []

    if sid:
        try:
            for c_row in db.get_contacts(sid, character_id=char_id, resolve_relations=False, ensure_scene=False):
                c_key = db.canon_social_npc_id(c_row.get("npc_id") or c_row.get("name") or "")
                if c_key:
                    contacts_by_canon[c_key] = c_row
        except Exception:
            pass
        try:
            for p_name in clean_partners:
                c_sync = pacing.sync_and_get_composure(
                    sid, p_name, current_day=cur_day, current_minute=cur_min, scenario=scen_key, turn_updated=turn_num
                )
                composure_by_canon[db.canon_social_npc_id(p_name)] = c_sync
        except Exception:
            composure_by_canon = db.get_npc_social_composure_batch(sid, clean_partners)
        try:
            topics_by_canon = db.get_social_topic_states_batch(sid, char_id, clean_partners)
        except Exception:
            topics_by_canon = {}
        try:
            discoveries_by_canon = db.get_contact_dossier_discoveries_batch(sid, char_id, clean_partners) or {}
        except Exception:
            discoveries_by_canon = {}
        try:
            active_events = db.get_world_events(sid, include_hidden=True, statuses=("active", "escalating"))
        except Exception:
            active_events = []

    primary_partner = clean_partners[0]
    primary_canon = db.canon_social_npc_id(primary_partner)
    primary_comp = composure_by_canon.get(primary_canon) or {}
    primary_contact = contacts_by_canon.get(primary_canon)
    primary_score = int((primary_contact or {}).get("relationship_score") or 0)

    profiles_by_canon: dict[str, Any] = {}
    intrinsic_by_canon: dict[str, dict[str, Any]] = {}
    allows_flirt_by_canon: dict[str, bool] = {}
    allows_lewd_by_canon: dict[str, bool] = {}
    scandal_by_canon: dict[str, dict[str, Any] | None] = {}
    sc_factions: list[dict[str, Any]] = []
    sc_ties_list: list[dict[str, Any]] = []
    if sid:
        try:
            sc_factions = db.get_factions(sid) or []
        except Exception:
            sc_factions = []
        try:
            sc_ties_list = [dict(r) for r in (db.get_session_active_social_ties(sid) or [])]
        except Exception:
            sc_ties_list = []
    from mechanics.social.relationships import relationship_graph as _rg_deck
    from mechanics.social.relationships.scandal import (
        classify_pair_scandal as _classify_pair_scandal,
        privacy_meets_requirement as _privacy_meets_req,
    )
    for p_name in clean_partners:
        p_canon = db.canon_social_npc_id(p_name)
        p_npc = npc_by_low.get(p_name.lower())
        p_contact = contacts_by_canon.get(p_canon)
        p_comp = composure_by_canon.get(p_canon)
        merged_ent: dict[str, Any] = {}
        if isinstance(p_npc, dict):
            merged_ent.update(p_npc)
        if isinstance(p_contact, dict):
            merged_basic = dict(merged_ent.get("basic_info") or {}) if isinstance(merged_ent.get("basic_info"), dict) else {}
            if isinstance(p_contact.get("basic_info"), dict):
                merged_basic.update(p_contact["basic_info"])
            merged_ent.update(p_contact)
            if merged_basic:
                merged_ent["basic_info"] = merged_basic
        merged_ent.setdefault("name", p_name)
        merged_ent.setdefault("scenario", scen_key)
        p_flirt = _npc_allows_flirt(
            p_name, p_npc, p_contact, scen_key, session=session, session_id=sid, player_char=player_char
        )
        p_lewd = _npc_allows_lewd(
            p_name, p_npc, p_contact, scen_key, session=session, session_id=sid,
            player_char=player_char, composure_row=p_comp,
        )
        p_kin_rel = ""
        if sid:
            try:
                p_kin_rel = _rg_deck.get_kinship_relation(sid, "player", p_canon)
            except Exception:
                p_kin_rel = ""
        p_scandal = _classify_pair_scandal(
            session,
            player_char,
            merged_ent,
            factions=sc_factions,
            social_ties=sc_ties_list,
            kinship_relation=p_kin_rel,
        )
        scandal_by_canon[p_canon] = p_scandal
        if p_scandal is not None:
            p_aff_sc = int((p_contact or {}).get("relationship_score") or merged_ent.get("relationship_score") or 0)
            sc_ok = (
                not bool(p_scandal.get("refusal_floor"))
                and p_aff_sc >= int(p_scandal.get("min_affinity") or 0)
                and _privacy_meets_req(effective_privacy, str(p_scandal.get("min_privacy") or "public"))
            )
            if not sc_ok:
                p_flirt = False
                p_lewd = False
        allows_flirt_by_canon[p_canon] = p_flirt
        allows_lewd_by_canon[p_canon] = p_lewd
        profiles_by_canon[p_canon] = resolve_npc_social_profile(
            merged_ent,
            session=session,
            discoveries=discoveries_by_canon.get(p_canon),
            is_nsfw=is_nsfw,
            allows_flirt=p_flirt,
            current_minute=cur_min,
            player_status_effects=player_char.get("status_effects"),
        )
        intrinsic_by_canon[p_canon] = _resolve_deck_npc_intrinsic_profile(
            p_npc,
            p_contact,
            session_id=sid,
            scenario=scen_key,
        )

    primary_profile = profiles_by_canon[primary_canon]

    if protocol is None:
        from mechanics.social.factions.hierarchy import select_protocol_for_partner
        protocol = select_protocol_for_partner(session.get("_active_dialogue_protocols") or [], primary_partner)

    # 1. Cold Shoulder / Focus on Road / Walked Away composure lockouts yield no casual social deck
    if str(primary_comp.get("composure_state") or "") in ("cold_shoulder", "focus_on_road", "walked_away") and int(primary_comp.get("current_composure") if primary_comp.get("current_composure") is not None else 100) <= 0:
        if pacing.is_composure_locked_out(primary_comp, cur_day, cur_min):
            return []

    # 2. Turn 1 Clear-the-Air Gate
    if int(primary_comp.get("clear_the_air_required") or 0) == 1:
        cta_raw = _build_clear_the_air_seeds(
            npc_name=primary_partner,
            reason=str(primary_comp.get("clear_the_air_reason") or "prior tension"),
            top_non_cha=top_non_cha,
            has_gift_item=has_gift,
            desired_count=desired_count,
            protocol=protocol,
        )
        return [
            _stamp_seed_metadata(
                s,
                primary_profile,
                intrinsic_profile=intrinsic_by_canon.get(primary_canon),
                player_char=player_char,
                contact_obj=primary_contact,
                composure_row=primary_comp,
                effective_privacy=effective_privacy,
                has_civilian_bystanders=has_civilian_bystanders,
                npc_obj=npc_by_low.get(primary_partner.lower()),
                session_id=sid,
                scenario=scen_key,
                apply_opposed=True,
            )
            for s in cta_raw
        ]

    # 2b. Hostile / Nemesis (<= -51): ALWAYS deal repeatable Clear-the-Air + Bold; block casual (Spec §3.6)
    if primary_score <= -51:
        hostile_cta = _build_clear_the_air_seeds(
            npc_name=primary_partner,
            reason=str(primary_comp.get("clear_the_air_reason") or "hostility"),
            top_non_cha=top_non_cha,
            has_gift_item=has_gift,
            desired_count=3,
            protocol=protocol,
        )
        hostile_bold_pool = next((c["subtopics"] for c in CATEGORY_TEMPLATES if c["category"] == "friction_rivalry"), ())
        bold_seeds: list[dict[str, Any]] = []
        for sub_slug, sub_stat, base_dc, cue in hostile_bold_pool[:2]:
            bold_seeds.append({
                "topic_id": f"friction_rivalry:{sub_slug}",
                "category": "friction_rivalry",
                "stat": sub_stat,
                "dc": base_dc,
                "target_npc": primary_partner,
                "is_direct_reply": False,
                "prompt_cue": f"{cue} (speaking with {primary_partner})",
            })
        return [
            _stamp_seed_metadata(
                s,
                primary_profile,
                intrinsic_profile=intrinsic_by_canon.get(primary_canon),
                player_char=player_char,
                contact_obj=primary_contact,
                composure_row=primary_comp,
                effective_privacy=effective_privacy,
                has_civilian_bystanders=has_civilian_bystanders,
                npc_obj=npc_by_low.get(primary_partner.lower()),
                session_id=sid,
                scenario=scen_key,
                apply_opposed=True,
            )
            for s in (hostile_cta + bold_seeds)[:max(3, min(4, int(desired_count or 4)))]
        ]

    target_count = max(3, min(4, int(desired_count or 4)))

    # Deterministic per-turn rotation hash so conversations never deal the exact same subtopics in the same order
    rot_hash = int(
        hashlib.sha256(f"{sid}:{cur_day}:{cur_min}:{turn_num}:{venue_leaf}:{','.join(clean_partners)}".encode("utf-8")).hexdigest()[:8],
        16,
    )

    # 4-Layer Context Feed pools (Spec §6.6: 35% Identity/Tastes, 25% Scene/Weather/Activity, 20% Memory/Graph, 20% World/Festivals)
    layer1_identity: list[dict[str, Any]] = []
    layer2_scene: list[dict[str, Any]] = []
    layer3_memory: list[dict[str, Any]] = []
    layer4_world: list[dict[str, Any]] = []
    reserved_seeds: list[dict[str, Any]] = []

    # 2b. Lone-witness hush choice when speaking with an unhushed witness of a `witnessed` player scandal
    if sc_ties_list:
        import localization as _loc_sc
        _deck_lang = str(session.get("language") or "en").strip().lower().split("-")[0][:2] or "en"
        for p_name in clean_partners:
            p_canon = db.canon_social_npc_id(p_name)
            p_low_key = str(p_name).strip().lower().replace(" ", "_")
            for _st_row in sc_ties_list:
                if str(_st_row.get("visibility") or "").strip().lower() != "witnessed":
                    continue
                _pa = str(_st_row.get("person_a_key") or "").strip().lower()
                _pb = str(_st_row.get("person_b_key") or "").strip().lower()
                if "player" not in (_pa, _pb):
                    continue
                _sc_partner_k = _pb if _pa == "player" else _pa
                _raw_meta = _st_row.get("metadata_json") or {}
                if isinstance(_raw_meta, str):
                    try:
                        import json as _json_sc
                        _sc_meta = _json_sc.loads(_raw_meta) if _raw_meta.strip() else {}
                    except Exception:
                        _sc_meta = {}
                elif isinstance(_raw_meta, dict):
                    _sc_meta = _raw_meta
                else:
                    _sc_meta = {}
                if not str(_sc_meta.get("scandal_type") or "").strip():
                    continue
                _w_set = {str(w).strip().lower() for w in (_sc_meta.get("witnessed_by") or ()) if str(w).strip()}
                _h_set = {str(h).strip().lower() for h in (_sc_meta.get("hushed_by") or ()) if str(h).strip()}
                _unhushed_w = _w_set - _h_set
                if p_canon in _unhushed_w or p_low_key in _unhushed_w:
                    _partner_ct = contacts_by_canon.get(_sc_partner_k) or {}
                    _partner_disp = str(_partner_ct.get("name") or _sc_partner_k.replace("_", " ").title()).strip()
                    _hush_lbl = _loc_sc.get_scandal_string(
                        "hush_secret_label",
                        language=_deck_lang,
                        witness=p_name,
                        partner=_partner_disp,
                    )
                    reserved_seeds.append({
                        "topic_id": f"utility:hush_secret:{_sc_partner_k}",
                        "category": "friendly_situational",
                        "intent": "social",
                        "sub_intent": "hush_secret",
                        "scandal_partner_key": _sc_partner_k,
                        "stat": "CHA",
                        "dc": 7,
                        "label": _hush_lbl,
                        "target_npc": p_name,
                        "is_direct_reply": True,
                        "prompt_cue": _hush_lbl,
                    })
                    break

    pace_by_canon: dict[str, dict[str, Any]] = {}
    for p_name in clean_partners:
        p_canon = db.canon_social_npc_id(p_name)
        pace_by_canon[p_canon] = extract_romantic_pacing_context(
            session,
            p_name,
            composure_row=composure_by_canon.get(p_canon),
            contact_obj=contacts_by_canon.get(p_canon),
        )
    primary_pace_ctx = pace_by_canon[primary_canon]
    any_romantic_active = any(ctx["romantic_engaged"] for ctx in pace_by_canon.values())

    # 2c. Active NPC-driven steered hook ("Catch the Pass", Spec §7.3 / Ruling 6)
    for p_name in clean_partners:
        p_canon = db.canon_social_npc_id(p_name)
        p_drive = pace_by_canon[p_canon]["drive_state"]
        steered_seed = _build_steered_reply_seed(
            p_name,
            p_drive,
            npc_profile=profiles_by_canon[p_canon],
            allows_flirt=allows_flirt_by_canon[p_canon],
            allows_lewd=allows_lewd_by_canon[p_canon],
            contact_obj=contacts_by_canon.get(p_canon),
            composure_row=composure_by_canon.get(p_canon),
            effective_privacy=effective_privacy,
            has_civilian_bystanders=has_civilian_bystanders,
            player_char=player_char,
            npc_obj=npc_by_low.get(p_name.lower()),
        )
        if steered_seed is not None:
            reserved_seeds.append(steered_seed)
            break

    # 3. Layer 4: Ambient World Event / Rumor Gossip candidate (does NOT mutate world_events.is_discovered!)
    if sid and active_events:
        for ev in active_events:
            ev_key = str(ev.get("event_key") or "").strip()
            ev_title = str(ev.get("title") or "").strip()
            if not ev_key or not ev_title:
                continue
            for p_name in clean_partners:
                p_canon = db.canon_social_npc_id(p_name)
                p_npc = npc_by_low.get(p_name.lower()) or contacts_by_canon.get(p_canon) or {}
                if str(ev.get("entity_type") or "") == "minor_event":
                    if str(ev.get("linked_quest_id") or "").upper().startswith("MNR-"):
                        continue
                    aware = is_npc_aware_of_minor_event(sid, ev, p_canon, npc_profile=p_npc, current_location=cur_loc)
                else:
                    if int(ev.get("is_discovered") or 0) == 1 and str(ev.get("linked_quest_id") or "").strip():
                        continue
                    aware = is_npc_aware_of_event(sid, ev_key, p_canon)
                if not aware:
                    continue
                t_id = f"friendly_situational:gossip_{ev_key}"
                p_score = int((contacts_by_canon.get(p_canon) or {}).get("relationship_score") or 0)
                if not pacing.is_topic_available(
                    sid, char_id, p_name, t_id,
                    category="friendly_situational",
                    current_day=cur_day,
                    current_minute=cur_min,
                    venue_leaf=venue_leaf,
                    relationship_score=p_score,
                    preloaded_states=topics_by_canon.get(p_canon),
                ):
                    continue
                dc_mod = _compute_npc_dc_modifiers(
                    contacts_by_canon.get(p_canon),
                    composure_by_canon.get(p_canon),
                    "friendly_situational",
                    npc_profile=profiles_by_canon[p_canon],
                    effective_privacy=effective_privacy,
                    has_civilian_bystanders=has_civilian_bystanders,
                    player_char=player_char,
                    npc_obj=p_npc,
                )
                layer4_world.append(
                    {
                        "topic_id": t_id,
                        "category": "friendly_situational",
                        "subkind": "world_gossip",
                        "event_key": ev_key,
                        "stat": "PER" if (rot_hash % 2 == 0) else "CHA",
                        "dc": _clamp_dc(4 + dc_mod),
                        "target_npc": p_name,
                        "is_direct_reply": False,
                        "prompt_cue": f"Bring up casual local chatter around '{ev_title}' and hear {p_name}'s everyday take on it",
                    }
                )
                break
            if layer4_world:
                break

    # 3b. Layer 3: D6 Mutual-Friend Tie Gossip & D9 Social Sandbox Seeds
    if sid and clean_partners:
        try:
            from mechanics.social.relationships import relationship_graph as _deck_rg
            from mechanics.world.presence.npc_autonomy import is_npc_romance_shielded as _deck_is_shielded
        except Exception:
            _deck_rg = None
            _deck_is_shielded = None

        if _deck_rg is not None:
            g_partner = clean_partners[rot_hash % len(clean_partners)]
            p_canon = db.canon_social_npc_id(g_partner)
            p_score = int((contacts_by_canon.get(p_canon) or {}).get("relationship_score") or 0)
            p_comp = composure_by_canon.get(p_canon)
            p_contact = contacts_by_canon.get(p_canon)
            p_prof = profiles_by_canon[p_canon]
            dc_mod_fb = _compute_npc_dc_modifiers(
                p_contact, p_comp, "friendly_situational",
                npc_profile=p_prof, effective_privacy=effective_privacy,
                has_civilian_bystanders=has_civilian_bystanders,
                player_char=player_char, npc_obj=npc_by_low.get(g_partner.lower()),
            )
            ties_for_partner = _deck_rg.get_ties(sid, p_canon) or []
            tie_gossip_added = False
            sandbox_added = False

            for _t in ties_for_partner:
                if str(_t.get("status") or "active").lower() != "active":
                    continue
                pa = str(_t.get("person_a_key") or "").strip().lower()
                pb = str(_t.get("person_b_key") or "").strip().lower()
                other_key = pb if pa == p_canon else pa
                if not other_key or other_key in ("player", p_canon):
                    continue
                ttype = str(_t.get("tie_type") or "").strip().lower()
                tvis = str(_t.get("visibility") or "public").strip().lower()
                if tvis not in ("public", "rumored") and ttype not in ("friend", "best_friend", "rival", "enemy", "dating", "engaged", "married"):
                    continue
                other_disp = other_key.replace("_", " ").title()

                if not tie_gossip_added:
                    tg_id = f"friendly_situational:tie_gossip_{other_key}"
                    if pacing.is_topic_available(
                        sid, char_id, g_partner, tg_id, category="friendly_situational",
                        current_day=cur_day, current_minute=cur_min, venue_leaf=venue_leaf,
                        relationship_score=p_score, preloaded_states=topics_by_canon.get(p_canon),
                    ):
                        layer3_memory.append({
                            "topic_id": tg_id,
                            "category": "friendly_situational",
                            "subkind": "tie_gossip",
                            "subject_npc": other_key,
                            "stat": "CHA",
                            "dc": _clamp_dc(4 + dc_mod_fb),
                            "target_npc": g_partner,
                            "is_direct_reply": False,
                            "prompt_cue": f"Bring up mutual chatter about {g_partner} and {other_disp} and ask how things stand between them",
                        })
                        tie_gossip_added = True

                if not sandbox_added:
                    sub_intent = ""
                    sb_cat = "friendly_situational"
                    sb_cue = ""
                    if ttype in ("rival", "enemy"):
                        sub_intent = "mediate_feud" if (rot_hash % 2 == 0) else "stir_rivalry"
                        sb_cue = (
                            f"Smooth over the friction between {g_partner} and {other_disp}"
                            if sub_intent == "mediate_feud"
                            else f"Subtly stoke {g_partner}'s rivalry against {other_disp}"
                        )
                    elif ttype in ("dating", "engaged", "married"):
                        shielded = bool(_deck_is_shielded and _deck_is_shielded(
                            p_canon,
                            contacts=(p_contact,) if p_contact else (),
                            player_ties=ties_for_partner,
                            npc_row=npc_by_low.get(g_partner.lower()),
                        ))
                        if not shielded and p_score >= 40 and allows_flirt_by_canon[p_canon]:
                            sub_intent = "win_over_partner"
                            sb_cat = "flirt_chemistry"
                            sb_cue = f"Test whether {g_partner}'s heart is drifting away from {other_disp}"
                    elif ttype in ("acquaintance", "friend", "crush", "secret_crush"):
                        sub_intent = "wingman_matchmake"
                        sb_cue = f"Play wingman for {g_partner} and put in a warm word about {other_disp}"

                    if sub_intent:
                        sb_id = f"{sb_cat}:sandbox_{sub_intent}_{other_key}"
                        _sb_pace = pace_by_canon[p_canon]
                        if pacing.is_topic_available(
                            sid, char_id, g_partner, sb_id, category=sb_cat,
                            current_day=cur_day, current_minute=cur_min, venue_leaf=venue_leaf,
                            relationship_score=p_score, preloaded_states=topics_by_canon.get(p_canon),
                            intimacy_stage=_sb_pace["stage"],
                            partner_drive=_sb_pace["partner_drive"],
                            romantic_engaged=_sb_pace["romantic_engaged"],
                        ):
                            layer3_memory.append({
                                "topic_id": sb_id,
                                "category": sb_cat,
                                "intent": "social_sandbox",
                                "sub_intent": sub_intent,
                                "subject_npc": other_key,
                                "stat": "CHA",
                                "dc": _clamp_dc(6 + _compute_npc_dc_modifiers(
                                    p_contact, p_comp, sb_cat,
                                    npc_profile=p_prof, effective_privacy=effective_privacy,
                                    has_civilian_bystanders=has_civilian_bystanders,
                                    player_char=player_char, npc_obj=npc_by_low.get(g_partner.lower()),
                                )),
                                "target_npc": g_partner,
                                "is_direct_reply": False,
                                "prompt_cue": sb_cue,
                            })
                            sandbox_added = True
                if tie_gossip_added and sandbox_added:
                    break

    # 3c. Layer 1: Identity, Hobbies, Liked/Disliked Topics & Veil-Aware Supernatural/Folklore Topics
    for p_idx, p_name in enumerate(clean_partners):
        p_canon = db.canon_social_npc_id(p_name)
        p_prof = profiles_by_canon[p_canon]
        p_contact = contacts_by_canon.get(p_canon)
        p_comp = composure_by_canon.get(p_canon)
        p_score = int((p_contact or {}).get("relationship_score") or 0)
        p_tag = str(getattr(p_prof, "anomalous_tag", "") or TAG_CIVILIAN).strip().lower()

        # Hobbies (neutral phrasing when undiscovered)
        if p_prof.hobbies:
            hid = str(p_prof.hobbies[(rot_hash + p_idx) % len(p_prof.hobbies)])
            h_spec = HOBBY_CATALOG.get(hid) or {}
            h_label = get_hobby_display_label(hid)
            h_tid = f"get_to_know:hobby_{hid}"
            h_rel_topic = str(h_spec.get("related_topic") or "")
            if not sid or pacing.is_topic_available(
                sid, char_id, p_name, h_tid, category="get_to_know",
                current_day=cur_day, current_minute=cur_min, venue_leaf=venue_leaf,
                relationship_score=p_score, preloaded_states=topics_by_canon.get(p_canon),
            ):
                h_stat_cands = tuple(h_spec.get("common_ground_stats") or ("PER",))
                h_dc_mod = _compute_npc_dc_modifiers(
                    p_contact, p_comp, "get_to_know",
                    npc_profile=p_prof, effective_privacy=effective_privacy,
                    has_civilian_bystanders=has_civilian_bystanders,
                    topic_id=h_rel_topic,
                    player_char=player_char, npc_obj=npc_by_low.get(p_name.lower()),
                )
                layer1_identity.append({
                    "topic_id": h_tid,
                    "social_topic_id": h_rel_topic or hid,
                    "_hobby_id": hid,
                    "category": "get_to_know",
                    "stat": str(h_stat_cands[0] or "PER"),
                    "dc": _clamp_dc(4 + h_dc_mod),
                    "target_npc": p_name,
                    "is_direct_reply": False,
                    "prompt_cue": f"Bring up {h_label.lower()} and see how {p_name} responds",
                })

        # Liked & Disliked Topics (strictly Veil-filtered; neutral wording so undiscovered preferences never leak)
        from mechanics.characters.traits.hobbies_topics import resolve_hobby_genre_family

        genre_fam = resolve_hobby_genre_family(scen_key)
        topic_pool: list[str] = []
        for raw_t in list(p_prof.liked_topics) + list(p_prof.disliked_topics):
            canon_t = resolve_topic_id(raw_t)
            if not canon_t or canon_t in topic_pool:
                continue
            if canon_t == "anomalies_occult" and p_tag == TAG_CIVILIAN:
                continue
            if canon_t == "spirit_folklore_creatures" and p_tag != TAG_FOLKLORE_VILLAGER and genre_fam != "fantasy":
                continue
            topic_pool.append(canon_t)

        # Explicitly surface Veil-aware genre topic when eligible
        if genre_fam in ("anomalous", "folklore"):
            if p_tag == TAG_SPECIAL_AGENT and "anomalies_occult" not in topic_pool:
                topic_pool.insert(0, "anomalies_occult")
            elif p_tag == TAG_FOLKLORE_VILLAGER and "spirit_folklore_creatures" not in topic_pool:
                topic_pool.insert(0, "spirit_folklore_creatures")
            elif p_tag == TAG_CIVILIAN and "urban_legends_folklore" not in topic_pool and "urban_legends_folklore" in GENRE_SUPERNATURAL_TOPICS:
                topic_pool.insert(0, "urban_legends_folklore")

        for t_idx, t_key in enumerate(topic_pool[:2]):
            if t_key == "anomalies_occult" and p_tag == TAG_CIVILIAN:
                continue
            t_label = get_topic_display_label(t_key, scenario=scen_key)
            full_tid = f"get_to_know:topic_{t_key}"
            if sid and not pacing.is_topic_available(
                sid, char_id, p_name, full_tid, category="get_to_know",
                current_day=cur_day, current_minute=cur_min, venue_leaf=venue_leaf,
                relationship_score=p_score, preloaded_states=topics_by_canon.get(p_canon),
            ):
                continue
            t_dc_mod = _compute_npc_dc_modifiers(
                p_contact, p_comp, "get_to_know",
                npc_profile=p_prof, effective_privacy=effective_privacy,
                has_civilian_bystanders=has_civilian_bystanders,
                topic_id=t_key,
                player_char=player_char, npc_obj=npc_by_low.get(p_name.lower()),
            )
            guarded_hint = (
                " in low, coded language away from listening ears"
                if t_key == "anomalies_occult" and effective_privacy == "public" and has_civilian_bystanders
                else ""
            )
            layer1_identity.append({
                "topic_id": full_tid,
                "social_topic_id": t_key,
                "category": "get_to_know",
                "stat": "PER" if t_key in ("urban_legends_folklore", "anomalies_occult", "spirit_folklore_creatures") else ("INT" if t_idx % 2 == 0 else "CHA"),
                "dc": _clamp_dc((5 if t_key in ("anomalies_occult", "spirit_folklore_creatures") else 4) + t_dc_mod),
                "target_npc": p_name,
                "is_direct_reply": False,
                "prompt_cue": f"Bring up {t_label.lower()}{guarded_hint} and see what {p_name} thinks",
            })

    # 3d. Expanded Calendar / Everyday Weather / Season / Upcoming Festivals (1-5d) / Past Festival Memories
    try:
        from mechanics.system.calendar_context import resolve_session_festival_context
        from mechanics.world.calendar import (
            get_upcoming_festival_summary,
            normalize_season_length,
            resolve_calendar_date,
            resolve_current_weather,
            resolve_festival_memories_for_year,
        )
        from mechanics.social.conversation.locales import get_seasonal_social_deck_cue

        _deck_lang = str(session.get("narration_language") or session.get("language") or "en")
        _deck_slen = normalize_season_length(session.get("season_length"))
        _deck_cal_date = resolve_calendar_date(cur_day, season_length=_deck_slen)
        _deck_cal_state = session.get("calendar_state") or session.get("calendar_state_json")
        _deck_fctx = resolve_session_festival_context(sid, session, current_day=cur_day, include_birthdays=True, include_player_birthdays=False, lang=_deck_lang)

        if not _deck_fctx.get("is_temporal_stasis"):
            _cal_partner = clean_partners[rot_hash % len(clean_partners)]
            _cal_p_canon = db.canon_social_npc_id(_cal_partner)
            _cal_p_score = int((contacts_by_canon.get(_cal_p_canon) or {}).get("relationship_score") or 0)
            _cal_p_prof = profiles_by_canon[_cal_p_canon]
            _cal_dc_mod = _compute_npc_dc_modifiers(
                contacts_by_canon.get(_cal_p_canon),
                composure_by_canon.get(_cal_p_canon),
                "friendly_situational",
                npc_profile=_cal_p_prof,
                effective_privacy=effective_privacy,
                has_civilian_bystanders=has_civilian_bystanders,
                player_char=player_char,
                npc_obj=npc_by_low.get(_cal_partner.lower()),
            )

            # Active Birthday today -> Layer 4
            _bday_hit = ""
            for _bd in _deck_fctx.get("active_birthdays") or ():
                if isinstance(_bd, dict):
                    _bn = str(_bd.get("name") or _bd.get("npc_key") or "").strip()
                    _bk = db.canon_social_npc_id(_bd.get("canon_npc_key") or _bd.get("npc_key") or _bn)
                    if _bn and (_bk == _cal_p_canon or _bn.lower() == _cal_partner.lower()):
                        _bday_hit = _bn
                        break
            if _bday_hit:
                _bd_tid = f"friendly_situational:calendar_bday_{cur_day}"
                if not sid or pacing.is_topic_available(
                    sid, char_id, _cal_partner, _bd_tid, category="friendly_situational",
                    current_day=cur_day, current_minute=cur_min, venue_leaf=venue_leaf,
                    relationship_score=_cal_p_score, preloaded_states=topics_by_canon.get(_cal_p_canon),
                ):
                    layer4_world.insert(0, {
                        "topic_id": _bd_tid,
                        "social_topic_id": f"calendar_bday_{cur_day}",
                        "category": "friendly_situational",
                        "subkind": "calendar_birthday",
                        "stat": "CHA",
                        "dc": _clamp_dc(4 + _cal_dc_mod),
                        "target_npc": _cal_partner,
                        "is_direct_reply": False,
                        "prompt_cue": get_seasonal_social_deck_cue("birthday", _cal_partner, lang=_deck_lang),
                    })

            # Active Festival today -> Layer 4
            _fest_active = [
                _ev
                for _ev in ((_deck_fctx.get("festival_bundle") or {}).get("landmarks") or ())
                if isinstance(_ev, dict) and not _ev.get("is_masked_omen") and str(_ev.get("title") or "").strip()
            ]
            if _fest_active:
                _f_ev = _fest_active[0]
                _f_id = str(_f_ev.get("id") or f"day_{cur_day}").strip().lower()
                _f_title = str(_f_ev.get("title") or "").strip()
                _f_tid = f"friendly_situational:calendar_fest_{_f_id}"
                if not sid or pacing.is_topic_available(
                    sid, char_id, _cal_partner, _f_tid, category="friendly_situational",
                    current_day=cur_day, current_minute=cur_min, venue_leaf=venue_leaf,
                    relationship_score=_cal_p_score, preloaded_states=topics_by_canon.get(_cal_p_canon),
                ):
                    layer4_world.append({
                        "topic_id": _f_tid,
                        "social_topic_id": f"calendar_fest_{_f_id}",
                        "category": "friendly_situational",
                        "subkind": "calendar_festival",
                        "stat": "CHA",
                        "dc": _clamp_dc(4 + _cal_dc_mod),
                        "target_npc": _cal_partner,
                        "is_direct_reply": False,
                        "prompt_cue": get_seasonal_social_deck_cue("festival", _cal_partner, festival_title=_f_title, lang=_deck_lang),
                    })

            # Upcoming Festival 1-5 days away -> Layer 4
            _up_summary = get_upcoming_festival_summary(_deck_cal_date, scen_key, lang=_deck_lang)
            _next_fest = _up_summary.get("next_festival") if isinstance(_up_summary, dict) else None
            if isinstance(_next_fest, dict):
                _days_until = int(_next_fest.get("days_until") or 0)
                if 1 <= _days_until <= 5:
                    _nf_id = str(_next_fest.get("id") or "upcoming").strip().lower()
                    _nf_title = str(_next_fest.get("title") or "the upcoming festival").strip()
                    _nf_tid = f"friendly_situational:calendar_upcoming_fest_{_nf_id}"
                    if not sid or pacing.is_topic_available(
                        sid, char_id, _cal_partner, _nf_tid, category="friendly_situational",
                        current_day=cur_day, current_minute=cur_min, venue_leaf=venue_leaf,
                        relationship_score=_cal_p_score, preloaded_states=topics_by_canon.get(_cal_p_canon),
                    ):
                        _day_word = "day" if _days_until == 1 else "days"
                        layer4_world.append({
                            "topic_id": _nf_tid,
                            "social_topic_id": f"calendar_upcoming_fest_{_nf_id}",
                            "category": "friendly_situational",
                            "subkind": "calendar_upcoming_festival",
                            "stat": "CHA",
                            "dc": _clamp_dc(4 + _cal_dc_mod),
                            "target_npc": _cal_partner,
                            "is_direct_reply": False,
                            "prompt_cue": f"Chat about {_nf_title} coming up in {_days_until} {_day_word} and ask if {_cal_partner} has plans",
                        })

            # Past Festival Memories callback -> Layer 3
            _cur_year = int(_deck_cal_date.get("year") or 1)
            _mem_by_sday = resolve_festival_memories_for_year(_deck_cal_state, _cur_year, today_date=_deck_cal_date)
            if not _mem_by_sday and _cur_year > 1:
                _mem_by_sday = resolve_festival_memories_for_year(_deck_cal_state, _cur_year - 1)
            _past_entries = [m for bucket in _mem_by_sday.values() for m in bucket if isinstance(m, dict) and m.get("festival_id")]
            if _past_entries:
                _pm = _past_entries[-1]
                _pm_id = str(_pm.get("festival_id") or "").strip().lower()
                _pm_title = str(_pm.get("title") or _pm_id.replace("_", " ").title()).strip()
                _pm_tid = f"callbacks_history:calendar_past_fest_{_pm_id}"
                _pm_dc_mod = _compute_npc_dc_modifiers(
                    contacts_by_canon.get(_cal_p_canon),
                    composure_by_canon.get(_cal_p_canon),
                    "callbacks_history",
                    npc_profile=_cal_p_prof,
                    effective_privacy=effective_privacy,
                    has_civilian_bystanders=has_civilian_bystanders,
                    player_char=player_char,
                    npc_obj=npc_by_low.get(_cal_partner.lower()),
                )
                if not sid or pacing.is_topic_available(
                    sid, char_id, _cal_partner, _pm_tid, category="callbacks_history",
                    current_day=cur_day, current_minute=cur_min, venue_leaf=venue_leaf,
                    relationship_score=_cal_p_score, preloaded_states=topics_by_canon.get(_cal_p_canon),
                ):
                    layer3_memory.insert(0, {
                        "topic_id": _pm_tid,
                        "social_topic_id": f"calendar_past_fest_{_pm_id}",
                        "category": "callbacks_history",
                        "subkind": "calendar_past_festival",
                        "stat": "CHA",
                        "dc": _clamp_dc(4 + _pm_dc_mod),
                        "target_npc": _cal_partner,
                        "is_direct_reply": False,
                        "prompt_cue": f"Reminisce with {_cal_partner} about {_pm_title} and how it went last time",
                    })

            # Everyday Weather / Season Small Talk -> Layer 2 (ALL archetypes, not only severe!)
            _deck_w = resolve_current_weather(
                sid,
                cur_day,
                cur_min,
                season_length=_deck_slen,
                calendar_state=_deck_cal_state,
                scenario_key=scen_key,
            )
            _deck_arch = str(((_deck_w.get("active") if isinstance(_deck_w.get("active"), dict) else {}) or {}).get("archetype") or "clear").lower()
            _deck_season = str(_deck_cal_date.get("season") or "spring").lower()
            _w_tid = f"friendly_situational:calendar_weather_{_deck_arch}"
            if not sid or pacing.is_topic_available(
                sid, char_id, _cal_partner, _w_tid, category="friendly_situational",
                current_day=cur_day, current_minute=cur_min, venue_leaf=venue_leaf,
                relationship_score=_cal_p_score, preloaded_states=topics_by_canon.get(_cal_p_canon),
            ):
                if _deck_arch in ("blizzard", "thunderstorm", "heavy_rain", "heavy_snow", "heatwave"):
                    _w_cue = get_seasonal_social_deck_cue("weather", _cal_partner, lang=_deck_lang)
                else:
                    _w_label = _deck_arch.replace("_", " ")
                    _s_label = get_season_display_label(_deck_season).lower()
                    _w_cue = f"Make casual small talk with {_cal_partner} about the {_w_label} {_s_label} weather today"
                layer2_scene.append({
                    "topic_id": _w_tid,
                    "social_topic_id": f"calendar_weather_{_deck_arch}",
                    "category": "friendly_situational",
                    "subkind": "calendar_weather",
                    "stat": "CHA",
                    "dc": _clamp_dc(4 + _cal_dc_mod),
                    "target_npc": _cal_partner,
                    "is_direct_reply": False,
                    "prompt_cue": _w_cue,
                })

            # Seasonal taste neutral check in Layer 1 if weather card not enough variety
            if (
                getattr(_cal_p_prof, "liked_seasons", ())
                or getattr(_cal_p_prof, "disliked_seasons", ())
                or getattr(_cal_p_prof, "liked_weathers", ())
                or getattr(_cal_p_prof, "disliked_weathers", ())
                or _cal_p_prof.liked_season
                or _cal_p_prof.disliked_season
                or _cal_p_prof.liked_weather
                or _cal_p_prof.disliked_weather
            ):
                _st_tid = f"friendly_situational:calendar_season_{_deck_season}"
                if len(layer1_identity) < 2:
                    layer1_identity.append({
                        "topic_id": _st_tid,
                        "social_topic_id": f"calendar_season_{_deck_season}",
                        "category": "friendly_situational",
                        "subkind": "calendar_season",
                        "stat": "PER",
                        "dc": _clamp_dc(4 + _cal_dc_mod),
                        "target_npc": _cal_partner,
                        "is_direct_reply": False,
                        "prompt_cue": f"Ask {_cal_partner} what kind of weather or season they enjoy most",
                    })
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        pass

    # 4. Build candidates across the 6 core social categories -> assign to their matching context layers
    ordered_cat_templates = list(CATEGORY_TEMPLATES)
    if any_romantic_active or primary_pace_ctx["stage"] in ("S1", "S2"):
        ordered_cat_templates.sort(key=lambda cd: (0 if str(cd.get("category")) == "flirt_chemistry" else 1))

    for cat_idx, cat_def in enumerate(ordered_cat_templates):
        cat_name = str(cat_def["category"])
        partner_name = clean_partners[(cat_idx + rot_hash) % len(clean_partners)]
        p_canon = db.canon_social_npc_id(partner_name)
        p_contact = contacts_by_canon.get(p_canon)
        p_comp = composure_by_canon.get(p_canon)
        p_prof = profiles_by_canon[p_canon]
        p_score = int((p_contact or {}).get("relationship_score") or 0)
        p_track = str((p_contact or {}).get("track") or "").strip().lower()
        p_pace_ctx = pace_by_canon[p_canon]

        if cat_name == "flirt_chemistry":
            flirt_tier_ok = (
                p_score >= 25
                or p_track == "romantic"
                or p_pace_ctx["stage"] in ("S1", "S2")
                or p_pace_ctx["romantic_engaged"]
                or p_pace_ctx["s0_drive"] == "romantic_spark"
            )
            if not flirt_tier_ok or not allows_flirt_by_canon[p_canon]:
                continue

        subs = list(cat_def["subtopics"])
        start_off = (rot_hash + cat_idx * 3) % len(subs)
        ordered_subs = subs[start_off:] + subs[:start_off]

        picked_sub = None
        for sub_slug, sub_stat, base_dc, cue in ordered_subs:
            if (
                sub_slug in ("playful_tease", "call_bluff")
                and p_score < 15
                and p_track != "romantic"
                and p_pace_ctx["stage"] == "S0"
                and not p_pace_ctx["romantic_engaged"]
            ):
                continue
            t_id = f"{cat_name}:{sub_slug}"
            if sid and not pacing.is_topic_available(
                sid, char_id, partner_name, t_id,
                category=cat_name,
                current_day=cur_day,
                current_minute=cur_min,
                venue_leaf=venue_leaf,
                relationship_score=p_score,
                preloaded_states=topics_by_canon.get(p_canon),
                intimacy_stage=p_pace_ctx["stage"],
                partner_drive=p_pace_ctx["partner_drive"],
                romantic_engaged=p_pace_ctx["romantic_engaged"],
            ):
                continue
            picked_sub = (t_id, sub_stat, base_dc, cue)
            break

        if not picked_sub:
            continue

        t_id, sub_stat, base_dc, cue = picked_sub
        dc_mod = _compute_npc_dc_modifiers(
            p_contact, p_comp, cat_name,
            npc_profile=p_prof,
            effective_privacy=effective_privacy,
            has_civilian_bystanders=has_civilian_bystanders,
            topic_id=t_id,
            player_char=player_char,
            npc_obj=npc_by_low.get(partner_name.lower()),
        )
        sc_dc_surcharge = 0
        p_sc_info = scandal_by_canon.get(p_canon)
        if p_sc_info and cat_name == "flirt_chemistry":
            sc_dc_surcharge = int(p_sc_info.get("dc_surcharge") or 0)
        cat_seed = {
            "topic_id": t_id,
            "category": cat_name,
            "stat": sub_stat,
            "dc": _clamp_dc(base_dc + dc_mod + sc_dc_surcharge, max_dc=16 if sc_dc_surcharge else 14),
            "_scandal_dc_surcharge": sc_dc_surcharge,
            "target_npc": partner_name,
            "is_direct_reply": False,
            "prompt_cue": f"{cue} (speaking with {partner_name})",
        }
        if cat_name == "get_to_know":
            layer1_identity.append(cat_seed)
        elif cat_name == "callbacks_history":
            layer3_memory.append(cat_seed)
        else:
            layer2_scene.append(cat_seed)

    # 4b. NSFW `lewd_explicit` category (Spec §8.2 — strictly gated via `_npc_allows_lewd`)
    lewd_seeds: list[dict[str, Any]] = []
    for p_idx, p_name in enumerate(clean_partners):
        p_canon = db.canon_social_npc_id(p_name)
        if not allows_lewd_by_canon[p_canon]:
            continue
        p_prof = profiles_by_canon[p_canon]
        p_contact = contacts_by_canon.get(p_canon)
        p_comp = composure_by_canon.get(p_canon)
        p_score = int((p_contact or {}).get("relationship_score") or 0)
        p_pace_ctx = pace_by_canon[p_canon]
        p_openness = str(getattr(p_prof, "openness_tier", "moderate") or "moderate").strip().lower()
        is_eager = bool(p_pace_ctx["romantic_engaged"] or p_openness in ("bold", "shameless"))
        if is_eager:
            desired_lewd = 2 if (target_count >= 6 and (p_openness == "shameless" or (p_openness == "bold" and p_pace_ctx["romantic_engaged"]))) else 1
        else:
            desired_lewd = 1 if (p_score >= 25 or (rot_hash + p_idx) % 2 == 0) else 0
        if desired_lewd <= 0:
            continue
        l_subs = list(LEWD_EXPLICIT_TEMPLATE["subtopics"])
        l_off = (rot_hash + p_idx) % len(l_subs)
        ordered_l_subs = l_subs[l_off:] + l_subs[:l_off]
        for sub_slug, sub_stat, base_dc, cue in ordered_l_subs:
            if len(lewd_seeds) >= desired_lewd:
                break
            t_id = f"lewd_explicit:{sub_slug}"
            if sid and not pacing.is_topic_available(
                sid, char_id, p_name, t_id,
                category="lewd_explicit",
                current_day=cur_day,
                current_minute=cur_min,
                venue_leaf=venue_leaf,
                relationship_score=p_score,
                preloaded_states=topics_by_canon.get(p_canon),
                intimacy_stage=p_pace_ctx["stage"],
                partner_drive=p_pace_ctx["partner_drive"],
                romantic_engaged=p_pace_ctx["romantic_engaged"],
            ):
                continue
            eff_stat = ("LUK" if (rot_hash % 2 == 0) else "CHA") if sub_slug == "bold_proposition" else sub_stat
            l_dc_mod = _compute_npc_dc_modifiers(
                p_contact, p_comp, "lewd_explicit",
                npc_profile=p_prof,
                effective_privacy=effective_privacy,
                has_civilian_bystanders=has_civilian_bystanders,
                topic_id=t_id,
                player_char=player_char,
                npc_obj=npc_by_low.get(p_name.lower()),
            )
            p_sc_l = scandal_by_canon.get(p_canon)
            l_sc_surcharge = int(p_sc_l.get("dc_surcharge") or 0) if p_sc_l else 0
            lewd_seeds.append({
                "topic_id": t_id,
                "category": "lewd_explicit",
                "social_category": "lewd",
                "stat": eff_stat,
                "dc": _clamp_dc(base_dc + l_dc_mod + l_sc_surcharge, max_dc=18 if l_sc_surcharge else 14),
                "_scandal_dc_surcharge": l_sc_surcharge,
                "target_npc": p_name,
                "is_direct_reply": False,
                "prompt_cue": f"{cue} (speaking with {p_name})",
            })
        if lewd_seeds:
            break

    # Prioritize romantic seed to front of layer2 when romantic ladder is engaged
    if any_romantic_active or primary_pace_ctx["stage"] in ("S1", "S2"):
        layer2_scene.sort(key=lambda s: (0 if s.get("category") == "flirt_chemistry" else (1 if s.get("subkind") == "calendar_weather" else 2)))

    # Rotate 4-layer selection using 35% / 25% / 20% / 20% quotas
    selected: list[dict[str, Any]] = []
    seen_tids: set[str] = set()

    def _add_unique(seed: dict[str, Any]) -> bool:
        tid = str(seed.get("topic_id") or "")
        if not tid or tid in seen_tids or len(selected) >= target_count:
            return False
        seen_tids.add(tid)
        selected.append(seed)
        return True

    for r_seed in reserved_seeds:
        _add_unique(r_seed)
    for l_seed in lewd_seeds:
        _add_unique(l_seed)

    # Guarantee top active Layer-4 hook (same-day birthday/festival -> same-venue minor/world gossip -> upcoming festival)
    for layer_pool, prefix in (
        (layer4_world, ("friendly_situational:calendar_bday_", "friendly_situational:calendar_fest_")),
        (layer4_world, ("friendly_situational:gossip_",)),
        (layer4_world, ("friendly_situational:calendar_upcoming_fest_",)),
        (layer3_memory, ("callbacks_history:calendar_past_fest_",)),
        (layer2_scene, ("friendly_situational:calendar_weather_",)),
    ):
        if len(selected) >= target_count:
            break
        hit = next((s for s in layer_pool if str(s.get("topic_id") or "").startswith(prefix)), None)
        if hit is not None:
            _add_unique(hit)

    q_identity = max(1, round(target_count * 0.35))
    q_scene = max(1, round(target_count * 0.25))
    q_memory = max(1, round(target_count * 0.20))
    q_world = max(1, round(target_count * 0.20))
    for pool, quota in (
        (layer1_identity, q_identity),
        (layer2_scene, q_scene),
        (layer3_memory, q_memory),
        (layer4_world, q_world),
    ):
        added = 0
        for s in pool:
            if added >= quota or len(selected) >= target_count:
                break
            if _add_unique(s):
                added += 1

    # Round-robin fill remaining capacity from leftover layer pools
    leftover_pools = (layer1_identity, layer2_scene, layer3_memory, layer4_world)
    max_len = max((len(p) for p in leftover_pools), default=0)
    for idx in range(max_len):
        if len(selected) >= target_count:
            break
        for p in leftover_pools:
            if idx < len(p):
                _add_unique(p[idx])
            if len(selected) >= target_count:
                break

    seed_pool = selected

    # 5. Optional <= 1 Contextual Class/Spell Social Slot in Fantasy / Anomaly / Sci-Fi
    mp_cur = int(player_char.get("mp") or 0)
    if any(tok in scen_key for tok in SUPERNATURAL_OR_TECH_SCENARIOS) and mp_cur >= 2 and len(seed_pool) >= 3:
        ab_partner = clean_partners[rot_hash % len(clean_partners)]
        ab_id = "get_to_know:covert_aura_read"
        ab_canon = db.canon_social_npc_id(ab_partner)
        if not sid or pacing.is_topic_available(
            sid, char_id, ab_partner, ab_id, category="get_to_know",
            current_day=cur_day, current_minute=cur_min, venue_leaf=venue_leaf,
            relationship_score=int((contacts_by_canon.get(ab_canon) or {}).get("relationship_score") or 0),
            preloaded_states=topics_by_canon.get(ab_canon),
        ):
            covert_seed = {
                "topic_id": ab_id,
                "category": "get_to_know",
                "stat": "INT" if int(raw_stats.get("INT", 5)) >= int(raw_stats.get("PER", 5)) else "PER",
                "dc": 9,
                "mp_cost": 2,
                "is_covert_ability": True,
                "target_npc": ab_partner,
                "is_direct_reply": False,
                "prompt_cue": f"Subtly attune your senses to read {ab_partner}'s unspoken emotions (risks backlash if noticed)",
            }
            protected_prefixes = (
                "steered_reply:",
                "utility:hush_secret:",
                "lewd_explicit:",
                "friendly_situational:calendar_",
                "callbacks_history:calendar_",
                "friendly_situational:gossip_",
                "friendly_situational:tie_gossip_",
            )
            cov_flirt_count = sum(1 for s in seed_pool if s.get("category") == "flirt_chemistry")
            cov_lewd_count = sum(1 for s in seed_pool if s.get("category") == "lewd_explicit")
            rep_cov_idx = next(
                (
                    i for i in range(len(seed_pool) - 1, -1, -1)
                    if not str(seed_pool[i].get("topic_id") or "").startswith(protected_prefixes)
                    and not (cov_lewd_count <= 1 and seed_pool[i].get("category") == "lewd_explicit")
                    and not (
                        (any_romantic_active or primary_pace_ctx["stage"] in ("S1", "S2"))
                        and cov_flirt_count <= 1
                        and seed_pool[i].get("category") == "flirt_chemistry"
                    )
                ),
                None,
            )
            if len(seed_pool) >= target_count and rep_cov_idx is not None:
                seed_pool[rep_cov_idx] = covert_seed
            elif len(seed_pool) < target_count:
                seed_pool.append(covert_seed)

    # Ensure fallback fill if almost all topics were on cooldown
    while len(seed_pool) < target_count:
        idx = len(seed_pool)
        fb_partner = clean_partners[idx % len(clean_partners)]
        fb_stat = SPECIAL_STATS[(rot_hash + idx) % len(SPECIAL_STATS)]
        seed_pool.append(
            {
                "topic_id": f"friendly_situational:open_chat_{idx}",
                "category": "friendly_situational",
                "stat": fb_stat,
                "dc": _clamp_dc(4 + (idx % 3)),
                "target_npc": fb_partner,
                "is_direct_reply": False,
                "prompt_cue": f"Make grounded, situational conversation with {fb_partner} about the moment at hand",
            }
        )

    dealt = seed_pool[:target_count]

    # 6. Guarantee >= 1 group slot per partner when 2+ interlocutors are in the conversation
    if len(clean_partners) >= 2 and len(dealt) >= len(clean_partners):
        present_targets = {s["target_npc"] for s in dealt}
        for p_idx, p_name in enumerate(clean_partners):
            if p_name not in present_targets:
                slot_i = (len(dealt) - 1 - p_idx) % len(dealt)
                old_target = dealt[slot_i]["target_npc"]
                dealt[slot_i] = dict(
                    dealt[slot_i],
                    target_npc=p_name,
                    prompt_cue=str(dealt[slot_i]["prompt_cue"]).replace(old_target, p_name),
                )
                present_targets.add(p_name)

    # 7. Guarantee >= 1 wildcard slot using the player's highest non-CHA SPECIAL stat
    if not any(s["stat"] == top_non_cha for s in dealt):
        wc_cat, wc_cue = WILDCARD_STAT_ANGLES.get(top_non_cha, ("friendly_situational", "Respond using your natural strengths"))
        flirt_count = sum(1 for s in dealt if s.get("category") == "flirt_chemistry")
        lewd_count = sum(1 for s in dealt if s.get("category") == "lewd_explicit")
        _protected_prefixes = (
            "friendly_situational:gossip_",
            "friendly_situational:tie_gossip_",
            "friendly_situational:calendar_",
            "callbacks_history:calendar_",
            "steered_reply:",
            "utility:hush_secret:",
        )
        rep_idx = next(
            (
                i
                for i in range(len(dealt) - 1, -1, -1)
                if not dealt[i].get("is_covert_ability")
                and not dealt[i].get("_steered_reply")
                and not str(dealt[i].get("topic_id") or "").startswith(_protected_prefixes)
                and not (lewd_count <= 1 and dealt[i].get("category") == "lewd_explicit")
                and not ((any_romantic_active or primary_pace_ctx["stage"] in ("S1", "S2")) and flirt_count <= 1 and dealt[i].get("category") == "flirt_chemistry")
            ),
            None,
        )
        if rep_idx is None:
            rep_idx = next(
                (
                    i
                    for i in range(len(dealt) - 1, -1, -1)
                    if not dealt[i].get("is_covert_ability")
                    and not dealt[i].get("_steered_reply")
                    and not (lewd_count <= 1 and dealt[i].get("category") == "lewd_explicit")
                    and not ((any_romantic_active or primary_pace_ctx["stage"] in ("S1", "S2")) and flirt_count <= 1 and dealt[i].get("category") == "flirt_chemistry")
                ),
                len(dealt) - 1,
            )
        rep_target = dealt[rep_idx]["target_npc"]
        wc_seed = {
            "topic_id": f"{wc_cat}:wildcard_{top_non_cha.lower()}",
            "category": wc_cat,
            "stat": top_non_cha,
            "dc": dealt[rep_idx]["dc"],
            "target_npc": rep_target,
            "is_direct_reply": bool(dealt[rep_idx].get("is_direct_reply")),
            "prompt_cue": f"{wc_cue} (with {rep_target})",
        }
        dealt[rep_idx] = wc_seed

    # 8. Reply-First flow: if NPC ended their turn asking a direct question/challenge, mark 2-3 seeds as direct replies
    if _ends_with_npc_question_or_challenge(last_narrative):
        reply_n = 2 if len(dealt) <= 4 else 3
        for idx in range(min(reply_n, len(dealt))):
            dealt[idx] = dict(
                dealt[idx],
                is_direct_reply=True,
                prompt_cue=(
                    f"DIRECT REPLY FIRST (answer {dealt[idx]['target_npc']}'s question directly in your own style): "
                    f"{dealt[idx]['prompt_cue']}"
                ),
            )

    cons_cha_cap = int(
        compute_consumable_social_modifiers(player_char.get("status_effects")).get("consumable_cha_bonus", 0)
    )
    stamped_out: list[dict[str, Any]] = []
    for s in dealt:
        s_tgt = str(s.get("target_npc") or primary_partner)
        s_canon = db.canon_social_npc_id(s_tgt)
        stamped_out.append(
            _stamp_seed_metadata(
                s,
                profiles_by_canon.get(s_canon, primary_profile),
                consumable_cha_bonus=cons_cha_cap,
                intrinsic_profile=intrinsic_by_canon.get(s_canon),
                player_char=player_char,
                contact_obj=contacts_by_canon.get(s_canon),
                composure_row=composure_by_canon.get(s_canon),
                effective_privacy=effective_privacy,
                has_civilian_bystanders=has_civilian_bystanders,
                npc_obj=npc_by_low.get(s_tgt.lower()),
                session_id=sid,
                scenario=scen_key,
                apply_opposed=True,
            )
        )
    return stamped_out
