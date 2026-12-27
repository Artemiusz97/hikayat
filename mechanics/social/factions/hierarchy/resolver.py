from __future__ import annotations
"""
mechanics/social/factions/hierarchy/resolver.py — Deterministic Standing, Protocol & Etiquette Resolver
==============================================================================================
Resolves SocialStanding (Tier 0-5 + domain + culture), pairwise/room DeferenceProtocol
precedence, and intent-fair etiquette classification with zero DB mutations and strict
4-layer import discipline.
"""
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple
import re

from mechanics.social.factions.factions_access import is_school_club_faction
from mechanics.social.factions.hierarchy.catalog import (
    DEMOTED_TIER2_PATTERNS,
    DISRESPECT_ACT_RE,
    DISRESPECT_SLANG_QUOTED_RE,
    FACTION_TEMPLATE_HIERARCHY_MAP,
    FALSE_POSITIVE_ROLE_RE,
    FORMAL_SPEAKER_TRAITS,
    FORMAL_SPOKEN_PRONOUN_RULES,
    HONORIFIC_TABLE,
    HUMBLE_OR_ECCENTRIC_KEYWORDS,
    IMMEDIATE_FAMILY_ROLES,
    INFORMAL_SPEAKER_TRAITS,
    INNER_ENCLAVE_KEYWORDS,
    NOBLE_PLAYER_CLASS_PATTERNS,
    QUOTED_SPAN_RE,
    REBELLIOUS_TRAIT_KEYWORDS,
    RELAXED_TARGET_TRAITS,
    RESPECTFUL_GESTURE_RE,
    RESPECTFUL_TITLE_RE,
    ROLE_TAXONOMY_RULES,
    STRICT_TARGET_TRAITS,
    DeferenceProtocol,
    SocialStanding,
)
from mechanics.characters.rosters.roster_tags import (
    AGE_GROUP_TEEN,
    AGE_GROUP_YOUNG_ADULT,
    derive_age_group,
    is_adult_age_group,
    is_school_scenario,
    is_student_age_group,
    normalize_age_group,
)

_SUPPORTED_NARRATIVE_STYLES = frozenset({"noir", "witty", "shakespearean", "brainrot"})


_META_UNSAFE_RE = re.compile(r"[\[\]{}<>\r\n\t`|]+")
_ROSTER_TOKEN_RE = re.compile(r"[a-z0-9\u00c0-\uffff']+")
_FACULTY_CIVIC_FALLBACK_RE = re.compile(
    r"\b(?:faculty|school\s+nurse|librarian|guidance|advisor|educator|tutor|homeroom)\b",
    re.IGNORECASE,
)


def _safe_int(val: Any, default: int = 0) -> int:
    """Coerces LLM/user-supplied rank values (e.g. 'Captain', '3', 2.0) without raising."""
    if isinstance(val, bool):
        return int(val)
    if isinstance(val, (int, float)):
        return int(val)
    m = re.search(r"-?\d+", str(val or ""))
    if m:
        try:
            return int(m.group(0))
        except ValueError:
            return default
    return default


def _sanitize_meta(val: Any, max_len: int = 48) -> str:
    """Strips prompt-structure characters and caps length on untrusted title/address metadata."""
    cleaned = _META_UNSAFE_RE.sub(" ", str(val or ""))
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned[:max_len].strip()


def _roster_name_matches(r_name: str, name_low: str) -> bool:
    """Exact match, or whole-token containment without matching a single token against a multi-token full name."""
    if not r_name or not name_low:
        return False
    if r_name == name_low:
        return True
    r_toks = _ROSTER_TOKEN_RE.findall(r_name)
    n_toks = _ROSTER_TOKEN_RE.findall(name_low)
    if not r_toks or not n_toks:
        return False
    short, long_ = (n_toks, r_toks) if len(n_toks) <= len(r_toks) else (r_toks, n_toks)
    if len(short) == 1 and len(long_) > 1:
        return False
    if sum(len(t) for t in short) < 3 or any(len(t) < 3 for t in short):
        return False
    for i in range(len(long_) - len(short) + 1):
        if long_[i : i + len(short)] == short:
            return True
    return False


def protocol_npc_name(protocol: Any) -> str:
    """Returns the NPC side of a protocol (speaker for reverse_superior, target otherwise)."""
    if protocol is None:
        return ""
    if bool(getattr(protocol, "is_reverse", False)):
        return str(getattr(protocol, "speaker_name", "") or "").strip()
    return str(getattr(protocol, "target_name", "") or "").strip()


def select_protocol_for_partner(protocols: Optional[Sequence[Any]], partner: str) -> Any:
    """Picks the cached protocol whose NPC side matches `partner`, falling back to the first entry."""
    protos = [p for p in (protocols or ()) if p is not None]
    if not protos:
        return None
    p_low = str(partner or "").strip().lower()
    for p in protos:
        if p_low and protocol_npc_name(p).lower() == p_low:
            return p
    return protos[0]


def _strike_key_day(key: Any) -> Optional[int]:
    head = str(key or "").split(":", 1)[0].strip()
    return int(head) if head.lstrip("-").isdigit() else None


def prune_stale_etiquette_strikes(
    existing: Optional[Mapping[str, Any]],
    staged: Optional[Mapping[str, Any]] = None,
    *,
    current_day: Optional[int] = None,
) -> Dict[str, int]:
    """Merges staged `day:npc` strike counters into existing ones, dropping keys from past days.

    The current day defaults to the newest day found in staged (then existing) keys so callers
    never need an extra DB read. Malformed keys/values are discarded.
    """
    merged: Dict[str, int] = {}
    for src in (existing or {}, staged or {}):
        if not isinstance(src, Mapping):
            continue
        for k, v in src.items():
            if _strike_key_day(k) is None:
                continue
            merged[str(k).strip().lower()] = max(0, _safe_int(v, 0))
    day = current_day
    if day is None:
        staged_days = [d for d in (_strike_key_day(k) for k in (staged or {})) if d is not None]
        all_days = staged_days or [d for d in (_strike_key_day(k) for k in merged) if d is not None]
        day = max(all_days) if all_days else None
    return {k: v for k, v in merged.items() if v > 0 and (day is None or (_strike_key_day(k) or 0) >= day)}


def clear_npc_etiquette_strikes(existing: Optional[Mapping[str, Any]], npc_name: str) -> Dict[str, int]:
    """Returns a copy of strike counters with every entry for `npc_name` removed."""
    npc_low = str(npc_name or "").strip().lower()
    out: Dict[str, int] = {}
    for k, v in (existing or {}).items() if isinstance(existing, Mapping) else ():
        k_low = str(k).strip().lower()
        if npc_low and (k_low == npc_low or k_low.endswith(f":{npc_low}")):
            continue
        out[str(k)] = _safe_int(v, 0)
    return out


def _normalize_gender(raw: Any) -> str:
    g = str(raw or "").strip().lower()
    if any(tok in g for tok in ("non-binary", "nonbinary", "non_binary", "they/them", "agender", "genderfluid", "enby")) or g == "nb":
        return "non_binary"
    if g in ("female", "f", "woman", "girl", "she", "she/her") or "female" in g:
        return "female"
    if g in ("male", "m", "man", "boy", "he", "he/him") or "male" in g:
        return "male"
    return "neutral"


def _extract_basic_info(entity: Any) -> Dict[str, Any]:
    if not isinstance(entity, dict):
        return {}
    bi = entity.get("basic_info")
    if isinstance(bi, dict):
        return bi
    return {}


def _extract_trait_names(entity: Any) -> List[str]:
    if not isinstance(entity, dict):
        return []
    bi = _extract_basic_info(entity)
    raw = (
        entity.get("traits")
        or entity.get("unlocked_traits")
        or bi.get("traits")
        or []
    )
    out: List[str] = []
    if isinstance(raw, str):
        out.extend(x.strip().lower() for x in raw.split(",") if x.strip())
    elif isinstance(raw, (list, tuple)):
        for item in raw:
            if isinstance(item, dict) and item.get("name"):
                out.append(str(item["name"]).strip().lower())
            elif item:
                out.append(str(item).strip().lower())
    return out


def _infer_culture_flavor(
    *,
    faction_name: str = "",
    template: str = "",
    scenario: str = "",
    entity: Optional[Mapping[str, Any]] = None,
    domain: str = "peer",
) -> str:
    ent = entity if isinstance(entity, Mapping) else {}
    bi = _extract_basic_info(ent)
    blob = " ".join([
        str(faction_name or ""),
        str(template or ""),
        str(scenario or ""),
        str(ent.get("folklore_village") or bi.get("folklore_village") or ""),
        str(ent.get("race") or bi.get("race") or ""),
        str(ent.get("role") or bi.get("role") or ""),
        str(ent.get("rank_title") or ""),
    ]).lower()

    if any(k in blob for k in ("bunian", "istana", "sultan", "tengku", "putera", "puteri", "melayu", "kerajaan", "yang di-pertuan", "bendahara")):
        return "bunian_malay"
    if any(k in blob for k in ("kitsune", "myobu", "inari", "shinto", "shrine", "mikoto", "kamisama", "nine-tailed")):
        return "kitsune_shinto"
    if domain == "faction_underworld":
        return "underworld"
    if domain == "sacred_esoteric":
        return "sacred"
    if domain == "academic_civic":
        return "academic"
    if template in ("bureau", "corpo", "small_agency", "union") or "bureau" in blob or "agency" in blob or "corp" in blob:
        return "corporate_modern"
    return "western"


def is_location_inner_enclave(location: str = "", entity: Optional[Mapping[str, Any]] = None) -> bool:
    """Returns True when location is an inner court, palace, shrine, or spirit/ghoul enclave."""
    loc_low = str(location or "").strip().lower()
    if not loc_low:
        return False
    if any(k in loc_low for k in INNER_ENCLAVE_KEYWORDS):
        return True
    if isinstance(entity, Mapping):
        bi = _extract_basic_info(entity)
        home_node = str(entity.get("home_node") or bi.get("home_node") or "").strip().lower()
        village = str(entity.get("folklore_village") or bi.get("folklore_village") or "").strip().lower()
        if home_node and home_node in loc_low:
            return True
        if village and village in loc_low and any(w in loc_low for w in ("village", "sanctuary", "court", "ward", "enclave", "plaza")):
            return True
    return False


def _is_incognito_entity(
    entity: Mapping[str, Any],
    *,
    location: str = "",
    current_minute: Optional[int] = None,
) -> bool:
    bi = _extract_basic_info(entity)
    if bool(entity.get("is_disguised") or bi.get("is_disguised")):
        return True

    in_enclave = is_location_inner_enclave(location, entity)
    is_daytime_w = bool(entity.get("is_daytime_wanderer") or bi.get("is_daytime_wanderer"))
    is_ghoul_w = bool(
        entity.get("is_ghoul_city_wanderer")
        or bi.get("is_ghoul_city_wanderer")
        or str(entity.get("anomalous_npc_tag") or bi.get("anomalous_npc_tag") or "").lower() == "ghoul_city_wanderer"
    )
    if is_ghoul_w and not in_enclave:
        return True
    if is_daytime_w and not in_enclave:
        # Daytime window (06:00-19:00); if minute unknown while flagged daytime wanderer outside enclave, treat incognito
        if current_minute is None:
            return True
        minute_mod = _safe_int(current_minute, 720) % 1440
        if 360 <= minute_mod < 1140:
            return True
    return False


def _match_faction_roster(
    entity_name: str,
    entity_fid: str,
    factions: Optional[Sequence[Mapping[str, Any]]],
    scenario: str,
    *,
    is_player: bool = False,
) -> Optional[Tuple[int, str, str, str, str, int, bool]]:
    """
    Matches entity against factions[*].leadership_roster or explicit joined faction id.
    Returns (tier, domain, title, faction_id, faction_name, rank, is_student_leader) or None.
    """
    if not factions:
        return None
    name_low = str(entity_name or "").strip().lower()
    fid_low = str(entity_fid or "").strip().lower()
    scen_is_school = is_school_scenario(scenario)

    for fac in factions:
        if not isinstance(fac, Mapping):
            continue
        fid = str(fac.get("faction_id") or fac.get("id") or "").strip()
        fname = str(fac.get("name") or "").strip()
        tmpl = str(fac.get("hierarchy_template") or "default").strip().lower()
        domain, _, rank_map = FACTION_TEMPLATE_HIERARCHY_MAP.get(tmpl, FACTION_TEMPLATE_HIERARCHY_MAP["default"])

        # Priority: leadership_roster name match (never match an explicit NPC entry onto a player or vice versa)
        roster = fac.get("leadership_roster") or []
        if isinstance(roster, list) and name_low:
            for entry in roster:
                if not isinstance(entry, Mapping):
                    continue
                if is_player and entry.get("is_player") is False:
                    continue
                if not is_player and entry.get("is_player") is True:
                    continue
                r_name = str(entry.get("name") or "").strip().lower()
                if r_name and _roster_name_matches(r_name, name_low):
                    rank_val = _safe_int(entry.get("rank"), 0) or (4 if entry.get("is_leader") else 2)
                    rank_val = max(1, min(4, rank_val))
                    tier = rank_map.get(rank_val, rank_val)
                    title = str(entry.get("title") or entry.get("role") or fname or "").strip()
                    is_stu_lead = bool(
                        rank_val >= 4 and (tmpl in ("council", "delinquents", "club", "discipline") or (scen_is_school and is_school_club_faction(fac)))
                    )
                    if is_stu_lead and tmpl == "club":
                        tier = 3
                    return (tier, domain, title, fid, fname, rank_val, is_stu_lead)

        # Fallback: direct faction id/name match (when entity carries explicit rank)
        if fid_low and (fid.lower() == fid_low or fname.lower() == fid_low):
            return (0, domain, "", fid, fname, 0, False)

    return None


def _parse_agent_tier(raw_val: Any, role_text: str = "") -> Optional[Tuple[int, str, str]]:
    if raw_val is None or raw_val == "":
        return None
    if isinstance(raw_val, (int, float)) and not isinstance(raw_val, bool):
        t_num = int(raw_val)
        if t_num >= 5:
            return (4, "faction_formal", "Director")
        if t_num == 4:
            return (4, "faction_formal", "Director")
        if t_num == 3:
            return (3, "faction_formal", "Senior Handler")
        if t_num == 2:
            return (2, "faction_formal", "Field Officer")
        if t_num == 1:
            return (1, "faction_formal", "Operative")
        return None

    low = str(raw_val).strip().lower()
    if any(k in low for k in ("director", "s-rank", "s rank", "tier 4", "tier_4", "tier 5", "tier_5")):
        return (4, "faction_formal", role_text or "Director")
    if any(k in low for k in ("senior", "handler", "lead", "tier 3", "tier_3")):
        return (3, "faction_formal", role_text or "Handler")
    if any(k in low for k in ("field", "officer", "tier 2", "tier_2")):
        return (2, "faction_formal", role_text or "Officer")
    return None


def _scan_role_taxonomy(text: str) -> Optional[Tuple[int, str, str, bool]]:
    """
    Scans role/title/description string using false-positive guards, demotion rules,
    and whole-word taxonomy. Returns (tier, domain, title, is_student_leader) or None.
    """
    if not text or not str(text).strip():
        return None
    cleaned = FALSE_POSITIVE_ROLE_RE.sub(" ", str(text))

    for pat, dem_domain, dem_title in DEMOTED_TIER2_PATTERNS:
        m = pat.search(cleaned)
        if m:
            return (2, dem_domain, dem_title, False)

    for tier, domain, pat in ROLE_TAXONOMY_RULES:
        m = pat.search(cleaned)
        if m:
            matched_title = m.group(0).strip().title()
            low_m = matched_title.lower()
            is_stu_lead = low_m in (
                "student council president",
                "council president",
                "gang boss",
                "delinquent boss",
                "delinquent leader",
                "banchou",
                "bancho",
            )
            return (tier, domain, matched_title, is_stu_lead)
    return None


def resolve_social_standing(
    entity: Any,
    *,
    factions: Optional[Sequence[Mapping[str, Any]]] = None,
    scenario: str = "",
    is_player: bool = False,
    location: str = "",
    current_minute: Optional[int] = None,
    origin_mode: str = "",
) -> SocialStanding:
    """
    Deterministically resolves SocialStanding (Tier 0-5 + domain + culture + flags)
    following strict priority:
      1. Explicit structured flags (is_sovereign, is_royal_heir, agent_tier, faction_rank/title, social_rank_tier)
      2. Faction leadership_roster + all 21 FACTION_HIERARCHIES templates
      3. Whole-word role/title/name/description taxonomy with false-positive/demotion guards
      4. roster_tags.derive_age_group fallback
    """
    if isinstance(entity, str):
        ent: Dict[str, Any] = {"name": entity}
    elif isinstance(entity, Mapping):
        ent = dict(entity)
    else:
        ent = {"name": str(entity or "Character")}

    bi = _extract_basic_info(ent)
    name = str(ent.get("name") or bi.get("name") or "Character").strip() or "Character"
    role = str(ent.get("role") or bi.get("role") or ent.get("occupation") or bi.get("occupation") or "").strip()
    rank_title = _sanitize_meta(ent.get("rank_title") or bi.get("rank_title") or "")
    fac_title = _sanitize_meta(ent.get("faction_title") or bi.get("faction_title") or "")
    preferred_address = _sanitize_meta(ent.get("preferred_address") or bi.get("preferred_address") or "")
    race = str(ent.get("race") or bi.get("race") or "").strip().lower()
    char_class = str(ent.get("char_class") or bi.get("char_class") or "").strip()
    grade = str(ent.get("grade") or bi.get("grade") or "").strip()
    srt = str(ent.get("social_role_type") or bi.get("social_role_type") or "").strip()
    gender = _normalize_gender(ent.get("gender") or bi.get("gender") or "")

    raw_fid = str(
        ent.get("joined_faction_id")
        or bi.get("joined_faction_id")
        or ent.get("faction_id")
        or bi.get("faction_id")
        or ent.get("faction")
        or bi.get("faction_affiliation")
        or ent.get("club")
        or bi.get("club")
        or ""
    ).strip()
    raw_frank = _safe_int(ent.get("faction_rank") or bi.get("faction_rank"), 0)

    scen_str = str(scenario or ent.get("scenario") or "").strip()
    is_school = is_school_scenario(scen_str)
    is_fam = bool(ent.get("is_adult_family") or bi.get("is_adult_family"))
    is_sovereign = bool(ent.get("is_sovereign") or bi.get("is_sovereign"))
    is_royal_heir = bool(ent.get("is_royal_heir") or bi.get("is_royal_heir"))
    eff_origin = str(origin_mode or ent.get("origin_mode") or bi.get("origin_mode") or "").strip().lower()
    app_raw = ent.get("appearance")
    app_map = app_raw if isinstance(app_raw, Mapping) else {}
    explicit_age = normalize_age_group(ent.get("age_group") or bi.get("age_group") or app_map.get("age_group"))
    if is_player and eff_origin in ("student", "teen"):
        age_group = AGE_GROUP_TEEN
    elif explicit_age:
        age_group = explicit_age
    elif is_player and eff_origin == "adult":
        age_group = AGE_GROUP_YOUNG_ADULT
    else:
        age_group = str(
            derive_age_group(
                grade=grade,
                role=role,
                social_role_type=srt,
                scen_key=scen_str or "fantasy",
                is_family=is_fam,
                agent_tier=_safe_int(ent.get("agent_tier") or bi.get("agent_tier"), 0),
                is_sovereign=is_sovereign,
                is_royal_heir=is_royal_heir,
            )
        ).strip().lower() or AGE_GROUP_YOUNG_ADULT

    is_feral_sov = bool(
        is_sovereign
        and (
            race == "kitsune:myobu_fox"
            or str(ent.get("initial_form") or "").lower() == "kitsune:myobu_fox"
            or "myobu" in race
            or "fox" in role.lower()
        )
    )

    trait_names = _extract_trait_names(ent)
    persona_blob = " ".join([
        " ".join(trait_names),
        str(ent.get("personality_summary") or ent.get("personality") or bi.get("personality") or ""),
        str(ent.get("demeanor") or bi.get("demeanor") or ""),
        str(ent.get("description") or bi.get("description") or ""),
    ]).lower()
    is_humble = any(kw in persona_blob for kw in HUMBLE_OR_ECCENTRIC_KEYWORDS)
    is_incognito = False if is_player and not bool(ent.get("is_disguised") or bi.get("is_disguised")) else _is_incognito_entity(
        ent, location=location, current_minute=current_minute
    )

    tier = 1
    domain = "peer"
    title = fac_title or rank_title or role
    faction_id = raw_fid
    faction_name = str(ent.get("faction_name") or bi.get("faction_name") or raw_fid or "").strip()
    faction_rank = raw_frank
    template_matched = ""
    is_student_leader = False
    is_noble_player = False

    # Check faction match first for faction metadata + template mapping
    fac_match = _match_faction_roster(name, raw_fid, factions, scen_str, is_player=is_player)
    if fac_match:
        m_tier, m_domain, m_title, m_fid, m_fname, m_rank, m_stu = fac_match
        if m_fid:
            faction_id = m_fid
        if m_fname:
            faction_name = m_fname
        if m_rank > faction_rank:
            faction_rank = m_rank
        for fac in (factions or ()):
            if isinstance(fac, Mapping) and str(fac.get("faction_id") or fac.get("id") or "") == faction_id:
                template_matched = str(fac.get("hierarchy_template") or "").strip().lower()
                break
        if m_tier > 0:
            tier = m_tier
            domain = m_domain
            title = title or m_title
            is_student_leader = is_student_leader or m_stu

    # Priority 1: Explicit structured flags
    explicit_tier_raw = ent.get("social_rank_tier") if ent.get("social_rank_tier") is not None else bi.get("social_rank_tier")
    if is_sovereign:
        tier = 5
        domain = "royal_court"
        title = title or "Sovereign"
    elif is_royal_heir:
        tier = max(tier, 4)
        domain = "royal_court"
        title = title or "Royal Heir"
    elif explicit_tier_raw is not None and str(explicit_tier_raw).strip() != "":
        try:
            parsed_exp = max(0, min(5, int(explicit_tier_raw)))
            tier = parsed_exp
            explicit_dom = str(ent.get("social_domain") or bi.get("social_domain") or "").strip()
            if explicit_dom:
                domain = explicit_dom
            elif parsed_exp >= 4 and "royal" in (role + " " + title).lower():
                domain = "royal_court"
            elif parsed_exp >= 2:
                domain = domain if domain != "peer" else "faction_formal"
        except (TypeError, ValueError):
            pass

    if not is_sovereign and not is_royal_heir:
        # Agent tier (only upgrade if not already a higher Priority-1 flag)
        ag_parsed = _parse_agent_tier(ent.get("agent_tier") or bi.get("agent_tier"), role_text=role)
        if ag_parsed:
            ag_t, ag_d, ag_title = ag_parsed
            if ag_t > tier:
                tier = ag_t
                domain = ag_d
                title = title or ag_title

        # Explicit faction_rank + template mapping
        if faction_rank > 0 and factions and not (fac_match and fac_match[0] > 0):
            tmpl_key = template_matched or "default"
            for fac in factions:
                if isinstance(fac, Mapping):
                    fid_c = str(fac.get("faction_id") or fac.get("id") or "").lower()
                    fnm_c = str(fac.get("name") or "").lower()
                    if faction_id and faction_id.lower() in (fid_c, fnm_c):
                        tmpl_key = str(fac.get("hierarchy_template") or "default").strip().lower()
                        faction_id = str(fac.get("faction_id") or fac.get("id") or faction_id)
                        faction_name = str(fac.get("name") or faction_name)
                        template_matched = tmpl_key
                        break
            f_dom, _, f_rmap = FACTION_TEMPLATE_HIERARCHY_MAP.get(tmpl_key, FACTION_TEMPLATE_HIERARCHY_MAP["default"])
            mapped_t = f_rmap.get(max(1, min(4, faction_rank)), 1)
            if mapped_t > tier or (domain == "peer" and mapped_t == tier):
                tier = mapped_t
                domain = f_dom
            if faction_rank >= 4 and (tmpl_key in ("council", "delinquents", "club", "discipline") or (is_school and is_school_club_faction({"hierarchy_template": tmpl_key, "name": faction_name}))):
                is_student_leader = True
                tier = max(tier, 3)

    # Player class check for unambiguous noble/royal classes
    if is_player and char_class and NOBLE_PLAYER_CLASS_PATTERNS.search(char_class):
        is_noble_player = True
        low_cc = char_class.lower()
        cc_tier = 4 if any(w in low_cc for w in ("prince", "princess", "sovereign", "monarch", "duke", "duchess", "royal")) else 3
        if cc_tier >= tier:
            tier = cc_tier
            domain = "royal_court"
        title = title or char_class

    # Priority 3: Whole-word role / title / name / description taxonomy
    if not is_sovereign and not is_royal_heir:
        structured_probe = " | ".join(p for p in (fac_title, rank_title, role, char_class, name) if p)
        tax_res = _scan_role_taxonomy(structured_probe)
        if tax_res is None:
            desc_probe = str(ent.get("description") or bi.get("description") or "")[:240]
            if desc_probe:
                tax_res = _scan_role_taxonomy(desc_probe)
        if tax_res:
            tx_tier, tx_domain, tx_title, tx_stu_lead = tax_res
            if tx_tier > tier or (domain == "peer" and tx_tier == tier):
                tier = tx_tier
                domain = tx_domain
                title = title or tx_title
            if tx_stu_lead:
                is_student_leader = True

    # Priority 4: explicit school faculty/staff & teen student context (never promote non-faculty adult civilians)
    if tier <= 1 and domain == "peer":
        is_explicit_faculty = bool(
            not is_player
            and (
                grade.lower() == "faculty"
                or srt.lower() in ("faculty", "faculty_staff")
                or _FACULTY_CIVIC_FALLBACK_RE.search(f"{role} {fac_title} {rank_title}")
            )
        )
        if is_school and is_adult_age_group(age_group) and is_explicit_faculty:
            tier = 3
            domain = "academic_civic"
            title = title or role or "Faculty"
        elif is_school and is_student_age_group(age_group):
            tier = 1
            domain = "academic_civic"
        elif faction_rank >= 3:
            tier = faction_rank
            domain = "faction_formal"

    # Special case: explicit delinquent/student council club string without loaded faction table
    if not is_student_leader and is_school and is_student_age_group(age_group):
        probe_low = (role + " " + fac_title + " " + rank_title).lower()
        if ("student council president" in probe_low) or ("council president" in probe_low):
            is_student_leader = True
            domain = "academic_civic"
            tier = max(tier, 3)
            title = title or "President"
        elif ("gang boss" in probe_low) or ("delinquent boss" in probe_low) or ("banchou" in probe_low):
            is_student_leader = True
            domain = "faction_underworld"
            tier = max(tier, 3)
            title = title or "Boss"

    # Normalize kitsune myobu sovereign even if passed via race/title without explicit is_sovereign flag
    if race == "kitsune:myobu_fox" and tier >= 4:
        is_sovereign = True
        is_feral_sov = True
        tier = 5
        domain = "royal_court"

    culture_flavor = _infer_culture_flavor(
        faction_name=faction_name,
        template=template_matched,
        scenario=scen_str,
        entity=ent,
        domain=domain,
    )
    if culture_flavor == "bunian_malay" and template_matched == "spirit_court":
        domain = "royal_court"

    return SocialStanding(
        name=name,
        authority_tier=max(0, min(5, int(tier))),
        domain=domain,
        title=title or role or "",
        culture_flavor=culture_flavor,
        gender=gender,
        faction_id=faction_id,
        faction_name=faction_name,
        faction_rank=faction_rank,
        age_group=age_group,
        preferred_address=preferred_address,
        is_sovereign=is_sovereign,
        is_royal_heir=is_royal_heir,
        is_feral_sovereign=is_feral_sov,
        is_incognito=is_incognito,
        is_humble_or_eccentric=is_humble,
        is_student_leader=is_student_leader,
        is_noble_player=is_noble_player,
    )


def _format_address_token(tmpl: str, standing: SocialStanding) -> str:
    parts = [p for p in standing.name.split() if p]
    first = parts[0] if parts else standing.name
    surname = parts[-1] if len(parts) > 1 else first
    title_clean = standing.title.strip() or "Superior"
    out = (
        tmpl.replace("{name}", first)
        .replace("{full_name}", standing.name)
        .replace("{surname}", surname)
        .replace("{title}", title_clean)
    )
    return re.sub(r"\s{2,}", " ", out).strip()


def _select_address_forms(
    standing: SocialStanding,
    *,
    language: str = "en",
    mode: str = "peer_casual",
) -> List[str]:
    lang = str(language or "en").strip().lower().split("-")[0]
    if lang not in HONORIFIC_TABLE:
        lang = "en"

    # Special cultural overrides (kitsune_shinto / bunian_malay)
    if standing.domain == "royal_court" and standing.authority_tier >= 4:
        if standing.culture_flavor == "kitsune_shinto":
            if lang == "en":
                if standing.gender == "female":
                    raw_forms = ["Lady {name}", "{name}-sama", "Your Eminence"]
                elif standing.gender == "male":
                    raw_forms = ["Lord {name}", "{name}-sama", "Your Eminence"]
                else:
                    raw_forms = ["Sovereign {name}", "{name}-sama", "Your Eminence"]
                forms = [_format_address_token(f, standing) for f in raw_forms]
                if standing.preferred_address and standing.preferred_address not in forms:
                    forms.insert(0, standing.preferred_address)
                return forms
            if lang == "ms":
                forms = ["Tuanku", "Yang Mulia", f"{standing.name.split()[0]}-sama"]
                if standing.preferred_address and standing.preferred_address not in forms:
                    forms.insert(0, standing.preferred_address)
                return forms
        elif standing.culture_flavor == "bunian_malay":
            if lang == "ms":
                forms = ["Tuanku", "Yang Mulia", "patik (self)"]
                if standing.preferred_address and standing.preferred_address not in forms:
                    forms.insert(0, standing.preferred_address)
                return forms
            if lang == "en":
                forms = ["Your Majesty", "Tuanku", "Your Sovereign"] if standing.authority_tier >= 5 else ["Your Highness", "Yang Mulia", "Tengku"]
                if standing.preferred_address and standing.preferred_address not in forms:
                    forms.insert(0, standing.preferred_address)
                return forms

    # Student leader light in-domain titles
    if standing.is_student_leader:
        if standing.domain == "academic_civic":
            stu_map = {
                "en": ["President"],
                "ms": ["Presiden"],
                "pl": ["Osobo Przewodnicząca"] if standing.gender == "non_binary" else (["Przewodnicząca"] if standing.gender == "female" else ["Przewodniczący"]),
                "zh": ["会长"],
                "de": ["Vorsitzende(r)", "Präsident"] if standing.gender in ("male", "neutral") else (["Vorsitzende", "Präsidentin"] if standing.gender == "female" else ["Vorsitz"]),
            }
            return stu_map.get(lang, ["President"])
        if standing.domain == "faction_underworld":
            stu_uw_map = {
                "en": ["Boss"],
                "ms": ["Bos"],
                "pl": ["Szefowo"] if standing.gender == "female" else (["Szefostwo"] if standing.gender == "non_binary" else ["Szefie"]),
                "zh": ["老大"],
                "de": ["Chefin"] if standing.gender == "female" else (["Boss"] if standing.gender == "non_binary" else ["Chef"]),
            }
            return stu_uw_map.get(lang, ["Boss"])

    lang_tbl = HONORIFIC_TABLE.get(lang, HONORIFIC_TABLE["en"])
    dom_tbl = lang_tbl.get(standing.domain) or lang_tbl.get("faction_formal") or {}
    if not dom_tbl:
        dom_tbl = HONORIFIC_TABLE["en"]["faction_formal"]

    t_bucket = standing.authority_tier
    if t_bucket not in dom_tbl:
        available_tiers = sorted(dom_tbl.keys())
        t_bucket = min(available_tiers, key=lambda k: abs(k - standing.authority_tier)) if available_tiers else 3

    gender_tbl = dom_tbl.get(t_bucket) or {}
    g_key = standing.gender if standing.gender in ("male", "female", "non_binary", "neutral") else "neutral"
    raw_list = list(gender_tbl.get(g_key) or gender_tbl.get("neutral") or [])

    if lang == "zh" and standing.domain == "faction_formal" and standing.authority_tier >= 4 and standing.culture_flavor != "corporate_modern":
        raw_list = ["大人", "阁下", "首领"]

    if mode == "rival_parley":
        # Strip subservient honorifics in rival parley
        raw_list = [r for r in raw_list if r.lower() not in ("boss", "my liege", "sire", "patik (self)", "szefie", "szefowo", "chef", "chefin", "老大")]
        if not raw_list:
            raw_list = ["{title} {surname}"] if standing.title else ["{full_name}"]

    formatted = [_format_address_token(r, standing) for r in raw_list if r]
    # Deduplicate while preserving order
    seen: set[str] = set()
    final_forms: List[str] = []
    if standing.preferred_address:
        pa_low = standing.preferred_address.lower()
        seen.add(pa_low)
        final_forms.append(standing.preferred_address)
    for item in formatted:
        if item and item.lower() not in seen:
            seen.add(item.lower())
            final_forms.append(item)
    return final_forms or ([standing.title] if standing.title else [standing.name])


def _are_factions_rival(
    f_id_a: str,
    f_id_b: str,
    factions: Optional[Sequence[Mapping[str, Any]]],
) -> bool:
    if not f_id_a or not f_id_b or f_id_a.lower() == f_id_b.lower() or not factions:
        return False
    a_low = f_id_a.strip().lower()
    b_low = f_id_b.strip().lower()
    for fac in factions:
        if not isinstance(fac, Mapping):
            continue
        fid = str(fac.get("faction_id") or fac.get("id") or "").strip().lower()
        rivals = {str(r).strip().lower() for r in (fac.get("rival_faction_ids") or []) if r}
        if fid == a_low and b_low in rivals:
            return True
        if fid == b_low and a_low in rivals:
            return True
    return False


def _is_immediate_family(
    speaker_name: str,
    target_name: str,
    *,
    relationship: Optional[Mapping[str, Any]] = None,
    social_ties: Optional[Sequence[Mapping[str, Any]]] = None,
) -> bool:
    if isinstance(relationship, Mapping):
        for k in ("relation_type", "relationship_type", "family_role", "kinship", "role"):
            val = str(relationship.get(k) or "").strip().lower()
            if val in IMMEDIATE_FAMILY_ROLES:
                return True
        if relationship.get("is_family") or relationship.get("is_immediate_family"):
            return True

    sp_low = speaker_name.strip().lower()
    tg_low = target_name.strip().lower()
    for tie in (social_ties or ()):
        if not isinstance(tie, Mapping):
            continue
        a = str(tie.get("npc_a") or tie.get("source") or tie.get("from_name") or "").strip().lower()
        b = str(tie.get("npc_b") or tie.get("target") or tie.get("to_name") or "").strip().lower()
        t_type = str(tie.get("tie_type") or tie.get("relation_type") or tie.get("relationship") or "").strip().lower()
        if ((a == sp_low and b == tg_low) or (a == tg_low and b == sp_low)) and (
            t_type in IMMEDIATE_FAMILY_ROLES or any(fam in t_type for fam in IMMEDIATE_FAMILY_ROLES)
        ):
            return True
    return False


def _is_in_target_territory(
    location: str,
    target_standing: SocialStanding,
    factions: Optional[Sequence[Mapping[str, Any]]],
) -> bool:
    loc_low = str(location or "").strip().lower()
    if not loc_low:
        return False
    if target_standing.domain == "royal_court" and any(k in loc_low for k in ("throne", "palace", "istana", "royal", "court", "castle", "keep")):
        return True
    if target_standing.faction_name and target_standing.faction_name.lower() in loc_low:
        return True
    for fac in (factions or ()):
        if not isinstance(fac, Mapping):
            continue
        fid = str(fac.get("faction_id") or fac.get("id") or "")
        if target_standing.faction_id and fid.lower() == target_standing.faction_id.lower():
            hq = str(fac.get("hq_location") or fac.get("territory") or fac.get("home_zone") or "").strip().lower()
            if hq and (hq in loc_low or loc_low in hq):
                return True
    return False


def _style_note_for_protocol(narrative_style: str, mode: str, target_name: str, address_forms: List[str]) -> str:
    st = str(narrative_style or "").strip().lower()
    if st not in _SUPPORTED_NARRATIVE_STYLES or mode in ("peer_casual", "hostile_none", "family_exempt", "relaxed_private"):
        return ""
    primary = address_forms[0] if address_forms else target_name
    if st == "brainrot":
        return (
            f"Keep the narrator's energetic brainrot style intact in narration, "
            f"while contrasting it humorously with respectful spoken titles ({primary}) inside quoted speech."
        )
    if st == "noir":
        return f"Keep cynical noir narration voice intact while enforcing sharp, measured spoken honorifics ({primary}) inside quotes."
    if st == "witty":
        return f"Keep dry witty narration voice intact while preserving proper spoken honorifics ({primary}) inside quotes."
    if st == "shakespearean":
        return f"Blend rich theatrical diction naturally with formal spoken court address ({primary})."
    return ""


def _build_forbidden_forms(
    mode: str,
    target_standing: SocialStanding,
    language: str,
) -> List[str]:
    lang = str(language or "en").strip().lower().split("-")[0]
    first = (target_standing.name.split() or [target_standing.name])[0]
    if mode == "incognito_suppressed":
        return ["Your Majesty", "Your Highness", "Tuanku", "Yang Mulia", "陛下", "殿下", "Wasza Wysokość", "Eure Majestät"]
    if mode == "rival_parley":
        return ["Boss", "My Liege", "Sire", "Your Majesty", "patik", "Szefie", "Chef", "老大"]
    if mode == "diplomatic_equal":
        return ["My Liege", "patik", "Boss", "groveling"]

    base = ["dude", "bro", "bestie", "bruh", "pal"]
    if lang == "de":
        base.extend(["du", "dich", "dir", "dein", "Digga", "Alter"])
    elif lang == "pl":
        base.extend(["ty", "ci", "ciebie", "ziomek", "stary"])
    elif lang == "ms":
        base.extend(["kau", "aku", "awak", "lu", "gua"])
    elif lang == "zh":
        base.extend(["你", "哥们", "老兄", "喂"])

    if target_standing.authority_tier >= 4 and target_standing.domain == "royal_court" and mode in ("royal_court", "courteous_outsider"):
        if first and first.lower() not in ("king", "queen", "prince", "princess", "lord", "lady"):
            base.append(f"bare '{first}' in speech")
    return base


_AGE_STAGE_INDEX: Dict[str, int] = {
    "child": 0,
    "teen": 1,
    "young_adult": 2,
    "adult": 3,
    "middle_aged": 4,
    "elder": 5,
}
_CAMPUS_GRADE_INDEX: Dict[str, int] = {
    "freshman": 1,
    "sophomore": 2,
    "junior": 3,
    "senior": 4,
}


def _extract_campus_grade_index(entity: Any) -> int:
    if not isinstance(entity, Mapping):
        return 0
    bi = _extract_basic_info(entity)
    g_raw = str(entity.get("grade") or entity.get("student_grade") or bi.get("grade") or bi.get("student_grade") or "").strip().lower()
    for tok, idx in _CAMPUS_GRADE_INDEX.items():
        if tok in g_raw:
            return idx
    return 0


def _compute_formality_level(
    base_pressure: int,
    *,
    is_public: bool,
    affinity: int,
    track: str,
    speaker_traits: Sequence[str],
    target_traits: Sequence[str],
    is_royal_court: bool = False,
    is_humble: bool = False,
    is_tier5_public_court: bool = False,
) -> int:
    """Computes effective 4-step formality level (0=casual, 1=warm_familiar, 2=polite_formal, 3=strict_formal)."""
    lvl = max(0, min(3, int(base_pressure)))
    if is_public and base_pressure >= 1:
        lvl = min(3, lvl + 1)
    if is_humble and not is_tier5_public_court:
        lvl -= 1

    sp_set = {str(t).strip().lower() for t in (speaker_traits or ()) if t}
    tg_set = {str(t).strip().lower() for t in (target_traits or ()) if t}
    if sp_set & FORMAL_SPEAKER_TRAITS:
        lvl += 1
    if sp_set & INFORMAL_SPEAKER_TRAITS:
        lvl -= 1
    if tg_set & RELAXED_TARGET_TRAITS:
        lvl -= 1

    track_low = str(track or "platonic").strip().lower()
    if not is_tier5_public_court:
        if affinity >= 180 or track_low == "romantic":
            lvl -= 1 if is_public else 2
        elif affinity >= 100:
            lvl -= 1

    if is_public and (is_royal_court or (tg_set & STRICT_TARGET_TRAITS)) and base_pressure >= 2:
        lvl = max(2, lvl)
    return max(0, min(3, lvl))


def _select_age_address_forms(
    standing: SocialStanding,
    *,
    language: str = "en",
    bucket: int = 1,
    domain: str = "age_seniority",
) -> List[str]:
    lang = str(language or "en").strip().lower().split("-")[0]
    if lang not in HONORIFIC_TABLE:
        lang = "en"
    dom_tbl = HONORIFIC_TABLE[lang].get(domain) or HONORIFIC_TABLE["en"].get(domain) or {}
    t_bucket = bucket if bucket in dom_tbl else (max(dom_tbl.keys()) if dom_tbl else 1)
    gender_tbl = dom_tbl.get(t_bucket) or {}
    g_key = standing.gender if standing.gender in ("male", "female", "non_binary", "neutral") else "neutral"
    raw_list = list(gender_tbl.get(g_key) or gender_tbl.get("neutral") or [])
    return [_format_address_token(r, standing) for r in raw_list if r] or [standing.name]


def resolve_deference_protocol(
    speaker: Any,
    target: Any,
    *,
    session: Optional[Mapping[str, Any]] = None,
    factions: Optional[Sequence[Mapping[str, Any]]] = None,
    relationship: Optional[Mapping[str, Any]] = None,
    social_ties: Optional[Sequence[Mapping[str, Any]]] = None,
    bystanders: Optional[Sequence[Any]] = None,
    location: str = "",
    is_private: bool = False,
    is_hostile: bool = False,
    language: str = "en",
    narrative_style: str = "",
    is_speaker_player: bool = False,
    is_target_player: bool = False,
) -> DeferenceProtocol:
    """
    Resolves pairwise DeferenceProtocol in strict precedence order:
      hostile_none -> incognito_suppressed -> family_exempt -> rival_parley ->
      diplomatic_equal -> relaxed_private -> upward (royal_court / faction_subordinate /
      academic_civic / courteous_outsider) -> reverse_superior -> peer_casual.
    """
    sess = session if isinstance(session, Mapping) else {}
    scen = str(sess.get("scenario") or "")
    loc = str(location or sess.get("current_location") or "")
    cur_min = sess.get("current_minute")
    lang = str(language or sess.get("language") or "en").strip().lower().split("-")[0]
    style = str(narrative_style or sess.get("narrative_style") or "")

    eff_origin = str(sess.get("origin_mode") or "").strip().lower()
    sp_stand = resolve_social_standing(
        speaker, factions=factions, scenario=scen, is_player=is_speaker_player, location=loc, current_minute=cur_min,
        origin_mode=eff_origin if is_speaker_player else "",
    )
    tg_stand = resolve_social_standing(
        target, factions=factions, scenario=scen, is_player=is_target_player, location=loc, current_minute=cur_min,
        origin_mode=eff_origin if is_target_player else "",
    )

    rel = relationship if isinstance(relationship, Mapping) else {}
    aff = _safe_int(rel.get("affinity") or rel.get("relationship_score") or (target.get("relationship_score") if isinstance(target, Mapping) else 0), 0)
    track = str(rel.get("track") or (target.get("track") if isinstance(target, Mapping) else "") or "platonic").strip().lower()
    rel_status = str(rel.get("status") or "").strip().lower()

    # Intimacy / combat / privacy checks
    active_combat = bool(is_hostile)
    if not active_combat and sess:
        for e in (sess.get("nearby_enemies") or ()):
            e_nm = str(e.get("name") if isinstance(e, Mapping) else e).strip().lower()
            e_hp = _safe_int(e.get("hp", 1), 0) if isinstance(e, Mapping) else 1
            if e_nm and e_hp > 0 and (e_nm == tg_stand.name.lower() or e_nm == sp_stand.name.lower()):
                active_combat = True
                break

    has_bystanders = bool([b for b in (bystanders or ()) if b and str(b.get("name") if isinstance(b, Mapping) else b).strip().lower() not in (sp_stand.name.lower(), tg_stand.name.lower())])
    is_actually_private = bool(is_private and not has_bystanders)

    in_active_intimacy = False
    phys = sess.get("_physical_state") or sess.get("physical_state")
    if isinstance(phys, Mapping):
        ic = str(phys.get("intimate_contact") or "").strip().lower()
        if ic and ic not in ("none", "idle", ""):
            in_active_intimacy = True

    sp_traits = _extract_trait_names(speaker)
    tg_traits = _extract_trait_names(target)
    has_rebel_trait = any(tr in REBELLIOUS_TRAIT_KEYWORDS or any(rk in tr for rk in REBELLIOUS_TRAIT_KEYWORDS) for tr in sp_traits)
    is_public_room = not is_actually_private
    sp_age_idx = _AGE_STAGE_INDEX.get(normalize_age_group(sp_stand.age_group), 2)
    tg_age_idx = _AGE_STAGE_INDEX.get(normalize_age_group(tg_stand.age_group), 2)
    sp_grade_idx = _extract_campus_grade_index(speaker)
    tg_grade_idx = _extract_campus_grade_index(target)

    def _finish(
        mode: str,
        *,
        suppress_banter: bool,
        strictness: int,
        is_rev: bool = False,
        in_terr: bool = False,
        formality_level: Optional[int] = None,
        address_override: Optional[List[str]] = None,
        pronoun_domain: Optional[str] = None,
    ) -> DeferenceProtocol:
        if tg_stand.is_humble_or_eccentric and mode not in ("hostile_none", "incognito_suppressed"):
            strictness = 0
        if formality_level is None:
            if mode in ("peer_casual", "hostile_none", "family_exempt", "incognito_suppressed"):
                eff_formality = 0
            elif mode == "relaxed_private":
                eff_formality = 1
            else:
                base_p = 3 if strictness >= 3 else (2 if (strictness >= 2 or suppress_banter) else 1)
                eff_formality = _compute_formality_level(
                    base_p,
                    is_public=is_public_room,
                    affinity=aff,
                    track=track,
                    speaker_traits=sp_traits,
                    target_traits=tg_traits,
                    is_royal_court=(mode == "royal_court"),
                    is_humble=tg_stand.is_humble_or_eccentric,
                    is_tier5_public_court=(mode == "royal_court" and tg_stand.authority_tier >= 5 and is_public_room),
                )
        else:
            eff_formality = max(0, min(3, int(formality_level)))
        if address_override is not None:
            addrs = list(address_override)
        elif mode in ("peer_casual", "hostile_none", "family_exempt", "relaxed_private", "incognito_suppressed"):
            addrs = []
        else:
            addrs = _select_address_forms(tg_stand, language=lang, mode=mode)
        forbid = [] if mode in ("peer_casual", "hostile_none", "family_exempt", "relaxed_private", "campus_senior") else _build_forbidden_forms(mode, tg_stand, lang)
        p_rule = ""
        eff_p_dom = pronoun_domain or tg_stand.domain
        if suppress_banter and lang in FORMAL_SPOKEN_PRONOUN_RULES:
            p_rule = FORMAL_SPOKEN_PRONOUN_RULES[lang].get(eff_p_dom, FORMAL_SPOKEN_PRONOUN_RULES[lang].get("faction_formal", ""))
        rebel = bool(has_rebel_trait and mode in ("royal_court", "faction_subordinate", "courteous_outsider", "academic_civic", "age_seniority"))
        s_note = _style_note_for_protocol(style, mode, tg_stand.name, addrs)
        return DeferenceProtocol(
            mode=mode,
            speaker_name=sp_stand.name,
            target_name=tg_stand.name,
            speaker_standing=sp_stand,
            target_standing=tg_stand,
            address_forms=addrs,
            forbidden_forms=forbid,
            formal_pronoun_rule=p_rule,
            suppress_casual_banter=suppress_banter,
            etiquette_strictness=strictness,
            rebel_friction=rebel,
            in_territory_bonus=in_terr,
            is_reverse=is_rev,
            style_note=s_note,
            language=lang,
            formality_level=eff_formality,
        )

    # 1. Hostile / Combat / Severe Antagonism
    if active_combat or aff <= -50 or "hostile" in rel_status or "enemy" in rel_status:
        return _finish("hostile_none", suppress_banter=False, strictness=0)

    # 2. Incognito / Glamour / Daytime Wanderer suppression
    if tg_stand.is_incognito:
        return _finish("incognito_suppressed", suppress_banter=False, strictness=0)

    # 3. Family Exempt (strictly in private with no non-family bystanders)
    if is_actually_private and _is_immediate_family(sp_stand.name, tg_stand.name, relationship=rel, social_ties=social_ties):
        return _finish("family_exempt", suppress_banter=False, strictness=0)

    # 4. Rival Parley (non-combat high-rank rival faction leaders)
    if _are_factions_rival(sp_stand.faction_id, tg_stand.faction_id, factions) and tg_stand.authority_tier >= 3:
        return _finish("rival_parley", suppress_banter=True, strictness=1)

    same_faction = bool(sp_stand.faction_id and tg_stand.faction_id and sp_stand.faction_id.lower() == tg_stand.faction_id.lower())

    # 5. Diplomatic Equal (Tier 3+ peers within +/-1 tier, not same-faction subordinate)
    if (
        sp_stand.authority_tier >= 3
        and tg_stand.authority_tier >= 3
        and abs(sp_stand.authority_tier - tg_stand.authority_tier) <= 1
        and not (same_faction and tg_stand.faction_rank > sp_stand.faction_rank)
        and not (tg_stand.authority_tier >= 5 and sp_stand.authority_tier < 5)
        and not (sp_stand.authority_tier >= 5 and tg_stand.authority_tier < 5)
    ):
        return _finish("diplomatic_equal", suppress_banter=True, strictness=1)

    # 6. Relaxed Private (strictly 1-on-1 in private + close affinity/romance/intimacy; snaps back immediately with bystanders)
    if is_actually_private and (aff >= 70 or track == "romantic" or in_active_intimacy):
        return _finish("relaxed_private", suppress_banter=False, strictness=0)

    in_terr = _is_in_target_territory(loc, tg_stand, factions)

    # 7. Reverse Superior (subordinate or lower-tier NPC speaking to Rank 3-4 or noble/royal Player)
    if (
        is_target_player
        and (tg_stand.faction_rank >= 3 or tg_stand.is_noble_player or tg_stand.authority_tier >= 3)
        and sp_stand.authority_tier < tg_stand.authority_tier
        and (same_faction or sp_stand.authority_tier <= 2)
    ):
        return _finish("reverse_superior", suppress_banter=True, strictness=0, is_rev=True, in_terr=in_terr)

    # 8. Upward Deference
    # 8a. Royal Court universal (Tier 5 sovereigns & Tier 4 royals)
    if tg_stand.domain == "royal_court" and tg_stand.authority_tier >= 4 and not (sp_stand.is_sovereign and not tg_stand.is_sovereign):
        strict = 3 if tg_stand.authority_tier >= 5 else 2
        return _finish("royal_court", suppress_banter=True, strictness=strict, in_terr=in_terr)

    # 8b. Same-Faction Superior (including Student Council President / Gang Boss to own members)
    if same_faction and (tg_stand.faction_rank > sp_stand.faction_rank or tg_stand.authority_tier > sp_stand.authority_tier):
        if tg_stand.is_student_leader:
            return _finish("faction_subordinate", suppress_banter=False, strictness=1)
        return _finish("faction_subordinate", suppress_banter=True, strictness=2 if tg_stand.authority_tier >= 3 else 1)

    # Guard: Student Council President / Gang Boss vs non-member teen peers -> casual peer!
    if tg_stand.is_student_leader and is_student_age_group(sp_stand.age_group) and not same_faction and not is_target_player:
        return _finish("peer_casual", suppress_banter=False, strictness=0)

    # 8c. Academic Civic (teen student -> adult faculty/principal)
    if tg_stand.domain == "academic_civic" and is_adult_age_group(tg_stand.age_group) and is_student_age_group(sp_stand.age_group) and not tg_stand.is_student_leader:
        return _finish("academic_civic", suppress_banter=True, strictness=1)

    # 8d. Courteous Outsider (Tier 4 Faction Head / High Noble / Sacred Leader, or Tier 3 inside HQ/territory)
    if (tg_stand.authority_tier >= 4 and tg_stand.authority_tier > sp_stand.authority_tier) or (
        tg_stand.authority_tier == 3 and in_terr and sp_stand.authority_tier < 3 and not tg_stand.is_student_leader
    ):
        return _finish("courteous_outsider", suppress_banter=True, strictness=2 if in_terr else 1, in_terr=in_terr)

    # 8e. Two-way Age Seniority (younger speaker -> older target across life stages)
    age_gap = tg_age_idx - sp_age_idx
    if age_gap >= 1 and tg_age_idx >= 2 and not tg_stand.is_student_leader:
        is_target_elder = normalize_age_group(tg_stand.age_group) == "elder"
        base_p = 2 if (age_gap >= 2 or is_target_elder) else 1
        eff_lvl = _compute_formality_level(
            base_p,
            is_public=is_public_room,
            affinity=aff,
            track=track,
            speaker_traits=sp_traits,
            target_traits=tg_traits,
            is_royal_court=False,
            is_humble=tg_stand.is_humble_or_eccentric,
            is_tier5_public_court=False,
        )
        # Rebellious/blunt younger NPCs talking to older civilians skip stiff honorifics unless target is Tier 3+ authority
        if is_target_player and tg_stand.authority_tier < 3 and ({str(t).strip().lower() for t in sp_traits} & {"delinquent", "blunt"}):
            eff_lvl = min(eff_lvl, 1)
        if eff_lvl >= 1:
            bucket = 3 if is_target_elder else (2 if age_gap >= 2 else 1)
            age_addrs = _select_age_address_forms(tg_stand, language=lang, bucket=bucket, domain="age_seniority")
            target_is_relaxed = bool({str(t).strip().lower() for t in tg_traits} & RELAXED_TARGET_TRAITS) or tg_stand.is_humble_or_eccentric
            strict_age = 0 if (is_target_player or eff_lvl < 2 or target_is_relaxed) else (2 if is_target_elder else 1)
            return _finish(
                "age_seniority",
                suppress_banter=(eff_lvl >= 2),
                strictness=strict_age,
                is_rev=is_target_player,
                in_terr=in_terr,
                formality_level=eff_lvl,
                address_override=age_addrs,
                pronoun_domain="age_seniority",
            )

    # 8f. Light Campus Upperclassman Tier (Freshman < Sophomore < Junior < Senior within teen)
    if (
        is_school_scenario(scen)
        and normalize_age_group(sp_stand.age_group) == AGE_GROUP_TEEN
        and normalize_age_group(tg_stand.age_group) == AGE_GROUP_TEEN
        and tg_grade_idx > sp_grade_idx > 0
    ):
        sp_set = {str(t).strip().lower() for t in sp_traits}
        tg_set = {str(t).strip().lower() for t in tg_traits}
        relax_campus = aff >= 50 or bool((sp_set | tg_set) & {"playful", "delinquent", "easygoing"})
        if not relax_campus:
            campus_addrs = _select_age_address_forms(tg_stand, language=lang, bucket=1, domain="campus_senior")
            return _finish(
                "campus_senior",
                suppress_banter=False,
                strictness=0,
                is_rev=is_target_player,
                formality_level=1,
                address_override=campus_addrs,
                pronoun_domain="campus_senior",
            )

    # 9. Default Peer Casual
    return _finish("peer_casual", suppress_banter=False, strictness=0)


def _guess_private_scene(location: str, bystanders: Sequence[Any]) -> bool:
    if bystanders:
        return False
    loc_low = str(location or "").strip().lower()
    if any(k in loc_low for k in ("bedroom", "quarters", "suite", "apartment", "study", "office", "cabin", "booth", "chamber", "home")):
        return True
    if any(k in loc_low for k in ("plaza", "street", "market", "hall", "court", "throne", "cafeteria", "courtyard", "arena", "tavern")):
        return False
    # 1-on-1 scene with zero bystanders in non-public room counts as private
    return True


def resolve_room_hierarchy(
    session: Optional[Mapping[str, Any]],
    party: Optional[Sequence[Any]],
    present_npcs: Optional[Sequence[Any]],
    *,
    factions: Optional[Sequence[Mapping[str, Any]]] = None,
    lore_people: Optional[Sequence[Mapping[str, Any]]] = None,
    social_ties: Optional[Sequence[Mapping[str, Any]]] = None,
    relationships: Optional[Mapping[str, Mapping[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Resolves room-wide SocialStanding + DeferenceProtocol pairs using ONLY already-loaded
    data (zero DB calls). Covers:
      - Player -> NPC protocols
      - NPC -> Player protocols (capturing reverse_superior)
      - Companion / NPC -> Superior protocols (capturing rebel_friction)
      - Highest present authority
    """
    sess = session if isinstance(session, Mapping) else {}
    scen = str(sess.get("scenario") or "")
    loc = str(sess.get("current_location") or "")
    cur_min = sess.get("current_minute")
    lang = str(sess.get("language") or "en").strip().lower().split("-")[0]
    style = str(sess.get("narrative_style") or "")

    # Identify lead player
    lead_char: Dict[str, Any] = {}
    companions: List[Dict[str, Any]] = []
    for idx, entry in enumerate(party or ()):
        c_obj = entry[0] if isinstance(entry, (tuple, list)) and entry else entry
        if not isinstance(c_obj, Mapping):
            continue
        if idx == 0:
            lead_char = dict(c_obj)
        else:
            companions.append(dict(c_obj))
    if not lead_char:
        lead_char = {"name": "You"}

    # Merge lore_people metadata onto NPC dicts in memory
    lore_by_name: Dict[str, Mapping[str, Any]] = {}
    for lp in (lore_people or ()):
        if isinstance(lp, Mapping) and lp.get("name"):
            lore_by_name[str(lp["name"]).strip().lower()] = lp

    npc_objs: List[Dict[str, Any]] = []
    seen_names: set[str] = set()
    for n in (present_npcs or ()):
        if isinstance(n, str):
            nm = n.strip()
            if not nm or nm.lower() == "none" or nm.lower() in seen_names:
                continue
            merged = dict(lore_by_name.get(nm.lower(), {"name": nm}))
            merged.setdefault("name", nm)
            npc_objs.append(merged)
            seen_names.add(nm.lower())
        elif isinstance(n, Mapping):
            nm = str(n.get("name") or "").strip()
            if not nm or nm.lower() == "none" or nm.lower() in seen_names:
                continue
            merged = dict(lore_by_name.get(nm.lower(), {}))
            merged.update(n)
            npc_objs.append(merged)
            seen_names.add(nm.lower())

    # Include party companions if not already in npc_objs
    for comp in (*list(sess.get("party_npcs") or ()), *list(companions or ())):
        if isinstance(comp, Mapping) and comp.get("name"):
            nm = str(comp["name"]).strip()
            if nm.lower() not in seen_names:
                c_copy = dict(comp)
                c_copy["is_companion"] = True
                npc_objs.append(c_copy)
                seen_names.add(nm.lower())

    lead_standing = resolve_social_standing(
        lead_char, factions=factions, scenario=scen, is_player=True, location=loc, current_minute=cur_min,
        origin_mode=str(sess.get("origin_mode") or "").strip().lower(),
    )

    npc_standings: Dict[str, SocialStanding] = {}
    player_to_npc: Dict[str, DeferenceProtocol] = {}
    npc_to_player: Dict[str, DeferenceProtocol] = {}
    npc_to_npc: List[Tuple[str, str, DeferenceProtocol]] = []

    rel_map = relationships if isinstance(relationships, Mapping) else {}
    highest_stand: Optional[SocialStanding] = None

    for npc in npc_objs:
        nm = str(npc["name"]).strip()
        st = resolve_social_standing(
            npc, factions=factions, scenario=scen, is_player=False, location=loc, current_minute=cur_min
        )
        npc_standings[nm] = st
        if not st.is_incognito and st.authority_tier >= 3:
            if highest_stand is None or st.authority_tier > highest_stand.authority_tier:
                highest_stand = st

        others = [o for o in npc_objs if o["name"].strip().lower() != nm.lower()]
        is_priv = _guess_private_scene(loc, others)
        rel_obj = rel_map.get(nm) or rel_map.get(nm.lower()) or npc

        p2n = resolve_deference_protocol(
            lead_char,
            npc,
            session=sess,
            factions=factions,
            relationship=rel_obj,
            social_ties=social_ties,
            bystanders=others,
            location=loc,
            is_private=is_priv,
            language=lang,
            narrative_style=style,
            is_speaker_player=True,
            is_target_player=False,
        )
        player_to_npc[nm] = p2n

        n2p = resolve_deference_protocol(
            npc,
            lead_char,
            session=sess,
            factions=factions,
            relationship=rel_obj,
            social_ties=social_ties,
            bystanders=others,
            location=loc,
            is_private=is_priv,
            language=lang,
            narrative_style=style,
            is_speaker_player=False,
            is_target_player=True,
        )
        if n2p.mode == "reverse_superior" or (n2p.is_reverse and n2p.mode == "age_seniority" and n2p.formality_level >= 2):
            npc_to_player[nm] = n2p

    # Evaluate notable NPC/companion -> highest authority (or superiors >= Tier 3)
    superiors = [npc for npc in npc_objs if npc_standings[npc["name"]].authority_tier >= 3 and not npc_standings[npc["name"]].is_incognito]
    for sp_npc in npc_objs:
        sp_nm = sp_npc["name"]
        sp_st = npc_standings[sp_nm]
        for tg_npc in superiors:
            tg_nm = tg_npc["name"]
            if sp_nm.lower() == tg_nm.lower():
                continue
            tg_st = npc_standings[tg_nm]
            if tg_st.authority_tier <= sp_st.authority_tier and not (sp_st.faction_id and sp_st.faction_id == tg_st.faction_id and tg_st.faction_rank > sp_st.faction_rank):
                continue
            others = [o for o in npc_objs if o["name"].lower() not in (sp_nm.lower(), tg_nm.lower())]
            proto = resolve_deference_protocol(
                sp_npc,
                tg_npc,
                session=sess,
                factions=factions,
                social_ties=social_ties,
                bystanders=[lead_char] + others,
                location=loc,
                is_private=False,
                language=lang,
                narrative_style=style,
            )
            if proto.mode != "peer_casual":
                npc_to_npc.append((sp_nm, tg_nm, proto))

    return {
        "lead_standing": lead_standing,
        "npc_standings": npc_standings,
        "highest_authority": highest_stand,
        "player_to_npc_protocols": player_to_npc,
        "npc_to_player_protocols": npc_to_player,
        "npc_to_npc_protocols": npc_to_npc,
    }


def _extract_quoted_spans(text: str) -> List[str]:
    spans: List[str] = []
    for m in QUOTED_SPAN_RE.finditer(text or ""):
        for g in m.groups():
            if g:
                spans.append(g)
                break
    return spans


_TITLE_PREFIX_WORDS = frozenset({
    "the", "king", "queen", "crown", "prince", "princess", "lord", "lady",
    "sultan", "sultana", "raja", "emperor", "empress", "duke", "duchess",
    "tengku", "director", "professor", "high",
})


def _extract_personal_first_name(target_name: str) -> str:
    tokens = [p for p in str(target_name or "").strip().split() if p]
    while tokens and tokens[0].lower() in _TITLE_PREFIX_WORDS:
        tokens.pop(0)
    if not tokens:
        return ""
    tok = tokens[0].strip(",.!?:;")
    return tok if len(tok) >= 2 else ""


def _has_bare_royal_vocative_in_quote(quoted_text: str, target_name: str) -> bool:
    raw_first = _extract_personal_first_name(target_name)
    if not raw_first:
        return False
    first = re.escape(raw_first)
    # Check vocative greetings or bare first-name comma vocative inside quote without preceding honorific
    voc_re = re.compile(
        rf"(?:^|\b(?:hey|yo|listen|look|wait|come\s+on|well|sorry|thanks),?\s+){first}\b"
        rf"|(?<!\bking\s)(?<!\bqueen\s)(?<!\bprince\s)(?<!\bprincess\s)(?<!\blord\s)(?<!\blady\s)"
        rf"(?<!\byour\s)(?<!\bmajesty\s)(?<!\bhighness\s)(?<!\bdirector\s)\b{first}\s*[,!]",
        re.IGNORECASE,
    )
    if not voc_re.search(quoted_text):
        return False
    # If the quote already contains an explicit respectful title, treat as mixed rather than bare-name breach
    if RESPECTFUL_TITLE_RE.search(quoted_text):
        return False
    return True


def classify_player_etiquette_intent(
    action_text: str,
    protocol: Optional[DeferenceProtocol],
    *,
    language: str = "en",
) -> Dict[str, Any]:
    """
    Intent-fair etiquette evaluator. Returns a plain JSON-serializable dict:
      - Neutral RPG shorthand ("ask the king about the war") -> 'neutral', dc_mod=0
      - Explicit respectful title/gesture -> 'respectful', dc_mod=-1, affinity_delta=+1
      - Explicit disrespect / quoted slang / bare first-name vocative in quotes toward
        Tier 4-5 royals -> 'breach', dc_mod=+2 (T3-4) or +3 (T5)
      - Suppressed for humble/eccentric superiors or casual/relaxed/incognito/hostile/reverse modes.
    """
    if protocol is None:
        return {
            "verdict": "neutral",
            "dc_mod": 0,
            "affinity_delta": 0,
            "faction_rep_delta": 0,
            "reason": "no_protocol",
            "target_npc": "",
            "target_tier": 1,
            "protocol_mode": "peer_casual",
        }

    base_out: Dict[str, Any] = {
        "verdict": "neutral",
        "dc_mod": 0,
        "affinity_delta": 0,
        "faction_rep_delta": 0,
        "reason": "neutral_shorthand",
        "target_npc": protocol.target_name,
        "target_tier": int(protocol.target_standing.authority_tier),
        "protocol_mode": protocol.mode,
    }

    if (
        protocol.mode in ("peer_casual", "hostile_none", "incognito_suppressed", "family_exempt", "relaxed_private", "reverse_superior")
        or protocol.target_standing.is_humble_or_eccentric
        or protocol.etiquette_strictness <= 0
    ):
        return base_out

    text = str(action_text or "").strip()
    if not text:
        return base_out

    tier = int(protocol.target_standing.authority_tier)
    quoted_spans = _extract_quoted_spans(text)

    # 1. Explicit Disrespect (actions or quoted slang / royal bare-name vocative)
    is_act_disrespect = bool(DISRESPECT_ACT_RE.search(text))
    is_quote_slang = any(DISRESPECT_SLANG_QUOTED_RE.search(q) for q in quoted_spans)
    is_bare_royal_voc = bool(
        protocol.mode == "royal_court"
        and tier >= 4
        and any(_has_bare_royal_vocative_in_quote(q, protocol.target_name) for q in quoted_spans)
    )

    if is_act_disrespect or is_quote_slang or is_bare_royal_voc:
        if protocol.mode == "age_seniority":
            is_elder = normalize_age_group(protocol.target_standing.age_group) == "elder"
            dc_pen = 2 if is_elder else 1
            aff_pen = -3 if is_elder else -2
            f_rep = 0
        else:
            dc_pen = 3 if tier >= 5 else 2
            aff_pen = -4 if tier >= 5 else -3
            f_rep = -3 if protocol.target_standing.faction_id or tier >= 4 else 0
        reason = "disrespect_action" if is_act_disrespect else ("quoted_slang" if is_quote_slang else "bare_royal_vocative")
        return {
            "verdict": "breach",
            "dc_mod": dc_pen,
            "affinity_delta": aff_pen,
            "faction_rep_delta": f_rep,
            "reason": reason,
            "target_npc": protocol.target_name,
            "target_tier": tier,
            "protocol_mode": protocol.mode,
        }

    # 2. Explicit Respect (titles or ceremonial gestures in any of 5 languages)
    if RESPECTFUL_TITLE_RE.search(text) or RESPECTFUL_GESTURE_RE.search(text):
        return {
            "verdict": "respectful",
            "dc_mod": -1,
            "affinity_delta": 1,
            "faction_rep_delta": 0,
            "reason": "explicit_respect",
            "target_npc": protocol.target_name,
            "target_tier": tier,
            "protocol_mode": protocol.mode,
        }

    # 3. Default Neutral RPG shorthand ("ask the king about the war") -> 0 penalty!
    return base_out
