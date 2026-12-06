"""Quality validation, anti-meta linting, story-derived synthesis, and repair for Optional Objectives.

Belongs here: 5-locale optional-objective concreteness checks, room/cast disjointness healing,
focused optional-only utility-LLM recovery, and safe write-path self-healing of corrupted leads.
Does not belong here: main-stage clue pipelines (`chapter_plan.py`) or SQLite schema code (`db/`).
"""
from __future__ import annotations

import asyncio
import contextvars
import hashlib
import json
import logging
import re
import threading
from typing import Any, Dict, List, Optional, Set, Tuple

from content import scenario_data
from mechanics.narrative.quests.quest_engines import (
    OPTIONAL_OBJECTIVE_ROLES,
    build_engine_lead_approaches,
    normalize_quest_locale,
    render_optional_objective_template,
)
from mechanics.world.locations.hierarchy import format_short_venue_display, get_clean_leaf_location
from models.llm_schemas import OptionalSpecsEnvelope

log = logging.getLogger(__name__)

_OPT_LEAK_RE = re.compile(
    r"(?:\[(?:ITEM|GEAR|SPELLBOOK)_JSON\]|\b(?:HP|MP|DC)\s*[:=]?\s*\d+|\{\s*[a-z_]+\s*\})",
    re.IGNORECASE,
)

_META_TAG_LEAK_RE = re.compile(
    r"(?:"
    r"\b(?:drama|story|narrative|scenario)\s+tone\b"
    r"|\b(?:mystery\s+case|heist\s+breach|hunt\s+containment|social\s+brokerage|"
    r"crisis\s+defense|rivalry\s+showdown|acquisition\s+exchange|intimate\s+liaison|"
    r"quest|case)\s+engine\b"
    r"|\bfurry\s+(?:high[- ]?school|students)\b"
    r"|\bwith\s+(?:gore\s+anomalies|ritual\s+scar\s+tissue)\b"
    r"|\b(?:optional_hooks|optional_specs|campaign\s+spine|genre\s+modifier|optional\s+objective)\b"
    r"|\b(?:tone|engine|genre|setting|template|modifier|archetype)\s*$"
    r")",
    re.IGNORECASE,
)

_GENERIC_BOILERPLATE_SUBSTRINGS: Tuple[str, ...] = (
    "weakens opposition defenses",
    "eases the main objective",
    "unlocks a shortcut route",
    "skips the outer barrier",
    "resolves and closes the main objective",
    "crisis triage: ignoring this",
    "sabotage vanguard support",
    "acquire side-channel credentials",
    "broker a covert counter-deal",
    "intervene to shield",
    "inspect physical traces at",
    "secure optional tactical edge",
    "pursue tactical optional lead",
    "osłabia obronę wroga",
    "odblokowuje skrót",
    "rozwiązuje główny cel",
    "melemahkan pertahanan lawan",
    "membuka laluan pintas",
    "schwächt die gegnerische verteidigung",
    "öffnet eine abkürzung",
    "削弱敌方防线",
    "开启隐秘捷径",
    "直接终结并完成主线目标",
)

_ROLE_DEFAULT_APPROACHES: Dict[str, List[str]] = {
    "aid": ["PER", "INT", "ITEM"],
    "bypass": ["AGI", "INT", "BRIBE"],
    "alternative": ["CHA", "INT", "BRIBE"],
    "threatened": ["END", "STR", "CHA"],
}

_ROLE_MECHANICAL_HINTS: Dict[str, str] = {
    "aid": "Eases Climax & -1 Threat",
    "bypass": "Skips Stage 1 Outer Barrier & -1 Threat",
    "alternative": "Resolves Chapter via Rival Deal",
    "threatened": "Crisis Triage (prevents ally/district fallout)",
}

_EN_ACTION_VERBS: frozenset[str] = frozenset(
    {
        "acquire", "activate", "aid", "alert", "ambush", "analyze", "arrange", "ask",
        "assist", "attune", "audit", "back", "bait", "banish", "bargain", "blackmail",
        "block", "borrow", "break", "bribe", "broker", "buy", "call", "calm", "capture",
        "catch", "charm", "check", "claim", "cleanse", "clear", "climb", "clone", "coax",
        "collect", "compare", "confirm", "confront", "convince", "copy", "corner",
        "cover", "crack", "crawl", "cross", "cut", "decode", "decipher", "decrypt",
        "defend", "deflect", "delay", "deliver", "deploy", "destroy", "detain", "dig",
        "disable", "disrupt", "dissolve", "distract", "divert", "divulge", "drag",
        "drain", "draw", "drug", "eavesdrop", "eliminate", "enlist", "erase", "escort",
        "evacuate", "examine", "exchange", "explore", "expose", "extort", "extract",
        "fake", "find", "fix", "flirt", "follow", "force", "forge", "frame", "gather",
        "get", "give", "grab", "guard", "hack", "hand", "help", "hide", "hire", "hold",
        "inspect", "intercept", "interrogate", "intimidate", "investigate", "invite",
        "jam", "leak", "lift", "listen", "locate", "look", "lure", "map", "match",
        "meet", "message", "negotiate", "neutralize", "obtain", "offer", "open",
        "overhear", "override", "pass", "patch", "pay", "peek", "persuade", "phone",
        "photograph", "pick", "pin", "ping", "plant", "poison", "prepare", "press",
        "pressure", "prevent", "protect", "pry", "pull", "purchase", "purge",
        "question", "rally", "read", "ready", "record", "recover", "recruit",
        "redirect", "remove", "rent", "repair", "reroute", "rescue", "restore",
        "retrieve", "return", "reveal", "review", "rig", "ruin", "sabotage", "save",
        "scan", "scout", "scramble", "scrub", "seal", "search", "secure", "seduce",
        "seek", "seize", "sell", "send", "sever", "shadow", "shield", "shut", "sign",
        "sketch", "slip", "smuggle", "sneak", "spike", "spoil", "spot", "spread",
        "stabilize", "stage", "stash", "steal", "stop", "strike", "subdue", "support",
        "survey", "swap", "sweet", "switch", "tail", "take", "talk", "tamper", "text",
        "threaten", "tip", "trace", "track", "trade", "transfer", "translate", "trap",
        "trigger", "tune", "uncover", "unlock", "use", "verify", "visit", "warn",
        "watch", "wipe", "wire",
    }
)

_EN_STOPWORDS: frozenset[str] = frozenset(
    {"the", "and", "or", "with", "for", "from", "into", "near", "at", "in", "on", "to", "a", "an", "of", "by", "via"}
)

_CJK_RE = re.compile(r"[\u4e00-\u9fff\u3400-\u4dbf]")
_BACKGROUND_OPT_TASKS: Set[asyncio.Task[Any]] = set()
_IN_FLIGHT_OPT_REPAIRS: Set[Tuple[int, str]] = set()
_OPT_REPAIR_LOCK = threading.Lock()


def _canon_leaf(loc: Any) -> str:
    return get_clean_leaf_location(str(loc or ""), default="").lower()


def _det_idx(seed_key: str) -> int:
    return int(hashlib.sha256(seed_key.encode("utf-8")).hexdigest()[:8], 16)


def _norm_lead_target_key(lead: Dict[str, Any]) -> str:
    npc = str(lead.get("target_npc") or "").strip().lower()
    loc = str(lead.get("target_location") or "").strip().lower()
    return f"{npc}@{loc}"


def _contains_secret_leak(
    text: str,
    *,
    secret_culprit: str = "",
    climax_location: str = "",
    gate_mode: str = "open",
) -> str:
    if str(gate_mode or "open").strip().lower() != "secret":
        return ""
    low = str(text or "").lower()
    culprit = str(secret_culprit or "").strip().lower()
    if culprit and len(culprit) >= 3 and culprit in low:
        return f"leaks secret culprit '{secret_culprit}'"
    clx_leaf = _canon_leaf(climax_location)
    if clx_leaf and len(clx_leaf) >= 4 and clx_leaf in low:
        return f"leaks secret climax location '{clx_leaf}'"
    return ""


def _has_cjk_content(text: str, lang: str) -> bool:
    if normalize_quest_locale(lang) == "zh":
        return True
    return len(_CJK_RE.findall(text)) >= 4


def is_concrete_optional_label(
    label: str,
    *,
    lang: str = "en",
    scen_key: str = "",
    engine: str = "",
    secret_culprit: str = "",
    climax_location: str = "",
    gate_mode: str = "open",
) -> Tuple[bool, str]:
    """Validates that an optional objective label is concrete, actionable, and free of meta/spoiler leaks."""
    text = str(label or "").strip()
    if not text:
        return False, "empty label"
    if _OPT_LEAK_RE.search(text):
        return False, "contains internal stat/JSON tokens"
    if _META_TAG_LEAK_RE.search(text):
        return False, "contains prompt/metadata tag echo"

    low = text.lower()
    for bp in _GENERIC_BOILERPLATE_SUBSTRINGS:
        if bp in low:
            return False, f"echoes generic boilerplate '{bp}'"

    leak_reason = _contains_secret_leak(
        text,
        secret_culprit=secret_culprit,
        climax_location=climax_location,
        gate_mode=gate_mode,
    )
    if leak_reason:
        return False, leak_reason

    scen_tokens = {tok for tok in re.split(r"[^a-z0-9]+", str(scen_key or "").lower()) if len(tok) >= 3}
    eng_tokens = {tok for tok in re.split(r"[^a-z0-9]+", str(engine or "").lower()) if len(tok) >= 3}
    meta_tokens = scen_tokens | eng_tokens | {"tone", "engine", "genre", "scenario", "mode", "setting", "furry"}

    if _has_cjk_content(text, lang):
        compact = re.sub(r"\s+", "", text)
        if len(compact) < 6:
            return False, "too short for concrete Chinese objective"
        return True, ""

    words = [w for w in re.findall(r"[A-Za-zÀ-ÿ0-9]+(?:['’-][A-Za-zÀ-ÿ0-9]+)*", text) if w]
    if len(words) < 4 or len(text) < 16:
        return False, "too short or vague (needs >= 4 words)"

    content_words = [w.lower() for w in words if w.lower() not in _EN_STOPWORDS]
    if content_words and meta_tokens:
        overlap_cnt = sum(1 for w in content_words if w in meta_tokens)
        if overlap_cnt / float(len(content_words)) >= 0.5:
            first_root = re.split(r"[-’']", content_words[0])[0]
            if first_root not in _EN_ACTION_VERBS:
                return False, "echoes scenario/engine metadata words"

    if normalize_quest_locale(lang) == "en":
        word_roots = [re.split(r"[-’']", w.lower())[0] for w in words]
        has_action_verb = any(root in _EN_ACTION_VERBS for root in word_roots[:4]) or bool(
            re.search(r"\bto\s+[a-z]{3,}\b", low)
        )
        if not has_action_verb:
            return False, "missing concrete action verb"

    return True, ""


def is_concrete_optional_hint(
    hint: str,
    *,
    lang: str = "en",
    secret_culprit: str = "",
    climax_location: str = "",
    gate_mode: str = "open",
) -> Tuple[bool, str]:
    """Validates that an optional objective's payoff hint is concrete and spoiler/boilerplate-free."""
    text = str(hint or "").strip()
    if not text:
        return False, "empty approach_hint/stakes_hint"
    if _OPT_LEAK_RE.search(text):
        return False, "hint contains internal stat/JSON tokens"
    if _META_TAG_LEAK_RE.search(text):
        return False, "hint contains prompt/metadata tag echo"

    low = text.lower()
    for bp in _GENERIC_BOILERPLATE_SUBSTRINGS:
        if bp in low:
            return False, f"hint echoes generic boilerplate '{bp}'"

    leak_reason = _contains_secret_leak(
        text,
        secret_culprit=secret_culprit,
        climax_location=climax_location,
        gate_mode=gate_mode,
    )
    if leak_reason:
        return False, leak_reason

    if _has_cjk_content(text, lang):
        if len(re.sub(r"\s+", "", text)) < 6:
            return False, "hint too short"
        return True, ""

    if len(text) < 12 or len(text.split()) < 3:
        return False, "hint too short to explain concrete payoff"
    return True, ""


def is_optional_lead_untouched(lead: Dict[str, Any], burned_map: Optional[Dict[str, Any]] = None) -> bool:
    """True only when an optional lead is still active and completely untouched by the player."""
    if not isinstance(lead, dict) or not lead.get("is_optional"):
        return False
    status = str(lead.get("status") or "active").strip().lower()
    if status != "active":
        return False
    if lead.get("completed") or lead.get("failed") or lead.get("bypassed") or lead.get("locked_out"):
        return False
    if lead.get("bonus_claimed") or lead.get("roster_cleared") or lead.get("claimed_by"):
        return False
    if any(isinstance(a, dict) and a.get("burned") for a in (lead.get("approaches") or [])):
        return False
    if isinstance(burned_map, dict):
        t_key = _norm_lead_target_key(lead)
        if burned_map.get(t_key):
            return False
    return True


def is_corrupted_or_generic_optional_lead(
    lead: Dict[str, Any],
    *,
    lang: str = "en",
    scen_key: str = "",
    engine: str = "",
    secret_culprit: str = "",
    climax_location: str = "",
    gate_mode: str = "open",
    require_hint: bool = False,
) -> Tuple[bool, str]:
    """Detects meta-tag leaks, generic boilerplate, climax-room overlap, or secret-culprit leaks on a lead."""
    if not isinstance(lead, dict) or not lead.get("is_optional"):
        return False, ""
    title = str(lead.get("title") or lead.get("label") or "").strip()
    ok_lbl, reason_lbl = is_concrete_optional_label(
        title,
        lang=lang,
        scen_key=scen_key,
        engine=engine,
        secret_culprit=secret_culprit,
        climax_location=climax_location,
        gate_mode=gate_mode,
    )
    if not ok_lbl:
        return True, f"title: {reason_lbl}"

    hint = str(lead.get("stakes_hint") or "").strip()
    if hint or require_hint:
        ok_hint, reason_hint = is_concrete_optional_hint(
            hint,
            lang=lang,
            secret_culprit=secret_culprit,
            climax_location=climax_location,
            gate_mode=gate_mode,
        )
        if not ok_hint:
            return True, f"stakes_hint: {reason_hint}"

    t_loc = str(lead.get("target_location") or "").strip()
    if not t_loc or _room_conflicts_with_climax(t_loc, climax_location, gate_mode=gate_mode):
        return True, "target_location missing or conflicts with climax_location"

    if str(gate_mode or "open").strip().lower() == "secret" and secret_culprit:
        t_npc = str(lead.get("target_npc") or "").strip().lower()
        if t_npc and t_npc == secret_culprit.strip().lower():
            return True, f"target_npc leaks secret culprit '{secret_culprit}'"

    return False, ""


def _room_conflicts_with_climax(room_path: str, climax_location: str, gate_mode: str = "open") -> bool:
    clx_leaf = _canon_leaf(climax_location)
    if not clx_leaf:
        return False
    r_leaf = _canon_leaf(room_path)
    if r_leaf and r_leaf == clx_leaf:
        return True
    if str(gate_mode or "open").strip().lower() == "secret" and len(clx_leaf) >= 4:
        return clx_leaf in str(room_path or "").lower()
    return False


def _build_room_lookup(
    candidate_rooms: List[str],
    climax_location: str,
    gate_mode: str = "open",
) -> Tuple[Dict[str, str], Set[str]]:
    room_map: Dict[str, str] = {}
    distinct_leaves: Set[str] = set()
    for r in candidate_rooms:
        canon = str(r or "").strip()
        if not canon:
            continue
        r_leaf = _canon_leaf(canon)
        room_map[canon.lower()] = canon
        if r_leaf:
            room_map.setdefault(r_leaf, canon)
            if not _room_conflicts_with_climax(canon, climax_location, gate_mode=gate_mode):
                distinct_leaves.add(r_leaf)
    return room_map, distinct_leaves


def validate_optional_specs(
    raw_specs: List[Any],
    *,
    expected_roles: Optional[List[str]] = None,
    candidate_rooms: List[str],
    candidate_npcs: List[str],
    climax_location: str,
    main_stage_primary_leaves: Optional[Set[str]] = None,
    main_stage_witness_npcs: Optional[Set[str]] = None,
    lang: str = "en",
    scen_key: str = "",
    engine: str = "",
    secret_culprit: str = "",
    gate_mode: str = "open",
    require_all_roles: bool = False,
) -> Tuple[List[str], List[Dict[str, Any]]]:
    """Validates `optional_specs` for concreteness, distinct rooms, non-spoiler cast, and role coverage."""
    errors: List[str] = []
    clean_specs: List[Dict[str, Any]] = []
    room_map, distinct_room_leaves = _build_room_lookup(candidate_rooms, climax_location, gate_mode=gate_mode)
    npc_map: Dict[str, str] = {str(n).strip().lower(): str(n).strip() for n in candidate_npcs if str(n or "").strip()}
    exp_roles = [str(r or "aid").strip().lower() for r in (expected_roles or []) if str(r or "").strip()]
    used_opt_leaves: Set[str] = set()
    enforce_distinct_rooms = len(distinct_room_leaves) >= max(2, len(exp_roles) or 2)
    eff_culprit_low = str(secret_culprit or "").strip().lower()
    is_secret = str(gate_mode or "open").strip().lower() == "secret"

    for o_idx, o_raw in enumerate((raw_specs or [])[:4]):
        if hasattr(o_raw, "model_dump"):
            o_dict = o_raw.model_dump()
        elif isinstance(o_raw, dict):
            o_dict = dict(o_raw)
        else:
            continue

        o_role = str(o_dict.get("role") or "aid").strip().lower()
        if o_role not in OPTIONAL_OBJECTIVE_ROLES:
            o_role = "aid"
        o_lbl = str(o_dict.get("label") or "").strip()
        o_hint = str(o_dict.get("approach_hint") or "").strip()

        ok_lbl, lbl_err = is_concrete_optional_label(
            o_lbl,
            lang=lang,
            scen_key=scen_key,
            engine=engine,
            secret_culprit=secret_culprit,
            climax_location=climax_location,
            gate_mode=gate_mode,
        )
        if not ok_lbl:
            errors.append(f"Optional #{o_idx + 1} label invalid: {lbl_err}.")
            continue

        if o_hint or require_all_roles:
            ok_hint, hint_err = is_concrete_optional_hint(
                o_hint,
                lang=lang,
                secret_culprit=secret_culprit,
                climax_location=climax_location,
                gate_mode=gate_mode,
            )
            if not ok_hint:
                errors.append(f"Optional #{o_idx + 1} approach_hint invalid: {hint_err}.")
                continue

        o_loc_raw = str(o_dict.get("target_location") or "").strip()
        o_loc_canon = ""
        if o_loc_raw:
            o_loc_canon = room_map.get(o_loc_raw.lower()) or room_map.get(_canon_leaf(o_loc_raw)) or ""
            if not o_loc_canon:
                errors.append(f"Optional #{o_idx + 1}: off-list room '{o_loc_raw}'.")
                continue
            o_leaf = _canon_leaf(o_loc_canon)
            if _room_conflicts_with_climax(o_loc_canon, climax_location, gate_mode=gate_mode):
                errors.append(f"Optional #{o_idx + 1}: cannot target climax room '{o_loc_canon}'.")
                continue
            if enforce_distinct_rooms and o_leaf in used_opt_leaves:
                errors.append(f"Optional #{o_idx + 1}: duplicate room '{o_loc_canon}' across optionals.")
                continue
            if o_leaf:
                used_opt_leaves.add(o_leaf)
        elif require_all_roles and candidate_rooms:
            errors.append(f"Optional #{o_idx + 1}: missing target_location from CANDIDATE_ROOMS.")
            continue

        o_npc_raw = str(o_dict.get("target_npc") or "").strip()
        o_npc_canon = ""
        if o_npc_raw:
            if is_secret and eff_culprit_low and o_npc_raw.lower() == eff_culprit_low:
                errors.append(f"Optional #{o_idx + 1}: target_npc '{o_npc_raw}' leaks secret culprit.")
                continue
            o_npc_canon = npc_map.get(o_npc_raw.lower(), "")
            if not o_npc_canon:
                errors.append(f"Optional #{o_idx + 1}: NPC '{o_npc_raw}' not in CANDIDATE_NPCS.")
                continue

        approaches = [str(a).upper() for a in (o_dict.get("approaches") or []) if str(a or "").strip()][:4]
        clean_specs.append(
            {
                "role": o_role,
                "label": o_lbl[:180],
                "target_location": o_loc_canon,
                "target_npc": o_npc_canon,
                "approach_hint": o_hint[:180],
                "approaches": approaches or list(_ROLE_DEFAULT_APPROACHES.get(o_role, ["PER", "INT", "CHA"])),
            }
        )

    if require_all_roles and exp_roles and len(clean_specs) < len(exp_roles):
        got_roles = [s["role"] for s in clean_specs]
        errors.append(
            f"Expected {len(exp_roles)} concrete optional_specs for roles {exp_roles}, got {len(clean_specs)} ({got_roles})."
        )

    return errors, clean_specs


def _pick_disjoint_room(
    candidate_rooms: List[str],
    used_opt_leaves: Set[str],
    main_leaves: Set[str],
    climax_location: str,
    preferred: str = "",
    gate_mode: str = "open",
) -> str:
    pref = str(preferred or "").strip()
    pref_lf = _canon_leaf(pref)
    if (
        pref
        and pref_lf
        and not _room_conflicts_with_climax(pref, climax_location, gate_mode=gate_mode)
        and pref_lf not in used_opt_leaves
    ):
        if any(_canon_leaf(r) == pref_lf for r in candidate_rooms):
            used_opt_leaves.add(pref_lf)
            return pref
    for pool_filter in (
        lambda r: _canon_leaf(r) not in used_opt_leaves and _canon_leaf(r) not in main_leaves,
        lambda r: _canon_leaf(r) not in used_opt_leaves,
        lambda r: True,
    ):
        for r in candidate_rooms:
            lf = _canon_leaf(r)
            if lf and not _room_conflicts_with_climax(r, climax_location, gate_mode=gate_mode) and pool_filter(r):
                used_opt_leaves.add(lf)
                return r
    return pref or ""


def _pick_disjoint_npc(
    candidate_npcs: List[str],
    used_opt_npcs: Set[str],
    main_witnesses: Set[str],
    secret_culprit: str,
    gate_mode: str,
    preferred: str = "",
) -> str:
    is_secret = str(gate_mode or "open").strip().lower() == "secret"
    culp_low = str(secret_culprit or "").strip().lower()
    pref = str(preferred or "").strip()
    if pref:
        p_low = pref.lower()
        if not (is_secret and culp_low and p_low == culp_low):
            if any(str(n).strip().lower() == p_low for n in candidate_npcs):
                used_opt_npcs.add(p_low)
                return pref
    for pool_filter in (
        lambda n: n.lower() not in used_opt_npcs and n.lower() not in main_witnesses,
        lambda n: n.lower() not in used_opt_npcs,
        lambda n: True,
    ):
        for n in candidate_npcs:
            nm = str(n or "").strip()
            if not nm:
                continue
            if is_secret and culp_low and nm.lower() == culp_low:
                continue
            if pool_filter(nm):
                used_opt_npcs.add(nm.lower())
                return nm
    return ""


def synthesize_concrete_optional_specs(
    session_id: int,
    dossier: Dict[str, Any],
    *,
    candidate_rooms: List[str],
    candidate_npcs: List[str],
    expected_roles: List[str],
    main_stages: Optional[List[Dict[str, Any]]] = None,
    lang: str = "en",
    scen_key: str = "",
    engine: str = "",
    climax_location: str = "",
    secret_culprit: str = "",
    gate_mode: str = "open",
) -> List[Dict[str, Any]]:
    """Synthesizes concrete scenario-bucket & story-grounded optional_specs for fallback/repair paths."""
    dos = dossier if isinstance(dossier, dict) else {}
    qid = str(dos.get("quest_id") or "Q")
    eff_lang = normalize_quest_locale(lang)
    eff_scen = str(scen_key or dos.get("scenario") or "fantasy")
    stages = [s for s in (main_stages or []) if isinstance(s, dict) and not s.get("is_climax_stage")]

    main_leaves: Set[str] = set()
    main_witnesses: Set[str] = set()
    for st in stages:
        if st.get("target_location"):
            main_leaves.add(_canon_leaf(st["target_location"]))
        if st.get("target_npc"):
            main_witnesses.add(str(st["target_npc"]).strip().lower())
        for src in (st.get("clue_sources") or []):
            if isinstance(src, dict) and src.get("npc_name"):
                main_witnesses.add(str(src["npc_name"]).strip().lower())

    used_opt_leaves: Set[str] = set()
    used_opt_npcs: Set[str] = set()
    cast = dos.get("cast_bindings") or {}
    fallback_inf = str((cast.get("informant") or {}).get("name") or dos.get("informant_npc") or "").strip()
    fallback_acc = str((cast.get("accomplice") or {}).get("name") or "").strip()

    specs: List[Dict[str, Any]] = []
    for idx, raw_role in enumerate(expected_roles or ["aid"]):
        role = str(raw_role or "aid").strip().lower()
        if role not in OPTIONAL_OBJECTIVE_ROLES:
            role = "aid"

        chosen_room = _pick_disjoint_room(
            candidate_rooms, used_opt_leaves, main_leaves, climax_location, gate_mode=gate_mode
        )
        if not chosen_room:
            chosen_room = "Local Courtyard" if "school" in eff_scen.lower() else "District Side Street"

        pref_npc = fallback_acc if role == "alternative" else fallback_inf
        chosen_npc = _pick_disjoint_npc(
            candidate_npcs, used_opt_npcs, main_witnesses, secret_culprit, gate_mode, preferred=pref_npc
        )
        venue_short = format_short_venue_display(chosen_room) or get_clean_leaf_location(chosen_room, default=chosen_room)
        zone_short = chosen_room.split("➔")[0].strip() if "➔" in chosen_room else venue_short

        eff_contact = chosen_npc or fallback_inf or "a local contact"
        eff_acc = chosen_npc or fallback_acc or eff_contact
        rendered = render_optional_objective_template(
            role=role,
            slots={
                "venue": venue_short,
                "zone": zone_short,
                "informant": eff_contact,
                "accomplice": eff_acc,
                "target": "the opposition" if str(gate_mode).lower() == "secret" else (secret_culprit or "the target"),
            },
            lang=eff_lang,
            seed_idx=_det_idx(f"opt:{session_id}:{qid}:{idx}:{role}"),
            scenario_key=eff_scen,
        )
        specs.append(
            {
                "role": role,
                "label": str(rendered["label"])[:180],
                "target_location": chosen_room,
                "target_npc": chosen_npc,
                "approach_hint": str(rendered["stakes_hint"])[:180],
                "approaches": list(_ROLE_DEFAULT_APPROACHES.get(role, ["PER", "INT", "CHA"])),
                "optional_source": "deterministic_repair",
            }
        )
    return specs


def auto_heal_optional_specs(
    session_id: int,
    dossier: Dict[str, Any],
    raw_specs: List[Any],
    *,
    expected_roles: List[str],
    candidate_rooms: List[str],
    candidate_npcs: List[str],
    main_stages: Optional[List[Dict[str, Any]]] = None,
    lang: str = "en",
    scen_key: str = "",
    engine: str = "",
    climax_location: str = "",
    secret_culprit: str = "",
    gate_mode: str = "open",
) -> List[Dict[str, Any]]:
    """Preserves valid concrete LLM optionals (snapping off-list/colliding rooms/NPCs) and fills gaps."""
    main_leaves = {
        _canon_leaf(st.get("target_location"))
        for st in (main_stages or [])
        if isinstance(st, dict) and not st.get("is_climax_stage") and st.get("target_location")
    }
    main_witnesses = {
        str(src.get("npc_name")).strip().lower()
        for st in (main_stages or [])
        if isinstance(st, dict) and not st.get("is_climax_stage")
        for src in (st.get("clue_sources") or [])
        if isinstance(src, dict) and src.get("npc_name")
    }

    room_map, _ = _build_room_lookup(candidate_rooms, climax_location, gate_mode=gate_mode)
    npc_map = {str(n).strip().lower(): str(n).strip() for n in candidate_npcs if str(n or "").strip()}
    used_rooms: Set[str] = set()
    used_npcs: Set[str] = set()

    healed_candidates: List[Dict[str, Any]] = []
    for raw in (raw_specs or [])[:4]:
        d = raw.model_dump() if hasattr(raw, "model_dump") else (dict(raw) if isinstance(raw, dict) else {})
        if not d:
            continue
        role = str(d.get("role") or "aid").strip().lower()
        if role not in OPTIONAL_OBJECTIVE_ROLES:
            role = "aid"
        lbl = str(d.get("label") or "").strip()
        hint = str(d.get("approach_hint") or "").strip()
        ok_lbl, _ = is_concrete_optional_label(
            lbl,
            lang=lang,
            scen_key=scen_key,
            engine=engine,
            secret_culprit=secret_culprit,
            climax_location=climax_location,
            gate_mode=gate_mode,
        )
        if not ok_lbl:
            continue
        ok_hint, _ = is_concrete_optional_hint(
            hint,
            lang=lang,
            secret_culprit=secret_culprit,
            climax_location=climax_location,
            gate_mode=gate_mode,
        )
        if not ok_hint:
            # Keep concrete LLM label and synthesize a clean scenario-appropriate payoff hint
            syn_one = synthesize_concrete_optional_specs(
                session_id,
                dossier,
                candidate_rooms=candidate_rooms,
                candidate_npcs=candidate_npcs,
                expected_roles=[role],
                main_stages=main_stages,
                lang=lang,
                scen_key=scen_key,
                engine=engine,
                climax_location=climax_location,
                secret_culprit=secret_culprit,
                gate_mode=gate_mode,
            )
            hint = syn_one[0]["approach_hint"] if syn_one else ""
        if not hint:
            continue

        raw_loc = str(d.get("target_location") or "").strip()
        mapped_loc = room_map.get(raw_loc.lower()) or room_map.get(_canon_leaf(raw_loc)) or ""
        snapped_loc = _pick_disjoint_room(
            candidate_rooms,
            used_rooms,
            main_leaves,
            climax_location,
            preferred=mapped_loc,
            gate_mode=gate_mode,
        )
        raw_npc = str(d.get("target_npc") or "").strip()
        snapped_npc = ""
        if raw_npc:
            mapped_npc = npc_map.get(raw_npc.lower(), "")
            snapped_npc = _pick_disjoint_npc(
                candidate_npcs, used_npcs, main_witnesses, secret_culprit, gate_mode, preferred=mapped_npc
            )

        apprs = [str(a).upper() for a in (d.get("approaches") or []) if str(a or "").strip()][:4]
        healed_candidates.append(
            {
                "role": role,
                "label": lbl[:180],
                "target_location": snapped_loc,
                "target_npc": snapped_npc,
                "approach_hint": hint[:180],
                "approaches": apprs or list(_ROLE_DEFAULT_APPROACHES.get(role, ["PER", "INT", "CHA"])),
                "optional_source": "llm",
            }
        )

    target_roles = list(expected_roles) if expected_roles else [c["role"] for c in healed_candidates]
    if not target_roles:
        return []

    assigned: List[Optional[Dict[str, Any]]] = [None] * len(target_roles)
    remaining_cands = list(healed_candidates)

    # Pass 1: Match exact roles first so a trailing partial spec (e.g. 'bypass') isn't stolen by slot 0 ('aid')
    for idx, exp_role in enumerate(target_roles):
        match_i = next((i for i, c in enumerate(remaining_cands) if c["role"] == exp_role), None)
        if match_i is not None:
            assigned[idx] = remaining_cands.pop(match_i)

    # Pass 2: Fallback assignment or deterministic synthesis for remaining unfilled slots
    for idx, exp_role in enumerate(target_roles):
        if assigned[idx] is not None:
            continue
        if remaining_cands:
            picked = remaining_cands.pop(0)
            picked["role"] = exp_role if exp_role in OPTIONAL_OBJECTIVE_ROLES else picked["role"]
            assigned[idx] = picked
        else:
            avail_rooms = [r for r in candidate_rooms if _canon_leaf(r) not in used_rooms] or list(candidate_rooms)
            avail_npcs = [n for n in candidate_npcs if n.strip().lower() not in used_npcs] or list(candidate_npcs)
            syn = synthesize_concrete_optional_specs(
                session_id,
                dossier,
                candidate_rooms=avail_rooms,
                candidate_npcs=avail_npcs,
                expected_roles=[exp_role],
                main_stages=main_stages,
                lang=lang,
                scen_key=scen_key,
                engine=engine,
                climax_location=climax_location,
                secret_culprit=secret_culprit,
                gate_mode=gate_mode,
            )
            if syn:
                if syn[0].get("target_location"):
                    used_rooms.add(_canon_leaf(syn[0]["target_location"]))
                if syn[0].get("target_npc"):
                    used_npcs.add(syn[0]["target_npc"].strip().lower())
                assigned[idx] = syn[0]
    return [x for x in assigned if x is not None]


def apply_optional_specs_to_leads(
    leads_graph: List[Dict[str, Any]],
    opt_specs: List[Dict[str, Any]],
    *,
    danger_tier: int = 1,
    engine: str = "MYSTERY_CASE",
    allow_engaged_corrupted_only: bool = False,
    burned_map: Optional[Dict[str, Any]] = None,
    lang: str = "en",
    scen_key: str = "",
    secret_culprit: str = "",
    climax_location: str = "",
    gate_mode: str = "open",
) -> Tuple[bool, List[Dict[str, Any]]]:
    """Applies validated `optional_specs` onto untouched active `leads_graph` slots safely."""
    leads = [dict(ld) for ld in (leads_graph or []) if isinstance(ld, dict)]
    if not leads or not opt_specs:
        return False, leads

    def _can_edit(ld: Dict[str, Any]) -> bool:
        if not is_optional_lead_untouched(ld, burned_map=burned_map):
            return False
        if not allow_engaged_corrupted_only:
            return True
        is_bad, _ = is_corrupted_or_generic_optional_lead(
            ld,
            lang=lang,
            scen_key=scen_key,
            engine=engine,
            secret_culprit=secret_culprit,
            climax_location=climax_location,
            gate_mode=gate_mode,
        )
        return is_bad or ld.get("optional_source") in ("deterministic_template", "deterministic_repair", None, "")

    valid_specs: List[Tuple[int, Dict[str, Any]]] = []
    for s_idx, sp in enumerate(opt_specs):
        if not isinstance(sp, dict):
            continue
        sp_lbl = str(sp.get("label") or "").strip()
        if not sp_lbl or _OPT_LEAK_RE.search(sp_lbl):
            continue
        valid_specs.append((s_idx, sp))

    matched_lead_indices: Set[int] = set()
    spec_to_lead: Dict[int, int] = {}

    # Pass 1: Exact role matches first
    for s_idx, sp in valid_specs:
        sp_role = str(sp.get("role") or "aid").strip().lower()
        cand_idx = next(
            (
                i for i, ld in enumerate(leads)
                if i not in matched_lead_indices and _can_edit(ld) and str(ld.get("role") or "aid").lower() == sp_role
            ),
            None,
        )
        if cand_idx is not None:
            matched_lead_indices.add(cand_idx)
            spec_to_lead[s_idx] = cand_idx

    # Pass 2: Any remaining specs match remaining editable leads
    for s_idx, _ in valid_specs:
        if s_idx in spec_to_lead:
            continue
        cand_idx = next(
            (i for i, ld in enumerate(leads) if i not in matched_lead_indices and _can_edit(ld)),
            None,
        )
        if cand_idx is None:
            break
        matched_lead_indices.add(cand_idx)
        spec_to_lead[s_idx] = cand_idx

    changed = False
    for s_idx, sp in valid_specs:
        if s_idx not in spec_to_lead:
            continue
        cand_idx = spec_to_lead[s_idx]
        sp_lbl = str(sp.get("label") or "").strip()
        ld = dict(leads[cand_idx])
        ld["title"] = sp_lbl[:180]
        ld["label"] = sp_lbl[:180]
        if sp.get("target_location"):
            ld["target_location"] = str(sp["target_location"])
        if "target_npc" in sp:
            new_npc = str(sp.get("target_npc") or "").strip()
            ld["target_npc"] = new_npc
            ld["follow_npc_schedule"] = 1 if new_npc else 0
        if sp.get("approach_hint"):
            ld["stakes_hint"] = str(sp["approach_hint"])[:180]
        raw_apprs = [str(a).upper() for a in (sp.get("approaches") or []) if str(a or "").strip()]
        if raw_apprs:
            ld["approaches"] = build_engine_lead_approaches(
                raw_apprs,
                danger_tier=max(1, int(danger_tier or 1)),
                allow_curfew_stealth=(str(engine or "").upper() != "INTIMATE_LIAISON"),
            )
        ld["optional_source"] = str(sp.get("optional_source") or "llm")
        leads[cand_idx] = ld
        changed = True
    return changed, leads


def repair_dossier_optional_leads(
    session_id: int,
    dossier: Dict[str, Any],
    *,
    lang: str = "",
    scen_key: str = "",
) -> Tuple[bool, List[Dict[str, Any]]]:
    """Synchronously repairs corrupted, generic, colliding, or spoiler-leaking untouched optionals."""
    import db
    from mechanics.narrative.quests.chapter_plan import build_chapter_plan_candidates

    dos = dossier if isinstance(dossier, dict) else {}
    leads = [dict(ld) for ld in (dos.get("leads_graph") or []) if isinstance(ld, dict)]
    if not leads:
        return False, leads

    sess = db.get_session(session_id) or {} if session_id else {}
    eff_lang = normalize_quest_locale(lang or sess.get("narration_language") or sess.get("language") or "en")
    eff_scen = str(scen_key or dos.get("scenario") or sess.get("scenario") or "fantasy")
    eff_eng = str(dos.get("engine") or "MYSTERY_CASE")
    climax = dos.get("climax_spec") or {}
    climax_loc = str(climax.get("location") or "")
    gate_mode = str(climax.get("gate_type") or climax.get("gate_mode") or "open").lower()
    if climax.get("is_unlocked"):
        gate_mode = "open"
    secret_culprit = str(climax.get("true_culprit") or dos.get("target_npc") or climax.get("target_npc") or "")
    burned_map = dos.get("burned_approaches") or {}

    cands = build_chapter_plan_candidates(session_id, dos, climax_location=climax_loc)
    cand_rooms = list(cands.get("rooms") or [])
    cand_npcs = list(cands.get("npcs") or [])
    main_stages = list(climax.get("main_stages") or [])
    seen_opt_leaves: Set[str] = set()
    defective_indices: List[int] = []

    for idx, ld in enumerate(leads):
        if not ld.get("is_optional"):
            continue
        t_loc = str(ld.get("target_location") or "").strip()
        lf = _canon_leaf(t_loc)
        untouched = is_optional_lead_untouched(ld, burned_map=burned_map)
        is_bad, _ = is_corrupted_or_generic_optional_lead(
            ld,
            lang=eff_lang,
            scen_key=eff_scen,
            engine=eff_eng,
            secret_culprit=secret_culprit,
            climax_location=climax_loc,
            gate_mode=gate_mode,
        )
        is_dup_room = bool(lf and lf in seen_opt_leaves and len(cand_rooms) >= 2)
        if lf:
            seen_opt_leaves.add(lf)
        if untouched and (is_bad or is_dup_room):
            defective_indices.append(idx)

    if not defective_indices:
        return False, leads

    preserved_rooms = {
        _canon_leaf(leads[i].get("target_location"))
        for i, ld in enumerate(leads)
        if i not in defective_indices and ld.get("is_optional") and ld.get("target_location")
    }
    preserved_npcs = {
        str(leads[i].get("target_npc") or "").strip().lower()
        for i, ld in enumerate(leads)
        if i not in defective_indices and ld.get("is_optional") and ld.get("target_npc")
    }
    avail_rooms = [r for r in cand_rooms if _canon_leaf(r) not in preserved_rooms] or cand_rooms
    avail_npcs = [n for n in cand_npcs if n.strip().lower() not in preserved_npcs] or cand_npcs
    defective_roles = [str(leads[i].get("role") or "aid").lower() for i in defective_indices]

    syn_specs = synthesize_concrete_optional_specs(
        session_id,
        dos,
        candidate_rooms=avail_rooms,
        candidate_npcs=avail_npcs,
        expected_roles=defective_roles,
        main_stages=main_stages,
        lang=eff_lang,
        scen_key=eff_scen,
        engine=eff_eng,
        climax_location=climax_loc,
        secret_culprit=secret_culprit,
        gate_mode=gate_mode,
    )

    danger_tier = max(1, int(dos.get("danger_tier") or 1))
    changed = False
    for pos, lead_idx in enumerate(defective_indices):
        if pos >= len(syn_specs):
            break
        sp = syn_specs[pos]
        ld = dict(leads[lead_idx])
        ld["title"] = sp["label"]
        ld["label"] = sp["label"]
        ld["stakes_hint"] = sp["approach_hint"]
        if sp.get("target_location"):
            ld["target_location"] = sp["target_location"]
        ld["target_npc"] = str(sp.get("target_npc") or "")
        ld["follow_npc_schedule"] = 1 if ld["target_npc"] else 0
        ld["approaches"] = build_engine_lead_approaches(
            sp.get("approaches") or list(_ROLE_DEFAULT_APPROACHES.get(str(ld.get("role") or "aid"), ["PER", "INT", "CHA"])),
            danger_tier=danger_tier,
            allow_curfew_stealth=(eff_eng.upper() != "INTIMATE_LIAISON"),
        )
        ld["optional_source"] = "deterministic_repair"
        leads[lead_idx] = ld
        changed = True
    return changed, leads


async def generate_optional_specs_only(
    session_id: int,
    quest_id: str,
    dossier: Dict[str, Any],
    *,
    finalized_stages: List[Dict[str, Any]],
    candidate_rooms: List[str],
    candidate_npcs: List[str],
    npc_profiles: Optional[Dict[str, str]] = None,
    required_optionals: List[Dict[str, Any]],
    climax_location: str,
    secret_culprit: str,
    gate_mode: str,
    lang: str,
    scen_key: str,
    engine: str,
    is_nsfw: bool,
    timeout_seconds: float = 12.0,
) -> Optional[List[Dict[str, Any]]]:
    """Focused compact utility-LLM call that generates concrete `optional_specs` aligned with finalized stages."""
    import llm_client

    if not required_optionals or not candidate_rooms:
        return None

    stage_summary = []
    main_leaves: Set[str] = set()
    main_witnesses: Set[str] = set()
    for st in (finalized_stages or []):
        if not isinstance(st, dict) or st.get("is_climax_stage"):
            continue
        t_loc = str(st.get("target_location") or "")
        if t_loc:
            main_leaves.add(_canon_leaf(t_loc))
        t_npc = str(st.get("target_npc") or "")
        if t_npc:
            main_witnesses.add(t_npc.strip().lower())
        kc = st.get("key_clue") if isinstance(st.get("key_clue"), dict) else {}
        stage_summary.append(
            {
                "stage_index": st.get("stage_index"),
                "stage_label": st.get("stage_label"),
                "key_clue": kc.get("title") or "",
                "target_location": t_loc,
                "target_npc": t_npc,
            }
        )

    preferred_rooms = [r for r in candidate_rooms if _canon_leaf(r) not in main_leaves]
    npc_entries = [
        f"{n} ({npc_profiles[n]})" if (npc_profiles and npc_profiles.get(n)) else n
        for n in candidate_npcs[:14]
    ]
    climax_spec = dossier.get("climax_spec") or {}
    pitch = dossier.get("pitch_stub") or {}
    q_obj = str(climax_spec.get("main_objective_text") or pitch.get("public_pitch") or dossier.get("objective") or "")

    sys_p = (
        "You write concrete, story-grounded OPTIONAL TACTICAL ROUTES for a single RPG quest.\n"
        f"Write ALL natural-language text in language code '{lang}'.\n"
        "STRICT RULES:\n"
        "1. Output ONLY JSON matching {'optional_specs': [{'role': str, 'label': str, 'target_location': str, 'target_npc': str, 'approach_hint': str, 'approaches': [str]}]}.\n"
        "2. Produce ONE concrete entry per item in `required_optionals` with the EXACT matching `role`.\n"
        "3. `label` MUST be a specific, in-world actionable task (<= 15 words) tied to the quest objective, stages, rooms, and cast (e.g. 'Audit the Drama Club ledger with Jakub Zielinski').\n"
        "4. `approach_hint` MUST be a concrete 1-sentence in-fiction payoff explaining what doing this accomplishes (NEVER repeat generic phrases like 'Weakens opposition defenses' or 'Unlocks a shortcut route').\n"
        "5. NEVER output scenario names, tone words, or engine labels (e.g. 'drama tone', 'case engine', 'furry').\n"
        "6. Choose DISTINCT `target_location` values verbatim from `PREFERRED_SIDE_ROOMS` (or `ALL_CANDIDATE_ROOMS`), never reusing climax.\n"
        "7. Choose `target_npc` verbatim from `CANDIDATE_NPCS` (or '' for pure physical/record searches). "
        + (f"NEVER mention or assign secret culprit '{secret_culprit}'!" if str(gate_mode).lower() == "secret" and secret_culprit else "")
    )
    usr_p = json.dumps(
        {
            "quest_objective": q_obj,
            "finalized_main_stages": stage_summary,
            "required_optionals": required_optionals,
            "PREFERRED_SIDE_ROOMS": (preferred_rooms or candidate_rooms)[:14],
            "ALL_CANDIDATE_ROOMS": candidate_rooms[:18],
            "CANDIDATE_NPCS": candidate_npcs[:14],
            "CANDIDATE_NPC_PROFILES": npc_entries,
            "forbidden_climax_location": climax_location,
        },
        ensure_ascii=False,
    )

    try:
        raw = await llm_client.call_llm_json(
            sys_p,
            usr_p,
            max_tokens=650,
            retries=0,
            is_nsfw=is_nsfw,
            use_utility=True,
            timeout=max(4.0, float(timeout_seconds or 12.0)),
            response_model=OptionalSpecsEnvelope,
            suppress_cot=True,
            max_continuations=0,
        )
        env = OptionalSpecsEnvelope.model_validate(raw if isinstance(raw, (dict, list)) else {})
        expected_roles = [str(r.get("role") or "aid").lower() for r in required_optionals]
        errs, clean_specs = validate_optional_specs(
            env.optional_specs,
            expected_roles=expected_roles,
            candidate_rooms=candidate_rooms,
            candidate_npcs=candidate_npcs,
            climax_location=climax_location,
            main_stage_primary_leaves=main_leaves,
            main_stage_witness_npcs=main_witnesses,
            lang=lang,
            scen_key=scen_key,
            engine=engine,
            secret_culprit=secret_culprit,
            gate_mode=gate_mode,
            require_all_roles=True,
        )
        if not errs and clean_specs:
            for item in clean_specs:
                item["optional_source"] = "llm"
            return clean_specs
        healed = auto_heal_optional_specs(
            session_id,
            dossier,
            env.optional_specs,
            expected_roles=expected_roles,
            candidate_rooms=candidate_rooms,
            candidate_npcs=candidate_npcs,
            main_stages=finalized_stages,
            lang=lang,
            scen_key=scen_key,
            engine=engine,
            climax_location=climax_location,
            secret_culprit=secret_culprit,
            gate_mode=gate_mode,
        )
        return healed or None
    except Exception as exc:
        log.debug("Focused optional-only LLM call skipped (%s %s): %s", session_id, quest_id, exc)
        return None


async def run_background_optional_repair(
    session_id: int,
    quest_id: str,
    *,
    timeout_seconds: float = 18.0,
) -> Optional[Dict[str, Any]]:
    """Upgrades untouched deterministic/corrupted optionals on an active dossier using the utility LLM."""
    import db
    from db import adb
    from mechanics.narrative.quests.chapter_plan import build_chapter_plan_candidates
    from mechanics.system.concurrency import acquire_background_session_lock

    if not session_id or not quest_id:
        return None
    try:
        def _load_ctx() -> Tuple[Dict[str, Any], Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
            s_row = db.get_session(session_id) or {}
            d_row = db.get_quest_dossier(session_id, quest_id)
            c_row = build_chapter_plan_candidates(session_id, d_row or {}) if d_row else None
            return s_row, d_row, c_row

        sess, dos, cands = await adb(_load_ctx)
        if not dos or not cands:
            return None
        if str(sess.get("status") or "active").strip().lower() != "active":
            return dos

        scen_key = str(sess.get("scenario") or "fantasy")
        lang = normalize_quest_locale(sess.get("narration_language") or sess.get("language") or "en")
        engine = str(dos.get("engine") or "MYSTERY_CASE").strip().upper()
        climax = dos.get("climax_spec") or {}
        climax_loc = str(cands.get("climax_location") or climax.get("location") or "")
        gate_mode = str(climax.get("gate_type") or climax.get("gate_mode") or "open").lower()
        if climax.get("is_unlocked"):
            gate_mode = "open"
        secret_culprit = str(climax.get("true_culprit") or dos.get("target_npc") or climax.get("target_npc") or "")
        burned_map = dos.get("burned_approaches") or {}

        leads = [dict(ld) for ld in (dos.get("leads_graph") or []) if isinstance(ld, dict)]
        target_leads = [
            ld for ld in leads
            if is_optional_lead_untouched(ld, burned_map=burned_map)
            and (
                is_corrupted_or_generic_optional_lead(
                    ld,
                    lang=lang,
                    scen_key=scen_key,
                    engine=engine,
                    secret_culprit=secret_culprit,
                    climax_location=climax_loc,
                    gate_mode=gate_mode,
                )[0]
                or ld.get("optional_source") in ("deterministic_template", "deterministic_repair", None, "")
            )
        ]
        if not target_leads:
            return dos

        required_optionals = [
            {
                "slot": idx + 1,
                "role": str(ld.get("role") or "aid").lower(),
                "is_hidden": not bool(ld.get("is_discovered", True)),
                "mechanical_effect": _ROLE_MECHANICAL_HINTS.get(str(ld.get("role") or "aid").lower(), ""),
            }
            for idx, ld in enumerate(target_leads)
        ]
        econ = dos.get("contract_economy") or {}
        is_nsfw = bool(econ.get("uses_nsfw_routing") or scenario_data.uses_nsfw_model(scen_key))

        opt_specs = await generate_optional_specs_only(
            session_id,
            quest_id,
            dos,
            finalized_stages=list(climax.get("main_stages") or []),
            candidate_rooms=list(cands.get("rooms") or []),
            candidate_npcs=list(cands.get("npcs") or []),
            npc_profiles=dict(cands.get("npc_profiles") or {}),
            required_optionals=required_optionals,
            climax_location=climax_loc,
            secret_culprit=secret_culprit,
            gate_mode=gate_mode,
            lang=lang,
            scen_key=scen_key,
            engine=engine,
            is_nsfw=is_nsfw,
            timeout_seconds=timeout_seconds,
        )
        if not opt_specs:
            return dos

        def _apply_uow() -> Optional[Dict[str, Any]]:
            with db.UnitOfWork() as conn:
                s_live = conn.execute("SELECT status FROM sessions WHERE id = ?", (session_id,)).fetchone()
                if not s_live or str(s_live["status"] or "active").strip().lower() != "active":
                    return None
                fresh = db.get_quest_dossier(session_id, quest_id, conn=conn)
                if not fresh:
                    return None
                f_climax = fresh.get("climax_spec") or {}
                f_gate = str(f_climax.get("gate_type") or f_climax.get("gate_mode") or "open").lower()
                if f_climax.get("is_unlocked"):
                    f_gate = "open"
                f_culp = str(f_climax.get("true_culprit") or fresh.get("target_npc") or f_climax.get("target_npc") or "")
                changed, updated_leads = apply_optional_specs_to_leads(
                    list(fresh.get("leads_graph") or []),
                    opt_specs,
                    danger_tier=max(1, int(fresh.get("danger_tier") or 1)),
                    engine=str(fresh.get("engine") or "MYSTERY_CASE"),
                    allow_engaged_corrupted_only=True,
                    burned_map=fresh.get("burned_approaches") or {},
                    lang=lang,
                    scen_key=scen_key,
                    secret_culprit=f_culp,
                    climax_location=str(f_climax.get("location") or ""),
                    gate_mode=f_gate,
                )
                if not changed:
                    return fresh
                return db.upsert_quest_dossier(
                    session_id,
                    quest_id,
                    leads_graph=updated_leads,
                    sync_projection=True,
                    conn=conn,
                )

        async with acquire_background_session_lock(session_id) as acquired:
            if not acquired:
                return dos
            return await adb(_apply_uow) or dos
    except Exception as exc:
        log.debug("Background optional repair skipped for %s %s: %s", session_id, quest_id, exc)
        return None


def schedule_background_optional_repair(session_id: int, quest_id: str) -> Optional[asyncio.Task[Any]]:
    """Schedules `run_background_optional_repair` safely without duplicate in-flight jobs."""
    import db
    from mechanics.narrative.quests.chapter_plan import _resolve_target_event_loop

    if not session_id or not quest_id or db.is_in_rollback_savepoint():
        return None
    loop, on_loop_thread = _resolve_target_event_loop()
    if loop is None:
        return None
    key = (int(session_id), str(quest_id))
    with _OPT_REPAIR_LOCK:
        if key in _IN_FLIGHT_OPT_REPAIRS:
            return None
        _IN_FLIGHT_OPT_REPAIRS.add(key)

    def _start_task() -> asyncio.Task[Any]:
        task = loop.create_task(
            run_background_optional_repair(session_id, quest_id),
            context=contextvars.Context(),
        )
        _BACKGROUND_OPT_TASKS.add(task)

        def _cleanup(t: asyncio.Task[Any]) -> None:
            _BACKGROUND_OPT_TASKS.discard(t)
            with _OPT_REPAIR_LOCK:
                _IN_FLIGHT_OPT_REPAIRS.discard(key)

        task.add_done_callback(_cleanup)
        return task

    if on_loop_thread:
        return _start_task()
    try:
        loop.call_soon_threadsafe(_start_task, context=contextvars.Context())
    except RuntimeError:
        with _OPT_REPAIR_LOCK:
            _IN_FLIGHT_OPT_REPAIRS.discard(key)
    return None
