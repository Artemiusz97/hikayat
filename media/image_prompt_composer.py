"""
media/image_prompt_composer.py
Deterministic tag-based prompt composer for SDXL / Illustrious models.
Converts structured game state (scenario, entities, appearances, poses, clothing, check results,
location hierarchy, active room props, 24-hour clock lighting, weather, and atmospheric mood)
into high-fidelity Danbooru-style prompts and determines optimal dimensions (Portrait vs Wide).
"""
from __future__ import annotations

import re
import logging
from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Optional, Tuple

import db
from content.data_paths import load_calendar_weather_catalog, load_seasonal_mechanics_catalog
from mechanics.intimacy import (
    NSFW_SCENARIOS,
    classify_asset_size_tier,
    classify_rear_size_tier,
    is_feral_rear_excluded,
    normalize_stature_tier,
)
from mechanics.intimacy.desire_room.constants import DESIRE_ROOM_NODE_IDS
from media.intimate_sdxl import (
    compose_intimate_scene_sdxl_block,
    format_accessory_slot_sdxl_tags,
    format_intimate_clothing_sdxl_tags,
    normalize_sdxl_intimate_explicitness,
    normalize_sdxl_intimate_framing,
)
from mechanics.characters.persona import (
    heal_physique_for_context,
    is_female_gender,
    is_male_gender,
    normalize_physique,
)
from mechanics.characters.rosters.roster_tags import (
    AGE_GROUP_ADULT,
    AGE_GROUP_CHILD,
    AGE_GROUP_ELDER,
    AGE_GROUP_MIDDLE_AGED,
    is_child_age_group,
    normalize_age_group,
    resolve_record_age_group,
)
from mechanics.characters.physical_state import (
    canonical_actor_key,
    extract_base_posture,
    find_player_actor_key,
    match_actor_key,
    normalize_holding_is_empty,
)
from mechanics.world.calendar import (
    SPIRIT_REALM_ID,
    evaluate_duo_umbrella_sharing,
    format_sdxl_calendar_weather_tags,
    inspect_actor_weather_readiness,
    is_scene_sheltered_or_indoor,
    normalize_season_key,
    normalize_season_length,
    resolve_calendar_date,
    resolve_current_weather,
    resolve_festivals_for_date,
)

logger = logging.getLogger("hikayat.image_composer")


def _safe_int(value: Any, default: int = 0) -> int:
    if value is None or isinstance(value, bool):
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _safe_float(value: Any, default: float = 0.0) -> float:
    if value is None or isinstance(value, bool):
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default

# Standard SDXL / Illustrious Training Bucket Dimensions
DIMENSION_PORTRAIT = "832x1216"
DIMENSION_WIDE = "1216x832"

# Curated universal negative prompt for Danbooru / SDXL / Illustrious
DEFAULT_NEGATIVE_PROMPT = (
    "lowres, bad anatomy, bad hands, missing fingers, extra digits, fewer digits, cropped, "
    "text, error, watermark, signature, username, blurry, artist name, pov hand, disembodied hand, "
    "extra limbs, mutated anatomy, worst quality, low quality, jpeg artifacts, normal quality"
)

# Base quality tokens always prepended
BASE_QUALITY_TOKENS = "masterpiece, best quality, very aesthetic, absurdres"

# Scenario-specific base style tokens (strictly aesthetic/style, NOT entity species)
SCENARIO_STYLE_TOKENS = {
    "high_school_drama": "anime, visual novel cg, cel shaded, clean lineart, vibrant anime colors, key visual",
    "furry_high_school_drama": "anime, visual novel cg, cel shaded, clean lineart, vibrant anime colors, key visual",
    "nsfw_high_school_drama": "anime, visual novel cg, cel shaded, clean lineart, vibrant anime colors, key visual",
    "nsfw_furry_high_school_drama": "anime, visual novel cg, cel shaded, clean lineart, vibrant anime colors, key visual",
    "fantasy": "fantasy anime, visual novel cg, digital media, clean lineart, atmospheric lighting, key visual",
    "isekai_fantasy": "fantasy anime, visual novel cg, digital media, clean lineart, atmospheric lighting, key visual",
    "nsfw_isekai_fantasy": "fantasy anime, visual novel cg, digital media, clean lineart, atmospheric lighting, key visual",
    "dark_fantasy": "dark fantasy anime, visual novel cg, moody cinematic lighting, intricate shadows, clean lineart",
    "cyberpunk": "cyberpunk anime, sci-fi anime, neon lighting, clean lineart, futuristic city visual novel cg",
    "sci_fi": "sci-fi anime, space opera aesthetic, clean lineart, visual novel cg, futuristic lighting",
    "steampunk": "steampunk anime, victorian aesthetic, brass and steam, visual novel cg, clean lineart",
}
DEFAULT_STYLE_TOKENS = "anime, visual novel cg, cel shaded, clean lineart, vibrant colors"


@dataclass
class ComposedImagePrompt:
    prompt: str
    negative_prompt: str
    size: str
    orientation: str  # "portrait" | "wide"
    focal_npc: Optional[str] = None
    character_count: int = 0


def _clean_tag(tag: str) -> str:
    """Cleans up redundant spaces and trailing punctuation for Danbooru tags."""
    if not tag:
        return ""
    t = tag.strip().strip(",").strip(".").strip()
    return t.lower()


_ENEMY_JSON_TAG_RE = re.compile(r"\[[A-Z0-9_]*_JSON\](?:\s*\{[^}]*\})?", re.IGNORECASE)
_ENEMY_STAT_TOKEN_RE = re.compile(
    r"\b(?:ATK|MATK|DT|MDT|M\.?DT|AP|DC|DMG|DEF|EVA|ACC|CRIT|HP|MP)\s*(?:[:=+\-]\s*)?-?\d+(?:\.\d+)?%?(?:\s*/\s*\d+)?"
    r"|\b-?\d+(?:\.\d+)?\s*(?:ATK|MATK|DT|MDT|M\.?DT|AP|DC|HP|MP)\b"
    r"|[+-]?\d+(?:\.\d+)?%",
    re.IGNORECASE,
)

_COMBAT_ENEMY_STRUCTURED_KEYS = frozenset({
    "physiology",
    "body_plan",
    "gear_mode",
    "appearance_cue",
    "visible_gear",
    "affixes",
    "localized_affixes",
    "species_id",
    "lineage_id",
    "npc_identity",
})

_CONSTRUCT_BODY_PLANS = frozenset({"hover_sphere", "turret", "geometric"})
_CONSTRUCT_LINEAGES = frozenset({"robot", "construct"})
_HUMANOID_BODY_PLANS = frozenset({"humanoid", "winged_humanoid", "amorphous_humanoid"})

_BODY_PLAN_EXTRA_TAGS = {
    "winged_humanoid": "wings",
    "amorphous_humanoid": "amorphous",
    "quadruped": "quadruped, beast",
    "arachnid": "spider, arachnid",
    "draconic": "dragon",
    "swarm": "swarm, multiple creatures",
    "blob": "slime",
    "hulking_mass": "giant creature",
}

_AFFIX_ELEMENT_AURA_TAGS = {
    "fire": "fire aura, glowing embers, flames",
    "ice": "frost aura, ice crystals, freezing mist",
    "electric": "lightning aura, electric sparks, crackling electricity",
    "bio": "toxic aura, green poison mist, glowing acid",
    "dark": "dark aura, shadow wisps, purple shadows",
    "holy": "golden aura, holy light, glowing sigils",
    "arcane": "arcane aura, glowing magic runes, violet energy",
    "psychic": "psychic aura, glowing distortion, static shimmer",
    "water": "water aura, swirling mist, cooling vapor",
    "wind": "wind aura, swirling gale, floating debris",
    "earth": "earth aura, mineralized armor, stone fragments",
    "explosive": "volatile sparks, smoke, glowing embers",
}

_SPECIAL_AFFIX_AURA_TAGS = {
    "berserking": "berserk aura, red eyes",
    "armored-plated": "heavy armor plates, reinforced plating",
    "thorns-carapace": "spiked armor, jagged spines",
    "chem-frenzied": "combat stim glow, frantic expression",
    "regenerating": "faint healing glow",
    "phasing": "afterimage, translucent flicker",
    "vampiric": "crimson aura, dark mist",
}


def _sanitize_enemy_prompt_text(raw: Any, *, taboo_rule: str = "", strip_stats: bool = True) -> str:
    """Strip internal JSON tags, taboo phrases, and (optionally) numeric stat/percent tokens."""
    if not isinstance(raw, str):
        return ""
    text = raw.strip()
    if not text:
        return ""
    if taboo_rule and len(taboo_rule) >= 4:
        text = re.sub(re.escape(taboo_rule), "", text, flags=re.IGNORECASE)
    text = _ENEMY_JSON_TAG_RE.sub("", text)
    if strip_stats:
        text = _ENEMY_STAT_TOKEN_RE.sub("", text)
    text = re.sub(r"\s*,\s*,+", ", ", text)
    text = re.sub(r"\s+", " ", text).strip(" ,;:-—.")
    return text


def _build_combat_enemy_prompt_parts(enemy: Any) -> Tuple[str, str, str, str]:
    """Return `(subject_tags, visual_tags, gear_tags, aura_tags)` from a 5-pillar enemy dict."""
    if not isinstance(enemy, Mapping):
        raw_name = _clean_tag(_sanitize_enemy_prompt_text(str(enemy), strip_stats=False))
        return "1monster, combat scene, battle stance", f"{raw_name}, glowing eyes, aggressive expression, action pose", "", ""

    taboo_raw = enemy.get("taboo_rule")
    if not taboo_raw and isinstance(enemy.get("taboo"), Mapping):
        taboo_raw = enemy["taboo"].get("taboo_rule")
    taboo_rule = str(taboo_raw or "").strip()

    is_structured = any(k in enemy for k in _COMBAT_ENEMY_STRUCTURED_KEYS)
    phys = enemy.get("physiology") if isinstance(enemy.get("physiology"), Mapping) else {}
    body_plan = str(phys.get("body_plan") or enemy.get("body_plan") or "").strip().lower()
    lineage = str(phys.get("lineage") or enemy.get("lineage_id") or "").strip().lower()
    gear_mode = str(enemy.get("gear_mode") or "").strip().lower()
    npc_id = enemy.get("npc_identity") if isinstance(enemy.get("npc_identity"), Mapping) else {}
    gender_raw = str(npc_id.get("gender") or enemy.get("gender") or "").strip().lower()

    raw_cats = enemy.get("categories") or enemy.get("category") or ()
    if isinstance(raw_cats, str):
        categories = {raw_cats.strip().lower()} if raw_cats.strip() else set()
    elif isinstance(raw_cats, (list, tuple, set, frozenset)):
        categories = {str(c).strip().lower() for c in raw_cats if str(c).strip()}
    else:
        categories = set()

    e_name_clean = _sanitize_enemy_prompt_text(str(enemy.get("name") or "Enemy"), taboo_rule=taboo_rule, strip_stats=False)
    species_label_clean = _sanitize_enemy_prompt_text(str(enemy.get("species_label") or ""), taboo_rule=taboo_rule)
    e_species = _clean_tag(
        species_label_clean
        or e_name_clean.replace("Warrior", "").replace("Scout", "").replace("Leader", "")
    )
    name_probe = f"{e_name_clean} {enemy.get('species_id') or ''} {species_label_clean}".lower()

    # 1. Chassis-accurate subject tags (constructs checked before humanoid for humanoid robots/automatons).
    if (
        body_plan in _CONSTRUCT_BODY_PLANS
        or lineage in _CONSTRUCT_LINEAGES
        or bool(categories & {"robot", "construct", "mech", "drone"})
    ):
        if body_plan == "hover_sphere" or "drone" in name_probe:
            subject_base = "drone, robot"
        elif body_plan == "turret" or "mech" in name_probe or lineage == "construct":
            subject_base = "mecha, robot"
        else:
            subject_base = "robot, mecha"
        subject_tags = f"{subject_base}, combat scene, battle stance"
    elif body_plan in _HUMANOID_BODY_PLANS:
        if gender_raw in ("female", "f", "woman", "girl"):
            subj = "1girl"
        elif gender_raw in ("male", "m", "man", "boy"):
            subj = "1boy"
        else:
            subj = "1person"
        extra_bp = _BODY_PLAN_EXTRA_TAGS.get(body_plan, "")
        subject_tags = _join_tags(subj, extra_bp, "combat scene, battle stance")
    elif body_plan or lineage or categories:
        extra_bp = _BODY_PLAN_EXTRA_TAGS.get(body_plan, "")
        subject_tags = _join_tags("1monster, creature", extra_bp, "combat scene, battle stance")
    else:
        subject_tags = "1monster, combat scene, battle stance"

    # 2. Qualitative appearance traits (fallback glowing eyes only for legacy minimal dicts).
    app_cue_raw = _sanitize_enemy_prompt_text(enemy.get("appearance_cue"), taboo_rule=taboo_rule)
    cue_tokens = [
        _clean_tag(tok)
        for tok in re.split(r"[,;\u2014]+", app_cue_raw)
        if _clean_tag(tok)
    ]
    if cue_tokens:
        visual_tags = _join_tags(e_species, *cue_tokens, "aggressive expression, action pose")
    elif not is_structured:
        visual_tags = _join_tags(e_species, "glowing eyes, aggressive expression, action pose")
    else:
        visual_tags = _join_tags(e_species, "aggressive expression, action pose")

    # 3. Visible gear tags strictly for armed/hybrid foes (omit weapon tags on anatomical beasts).
    gear_parts: List[str] = []
    if gear_mode in ("armed", "hybrid"):
        vg = enemy.get("visible_gear") if isinstance(enemy.get("visible_gear"), Mapping) else {}
        weapon_t = _clean_tag(_sanitize_enemy_prompt_text(vg.get("weapon"), taboo_rule=taboo_rule))
        offhand_t = _clean_tag(_sanitize_enemy_prompt_text(vg.get("offhand"), taboo_rule=taboo_rule))
        armor_t = _clean_tag(_sanitize_enemy_prompt_text(vg.get("armor"), taboo_rule=taboo_rule))
        if weapon_t:
            gear_parts.append(f"holding {weapon_t}")
        if offhand_t:
            gear_parts.append(f"holding {offhand_t}")
        if armor_t:
            gear_parts.append(f"wearing {armor_t}")
    gear_tags = _join_tags(*gear_parts)

    # 4. Elemental and special affix aura tags.
    aura_parts: List[str] = []
    raw_affixes = enemy.get("affixes") or enemy.get("localized_affixes") or ()
    if isinstance(raw_affixes, str):
        raw_affixes = (raw_affixes,)
    if raw_affixes:
        from mechanics.enemies.catalog import get_affix
        for raw_a in raw_affixes:
            tok = str(raw_a or "").strip()
            if not tok:
                continue
            aff_entry = get_affix(tok)
            elem_key = ""
            aff_id_low = tok.lower()
            if isinstance(aff_entry, Mapping):
                elem_key = str(aff_entry.get("element") or "").strip().lower()
                aff_id_low = str(aff_entry.get("affix_id") or tok).strip().lower()
            if elem_key and elem_key in _AFFIX_ELEMENT_AURA_TAGS:
                aura_parts.append(_AFFIX_ELEMENT_AURA_TAGS[elem_key])
            if aff_id_low in _SPECIAL_AFFIX_AURA_TAGS:
                aura_parts.append(_SPECIAL_AFFIX_AURA_TAGS[aff_id_low])
    aura_tags = _join_tags(*aura_parts)
    return subject_tags, visual_tags, gear_tags, aura_tags


def _join_tags(*parts: Any) -> str:
    """Joins non-empty tag strings with comma separators without duplicates."""
    clean_parts: List[str] = []
    for p in parts:
        if not p:
            continue
        if isinstance(p, (list, tuple)):
            for item in p:
                ct = _clean_tag(str(item))
                if ct and ct not in clean_parts:
                    clean_parts.append(ct)
        else:
            ct = _clean_tag(str(p))
            if ct and ct not in clean_parts:
                clean_parts.append(ct)
    return ", ".join(clean_parts)


def format_species_tags(race: str = "", species: str = "", bio: str = "") -> str:
    """
    Formats the character species according to user specification:
    - Full Beastfolk: 'anthro, kemono, <species>'
    - Half Beast / Hybrid: 'human, <species> ears, <species> tail'
    - Human: 'human'
    - Elf: 'elf, pointy ears'
    - Dwarf: 'dwarf'
    - Goblin: 'goblin, green skin, pointy ears'
    - Demon: 'demon horns, demon tail'
    """
    r_low = (race or "").strip().lower()
    s_low = (species or "").strip().lower()
    b_low = (bio or "").strip().lower()
    combined = f"{r_low} {s_low} {b_low}"

    if r_low == "orang_bunian" or "bunian" in r_low:
        return "elf, pointy ears, luminous fair skin, slender graceful figure"
    if r_low == "kitsune:myobu_fox":
        return "feral, quadruped, spirit fox, multiple tails, foxfire wisps"
    if r_low in ("kitsune:humanoid", "kitsune"):
        return "human, kemonomimi, fox ears, multiple tails, fox tail"
    if r_low in ("ghoul:canid", "al_ghul:canid"):
        sp_tok = (s_low or "jackal").strip().replace(" ", "_")
        from mechanics.characters.folklore_ghoul import CANID_SPECIES_SDXL_TAGS, normalize_canid_species
        norm_sp = normalize_canid_species(sp_tok, seed=f"{s_low}:{b_low}")
        return CANID_SPECIES_SDXL_TAGS.get(norm_sp, "feral, quadruped, dark canid hound, glowing pale eyes")
    if r_low in ("ghoul:humanoid", "al_ghul:humanoid", "al_ghul"):
        return "human, pale porcelain skin, subtle sharp fangs, glowing eyes"

    # Extract animal species name if prefixed with beastfolk: or half_beast:
    spec_target = ""
    if ":" in r_low:
        prefix, sub = r_low.split(":", 1)
        spec_target = sub.strip()
    elif s_low:
        spec_target = s_low
    else:
        # Check known animal tokens in combined
        for animal in ("cat", "fox", "wolf", "rabbit", "bunny", "tiger", "lion", "cheetah",
                       "fennec", "mouse", "rat", "bear", "bird", "hawk", "raven", "snake",
                       "reptile", "dragon", "dog", "canine", "feline", "panther"):
            if re.search(rf"\b{animal}\b", combined):
                spec_target = "cat" if animal in ("feline",) else ("wolf" if animal in ("dog", "canine") else animal)
                break

    is_half = (
        r_low.startswith("half_beast")
        or r_low.startswith("half-beast")
        or r_low.startswith("hybrid")
        or "kemonomimi" in combined
        or "half-beast" in combined
        or "half beast" in combined
        or "nekomimi" in combined
    )

    is_beastfolk = (
        r_low.startswith("beastfolk")
        or "beastfolk" in combined
        or "anthro" in combined
        or "furry" in combined
        or (spec_target and not is_half and ("fur" in combined or "coat" in combined or "paws" in combined))
    )

    if is_half and spec_target:
        return f"human, {spec_target} ears, {spec_target} tail"
    if is_beastfolk and spec_target:
        return f"anthro, kemono, {spec_target}"
    if is_half:
        return "human, animal ears, animal tail"
    if is_beastfolk:
        return "anthro, kemono"

    # Fantasy & human races
    if "elf" in r_low or "elven" in r_low:
        return "elf, pointy ears"
    if "dwarf" in r_low or "dwarven" in r_low:
        return "dwarf"
    if "goblin" in r_low:
        return "goblin, green skin, pointy ears"
    if "succubus" in r_low:
        return "succubus, demon horns, demon wings, demon tail, fangs"
    if "incubus" in r_low:
        return "incubus, demon horns, demon wings, demon tail, fangs"
    if "demon" in r_low or "tiefling" in r_low:
        return "demon horns, demon tail"

    return "human"



def _strip_negative_token(neg_prompt: str, token: str) -> str:
    """Removes a single comma-delimited token from a negative prompt without leaving extra commas."""
    target = _clean_tag(token)
    if not neg_prompt or not target:
        return neg_prompt
    kept = [
        p.strip()
        for p in str(neg_prompt).split(",")
        if p.strip() and _clean_tag(p) != target
    ]
    return ", ".join(kept)


_RAW_WARDROBE_STATE_WORDS: frozenset[str] = frozenset(
    {
        "none",
        "clothed",
        "worn",
        "removed",
        "off",
        "displaced",
        "disheveled",
        "undone",
        "pulled down",
        "stripped",
        "pushed aside",
        "lifted",
        "unfastened",
        "bare",
        "n/a",
    }
)


def _synthesize_sdxl_wardrobe_tags(
    clothing_state: Mapping[str, Any] | Dict[str, Any],
    active_preset: str,
    fallback_outfit: str,
    *,
    intimate_context: bool = False,
    gender: str = "",
    canonical_outfit: Optional[Mapping[str, Any]] = None,
    negatives_out: Optional[List[str]] = None,
) -> list[str]:
    """Converts 6-slot wardrobe state & preset key into clean Danbooru/SDXL visual tags."""
    out: list[str] = []
    if not isinstance(clothing_state, dict) or not clothing_state:
        if fallback_outfit:
            out.append(fallback_outfit)
        return out

    preset = str(active_preset or "").strip().lower()
    has_state_change = False
    for slot_k in ("outerwear", "top", "bottom", "under_top", "under_bottom"):
        raw_v = clothing_state.get(slot_k)
        s_v = (
            str(raw_v.get("state") or raw_v.get("status") or "").strip().lower()
            if isinstance(raw_v, Mapping)
            else str(raw_v or "").strip().lower()
        )
        if s_v and any(
            kw in s_v
            for kw in (
                "displaced",
                "disheveled",
                "undone",
                "pulled",
                "stripped",
                "aside",
                "lifted",
                "unfastened",
                "removed",
                "commando",
                "bra-less",
                "braless",
            )
        ):
            has_state_change = True
            break

    acc_pos_9, acc_neg_9 = format_accessory_slot_sdxl_tags(
        clothing_state,
        canonical_outfit=canonical_outfit,
        include_outerwear_pos=False,
    )
    if negatives_out is not None:
        for _an in acc_neg_9:
            if _an and _an not in negatives_out:
                negatives_out.append(_an)

    def _strip_removed_tokens(tag_list: list[str]) -> list[str]:
        if not acc_neg_9:
            return tag_list
        blocked = {t.strip().lower() for t in acc_neg_9 if t and t.strip()}
        return [
            t for t in tag_list
            if not any(b in t.lower() for b in blocked)
        ]

    if intimate_context or has_state_change:
        pos_tags, neg_tags = format_intimate_clothing_sdxl_tags(
            clothing_state,
            canonical_outfit=canonical_outfit,
            gender=gender,
            active_preset=preset,
            intimate_context=intimate_context,
        )
        for pt in pos_tags:
            if pt and pt not in out:
                out.append(pt)
        if negatives_out is not None:
            for nt in neg_tags:
                if nt and nt not in negatives_out:
                    negatives_out.append(nt)
        if not out and fallback_outfit:
            out.append(fallback_outfit)
        return _strip_removed_tokens(out)

    outer = str(clothing_state.get("outerwear") or "").strip()
    top = str(clothing_state.get("top") or "").strip()
    bot = str(clothing_state.get("bottom") or "").strip()
    foot = str(clothing_state.get("footwear") or "").strip()

    preset_tags = {
        "activity:sport": "tracksuit, athletic sportswear, running shorts",
        "activity:swim": "swimwear",
        "activity:bath": "bath towel wrapped around body, bare shoulders",
        "activity:dojo": "martial arts gi, hakama",
        "activity:tactical": "tactical coat, combat harness",
        "sleepwear": "pajamas, loungewear",
    }
    if preset in preset_tags:
        out.append(preset_tags[preset])

    for piece in (outer, top, bot, foot):
        low = piece.lower()
        if not piece or low in _RAW_WARDROBE_STATE_WORDS or low.startswith("removed"):
            continue
        cleaned = piece.replace("[provocative]", "").replace("[dress_code_violation]", "").strip()
        if cleaned and cleaned.lower() not in _RAW_WARDROBE_STATE_WORDS and cleaned not in out:
            out.append(cleaned)

    for ap in acc_pos_9:
        if ap and ap not in out:
            out.append(ap)

    if not out and fallback_outfit:
        out.append(fallback_outfit)
    return _strip_removed_tokens(out)

def format_stature_tags(stature: str = "", race: str = "") -> str:
    """Emit subtle Danbooru/SDXL solo stature tags for tall/towering figures (skipping feral myobu_fox)."""
    if is_feral_rear_excluded(race):
        return ""
    norm_st = normalize_stature_tier(stature) if stature else ""
    if norm_st == "towering":
        return "towering height, tall, long legs, slight low angle"
    if norm_st == "tall":
        return "tall, long legs"
    return ""


def format_physique_tags(
    physique: str,
    gender: str = "",
    race: str = "",
    stature: str = "",
) -> str:
    """Maps canonical physique tiers and short/compact female statures to Danbooru/SDXL visual tags."""
    r_low = str(race or "").strip().lower()
    if r_low in ("kitsune:myobu_fox", "ghoul:canid"):
        return ""
    raw_canon = normalize_physique(physique)
    if "bunian" in r_low and raw_canon in ("Chubby", "Stocky"):
        return ""

    canon = (
        heal_physique_for_context(physique, gender=gender, stature=stature or "average", race=race)
        if physique
        else ""
    )
    g_low = str(gender or "").strip().lower()
    is_male = is_male_gender(g_low)
    is_female = is_female_gender(g_low)

    norm_st = normalize_stature_tier(stature) if stature else ""
    eff_phys = canon or "Average"
    add_petite = is_female and (
        (norm_st in ("miniature", "short") and eff_phys in ("Slim", "Average", "Athletic"))
        or (norm_st == "below_average" and eff_phys == "Slim")
    )

    tag_map = {
        "Slim": "slender",
        "Athletic": "athletic, toned",
        "Muscular": "muscular",
        "Voluptuous": "voluptuous, curvy, thick thighs",
        "Stocky": "broad shoulders, stocky" if is_male else "stocky, sturdy build",
        "Chubby": "plump, chubby",
    }
    parts = []
    if add_petite:
        parts.append("petite")
    phys_tag = tag_map.get(canon, "")
    if phys_tag:
        parts.append(phys_tag)
    return ", ".join(parts)


_CHILD_NEGATIVE_EXTRA = "nsfw, nude, nipples, explicit, underwear, lingerie, suggestive"
_CHILD_SFW_STRIP_RE = re.compile(
    r"\b(?:"
    r"nsfw|explicit|erotic|lewd|suggestive|seductive|alluring|sensual|aroused|"
    r"intimate\s+(?:atmosphere|lighting|mood)|romantic\s+mood|soft\s+bedroom\s+glow|"
    r"nude|naked|nudity|topless|bottomless|bare\s+chest|bare\s+shoulders|"
    r"nipples?|areolae?|lingerie|undergarments?|underwear|panties|"
    r"no\s+panties|no\s+underwear|no\s+bra|bra-?less|bra|brassiere|thong|boxers|briefs|corset|garter|"
    r"cleavage|sideboob|underboob|breasts?|boobs?|bust|busty|flat\s+chest|"
    r"penis|phallus|cock|bulge|crotch|genitals?|vagina|pussy|vulva|"
    r"ass|butt|buttocks|wide\s+hips|thick\s+thighs|voluptuous|curvy|"
    r"provocative|revealing|disheveled\s+clothes|messy\s+outfit|wet\s+clothes|"
    r"bath\s+towel\s+wrapped\s+around\s+body|swimwear|bikini"
    r")\b",
    re.IGNORECASE,
)


def _resolve_profile_age_group(profile: Mapping[str, Any] | None) -> str:
    """Resolves normalized 6-tier age_group from NPC profile, appearance, basic_info, numeric age, or role/grade."""
    if not isinstance(profile, Mapping) or not profile:
        return ""
    scen_val = str(profile.get("_scenario") or profile.get("scenario") or "")
    raw_race = str(profile.get("raw_race") or "")
    if not raw_race and isinstance(profile.get("basic_info"), Mapping):
        raw_race = str(profile["basic_info"].get("raw_race") or "")
    return resolve_record_age_group(
        profile,
        scen_key=scen_val,
        raw_race=raw_race,
        default_derive=True,
    )


def _strip_child_nsfw_tags(text: str) -> str:
    """Strips NSFW, suggestive, undergarment, or intimate anatomy tokens while preserving BREAK markers."""
    if not text:
        return ""
    kept: List[str] = []
    seen_non_break: set[str] = set()
    for raw_tok in str(text).split(","):
        tok = raw_tok.strip()
        if not tok:
            continue
        if tok.upper() == "BREAK":
            kept.append("BREAK")
            continue
        if _CHILD_SFW_STRIP_RE.search(tok):
            continue
        low = tok.lower()
        if low in seen_non_break:
            continue
        seen_non_break.add(low)
        kept.append(tok)
    return ", ".join(kept)


def format_age_group_tags(age_group: str = "", gender: str = "", race: str = "") -> str:
    """Maps 6-tier age_group to calibrated Danbooru age tags (mapping 'teen' to 'young adult', skipping feral beastfolk)."""
    r_low = str(race or "").strip().lower()
    if r_low in ("kitsune:myobu_fox", "ghoul:canid"):
        return ""
    ag = normalize_age_group(age_group)
    if ag == AGE_GROUP_CHILD:
        return "young child"
    if ag == "teen":
        return "teen"
    if not ag or ag not in (AGE_GROUP_ADULT, AGE_GROUP_MIDDLE_AGED, AGE_GROUP_ELDER):
        return ""
    is_fem = is_female_gender(gender)
    is_m = (not is_fem) and is_male_gender(gender)
    if ag == AGE_GROUP_ADULT:
        if is_fem:
            return "mature female"
        if is_m:
            return "mature male"
        return "mature adult"
    if ag == AGE_GROUP_MIDDLE_AGED:
        if is_fem:
            return "mature female, older woman"
        if is_m:
            return "middle-aged man, mature male"
        return "middle-aged, mature"
    if ag == AGE_GROUP_ELDER:
        if is_fem:
            return "elderly, old woman, wrinkles"
        if is_m:
            return "elderly, old man, wrinkles"
        return "elderly, wrinkles"
    return ""


def format_npc_appearance_tags(npc_data: Dict[str, Any], intimate_context: bool = False) -> str:
    """Extracts physical Danbooru tags for an NPC from their appearance dictionary."""
    app = npc_data.get("appearance") or {}
    if not isinstance(app, dict):
        app = {}

    npc_age_group = _resolve_profile_age_group(npc_data)
    is_child_npc = is_child_age_group(npc_age_group)
    if is_child_npc:
        intimate_context = False

    tags: List[str] = []

    r_low_npc = str(npc_data.get("race") or "").strip().lower()
    is_myobu_fox = (r_low_npc == "kitsune:myobu_fox")
    is_ghoul_canid = (r_low_npc == "ghoul:canid")
    is_ghoul_humanoid = (r_low_npc in ("ghoul:humanoid", "al_ghul:humanoid", "al_ghul"))
    is_folklore_beast = is_myobu_fox or is_ghoul_canid
    is_kitsune_humanoid = r_low_npc in ("kitsune:humanoid", "kitsune")
    is_bunian = (r_low_npc == "orang_bunian" or "bunian" in r_low_npc)
    # 1. Species / Race
    canid_sp_val = str(app.get("canid_species") or npc_data.get("species") or "").strip()
    spec_tags = format_species_tags(
        race=str(npc_data.get("race") or ""),
        species=canid_sp_val,
        bio=str(npc_data.get("description") or "")
    )
    if spec_tags:
        tags.append(spec_tags)

    age_tags = format_age_group_tags(
        npc_age_group,
        gender=str(npc_data.get("gender") or ""),
        race=r_low_npc,
    )
    if age_tags:
        tags.append(age_tags)

    # 2. Eye Color
    eye_col = app.get("eye_color") or ""
    if eye_col:
        clean_eye = eye_col.lower().replace("eyes", "").strip()
        for kw, repl in (("emerald green", "green"), ("sapphire blue", "blue"), ("ruby red", "red"),
                         ("emerald", "green"), ("sapphire", "blue"), ("ruby", "red"), ("amethyst", "purple")):
            clean_eye = clean_eye.replace(kw, repl)
        clean_eye = " ".join(dict.fromkeys(clean_eye.split()))  # deduplicate repeated words
        tags.append(f"{clean_eye} eyes")

    # 3. Hair (length, style, color)
    hair_col = app.get("hair_color") or ""
    hair_len = app.get("hair_length") or ""
    hair_sty = app.get("hair_style") or ""
    hair_parts = [] if is_folklore_beast else [p.lower().strip() for p in (hair_len, hair_sty, hair_col) if p and str(p).strip()]
    if hair_parts:
        h_str = " ".join(hair_parts)
        if "hair" not in h_str:
            h_str += " hair"
        tags.append(h_str)

    # 4. Coat / Fur / Skin Color
    coat_col = app.get("coat_color") or ""
    skin_col = app.get("skin_color") or ""
    if coat_col:
        c_low = coat_col.lower()
        if "anthro" in spec_tags or "kemono" in spec_tags:
            clean_coat = c_low.replace("fur", "").replace("coat", "").strip()
            tags.append(f"{clean_coat} fur")
        elif "fur" not in spec_tags:
            clean_coat = c_low.replace("fur", "").replace("coat", "").strip()
            tags.append(f"{clean_coat} fur")
    elif skin_col:
        tags.append(f"{skin_col.lower()} skin")
    elif is_bunian:
        tags.append("luminous fair skin")
    tail_cnt_raw = app.get("tail_count")
    if tail_cnt_raw is not None and (is_myobu_fox or is_kitsune_humanoid):
        try:
            tc_val = max(1, min(9, int(tail_cnt_raw)))
            tags.append(f"{tc_val} tails" if tc_val != 1 else "1 tail")
        except (TypeError, ValueError):
            pass

    # 5. Distinctive features (ears, tails, scars)
    dist = app.get("distinctive_features") or ""
    if dist:
        for f in dist.split(","):
            cf = f.strip().lower()
            if cf and cf not in tags and cf not in spec_tags:
                tags.append(cf)

    # 6. Outfit & Clothing State
    outfit = app.get("outfit_style") or ""
    clothing_state = dict(npc_data.get("_clothing_state") or {})
    active_preset = str(npc_data.get("_active_outfit_preset") or "")
    if is_child_npc:
        for slot_k in ("top", "bottom"):
            slot_val = str(clothing_state.get(slot_k) or "").strip()
            slot_low = slot_val.lower()
            if (
                not slot_val
                or slot_low in ("none", "removed", "nude", "naked", "bare", "topless", "bottomless", "undressed")
                or _CHILD_SFW_STRIP_RE.search(slot_val)
            ):
                clothing_state[slot_k] = "clothed"
        clothing_state.pop("under_top", None)
        clothing_state.pop("under_bottom", None)
        if any(p in active_preset.lower() for p in ("bath", "swim")):
            active_preset = ""
    top_state = str(clothing_state.get("top", "clothed")).lower()
    bot_state = str(clothing_state.get("bottom", "clothed")).lower()
    cloth_negs: List[str] = []
    live_wardrobe_tags = _synthesize_sdxl_wardrobe_tags(
        clothing_state,
        active_preset,
        outfit,
        intimate_context=intimate_context,
        gender=str(npc_data.get("gender") or ""),
        canonical_outfit=npc_data.get("_canonical_outfit") if isinstance(npc_data.get("_canonical_outfit"), Mapping) else None,
        negatives_out=cloth_negs if not is_child_npc else None,
    )
    npc_data["_sdxl_clothing_negatives"] = [] if is_child_npc else cloth_negs

    if is_myobu_fox:
        if outfit and any(kw in outfit.lower() for kw in ("collar", "bell", "suzu", "shimenawa", "ribbon")):
            tags.append(outfit)
        else:
            tags.append("shrine suzu bell collar")
        _fox_joined = _join_tags(tags)
        return _strip_child_nsfw_tags(_fox_joined) if is_child_npc else _fox_joined
    if is_ghoul_canid:
        if outfit and any(kw in outfit.lower() for kw in ("collar", "tag", "chain", "silver")):
            tags.append(outfit)
        else:
            tags.append("iron-silver pack collar")
        _canid_joined = _join_tags(tags)
        return _strip_child_nsfw_tags(_canid_joined) if is_child_npc else _canid_joined

    phys_tags = format_physique_tags(
        str(app.get("physique") or ""),
        gender=str(npc_data.get("gender") or ""),
        race=r_low_npc,
        stature=str(app.get("stature") or app.get("height") or ""),
    )
    if phys_tags:
        tags.append(phys_tags)
    stature_tags = format_stature_tags(
        str(app.get("stature") or app.get("height") or ""),
        race=r_low_npc,
    )
    if stature_tags:
        tags.append(stature_tags)

    if is_bunian:
        tags = [
            t for t in tags
            if not any(bad_w in t.lower() for bad_w in ("chubby", "plump", "overweight", "fat", "heavy build"))
        ]

    if (not is_child_npc) and top_state in ("off", "removed") and bot_state in ("off", "removed"):
        if live_wardrobe_tags:
            tags.extend(live_wardrobe_tags)
        else:
            tags.append("nude")
    elif (not is_child_npc) and ("disheveled" in top_state or "disheveled" in bot_state):
        tags.append("disheveled clothes, messy outfit")
        tags.extend(live_wardrobe_tags)
    elif (not is_child_npc) and top_state in ("off", "removed"):
        if "topless" not in live_wardrobe_tags:
            tags.append("topless, bare chest")
        tags.extend(live_wardrobe_tags)
    elif (not is_child_npc) and bot_state in ("off", "removed"):
        if "bottomless" not in live_wardrobe_tags:
            tags.append("bottomless")
        tags.extend(live_wardrobe_tags)
    elif live_wardrobe_tags:
        tags.extend(live_wardrobe_tags)
    else:
        if is_bunian:
            is_male_b = str(npc_data.get("gender") or "").strip().lower() in ("male", "m", "man", "boy")
            tags.append("ornate royal songket baju sikap, gold embroidery" if is_male_b else "ornate royal songket kebaya, gold embroidery")
        elif is_kitsune_humanoid:
            tags.append("ornate shrine kimono, haori, obijime")
        elif is_ghoul_humanoid:
            tags.append("dark tailored gothic coat, high collar, monochrome formalwear")
        else:
            tags.append("school uniform, collared shirt, pleated skirt" if "school" in str(npc_data.get("role", "")).lower() else "casual clothes")

    is_stasis_npc = bool(npc_data.get("_is_temporal_stasis"))
    if not is_stasis_npc:
        wmeta = npc_data.get("_wardrobe_meta") if isinstance(npc_data.get("_wardrobe_meta"), Mapping) else {}
        s_sdxl = str(npc_data.get("_seasonal_sdxl_tags") or (wmeta.get("seasonal_sdxl_tags") if wmeta else "") or "").strip()
        _is_nude_npc = (not is_child_npc) and top_state in ("off", "removed") and bot_state in ("off", "removed")
        _is_partially_undressed_npc = (not is_child_npc) and (
            top_state in ("off", "removed") or bot_state in ("off", "removed")
        )
        if s_sdxl and not intimate_context and not _is_partially_undressed_npc:
            s_sdxl_clean = _strip_child_nsfw_tags(s_sdxl) if is_child_npc else s_sdxl
            for chunk in s_sdxl_clean.split(","):
                ct = _clean_tag(chunk)
                if ct and ct not in tags:
                    tags.append(ct)
        if bool(npc_data.get("_is_wet")) and not is_folklore_beast:
            wet_tokens = ("damp hair",) if (_is_nude_npc or is_child_npc) else ("wet clothes", "damp hair")
            for w_tok in wet_tokens:
                if w_tok not in tags:
                    tags.append(w_tok)
        if bool(npc_data.get("_is_bloodied")) and not is_folklore_beast:
            is_adult_blood = (not is_child_npc) and (not _is_nude_npc) and bool(npc_data.get("_is_adult_combat"))
            blood_tokens = (
                ("subtle blood smudge", "bruised", "battle-worn")
                if is_adult_blood
                else ("scuffed clothes", "bandages", "battle-worn")
            )
            for b_tok in blood_tokens:
                if b_tok not in tags:
                    tags.append(b_tok)
        # Strip seasonal tokens conflicting with explicitly removed accessory slots
        if cloth_negs:
            _cn_low = {c.strip().lower() for c in cloth_negs if c and c.strip()}
            tags = [
                t for t in tags
                if not any(b in t.lower() for b in _cn_low if b in ("gloves", "hat", "helmet", "hood", "mask", "glasses", "coat", "jacket", "cloak", "shoes", "boots"))
            ]

    if npc_data.get("pact_id") and npc_data.get("_scenario"):
        try:
            from mechanics.magic.pacts import collect_pact_sdxl_tags
            pact_sdxl = collect_pact_sdxl_tags(
                [{"patron_id": npc_data["pact_id"], "tier": npc_data.get("pact_tier", 1), "status": "active"}],
                scenario_or_key=str(npc_data.get("_scenario") or ""),
            )
            for p_tag in pact_sdxl:
                if p_tag and p_tag not in tags:
                    tags.append(p_tag)
        except Exception:
            pass

    # 7. Assets (if intimate/NSFW context)
    if intimate_context and (not is_child_npc) and not is_feral_rear_excluded(r_low_npc):
        if str(npc_data.get("gender", "")).lower() in ("female", "f", "woman", "girl"):
            raw_breast = str(app.get("breast_size") or "").strip()
            if raw_breast and raw_breast.lower() not in ("none", "unknown", "n/a", ""):
                b_tier = classify_asset_size_tier(raw_breast, gender="female")
                bb_tag_map = {
                    "flat": "flat chest",
                    "small": "small breasts",
                    "average": "medium breasts",
                    "large": "large breasts",
                    "huge": "huge breasts",
                }
                bb_tag = bb_tag_map.get(b_tier, "")
                if bb_tag:
                    tags.append(bb_tag)

        raw_rear = str(app.get("rear_size") or "").strip()
        if raw_rear and raw_rear.lower() not in ("none", "unknown", "n/a", ""):
            r_tier = classify_rear_size_tier(raw_rear)
            if r_tier == "flat":
                tags.append("flat ass")
            elif r_tier == "small":
                tags.append("small ass")
            elif r_tier == "large":
                tags.append("curvy ass, wide hips" if is_bunian else "plump ass, wide hips")
            elif r_tier == "huge":
                tags.append("curvy ass, wide hips" if is_bunian else "huge ass, wide hips, thick thighs")

    joined = _join_tags(tags)
    if is_child_npc:
        return _strip_child_nsfw_tags(joined)
    return joined


def format_expression_tags(check_tier: str = "", action_label: str = "", intimate_context: bool = False) -> str:
    """Maps skill check tier and action context to Danbooru expression tags."""
    if intimate_context:
        return "blushing, flushed face, parted lips, heavy breathing, half-closed eyes, aroused"

    tier_clean = (check_tier or "").lower()
    if "crit_success" in tier_clean or "crit_pass" in tier_clean:
        return "blushing, joyful smile, sparkling eyes, happy"
    if "success" in tier_clean or "pass" in tier_clean:
        return "calm, slight smile, confident expression, gentle gaze"
    if "crit_fail" in tier_clean:
        return "shocked, flustered, blushing deeply, wide eyes, embarrassed"
    if "fail" in tier_clean:
        return "annoyed, looking away, furrowed brow, pouting"

    return "slight smile, neutral expression, looking at viewer"


def format_pose_tags(pose_dict: Dict[str, Any], location: str = "", focal_point: str = "") -> str:
    """Extracts posture and holding tags from actor_poses, enriched by room interaction."""
    tags: List[str] = []
    posture = ""
    holding = ""
    if isinstance(pose_dict, dict):
        raw_sdxl_pose = pose_dict.get("sdxl_pose_tags")
        if isinstance(raw_sdxl_pose, (list, tuple)):
            sdxl_pose = ", ".join(str(x).strip() for x in raw_sdxl_pose if str(x or "").strip())
        else:
            sdxl_pose = str(raw_sdxl_pose or "").strip()
        if sdxl_pose:
            for _ptag in sdxl_pose.split(","):
                _ptag_clean = _ptag.strip().lower()
                if _ptag_clean and _ptag_clean not in tags:
                    tags.append(_ptag_clean)
        posture = str(pose_dict.get("posture") or "").lower().strip()
        holding = str(pose_dict.get("holding") or "").lower().strip()

    loc_focal = f"{location} {focal_point}".lower()

    if posture:
        base_pos = extract_base_posture(posture)
        if "seat" in posture or "sit" in posture or base_pos == "seated":
            tags.append("seated at desk" if ("class" in loc_focal or "desk" in loc_focal) else "sitting down")
        elif "crouch" in posture or "cover" in posture or "duck" in posture or base_pos == "crouching":
            tags.append("crouching, taking cover")
        elif "kneel" in posture or base_pos == "kneeling":
            tags.append("kneeling")
        elif "lean" in posture or base_pos == "leaning":
            tags.append("leaning back")
        elif "prone" in posture or "lying" in posture or base_pos == "lying":
            tags.append("lying on back")
        else:
            tags.append(posture)
    else:
        # Dynamic contextual pose based on room focal anchors
        if any(k in loc_focal for k in ("desk", "homeroom", "class")):
            tags.append("seated at desk, upper body, hands on table")
        elif any(k in loc_focal for k in ("infirmary", "clinic", "bed", "dorm", "bedroom")):
            tags.append("sitting on edge of bed, relaxed posture, hands resting on mattress")
        elif "window" in loc_focal:
            tags.append("leaning against windowsill, looking at viewer")
        elif any(k in loc_focal for k in ("rooftop", "roof", "railing", "balcony")):
            tags.append("leaning against railing, looking at viewer")
        elif any(k in loc_focal for k in ("hallway", "corridor", "locker")):
            tags.append("leaning against wall, standing, casual posture")
        else:
            tags.append("standing, facing viewer")

    if holding and not normalize_holding_is_empty(holding):
        tags.append(f"holding {holding}")

    return _join_tags(tags) or "standing, facing viewer"


def _seasonal_sun_minutes(season: str) -> Tuple[int, int]:
    """Return canonical ``(sunrise_minute, sunset_minute)`` for ``season``."""
    try:
        seasons = load_calendar_weather_catalog().get("seasons") or {}
        entry = seasons.get(normalize_season_key(season)) or seasons.get("spring") or {}
        sunrise = int(entry.get("sunrise_minute") or 360)
        sunset = int(entry.get("sunset_minute") or 1110)
        return sunrise, sunset
    except Exception:
        return 360, 1110


def format_time_lighting_tags(
    minute: Optional[int] = None,
    is_indoor: bool = True,
    time_desc: str = "",
    season: str = "spring",
) -> Tuple[str, str]:
    """
    Derives time-of-day and dynamic lighting tags from the 24-hour simulation clock.
    Returns (lighting_tags_string, time_phase_name).
    """
    try:
        from mechanics.system.time_engine import get_time_of_day_phase
    except Exception:
        get_time_of_day_phase = None

    safe_min = 600  # Default to 10:00 AM Morning
    if minute is not None:
        try:
            safe_min = int(minute) % 1440
        except Exception:
            safe_min = 600
    elif time_desc:
        td_low = str(time_desc).lower()
        sunrise_m, sunset_m = _seasonal_sun_minutes(season)
        if any(k in td_low for k in ("dawn", "early morning")):
            safe_min = sunrise_m
        elif "morning" in td_low:
            safe_min = 600
        elif "afternoon" in td_low:
            safe_min = 840
        elif any(k in td_low for k in ("evening", "sunset", "dusk", "twilight", "golden hour")):
            safe_min = max(720, sunset_m - 30)
        elif "midnight" in td_low:
            safe_min = 60
        elif "night" in td_low:
            safe_min = min(1439, sunset_m + 120)

    phase_name = "Morning"
    if get_time_of_day_phase:
        try:
            phase_name, _, _ = get_time_of_day_phase(safe_min, season=season)
        except Exception:
            phase_name = "Morning"
    else:
        if 300 <= safe_min < 480:
            phase_name = "Early Morning"
        elif 480 <= safe_min < 720:
            phase_name = "Morning"
        elif 720 <= safe_min < 1020:
            phase_name = "Afternoon"
        elif 1020 <= safe_min < 1200:
            phase_name = "Evening"
        elif 1200 <= safe_min < 1440:
            phase_name = "Night"
        else:
            phase_name = "Midnight"

    # Indoor vs Outdoor Lighting Specifications
    if is_indoor:
        if phase_name == "Early Morning":
            tags = "indoor, soft dawn light through window, pale morning sky outside window, gentle morning shadows, early morning sunlight"
        elif phase_name == "Morning":
            tags = "indoor, large windows, bright morning sunlight through window, sunbeams, dust motes in sunlight, bright airy room"
        elif phase_name == "Afternoon":
            tags = "indoor, warm afternoon sunlight, bright room, sunlight patterns on floor, ambient daylight"
        elif phase_name == "Evening":
            tags = "indoor, sunset glow through blinds, golden hour light through window, warm orange rim lighting, long shadows, evening atmosphere"
        elif phase_name == "Night":
            tags = "indoor, dark outside window, warm interior room lights, incandescent lighting, glowing desk lamp, cozy night atmosphere"
        else:  # Midnight
            tags = "indoor, pitch black outside window, dim room lighting, solitary glowing lamp, deep dramatic shadows, late night stillness"
    else:
        if phase_name == "Early Morning":
            tags = "early morning, dawn, sunrise, soft morning light, pale pink sky, gentle morning sun, long shadows"
        elif phase_name == "Morning":
            tags = "morning, bright daylight, clear sky, sunbeams, vibrant natural light, crisp morning air"
        elif phase_name == "Afternoon":
            tags = "afternoon, bright warm sunlight, clear blue sky, high sun, sun dappled, sunny day"
        elif phase_name == "Evening":
            tags = "evening, sunset, golden hour, twilight, orange sky, dusky sky, warm rim lighting, long shadows, evening glow"
        elif phase_name == "Night":
            tags = "night, dark sky, starry sky, crescent moon, moonlight, outdoor streetlights, glowing lights, night view"
        else:  # Midnight
            tags = "midnight, deep night, pitch black sky, full moon, dim moonlight, deep mysterious shadows, quiet night"

    return tags, phase_name


def format_scenery_archetype_tags(
    location: str = "",
    scene_title: str = "",
    scenario: str = "",
) -> Tuple[str, bool]:
    """
    Parses the full 3-tier spatial location string and scenario into rich,
    architecturally specific Danbooru scenery tags and determines indoor vs outdoor context.
    Returns (scenery_tags_string, is_indoor_boolean).
    """
    text = f"{location} {scene_title}".lower()

    # Determine Outdoor vs Indoor
    outdoor_signals = (
        "rooftop", "roof", "courtyard", "quad", "campus grounds", "street", "sidewalk",
        "park", "plaza", "garden", "forest", "woods", "grove", "mountain", "lake",
        "beach", "field", "exterior", "outside", "outdoors", "open air", "balcony", "alley",
        "terrace", "veranda", "overlook", "crossroads", "crossing", "trail", "road",
        "avenue", "bazaar", "market square", "pier", "dock", "shore", "gate",
        "riverbank", "meadow", "glade", "clearing", "harbor", "promenade",
        "wilderness", "moor", "camp", "lawn",
    )
    indoor_signals = (
        "class", "homeroom", "lab", "infirmary", "clinic", "library", "stacks",
        "archives", "hallway", "corridor", "room", "bedroom", "dorm", "office",
        "cafeteria", "dining", "gym", "music", "art", "dungeon", "crypt", "cell",
        "tavern", "inn", "bar", "shop", "store", "station", "train", "cathedral",
        "church", "throne", "vault", "interior", "counter", "booth", "den"
    )

    has_outdoor = any(sig in text for sig in outdoor_signals)
    has_indoor = any(sig in text for sig in indoor_signals)

    if has_outdoor and not has_indoor:
        is_indoor = False
    elif has_indoor and not has_outdoor:
        is_indoor = True
    elif "rooftop" in text or "courtyard" in text or "park" in text or "street" in text or "forest" in text:
        is_indoor = False
    else:
        is_indoor = True  # Most narrative scenes take place in rooms

    tags: List[str] = []

    # --- Room of Desires Debug Suite Archetypes ---
    if any(k in text for k in ("succubus's den", "succubus den")):
        tags.extend(["candlelit crimson boudoir", "velvet four-poster canopy bed", "sheer crimson and black silk drapes", "flickering scented candles", "ornate gilded mirror", "silk throw cushions", "crystal wine carafe", "dim romantic lighting", "indoor"])
    elif any(k in text for k in ("ethereal moonlit chamber", "moonlit chamber")):
        tags.extend(["ethereal moonlit bedroom sanctuary", "starlight-draped canopy bed", "floating pale moon-lanterns", "sheer silver gossamer curtains", "crescent silver vanity mirror", "luminous silver-blue moonlight", "celestial tapestry", "indoor"])
    elif any(k in text for k in ("japanese-themed tatami suite", "tatami suite")):
        tags.extend(["traditional japanese ryokan bedroom", "woven tatami mat floor", "plush silk futon", "translucent shoji sliding screens", "warm paper andon lanterns", "lacquered low chabudai table with sake set", "painted folding byobu screen", "indoor"])
    elif "velvet lounge" in text:
        tags.extend(["dim candlelit velvet cocktail lounge", "plush corner banquettes", "heavy velvet curtains", "amber crystal sconces", "champagne flutes", "indoor"])
    elif "private alcove" in text:
        tags.extend(["secluded velvet private alcove", "heavy acoustic curtains", "plush velvet chaise bed", "warm amber glow", "indoor"])
    elif "room of desires" in text:
        tags.extend(["dreamlike twilight bedroom", "wide plush feather bed", "soft velvety haze", "warm dim ambient glow", "indoor"])

    # --- School & Academy Archetypes ---
    elif any(k in text for k in ("chemistry", "science lab", "laboratory", "physics lab", "biology lab")):
        tags.extend(["chemistry laboratory", "black resin lab benches", "glassware", "glass beakers", "test tubes in rack", "periodic table on wall", "fume hood", "indoor"])
    elif any(k in text for k in ("infirmary", "nurse", "clinic", "hospital", "ward", "medical")):
        tags.extend(["school infirmary", "medical clinic", "white partition curtains", "clinic bed with white sheets", "bedside table", "medicine cabinet", "indoor"])
    elif any(k in text for k in ("library", "stacks", "archives", "study hall")):
        tags.extend(["grand academy library", "towering wooden bookshelves", "endless rows of books", "polished study tables", "brass reading lamps", "vintage book spines", "indoor"])
    elif any(k in text for k in ("student council", "headmaster", "principal", "faculty office", "executive room")):
        tags.extend(["student council executive room", "polished mahogany conference table", "leather swivel chairs", "official documents", "wall clock", "indoor"])
    elif any(k in text for k in ("music room", "music hall", "band room", "orchestra")):
        tags.extend(["music classroom", "grand piano", "sheet music stands", "acoustic tiered flooring", "soundproof wall panels", "indoor"])
    elif any(k in text for k in ("art room", "atelier", "painting studio")):
        tags.extend(["art classroom", "wooden easels", "canvas paintings", "plaster busts", "paint-stained tables", "art supplies", "indoor"])
    elif any(k in text for k in ("cafeteria", "canteen", "dining hall", "food court")):
        tags.extend(["school cafeteria", "dining tables", "plastic chairs", "meal tray counter", "drink dispensers", "indoor"])
    elif any(k in text for k in ("gymnasium", "gym", "dojo", "sports hall", "basketball court")):
        tags.extend(["school gymnasium", "polished hardwood basketball court", "painted court lines", "folded bleachers", "basketball hoops", "indoor"])
    elif any(k in text for k in ("locker room", "changing room", "shower room")):
        tags.extend(["school locker room", "metal lockers", "wooden changing benches", "duffel bags", "indoor"])
    elif any(k in text for k in ("hallway", "corridor", "stairwell", "passageway")):
        tags.extend(["school hallway", "polished linoleum floor", "rows of lockers", "classroom sliding doors", "bulletin boards with club posters", "indoor"])
    elif any(k in text for k in ("rooftop", "roof")):
        tags.extend(["school rooftop", "chain-link wire fence", "open sky", "ventilation ducts", "concrete floor", "panoramic city view", "outdoor"])
    elif any(k in text for k in ("courtyard", "quad", "campus grounds", "school yard")):
        tags.extend(["academy courtyard", "stone paved walkways", "manicured green lawn", "stone fountain", "park benches", "flowering shrubs", "outdoor"])
    elif any(k in text for k in ("class", "homeroom", "academy", "school")):
        tags.extend(["school classroom", "wooden student desks", "green chalkboard", "large glass windows", "teacher's podium", "lockers at rear", "indoor"])

    # --- Modern & Urban Archetypes ---
    elif any(k in text for k in ("convenience store", "konbini", "mart")):
        tags.extend(["convenience store interior", "brightly lit aisles", "shelves stocked with snacks and drinks", "illuminated beverage coolers", "checkout counter", "indoor"])
    elif any(k in text for k in ("cafe", "coffee shop", "tea house")):
        tags.extend(["cozy cafe", "wooden tables", "espresso machine on counter", "pastry display case", "chalkboard menu", "warm cafe ambiance", "indoor"])
    elif any(k in text for k in ("train station", "station platform", "train tracks")):
        tags.extend(["train station platform", "train tracks", "overhead signage", "yellow safety line", "commuter train", "glass waiting shelter", "outdoor"])
    elif any(k in text for k in ("train interior", "subway car", "metro")):
        tags.extend(["commuter train interior", "overhead hand straps", "cushioned passenger seats", "glass windows with passing city", "indoor"])
    elif any(k in text for k in ("arcade", "game center")):
        tags.extend(["video arcade", "glowing arcade cabinets", "neon lights", "claw machines", "colorful game screens", "indoor"])
    elif any(k in text for k in ("bedroom", "dorm", "apartment", "living room", "personal room")):
        tags.extend(["cozy bedroom", "neatly made bed", "warm duvet", "bedside table", "warm bedside lamp", "wardrobe", "personal study desk", "indoor"])
    elif any(k in text for k in ("street", "sidewalk", "alleyway", "urban street")):
        tags.extend(["city street", "pedestrian sidewalk", "asphalt road", "storefronts", "utility poles and overhead wires", "vending machines", "outdoor"])
    elif any(k in text for k in ("park", "public plaza", "town square", "botanical garden")):
        tags.extend(["city park", "lush green trees", "stone walking path", "park benches", "flowerbeds", "public plaza", "outdoor"])

    # --- Fantasy & Medieval Archetypes ---
    elif any(k in text for k in ("tavern", "inn", "pub", "bar")):
        tags.extend(["fantasy medieval tavern", "sturdy oak tables", "wooden benches", "stone hearth with crackling fire", "ale mugs", "wooden barrels", "iron chandeliers", "indoor"])
    elif any(k in text for k in ("guild hall", "guildhall", "adventurers guild")):
        tags.extend(["adventurers guild hall", "grand wooden counter", "quest notice board with parchment flyers", "weapons mounted on wall", "guild banners", "indoor"])
    elif any(k in text for k in ("dungeon", "crypt", "catacomb", "jail", "cell", "prison")):
        tags.extend(["dark stone dungeon", "ancient mossy masonry", "iron-barred cells", "wall torch brackets", "chains and shackles", "damp cobblestone", "indoor"])
    elif any(k in text for k in ("throne room", "castle", "palace", "grand hall")):
        tags.extend(["grand palace throne room", "soaring vaulted ceiling", "stained glass arched windows", "red velvet carpet", "gilded marble pillars", "ornate chandeliers", "indoor"])
    elif any(k in text for k in ("cathedral", "church", "chapel", "temple", "sanctuary")):
        tags.extend(["gothic cathedral", "towering stained glass windows", "wooden pews", "high stone arches", "altar", "burning votive candles", "indoor"])
    elif any(k in text for k in ("blacksmith", "forge", "armory")):
        tags.extend(["blacksmith forge", "glowing hot coals", "heavy anvil", "forging hammers", "weapon racks", "whetstones", "indoor"])
    elif any(k in text for k in ("alchemy", "apothecary", "herbalist")):
        tags.extend(["alchemy apothecary", "glass flasks with glowing colored potions", "dried herbs hanging from ceiling", "brass scales", "mortar and pestle", "wooden apothecary drawers", "indoor"])
    elif any(k in text for k in ("forest", "woods", "grove", "deepwood")):
        tags.extend(["ancient enchanted forest", "towering moss-covered trees", "winding dirt pathway", "lush ferns", "dense forest canopy", "outdoor"])
    elif any(k in text for k in ("cavern", "cave", "grotto")):
        tags.extend(["natural underground cavern", "jagged stalactites", "glowing crystal formations", "underground pool", "damp rock walls", "indoor"])
    elif any(k in text for k in ("ruins", "shrine", "monument")):
        tags.extend(["ancient stone ruins", "overgrown ivy", "crumbling pillars", "weathered stone altar", "ancient stone engravings", "outdoor"])
    elif any(k in text for k in ("market", "bazaar", "marketplace")):
        tags.extend(["bustling fantasy marketplace", "colorful fabric awnings", "merchant wooden stalls", "crates of fruits and spices", "cobblestone plaza", "outdoor"])

    # --- Cyberpunk & Sci-Fi Archetypes ---
    elif any(k in text for k in ("cyberpunk", "neon alley", "back alley")):
        tags.extend(["cyberpunk neon city", "glowing holographic signs in kanji", "rain-slicked asphalt with reflections", "steam vents", "tangled cables overhead", "outdoor"])
    elif any(k in text for k in ("server room", "data center", "hacker den", "mainframe")):
        tags.extend(["high-tech server room", "glowing LED server racks", "fiber optic cables", "holographic monitor arrays", "terminal consoles", "indoor"])
    elif any(k in text for k in ("spaceship", "bridge", "cockpit", "command deck")):
        tags.extend(["spaceship command bridge", "panoramic starfield viewport", "holographic navigation displays", "glowing instrument consoles", "indoor"])

    # Fallbacks
    else:
        if is_indoor:
            tags.extend(["detailed interior background", "architectural details", "decorative wall moldings", "ambient indoor lighting", "indoor"])
        else:
            tags.extend(["detailed outdoor scenery", "scenic landscape", "horizon view", "open air", "architectural backdrop", "outdoor"])

    return _join_tags(tags), is_indoor


def format_scenery_tags(location: str = "", scene_title: str = "") -> str:
    """Backward-compatible wrapper returning scenery tags for location/scene_title."""
    tags, _ = format_scenery_archetype_tags(location=location, scene_title=scene_title)
    return tags


def format_props_tags(
    props_data: Any,
    focal_point: str = "",
    max_props: int = 3
) -> str:
    """Extracts and formats active interactive room props and focal anchors into Danbooru tags."""
    tags: List[str] = []

    # 1. Focal point anchor (prioritized first)
    fp_clean = (focal_point or "").strip().lower()
    if fp_clean and "outside the locked entrance" not in fp_clean:
        if "desk" in fp_clean:
            tags.append("wooden student desk, open textbook, notebook, stationery")
        elif any(k in fp_clean for k in ("podium", "lectern")):
            tags.append("teacher's podium, wooden lectern")
        elif "window" in fp_clean:
            tags.append("standing by window, window frame, curtains")
        elif "bed" in fp_clean:
            tags.append("sitting on bed, duvet, pillows")
        elif "counter" in fp_clean:
            tags.append("at counter, bar stools")
        elif "fountain" in fp_clean:
            tags.append("stone fountain, water basin")
        elif any(k in fp_clean for k in ("railing", "fence")):
            tags.append("at chain-link fence railing")
        elif any(k in fp_clean for k in ("bookshelf", "bookshelves", "book aisle")):
            tags.append("tall bookshelves with books, library aisle")
        elif any(k in fp_clean for k in ("sofa", "couch", "booth")):
            tags.append("cushioned booth seating, sofa")
        elif "locker" in fp_clean:
            tags.append("metal lockers, corridor wall")
        elif "vending" in fp_clean:
            tags.append("illuminated vending machines")
        elif "bleacher" in fp_clean:
            tags.append("wooden bleachers, gymnasium benches")
        elif "curtain" in fp_clean:
            tags.append("drawn privacy curtains")
        elif "table" in fp_clean:
            tags.append("wooden table, tabletop details")
        else:
            clean_fp = _clean_tag(fp_clean.replace("behind the ", "").replace("under the ", "").replace("the ", ""))
            if clean_fp and len(clean_fp) < 40:
                tags.append(clean_fp)

    # 2. Extract prop names
    extracted_names: List[str] = []
    if isinstance(props_data, dict):
        extracted_names = [str(k) for k in props_data.keys()]
    elif isinstance(props_data, list):
        for item in props_data:
            if isinstance(item, dict) and item.get("name"):
                extracted_names.append(str(item["name"]))
            elif isinstance(item, str) and item.strip():
                extracted_names.append(item.strip())

    PROP_MAPPINGS = {
        "desk": "wooden desks, stationery, scattered papers",
        "chalkboard": "green chalkboard with notes, chalk dust",
        "whiteboard": "whiteboard with markers",
        "bulletin": "cork bulletin board with flyers and club posters",
        "locker": "metal lockers",
        "podium": "teacher's wooden podium",
        "bookshelf": "tall bookshelves with books",
        "books": "stacks of books, open textbook",
        "microscope": "microscope, glassware",
        "flask": "chemical flasks, test tubes",
        "curtain": "fluttering window curtains",
        "bed": "neatly made bed, white sheets",
        "couch": "leather sofa",
        "sofa": "leather sofa",
        "hearth": "stone fireplace, crackling fire",
        "fireplace": "stone fireplace, fire",
        "torch": "flickering wall torches",
        "candle": "glowing candles, candelabra",
        "mug": "wooden mugs, ale tankards",
        "piano": "grand piano",
        "easel": "wooden art easel, canvas",
        "barrel": "wooden barrels",
        "crate": "wooden storage crates",
        "fountain": "carved stone fountain",
        "bench": "wooden park bench",
        "statue": "carved stone statue",
        "altar": "stone ritual altar",
        "cage": "iron-barred cage",
        "shackle": "chains and shackles",
        "terminal": "glowing computer terminal, monitor",
        "server": "server rack with flashing LED lights",
        "vending": "illuminated vending machines",
    }

    added_count = 0
    for name in extracted_names:
        if added_count >= max_props:
            break
        nl = name.lower()
        if any(ign in nl for ign in ("entrance", "door", "exit", "cubbies", "hall")):
            continue
        matched_tag = None
        for kw, tag in PROP_MAPPINGS.items():
            if kw in nl:
                matched_tag = tag
                break
        if matched_tag and matched_tag not in tags:
            tags.append(matched_tag)
            added_count += 1
        elif not matched_tag and len(nl) < 25 and added_count < max_props:
            clean_p = _clean_tag(nl.replace("the ", "").replace("a ", ""))
            if clean_p and clean_p not in tags:
                tags.append(clean_p)
                added_count += 1

    return _join_tags(tags)


def _resolve_sdxl_festivals(
    sess_dict: Mapping[str, Any],
    eff_day_f: int,
    cal_date_f: Mapping[str, Any],
    *,
    scen_key: str,
    strip_nsfw: bool = False,
    is_stasis: bool = False,
) -> Any:
    """Resolve active Calendar Festival bundle for SDXL scenery/phone prompts respecting veil & stasis."""
    if is_stasis:
        return None
    try:
        if sess_dict.get("id"):
            from mechanics.system.calendar_context import resolve_session_festival_context

            return (
                resolve_session_festival_context(
                    int(sess_dict["id"]),
                    sess_dict,
                    current_day=eff_day_f,
                    strip_nsfw=strip_nsfw,
                    include_birthdays=False,
                    is_temporal_stasis=is_stasis,
                ).get("festival_bundle")
            )
        return resolve_festivals_for_date(
            cal_date_f,
            scen_key,
            strip_nsfw=strip_nsfw,
        )
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        return None


def _is_frozen_or_protected_npc_outfit(actor_entry: Mapping[str, Any] | None) -> bool:
    """Block injecting ``festival outfit`` over frozen screenwear, explicit requests, or protected kits."""
    if not isinstance(actor_entry, Mapping):
        return False
    preset = str(actor_entry.get("active_outfit_preset") or "").strip().lower()
    w_meta = actor_entry.get("wardrobe_meta") if isinstance(actor_entry.get("wardrobe_meta"), Mapping) else {}
    try:
        protected_kits = {
            str(k).strip().lower()
            for k in ((load_seasonal_mechanics_catalog().get("comfort_and_wardrobe_rules") or {}).get("protected_kits") or ())
            if str(k).strip()
        }
    except Exception:
        protected_kits = {"swim", "bath", "activity:swim", "activity:bath", "gym", "lingerie", "sleep"}
    if preset in protected_kits:
        return True
    if bool(w_meta.get("explicit_outfit_request")):
        return True
    has_active_kit_or_clothes = bool(preset or actor_entry.get("clothing"))
    allows_festival_kit = bool(
        w_meta.get("seasonal_override_applied")
        or w_meta.get("wearing_festival_attire")
        or str(w_meta.get("seasonal_source") or "").strip().lower() == "festival"
    )
    return bool(has_active_kit_or_clothes and not allows_festival_kit)


_PHONE_OUTDOOR_RE = re.compile(
    r"\b(?:beach|park|street|plaza|market|garden|rooftop|balcony|forest|pier|courtyard|"
    r"festival|shrine\s+grounds|outside|outdoors?|walk(?:ing)?)\b"
)
_PHONE_INDOOR_RE = re.compile(
    r"\b(?:bedroom|bed|room|dorm|cafe|library|bathroom|mirror|kitchen|apartment|home|"
    r"indoors?|lounge|classroom|office|tavern|inn|gym|studio|shower)\b"
)


def _infer_phone_media_is_indoor(
    caption: str,
    contact_dict: Mapping[str, Any],
    sess_dict: Mapping[str, Any],
    *,
    intimate_context: bool,
    curr_min: Any,
) -> bool:
    """Infer indoor vs. outdoor context for phone selfies/videos without leaking turn scenery."""
    if intimate_context:
        return True
    cap_low = str(caption or "").lower()
    if _PHONE_OUTDOOR_RE.search(cap_low):
        return False
    if _PHONE_INDOOR_RE.search(cap_low):
        return True
    contact_loc = str(contact_dict.get("current_location") or contact_dict.get("location") or "").lower()
    if _PHONE_OUTDOOR_RE.search(contact_loc):
        return False
    if _PHONE_INDOOR_RE.search(contact_loc):
        return True
    raw_min = curr_min if curr_min is not None else sess_dict.get("current_minute")
    if raw_min is not None:
        try:
            safe_min = int(raw_min) % 1440
            if safe_min >= 1320 or safe_min < 360:
                return True
        except (TypeError, ValueError):
            pass
    return False


def format_weather_and_atmosphere_tags(
    session: Dict[str, Any],
    outcome: Dict[str, Any],
    is_indoor: bool,
    time_phase: str
) -> str:
    """Extracts weather, seasonal cues, and ambient atmospheric particles."""
    sess_dict = session if isinstance(session, dict) else {}
    out_dict = outcome if isinstance(outcome, dict) else {}
    cal_state = (
        sess_dict.get("calendar_state")
        if isinstance(sess_dict.get("calendar_state"), dict)
        else sess_dict.get("calendar_state_json")
    )
    cal_slen = normalize_season_length(sess_dict.get("season_length"))
    realm_hud = sess_dict.get("realm_hud") if isinstance(sess_dict.get("realm_hud"), dict) else {}
    realm_id = str(realm_hud.get("realm_id") or sess_dict.get("active_realm_id") or "").strip()
    is_stasis = bool(
        (realm_hud.get("time_scale") is not None and _safe_float(realm_hud.get("time_scale"), 1.0) <= 0.0)
        or (isinstance(sess_dict.get("calendar"), dict) and sess_dict["calendar"].get("is_temporal_stasis"))
    )
    sess_id_raw = sess_dict.get("id")
    if (not realm_hud or not realm_id) and sess_id_raw:
        try:
            from mechanics.world.locations.realms.summary import build_session_realm_summary

            nid_fallback = str(out_dict.get("current_node_id") or sess_dict.get("current_node_id") or "").strip()
            rs_fb = build_session_realm_summary(int(sess_id_raw), nid_fallback)
            curr_r_fb = rs_fb.get("current_realm") or {}
            if not realm_id and curr_r_fb.get("realm_id"):
                realm_id = str(curr_r_fb["realm_id"]).strip()
            if not is_stasis and curr_r_fb:
                ts_fb = curr_r_fb.get("time_scale", 1.0)
                is_stasis = float(1.0 if ts_fb is None else ts_fb) <= 0.0
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            pass

    _scen_sdxl = str(sess_dict.get("scenario") or "fantasy")
    _child_guard_sdxl = bool(out_dict.get("_has_child_romance_block") or sess_dict.get("_has_child_romance_block"))
    if not _child_guard_sdxl:
        from mechanics.system.calendar_context import has_child_npc_in_scene

        _npcs_sdxl = (
            out_dict.get("npcs_present")
            if isinstance(out_dict.get("npcs_present"), list)
            else sess_dict.get("current_npcs")
        )
        _child_guard_sdxl = has_child_npc_in_scene(
            _npcs_sdxl,
            session_id=int(sess_dict.get("id") or 0),
            scen_key=_scen_sdxl,
        )

    if isinstance(sess_dict.get("weather"), dict) and isinstance(sess_dict["weather"].get("active"), dict):
        eff_day_a = _safe_int(out_dict.get("current_day") or sess_dict.get("current_day"), 1) or 1
        cal_date_a = (
            sess_dict["calendar"]
            if isinstance(sess_dict.get("calendar"), dict)
            else resolve_calendar_date(eff_day_a, season_length=cal_slen, calendar_state=cal_state)
        )
        fest_bundle_a = _resolve_sdxl_festivals(
            sess_dict,
            eff_day_a,
            cal_date_a,
            scen_key=_scen_sdxl,
            strip_nsfw=_child_guard_sdxl,
            is_stasis=is_stasis,
        )
        sdxl_tags_a = format_sdxl_calendar_weather_tags(
            cal_date_a,
            sess_dict["weather"],
            is_indoor=is_indoor,
            active_festivals=fest_bundle_a,
            has_child_romance_block=_child_guard_sdxl,
        )
        if sdxl_tags_a:
            return sdxl_tags_a

    has_auth_clock = (
        sess_dict.get("current_day") is not None
        or out_dict.get("current_day") is not None
        or isinstance(sess_dict.get("calendar"), dict)
        or bool(cal_state)
    )
    if has_auth_clock:
        eff_day_b = _safe_int(
            out_dict.get("current_day")
            or sess_dict.get("current_day")
            or (sess_dict.get("calendar") or {}).get("total_day"),
            1,
        ) or 1
        raw_min_b = (
            out_dict.get("current_minute")
            if out_dict.get("current_minute") is not None
            else sess_dict.get("current_minute")
        )
        eff_min_b = _safe_int(raw_min_b, 480)
        cal_date_b = (
            sess_dict["calendar"]
            if isinstance(sess_dict.get("calendar"), dict)
            else resolve_calendar_date(eff_day_b, season_length=cal_slen, calendar_state=cal_state)
        )
        weather_state_b = resolve_current_weather(
            int(sess_dict.get("id") or 0),
            eff_day_b,
            eff_min_b,
            season_length=cal_slen,
            calendar_state=cal_state,
            scenario_key=_scen_sdxl,
            realm_id=realm_id,
            is_temporal_stasis=is_stasis,
            is_indoor=is_indoor,
        )
        fest_bundle_b = _resolve_sdxl_festivals(
            sess_dict,
            eff_day_b,
            cal_date_b,
            scen_key=_scen_sdxl,
            strip_nsfw=_child_guard_sdxl,
            is_stasis=is_stasis,
        )
        sdxl_tags_b = format_sdxl_calendar_weather_tags(
            cal_date_b,
            weather_state_b,
            is_indoor=is_indoor,
            active_festivals=fest_bundle_b,
            has_child_romance_block=_child_guard_sdxl,
        )
        if sdxl_tags_b:
            return sdxl_tags_b

    tags: List[str] = []
    raw_w_fb = sess_dict.get("weather")
    if isinstance(raw_w_fb, Mapping):
        act_w_fb = raw_w_fb.get("active") if isinstance(raw_w_fb.get("active"), Mapping) else raw_w_fb
        weather_str_fb = str(act_w_fb.get("archetype") or "")
    else:
        weather_str_fb = str(raw_w_fb or "")
    text_corpus = f"{out_dict.get('scene_title', '')} {out_dict.get('narrative', '')} {weather_str_fb} {sess_dict.get('season', '')}".lower()

    if "rain" in text_corpus:
        if is_indoor:
            tags.append("rain, raindrops on window, rain reflections on glass, wet windowsill, moody rain atmosphere")
        else:
            tags.append("rain, falling raindrops, wet pavement, puddles with reflections, overcast sky")
    elif "snow" in text_corpus:
        if is_indoor:
            tags.append("frost on window glass, snow outside window, winter chill, cozy warm indoor")
        else:
            tags.append("falling snowflakes, snow covered ground, winter atmosphere, cold breath, overcast winter sky")
    elif "spring" in text_corpus or "sakura" in text_corpus or "cherry blossom" in text_corpus:
        tags.append("falling cherry blossom petals, sakura petals drifting, gentle spring breeze")
    elif "autumn" in text_corpus or "fall" in text_corpus:
        tags.append("falling autumn leaves, golden ginkgo leaves, crisp autumn air")
    else:
        # Default scenario ambient particles
        scen = str(session.get("scenario", "")).lower()
        if "fantasy" in scen:
            tags.append("floating glowing motes, subtle light particles")
        elif "cyber" in scen:
            tags.append("neon glow reflections, faint steam, futuristic haze")
        elif is_indoor and time_phase in ("Morning", "Afternoon", "Early Morning"):
            tags.append("floating dust motes in sunlight, soft light rays")
        elif not is_indoor:
            tags.append("gentle breeze, tranquil air")

    return _join_tags(tags)


def format_mood_tags(
    action: Dict[str, Any],
    outcome: Dict[str, Any],
    is_intimate: bool = False,
    is_combat: bool = False
) -> str:
    """Maps turn action, emotional intent, and check tier to visual mood and lighting tone."""
    if is_intimate:
        return "intimate atmosphere, romantic mood, soft warm lighting, delicate highlights, dreamy ambiance"
    if is_combat:
        return "dynamic lighting, dramatic high-contrast shadows, intense atmosphere, action scene, sparks, cinematic tension"

    intent = str(action.get("intent") or "").lower()
    if intent in ("stealth_covert", "eavesdrop", "pickpocket", "hide"):
        return "dim lighting, deep shadows, moody chiaroscuro, suspenseful atmosphere, muted colors"

    check = action.get("check")
    tier = getattr(check, "tier", None) or (check.get("tier") if isinstance(check, dict) else None) or action.get("tier", "")
    tier_clean = str(tier).lower()
    if "crit_success" in tier_clean or "crit_pass" in tier_clean:
        return "warm radiant lighting, cheerful atmosphere, bright highlights, uplifting mood"
    if "crit_fail" in tier_clean:
        return "dramatic shadows, high contrast, tense atmosphere, cinematic gloom"

    return "peaceful atmosphere, clean lighting, clear details"


def _get_npc_profile(session_id: int, npc_name: str, session: Dict[str, Any]) -> Dict[str, Any]:
    """Retrieves or builds the NPC profile dict from DB contacts, world roster, or session current_npcs."""
    clean_name = str(npc_name or "").strip()
    profile = {"name": clean_name}
    if isinstance(session, dict) and session.get("scenario"):
        profile["_scenario"] = str(session.get("scenario"))

    # 1. Check session current_npcs
    curr_npcs = session.get("current_npcs") or []
    for entry in curr_npcs:
        if isinstance(entry, dict) and entry.get("name") and entry["name"].strip().lower() == clean_name.lower():
            profile.update(entry)
            _e_ag = _resolve_profile_age_group(entry)
            if _e_ag and not profile.get("age_group"):
                profile["age_group"] = _e_ag
            break

    # 2. Check DB contacts and world_roster fallback
    if session_id:
        try:
            contact = db.get_contact(session_id, clean_name)
            if contact:
                if not profile.get("race") and contact.get("race"):
                    profile["race"] = contact["race"]
                if not profile.get("gender") and contact.get("gender"):
                    profile["gender"] = contact["gender"]
                if not profile.get("species") and contact.get("species"):
                    profile["species"] = contact["species"]
                if contact.get("appearance"):
                    p_app = dict(profile.get("appearance") or {})
                    p_app.update(contact["appearance"])
                    profile["appearance"] = p_app
                if not profile.get("description") and contact.get("basic_info"):
                    profile["description"] = contact["basic_info"].get("description", "")
                if not profile.get("age_group"):
                    _c_ag = _resolve_profile_age_group(contact)
                    if _c_ag:
                        profile["age_group"] = _c_ag
        except Exception as e:
            logger.debug("Failed to fetch contact for %s: %s", clean_name, e)

        try:
            roster_row = db.get_world_roster_npc(session_id, clean_name)
            if roster_row:
                if not profile.get("race") and roster_row.get("race"):
                    profile["race"] = roster_row["race"]
                if not profile.get("gender") and roster_row.get("gender"):
                    profile["gender"] = roster_row["gender"]
                if not profile.get("species") and roster_row.get("species"):
                    profile["species"] = roster_row["species"]
                if not profile.get("role") and roster_row.get("role"):
                    profile["role"] = roster_row["role"]
                if isinstance(roster_row.get("appearance"), dict) and roster_row["appearance"]:
                    p_app = dict(profile.get("appearance") or {})
                    for _ak, _av in roster_row["appearance"].items():
                        if _ak not in p_app or not p_app.get(_ak):
                            p_app[_ak] = _av
                    profile["appearance"] = p_app
                _r_basic = roster_row.get("basic_info") if isinstance(roster_row.get("basic_info"), dict) else {}
                if not profile.get("description") and _r_basic.get("description"):
                    profile["description"] = _r_basic.get("description", "")
                if not profile.get("age_group"):
                    _r_ag = _resolve_profile_age_group(roster_row)
                    if _r_ag:
                        profile["age_group"] = _r_ag
        except Exception as e:
            logger.debug("Failed to fetch world_roster NPC for %s: %s", clean_name, e)

    return profile


def compose_turn_image_prompt(
    session: Dict[str, Any],
    outcome: Optional[Dict[str, Any]] = None,
    action: Optional[Dict[str, Any]] = None,
    *,
    user_settings: Optional[Mapping[str, Any]] = None,
) -> ComposedImagePrompt:
    """
    Main entry point for assembling the SDXL / Illustrious prompt and resolution for a turn.
    Dynamically blends location archetype, active room props, time-of-day clock lighting,
    weather particles, and atmospheric mood.
    """
    outcome = outcome or {}
    action = action or {}
    session_id = session.get("id") or 0
    scen_key = session.get("scenario", "fantasy")
    style_tags = SCENARIO_STYLE_TOKENS.get(scen_key, DEFAULT_STYLE_TOKENS)

    # 1. Spatial Location & Archetype
    location = outcome.get("location") or session.get("current_location") or ""
    scene_title = outcome.get("scene_title") or session.get("scene_title") or ""
    focal_point = outcome.get("focal_point") or session.get("focal_point") or ""
    if not focal_point and isinstance(session.get("scene_stage_state"), dict):
        p_ancs = session["scene_stage_state"].get("player_anchors")
        if isinstance(p_ancs, dict):
            for _anc in p_ancs.values():
                if isinstance(_anc, dict) and _anc.get("focal_point"):
                    focal_point = str(_anc["focal_point"])
                    break
    curr_nid_img = str(outcome.get("current_node_id") or session.get("current_node_id") or "").strip()
    curr_node_img = session.get("current_world_node") if isinstance(session.get("current_world_node"), dict) else None
    if curr_node_img is None and session_id and curr_nid_img:
        try:
            curr_node_img = db.get_world_node(int(session_id), curr_nid_img)
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            curr_node_img = None
    realm_hud_img = session.get("realm_hud") if isinstance(session.get("realm_hud"), dict) else {}
    realm_id_img = str(realm_hud_img.get("realm_id") or session.get("active_realm_id") or "").strip()
    if (not realm_hud_img or not realm_id_img) and session_id:
        try:
            from mechanics.world.locations.realms.summary import build_session_realm_summary

            rs_img = build_session_realm_summary(int(session_id), curr_nid_img)
            curr_r_img = rs_img.get("current_realm") or {}
            if curr_r_img:
                realm_hud_img = dict(curr_r_img)
                if not realm_id_img and curr_r_img.get("realm_id"):
                    realm_id_img = str(curr_r_img["realm_id"]).strip()
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            pass

    scenery_archetype_tags, heuristic_indoor = format_scenery_archetype_tags(
        location=location,
        scene_title=scene_title,
        scenario=scen_key
    )
    if isinstance(curr_node_img, dict) and curr_node_img.get("is_enclosed") is not None:
        try:
            is_indoor = bool(int(curr_node_img["is_enclosed"]))
        except (TypeError, ValueError):
            is_indoor = bool(curr_node_img["is_enclosed"])
    elif location.strip():
        is_indoor = bool(
            is_scene_sheltered_or_indoor(
                session,
                current_node=curr_node_img,
                location=location,
                realm_id=realm_id_img,
            )
        )
    else:
        is_indoor = bool(heuristic_indoor)

    # 2. In-Game 24-Hour Clock & Lighting
    curr_min = (
        outcome.get("current_minute")
        if outcome.get("current_minute") is not None
        else session.get("current_minute")
    )
    time_desc = str(outcome.get("time_of_day") or session.get("time_of_day") or session.get("formatted_time") or "")
    if isinstance(session.get("calendar"), dict) and session["calendar"].get("season"):
        img_season = str(session["calendar"]["season"])
    elif (
        outcome.get("current_day") is not None
        or session.get("current_day") is not None
        or bool(session.get("calendar_state") or session.get("calendar_state_json"))
    ):
        eff_day_img = _safe_int(outcome.get("current_day") or session.get("current_day"), 1) or 1
        cal_state_img = (
            session.get("calendar_state")
            if isinstance(session.get("calendar_state"), dict)
            else session.get("calendar_state_json")
        )
        img_season = str(
            resolve_calendar_date(
                eff_day_img,
                season_length=normalize_season_length(session.get("season_length")),
                calendar_state=cal_state_img,
            ).get("season")
            or "spring"
        )
    else:
        img_season = str(session.get("season") or "spring")
    time_lighting_tags, time_phase = format_time_lighting_tags(
        minute=curr_min,
        is_indoor=is_indoor,
        time_desc=time_desc,
        season=img_season,
    )

    # 3. Active Room Props & Focal Anchors
    physical_state = outcome.get("_physical_state") or session.get("physical_state") or {}
    raw_props = outcome.get("props") or (physical_state.get("props") if isinstance(physical_state, dict) else None) or session.get("props")
    if not raw_props and (curr_nid_img or location):
        try:
            from mechanics.world.locations.seeds import get_detailed_node_props, get_room_contextual_props
            if curr_nid_img:
                raw_props = get_detailed_node_props(int(session_id or 0), curr_nid_img, scenario_key=scen_key)
            else:
                raw_props = get_room_contextual_props(location)
        except Exception:
            raw_props = None
    props_tags = format_props_tags(props_data=raw_props, focal_point=focal_point, max_props=3)

    # 4. Weather, Seasonal Particles & Atmospheric Dust (single resolve_current_weather lookup)
    sess_for_weather = dict(session)
    if isinstance(curr_node_img, dict) and not isinstance(sess_for_weather.get("current_world_node"), dict):
        sess_for_weather["current_world_node"] = curr_node_img
    if realm_hud_img and not isinstance(sess_for_weather.get("realm_hud"), dict):
        sess_for_weather["realm_hud"] = realm_hud_img
    if realm_id_img and not sess_for_weather.get("active_realm_id"):
        sess_for_weather["active_realm_id"] = realm_id_img
    _ts_stasis_img = False
    _raw_ts_img = realm_hud_img.get("time_scale")
    if _raw_ts_img is not None:
        try:
            _ts_stasis_img = float(_raw_ts_img) <= 0.0
        except (TypeError, ValueError):
            _ts_stasis_img = False
    is_stasis_img = bool(
        _ts_stasis_img
        or (isinstance(session.get("calendar"), dict) and session["calendar"].get("is_temporal_stasis"))
        or realm_id_img == SPIRIT_REALM_ID
    )
    img_cal_state = (
        sess_for_weather.get("calendar_state")
        if isinstance(sess_for_weather.get("calendar_state"), dict)
        else sess_for_weather.get("calendar_state_json")
    )
    eff_day_img_s = _safe_int(outcome.get("current_day") or sess_for_weather.get("current_day"), 1) or 1
    eff_min_img_s = _safe_int(curr_min, 480)
    has_auth_clock_img = (
        sess_for_weather.get("current_day") is not None
        or outcome.get("current_day") is not None
        or isinstance(sess_for_weather.get("calendar"), dict)
        or bool(img_cal_state)
    )
    _w_raw_img = sess_for_weather.get("weather")
    if has_auth_clock_img and not (isinstance(_w_raw_img, dict) and isinstance(_w_raw_img.get("active"), dict)):
        _w_raw_img = resolve_current_weather(
            int(session_id or 0),
            eff_day_img_s,
            eff_min_img_s,
            season_length=normalize_season_length(sess_for_weather.get("season_length")),
            calendar_state=img_cal_state,
            scenario_key=scen_key,
            realm_id=realm_id_img,
            is_temporal_stasis=is_stasis_img,
            is_indoor=is_indoor,
        )
        if isinstance(_w_raw_img, dict) and isinstance(_w_raw_img.get("active"), dict):
            sess_for_weather["weather"] = _w_raw_img
    _w_active_img = (
        _w_raw_img.get("active")
        if isinstance(_w_raw_img, dict) and isinstance(_w_raw_img.get("active"), dict)
        else (_w_raw_img if isinstance(_w_raw_img, dict) else {})
    )
    img_weather_arch = str((_w_active_img or {}).get("archetype") or (_w_raw_img if isinstance(_w_raw_img, str) else "clear") or "clear").strip().lower()
    weather_tags = format_weather_and_atmosphere_tags(
        session=sess_for_weather,
        outcome=outcome,
        is_indoor=is_indoor,
        time_phase=time_phase
    )

    # 5. Scene Emotional Mood & Lighting Highlights
    act_intent = str(action.get("intent") or "").lower()
    act_sub_intent = str(action.get("sub_intent") or "").lower()
    desire_room_state_img = session.get("desire_room_state") if isinstance(session.get("desire_room_state"), dict) else {}
    is_nsfw_scen = bool(
        scen_key in NSFW_SCENARIOS
        or str(scen_key or "").strip().lower().startswith("nsfw_")
        or session.get("in_desire_room")
        or desire_room_state_img.get("phase") == "active"
        or curr_nid_img in DESIRE_ROOM_NODE_IDS
    )
    exc_st_img = (physical_state.get("excitement") or {}) if isinstance(physical_state, dict) else {}
    flow_st_img = (physical_state.get("intimacy_flow") or {}) if isinstance(physical_state, dict) else {}
    climax_st_img = (physical_state.get("climax_state") or {}) if isinstance(physical_state, dict) else {}
    iu_raw_img = outcome.get("intimate_update") if isinstance(outcome.get("intimate_update"), dict) else None
    img_stage = str(
        exc_st_img.get("stage")
        or flow_st_img.get("stage")
        or (iu_raw_img.get("stage") if iu_raw_img else "")
        or ""
    ).strip().upper()
    is_turn_off_img = bool(
        exc_st_img.get("turn_off_terminated")
        or (iu_raw_img and iu_raw_img.get("turn_off_terminated"))
    )
    _iu_stage = str(iu_raw_img.get("stage") or "").strip().upper() if iu_raw_img else ""
    iu_signals_intimate = bool(
        iu_raw_img
        and not iu_raw_img.get("turn_off_terminated")
        and (iu_raw_img.get("active") is True or _iu_stage in ("S3", "S4", "S5", "S6"))
    )
    is_intimate = bool(
        (not is_turn_off_img)
        and (
            act_intent == "intimate_act"
            or any(k in act_sub_intent for k in ("kiss", "foreplay", "oral", "intercourse", "aftercare", "undress"))
            or iu_signals_intimate
            or img_stage in ("S3", "S4", "S5", "S6")
        )
    )
    img_explicitness = normalize_sdxl_intimate_explicitness(
        (user_settings or {}).get("sdxl_intimate_explicitness")
        if isinstance(user_settings, Mapping) and user_settings.get("sdxl_intimate_explicitness") is not None
        else session.get("sdxl_intimate_explicitness")
    )
    img_framing = normalize_sdxl_intimate_framing(
        (user_settings or {}).get("sdxl_intimate_framing")
        if isinstance(user_settings, Mapping) and user_settings.get("sdxl_intimate_framing") is not None
        else session.get("sdxl_intimate_framing")
    )
    img_act_type = str(
        flow_st_img.get("last_act")
        or exc_st_img.get("last_act")
        or exc_st_img.get("act_type")
        or (iu_raw_img.get("act_type") if iu_raw_img else "")
        or act_sub_intent
        or ""
    ).strip()
    img_scene_position = str(
        (physical_state.get("scene_position") if isinstance(physical_state, dict) else "")
        or flow_st_img.get("scene_position")
        or ""
    ).strip()
    img_contact_surface = str(
        (physical_state.get("contact_surface") if isinstance(physical_state, dict) else "")
        or flow_st_img.get("contact_surface")
        or ""
    ).strip()
    nearby_enemies = outcome.get("nearby_enemies") or session.get("nearby_enemies") or []
    mood_tags = format_mood_tags(
        action=action,
        outcome=outcome,
        is_intimate=is_intimate,
        is_combat=bool(nearby_enemies)
    )

    # 6. Authored Starting Hook Visual Cues & Scoped Duo Seasonal Art Tags
    opening_cues = str(outcome.get("visual_cues") or session.get("opening_visual_cues") or "").strip()

    _raw_fests_img = (
        outcome.get("active_festival_ids")
        or session.get("active_festival_ids")
        or (
            session.get("seasonal_mechanics_context", {}).get("active_festival_ids")
            if isinstance(session.get("seasonal_mechanics_context"), Mapping)
            else None
        )
        or (
            session.get("calendar", {}).get("active_festival_ids")
            if isinstance(session.get("calendar"), Mapping)
            else None
        )
        or ()
    )
    _active_fest_ids_img = (
        tuple(str(x).strip() for x in _raw_fests_img if str(x or "").strip())
        if isinstance(_raw_fests_img, (list, tuple, set))
        else ()
    )

    # Evaluate outdoor duo umbrella sharing & per-NPC festival readiness without leaking player garments into scene tags
    duo_umbrella_tags = ""
    duo_sheltered_canon = ""
    npc_festival_attire_canons: set[str] = set()
    phys_actors_img = (
        outcome.get("_physical_state", {}).get("actors")
        if isinstance(outcome.get("_physical_state"), dict) and isinstance(outcome.get("_physical_state", {}).get("actors"), dict)
        else (session.get("physical_state", {}).get("actors") if isinstance(session.get("physical_state"), dict) and isinstance(session.get("physical_state", {}).get("actors"), dict) else {})
    )
    p_char_img = action.get("char") or action.get("character") or (session.get("character") if isinstance(session.get("character"), dict) else {})
    p_key_img = find_player_actor_key(dict(phys_actors_img), party=[p_char_img] if p_char_img else (), session_id=int(session_id or 0)) if phys_actors_img else ""
    p_phys_img = phys_actors_img.get(p_key_img, {}) if p_key_img and isinstance(phys_actors_img, dict) else {}
    if not is_stasis_img:
        p_inv_img = session.get("inventory") or (p_char_img.get("inventory") if isinstance(p_char_img, dict) else None) or ()
        p_rd_img = inspect_actor_weather_readiness(
            (p_char_img.get("equipped") if isinstance(p_char_img, dict) else None) or (),
            p_inv_img,
            p_phys_img if isinstance(p_phys_img, dict) else None,
            active_festival_ids=_active_fest_ids_img,
            season=img_season,
        )
        coloc_cands_img: List[Dict[str, Any]] = []
        for raw_n_img in (outcome.get("npcs_present") or session.get("current_npcs") or ()):
            nm_i = str(raw_n_img.get("name") if isinstance(raw_n_img, dict) else raw_n_img).strip()
            if not nm_i:
                continue
            mk_i = match_actor_key(nm_i, phys_actors_img) if phys_actors_img else ""
            a_i = phys_actors_img.get(mk_i, {}) if mk_i and isinstance(phys_actors_img, dict) else {}
            eq_i = raw_n_img.get("equipped") if isinstance(raw_n_img, dict) else ()
            inv_i = raw_n_img.get("inventory") if isinstance(raw_n_img, dict) else ()
            rd_i = inspect_actor_weather_readiness(
                eq_i or (),
                inv_i or (),
                a_i if isinstance(a_i, dict) else None,
                active_festival_ids=_active_fest_ids_img,
                season=img_season,
            )
            if rd_i.get("has_raw_festival_attire") or rd_i.get("has_festival_attire"):
                npc_festival_attire_canons.add(canonical_actor_key(nm_i))
            coloc_cands_img.append({
                "name": nm_i,
                "readiness": rd_i,
            })
        if (not is_indoor) and not (outcome.get("nearby_enemies") or session.get("nearby_enemies")) and coloc_cands_img:
            duo_img = evaluate_duo_umbrella_sharing(
                weather_archetype=img_weather_arch,
                is_indoor=is_indoor or is_stasis_img,
                in_combat=False,
                player_readiness=p_rd_img,
                colocated_companions=coloc_cands_img,
            )
            if duo_img.get("shared"):
                duo_umbrella_tags = "sharing umbrella, holding umbrella"
                duo_sheltered_canon = canonical_actor_key(
                    str(duo_img.get("sheltered_npc_key") or duo_img.get("sheltered_npc_name") or "")
                )

    # Full Combined Environmental Block (strictly environmental; no player garment/wetness tags)
    environment_tags = _join_tags(
        scenery_archetype_tags,
        props_tags,
        time_lighting_tags,
        weather_tags,
        mood_tags,
        opening_cues,
    )

    # 7. Check tier & Action Context
    check = action.get("check")
    check_tier = getattr(check, "tier", None) or (check.get("tier") if isinstance(check, dict) else None) or action.get("tier", "")

    # Combat Check (5-pillar chassis-accurate confrontation)
    if nearby_enemies:
        enemy = nearby_enemies[0]
        subject_tags, visual_tags, gear_tags, aura_tags = _build_combat_enemy_prompt_parts(enemy)
        combat_camera = "dynamic combat angle, medium shot, action camera, dramatic depth of field, key visual"
        pact_cast_tags_str = ""
        if isinstance(action, dict) and (action.get("is_pact_skill") or str(action.get("spell_id") or "").startswith("pact_")):
            try:
                from mechanics.magic.pacts import collect_pact_sdxl_tags
                _meta_img = action.get("_pact_cast_meta") if isinstance(action.get("_pact_cast_meta"), dict) else {}
                _pid_img = str(_meta_img.get("patron_id") or action.get("patron_id") or "")
                if _pid_img:
                    pact_cast_tags_str = ", ".join(
                        collect_pact_sdxl_tags(
                            [{"patron_id": _pid_img, "tier": action.get("pact_tier", 1), "status": "active"}],
                            active_cast_patron_id=_pid_img,
                            scenario_or_key=scen_key,
                        )
                    )
            except Exception:
                pact_cast_tags_str = ""
        combat_prompt = _join_tags(
            BASE_QUALITY_TOKENS,
            style_tags,
            subject_tags,
            visual_tags,
            gear_tags,
            aura_tags,
            pact_cast_tags_str,
            combat_camera,
            environment_tags
        )
        return ComposedImagePrompt(
            prompt=combat_prompt,
            negative_prompt=DEFAULT_NEGATIVE_PROMPT,
            size=DIMENSION_WIDE,
            orientation="wide",
            character_count=1
        )

    # Determine NPCs in the scene (excluding player)
    dialogue_partner = outcome.get("dialogue_partner") or session.get("dialogue_partner")
    npcs_present = outcome.get("npcs_present") or session.get("current_npcs") or []
    raw_npc_names: List[str] = []

    if dialogue_partner:
        raw_npc_names.append(dialogue_partner)
    for n in npcs_present:
        n_name = n.get("name") if isinstance(n, dict) else str(n)
        if n_name and n_name not in raw_npc_names:
            raw_npc_names.append(n_name)

    # Filter out player name / invalid entries
    actor_char = action.get("char") or action.get("character") or {}
    player_name = (actor_char.get("name") if isinstance(actor_char, dict) else "") or "adventurer"
    valid_npcs = [
        name for name in raw_npc_names
        if name and name.lower() not in (player_name.lower(), "you", "party", "none", "null")
    ]

    actor_poses = outcome.get("actor_poses") or {}
    actor_clothes = physical_state.get("actors", {}) if isinstance(physical_state, dict) else {}
    pc_age_probe = dict(actor_char) if isinstance(actor_char, dict) else {}
    if not pc_age_probe and isinstance(session.get("character"), dict):
        pc_age_probe = dict(session["character"])
    has_child_player = bool(
        is_child_age_group(_resolve_profile_age_group(pc_age_probe))
        or (
            isinstance(session.get("character"), dict)
            and is_child_age_group(_resolve_profile_age_group(session["character"]))
        )
    )

    def _nsfw_non_intimate_sfw_neg(active_presets: List[str]) -> str:
        is_water = any(str(ap or "").strip().lower() in ("activity:bath", "activity:swim") for ap in active_presets)
        return "explicit, sex, genitals, nipples" if is_water else "explicit, sex, genitals, nipples, nsfw, nude"

    # Case 0: No NPCs present -> Pure Scenery (Wide)
    if not valid_npcs:
        camera_tags = "wide angle, landscape orientation, establishing shot, highly detailed environment, depth of field, atmospheric perspective, rich architectural details, key visual"
        scene_prompt = _join_tags(
            BASE_QUALITY_TOKENS,
            style_tags,
            "scenery, no humans, landscape",
            environment_tags,
            camera_tags
        )
        return ComposedImagePrompt(
            prompt=scene_prompt,
            negative_prompt=DEFAULT_NEGATIVE_PROMPT,
            size=DIMENSION_WIDE,
            orientation="wide",
            character_count=0
        )

    # Case 1: Exactly 1 NPC (or 1 focal NPC with no active partner) -> Portrait (832x1216)
    if len(valid_npcs) == 1:
        focal_name = valid_npcs[0]
        profile = _get_npc_profile(session_id, focal_name, session)
        _fk = match_actor_key(focal_name, actor_clothes) if actor_clothes else ""
        _f_actor = actor_clothes.get(_fk or focal_name, {}) if isinstance(actor_clothes, dict) else {}
        profile["_scenario"] = scen_key
        profile["_clothing_state"] = _f_actor.get("clothing", {})
        profile["_canonical_outfit"] = _f_actor.get("canonical_outfit", {})
        profile["_active_outfit_preset"] = _f_actor.get("active_outfit_preset", "")
        profile["_wardrobe_meta"] = _f_actor.get("wardrobe_meta", {})
        profile["_is_wet"] = bool(_f_actor.get("is_wet"))
        profile["_is_bloodied"] = bool(_f_actor.get("is_bloodied"))
        profile["_is_adult_combat"] = bool(is_nsfw_scen and (bool(nearby_enemies) or str((physical_state.get("combat_focus") if isinstance(physical_state, Mapping) else "") or "").lower() not in ("", "none")))
        profile["_is_temporal_stasis"] = is_stasis_img
        if not is_stasis_img and not (isinstance(profile["_wardrobe_meta"], dict) and profile["_wardrobe_meta"].get("seasonal_sdxl_tags")):
            try:
                from mechanics.characters.wardrobe import resolve_npc_wardrobe

                _w_sdxl_1 = resolve_npc_wardrobe(
                    profile,
                    session=sess_for_weather,
                    scen_key=scen_key,
                    location_str=location,
                    node_id=curr_nid_img,
                    current_day=eff_day_img_s,
                    current_minute=eff_min_img_s,
                    is_on_screen_frozen=bool(_f_actor.get("active_outfit_preset") or _f_actor.get("clothing")),
                    is_indoor=is_indoor,
                    weather_archetype=img_weather_arch,
                    season=img_season,
                    active_festival_ids=_active_fest_ids_img or None,
                )
                profile["_seasonal_sdxl_tags"] = str(_w_sdxl_1.get("seasonal_sdxl_tags") or "")
            except Exception:
                pass
        if (
            not is_stasis_img
            and canonical_actor_key(focal_name) in npc_festival_attire_canons
            and not _is_frozen_or_protected_npc_outfit(_f_actor)
        ):
            _cur_s_sdxl_1 = str(profile.get("_seasonal_sdxl_tags") or "").strip()
            if "festival outfit" not in _cur_s_sdxl_1.lower():
                profile["_seasonal_sdxl_tags"] = _join_tags(_cur_s_sdxl_1, "festival outfit")

        has_child_focal = has_child_player or is_child_age_group(_resolve_profile_age_group(profile))
        eff_intimate = False if has_child_focal else is_intimate
        eff_env = environment_tags
        if has_child_focal:
            eff_mood = format_mood_tags(
                action=action,
                outcome=outcome,
                is_intimate=False,
                is_combat=bool(nearby_enemies),
            )
            eff_env = _strip_child_nsfw_tags(
                _join_tags(
                    scenery_archetype_tags,
                    props_tags,
                    time_lighting_tags,
                    weather_tags,
                    eff_mood,
                    opening_cues,
                )
            )

        gender_raw = str(profile.get("gender") or "female").lower()
        if str(profile.get("race") or "").strip().lower() in ("kitsune:myobu_fox", "ghoul:canid"):
            gender_tag = "1animal, no humans"
        else:
            gender_tag = "1girl" if gender_raw in ("female", "f", "woman", "girl") else "1boy"
        app_tags = format_npc_appearance_tags(profile, intimate_context=bool(eff_intimate and is_nsfw_scen and not has_child_focal))

        if eff_intimate and is_nsfw_scen and not has_child_focal:
            intimate_block = compose_intimate_scene_sdxl_block(
                explicitness=img_explicitness,
                framing=img_framing,
                act_type=img_act_type,
                scene_position=img_scene_position,
                contact_surface=img_contact_surface,
                stage=img_stage,
                climax_state=climax_st_img,
                excitement_state=exc_st_img,
                partner_profiles=[profile],
                partner_actors=[_f_actor],
                player_char=p_char_img if isinstance(p_char_img, Mapping) else {},
                player_actor=p_phys_img if isinstance(p_phys_img, Mapping) else {},
                action_label=str(action.get("label") or ""),
                desire_room_state=desire_room_state_img,
                location=location,
                node_id=curr_nid_img,
            )
            eff_neg = DEFAULT_NEGATIVE_PROMPT
            if intimate_block["allow_pov_hand"]:
                eff_neg = _strip_negative_token(eff_neg, "pov hand")
            eff_neg = _join_tags(
                eff_neg,
                intimate_block["extra_negative_tags"],
                profile.get("_sdxl_clothing_negatives") or [],
            )
            partner_expr = intimate_block["partner_expressions"][0] if intimate_block["partner_expressions"] else format_expression_tags(check_tier, action.get("label", ""), intimate_context=True)
            partner_pose = intimate_block["partner_poses"][0] if intimate_block["partner_poses"] else ""

            if intimate_block["mode"] == "duo_with_pc":
                pc_prof: Dict[str, Any] = dict(p_char_img) if isinstance(p_char_img, Mapping) else {}
                pc_prof.setdefault("name", player_name)
                pc_prof.setdefault("gender", "male")
                pc_prof["_clothing_state"] = p_phys_img.get("clothing", {}) if isinstance(p_phys_img, Mapping) else {}
                pc_prof["_canonical_outfit"] = p_phys_img.get("canonical_outfit", {}) if isinstance(p_phys_img, Mapping) else {}
                pc_prof["_active_outfit_preset"] = p_phys_img.get("active_outfit_preset", "") if isinstance(p_phys_img, Mapping) else ""
                pc_prof["_is_temporal_stasis"] = is_stasis_img
                pc_app_tags = format_npc_appearance_tags(pc_prof, intimate_context=True)
                pc_cloth_negs = pc_prof.get("_sdxl_clothing_negatives") or []
                if pc_cloth_negs:
                    eff_neg = _join_tags(eff_neg, pc_cloth_negs)
                pc_pose = str((p_phys_img.get("posture") if isinstance(p_phys_img, Mapping) else "") or "intimate embrace").strip().lower()
                header_duo = _join_tags(
                    BASE_QUALITY_TOKENS,
                    style_tags,
                    intimate_block["count_tag"],
                    intimate_block["scene_action_tags"],
                    intimate_block["camera_tags"],
                    eff_env,
                    intimate_block["desire_surface_tags"],
                )
                duo_pc_prompt = (
                    f"{header_duo}, BREAK, "
                    f"{app_tags}, {partner_expr}, {partner_pose}, BREAK, "
                    f"{pc_app_tags}, {pc_pose}"
                )
                return ComposedImagePrompt(
                    prompt=duo_pc_prompt,
                    negative_prompt=eff_neg,
                    size=DIMENSION_WIDE,
                    orientation="wide",
                    focal_npc=focal_name,
                    character_count=2,
                )

            pov_prompt = _join_tags(
                BASE_QUALITY_TOKENS,
                style_tags,
                intimate_block["count_tag"],
                app_tags,
                partner_expr,
                intimate_block["scene_action_tags"],
                partner_pose,
                intimate_block["camera_tags"],
                eff_env,
                intimate_block["desire_surface_tags"],
            )
            return ComposedImagePrompt(
                prompt=pov_prompt,
                negative_prompt=eff_neg,
                size=DIMENSION_PORTRAIT,
                orientation="portrait",
                focal_npc=focal_name,
                character_count=1,
            )

        expr_tags = format_expression_tags(check_tier, action.get("label", ""), intimate_context=bool(eff_intimate and is_nsfw_scen and not has_child_focal))
        pose_tags = format_pose_tags(actor_poses.get(focal_name, {}), location=location, focal_point=focal_point)
        camera_tags = "medium shot, upper body, facing viewer, eye level, looking at viewer, shallow depth of field, blurry background, bokeh, cinematic lighting, key visual"
        _solo_umbrella = (
            duo_umbrella_tags
            if (
                duo_umbrella_tags
                and (not duo_sheltered_canon or canonical_actor_key(focal_name) == duo_sheltered_canon)
            )
            else ""
        )

        solo_prompt = _join_tags(
            BASE_QUALITY_TOKENS,
            style_tags,
            gender_tag,
            app_tags,
            expr_tags,
            pose_tags,
            camera_tags,
            eff_env,
            _solo_umbrella,
        )
        eff_neg = DEFAULT_NEGATIVE_PROMPT
        if has_child_focal:
            solo_prompt = _strip_child_nsfw_tags(solo_prompt)
            eff_neg = _join_tags(DEFAULT_NEGATIVE_PROMPT, _CHILD_NEGATIVE_EXTRA, profile.get("_sdxl_clothing_negatives") or [])
        elif not is_nsfw_scen:
            eff_neg = _join_tags(
                DEFAULT_NEGATIVE_PROMPT,
                "nsfw, nude, nipples, explicit",
                profile.get("_sdxl_clothing_negatives") or [],
            )
        elif is_nsfw_scen and not eff_intimate:
            eff_neg = _join_tags(
                DEFAULT_NEGATIVE_PROMPT,
                _nsfw_non_intimate_sfw_neg([str(_f_actor.get("active_outfit_preset") or "")]),
                profile.get("_sdxl_clothing_negatives") or [],
            )
        elif profile.get("_sdxl_clothing_negatives"):
            eff_neg = _join_tags(DEFAULT_NEGATIVE_PROMPT, profile.get("_sdxl_clothing_negatives") or [])
        return ComposedImagePrompt(
            prompt=solo_prompt,
            negative_prompt=eff_neg,
            size=DIMENSION_PORTRAIT,
            orientation="portrait",
            focal_npc=focal_name,
            character_count=1
        )

    # Case 2: Multi-character (2+ NPCs) -> Wide (1216x832) using Strategy B (BREAK) + Strategy C (Cap at 2)
    npc1_name, npc2_name = valid_npcs[0], valid_npcs[1]
    p1 = _get_npc_profile(session_id, npc1_name, session)
    p2 = _get_npc_profile(session_id, npc2_name, session)
    _ak1 = match_actor_key(npc1_name, actor_clothes) if actor_clothes else ""
    _ak2 = match_actor_key(npc2_name, actor_clothes) if actor_clothes else ""
    _a1 = actor_clothes.get(_ak1 or npc1_name, {}) if isinstance(actor_clothes, dict) else {}
    _a2 = actor_clothes.get(_ak2 or npc2_name, {}) if isinstance(actor_clothes, dict) else {}
    p1["_scenario"] = scen_key
    p2["_scenario"] = scen_key
    p1["_clothing_state"] = _a1.get("clothing", {})
    p2["_clothing_state"] = _a2.get("clothing", {})
    p1["_canonical_outfit"] = _a1.get("canonical_outfit", {})
    p2["_canonical_outfit"] = _a2.get("canonical_outfit", {})
    p1["_active_outfit_preset"] = _a1.get("active_outfit_preset", "")
    p2["_active_outfit_preset"] = _a2.get("active_outfit_preset", "")
    p1["_wardrobe_meta"] = _a1.get("wardrobe_meta", {})
    p2["_wardrobe_meta"] = _a2.get("wardrobe_meta", {})
    p1["_is_wet"] = bool(_a1.get("is_wet"))
    p2["_is_wet"] = bool(_a2.get("is_wet"))
    p1["_is_bloodied"] = bool(_a1.get("is_bloodied"))
    p2["_is_bloodied"] = bool(_a2.get("is_bloodied"))
    _is_adult_cbt_m = bool(is_nsfw_scen and (bool(nearby_enemies) or str((physical_state.get("combat_focus") if isinstance(physical_state, Mapping) else "") or "").lower() not in ("", "none")))
    p1["_is_adult_combat"] = _is_adult_cbt_m
    p2["_is_adult_combat"] = _is_adult_cbt_m
    p1["_is_temporal_stasis"] = is_stasis_img
    p2["_is_temporal_stasis"] = is_stasis_img
    if not is_stasis_img:
        try:
            from mechanics.characters.wardrobe import resolve_npc_wardrobe

            for _p_pair, _act_pair in ((p1, _a1), (p2, _a2)):
                _wm_p = _p_pair.get("_wardrobe_meta")
                if not (isinstance(_wm_p, dict) and _wm_p.get("seasonal_sdxl_tags")):
                    _w_sdxl_p = resolve_npc_wardrobe(
                        _p_pair,
                        session=sess_for_weather,
                        scen_key=scen_key,
                        location_str=location,
                        node_id=curr_nid_img,
                        current_day=eff_day_img_s,
                        current_minute=eff_min_img_s,
                        is_on_screen_frozen=bool(_act_pair.get("active_outfit_preset") or _act_pair.get("clothing")),
                        is_indoor=is_indoor,
                        weather_archetype=img_weather_arch,
                        season=img_season,
                        active_festival_ids=_active_fest_ids_img or None,
                    )
                    _p_pair["_seasonal_sdxl_tags"] = str(_w_sdxl_p.get("seasonal_sdxl_tags") or "")
        except Exception:
            pass
        for _p_pair, _act_pair, _nm_pair in ((p1, _a1, npc1_name), (p2, _a2, npc2_name)):
            if (
                canonical_actor_key(_nm_pair) in npc_festival_attire_canons
                and not _is_frozen_or_protected_npc_outfit(_act_pair)
            ):
                _cur_s_sdxl_p = str(_p_pair.get("_seasonal_sdxl_tags") or "").strip()
                if "festival outfit" not in _cur_s_sdxl_p.lower():
                    _p_pair["_seasonal_sdxl_tags"] = _join_tags(_cur_s_sdxl_p, "festival outfit")

    has_child_focal = (
        has_child_player
        or is_child_age_group(_resolve_profile_age_group(p1))
        or is_child_age_group(_resolve_profile_age_group(p2))
        or any(
            is_child_age_group(_resolve_profile_age_group(_get_npc_profile(session_id, _vn, session)))
            for _vn in valid_npcs[2:]
        )
    )
    eff_intimate = False if has_child_focal else is_intimate
    eff_env = environment_tags
    if has_child_focal:
        eff_mood = format_mood_tags(
            action=action,
            outcome=outcome,
            is_intimate=False,
            is_combat=bool(nearby_enemies),
        )
        eff_env = _strip_child_nsfw_tags(
            _join_tags(
                scenery_archetype_tags,
                props_tags,
                time_lighting_tags,
                weather_tags,
                eff_mood,
                opening_cues,
            )
        )

    g1 = "girl" if str(p1.get("gender", "female")).lower() in ("female", "f", "woman", "girl") else "boy"
    g2 = "girl" if str(p2.get("gender", "female")).lower() in ("female", "f", "woman", "girl") else "boy"

    if g1 == "girl" and g2 == "girl":
        count_tag = "2girls"
    elif g1 == "boy" and g2 == "boy":
        count_tag = "2boys"
    else:
        count_tag = "1boy, 1girl"

    app1 = format_npc_appearance_tags(p1, intimate_context=bool(eff_intimate and is_nsfw_scen and not has_child_focal))
    app2 = format_npc_appearance_tags(p2, intimate_context=bool(eff_intimate and is_nsfw_scen and not has_child_focal))

    if eff_intimate and is_nsfw_scen and not has_child_focal:
        grp_block = compose_intimate_scene_sdxl_block(
            explicitness=img_explicitness,
            framing=img_framing,
            act_type=img_act_type,
            scene_position=img_scene_position,
            contact_surface=img_contact_surface,
            stage=img_stage,
            climax_state=climax_st_img,
            excitement_state=exc_st_img,
            partner_profiles=[p1, p2],
            partner_actors=[_a1, _a2],
            player_char=p_char_img if isinstance(p_char_img, Mapping) else {},
            player_actor=p_phys_img if isinstance(p_phys_img, Mapping) else {},
            action_label=str(action.get("label") or ""),
            desire_room_state=desire_room_state_img,
            location=location,
            node_id=curr_nid_img,
        )
        g_expr1 = grp_block["partner_expressions"][0] if len(grp_block["partner_expressions"]) > 0 else format_expression_tags(check_tier, action.get("label", ""), intimate_context=True)
        g_expr2 = grp_block["partner_expressions"][1] if len(grp_block["partner_expressions"]) > 1 else format_expression_tags(check_tier, action.get("label", ""), intimate_context=True)
        g_pose1 = grp_block["partner_poses"][0] if len(grp_block["partner_poses"]) > 0 else "leaning close"
        g_pose2 = grp_block["partner_poses"][1] if len(grp_block["partner_poses"]) > 1 else "leaning close"
        grp_header = _join_tags(
            BASE_QUALITY_TOKENS,
            style_tags,
            grp_block["count_tag"],
            grp_block["scene_action_tags"],
            grp_block["camera_tags"],
            eff_env,
            grp_block["desire_surface_tags"],
        )
        grp_prompt = (
            f"{grp_header}, BREAK, "
            f"{g1} on the left, {app1}, {g_expr1}, {g_pose1}, BREAK, "
            f"{g2} on the right, {app2}, {g_expr2}, {g_pose2}"
        )
        eff_neg = DEFAULT_NEGATIVE_PROMPT
        if grp_block["allow_pov_hand"]:
            eff_neg = _strip_negative_token(eff_neg, "pov hand")
        eff_neg = _join_tags(
            eff_neg,
            grp_block["extra_negative_tags"],
            p1.get("_sdxl_clothing_negatives") or [],
            p2.get("_sdxl_clothing_negatives") or [],
        )
        return ComposedImagePrompt(
            prompt=grp_prompt,
            negative_prompt=eff_neg,
            size=DIMENSION_WIDE,
            orientation="wide",
            focal_npc=npc1_name,
            character_count=len(valid_npcs),
        )

    expr1 = format_expression_tags(check_tier, action.get("label", ""), intimate_context=bool(eff_intimate and is_nsfw_scen and not has_child_focal))
    expr2 = "gentle smile, calm, looking at viewer"
    pose1 = format_pose_tags(actor_poses.get(npc1_name, {}), location=location, focal_point=focal_point)
    pose2 = format_pose_tags(actor_poses.get(npc2_name, {}), location=location, focal_point=focal_point)

    height_diff_tag = ""
    if (
        str(p1.get("race") or "").strip().lower() not in ("kitsune:myobu_fox", "ghoul:canid")
        and str(p2.get("race") or "").strip().lower() not in ("kitsune:myobu_fox", "ghoul:canid")
    ):
        _app1_dict = p1.get("appearance") if isinstance(p1.get("appearance"), dict) else {}
        _app2_dict = p2.get("appearance") if isinstance(p2.get("appearance"), dict) else {}
        _raw_s1 = _app1_dict.get("stature") or _app1_dict.get("height") or ""
        _raw_s2 = _app2_dict.get("stature") or _app2_dict.get("height") or ""
        if _raw_s1 or _raw_s2:
            _rank_map = {"miniature": 1, "short": 2, "below_average": 3, "average": 4, "tall": 5, "towering": 6}
            _r1 = _rank_map.get(normalize_stature_tier(str(_raw_s1 or "average")), 4)
            _r2 = _rank_map.get(normalize_stature_tier(str(_raw_s2 or "average")), 4)
            if _r1 - _r2 >= 2:
                height_diff_tag = "height difference"
                if "tall" not in [t.strip().lower() for t in app1.split(",")]:
                    app1 = _join_tags(app1, "tall")
                if "short" not in [t.strip().lower() for t in app2.split(",")]:
                    app2 = _join_tags(app2, "short")
            elif _r2 - _r1 >= 2:
                height_diff_tag = "height difference"
                if "short" not in [t.strip().lower() for t in app1.split(",")]:
                    app1 = _join_tags(app1, "short")
                if "tall" not in [t.strip().lower() for t in app2.split(",")]:
                    app2 = _join_tags(app2, "tall")

    camera_tags = "talking to each other, medium shot, cowboy shot, shallow depth of field, slight bokeh, cinematic composition, key visual"
    extra_ambient = "students in background, ambient crowd" if len(valid_npcs) > 2 else ""
    if height_diff_tag:
        count_tag = _join_tags(count_tag, height_diff_tag)

    _pair_umbrella = (
        duo_umbrella_tags
        if (
            duo_umbrella_tags
            and (
                not duo_sheltered_canon
                or canonical_actor_key(npc1_name) == duo_sheltered_canon
                or canonical_actor_key(npc2_name) == duo_sheltered_canon
            )
        )
        else ""
    )

    header_tags = _join_tags(
        BASE_QUALITY_TOKENS,
        style_tags,
        count_tag,
        camera_tags,
        eff_env,
        _pair_umbrella,
        extra_ambient
    )
    multi_prompt = (
        f"{header_tags}, BREAK, "
        f"{g1} on the left, {app1}, {expr1}, {pose1}, BREAK, "
        f"{g2} on the right, {app2}, {expr2}, {pose2}"
    )
    eff_neg = DEFAULT_NEGATIVE_PROMPT
    if has_child_focal:
        multi_prompt = _strip_child_nsfw_tags(multi_prompt)
        eff_neg = _join_tags(
            DEFAULT_NEGATIVE_PROMPT,
            _CHILD_NEGATIVE_EXTRA,
            p1.get("_sdxl_clothing_negatives") or [],
            p2.get("_sdxl_clothing_negatives") or [],
        )
    elif not is_nsfw_scen:
        eff_neg = _join_tags(
            DEFAULT_NEGATIVE_PROMPT,
            "nsfw, nude, nipples, explicit",
            p1.get("_sdxl_clothing_negatives") or [],
            p2.get("_sdxl_clothing_negatives") or [],
        )
    elif is_nsfw_scen and not eff_intimate:
        eff_neg = _join_tags(
            DEFAULT_NEGATIVE_PROMPT,
            _nsfw_non_intimate_sfw_neg([
                str(_a1.get("active_outfit_preset") or ""),
                str(_a2.get("active_outfit_preset") or ""),
            ]),
            p1.get("_sdxl_clothing_negatives") or [],
            p2.get("_sdxl_clothing_negatives") or [],
        )
    elif (p1.get("_sdxl_clothing_negatives") or p2.get("_sdxl_clothing_negatives")):
        eff_neg = _join_tags(
            DEFAULT_NEGATIVE_PROMPT,
            p1.get("_sdxl_clothing_negatives") or [],
            p2.get("_sdxl_clothing_negatives") or [],
        )

    return ComposedImagePrompt(
        prompt=multi_prompt,
        negative_prompt=eff_neg,
        size=DIMENSION_WIDE,
        orientation="wide",
        focal_npc=npc1_name,
        character_count=len(valid_npcs)
    )


def _sanitize_phone_caption_cues(caption: str) -> str:
    """Extracts clean visual cues from a DM photo caption without leaking brackets or internal tags."""
    raw = str(caption or "").strip()
    if not raw:
        return ""
    raw = re.sub(r"\[/?(?:Attached|ITEM_JSON|GEAR_JSON|SPELLBOOK_JSON|CONSUMABLE_JSON|DIGITAL_JSON)[^\]]*\]", " ", raw, flags=re.IGNORECASE)
    raw = re.sub(r"<ref\b[^>]*>(.*?)</ref>", r"\1", raw, flags=re.IGNORECASE | re.DOTALL)
    raw = re.sub(r"\b(?:HP|MP|DC|XP)\s*[:=]?\s*\d+(?:/\d+)?", " ", raw, flags=re.IGNORECASE)
    raw = re.sub(r"[\[\]{}]", " ", raw)
    raw = re.sub(r"\s+", " ", raw).strip(" .,:;\"'")
    if not raw:
        return ""
    if len(raw) > 180:
        raw = raw[:180].rsplit(" ", 1)[0].strip()
    return raw


def compose_phone_media_prompt(
    session: Mapping[str, Any],
    contact: Optional[Mapping[str, Any]] = None,
    *,
    media_type: str = "photo",
    caption: str = "",
    contact_name: str = "",
) -> ComposedImagePrompt:
    """Composes a deterministic 832x1216 portrait prompt for an NPC-sent smartphone DM photo or video thumbnail."""
    sess_dict = dict(session or {})
    session_id = int(sess_dict.get("id") or 0)
    scen_key = str(sess_dict.get("scenario") or "fantasy")
    style_tags = SCENARIO_STYLE_TOKENS.get(scen_key, DEFAULT_STYLE_TOKENS)

    m_low = str(media_type or "photo").lower()
    intimate_context = ("nsfw" in m_low) or ("intimate" in m_low)
    is_video = "video" in m_low

    contact_dict = dict(contact or {})
    resolved_name = str(
        contact_name
        or contact_dict.get("name")
        or contact_dict.get("npc_id")
        or "Contact"
    ).strip()

    profile = _get_npc_profile(session_id, resolved_name, sess_dict)
    for key in ("race", "gender", "species", "role", "age_group", "pact_id", "pact_tier"):
        if contact_dict.get(key) and not profile.get(key):
            profile[key] = contact_dict[key]
    if isinstance(contact_dict.get("appearance"), Mapping):
        merged_app = dict(profile.get("appearance") or {})
        merged_app.update(contact_dict["appearance"])
        profile["appearance"] = merged_app
    b_info = contact_dict.get("basic_info")
    if isinstance(b_info, Mapping):
        for b_key in ("race", "gender", "species", "description", "role", "age_group"):
            if b_info.get(b_key) and not profile.get(b_key):
                profile[b_key] = b_info.get(b_key)
        if isinstance(b_info.get("appearance"), Mapping):
            merged_app = dict(profile.get("appearance") or {})
            merged_app.update(b_info["appearance"])
            profile["appearance"] = merged_app
    profile["_scenario"] = scen_key

    is_child_contact = is_child_age_group(_resolve_profile_age_group(profile))
    if is_child_contact:
        intimate_context = False

    gender_raw = str(profile.get("gender") or "female").strip().lower()
    if str(profile.get("race") or "").strip().lower() in ("kitsune:myobu_fox", "ghoul:canid"):
        gender_tag = "1animal, no humans"
    elif gender_raw in ("male", "m", "man", "boy"):
        gender_tag = "1boy"
    else:
        gender_tag = "1girl"

    app_tags = format_npc_appearance_tags(profile, intimate_context=intimate_context)
    framing_tags = (
        "solo, candid video still, handheld camera angle, upper body, looking at viewer, portrait framing"
        if is_video
        else "solo, smartphone selfie, candid portrait, upper body, looking at viewer, portrait framing"
    )
    mood_tags = (
        "nsfw, suggestive, intimate lighting, soft bedroom glow, alluring expression"
        if intimate_context
        else "sfw, natural expression, warm smile, shallow depth of field, soft bokeh"
    )

    curr_min = sess_dict.get("current_minute")
    time_desc = str(sess_dict.get("time_of_day") or sess_dict.get("formatted_time") or "")
    if isinstance(sess_dict.get("calendar"), dict) and sess_dict["calendar"].get("season"):
        phone_season = str(sess_dict["calendar"]["season"])
    elif sess_dict.get("current_day") is not None:
        phone_cal_state = (
            sess_dict.get("calendar_state")
            if isinstance(sess_dict.get("calendar_state"), dict)
            else sess_dict.get("calendar_state_json")
        )
        phone_season = str(
            resolve_calendar_date(
                _safe_int(sess_dict["current_day"], 1) or 1,
                season_length=normalize_season_length(sess_dict.get("season_length")),
                calendar_state=phone_cal_state,
            ).get("season")
            or "spring"
        )
    else:
        phone_season = str(sess_dict.get("season") or "spring")
    phone_is_indoor = _infer_phone_media_is_indoor(
        caption,
        contact_dict,
        sess_dict,
        intimate_context=intimate_context,
        curr_min=curr_min,
    )
    time_lighting_tags, _ = format_time_lighting_tags(
        minute=curr_min,
        is_indoor=phone_is_indoor,
        time_desc=time_desc,
        season=phone_season,
    )
    phone_stasis = bool(
        (isinstance(sess_dict.get("calendar"), Mapping) and sess_dict["calendar"].get("is_temporal_stasis"))
        or (
            isinstance(sess_dict.get("realm_hud"), Mapping)
            and _safe_float(sess_dict["realm_hud"].get("time_scale"), 1.0) <= 0.0
        )
        or str(sess_dict.get("active_realm_id") or "") == SPIRIT_REALM_ID
        or str((sess_dict.get("realm_hud") or {}).get("realm_id") or "") == SPIRIT_REALM_ID
    )
    phone_cal_tags = ""
    if not phone_stasis:
        try:
            phone_day = max(1, _safe_int(sess_dict.get("current_day"), 1))
            phone_min = _safe_int(curr_min, 480) % 1440
            phone_slen = normalize_season_length(sess_dict.get("season_length"))
            phone_cal_st = (
                sess_dict.get("calendar_state")
                if isinstance(sess_dict.get("calendar_state"), Mapping)
                else sess_dict.get("calendar_state_json")
            )
            phone_cal_date = resolve_calendar_date(phone_day, season_length=phone_slen, calendar_state=phone_cal_st)
            phone_w_state = resolve_current_weather(
                session_id,
                phone_day,
                phone_min,
                season_length=phone_slen,
                calendar_state=phone_cal_st,
                scenario_key=scen_key,
                is_indoor=phone_is_indoor,
            )
            phone_fests = _resolve_sdxl_festivals(
                sess_dict,
                phone_day,
                phone_cal_date,
                scen_key=scen_key,
                strip_nsfw=(is_child_contact or not intimate_context),
                is_stasis=phone_stasis,
            )
            phone_cal_tags = format_sdxl_calendar_weather_tags(
                phone_cal_date,
                phone_w_state,
                is_indoor=phone_is_indoor,
                active_festivals=phone_fests,
                has_child_romance_block=is_child_contact,
            )
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            phone_cal_tags = ""
    caption_cues = _sanitize_phone_caption_cues(caption)
    if is_child_contact:
        caption_cues = _strip_child_nsfw_tags(caption_cues)

    prompt = _join_tags(
        BASE_QUALITY_TOKENS,
        style_tags,
        gender_tag,
        app_tags,
        framing_tags,
        mood_tags,
        time_lighting_tags,
        phone_cal_tags,
        caption_cues,
    )
    if is_child_contact:
        prompt = _strip_child_nsfw_tags(prompt)
    negative_prompt = _join_tags(
        DEFAULT_NEGATIVE_PROMPT,
        "phone frame, smartphone bezel, ui, status bar, text overlay",
        _CHILD_NEGATIVE_EXTRA if is_child_contact else ("" if intimate_context else "nsfw, nude, nipples, explicit"),
    )
    return ComposedImagePrompt(
        prompt=prompt,
        negative_prompt=negative_prompt,
        size=DIMENSION_PORTRAIT,
        orientation="portrait",
        focal_npc=resolved_name,
        character_count=1,
    )
