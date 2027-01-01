"""Themed partner generation & max-affinity romantic seeding for the Debug Room of Desires."""
from __future__ import annotations

import copy
import hashlib
import json
import random
from typing import Any

import db
from content import namegen
from mechanics.characters.persona.core import (
    DIVERSE_BEASTFOLK_COATS,
    DIVERSE_FEMALE_HAIR_STYLES,
    DIVERSE_HAIR_LENGTHS_FEMALE,
    DIVERSE_HAIR_LENGTHS_MALE,
    DIVERSE_MALE_HAIR_STYLES,
    EYE_COLORS,
    HAIR_COLORS,
    STATURE_TIERS,
    is_female_gender,
    is_male_gender,
)
from mechanics.characters.physical_state import (
    ALL_GARMENT_SLOTS,
    SLOT_BOTTOM,
    SLOT_FOOTWEAR,
    SLOT_LAYER_DEPTHS,
    SLOT_OUTERWEAR,
    SLOT_TOP,
    SLOT_UNDER_BOTTOM,
    SLOT_UNDER_TOP,
    STATE_NONE,
    STATE_WORN,
    canonical_actor_key,
    materialize_session_physical_state,
    sync_state_dict_to_db,
)
from mechanics.characters.rosters.roster_tags import (
    AGE_GROUP_ADULT,
    AGE_GROUP_ELDER,
    AGE_GROUP_MIDDLE_AGED,
    AGE_GROUP_TEEN,
    AGE_GROUP_YOUNG_ADULT,
    normalize_age_group,
)
from mechanics.intimacy.appearance import (
    roll_dynamic_asset_texture,
    roll_dynamic_breast_size,
    roll_dynamic_penis_size,
    roll_dynamic_physique,
    roll_dynamic_rear_size,
    roll_dynamic_rear_texture,
    roll_dynamic_stature,
)
from mechanics.intimacy.constants import (
    EROTIC_OPENNESS_TIERS,
    INTIMATE_DEMEANOR_TEMPLATES,
    INTIMATE_DYNAMIC_TEMPLATES,
    REAR_SIZE_LABELS,
)
from mechanics.intimacy.generation import (
    generate_dynamic_act_preferences,
    generate_dynamic_body_preferences,
    generate_dynamic_desires_and_turn_offs,
    generate_dynamic_fetish,
    generate_dynamic_intimate_attributes,
    generate_dynamic_turn_ons_and_spots,
)
from mechanics.intimacy.ledger import record_intimate_event
from mechanics.intimacy.logic import (
    format_demeanor_display,
    format_dynamic_display,
    format_openness_display,
    normalize_demeanor_id,
    normalize_dynamic_id,
    sanitize_sensitive_spots_for_species,
)

from .constants import DESIRE_ROOM_JP_SPECIES_MAP, DESIRE_ROOM_THEME_ENTRY_STAGE
from .venues import is_desire_room_bystander

_SUCCUBUS_BREAST_TIERS = {
    "average": ("Shapely C-Cup", "Full C-Cup"),
    "large": ("Voluptuous D-Cup", "Generous DD-Cup", "Heavy D-Cup"),
    "huge": ("Bountiful E-Cup", "Lush F-Cup"),
}
_SUCCUBUS_REAR_TIERS = ("average", "large", "huge")
_SUCCUBUS_FEMALE_STATURES = ("short", "below_average", "average", "tall")
_SUCCUBUS_MALE_PP = ("Large (7 inch, Thick)", "Massive (8 inch, Veined)", "Huge (9 inch, Heavy)")
_SUCCUBUS_MALE_STATURES = ("tall", "towering")

_MOON_FEMALE_BREASTS = (
    "Flat AA-Cup",
    "Petite A-Cup",
    "Modest B-Cup",
    "Shapely C-Cup",
    "Voluptuous D-Cup",
    "Bountiful E-Cup",
)
_MOON_FEMALE_STATURES = ("short", "below_average", "average")
_MOON_MALE_PP = ("Average (5.5 inch)", "Large (7 inch)", "Huge (8.5 inch)")
_MOON_MALE_STATURES = ("average", "tall")
_MOON_FAIR_SKINS = ("porcelain white", "fair ivory", "luminous pale ivory", "soft alabaster")

_JP_FEMALE_STATURES = ("short", "below_average", "average")
_JP_FEMALE_BREASTS = ("Shapely C-Cup", "Full C-Cup", "Voluptuous D-Cup", "Generous DD-Cup", "Bountiful E-Cup")
_JP_MALE_STATURES = ("tall", "towering")
_JP_MALE_PP = ("Large (7 inch, Firm)", "Massive (8 inch, Thick)", "Huge (9 inch, Heavy)")

_DEMON_HORN_COLORS = ("obsidian", "crimson-tipped dark", "pearlescent ivory", "onyx")
_DEMON_EYE_COLORS = ("amber", "crimson", "violet", "glowing_red", "gold")
_MOON_EYE_COLORS = ("silver", "violet", "sapphire blue", "pale gold")
_MOON_HAIR_COLORS = ("silver", "white", "midnight black", "lavender", "dark_blue")
_JP_BEAST_COATS = tuple(DIVERSE_BEASTFOLK_COATS)


def _resolve_gender_sequence(player_gender: str, count_key: str) -> list[tuple[str, bool]]:
    """Return list of `(gender_label, is_same_gender_as_player)` for a Room of Desires count choice."""
    if is_male_gender(player_gender):
        opp = "Female"
        same = "Male"
    elif is_female_gender(player_gender):
        opp = "Male"
        same = "Female"
    else:
        opp = "Female"
        same = "Male"

    key = str(count_key or "1").strip().lower()
    if key == "1_same":
        return [(same, True)]
    if key == "2":
        return [(opp, False), (opp, False)]
    if key == "2_same":
        return [(same, True), (same, True)]
    if key == "3":
        return [(opp, False), (opp, False), (opp, False)]
    if key == "2_1":
        return [(opp, False), (opp, False), (same, True)]
    return [(opp, False)]


def _extract_pc_appearance_dict(pc: dict[str, Any]) -> dict[str, Any]:
    raw_app = pc.get("appearance")
    if isinstance(raw_app, dict):
        return raw_app
    for cand in (raw_app, pc.get("appearance_json")):
        if isinstance(cand, dict):
            return cand
        if isinstance(cand, str) and cand.strip():
            try:
                parsed = json.loads(cand)
                if isinstance(parsed, dict):
                    return parsed
            except (json.JSONDecodeError, TypeError, ValueError):
                pass
    return {}


_DESIRE_PARTNER_AGE_LADDER: tuple[str, ...] = (
    AGE_GROUP_TEEN,
    AGE_GROUP_YOUNG_ADULT,
    AGE_GROUP_ADULT,
    AGE_GROUP_MIDDLE_AGED,
    AGE_GROUP_ELDER,
)


def _resolve_similar_age_group(player_char: dict[str, Any] | None, rng: random.Random) -> str:
    """Resolve a non-child partner age_group (~70% matching player tier, ~30% +/-1 adjacent tier)."""
    pc = player_char if isinstance(player_char, dict) else {}
    p_app = _extract_pc_appearance_dict(pc)
    raw_ag = normalize_age_group(pc.get("age_group") or p_app.get("age_group"))
    if raw_ag == "child":
        raw_ag = AGE_GROUP_TEEN
    elif raw_ag not in _DESIRE_PARTNER_AGE_LADDER:
        raw_ag = AGE_GROUP_YOUNG_ADULT
    idx = _DESIRE_PARTNER_AGE_LADDER.index(raw_ag)
    if rng.random() < 0.70:
        return raw_ag
    candidates = [
        _DESIRE_PARTNER_AGE_LADDER[j]
        for j in (idx - 1, idx + 1)
        if 0 <= j < len(_DESIRE_PARTNER_AGE_LADDER)
    ]
    return rng.choice(candidates) if candidates else raw_ag


def _describe_age_group_prose(age_group: str) -> str:
    ag = normalize_age_group(age_group)
    if ag == AGE_GROUP_ELDER:
        return "elder"
    if ag == AGE_GROUP_MIDDLE_AGED:
        return "middle-aged"
    if ag == AGE_GROUP_ADULT:
        return "mature"
    return "young adult"


def _pick_unique_partner_name(
    *,
    theme: str,
    gender: str,
    scenario: str,
    used_names_low: set[str],
    used_tokens_low: set[str] | None = None,
    rng: random.Random,
    seed_base: int,
) -> str:
    """Generate a unique valid personal name appropriate to the Room of Desires theme."""
    tok_pool = used_tokens_low if used_tokens_low is not None else set()
    cult_hint = None
    eff_scen = str(scenario or "fantasy")
    if theme == "japanese":
        cult_hint = "japanese"
        eff_scen = "anime_high_school"
    elif theme in ("succubus", "moon"):
        eff_scen = "fantasy"

    def _is_unique_cand(cand_str: str) -> bool:
        c_low = cand_str.lower()
        if not cand_str or c_low in used_names_low:
            return False
        parts = [p for p in c_low.split() if len(p) >= 2]
        if any(p in tok_pool for p in parts):
            return False
        if any(u.startswith(f"{c_low} ") or c_low.startswith(f"{u} ") for u in used_names_low):
            return False
        return True

    def _register_picked(picked: str) -> str:
        p_low = picked.lower()
        used_names_low.add(p_low)
        for tok in p_low.split():
            if len(tok) >= 2:
                tok_pool.add(tok)
        return picked

    for attempt in range(30):
        cand = namegen.generate_person_name(
            scenario=eff_scen,
            gender=gender,
            culture=cult_hint,
            seed=seed_base + attempt * 997,
        )
        clean = str(cand or "").strip()
        if (
            _is_unique_cand(clean)
            and namegen.is_valid_entity_name(clean)
            and not namegen.is_generic_role_name(clean)
        ):
            return _register_picked(clean)

    is_fem = is_female_gender(gender)
    if theme == "japanese":
        fallback_pool = (
            ["Ayane Kurosawa", "Mio Takahashi", "Sora Hoshino", "Kaede Morita", "Hana Fujimoto"]
            if is_fem
            else ["Kaito Tachibana", "Ren Tsukishiro", "Haruto Sato", "Takumi Aoki", "Daiki Hayakawa"]
        )
    else:
        fallback_pool = (
            ["Selene Ashford", "Lilith Ravencroft", "Seraphina Vale", "Lyra Solis", "Evelyn Vance"]
            if is_fem
            else ["Cassian Thorne", "Dorian Vex", "Julian Mercer", "Damien Solis", "Lucian Hawthorne"]
        )
    for fb in fallback_pool:
        if _is_unique_cand(fb):
            return _register_picked(fb)
    idx = len(used_names_low) + 1
    first = (
        ("Selene", "Seraphina", "Lilith", "Evelyn", "Vivian", "Camille")[idx % 6]
        if is_fem
        else ("Cassian", "Dorian", "Julian", "Damien", "Lucian", "Adrian")[idx % 6]
    )
    surname = ("Ashford", "Ravencroft", "Thorne", "Mercer", "Hawthorne", "Vane")[(idx // 6 + idx) % 6]
    return _register_picked(f"{first} {surname} {idx}")


def _build_full_clothing_map(
    *,
    outerwear: str,
    top: str,
    bottom: str,
    under_top: str,
    under_bottom: str,
    footwear: str,
    is_female: bool,
) -> dict[str, dict[str, Any]]:
    layers: dict[str, dict[str, Any]] = {
        slot: {
            "item_name": "None",
            "state": STATE_NONE,
            "layer_depth": int(SLOT_LAYER_DEPTHS.get(slot, 1)),
        }
        for slot in ALL_GARMENT_SLOTS
    }
    layers[SLOT_OUTERWEAR]["item_name"] = outerwear
    layers[SLOT_OUTERWEAR]["state"] = STATE_WORN if outerwear else STATE_NONE
    layers[SLOT_TOP]["item_name"] = top
    layers[SLOT_TOP]["state"] = STATE_WORN if top else STATE_NONE
    layers[SLOT_BOTTOM]["item_name"] = bottom
    layers[SLOT_BOTTOM]["state"] = STATE_WORN if bottom else STATE_NONE
    layers[SLOT_UNDER_TOP]["item_name"] = under_top if (is_female and under_top) else ("None" if is_female else "None")
    layers[SLOT_UNDER_TOP]["state"] = STATE_WORN if (is_female and under_top and not under_top.lower().startswith("none")) else STATE_NONE
    layers[SLOT_UNDER_BOTTOM]["item_name"] = under_bottom
    layers[SLOT_UNDER_BOTTOM]["state"] = STATE_WORN if (under_bottom and not under_bottom.lower().startswith("none")) else STATE_NONE
    layers[SLOT_FOOTWEAR]["item_name"] = footwear
    layers[SLOT_FOOTWEAR]["state"] = STATE_WORN if footwear else STATE_NONE
    return layers


def _all_disclosure_flags() -> dict[str, bool]:
    return {
        "intimate_revealed": True,
        "all_revealed": True,
        "demeanor_revealed": True,
        "dynamic_revealed": True,
        "openness_revealed": True,
        "intercourse_revealed": True,
        "oral_revealed": True,
        "manual_revealed": True,
        "anal_revealed": True,
        "sensitive_spots_revealed": True,
        "turn_ons_revealed": True,
        "fetishes_revealed": True,
        "act_preferences_revealed": True,
        "turn_offs_revealed": True,
        "underwear_revealed": True,
        "undergarments_revealed": True,
        "past_history_revealed": True,
        "history_revealed": True,
        "intimate_dossier_revealed": True,
        "body_preferences_revealed": True,
    }


def _pick_normal_clothing(scenario: str, is_female: bool, rng: random.Random) -> tuple[dict[str, dict[str, Any]], str]:
    s_low = str(scenario or "fantasy").lower()
    if any(k in s_low for k in ("fantasy", "medieval", "grimdark", "isekai")):
        top = rng.choice(("embroidered linen tunic", "fitted bodice blouse")) if is_female else rng.choice(("tailored wool doublet", "soft linen tunic"))
        bot = rng.choice(("pleated travel skirt", "tailored riding breeches")) if is_female else rng.choice(("dark wool trousers", "fitted breeches"))
        out = rng.choice(("", "light travel cloak", "velvet shortcape"))
    elif any(k in s_low for k in ("high_school", "school", "academy")):
        top = rng.choice(("crisp button-up blouse", "soft knit cardigan top")) if is_female else rng.choice(("relaxed school shirt", "casual knit sweater"))
        bot = rng.choice(("pleated school skirt", "casual high-waisted jeans")) if is_female else rng.choice(("tailored uniform slacks", "dark casual jeans"))
        out = rng.choice(("", "unbuttoned blazer", "casual zip hoodie"))
    else:
        top = rng.choice(("soft cotton blouse", "fitted knit sweater")) if is_female else rng.choice(("casual button-down shirt", "fitted henley"))
        bot = rng.choice(("pleated midi skirt", "slim casual jeans")) if is_female else rng.choice(("dark chinos", "fitted denim jeans"))
        out = rng.choice(("", "soft casual jacket", "light cardigan"))

    bra = rng.choice(("soft lace bralette", "cotton comfort bra")) if is_female else "None"
    und = rng.choice(("cotton bikini panties", "lacy cheekies")) if is_female else rng.choice(("dark cotton boxers", "fitted boxer briefs"))
    layers = _build_full_clothing_map(
        outerwear=out,
        top=top,
        bottom=bot,
        under_top=bra,
        under_bottom=und,
        footwear="Soft socks",
        is_female=is_female,
    )
    style = ", ".join(p for p in (out, top, bot) if p)
    return layers, style


def _pick_lounge_clothing(is_female: bool, rng: random.Random) -> tuple[dict[str, dict[str, Any]], str]:
    if is_female:
        out = rng.choice(("tailored velvet evening wrap", "cropped satin evening jacket"))
        top = rng.choice(("silk cocktail camisole", "plum silk halter blouse"))
        bot = rng.choice(("fitted satin midi skirt", "tailored velvet cocktail trousers"))
        bra = rng.choice(("delicate black lace bralette", "plum silk plunge bra"))
        und = rng.choice(("black satin lace panties", "delicate silk lace thong"))
        foot = "Strappy evening heels"
    else:
        out = rng.choice(("tailored velvet dinner jacket", "charcoal evening blazer"))
        top = rng.choice(("crisp silk evening shirt", "dark fitted satin dress shirt"))
        bot = rng.choice(("pressed charcoal dress slacks", "tailored midnight evening trousers"))
        bra = "None"
        und = rng.choice(("dark fitted boxer briefs", "sleek black silk briefs"))
        foot = "Polished leather dress shoes"
    layers = _build_full_clothing_map(
        outerwear=out,
        top=top,
        bottom=bot,
        under_top=bra,
        under_bottom=und,
        footwear=foot,
        is_female=is_female,
    )
    style = ", ".join(p for p in (out, top, bot) if p)
    return layers, style


def _split_csv_items(raw: Any) -> list[str]:
    return [x.strip() for x in str(raw or "").split(",") if x.strip()]


def _sanitize_strict_discretion_attrs(attrs: dict[str, Any]) -> None:
    """Ensure strict discretion turn-off and strip public-thrill/exhibition tokens."""
    bad_public_toks = ("public", "exhibition", "risk of being caught", "voyeur")
    for k in ("fetishes", "turn_ons", "desires_and_kinks"):
        kept = [
            it for it in _split_csv_items(attrs.get(k))
            if not any(tok in it.lower() for tok in bad_public_toks)
        ]
        if k == "fetishes":
            attrs[k] = ", ".join(kept) if kept else "Praise kink & verbal validation"
        else:
            attrs[k] = ", ".join(kept) if kept else "Intimate eye contact (Action)"
    t_offs = [
        it for it in _split_csv_items(attrs.get("turn_offs"))
        if it.lower() not in ("none", "unknown", "n/a")
    ]
    if not any("discretion" in it.lower() or "careless exposure" in it.lower() for it in t_offs):
        t_offs.insert(0, "Lack of discretion & careless exposure")
    attrs["turn_offs"] = ", ".join(t_offs)
    from mechanics.intimacy.preferences import normalize_intimate_preferences as _norm_dr_p
    _existing_ip = attrs.get("intimate_preferences") if isinstance(attrs.get("intimate_preferences"), dict) else {}
    _custom_likes = [
        it for it in (_existing_ip.get("custom_likes") or attrs.get("custom_turn_ons") or ())
        if isinstance(it, str) and it.strip() and not any(tok in it.lower() for tok in bad_public_toks)
    ]
    _custom_tos = [
        it for it in (_existing_ip.get("custom_turn_offs") or attrs.get("custom_turn_offs") or ())
        if isinstance(it, str) and it.strip()
    ]
    _norm_src = {
        "fetishes": attrs.get("fetishes"),
        "desires_and_kinks": attrs.get("desires_and_kinks"),
        "turn_ons": attrs.get("turn_ons"),
        "turn_offs": attrs.get("turn_offs"),
        "act_likes": attrs.get("act_likes"),
        "act_dislikes": attrs.get("act_dislikes"),
    }
    if _existing_ip:
        _kept_likes = [
            pid for pid in (_existing_ip.get("likes") or ())
            if pid not in ("public_thrill", "kink_mutual_voyeurism")
        ]
        _kept_dislikes = list(_existing_ip.get("dislikes") or ())
        if "lack_of_discretion" not in _kept_dislikes:
            _kept_dislikes.insert(0, "lack_of_discretion")
        _kept_sk = str(_existing_ip.get("signature_kink") or "")
        if _kept_sk in ("public_thrill", "kink_mutual_voyeurism"):
            _kept_sk = ""
        _norm_src["intimate_preferences"] = {
            **_existing_ip,
            "likes": _kept_likes,
            "dislikes": _kept_dislikes,
            "signature_kink": _kept_sk,
            "custom_likes": _custom_likes,
            "custom_turn_offs": _custom_tos,
        }
    attrs["intimate_preferences"] = _norm_dr_p(_norm_src)


def _set_public_thrill_attrs(attrs: dict[str, Any]) -> None:
    """Ensure Public Thrill fetish and strip discretion/exposure turn-offs."""
    fets = [
        it for it in _split_csv_items(attrs.get("fetishes"))
        if it.lower() not in ("none", "none (vanilla)", "unknown")
    ]
    if not any("public thrill" in it.lower() or "risk of being caught" in it.lower() for it in fets):
        fets.insert(0, "Public thrill & risk of being caught")
    attrs["fetishes"] = ", ".join(fets)
    t_offs = [
        it for it in _split_csv_items(attrs.get("turn_offs"))
        if "discretion" not in it.lower()
        and "careless exposure" not in it.lower()
        and it.lower() not in ("none", "unknown", "n/a")
    ]
    attrs["turn_offs"] = ", ".join(t_offs) if t_offs else "None"
    from mechanics.intimacy.preferences import normalize_intimate_preferences as _norm_dr_p2
    attrs["intimate_preferences"] = _norm_dr_p2({
        "fetishes": attrs.get("fetishes"),
        "desires_and_kinks": attrs.get("desires_and_kinks"),
        "turn_ons": attrs.get("turn_ons"),
        "turn_offs": attrs.get("turn_offs"),
        "act_likes": attrs.get("act_likes"),
        "act_dislikes": attrs.get("act_dislikes"),
    })


def _resolve_jp_species(species_key: str) -> str:
    raw = str(species_key or "").strip().lower()
    if raw in DESIRE_ROOM_JP_SPECIES_MAP:
        return DESIRE_ROOM_JP_SPECIES_MAP[raw][0]
    for race_val, slug in DESIRE_ROOM_JP_SPECIES_MAP.values():
        if raw == slug.lower() or raw == race_val.lower():
            return race_val
    if "cat" in raw:
        return "beastfolk:cat" if "full" in raw or raw.startswith("beastfolk") else "half_beast:cat"
    if "fox" in raw:
        return "beastfolk:fox" if "full" in raw or raw.startswith("beastfolk") else "half_beast:fox"
    return "half_beast:fox"


def _generate_partner_profile(
    *,
    name: str,
    gender: str,
    is_same_gender: bool,
    theme: str,
    species_key: str,
    age_group: str,
    player_race: str,
    scenario: str,
    hash_val: int,
    rng: random.Random,
    partner_idx: int = 0,
    partner_total: int = 1,
) -> dict[str, Any]:
    is_female = is_female_gender(gender)
    is_male = is_male_gender(gender)
    dem_pool = INTIMATE_DEMEANOR_TEMPLATES

    hair_color = rng.choice(sorted(HAIR_COLORS))
    hair_style = rng.choice(DIVERSE_MALE_HAIR_STYLES if is_male else DIVERSE_FEMALE_HAIR_STYLES)
    hair_len = rng.choice(DIVERSE_HAIR_LENGTHS_MALE if is_male else DIVERSE_HAIR_LENGTHS_FEMALE)
    eye_color = rng.choice(sorted(EYE_COLORS))
    skin_color = rng.choice(("fair ivory", "warm peach ivory", "warm olive", "golden honey", "warm golden tan"))
    coat_color = ""
    distinctive = ""
    role = "Dream Companion"

    if theme == "normal":
        race = str(player_race or "human").strip() or "human"
        stature = roll_dynamic_stature(race=race, gender=gender, seed=hash_val)
        if stature not in STATURE_TIERS:
            stature = "average"
        physique = roll_dynamic_physique(gender=gender, stature=stature, race=race, seed=hash_val)
        dynamic = format_dynamic_display(rng.choice(INTIMATE_DYNAMIC_TEMPLATES))
        demeanor = format_demeanor_display(rng.choice(dem_pool))
        openness = rng.choice(EROTIC_OPENNESS_TIERS)
        if is_female:
            breast_size = roll_dynamic_breast_size(physique=physique, hash_val=hash_val)
            penis_size = ""
        else:
            breast_size = ""
            penis_size = roll_dynamic_penis_size(stature=stature, race=race, hash_val=hash_val)
        rear_size = roll_dynamic_rear_size(physique=physique, gender=gender, race=race, hash_val=hash_val)
        attrs = generate_dynamic_intimate_attributes(
            hash_val=hash_val,
            race=race,
            gender=gender,
            dynamic=normalize_dynamic_id(dynamic),
            demeanor=normalize_demeanor_id(demeanor),
            stature=stature,
            openness=openness,
        )
        clothing_layers, outfit_style = _pick_normal_clothing(scenario, is_female, rng)
        undergarments = {
            "bra": clothing_layers[SLOT_UNDER_TOP]["item_name"],
            "underwear": clothing_layers[SLOT_UNDER_BOTTOM]["item_name"],
        }
        description = f"A familiar-seeming {_describe_age_group_prose(age_group)} {'man' if is_male else 'woman'}, dressed warmly and gazing at you across the bedroom."

    elif theme == "succubus":
        race = "incubus" if is_male else "succubus"
        role = "Incubus" if is_male else "Succubus"
        horn_c = rng.choice(_DEMON_HORN_COLORS)
        eye_color = rng.choice(_DEMON_EYE_COLORS)
        distinctive = (
            f"Curved {horn_c} demon horns, leathery bat-like demon wings, "
            f"a sleek spade-tipped demon tail, and sharp pearly fangs"
        )
        if is_female:
            physique = rng.choice(("Slim", "Voluptuous"))
            stature = rng.choice(_SUCCUBUS_FEMALE_STATURES)
            b_tier = rng.choice(("average", "large", "huge"))
            breast_size = rng.choice(_SUCCUBUS_BREAST_TIERS[b_tier])
            penis_size = ""
            rear_size = REAR_SIZE_LABELS[rng.choice(_SUCCUBUS_REAR_TIERS)]
        else:
            physique = "Muscular"
            stature = rng.choice(_SUCCUBUS_MALE_STATURES)
            breast_size = ""
            penis_size = rng.choice(_SUCCUBUS_MALE_PP)
            rear_size = REAR_SIZE_LABELS["average"]

        dynamic = format_dynamic_display(
            rng.choice(
                (
                    INTIMATE_DYNAMIC_TEMPLATES[0],  # Commanding
                    INTIMATE_DYNAMIC_TEMPLATES[1],  # Provocateur
                    INTIMATE_DYNAMIC_TEMPLATES[3],  # Voracious
                )
            )
        )
        demeanor = format_demeanor_display(rng.choice((dem_pool[0], dem_pool[3], dem_pool[4], dem_pool[6])))  # Witty / Ardent / Candid / Sultry
        openness = "shameless"

        phys_spots, _ = generate_dynamic_turn_ons_and_spots(hash_val, race=f"{race} demon winged horned", dynamic=dynamic)
        phys_spots = sanitize_sensitive_spots_for_species(
            phys_spots, race=race, distinctive_features=distinctive
        )
        _, desires_str, _ = generate_dynamic_desires_and_turn_offs(
            hash_val,
            race=f"{race} demon winged horned",
            dynamic=dynamic,
            openness=openness,
            turn_offs_override="None",
        )
        fetish_str = generate_dynamic_fetish(
            hash_val,
            race=race,
            dynamic=dynamic,
            openness="shameless",
            turn_offs="",
        )
        act_prefs = generate_dynamic_act_preferences(
            hash_val,
            dynamic=dynamic,
            demeanor=demeanor,
            openness="shameless",
            gender=gender,
            is_virgin=False,
            turn_offs="",
        )
        bra_item = rng.choice(("Crimson silk lace bralette", "Sheer obsidian lace bra")) if is_female else "None"
        und_item = rng.choice(("Crimson silk lace thong", "Sheer black lace panties")) if is_female else rng.choice(("Sleek black silk briefs", "Fitted crimson silk boxer-briefs"))
        clothing_layers = _build_full_clothing_map(
            outerwear="",
            top="",
            bottom="",
            under_top=bra_item,
            under_bottom=und_item,
            footwear="",
            is_female=is_female,
        )
        undergarments = {"bra": bra_item, "underwear": und_item}
        outfit_style = f"{bra_item} and {und_item}" if is_female else und_item
        attrs = {
            "sensitive_spots": phys_spots or "Root of horns (Physical), Base of wings (Physical)",
            "turn_ons": desires_str,
            "desires_and_kinks": desires_str,
            "turn_offs": "None",
            "fetishes": fetish_str,
            "act_likes": act_prefs["likes"],
            "act_dislikes": "",
            "intercourse": "non_virgin",
            "oral": "has_done_and_received_oral",
            "manual": "has_done_and_received_manual",
            "anal": "has_received_anal" if is_female else "has_done_and_received_anal",
            "undergarments": undergarments,
            "body_likes": generate_dynamic_body_preferences(
                hash_val,
                gender=gender,
                stature=stature,
                race=race,
                openness="shameless",
                demeanor=demeanor,
                dynamic=dynamic,
                include_height=True,
                include_physique=True,
                ensure_at_least_one=True,
                zero_dislikes=True,
            )["body_likes"],
            "body_dislikes": [],
        }
        description = (
            f"A sinfully alluring {_describe_age_group_prose(age_group)} {role.lower()} with {distinctive.lower()}, "
            f"lounging effortlessly in {outfit_style.lower()}."
        )

    elif theme == "moon":
        race = "human"
        role = "Moonlit Maiden" if is_female else "Moonlit Scholar"
        skin_color = rng.choice(_MOON_FAIR_SKINS)
        eye_color = rng.choice(_MOON_EYE_COLORS)
        hair_color = rng.choice(_MOON_HAIR_COLORS)
        if is_female:
            physique = rng.choice(("Slim", "Average", "Voluptuous"))
            stature = rng.choice(_MOON_FEMALE_STATURES)
            breast_size = rng.choice(_MOON_FEMALE_BREASTS)
            penis_size = ""
        else:
            physique = rng.choice(("Average", "Muscular"))
            stature = rng.choice(_MOON_MALE_STATURES)
            breast_size = ""
            penis_size = rng.choice(_MOON_MALE_PP)
        rear_size = roll_dynamic_rear_size(physique=physique, gender=gender, race="human", hash_val=hash_val)
        if partner_idx == 0:
            # Primary Moonlit Chamber partner guarantees Hidden Fire (prude + Devoted/Voracious)
            dynamic = format_dynamic_display(
                rng.choice(
                    (
                        INTIMATE_DYNAMIC_TEMPLATES[5],  # Devoted
                        INTIMATE_DYNAMIC_TEMPLATES[3],  # Voracious
                    )
                )
            )
            demeanor = format_demeanor_display(rng.choice((dem_pool[1], dem_pool[2], dem_pool[5])))  # Tender / Composed / Bashful
            openness = "prude"
        else:
            dynamic = format_dynamic_display(
                rng.choice(
                    (
                        INTIMATE_DYNAMIC_TEMPLATES[2],  # Surrendering
                        INTIMATE_DYNAMIC_TEMPLATES[4],  # Unhurried
                        INTIMATE_DYNAMIC_TEMPLATES[5],  # Devoted
                    )
                )
            )
            demeanor = format_demeanor_display(rng.choice((dem_pool[1], dem_pool[2], dem_pool[5])))  # Tender / Composed / Bashful
            openness = rng.choice(("prude", "moderate"))
        attrs = generate_dynamic_intimate_attributes(
            hash_val=hash_val,
            race="human",
            gender=gender,
            dynamic=dynamic,
            demeanor=normalize_demeanor_id(demeanor),
            stature=stature,
            openness=openness,
            is_virgin_override=True,
        )
        # Strict true virgin invariant across all 4 experience tracks
        attrs["intercourse"] = "virgin"
        attrs["oral"] = "inexperienced"
        attrs["manual"] = "inexperienced"
        attrs["anal"] = "inexperienced"

        if is_female:
            out = "silver-embroidered astral cloak"
            top = "moonlit silk mage blouse"
            bot = "flowing starlight enchanted skirt"
            bra = "soft ivory lace bralette"
            und = "delicate ivory silk panties"
        else:
            out = "silver-trimmed starlight mage coat"
            top = "high-collared lunar silk tunic"
            bot = "midnight astral formal trousers"
            bra = "None"
            und = "dark cotton comfort briefs"
        clothing_layers = _build_full_clothing_map(
            outerwear=out,
            top=top,
            bottom=bot,
            under_top=bra,
            under_bottom=und,
            footwear="Soft moon-silk slippers",
            is_female=is_female,
        )
        undergarments = {"bra": bra, "underwear": und}
        outfit_style = f"{out}, {top}, {bot}"
        description = (
            f"A fair-skinned human veiled in moonlit grace, dressed in {outfit_style}, "
            f"gazing back with tender, untouched devotion."
        )

    elif theme == "lounge":
        race = str(player_race or "human").strip() or "human"
        role = "Lounge Companion"
        stature = roll_dynamic_stature(race=race, gender=gender, seed=hash_val)
        if stature not in STATURE_TIERS:
            stature = "average"
        physique = roll_dynamic_physique(gender=gender, stature=stature, race=race, seed=hash_val)
        dynamic = format_dynamic_display(rng.choice(INTIMATE_DYNAMIC_TEMPLATES))
        demeanor = format_demeanor_display(rng.choice(dem_pool))
        if partner_total == 1:
            use_thrill = (hash_val % 2 == 0)
        elif partner_idx == 0:
            use_thrill = False
        elif partner_idx == 1:
            use_thrill = True
        else:
            use_thrill = (hash_val % 2 == 0)

        if use_thrill:
            openness = "bold" if (partner_total == 1 or hash_val % 3 != 0) else "shameless"
        elif partner_total >= 2 and partner_idx == 0:
            openness = "moderate"
        elif partner_total == 1:
            openness = "moderate"
        else:
            openness = rng.choice(("moderate", "bold", "shameless"))

        if is_female:
            breast_size = roll_dynamic_breast_size(physique=physique, hash_val=hash_val)
            penis_size = ""
        else:
            breast_size = ""
            penis_size = roll_dynamic_penis_size(stature=stature, race=race, hash_val=hash_val)
        rear_size = roll_dynamic_rear_size(physique=physique, gender=gender, race=race, hash_val=hash_val)
        attrs = generate_dynamic_intimate_attributes(
            hash_val=hash_val,
            race=race,
            gender=gender,
            dynamic=normalize_dynamic_id(dynamic),
            demeanor=normalize_demeanor_id(demeanor),
            stature=stature,
            openness=openness,
        )
        if use_thrill:
            _set_public_thrill_attrs(attrs)
        elif (partner_total == 1) or (partner_idx == 0):
            _sanitize_strict_discretion_attrs(attrs)
        clothing_layers, outfit_style = _pick_lounge_clothing(is_female, rng)
        undergarments = {
            "bra": clothing_layers[SLOT_UNDER_TOP]["item_name"],
            "underwear": clothing_layers[SLOT_UNDER_BOTTOM]["item_name"],
        }
        description = (
            f"An alluring {_describe_age_group_prose(age_group)} {'gentleman' if is_male else 'woman'} dressed in {outfit_style}, "
            f"leaning close across the candlelit Velvet Lounge banquette."
        )

    else:  # "japanese"
        race = _resolve_jp_species(species_key)
        is_full_beast = race.startswith("beastfolk:")
        animal_lbl = "Cat" if "cat" in race else "Fox"
        role = f"{'Full ' if is_full_beast else 'Half-'}{animal_lbl} Companion"
        if is_full_beast:
            coat_color = rng.choice(_JP_BEAST_COATS)
            distinctive = (
                f"Alert plush {animal_lbl.lower()} ears, velvety {coat_color.lower()} covering their body, "
                f"and an expressive swaying {animal_lbl.lower()} tail"
            )
        else:
            distinctive = (
                f"Soft twitching {animal_lbl.lower()} ears atop their head and a sleek, "
                f"swaying {animal_lbl.lower()} tail"
            )

        if is_female:
            physique = rng.choice(("Slim", "Voluptuous"))
            stature = rng.choice(_JP_FEMALE_STATURES)
            breast_size = rng.choice(_JP_FEMALE_BREASTS)
            penis_size = ""
        else:
            physique = "Muscular"
            stature = rng.choice(_JP_MALE_STATURES)
            breast_size = ""
            penis_size = rng.choice(_JP_MALE_PP)
        rear_size = roll_dynamic_rear_size(physique=physique, gender=gender, race=race, hash_val=hash_val)
        if partner_idx == 0:
            # Primary Japanese Suite partner guarantees All-Talk Tease (bold + Bashful or Surrendering + intercourse virgin)
            openness = "bold"
            if hash_val % 2 == 0:
                demeanor = format_demeanor_display(dem_pool[5])  # Bashful
                dynamic = format_dynamic_display(rng.choice(INTIMATE_DYNAMIC_TEMPLATES))
            else:
                dynamic = format_dynamic_display(INTIMATE_DYNAMIC_TEMPLATES[2])  # Surrendering
                demeanor = format_demeanor_display(rng.choice(dem_pool))
        else:
            dynamic = format_dynamic_display(rng.choice(INTIMATE_DYNAMIC_TEMPLATES))
            demeanor = format_demeanor_display(rng.choice(dem_pool))
            openness = rng.choice(("moderate", "bold"))
        attrs = generate_dynamic_intimate_attributes(
            hash_val=hash_val,
            race=race,
            gender=gender,
            dynamic=dynamic,
            demeanor=normalize_demeanor_id(demeanor),
            stature=stature,
            openness=openness,
        )
        if partner_idx == 0:
            attrs["intercourse"] = "virgin"
        robe_top = rng.choice(
            (
                "loosely belted crimson silk yukata robe",
                "parted midnight silk kimono robe",
                "sheer-collared sakura silk yukata",
            )
        )
        robe_bot = "parted silk yukata hem"
        clothing_layers = _build_full_clothing_map(
            outerwear="",
            top=robe_top,
            bottom=robe_bot,
            under_top="None (Bra-less)",
            under_bottom="None (Commando)",
            footwear="",
            is_female=is_female,
        )
        undergarments = {"bra": "None (Bra-less)", "underwear": "None (Commando)"}
        outfit_style = f"{robe_top} (worn commando with no underwear)"
        description = (
            f"An alluring {'full beastfolk' if is_full_beast else 'kemonomimi half-beast'} with "
            f"{distinctive.lower()}, loosely draped in a suggestive {robe_top} with nothing underneath."
        )

    asset_str = penis_size if is_male else breast_size
    asset_tier = "large" if "large" in asset_str.lower() or "dd" in asset_str.lower() or "d-cup" in asset_str.lower() else (
        "huge" if "huge" in asset_str.lower() or "massive" in asset_str.lower() or "e-cup" in asset_str.lower() or "f-cup" in asset_str.lower() else "average"
    )
    asset_tex = roll_dynamic_asset_texture(
        seed_val=hash_val,
        gender="male" if is_male else "female",
        race=race,
        physique=physique,
        demeanor=demeanor,
        size_tier=asset_tier,
    )
    rear_tex = roll_dynamic_rear_texture(
        hash_val=hash_val,
        size_tier="large" if rear_size.lower() == "plump" else ("huge" if rear_size.lower() == "bountiful" else "average"),
        physique=physique,
        gender=gender,
        race=race,
    )

    body_likes = list(attrs.get("body_likes") or [])
    body_dislikes = [] if theme == "succubus" else list(attrs.get("body_dislikes") or [])

    from mechanics.intimacy.preferences import normalize_intimate_preferences as _norm_dr_prefs

    _eff_act_dislikes = "" if theme == "succubus" else str(attrs.get("act_dislikes") or "")
    _eff_turn_offs = "None" if theme == "succubus" else str(attrs.get("turn_offs") or "")
    _u_dr_prefs = _norm_dr_prefs(
        {
            **attrs,
            "act_dislikes": _eff_act_dislikes,
            "turn_offs": _eff_turn_offs,
        },
        gender=gender,
    )
    if theme == "succubus":
        _u_dr_prefs["dislikes"] = []
        _u_dr_prefs["hard_limits"] = []

    appearance: dict[str, Any] = {
        "gender": gender,
        "race": race,
        "age_group": age_group,
        "hair_color": hair_color,
        "hair_style": hair_style,
        "hair_length": hair_len,
        "eye_color": eye_color,
        "skin_color": skin_color,
        **({"coat_color": coat_color} if coat_color else {}),
        "stature": stature,
        "physique": physique,
        "distinctive_features": distinctive,
        "outfit_style": outfit_style,
        **({"breast_size": breast_size} if is_female else {}),
        **({"penis_size": penis_size} if is_male else {}),
        "asset_texture": asset_tex,
        "rear_size": rear_size,
        "rear_texture": rear_tex,
        "sensitive_spots": sanitize_sensitive_spots_for_species(
            str(attrs.get("sensitive_spots") or ""),
            race=race,
            distinctive_features=distinctive,
        ),
        "turn_ons": str(attrs.get("turn_ons") or ""),
        "desires_and_kinks": str(attrs.get("desires_and_kinks") or attrs.get("turn_ons") or ""),
        "fetishes": str(attrs.get("fetishes") or "None (Vanilla)"),
        "act_likes": str(attrs.get("act_likes") or ""),
        "act_dislikes": _eff_act_dislikes,
        "turn_offs": _eff_turn_offs,
        "intimate_preferences": copy.deepcopy(_u_dr_prefs),
        "intimate_demeanor": format_demeanor_display(demeanor),
        "intimate_dynamic": format_dynamic_display(dynamic),
        "erotic_openness": openness,
        "openness": openness,
        "openness_label": format_openness_display(openness),
        "predetermined_intercourse": str(attrs.get("intercourse") or "virgin"),
        "intercourse_experience": str(attrs.get("intercourse") or "virgin"),
        "oral_experience": str(attrs.get("oral") or "inexperienced"),
        "manual_experience": str(attrs.get("manual") or "inexperienced"),
        "anal_experience": str(attrs.get("anal") or "inexperienced"),
        "undergarments": undergarments,
        "bra": undergarments.get("bra", ""),
        "underwear": undergarments.get("underwear", ""),
        "body_likes": body_likes,
        "body_dislikes": body_dislikes,
        **({"height_pref_seeded": True, "physique_pref_seeded": True, "zero_intimate_dislikes": True} if theme == "succubus" else {}),
        **_all_disclosure_flags(),
    }

    intimate_profile: dict[str, Any] = {
        "sensitive_spots": appearance["sensitive_spots"],
        "turn_ons": appearance["turn_ons"],
        "desires_and_kinks": appearance["desires_and_kinks"],
        "fetishes": appearance["fetishes"],
        "act_likes": appearance["act_likes"],
        "act_dislikes": appearance["act_dislikes"],
        "turn_offs": appearance["turn_offs"],
        "intimate_preferences": copy.deepcopy(_u_dr_prefs),
        **({"zero_intimate_dislikes": True} if theme == "succubus" else {}),
        "intimate_demeanor": format_demeanor_display(demeanor),
        "intimate_dynamic": format_dynamic_display(dynamic),
        "erotic_openness": openness,
        "undergarments": copy.deepcopy(undergarments),
        "bra": undergarments.get("bra", ""),
        "underwear": undergarments.get("underwear", ""),
        "predetermined_intercourse": appearance["intercourse_experience"],
        "tracks": {
            "intercourse": appearance["intercourse_experience"],
            "oral": appearance["oral_experience"],
            "manual": appearance["manual_experience"],
            "anal": appearance["anal_experience"],
        },
        "disclosure_flags": _all_disclosure_flags(),
    }

    if is_same_gender:
        description = f"{description} Drawn closely to both you and the others with mutual desire."

    return {
        "name": name,
        "gender": gender,
        "is_same_gender": is_same_gender,
        "race": race,
        "role": role,
        "age_group": age_group,
        "description": description,
        "appearance": appearance,
        "intimate_profile": intimate_profile,
        "clothing_layers": clothing_layers,
        "outfit_style": outfit_style,
    }


def _seed_succubus_past_events(
    *,
    session_id: int,
    npc_id: str,
    partner_gender: str,
    conn: Any,
) -> None:
    is_fem = is_female_gender(partner_gender)
    record_intimate_event(
        session_id=session_id,
        character_id=npc_id,
        partner_name="Dorian",
        act_type="intercourse",
        direction="mutual",
        partner_role="Past Lover",
        turn_number=0,
        event_origin="past_history",
        is_physical=True,
        count=8,
        climax_count=8,
        narrative_summary="Past History: Countless passionate nights with past lovers.",
        character_gender=partner_gender,
        conn=conn,
    )
    record_intimate_event(
        session_id=session_id,
        character_id=npc_id,
        partner_name="Selene",
        act_type="oral",
        direction="mutual",
        partner_role="Former Fling",
        turn_number=0,
        event_origin="past_history",
        is_physical=True,
        count=6,
        climax_count=5,
        narrative_summary="Past History: Shared enthusiastic oral intimacy.",
        character_gender=partner_gender,
        conn=conn,
    )
    record_intimate_event(
        session_id=session_id,
        character_id=npc_id,
        partner_name="Kaelen",
        act_type="manual",
        direction="mutual",
        partner_role="Former Fling",
        turn_number=0,
        event_origin="past_history",
        is_physical=True,
        count=7,
        climax_count=4,
        narrative_summary="Past History: Extensive hands-on teasing and mutual stimulation.",
        character_gender=partner_gender,
        conn=conn,
    )
    record_intimate_event(
        session_id=session_id,
        character_id=npc_id,
        partner_name="Vex",
        act_type="anal",
        direction="receive" if is_fem else "mutual",
        partner_role="Former Lover",
        turn_number=0,
        event_origin="past_history",
        is_physical=True,
        count=4,
        climax_count=3,
        narrative_summary="Past History: Experienced in adventurous backdoor intimacy.",
        character_gender=partner_gender,
        conn=conn,
    )


def spawn_desire_room_partners(
    session_id: int,
    *,
    theme: str,
    count_key: str,
    player_char: dict[str, Any] | None,
    scenario: str,
    species_key: str = "",
    turn_number: int = 1,
    conn: Any = None,
) -> list[dict[str, Any]]:
    """Create 1–3 room-specific partners with max affinity, revealed dossiers, and themed outfits."""
    from mechanics.social.relationships.relationships_engine import MAX_RELATIONSHIP
    from mechanics.world.presence.schedule_blocks import get_time_block_key

    eff_sid = int(session_id or 0)
    if eff_sid <= 0:
        raise ValueError("Valid session_id required to spawn Room of Desires partners.")

    pc = player_char if isinstance(player_char, dict) else {}
    p_app = _extract_pc_appearance_dict(pc)
    player_gender = str(pc.get("gender") or pc.get("sex") or p_app.get("gender") or "male").strip()
    player_race = str(pc.get("race") or p_app.get("race") or "human").strip() or "human"
    player_name = str(pc.get("name") or "").strip()

    seed_material = f"desire_spawn:{eff_sid}:{theme}:{count_key}:{species_key}:{turn_number}:{random.getrandbits(32)}"

    gender_seq = _resolve_gender_sequence(player_gender, count_key)
    existing_contacts = db.get_contacts(eff_sid, resolve_relations=False, ensure_scene=False) or []
    used_names_low: set[str] = {
        str(c.get("name") or "").strip().lower()
        for c in existing_contacts
        if isinstance(c, dict) and c.get("name")
    }
    if player_name:
        used_names_low.add(player_name.lower())
    used_tokens_low: set[str] = {
        tok
        for nm in used_names_low
        for tok in nm.split()
        if len(tok) >= 2
    }

    phys_state = materialize_session_physical_state(eff_sid, conn=conn)
    if not isinstance(phys_state, dict):
        phys_state = {}
    phys_actors = dict(phys_state.get("actors") or {})

    spawned: list[dict[str, Any]] = []
    for idx, (g_label, is_same) in enumerate(gender_seq):
        p_hash = int(hashlib.md5(f"{seed_material}:{idx}".encode("utf-8")).hexdigest()[:12], 16)
        p_rng = random.Random(p_hash)
        age_group = _resolve_similar_age_group(pc, p_rng)
        p_name = _pick_unique_partner_name(
            theme=theme,
            gender=g_label,
            scenario=scenario,
            used_names_low=used_names_low,
            used_tokens_low=used_tokens_low,
            rng=p_rng,
            seed_base=p_hash,
        )
        slug = canonical_actor_key(p_name) or f"partner_{idx + 1}"
        npc_id = f"desire_{slug}"

        prof = _generate_partner_profile(
            name=p_name,
            gender=g_label,
            is_same_gender=is_same,
            theme=theme,
            species_key=species_key,
            age_group=age_group,
            player_race=player_race,
            scenario=scenario,
            hash_val=p_hash,
            rng=p_rng,
            partner_idx=idx,
            partner_total=len(gender_seq),
        )

        basic_info = {
            "role": prof["role"],
            "description": prof["description"],
            "gender": g_label,
            "race": prof["race"],
            "age_group": age_group,
            "is_desire_room_partner": True,
            "desire_room_theme": theme,
            "desire_room_all_inclusive": (count_key == "2_1"),
            "met_in_person": True,
        }

        created = db.upsert_contact(
            session_id=eff_sid,
            npc_id=npc_id,
            name=p_name,
            character_id=int(pc.get("id") or 0),
            basic_info=basic_info,
            delta_score=MAX_RELATIONSHIP,
            track="romantic",
            race=prof["race"],
            gender=g_label,
            appearance=prof["appearance"],
            intimate_profile=prof["intimate_profile"],
            scenario=scenario,
        )
        actual_npc_id = str((created or {}).get("npc_id") or npc_id)
        if theme == "succubus":
            with db.get_conn() if conn is None else _null_ctx(conn) as c_ev:
                existing_evs = c_ev.execute(
                    "SELECT COUNT(*) FROM intimate_events WHERE session_id=? AND character_id=? AND event_origin='past_history'",
                    (eff_sid, actual_npc_id),
                ).fetchone()
                if not existing_evs or int(existing_evs[0] or 0) < 4:
                    _seed_succubus_past_events(
                        session_id=eff_sid,
                        npc_id=actual_npc_id,
                        partner_gender=g_label,
                        conn=c_ev,
                    )

        robe_layers = copy.deepcopy(prof["clothing_layers"])
        entry_stage = DESIRE_ROOM_THEME_ENTRY_STAGE.get(theme, "S1")
        init_drive_state = "wants_romance" if entry_stage == "S1" else "lustful"
        if theme == "lounge":
            partner_posture = (
                "sitting close on the velvet banquette"
                if idx == 0
                else "lounging across the velvet banquette"
            )
        else:
            partner_posture = (
                "kneeling close on the bed" if idx == 0 else "lounging beside the bed"
            )
        phys_actors[p_name] = {
            "actor_type": "npc",
            "posture": partner_posture,
            "current_action": "Flirting closely",
            "holding": "Empty hands",
            "stance": "Warm & Affectionate",
            "composure": "composed",
            "is_wet": False,
            "is_bloodied": False,
            "climax_count": 0,
            "in_refractory": False,
            "tether_type": "none",
            "tether_partner": "",
            "active_outfit_preset": "desire_room_theme",
            "wardrobe_meta": {
                "base_preset": "desire_room_theme",
                "desire_room_locked": True,
                "theme": theme,
            },
            "clothing": copy.deepcopy(robe_layers),
            "canonical_outfit": robe_layers,
        }

        spawned.append(
            {
                "name": p_name,
                "npc_id": actual_npc_id,
                "gender": g_label,
                "race": prof["race"],
                "role": prof["role"],
                "disposition": "friendly",
                "description": prof["description"],
                "appearance": prof["appearance"],
                "is_desire_room_partner": True,
                "desire_room_theme": theme,
                "is_same_gender_group_member": is_same,
                "visible_drive_state": init_drive_state,
            }
        )

    phys_state["actors"] = phys_actors
    entry_stage_seed = DESIRE_ROOM_THEME_ENTRY_STAGE.get(theme, "S1")
    drive_state_seed = "wants_romance" if entry_stage_seed == "S1" else "lustful"
    drive_heat_seed = 45 if theme == "moon" else (50 if entry_stage_seed == "S1" else 75)
    with db.get_conn() if conn is None else _null_ctx(conn) as c_sync:
        sess_time_row = c_sync.execute(
            "SELECT current_day, current_minute FROM sessions WHERE id = ?",
            (eff_sid,),
        ).fetchone()
        curr_day = int((sess_time_row["current_day"] if sess_time_row else 1) or 1)
        curr_min_raw = sess_time_row["current_minute"] if sess_time_row else 480
        curr_min = int(480 if curr_min_raw is None else curr_min_raw)
        block_key = get_time_block_key(curr_min)
        for p_entry in spawned:
            seed_drive = {
                "state": drive_state_seed,
                "s0_drive": "none",
                "day": curr_day,
                "block_key": block_key,
                "heat": drive_heat_seed,
                "cooldown_until_block": "",
                "confession_cooldown_until_day": 0,
                "phone_prime": "none",
                "phone_prime_day": 0,
                "last_bid_turn": 0,
            }
            db.upsert_npc_drive_state(
                eff_sid,
                str(p_entry["npc_id"]),
                seed_drive,
                turn_updated=turn_number,
                conn=c_sync,
            )
        sync_state_dict_to_db(eff_sid, phys_state, conn=c_sync)
    db.uow_cache_set(("phys_state", eff_sid), phys_state)

    return spawned


def list_eligible_desire_summon_contacts(
    session_id: int,
    *,
    player_char: dict[str, Any] | None = None,
    session: dict[str, Any] | None = None,
    conn: Any = None,
) -> list[dict[str, Any]]:
    """Return existing campaign contacts eligible to be summoned into the Room of Desires."""
    eff_sid = int(session_id or 0)
    if not eff_sid:
        return []

    sess = session if isinstance(session, dict) else (db.get_session(eff_sid) or {})
    pc = player_char if isinstance(player_char, dict) else None
    if pc is None:
        try:
            pc = dict(db.get_session_player_character(sess or eff_sid) or {})
        except Exception:
            pc = {}
    pc = pc or {}
    pc_id = int(pc.get("id") or 0)
    scenario = str(sess.get("scenario") or "")

    raw_d_state = sess.get("desire_room_state")
    if isinstance(raw_d_state, str):
        try:
            raw_d_state = json.loads(raw_d_state)
        except Exception:
            raw_d_state = {}
    d_state = raw_d_state if isinstance(raw_d_state, dict) else {}
    active_partner_ids = {
        str(x).strip().lower()
        for x in (d_state.get("partner_npc_ids") or [])
        if str(x).strip()
    }

    raw_contacts = db.get_contacts(
        eff_sid,
        character_id=pc_id,
        resolve_relations=True,
        ensure_scene=False,
    )
    dedup_by_npc_id: dict[str, dict[str, Any]] = {}
    for c in raw_contacts or []:
        if not isinstance(c, dict):
            continue
        nid_low = str(c.get("npc_id") or "").strip().lower()
        if not nid_low:
            continue
        prev = dedup_by_npc_id.get(nid_low)
        if prev is None or (pc_id and int(c.get("character_id") or 0) == pc_id):
            dedup_by_npc_id[nid_low] = c

    from mechanics.social.drives import evaluate_drive_eligibility
    from mechanics.social.relationships.relationships_engine import is_romance_blocked_for_npc

    eligible: list[dict[str, Any]] = []
    for nid_low, c in dedup_by_npc_id.items():
        name = str(c.get("name") or "").strip()
        npc_id = str(c.get("npc_id") or "").strip()
        if not name or not npc_id or nid_low.startswith("desire_"):
            continue
        raw_basic = c.get("basic_info")
        if isinstance(raw_basic, str):
            try:
                raw_basic = json.loads(raw_basic)
            except Exception:
                raw_basic = {}
        basic = raw_basic if isinstance(raw_basic, dict) else {}

        if c.get("is_desire_room_partner") or basic.get("is_desire_room_partner"):
            continue
        if is_desire_room_bystander(c):
            continue
        status_low = str(c.get("status") or basic.get("status") or "").strip().lower()
        vital_low = str(c.get("vital_status") or basic.get("vital_status") or "").strip().lower()
        disp_low = str(c.get("disposition") or "").strip().lower()
        if (
            status_low in ("dead", "deceased")
            or vital_low in ("dead", "deceased")
            or disp_low == "deceased"
            or bool(c.get("is_dead") or basic.get("is_dead"))
        ):
            continue
        if is_romance_blocked_for_npc(c, scenario=scenario):
            continue

        elig = evaluate_drive_eligibility(
            c,
            player_char=pc,
            session=sess,
            desire_room_mode=True,
            conn=conn,
        )
        if elig.get("hard_excluded"):
            continue

        eligible.append(
            {
                "npc_id": npc_id,
                "name": name,
                "gender": str(c.get("gender") or basic.get("gender") or ""),
                "race": str(c.get("race") or basic.get("race") or ""),
                "role": str(basic.get("role") or ""),
                "relationship_score": int(c.get("relationship_score") or 0),
                "track": str(c.get("track") or "platonic"),
                "already_summoned": nid_low in active_partner_ids,
            }
        )

    eligible.sort(
        key=lambda item: (
            -int(item.get("relationship_score") or 0),
            str(item.get("name") or "").lower(),
        )
    )
    return eligible


class _null_ctx:
    def __init__(self, obj: Any) -> None:
        self._obj = obj

    def __enter__(self) -> Any:
        return self._obj

    def __exit__(self, *args: Any) -> bool:
        return False
