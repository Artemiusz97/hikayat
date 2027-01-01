"""Salted deterministic rolling, legacy projection, read-time normalization, and surgical healing."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
import hashlib
import re
from typing import Any, Dict, List, Optional, Tuple

from mechanics.characters.persona.core import is_female_gender, is_male_gender

from .catalog import (
    INTIMATE_PREFERENCE_CATALOG,
    PreferenceSpec,
    resolve_preference_id,
)
from .weights import (
    compute_preference_tag_weights,
    score_preference_candidates,
)

_KINK_CHANCE_BASE: Dict[str, int] = {
    "prude": 18,
    "moderate": 30,
    "bold": 46,
    "shameless": 64,
}

_KINK_DYNAMIC_DELTA: Dict[str, int] = {
    "provocateur": 10,
    "voracious": 8,
    "surrendering": 6,
    "commanding": 5,
    "devoted": 2,
    "unhurried": -4,
}

_KINK_DEMEANOR_DELTA: Dict[str, int] = {
    "sultry": 8,
    "ardent": 6,
    "witty": 4,
    "candid": 2,
    "composed": -3,
    "bashful": -4,
}

_PACING_STYLE_IDS: Tuple[str, ...] = (
    "slow_sensual",
    "fast_urgent",
    "prolonged_teasing",
    "taking_charge",
    "yielding_control",
    "firm_rough_play",
)


def salted_pref_hash(base_hash: int | str, slot: str) -> int:
    """Deterministic SHA-256 salted integer hash for an independent preference slot."""
    raw = f"{base_hash}::pref::{slot}".encode("utf-8")
    return int(hashlib.sha256(raw).hexdigest()[:16], 16)


def _openness_tier_local(openness: str) -> str:
    o = str(openness or "").strip().lower()
    if any(k in o for k in ("prude", "modest", "chaste", "guarded")):
        return "prude"
    if any(k in o for k in ("shameless", "lewd", "pervert", "hedonist")):
        return "shameless"
    if any(k in o for k in ("bold", "uninhibited")):
        return "bold"
    return "moderate"


def _normalize_id_list(raw: Any) -> List[str]:
    if not raw:
        return []
    if isinstance(raw, str):
        parts = [p.strip() for p in raw.split(",") if p.strip()]
    elif isinstance(raw, (list, tuple, set)):
        parts = [str(p or "").strip() for p in raw if str(p or "").strip()]
    else:
        return []
    out: List[str] = []
    for p in parts:
        cid = resolve_preference_id(p)
        if cid and cid not in out:
            out.append(cid)
    return out


def _sample_weighted_id(probs: Dict[str, float], seed: int) -> str:
    if not probs:
        return ""
    ordered = sorted(probs.keys())
    u = (seed % 100000) / 100000.0
    acc = 0.0
    for pid in ordered:
        acc += probs[pid]
        if u < acc:
            return pid
    return ordered[-1]


def _is_blocked_by_conflicts(spec: PreferenceSpec, chosen_ids: Iterable[str]) -> bool:
    chosen_set = set(chosen_ids)
    if spec.id in chosen_set:
        return True
    if set(spec.conflicts_with) & chosen_set:
        return True
    return False


def _norm_axis_key(val: str) -> str:
    return str(val or "").strip().lower().split("—", 1)[0].split("(", 1)[0].strip()


def _weighted_count(weights_0_1_2: Tuple[int, int, int], seed: int) -> int:
    w0, w1, w2 = (max(0, w) for w in weights_0_1_2)
    total = w0 + w1 + w2
    if total <= 0:
        return 1
    r = seed % total
    if r < w0:
        return 0
    if r < w0 + w1:
        return 1
    return 2


def _passes_bio_and_openness(
    spec: PreferenceSpec,
    *,
    is_female: bool,
    for_polarity: str,
) -> bool:
    """Keep only biological/anatomical guards and structural polarity checks (no personality hard gates)."""
    if spec.gender_guard == "non_female" and is_female:
        return False
    if for_polarity == "kink":
        return bool(spec.is_kink)
    if for_polarity == "like":
        return "like" in spec.allowed_polarities
    if for_polarity == "dislike":
        return "dislike" in spec.allowed_polarities
    if for_polarity == "hard_limit":
        return spec.domain == "dealbreakers" and "dislike" in spec.allowed_polarities
    return False


def roll_unified_intimate_preferences(
    hash_val: int,
    *,
    race: str = "",
    gender: str = "",
    dynamic: str = "",
    demeanor: str = "",
    openness: str = "moderate",
    traits: Optional[List[str]] = None,
    is_virgin: Optional[bool] = None,
    hard_limits_override: Optional[List[str]] = None,
    dislikes_override: Optional[List[str]] = None,
    signature_kink_override: Optional[str] = None,
    likes_override: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Deterministically roll asymmetric unified preference IDs using salted hashes, gender & 3-axis weights.

    Guarantees (when not overridden to empty):
      - >= 1 intimate act (`acts_positions`) across likes/dislikes/hard_limits
      - >= 1 interaction (`touch_foreplay`/`pacing_style_kink`/`dealbreakers`) across likes/kink/dislikes/hard_limits
      - >= 1 positive preference (`likes` + `signature_kink`)
    Personality/openness axes skew rates softly with no hard gates (Gap-Moe surprises remain possible).
    """
    base = abs(int(hash_val or 0))
    op_tier = _openness_tier_local(openness)
    dyn_key = _norm_axis_key(dynamic)
    dem_key = _norm_axis_key(demeanor)
    is_female = is_female_gender(gender)
    is_male = is_male_gender(gender)
    tag_weights = compute_preference_tag_weights(
        traits=traits,
        demeanor=demeanor,
        dynamic=dynamic,
        openness=op_tier,
        gender=gender,
    )

    all_specs = list(INTIMATE_PREFERENCE_CATALOG.values())

    # 1. Unified behavioral turn-offs / dislikes (merged into `dislikes`; `hard_limits` retired as empty list)
    hard_limits: List[str] = []
    rolled_behavioral_dislikes: List[str] = []
    if hard_limits_override is not None:
        rolled_behavioral_dislikes = [
            pid for pid in _normalize_id_list(hard_limits_override)
            if "dislike" in INTIMATE_PREFERENCE_CATALOG[pid].allowed_polarities
            and not (is_female and INTIMATE_PREFERENCE_CATALOG[pid].gender_guard == "non_female")
        ]
    else:
        beh_chance = {"prude": 78, "moderate": 68, "bold": 55, "shameless": 42}.get(op_tier, 65)
        if dem_key == "composed" or dyn_key == "commanding":
            beh_chance += 10
        elif dyn_key == "voracious" or dem_key == "ardent":
            beh_chance -= 10
        if (salted_pref_hash(base, "hard_limit_count") % 100) < max(20, min(92, beh_chance)):
            beh_pool = [
                sp for sp in all_specs
                if sp.domain == "dealbreakers" and _passes_bio_and_openness(sp, is_female=is_female, for_polarity="dislike")
            ]
            if beh_pool:
                probs = score_preference_candidates(
                    beh_pool, tag_weights, race=race, gender=gender, openness=op_tier, is_virgin=is_virgin, for_polarity="dislike"
                )
                picked = _sample_weighted_id(probs, salted_pref_hash(base, "hard_limit_0"))
                if picked:
                    rolled_behavioral_dislikes.append(picked)
        anal_lim_chance = {"prude": 38, "moderate": 26, "bold": 14, "shameless": 8}.get(op_tier, 24)
        if not rolled_behavioral_dislikes and (salted_pref_hash(base, "anal_limit") % 100) < anal_lim_chance:
            if "receiving_anal" in INTIMATE_PREFERENCE_CATALOG:
                rolled_behavioral_dislikes.append("receiving_anal")

    # 2. Signature Kink (0-1, soft-weighted by openness/dynamic/demeanor — no hard gate)
    signature_kink = ""
    if signature_kink_override is not None:
        cand_k = resolve_preference_id(signature_kink_override)
        if cand_k and INTIMATE_PREFERENCE_CATALOG[cand_k].is_kink:
            if not _is_blocked_by_conflicts(INTIMATE_PREFERENCE_CATALOG[cand_k], rolled_behavioral_dislikes):
                signature_kink = cand_k
    else:
        kink_chance = (
            _KINK_CHANCE_BASE.get(op_tier, 30)
            + _KINK_DYNAMIC_DELTA.get(dyn_key, 0)
            + _KINK_DEMEANOR_DELTA.get(dem_key, 0)
        )
        kink_chance = max(10, min(82, kink_chance))
        kink_roll = salted_pref_hash(base, "kink_roll") % 100
        if kink_roll < kink_chance:
            k_pool = [
                sp for sp in all_specs
                if _passes_bio_and_openness(sp, is_female=is_female, for_polarity="kink")
                and not _is_blocked_by_conflicts(sp, rolled_behavioral_dislikes)
            ]
            if k_pool:
                k_probs = score_preference_candidates(
                    k_pool, tag_weights, race=race, gender=gender, openness=op_tier, is_virgin=is_virgin, for_polarity="kink"
                )
                signature_kink = _sample_weighted_id(k_probs, salted_pref_hash(base, "kink_pick"))

    reserved_for_likes: List[str] = list(rolled_behavioral_dislikes) + ([signature_kink] if signature_kink else [])

    # 3. Likes: asymmetric 0-2 intimate acts + 0-2 interaction likes (touch_foreplay / pacing_style)
    tp_pool = [
        sp for sp in all_specs
        if (sp.domain == "touch_foreplay" or sp.id in _PACING_STYLE_IDS)
        and _passes_bio_and_openness(sp, is_female=is_female, for_polarity="like")
    ]
    act_pool = [
        sp for sp in all_specs
        if sp.domain == "acts_positions"
        and _passes_bio_and_openness(sp, is_female=is_female, for_polarity="like")
    ]

    likes: List[str] = []
    if likes_override is not None:
        for pid in _normalize_id_list(likes_override):
            sp = INTIMATE_PREFERENCE_CATALOG[pid]
            if is_female and sp.gender_guard == "non_female":
                continue
            if _is_blocked_by_conflicts(sp, list(reserved_for_likes) + likes):
                continue
            if "like" in sp.allowed_polarities:
                likes.append(pid)
    else:
        al_w0, al_w1, al_w2 = {
            "prude": (20, 62, 18),
            "moderate": (10, 60, 30),
            "bold": (5, 50, 45),
            "shameless": (3, 42, 55),
        }.get(op_tier, (10, 60, 30))
        if dyn_key == "voracious" or dem_key == "ardent" or is_male:
            al_w0, al_w2 = max(0, al_w0 - 3), al_w2 + 8
        if dem_key in ("bashful", "composed"):
            al_w0, al_w2 = al_w0 + 4, max(4, al_w2 - 6)
        act_count = _weighted_count((al_w0, al_w1, al_w2), salted_pref_hash(base, "acts_count"))

        tp_w0, tp_w1, tp_w2 = {
            "prude": (10, 55, 35),
            "moderate": (8, 52, 40),
            "bold": (6, 48, 46),
            "shameless": (6, 48, 46),
        }.get(op_tier, (8, 52, 40))
        if dem_key in ("tender", "witty") or dyn_key in ("devoted", "unhurried") or is_female:
            tp_w0, tp_w2 = max(0, tp_w0 - 3), tp_w2 + 8
        tp_count = _weighted_count((tp_w0, tp_w1, tp_w2), salted_pref_hash(base, "touch_pacing_count"))

        for idx in range(act_count):
            elig = [sp for sp in act_pool if not _is_blocked_by_conflicts(sp, reserved_for_likes + likes)]
            if not elig:
                break
            probs = score_preference_candidates(
                elig, tag_weights, race=race, gender=gender, openness=op_tier, is_virgin=is_virgin, for_polarity="like"
            )
            picked = _sample_weighted_id(probs, salted_pref_hash(base, f"act_like_{idx}"))
            if picked:
                likes.append(picked)

        for idx in range(tp_count):
            elig = [sp for sp in tp_pool if not _is_blocked_by_conflicts(sp, reserved_for_likes + likes)]
            if not elig:
                break
            probs = score_preference_candidates(
                elig, tag_weights, race=race, gender=gender, openness=op_tier, is_virgin=is_virgin, for_polarity="like"
            )
            picked = _sample_weighted_id(probs, salted_pref_hash(base, f"tp_like_{idx}"))
            if picked:
                likes.append(picked)

    # 4. Unified dislikes (up to 3 total: 0-2 act dislikes + 0-1 behavioral turn-off, no hard_limits)
    if dislikes_override is not None:
        dislikes = [
            pid for pid in _normalize_id_list(list(dislikes_override) + rolled_behavioral_dislikes)
            if pid not in likes
            and pid != signature_kink
            and not (is_female and INTIMATE_PREFERENCE_CATALOG[pid].gender_guard == "non_female")
        ][:3]
    else:
        ad_w0, ad_w1, ad_w2 = {
            "prude": (12, 58, 30),
            "moderate": (22, 58, 20),
            "bold": (35, 50, 15),
            "shameless": (45, 45, 10),
        }.get(op_tier, (22, 58, 20))
        if dem_key == "composed" or dyn_key == "provocateur":
            ad_w0, ad_w2 = max(0, ad_w0 - 8), ad_w2 + 8
        elif dyn_key in ("devoted", "voracious"):
            ad_w0, ad_w2 = ad_w0 + 8, max(0, ad_w2 - 6)
        act_dis_count = _weighted_count((ad_w0, ad_w1, ad_w2), salted_pref_hash(base, "act_dislike_count"))
        int_dis_chance = 45 if (op_tier == "prude" or dem_key == "composed" or dyn_key == "provocateur") else 28
        int_dis_count = 1 if (salted_pref_hash(base, "int_dislike_roll") % 100) < int_dis_chance else 0

        dis_blocked = set(likes) | ({signature_kink} if signature_kink else set())
        dislikes = [pid for pid in rolled_behavioral_dislikes if pid not in dis_blocked][:1]
        dis_blocked.update(dislikes)
        act_dis_pool = [
            sp for sp in all_specs
            if sp.domain == "acts_positions"
            and _passes_bio_and_openness(sp, is_female=is_female, for_polarity="dislike")
            and sp.id not in dis_blocked
        ]
        int_dis_pool = [
            sp for sp in all_specs
            if sp.domain not in ("acts_positions", "dealbreakers")
            and _passes_bio_and_openness(sp, is_female=is_female, for_polarity="dislike")
            and sp.id not in dis_blocked
        ]
        for idx in range(act_dis_count):
            if len([d for d in dislikes if INTIMATE_PREFERENCE_CATALOG[d].domain == "acts_positions"]) >= 2 or len(dislikes) >= 3:
                break
            elig = [sp for sp in act_dis_pool if sp.id not in dislikes and sp.id not in dis_blocked]
            if not elig:
                break
            probs = score_preference_candidates(
                elig, tag_weights, race=race, gender=gender, openness=op_tier, is_virgin=is_virgin, for_polarity="dislike"
            )
            picked = _sample_weighted_id(probs, salted_pref_hash(base, f"act_dislike_{idx}"))
            if picked:
                dislikes.append(picked)

        for idx in range(int_dis_count):
            if len(dislikes) >= 3:
                break
            elig = [sp for sp in int_dis_pool if sp.id not in dislikes and sp.id not in dis_blocked]
            if not elig:
                break
            probs = score_preference_candidates(
                elig, tag_weights, race=race, gender=gender, openness=op_tier, is_virgin=is_virgin, for_polarity="dislike"
            )
            picked = _sample_weighted_id(probs, salted_pref_hash(base, f"int_dislike_{idx}"))
            if picked:
                dislikes.append(picked)

    # 5. Asymmetric minimum guarantees (unless explicitly overridden to empty)
    def _has_act_pref() -> bool:
        all_chosen = list(likes) + list(dislikes) + list(hard_limits)
        return any(INTIMATE_PREFERENCE_CATALOG[p].domain == "acts_positions" for p in all_chosen if p in INTIMATE_PREFERENCE_CATALOG)

    def _has_interaction_pref() -> bool:
        all_chosen = list(likes) + ([signature_kink] if signature_kink else []) + list(dislikes) + list(hard_limits)
        return any(INTIMATE_PREFERENCE_CATALOG[p].domain != "acts_positions" for p in all_chosen if p in INTIMATE_PREFERENCE_CATALOG)

    allow_auto_like = likes_override is None
    allow_auto_dislike = dislikes_override is None

    # Guarantee >= 1 positive preference overall if caller didn't explicitly pass likes_override=[]
    if allow_auto_like and not likes and not signature_kink:
        elig_pos = [
            sp for sp in (act_pool + tp_pool)
            if not _is_blocked_by_conflicts(sp, reserved_for_likes + likes + dislikes)
        ]
        if elig_pos:
            probs = score_preference_candidates(
                elig_pos, tag_weights, race=race, gender=gender, openness=op_tier, is_virgin=is_virgin, for_polarity="like"
            )
            picked = _sample_weighted_id(probs, salted_pref_hash(base, "ensure_pos"))
            if picked:
                likes.append(picked)

    # Guarantee >= 1 intimate act preference (like OR dislike)
    if not _has_act_pref() and (allow_auto_like or allow_auto_dislike):
        like_pct = {"prude": 55, "moderate": 68, "bold": 78, "shameless": 85}.get(op_tier, 70)
        want_like = allow_auto_like and (
            not allow_auto_dislike or (salted_pref_hash(base, "ensure_act_pol") % 100) < like_pct
        )
        if want_like:
            elig_al = [sp for sp in act_pool if not _is_blocked_by_conflicts(sp, reserved_for_likes + likes + dislikes)]
            if elig_al:
                probs = score_preference_candidates(
                    elig_al, tag_weights, race=race, gender=gender, openness=op_tier, is_virgin=is_virgin, for_polarity="like"
                )
                picked = _sample_weighted_id(probs, salted_pref_hash(base, "ensure_act_like"))
                if picked:
                    likes.append(picked)
        if not _has_act_pref() and allow_auto_dislike:
            blocked_now = set(likes) | set(hard_limits) | ({signature_kink} if signature_kink else set())
            elig_ad = [
                sp for sp in all_specs
                if sp.domain == "acts_positions"
                and _passes_bio_and_openness(sp, is_female=is_female, for_polarity="dislike")
                and sp.id not in blocked_now
            ]
            if elig_ad:
                probs = score_preference_candidates(
                    elig_ad, tag_weights, race=race, gender=gender, openness=op_tier, is_virgin=is_virgin, for_polarity="dislike"
                )
                picked = _sample_weighted_id(probs, salted_pref_hash(base, "ensure_act_dislike"))
                if picked:
                    dislikes.append(picked)

    # Guarantee >= 1 interaction preference (like OR dislike)
    if not _has_interaction_pref() and (allow_auto_like or allow_auto_dislike):
        like_pct_i = {"prude": 65, "moderate": 72, "bold": 78, "shameless": 82}.get(op_tier, 72)
        want_like_i = allow_auto_like and (
            not allow_auto_dislike or (salted_pref_hash(base, "ensure_int_pol") % 100) < like_pct_i
        )
        if want_like_i:
            elig_il = [sp for sp in tp_pool if not _is_blocked_by_conflicts(sp, reserved_for_likes + likes + dislikes)]
            if elig_il:
                probs = score_preference_candidates(
                    elig_il, tag_weights, race=race, gender=gender, openness=op_tier, is_virgin=is_virgin, for_polarity="like"
                )
                picked = _sample_weighted_id(probs, salted_pref_hash(base, "ensure_int_like"))
                if picked:
                    likes.append(picked)
        if not _has_interaction_pref() and allow_auto_dislike:
            blocked_now = set(likes) | set(hard_limits) | ({signature_kink} if signature_kink else set())
            elig_id = [
                sp for sp in all_specs
                if sp.domain != "acts_positions"
                and _passes_bio_and_openness(sp, is_female=is_female, for_polarity="dislike")
                and sp.id not in blocked_now
            ]
            if elig_id:
                probs = score_preference_candidates(
                    elig_id, tag_weights, race=race, gender=gender, openness=op_tier, is_virgin=is_virgin, for_polarity="dislike"
                )
                picked = _sample_weighted_id(probs, salted_pref_hash(base, "ensure_int_dislike"))
                if picked:
                    dislikes.append(picked)

    return {
        "likes": likes,
        "signature_kink": signature_kink,
        "dislikes": dislikes,
        "hard_limits": hard_limits,
    }


def _split_raw_tokens(raw: Any) -> List[str]:
    if not raw:
        return []
    if isinstance(raw, (list, tuple, set)):
        return [str(x).strip() for x in raw if str(x or "").strip()]
    return [x.strip() for x in str(raw).split(",") if x.strip()]


def project_preferences_to_legacy_fields(prefs: Mapping[str, Any]) -> Dict[str, str]:
    """Mirror canonical `intimate_preferences` back to legacy appearance string keys."""
    likes = [pid for pid in (prefs.get("likes") or []) if pid in INTIMATE_PREFERENCE_CATALOG]
    sig_kink = str(prefs.get("signature_kink") or "").strip()
    if sig_kink not in INTIMATE_PREFERENCE_CATALOG:
        sig_kink = ""
    # Merge any legacy hard_limits into dislikes; keep hard_limits empty for backward-compat shape
    merged_dislikes: List[str] = []
    for pid in list(prefs.get("dislikes") or []) + list(prefs.get("hard_limits") or []):
        if pid in INTIMATE_PREFERENCE_CATALOG and pid not in merged_dislikes:
            merged_dislikes.append(pid)

    custom_likes = [str(x).strip() for x in (prefs.get("custom_likes") or []) if str(x).strip()]
    custom_to = [str(x).strip() for x in (prefs.get("custom_turn_offs") or []) if str(x).strip()]

    touch_desire_labels: List[str] = []
    act_like_labels: List[str] = []
    for pid in likes:
        sp = INTIMATE_PREFERENCE_CATALOG[pid]
        if sp.domain == "touch_foreplay":
            touch_desire_labels.append(f"{sp.name} (Action)")
        elif sp.domain == "acts_positions" or pid in _PACING_STYLE_IDS:
            act_like_labels.append(sp.name)

    desires_combined = list(touch_desire_labels)
    if sig_kink:
        k_name = INTIMATE_PREFERENCE_CATALOG[sig_kink].name
        desires_combined.append(k_name)
    for pid in likes:
        sp = INTIMATE_PREFERENCE_CATALOG[pid]
        if sp.is_kink and pid != sig_kink:
            if sp.name.lower() not in {x.lower() for x in desires_combined}:
                desires_combined.append(sp.name)
    for cl in custom_likes:
        if cl.lower() not in {x.lower() for x in desires_combined}:
            desires_combined.append(cl)

    act_dislike_labels: List[str] = []
    turn_off_labels: List[str] = []
    for pid in merged_dislikes:
        sp = INTIMATE_PREFERENCE_CATALOG[pid]
        if sp.domain == "dealbreakers":
            turn_off_labels.append(sp.name)
        else:
            act_dislike_labels.append(sp.name)
    for ct in custom_to:
        if ct.lower() not in {x.lower() for x in turn_off_labels}:
            turn_off_labels.append(ct)

    desires_str = ", ".join(desires_combined)
    fetish_str = INTIMATE_PREFERENCE_CATALOG[sig_kink].name if sig_kink else "None (Vanilla)"
    act_likes_str = ", ".join(act_like_labels)
    act_dislikes_str = ", ".join(act_dislike_labels)
    turn_offs_str = ", ".join(turn_off_labels) if turn_off_labels else "None"

    return {
        "desires_and_kinks": desires_str,
        "turn_ons": desires_str,
        "combined_turn_ons": desires_str,
        "fetishes": fetish_str,
        "act_likes": act_likes_str,
        "act_dislikes": act_dislikes_str,
        "turn_offs": turn_offs_str,
    }


def normalize_intimate_preferences(
    app_dict: Mapping[str, Any] | None,
    *,
    gender: str = "",
) -> Dict[str, Any]:
    """Read `intimate_preferences` (or parse legacy keys) into canonical ID lists without losing custom strings."""
    app = app_dict if isinstance(app_dict, Mapping) else {}
    eff_gender = str(gender or app.get("gender") or app.get("sex") or "").strip()
    is_fem = is_female_gender(eff_gender)

    raw_struct = app.get("intimate_preferences")
    likes: List[str] = []
    sig_kink = ""
    dislikes: List[str] = []
    hard_limits: List[str] = []
    custom_likes: List[str] = []
    custom_turn_offs: List[str] = []

    def _add_unique(lst: List[str], val: str) -> None:
        if val and val not in lst:
            lst.append(val)

    def _add_custom(lst: List[str], val: str) -> None:
        clean = re.sub(r"\s*\((?:Physical|Action|Vanilla)\)\s*", " ", str(val or ""), flags=re.IGNORECASE).strip(" ,")
        if clean and clean.lower() not in ("none", "none (vanilla)", "unknown", "n/a", "null", "???"):
            if clean.lower() not in {x.lower() for x in lst}:
                lst.append(clean)

    if isinstance(raw_struct, Mapping) and any(k in raw_struct for k in ("likes", "signature_kink", "dislikes", "hard_limits")):
        for tok in _split_raw_tokens(raw_struct.get("likes")):
            cid = resolve_preference_id(tok)
            if cid:
                sp = INTIMATE_PREFERENCE_CATALOG[cid]
                if sp.is_kink:
                    if not sig_kink:
                        sig_kink = cid
                    elif cid != sig_kink and not (is_fem and sp.gender_guard == "non_female"):
                        _add_unique(likes, cid)
                elif not (is_fem and sp.gender_guard == "non_female"):
                    _add_unique(likes, cid)
            else:
                _add_custom(custom_likes, tok)

        raw_sk = raw_struct.get("signature_kink")
        if raw_sk:
            sk_cid = resolve_preference_id(raw_sk)
            if sk_cid and INTIMATE_PREFERENCE_CATALOG[sk_cid].is_kink:
                if sig_kink and sig_kink != sk_cid:
                    old_sk_sp = INTIMATE_PREFERENCE_CATALOG[sig_kink]
                    if not (is_fem and old_sk_sp.gender_guard == "non_female"):
                        _add_unique(likes, sig_kink)
                sig_kink = sk_cid
                likes = [x for x in likes if x != sk_cid]

        for tok in _split_raw_tokens(raw_struct.get("dislikes")):
            cid = resolve_preference_id(tok)
            if cid:
                sp = INTIMATE_PREFERENCE_CATALOG[cid]
                if not (is_fem and sp.gender_guard == "non_female"):
                    _add_unique(dislikes, cid)
            else:
                _add_custom(custom_turn_offs, tok)

        for tok in _split_raw_tokens(raw_struct.get("hard_limits")):
            cid = resolve_preference_id(tok)
            if cid:
                sp = INTIMATE_PREFERENCE_CATALOG[cid]
                if not (is_fem and sp.gender_guard == "non_female"):
                    _add_unique(dislikes, cid)
            else:
                _add_custom(custom_turn_offs, tok)

        for tok in _split_raw_tokens(raw_struct.get("custom_likes")):
            _add_custom(custom_likes, tok)
        for tok in _split_raw_tokens(raw_struct.get("custom_turn_offs")):
            _add_custom(custom_turn_offs, tok)
    else:
        # Parse legacy appearance string/list fields cleanly
        for tok in _split_raw_tokens(app.get("fetishes") or app.get("kinks")):
            cid = resolve_preference_id(tok)
            if cid and INTIMATE_PREFERENCE_CATALOG[cid].is_kink:
                if not sig_kink:
                    sig_kink = cid
            elif cid and not (is_fem and INTIMATE_PREFERENCE_CATALOG[cid].gender_guard == "non_female"):
                _add_unique(likes, cid)
            else:
                _add_custom(custom_likes, tok)

        for tok in _split_raw_tokens(app.get("desires_and_kinks") or app.get("turn_ons")):
            cid = resolve_preference_id(tok)
            if cid:
                sp = INTIMATE_PREFERENCE_CATALOG[cid]
                if sp.is_kink:
                    if not sig_kink:
                        sig_kink = cid
                elif not (is_fem and sp.gender_guard == "non_female"):
                    _add_unique(likes, cid)
            else:
                _add_custom(custom_likes, tok)

        for tok in _split_raw_tokens(app.get("act_likes") or app.get("favorite_acts") or app.get("preferred_acts")):
            cid = resolve_preference_id(tok)
            if cid:
                sp = INTIMATE_PREFERENCE_CATALOG[cid]
                if not (is_fem and sp.gender_guard == "non_female"):
                    _add_unique(likes, cid)
            else:
                _add_custom(custom_likes, tok)

        for tok in _split_raw_tokens(app.get("act_dislikes") or app.get("disliked_acts")):
            cid = resolve_preference_id(tok)
            if cid:
                sp = INTIMATE_PREFERENCE_CATALOG[cid]
                if not (is_fem and sp.gender_guard == "non_female"):
                    _add_unique(dislikes, cid)
            else:
                _add_custom(custom_turn_offs, tok)

        for tok in _split_raw_tokens(app.get("turn_offs") or app.get("aversions") or app.get("dislikes_intimate")):
            cid = resolve_preference_id(tok)
            if cid:
                sp = INTIMATE_PREFERENCE_CATALOG[cid]
                if not (is_fem and sp.gender_guard == "non_female"):
                    _add_unique(dislikes, cid)
            else:
                _add_custom(custom_turn_offs, tok)

    # Retire hard_limits polarity: everything lives in unified dislikes (keep empty key for shape compat)
    for h_pid in hard_limits:
        _add_unique(dislikes, h_pid)
    hard_limits = []

    out: Dict[str, Any] = {
        "likes": likes,
        "signature_kink": sig_kink,
        "dislikes": dislikes,
        "hard_limits": [],
    }
    if custom_likes:
        out["custom_likes"] = custom_likes
    if custom_turn_offs:
        out["custom_turn_offs"] = custom_turn_offs
    return out


def heal_unified_preferences(app_dict: Dict[str, Any], *, gender: str = "") -> Dict[str, Any]:
    """Surgically remove self-contradictions & gender-impossible entries while preserving established kinks."""
    if not isinstance(app_dict, dict):
        return app_dict
    eff_g = str(gender or app_dict.get("gender") or app_dict.get("sex") or "").strip()
    if not eff_g:
        if app_dict.get("breast_size") and not app_dict.get("penis_size"):
            eff_g = "female"
        elif app_dict.get("penis_size") and not app_dict.get("breast_size"):
            eff_g = "male"
    is_fem = is_female_gender(eff_g)

    prefs = normalize_intimate_preferences(app_dict, gender=eff_g)
    raw_dis: List[str] = []
    for pid in list(prefs.get("dislikes") or []) + list(prefs.get("hard_limits") or []):
        if (
            pid in INTIMATE_PREFERENCE_CATALOG
            and pid not in raw_dis
            and not (is_fem and INTIMATE_PREFERENCE_CATALOG[pid].gender_guard == "non_female")
        ):
            raw_dis.append(pid)
    sig_kink = str(prefs.get("signature_kink") or "").strip()

    blocked_likes = set(raw_dis)
    for pid in raw_dis:
        if INTIMATE_PREFERENCE_CATALOG[pid].domain == "dealbreakers":
            blocked_likes.update(INTIMATE_PREFERENCE_CATALOG[pid].conflicts_with)

    healed_likes: List[str] = []
    for pid in prefs.get("likes") or []:
        if pid not in INTIMATE_PREFERENCE_CATALOG:
            continue
        sp = INTIMATE_PREFERENCE_CATALOG[pid]
        if is_fem and sp.gender_guard == "non_female":
            continue
        if pid in blocked_likes:
            continue
        # Remove mutual pacing contradiction (e.g. slow_sensual + fast_urgent)
        if pid in ("slow_sensual", "fast_urgent") and any(
            c in healed_likes for c in ("slow_sensual", "fast_urgent") if c != pid
        ):
            continue
        if pid not in healed_likes:
            healed_likes.append(pid)

    prefs["likes"] = healed_likes
    prefs["dislikes"] = raw_dis
    prefs["hard_limits"] = []
    prefs["signature_kink"] = sig_kink

    app_dict["intimate_preferences"] = prefs
    legacy_mirror = project_preferences_to_legacy_fields(prefs)
    # Preserve established legacy fetish string verbatim if it wasn't removed by healing
    raw_legacy_fet = str(app_dict.get("fetishes") or "").strip()
    if raw_legacy_fet and raw_legacy_fet.lower() not in ("none", "none (vanilla)", "unknown"):
        legacy_mirror["fetishes"] = raw_legacy_fet
    for k, v in legacy_mirror.items():
        if k == "turn_offs" and not any(INTIMATE_PREFERENCE_CATALOG[d].domain == "dealbreakers" for d in raw_dis) and not prefs.get("custom_turn_offs"):
            if str(app_dict.get("turn_offs") or "").strip().lower() in ("", "none", "unknown"):
                app_dict[k] = v
            continue
        if k in ("desires_and_kinks", "turn_ons", "combined_turn_ons") and not v and app_dict.get(k):
            continue
        app_dict[k] = v
    return app_dict
