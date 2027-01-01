"""Constants, room themes, props, and choice builders for the Debug Room of Desires."""
from __future__ import annotations

from typing import Any

from localization import get_desire_room_text
from mechanics.characters.persona.core import is_female_gender, is_male_gender

DESIRE_ROOM_REALM_ID = "realm_debug_desire_room"
DESIRE_ROOM_NODE_ID = "room_debug_desire_room"
DESIRE_ROOM_LOUNGE_NODE_ID = "room_debug_desire_lounge"
DESIRE_ROOM_ALCOVE_NODE_ID = "room_debug_desire_alcove"
DESIRE_ROOM_NODE_IDS: frozenset[str] = frozenset(
    {
        DESIRE_ROOM_REALM_ID,
        DESIRE_ROOM_NODE_ID,
        DESIRE_ROOM_LOUNGE_NODE_ID,
        DESIRE_ROOM_ALCOVE_NODE_ID,
    }
)
DESIRE_ROOM_DEFAULT_NAME = "Room of Desires"
DESIRE_ROOM_INTENT = "debug_desire_room"

DESIRE_ROOM_THEME_ENTRY_STAGE: dict[str, str] = {
    "moon": "S1",
    "lounge": "S1",
    "normal": "S1",
    "succubus": "S1",
    "japanese": "S1",
}

DESIRE_ROOM_QUICK_PREF_IDS: tuple[str, ...] = (
    "self_pleasure",
    "giving_oral",
    "receiving_oral",
    "receiving_anal",
    "kink_mutual_voyeurism",
    "kink_praise",
)

DESIRE_ROOM_PICK_MAP: dict[str, str] = {
    "desire_room_pick_normal": "normal",
    "desire_room_pick_succubus": "succubus",
    "desire_room_pick_moon": "moon",
    "desire_room_pick_japanese": "japanese",
    "desire_room_pick_lounge": "lounge",
}

DESIRE_ROOM_COUNT_MAP: dict[str, str] = {
    "desire_room_count_1": "1",
    "desire_room_count_1_same": "1_same",
    "desire_room_count_2": "2",
    "desire_room_count_2_same": "2_same",
    "desire_room_count_3": "3",
    "desire_room_count_2_1": "2_1",
}

DESIRE_ROOM_JP_SPECIES_MAP: dict[str, tuple[str, str]] = {
    "desire_room_jp_half_cat": ("half_beast:cat", "half_cat"),
    "desire_room_jp_full_cat": ("beastfolk:cat", "full_cat"),
    "desire_room_jp_half_fox": ("half_beast:fox", "half_fox"),
    "desire_room_jp_full_fox": ("beastfolk:fox", "full_fox"),
}

DESIRE_ROOM_SUB_INTENTS: frozenset[str] = frozenset(
    {
        "desire_room_enter",
        "desire_room_exit",
        "desire_room_reset_stamina",
        "desire_room_jump_high_heat",
        "desire_room_jump_aftercare",
        "desire_room_summon_contact",
        "desire_room_pick_contact",
        "desire_room_back_to_count",
        *DESIRE_ROOM_PICK_MAP.keys(),
        *DESIRE_ROOM_COUNT_MAP.keys(),
        *DESIRE_ROOM_JP_SPECIES_MAP.keys(),
    }
)

DESIRE_ROOM_SETUP_PHASES: frozenset[str] = frozenset(
    {"choose_room", "choose_count", "choose_japanese_species", "choose_contact"}
)

DESIRE_ROOM_ENTRY_ATMOSPHERE = (
    "A velvety twilight haze surrounds a wide, feather-soft bed. The edges of the room swim out of focus "
    "as your senses slowly reassemble themselves in dreamlike stillness."
)

DESIRE_ROOM_THEMES: dict[str, dict[str, Any]] = {
    "normal": {
        "name_female": "A Girl's Bedroom",
        "name_male": "A Boy's Bedroom",
        "name_neutral": "A Cozy Bedroom",
        "atmosphere": (
            "An intimate, lived-in private bedroom bathed in warm amber bedside light. A rumpled plush bed anchors "
            "the center of the room beside a full-length mirror, half-drawn curtains, a neat wardrobe, and a personal desk "
            "strewn with everyday trinkets and soft throw pillows."
        ),
        "props": (
            "Rumpled Plush Bed",
            "Warm Bedside Lamp",
            "Full-Length Mirror",
            "Wooden Wardrobe",
            "Cluttered Study Desk",
            "Soft Throw Pillows",
        ),
    },
    "succubus": {
        "name": "Succubus's Den",
        "atmosphere": (
            "A heady, candlelit crimson boudoir draped in sheer black and wine-dark silk. Dozens of scented beeswax candles "
            "flicker across plush throw cushions around an oversized velvet canopy bed, while an ornate gilded mirror and a "
            "crystal wine carafe catch the warm rose glow."
        ),
        "props": (
            "Velvet Four-Poster Canopy Bed",
            "Flickering Scented Candles",
            "Ornate Gilded Mirror",
            "Silk Throw Cushions",
            "Crystal Wine Carafe & Goblets",
            "Crimson Silk Drapes",
        ),
    },
    "moon": {
        "name": "Ethereal Moonlit Chamber",
        "atmosphere": (
            "A serene, starlit astral sanctuary washed in luminous silver-blue moonlight. Translucent gossamer curtains drift "
            "around a starlight-draped canopy bed beneath floating pale moon-lanterns, while cool crystalline incense curls "
            "beside a crescent silver vanity mirror and celestial tapestries."
        ),
        "props": (
            "Starlight-Draped Canopy Bed",
            "Floating Pale Moon-Lanterns",
            "Crescent Silver Vanity Mirror",
            "Sheer Gossamer Curtains",
            "Crystalline Incense Censer",
            "Enchanted Moon Tapestry",
        ),
    },
    "japanese": {
        "name": "Japanese-Themed Tatami Suite",
        "atmosphere": (
            "A tranquil traditional ryokan chamber floored in fresh woven tatami and softly lit by warm paper andon lanterns. "
            "Translucent shoji screens filter evening glow across a plush silk futon, a lacquered low chabudai with warm sake, "
            "a painted folding byobu screen, and a steaming cedar bath alcove nearby."
        ),
        "props": (
            "Plush Silk Futon on Tatami",
            "Translucent Shoji Screens",
            "Warm Paper Andon Lanterns",
            "Lacquered Chabudai & Sake Set",
            "Painted Folding Byobu Screen",
            "Steaming Cedar Privacy Alcove",
        ),
    },
    "lounge": {
        "name": "Velvet Lounge & Private Alcove",
        "lounge_name": "Velvet Lounge",
        "alcove_name": "Private Alcove",
        "atmosphere": (
            "A dim, amber-lit velvet cocktail lounge humming with low music and the soft clink of crystal. "
            "Plush corner banquettes nestle beside heavy velvet drapery and frosted glass partitions while "
            "a couple of quiet lounge patrons linger near the distant bar."
        ),
        "props": (
            "Plush Velvet Corner Banquette",
            "Amber Crystal Chandelier",
            "Polished Cocktail Table",
            "Heavy Velvet Drapery",
            "Chilled Champagne Bucket",
            "Frosted Glass Partition",
        ),
        "alcove_atmosphere": (
            "A hushed, sound-dampened velvet alcove tucked securely behind heavy acoustic drapery. "
            "Recessed amber wall sconces cast a warm glow across an oversized plush velvet chaise and bed, "
            "wrapped in total seclusion away from prying eyes."
        ),
        "alcove_props": (
            "Plush Velvet Chaise & Bed",
            "Heavy Acoustic Velvet Curtain",
            "Recessed Amber Wall Sconces",
            "Silk Throw Pillows",
            "Low Marble Side Table",
            "Crystal Carafe & Flutes",
        ),
    },
}


def resolve_desire_room_display_name(
    theme: str,
    player_gender: str = "male",
    language: str = "en",
    node_id: str = "",
) -> str:
    """Return the localized bedroom display name for a chosen Room of Desires theme."""
    t_low = str(theme or "").strip().lower()
    nid_norm = str(node_id or "").strip()
    if t_low == "normal":
        if is_male_gender(player_gender):
            return get_desire_room_text("room_normal_female", language)
        if is_female_gender(player_gender):
            return get_desire_room_text("room_normal_male", language)
        return get_desire_room_text("room_normal_neutral", language)
    if t_low == "succubus":
        return get_desire_room_text("room_succubus", language)
    if t_low == "moon":
        return get_desire_room_text("room_moon", language)
    if t_low == "japanese":
        return get_desire_room_text("room_japanese", language)
    if t_low == "lounge":
        if nid_norm == DESIRE_ROOM_ALCOVE_NODE_ID:
            return get_desire_room_text("room_alcove", language)
        if nid_norm == DESIRE_ROOM_LOUNGE_NODE_ID:
            return get_desire_room_text("room_lounge", language)
        return get_desire_room_text("room_lounge_suite", language)
    return get_desire_room_text("room_name", language)


def _desire_choice(
    sub_intent: str,
    label: str,
    *,
    extra_fields: dict[str, Any] | None = None,
) -> dict[str, Any]:
    d: dict[str, Any] = {
        "id": f"desire_{sub_intent}",
        "label": label,
        "stat": "NONE",
        "requirement": 0,
        "mp_cost": 0,
        "intent": DESIRE_ROOM_INTENT,
        "sub_intent": sub_intent,
        "is_phase2_choice": True,
        "_priority_slot": True,
        "is_desire_room_choice": True,
        "action_lens": "room",
        "_server_stamped": True,
    }
    if extra_fields:
        d.update(extra_fields)
    return d


def build_desire_room_setup_choices(
    phase: str,
    *,
    player_gender: str = "male",
    language: str = "en",
    eligible_contacts: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Build deterministic localized setup choices for Room of Desires wake-up/room/partner steps."""
    p_norm = str(phase or "").strip().lower()
    choices: list[dict[str, Any]] = []

    if p_norm == "choose_room":
        if is_male_gender(player_gender):
            normal_key = "room_normal_female"
        elif is_female_gender(player_gender):
            normal_key = "room_normal_male"
        else:
            normal_key = "room_normal_neutral"
        choices.extend(
            [
                _desire_choice("desire_room_pick_normal", f"🛏️ {get_desire_room_text(normal_key, language)}"),
                _desire_choice("desire_room_pick_succubus", f"🦇 {get_desire_room_text('room_succubus', language)}"),
                _desire_choice("desire_room_pick_moon", f"🌙 {get_desire_room_text('room_moon', language)}"),
                _desire_choice("desire_room_pick_japanese", f"🏮 {get_desire_room_text('room_japanese', language)}"),
                _desire_choice("desire_room_pick_lounge", f"🍸 {get_desire_room_text('room_lounge_suite', language)}"),
            ]
        )
    elif p_norm == "choose_count":
        choices.extend(
            [
                _desire_choice("desire_room_count_1", f"💞 {get_desire_room_text('count_1', language)}"),
                _desire_choice("desire_room_count_1_same", f"💜 {get_desire_room_text('count_1_same', language)}"),
                _desire_choice("desire_room_count_2", f"💕 {get_desire_room_text('count_2', language)}"),
                _desire_choice("desire_room_count_2_same", f"💗 {get_desire_room_text('count_2_same', language)}"),
                _desire_choice("desire_room_count_3", f"🔥 {get_desire_room_text('count_3', language)}"),
                _desire_choice("desire_room_count_2_1", f"✨ {get_desire_room_text('count_2_1', language)}"),
            ]
        )
        if eligible_contacts:
            choices.append(
                _desire_choice("desire_room_summon_contact", f"🌟 {get_desire_room_text('summon_contact', language)}")
            )
    elif p_norm == "choose_japanese_species":
        choices.extend(
            [
                _desire_choice("desire_room_jp_half_cat", f"🐱 {get_desire_room_text('jp_half_cat', language)}"),
                _desire_choice("desire_room_jp_full_cat", f"🐾 {get_desire_room_text('jp_full_cat', language)}"),
                _desire_choice("desire_room_jp_half_fox", f"🦊 {get_desire_room_text('jp_half_fox', language)}"),
                _desire_choice("desire_room_jp_full_fox", f"⛩️ {get_desire_room_text('jp_full_fox', language)}"),
            ]
        )
    elif p_norm == "choose_contact":
        for c_item in (eligible_contacts or [])[:8]:
            if not isinstance(c_item, dict):
                continue
            c_nid = str(c_item.get("npc_id") or "").strip()
            c_name = str(c_item.get("name") or "").strip()
            if not c_nid or not c_name:
                continue
            c_role = str(c_item.get("role") or "Contact").strip() or "Contact"
            c_score = int(c_item.get("relationship_score") or 0)
            choices.append(
                _desire_choice(
                    "desire_room_pick_contact",
                    f"💞 {c_name} ({c_role} • {c_score})",
                    extra_fields={
                        "id": f"desire_pick_contact_{c_nid}",
                        "contact_npc_id": c_nid,
                        "target_npc": c_name,
                    },
                )
            )
        choices.append(
            _desire_choice("desire_room_back_to_count", f"↩️ {get_desire_room_text('back_to_count', language)}")
        )

    choices.append(
        _desire_choice("desire_room_exit", f"🚪 {get_desire_room_text('exit_action_label', language)}")
    )
    return choices


def _is_desire_aftercare_or_high_heat(physical_state: dict[str, Any] | None) -> tuple[bool, bool]:
    phys = physical_state if isinstance(physical_state, dict) else {}
    ic_low = str(phys.get("intimate_contact") or "").lower()
    climax = phys.get("climax_state") if isinstance(phys.get("climax_state"), dict) else {}
    exc = phys.get("excitement") if isinstance(phys.get("excitement"), dict) else {}
    actors = exc.get("actors") if isinstance(exc.get("actors"), dict) else {}

    max_meter = 0
    for a_val in actors.values():
        if isinstance(a_val, dict):
            try:
                max_meter = max(max_meter, int(a_val.get("meter") or 0))
            except (TypeError, ValueError):
                pass

    p_clim = bool(climax.get("player_climaxed"))
    n_clim = bool(climax.get("partner_climaxed"))
    has_refr = bool(exc.get("refractory_until_minute") or exc.get("refractory_until_turn"))
    in_aftercare = bool(
        "aftercare" in ic_low
        or (p_clim and n_clim)
        or (has_refr and p_clim and not exc.get("active"))
    )
    is_high_heat = bool(max_meter >= 75 or in_aftercare)
    return is_high_heat, in_aftercare


def build_desire_room_utility_choices(
    physical_state: dict[str, Any] | None = None,
    *,
    language: str = "en",
) -> list[dict[str, Any]]:
    """Build pinned FREE utility choices appended below romantic/intimate choices inside Room of Desires."""
    is_high_heat, in_aftercare = _is_desire_aftercare_or_high_heat(physical_state)
    out: list[dict[str, Any]] = []
    if not is_high_heat and not in_aftercare:
        out.append(
            _desire_choice(
                "desire_room_jump_high_heat",
                f"🔥 {get_desire_room_text('jump_high_heat', language)}",
            )
        )
    if not in_aftercare:
        out.append(
            _desire_choice(
                "desire_room_jump_aftercare",
                f"🌙 {get_desire_room_text('jump_aftercare', language)}",
            )
        )
    out.append(
        _desire_choice(
            "desire_room_reset_stamina",
            f"⚡ {get_desire_room_text('reset_stamina', language)}",
        )
    )
    out.append(
        _desire_choice(
            "desire_room_exit",
            f"🚪 {get_desire_room_text('exit_action_label', language)}",
        )
    )
    return out


def build_desire_room_prelude_fallbacks(partner_names: list[str]) -> list[dict[str, Any]]:
    """Build 5 romantic/intimate prelude fallback choices when fewer than 4 romantic choices exist."""
    clean_names = [str(n).strip() for n in (partner_names or []) if str(n).strip()]
    p1 = clean_names[0] if clean_names else "your partner"
    if len(clean_names) >= 2:
        group_ref = "both of them" if len(clean_names) == 2 else "all of them"
        p2 = clean_names[1]
        return [
            {
                "label": f"Pull {p1} close for a slow, lingering kiss while drawing {p2} against your side",
                "stat": "CHA",
                "requirement": 5,
                "mp_cost": 0,
                "intent": "affection_touch",
                "sub_intent": "kiss",
                "target_npc": p1,
                "_server_stamped": True,
            },
            {
                "label": f"Whisper something shamelessly sweet to {group_ref} and invite everyone closer onto the bed",
                "stat": "CHA",
                "requirement": 5,
                "mp_cost": 0,
                "intent": "affection_touch",
                "sub_intent": "foreplay",
                "target_npc": p1,
                "_server_stamped": True,
            },
            {
                "label": f"Trace lingering fingertips along {p1}'s collarbone and slide your other hand around {p2}'s waist",
                "stat": "AGI",
                "requirement": 6,
                "mp_cost": 0,
                "intent": "intimate_act",
                "sub_intent": "foreplay",
                "target_npc": p1,
                "_server_stamped": True,
            },
            {
                "label": f"Lean in to pepper warm, teasing kisses along {p1}'s neck and jawline",
                "stat": "CHA",
                "requirement": 6,
                "mp_cost": 0,
                "intent": "intimate_act",
                "sub_intent": "foreplay",
                "target_npc": p1,
                "_server_stamped": True,
            },
            {
                "label": f"Slide your hands tenderly over {group_ref}, letting heated glances spark between every touch",
                "stat": "END",
                "requirement": 6,
                "mp_cost": 0,
                "intent": "intimate_act",
                "sub_intent": "foreplay",
                "target_npc": p1,
                "_server_stamped": True,
            },
        ]

    return [
        {
            "label": f"Pull {p1} close by the waist and lean in for a slow, lingering kiss",
            "stat": "CHA",
            "requirement": 5,
            "mp_cost": 0,
            "intent": "affection_touch",
            "sub_intent": "kiss",
            "target_npc": p1,
            "_server_stamped": True,
        },
        {
            "label": f"Cup {p1}'s cheek, lock eyes, and murmur how irresistible they look right now",
            "stat": "CHA",
            "requirement": 5,
            "mp_cost": 0,
            "intent": "affection_touch",
            "sub_intent": "foreplay",
            "target_npc": p1,
            "_server_stamped": True,
        },
        {
            "label": f"Guide {p1} closer onto the bed and let your palms glide slowly down their back",
            "stat": "CHA",
            "requirement": 6,
            "mp_cost": 0,
            "intent": "intimate_act",
            "sub_intent": "foreplay",
            "target_npc": p1,
            "_server_stamped": True,
        },
        {
            "label": f"Brush your lips tenderly along {p1}'s neck and collarbone",
            "stat": "AGI",
            "requirement": 6,
            "mp_cost": 0,
            "intent": "intimate_act",
            "sub_intent": "foreplay",
            "target_npc": p1,
            "_server_stamped": True,
        },
        {
            "label": f"Tease along {p1}'s inner thigh with unhurried, attentive touches",
            "stat": "END",
            "requirement": 6,
            "mp_cost": 0,
            "intent": "intimate_act",
            "sub_intent": "foreplay",
            "target_npc": p1,
            "_server_stamped": True,
        },
    ]
