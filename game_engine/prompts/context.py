from __future__ import annotations
import json
import re
from typing import Any, Mapping, Sequence
import db
from content import scenario_data
import game_engine
from content.character_data import inventory_capacity
from mechanics.social.factions.factions_engine import (
    format_llm_faction_context,
    format_llm_player_faction_block,
    get_npc_affiliation_chance,
)
from mechanics.social.relationships.relationships_engine import format_llm_relationship_context
from mechanics.intimacy import (
    FEMALE_TEXTURE_NARRATIVE_FLAIR,
    MALE_TEXTURE_NARRATIVE_FLAIR,
    PROTAGONIST_STATURE_SPATIAL_FLAIR,
    REAR_TEXTURE_NARRATIVE_FLAIR,
    classify_asset_size_tier,
    classify_rear_size_tier,
    extract_rear_texture,
    fuse_asset_size_and_texture,
    fuse_rear_size_and_texture,
    get_physique_narrative_flair,
    get_species_surface_profile,
    heal_asset_texture_for_context,
    heal_rear_texture_for_context,
    is_feral_rear_excluded,
    normalize_asset_texture,
    normalize_stature_tier,
    strip_asset_texture_from_size,
    strip_rear_texture_from_size,
)
from mechanics.characters.persona import (
    format_persona_summary,
    heal_physique_for_context,
    is_beast_race,
    is_female_gender,
    is_male_gender,
)
from mechanics.characters.races import format_race_display
from mechanics.world.locations import format_llm_location_context, is_location_engine_enabled
from ..core import *


def _coerce_status_labels(raw_status: Any) -> list[str]:
    """Normalize status_effects entries (strings, dicts, or JSON lists) into prompt-safe labels."""
    if isinstance(raw_status, str):
        stripped = raw_status.strip()
        if not stripped:
            return []
        try:
            raw_status = json.loads(stripped)
        except Exception:
            raw_status = [stripped]
    if isinstance(raw_status, dict):
        items = [raw_status]
    elif isinstance(raw_status, (list, tuple, set)):
        items = list(raw_status)
    else:
        return []
    labels: list[str] = []
    for entry in items:
        if not entry:
            continue
        if isinstance(entry, dict):
            label = (
                entry.get("name")
                or entry.get("condition")
                or entry.get("tag")
                or entry.get("label")
                or entry
            )
            labels.append(str(label))
        else:
            labels.append(str(entry))
    return [lbl for lbl in labels if lbl]


def _resolve_preset_class_description(class_name: str, scenario: str = "") -> str:
    """Resolve canonical preset class description from class templates or anomalous faction classes."""
    target = str(class_name or "").strip()
    if not target:
        return ""
    target_low = target.lower()
    try:
        from content import character_data as _cd
        candidates: list[dict] = []
        if scenario:
            scen_map = _cd.get_class_templates(scenario)
            if isinstance(scen_map, dict):
                candidates.append(scen_map)
        try:
            from mechanics.items.anomalous_gear import get_all_anomalous_faction_classes
            anom_map = get_all_anomalous_faction_classes()
            if isinstance(anom_map, dict):
                candidates.append(anom_map)
        except Exception:
            pass
        all_map = _cd.get_all_class_templates()
        if isinstance(all_map, dict):
            candidates.append(all_map)
        for cls_map in candidates:
            direct = cls_map.get(target)
            if isinstance(direct, dict) and direct.get("description"):
                return str(direct["description"]).strip()
            for k, v in cls_map.items():
                if str(k).strip().lower() == target_low and isinstance(v, dict) and v.get("description"):
                    return str(v["description"]).strip()
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        pass
    return ""


def _sanitize_z2_inline(raw: Any, max_len: int = 120) -> str:
    """Single-line sanitizer for untrusted Z2 character sheet values while preserving item punctuation."""
    import re as _re
    from mechanics.system.input_sanitizer import sanitize_prompt_lore

    cleaned = sanitize_prompt_lore(str(raw or ""), max_len=max_len * 2)
    cleaned = _re.sub(r"[\r\n\t]+", " ", cleaned)
    cleaned = _re.sub(r"\s+", " ", cleaned).strip()
    if max_len > 0 and len(cleaned) > max_len:
        cleaned = cleaned[:max_len].rstrip()
    return cleaned


_ZERO_LEAK_CUE_RE = r"\d|%|_(?:JSON)|\b(?:DC|HP|MP)\b"
_ELEMENT_SENSORY_CUES: dict[str, tuple[str, str]] = {
    "fire": ("fire-infused", "scorches on strike"),
    "water": ("tide-infused", "drenches on strike"),
    "wind": ("gale-infused", "gusts on strike"),
    "earth": ("stone-infused", "jolts on strike"),
    "ice": ("frost-infused", "chills on strike"),
    "electric": ("arc-charged", "crackles on strike"),
    "bio": ("toxin-laced", "stings with venom"),
    "arcane": ("aether-infused", "hums with energy"),
    "holy": ("radiant-blessed", "shines brightly"),
    "dark": ("shadow-laced", "drinks the light"),
    "psychic": ("mind-attuned", "whispers faintly"),
    "energy": ("plasma-charged", "glows with heat"),
}
_MOD_SENSORY_CUES: dict[str, str] = {
    "sound_suppressor": "suppressed",
    "recoil_compensator": "muzzle-compensated",
    "rifled_accelerator": "barrel-extended",
    "flash_hider_shroud": "flash-shrouded",
    "heavy_muzzle_brake": "heavy muzzle-braked",
    "reflex_sight": "optic-mounted",
    "precision_scope": "optic-mounted",
    "thermal_targeter": "thermal-optic mounted",
    "bureau_telemetry_optic": "telemetry-optic mounted",
    "brass_vernier_sight": "vernier-sighted",
    "angled_foregrip": "foregrip-braced",
    "stabilizer_bipod": "bipod-braced",
    "underbarrel_shock_mount": "shock-mounted",
    "tactical_laser_module": "laser-sighted",
    "bayonet_lug_rig": "bayonet-lugged",
    "match_grade_receiver": "match-tuned",
    "hair_trigger_cycling": "hair-trigger",
    "arc_capacitor_core": "arc-charged",
    "overpressure_chamber": "overpressure-chambered",
    "clockwork_autoloader": "clockwork-fed",
    "prismatic_focus_lens": "prism-focused",
    "cryo_heatsink_shroud": "cryo-shrouded",
    "overcharge_flux_coil": "flux-overcharged",
    "cryo_phase_cell": "cryo-phased",
    "thermal_plasma_core": "plasma-cored",
    "magnetic_recoil_gyro": "gyro-stabilized",
    "composite_recurve_limbs": "recurve-limbed",
    "heavy_winch_drawstring": "winch-drawn",
    "string_silencer_whiskers": "string-muffled",
    "tension_cam_pulley": "cam-pulleyed",
    "serrated_broadhead_rig": "serrated broadhead",
    "weighted_balance_flutes": "balance-fluted",
    "clockwork_bolt_feeder": "clockwork bolt-fed",
    "aether_condenser_ring": "aether-ringed",
    "voltaic_amplifier_coil": "voltaic-coiled",
    "chronometer_focus_array": "chronometer-focused",
    "insulated_brass_grip": "brass-insulated grip",
    "serrated_edge": "serrated edge",
    "weighted_tungsten_core": "heavy-weighted",
    "monomolecular_arc_edge": "razor-honed",
    "fullered_executioner_edge": "fullered executioner edge",
    "vibro_oscillator_core": "vibro-oscillating",
    "ergonomic_tac_wrap": "grip-wrapped",
    "counterweighted_pommel": "balanced pommel",
    "kinetic_siphon_hilt": "siphon-hilted",
    "blood_grooved_wrap": "blood-grooved grip",
    "matte_stealth_finish": "matte-coated",
    "bio_edge_treat": "venom-coated",
    "thermite_edge_filament": "thermite-filamented",
    "hume_etched_ward_polish": "ward-polished",
    "duelist_knuckle_guard": "knuckle-guarded",
    "spiked_parry_crossguard": "spiked crossguard",
    "brass_gyro_counterguard": "gyro-counterguarded",
    "ballistic_weave_layer": "weave-lined",
    "level_iv_ceramic_insert": "plate-reinforced",
    "anti_puncture_mesh": "puncture-shielded",
    "ablative_energy_plating": "ablative-plated",
    "reactive_thorn_studs": "thorn-studded",
    "riveted_boiler_plate": "boiler-plated",
    "hume_baffle_laminate": "hume-baffled",
    "thermal_insulation_lining": "insulated",
    "nbc_bio_hazard_seal": "hazard-sealed",
    "acoustic_dampening_mesh": "muffled lining",
    "faraday_surge_lining": "surge-shielded",
    "kinetic_gel_padding": "gel-padded",
    "aetheric_silk_underweave": "aether-silk lined",
    "coolant_mesh_liner": "coolant-lined",
    "servo_assist_frame": "servo-assisted",
    "biometric_auto_injector": "auto-med fitted",
    "active_camo_shroud": "camo-shrouded",
    "adrenal_kill_stim": "stim-injected",
    "aether_capacitor_pack": "aether-capacitor packed",
    "tactical_hud_visor": "visor-linked",
    "auto_polarizing_visor": "auto-polarized",
    "rebreather_scrubber_pod": "rebreather-fitted",
    "magnetic_grip_actuators": "mag-grip actuated",
    "weighted_knuckle_inserts": "weighted-knuckled",
    "pneumatic_stride_dampeners": "cushioned stride",
    "mag_lock_anchor_soles": "mag-anchored soles",
    "reinforced_breacher_boss": "reinforced boss",
    "shock_bulwark_emitter": "shock-bulwark fitted",
}
_MOUNT_GROUP_SENSORY_CUES: dict[str, str] = {
    "optic": "optic-mounted",
    "muzzle": "muzzle-fitted",
    "underbarrel": "underbarrel-braced",
    "internals": "custom-tuned",
    "emitter": "emitter-fitted",
    "limbs_string": "custom-strung",
    "edge_core": "honed edge",
    "grip": "grip-wrapped",
    "coating": "treated finish",
    "guard_hilt": "custom-guarded",
    "plating": "plate-reinforced",
    "lining": "lined interior",
    "system": "powered mount",
}
_WARD_SENSORY_CUES: dict[str, str] = {
    "thermal_ward": "thermal-warded",
    "storm_ward": "storm-warded",
    "terra_ward": "earthen-warded",
    "hazard_ward": "hazard-warded",
    "astral_ward": "astral-warded",
}


def _sanitize_sensory_cue(raw: Any, max_len: int = 36) -> str:
    """Return a clean strictly zero-number, zero-stat, zero-tag qualitative cue or empty string."""
    import re as _re

    text = str(raw or "").strip()
    if not text:
        return ""
    text = _re.sub(r"\[[A-Z_]+JSON\].*$", "", text, flags=_re.IGNORECASE | _re.DOTALL)
    text = _re.sub(r"[,;()\[\]]+", " ", text)
    text = _re.sub(r"\s+", " ", text).strip().lower()
    if not text or _re.search(_ZERO_LEAK_CUE_RE, text, flags=_re.IGNORECASE):
        return ""
    if len(text) > max_len:
        text = text[:max_len].rstrip()
    return text


def _format_equipped_item_sensory_cues(item: dict[str, Any], *, is_narrative: bool = False) -> list[str]:
    """Extract at most 2 concise zero-number sensory cues for a notable equipped item."""
    if is_narrative or not isinstance(item, dict):
        return []
    from mechanics.items.envelope import extract_item_envelope
    from mechanics.items.mods import resolve_item_mod_bonuses
    from mechanics.system.elements import resolve_canonical_element

    meta = extract_item_envelope(item)
    if not meta:
        return []

    cues: list[str] = []

    def _add(raw_cue: Any) -> None:
        if len(cues) >= 2:
            return
        cleaned = _sanitize_sensory_cue(raw_cue)
        if cleaned and cleaned not in cues:
            cues.append(cleaned)

    is_cursed = bool(meta.get("is_cursed_relic") or meta.get("cursed_drawback") or meta.get("anomalous_curse"))
    is_purified = bool(meta.get("is_purified_relic"))
    if is_cursed:
        _add("cursed volatile aura")
    elif is_purified:
        _add("purified resonant ward")

    mod_b = resolve_item_mod_bonuses(meta)
    installed_mods = mod_b["mods"]
    if installed_mods:
        if mod_b["stealth"]["suppressed"]:
            _add("suppressed")
        for rec in installed_mods:
            if len(cues) >= 2:
                break
            m_id = str(rec.get("mod_id") or "").strip().lower()
            m_grp = str(rec.get("mount_group") or "").strip().lower()
            cue = _MOD_SENSORY_CUES.get(m_id) or _MOUNT_GROUP_SENSORY_CUES.get(m_grp)
            if cue:
                _add(cue)

    has_sig = isinstance(meta.get("signature_passive"), dict)
    is_high_tier = str(meta.get("enchantment_tier") or "").strip().lower() in ("minor", "major", "mythic")
    conv_pct = float(meta.get("elem_convert_pct") or 0.0)
    raw_elem = ""
    if conv_pct > 0 and meta.get("elem_convert_type"):
        raw_elem = str(meta.get("elem_convert_type"))
    elif mod_b["elem_convert"]:
        raw_elem = next(iter(mod_b["elem_convert"].keys()), "")
    elif not (is_cursed or is_purified) and (meta.get("is_anomalous") or is_high_tier) and meta.get("element"):
        raw_elem = str(meta.get("element"))

    if raw_elem and not (is_cursed or is_purified):
        canon_el = resolve_canonical_element(raw_elem)
        el_pair = _ELEMENT_SENSORY_CUES.get(canon_el)
        if el_pair:
            _add(el_pair[0])
            is_wp = str(meta.get("item_type") or "").strip().lower() == "weapon" or "weapon" in str(item.get("slot") or "").strip().lower()
            if is_wp and (has_sig or str(meta.get("enchantment_tier") or "").strip().lower() == "mythic"):
                _add(el_pair[1])

    if not (is_cursed or is_purified) and len(cues) < 2:
        stat_mods = meta.get("stat_modifiers") if isinstance(meta.get("stat_modifiers"), dict) else {}
        for ward_key, ward_cue in _WARD_SENSORY_CUES.items():
            if stat_mods.get(ward_key) or mod_b["stat_deltas"].get(ward_key):
                _add(ward_cue)
        if meta.get("anomalous_passives"):
            _add("anomalous aura")
        elif has_sig:
            _add("resonant aura")
        elif isinstance(meta.get("granted_spell"), dict) and meta["granted_spell"].get("name"):
            _add("spell-bearing")

    return cues[:2]


_MAGIC_ELEMENT_THEMES: dict[str, str] = {
    "fire": "fire-infused flame",
    "water": "water-tided surge",
    "ice": "frost-edged chill",
    "electric": "electric arc charge",
    "earth": "earthen tectonic weight",
    "wind": "gale-swept wind",
    "bio": "bio-toxic venom",
    "arcane": "arcane aether",
    "aether": "hume-rift aether",
    "holy": "Sacred radiant light",
    "dark": "Abyssal umbral shadow",
    "psychic": "Cognito psychic resonance",
    "physical": "kinetic force",
    "energy": "plasma energy",
}

_RUNE_QUALITATIVE_MOODS: dict[str, str] = {
    "vampiric": "life-draining",
    "sundering": "armor-piercing",
    "empowered": "amplified potency",
    "quickened": "streamlined flow",
    "twinned": "twin-echoing",
    "cleansing": "purifying",
    "lingering": "lingering aura",
    "warded": "barrier-weaving",
    "decoy": "mirage-veiled",
    "catalytic": "volatile reactive",
    "seeking": "unerring guidance",
}

_ART_FALLBACK_LABELS: dict[str, str] = {
    "arts.conduit": "Conduit",
    "arts.bastion": "Bastion",
    "arts.bane": "Bane",
    "arts.noetics": "Noetics",
    "arts.calling": "Calling",
    "arts.flux": "Flux",
    "arts.aetherics": "Aetherics",
    "arts.stabilizer": "Stabilizer",
    "arts.corrosive": "Corrosive",
    "arts.mesmerics": "Mesmerics",
    "arts.automata": "Automata",
    "arts.chrono_steam": "Chrono-Steam",
    "arts.overload": "Overload",
    "arts.firewall": "Firewall",
    "arts.malware": "Malware",
    "arts.neural": "Neural",
    "arts.proxies": "Proxies",
    "arts.overclock": "Overclock",
}

_MAGIC_LEAK_STRIP_RE = re.compile(
    r"\[[A-Z_]*JSON\].*$|\b(?:DC|HP|MP)\b|\d+(?:\.\d+)?\s*[×x%]|[×x]\s*\d+(?:\.\d+)?|\d+|%",
    re.IGNORECASE | re.DOTALL,
)


def _sanitize_magic_cue_text(raw: Any, max_len: int = 96) -> str:
    """Strip digits, percentages, stat/DC tokens, multipliers, and internal JSON tags."""
    text = str(raw or "").strip()
    if not text:
        return ""
    text = re.sub(r"\[[A-Z_]*JSON\][^\n]*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\b(?:DC|HP|MP)\b", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\d+(?:\.\d+)?\s*[×x%]?|[×x]\s*\d+(?:\.\d+)?|%|×", "", text, flags=re.IGNORECASE)
    text = re.sub(r"[\[\]{}()]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip(" ,;:-")
    if not text or _MAGIC_LEAK_STRIP_RE.search(text):
        return ""
    if len(text) > max_len:
        text = text[:max_len].rstrip()
    return text


def _parse_char_skill_progress(char: Mapping[str, Any] | None) -> dict[str, Any]:
    if not isinstance(char, Mapping):
        return {}
    raw = char.get("skill_progress")
    if isinstance(raw, Mapping):
        return dict(raw)
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                return parsed
        except (TypeError, ValueError, json.JSONDecodeError):
            pass
    return {}


def _extract_session_extra(session: Mapping[str, Any] | None) -> Mapping[str, Any]:
    if not isinstance(session, Mapping):
        return {}
    extra = session.get("extra")
    if isinstance(extra, Mapping):
        return extra
    raw_extra = session.get("extra_json")
    if isinstance(raw_extra, str) and raw_extra.strip():
        try:
            parsed = json.loads(raw_extra)
            if isinstance(parsed, Mapping):
                return parsed
        except (TypeError, ValueError, json.JSONDecodeError):
            pass
    return {}


def _is_resonance_scan_active(
    char: Mapping[str, Any] | None,
    progress: Mapping[str, Any],
    session: Mapping[str, Any] | None,
) -> bool:
    extra_map = _extract_session_extra(session)
    candidates = (
        progress.get("resonance_scan_until_minute"),
        char.get("resonance_scan_until_minute") if isinstance(char, Mapping) else None,
        session.get("resonance_scan_until_minute") if isinstance(session, Mapping) else None,
        extra_map.get("resonance_scan_until_minute"),
    )
    cur_day = max(1, int((session or {}).get("current_day") or 1))
    raw_min = (session or {}).get("current_minute")
    cur_min = int(480 if raw_min is None else raw_min)
    now_abs = (cur_day * 1440) + cur_min
    for raw_until in candidates:
        if raw_until is None:
            continue
        try:
            until_val = int(raw_until)
        except (TypeError, ValueError):
            continue
        if until_val <= 0:
            continue
        if until_val >= 1440:
            if until_val > now_abs:
                return True
        elif cur_day <= 1 and until_val > cur_min:
            return True
    return False


def _extract_coating_element_from_text(label: str) -> str:
    clean = re.sub(r"\s*\[.*?\]", "", str(label or "")).strip()
    low = clean.lower()
    if "weapon coating:" in low or "imbued:" in low:
        return clean.split(":", 1)[1].strip()
    m = re.match(r"^([A-Za-z_ -]+?)\s+(?:coating|imbue)\b", clean, flags=re.IGNORECASE)
    if m:
        return m.group(1).strip()
    return ""


def _resolve_imbue_element_from_actor(
    char: Mapping[str, Any],
    progress: Mapping[str, Any],
    statuses: Sequence[str],
    raw_status_objs: Sequence[Any],
) -> str:
    imbue_elem = str(char.get("catalyst_imbue_element") or "").strip()
    if imbue_elem:
        return imbue_elem

    wc = char.get("weapon_coating")
    if isinstance(wc, Mapping) and wc.get("element"):
        rounds_raw = wc.get("rounds")
        rounds_ok = True
        if rounds_raw is not None:
            try:
                rounds_ok = int(rounds_raw) > 0
            except (TypeError, ValueError):
                rounds_ok = False
        if rounds_ok:
            return str(wc.get("element") or "").strip()

    for st_obj in raw_status_objs:
        if not isinstance(st_obj, Mapping):
            continue
        st_name = str(st_obj.get("name") or "").strip()
        st_meta = st_obj.get("metadata") if isinstance(st_obj.get("metadata"), Mapping) else {}
        is_coating = bool(
            st_obj.get("is_weapon_coating")
            or st_meta.get("is_weapon_coating")
            or "imbue" in st_name.lower()
            or "coating" in st_name.lower()
        )
        if not is_coating:
            continue
        el = str(st_obj.get("element") or st_meta.get("element") or "").strip()
        if not el and st_name:
            el = _extract_coating_element_from_text(st_name)
        if el:
            return el

    for lbl in statuses:
        el = _extract_coating_element_from_text(lbl)
        if el:
            return el

    try:
        ord_turns = int(progress.get("ordnance_imbue_turns") or char.get("ordnance_imbue_turns") or 0)
    except (TypeError, ValueError):
        ord_turns = 0
    if ord_turns > 0 and char.get("attribute"):
        return str(char.get("attribute") or "").strip()
    return ""


def _resolve_resonance_focus_level(
    char: Mapping[str, Any],
    progress: Mapping[str, Any],
    session: Mapping[str, Any] | None,
) -> int:
    for raw_val in (char.get("resonance_focus"), progress.get("resonance_focus")):
        if raw_val is None:
            continue
        try:
            val = int(raw_val)
            if val > 0:
                return val
        except (TypeError, ValueError):
            continue

    raw_sess_focus = session.get("_resonance_focus") if isinstance(session, Mapping) else None
    if isinstance(raw_sess_focus, Mapping) and raw_sess_focus:
        uid = char.get("user_id")
        cname = str(char.get("name") or "").strip()
        lookup_keys: list[Any] = []
        if uid is not None:
            lookup_keys.extend([str(uid), uid])
        if cname:
            lookup_keys.extend([cname, cname.lower()])
        for k in lookup_keys:
            if k in raw_sess_focus and raw_sess_focus[k] is not None:
                try:
                    return int(raw_sess_focus[k])
                except (TypeError, ValueError):
                    pass
        if cname:
            cname_low = cname.lower()
            for k, v in raw_sess_focus.items():
                if str(k).strip().lower() == cname_low and v is not None:
                    try:
                        return int(v)
                    except (TypeError, ValueError):
                        pass
        if not uid and not cname and len(raw_sess_focus) == 1:
            only_val = next(iter(raw_sess_focus.values()))
            try:
                return int(only_val or 0)
            except (TypeError, ValueError):
                return 0
        return 0

    if raw_sess_focus is not None:
        try:
            return int(raw_sess_focus)
        except (TypeError, ValueError):
            return 0
    return 0


def _resolve_equipped_catalyst_elements(
    char: Mapping[str, Any] | None,
    inventory: Sequence[Any] | None,
    *,
    spell_mode: str,
) -> set[str]:
    if spell_mode in ("tech_protocol", "none"):
        return set()
    from mechanics.items.envelope import extract_item_envelope
    from mechanics.system.elements import resolve_canonical_element

    items: list[Any] = list(inventory) if inventory else []
    if not items and isinstance(char, Mapping) and char.get("user_id"):
        try:
            eq_map = db.get_equipment(char.get("user_id", 0), char=dict(char))
            if isinstance(eq_map, Mapping):
                items = list(eq_map.values())
        except Exception:
            items = []

    elems: set[str] = set()
    for item in items:
        if not isinstance(item, Mapping):
            continue
        if inventory and not item.get("equipped"):
            continue
        meta = extract_item_envelope(dict(item)) or item
        model = str(meta.get("model") or item.get("model") or "").strip().lower()
        arch = str(meta.get("archetype") or "").strip().lower()
        if model != "catalyst" and arch not in ("staff", "wand", "grimoire", "tome", "focus", "orb", "rod", "scepter", "catalyst"):
            continue
        raw_el = meta.get("element") or meta.get("elem_convert_type") or item.get("element")
        if raw_el:
            canon = resolve_canonical_element(str(raw_el))
            if canon:
                elems.add(canon)
    return elems


def _resolve_active_magic_mood_cues(
    char: Mapping[str, Any] | None,
    *,
    session: Mapping[str, Any] | None = None,
) -> list[str]:
    """Collect strictly zero-number qualitative cues for active imbues, focus, scans, and wards."""
    if not isinstance(char, Mapping):
        return []
    from mechanics.system.elements import resolve_canonical_element

    cues: list[str] = []
    progress = _parse_char_skill_progress(char)
    statuses = _coerce_status_labels(char.get("status_effects"))
    raw_status_objs = char.get("status_effects") if isinstance(char.get("status_effects"), (list, tuple)) else ()

    # 1. Active weapon / catalyst imbue
    imbue_elem = _resolve_imbue_element_from_actor(char, progress, statuses, raw_status_objs)
    if imbue_elem:
        clean_imb = _sanitize_magic_cue_text(imbue_elem, max_len=24)
        canon_imb = resolve_canonical_element(clean_imb) if clean_imb else ""
        theme_imb = _MAGIC_ELEMENT_THEMES.get(canon_imb, clean_imb.lower())
        if theme_imb:
            cues.append(f"weapon and focus imbued with {theme_imb}")

    # 2. Direct Manifestation Resonance Focus (zero numbers)
    focus_val = _resolve_resonance_focus_level(char, progress, session)
    if focus_val >= 3:
        cues.append("peaked resonant focus")
    elif focus_val == 2:
        cues.append("keen resonant focus")
    elif focus_val == 1:
        cues.append("building resonant focus")

    # 3. Somatic Overdrive stance
    try:
        som_turns = int(progress.get("somatic_buff_turns") or 0)
    except (TypeError, ValueError):
        som_turns = 0
    if som_turns > 0 or any("somatic overdrive" in s.lower() for s in statuses):
        cues.append("somatic overdrive stance active")

    # 4. Resonance Scan primed
    if _is_resonance_scan_active(char, progress, session):
        cues.append("heightened anomalous resonance scan active")

    # 5. Active protective ward / mirage decoy mood
    try:
        temp_hp_val = int(char.get("temp_hp") or 0)
    except (TypeError, ValueError):
        temp_hp_val = 0
    has_ward = temp_hp_val > 0 or any(
        any(tok in s.lower() for tok in ("aegis ward", "hume ward", "warded", "diamond shell", "bastion", "barrier"))
        for s in statuses
    )
    if has_ward:
        cues.append("shimmering protective ward barrier active")
    if any("mirage decoy" in s.lower() for s in statuses):
        cues.append("mirage decoy shimmer active")

    return [_sanitize_magic_cue_text(c) for c in cues if _sanitize_magic_cue_text(c)]


def format_magic_context_cues(
    char: Mapping[str, Any] | None,
    *,
    session: Mapping[str, Any] | None = None,
    spell: Mapping[str, Any] | None = None,
    cast_mode: str = "standard",
    inventory: Sequence[Any] | None = None,
    imbued_element: str | None = None,
) -> str:
    """Format strictly qualitative, zero-number Narrator cues for magic/Awakened context.

    Returns a single prompt-ready string describing Art/genre skin, element theme,
    Cast Mode / Resonance Tempo, silent vs audible delivery, qualitative runes,
    and active imbue/focus/scan/ward mood without digits, ``%``, ``DC``,
    multipliers, or ``[*_JSON]`` tags.
    """
    import localization
    from mechanics.magic.spells.arts import (
        canonicalize_art,
        get_art_display_key,
        resolve_spell_system_mode,
    )
    from mechanics.magic.spells.awakened_kits import (
        ATTRIBUTE_META,
        normalize_anomalous_attribute,
    )
    from mechanics.system.elements import resolve_canonical_element

    eff_scen = (
        session.get("scenario")
        if isinstance(session, Mapping) and session.get("scenario") is not None
        else (char.get("scenario") if isinstance(char, Mapping) else None)
    ) or "fantasy"
    spell_mode = resolve_spell_system_mode(eff_scen)
    if spell_mode == "none":
        return ""

    parts: list[str] = []
    progress = _parse_char_skill_progress(char)

    if isinstance(spell, Mapping) and spell:
        art_id = canonicalize_art(spell.get("art") or spell.get("school"))
        art_key = get_art_display_key(art_id, eff_scen)
        art_labels = getattr(localization.LOCALES["en"], "ARCANE_ART_LABELS", {})
        art_short = art_key.split(".", 1)[1] if "." in art_key else art_key
        art_label = art_labels.get(art_short) or _ART_FALLBACK_LABELS.get(art_key) or art_short.replace("_", " ").title()

        raw_elem = str(
            imbued_element
            or spell.get("canonical_element")
            or spell.get("element")
            or spell.get("damage_type")
            or "arcane"
        ).strip().lower()
        canon_elem = resolve_canonical_element(raw_elem) or raw_elem
        if spell_mode == "anomalous":
            anom_attr = normalize_anomalous_attribute(canon_elem, fallback="")
            if anom_attr and anom_attr in ATTRIBUTE_META:
                elem_theme = f"{ATTRIBUTE_META[anom_attr]['label']} ({_MAGIC_ELEMENT_THEMES.get(anom_attr, anom_attr)})"
            else:
                elem_theme = _MAGIC_ELEMENT_THEMES.get(canon_elem, canon_elem)
        else:
            elem_theme = _MAGIC_ELEMENT_THEMES.get(canon_elem, canon_elem)

        mode_norm = str(cast_mode or "standard").strip().lower()
        if mode_norm not in ("snap", "standard", "overcast"):
            mode_norm = "standard"

        if spell_mode == "anomalous":
            tempo_desc = {
                "snap": "Quick Pulse tempo (swift, discreet release)",
                "standard": "Standard tempo (controlled resonance)",
                "overcast": "Overdrive tempo (loud, surging manifestation)",
            }[mode_norm]
        elif spell_mode == "tech_protocol":
            tempo_desc = {
                "snap": "Snap execution (rapid low-latency burst)",
                "standard": "Standard execution (steady protocol cadence)",
                "overcast": "Overcast surge (high-load prolonged broadcast)",
            }[mode_norm]
        else:
            tempo_desc = {
                "snap": "Snap cast (rapid, clipped incantation)",
                "standard": "Standard cast (measured incantation)",
                "overcast": "Overcast (heavy, prolonged surge)",
            }[mode_norm]

        is_silent = bool(spell.get("is_silent", False))
        if spell_mode == "anomalous" and mode_norm == "overcast":
            is_silent = False
        if spell_mode == "tech_protocol":
            acoustics_desc = "silent covert signal" if is_silent else "visible telemetry spike"
        else:
            acoustics_desc = "silent, discreet channeling" if is_silent else "audible, overt discharge"

        parts.append(f"Art: {art_label}")
        parts.append(f"Element: {elem_theme}")
        parts.append(f"Cadence: {tempo_desc}")
        parts.append(f"Delivery: {acoustics_desc}")

        # Catalyst resonance (arcane/steampunk only)
        cat_elems = _resolve_equipped_catalyst_elements(char, inventory, spell_mode=spell_mode)
        if cat_elems and canon_elem in cat_elems:
            parts.append("catalyst-resonant harmony")

        # Runes (qualitative only)
        raw_sid = str(spell.get("id") or "").strip()
        inscribed_map = progress.get("inscribed_spell_runes") if isinstance(progress.get("inscribed_spell_runes"), Mapping) else {}
        rune_ids: Sequence[Any] = (
            inscribed_map.get(raw_sid)
            if raw_sid and isinstance(inscribed_map.get(raw_sid), (list, tuple, set))
            else (spell.get("runes") or spell.get("affixes") or ())
        )
        rune_moods = [
            _RUNE_QUALITATIVE_MOODS[str(r).strip().lower()]
            for r in rune_ids
            if str(r).strip().lower() in _RUNE_QUALITATIVE_MOODS
        ]
        if rune_moods:
            parts.append(f"Runes: {', '.join(dict.fromkeys(rune_moods))}")

    mood_cues = _resolve_active_magic_mood_cues(char, session=session)
    parts.extend(mood_cues)

    clean_parts = [_sanitize_magic_cue_text(p) for p in parts]
    clean_parts = [p for p in clean_parts if p]
    if not clean_parts:
        return ""
    return f"[Magic Context: {'; '.join(clean_parts)}]"


_CONSUMABLE_CUE_LEAK_RE = re.compile(
    r"\[[A-Z_]*JSON\].*$|\b(?:DC|HP|MP)\b|\d+|%|×",
    re.IGNORECASE | re.DOTALL,
)

_COATING_SENSORY_PHRASES: dict[str, str] = {
    "fire": "weapon glistening with volatile flame coating",
    "water": "weapon slick with tidal oil coating",
    "wind": "weapon humming with gale-infused coating",
    "earth": "weapon weighted with stone-tempered coating",
    "ice": "weapon rimed with volatile frost coating",
    "electric": "weapon crackling with charged arc coating",
    "bio": "blade slick with venomous bio-toxin coating",
    "arcane": "weapon shimmering with arcane oil coating",
    "holy": "weapon gleaming with consecrated sacred coating",
    "dark": "weapon veiled in shadow-laced coating",
    "psychic": "weapon humming with mind-attuned coating",
}

_ELIXIR_SENSORY_PHRASES: dict[str, str] = {
    "fury_elixir": "muscles taut with surging physical vigor",
    "arcane_surge_elixir": "pulse humming with heightened arcane potency",
    "ironhide_elixir": "skin braced with hardened resilience",
    "reflex_stim": "nerves coiled for hair-trigger reflexes",
    "precision_tonic": "gaze razor-sharp and steady",
    "aegis_barrier_phial": "sheathed in a faint protective barrier",
    "regeneration_salve": "vitality steadily mending beneath the surface",
    "elemental_ward_tonic": "guarded by a subtle elemental ward",
    "lucidity_stabilizer": "mind anchored in calm, unshakeable lucidity",
    "shadow_veil_draught": "veiled by faint scent-masking herbs that muffle movement",
}

_MEAL_SENSORY_PHRASES: dict[str, str] = {
    "hearty_meal": "well-fed and energized from a hearty meal",
    "spiced_dish": "well-fed and energized by a spiced meal",
    "sweet_comfort": "comforted and uplifted by a sweet treat",
    "fresh_delicate": "light-footed and satisfied from a delicate meal",
    "trail_ration": "sustained and steady from hearty provisions",
    "gourmet_feast": "well-fed and buoyant from a lavish feast",
}

_DRINK_SENSORY_PHRASES: dict[str, str] = {
    "caffeine_brew": "alert, sharp, and caffeinated",
    "herbal_tea": "calm and centered from warm herbal tea",
    "chilled_refresh": "cool, brisk, and refreshed",
    "warm_comfort": "comforted and steady from a warm drink",
    "ceremonial_elixir": "serenely focused and spirit-attuned",
}

_THERMAL_SENSORY_PHRASES: dict[str, str] = {
    "warming": "warmed from within against the chill",
    "cooling": "refreshed and cooled against the heat",
    "drying": "dry and comfortable",
}


def _sanitize_consumable_cue_text(raw: Any, max_len: int = 120) -> str:
    """Strip digits, percentages, stat/DC tokens, multipliers, and internal JSON tags."""
    text = str(raw or "").strip()
    if not text:
        return ""
    text = re.sub(r"\[[A-Z_]*JSON\][^\n]*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\b(?:DC|HP|MP)\b", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\d+(?:\.\d+)?\s*[×x%]?|[×x]\s*\d+(?:\.\d+)?|%|×", "", text, flags=re.IGNORECASE)
    text = re.sub(r"[\[\]{}()]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip(" ,;:-")
    if not text or _CONSUMABLE_CUE_LEAK_RE.search(text):
        return ""
    if len(text) > max_len:
        text = text[:max_len].rstrip()
    return text


def _coerce_raw_status_entries(raw_status: Any) -> list[Any]:
    if isinstance(raw_status, str):
        stripped = raw_status.strip()
        if not stripped:
            return []
        try:
            parsed = json.loads(stripped)
            raw_status = parsed
        except Exception:
            raw_status = [stripped]
    if isinstance(raw_status, dict):
        return [raw_status]
    if isinstance(raw_status, (list, tuple, set)):
        return [e for e in raw_status if e]
    return []


def _extract_actor_consumable_cues(
    raw_statuses: Any,
    *,
    is_npc: bool = False,
) -> list[str]:
    from mechanics.combat.status_effects import extract_status_effect_modifiers
    from mechanics.system.elements import resolve_canonical_element

    entries = _coerce_raw_status_entries(raw_statuses)
    if not entries:
        return []

    cues: list[str] = []

    def _add(phrase: str) -> None:
        cleaned = _sanitize_consumable_cue_text(phrase)
        if cleaned and cleaned not in cues:
            cues.append(cleaned)

    for entry in entries:
        meta: Mapping[str, Any] = {}
        mods: Mapping[str, Any] = {}
        raw_name = ""
        if isinstance(entry, Mapping):
            meta = entry.get("metadata") if isinstance(entry.get("metadata"), Mapping) else {}
            mods = meta.get("modifiers") if isinstance(meta.get("modifiers"), Mapping) else {}
            raw_name = str(entry.get("name") or meta.get("raw_tag") or "").strip()
        else:
            raw_name = str(entry or "").strip()

        clean_name = re.sub(r"\s*\[.*?\]", "", raw_name).strip().lower()
        arch_id = str(meta.get("archetype_id") or "").strip().lower()
        slot = str(meta.get("consumable_slot") or "").strip().lower()
        folded = extract_status_effect_modifiers(entry)
        thermal = str(
            mods.get("thermal_effect")
            or meta.get("thermal_effect")
            or folded.get("thermal_effect")
            or ""
        ).strip().lower()

        is_coating = bool(
            slot == "coating"
            or (isinstance(entry, Mapping) and (entry.get("is_weapon_coating") or meta.get("is_weapon_coating")))
            or "coating" in clean_name
            or arch_id in ("weapon_coating", "blade_venom")
        )
        if is_coating:
            raw_elem = ""
            if isinstance(entry, Mapping):
                raw_elem = str(entry.get("element") or meta.get("element") or "").strip()
            if not raw_elem:
                raw_elem = _extract_coating_element_from_text(raw_name)
            canon_elem = resolve_canonical_element(raw_elem) if raw_elem else ""
            if arch_id == "blade_venom" or "venom" in str(meta.get("item_name") or "").lower():
                _add(_COATING_SENSORY_PHRASES["bio"])
            elif canon_elem in _COATING_SENSORY_PHRASES:
                _add(_COATING_SENSORY_PHRASES[canon_elem])
            else:
                _add("weapon glistening with a volatile elemental coating")
            continue

        if clean_name == "well-fed" or slot == "meal":
            if is_npc:
                _add("well-fed and content")
            else:
                _add(_MEAL_SENSORY_PHRASES.get(arch_id, _MEAL_SENSORY_PHRASES["hearty_meal"]))
        elif clean_name == "focused":
            if is_npc:
                _add("alert and focused")
            else:
                _add(_DRINK_SENSORY_PHRASES.get(arch_id, _DRINK_SENSORY_PHRASES["caffeine_brew"]))
        elif clean_name == "refreshed":
            if is_npc:
                _add("refreshed and at ease")
            else:
                _add(_DRINK_SENSORY_PHRASES.get(arch_id, "refreshed and clear-headed"))
        elif clean_name == "tipsy":
            _add("pleasantly tipsy with loosened restraint and warm cheeks")
        elif clean_name == "drunk":
            _add("heavily intoxicated, slurring slightly and unsteady on their feet")
        elif clean_name == "scent-masked" or arch_id == "shadow_veil_draught":
            _add("veiled by faint scent-masking herbs that muffle movement")
        elif clean_name == "pheromone aura" or arch_id == "pheromone_perfume":
            _add("wrapped in subtle alluring warmth and lingering fragrance")
        elif clean_name == "relaxed & warm" or arch_id == "warming_massage_oil":
            _add("relaxed, supple, and warmed by soothing oil")
        elif clean_name == "aroused" or arch_id == "aphrodisiac_elixir":
            _add("flushed and visibly aroused")
        elif clean_name == "drowsy":
            _add("drowsy and heavy-lidded")
        elif clean_name == "asleep":
            _add("fast asleep and unresponsive")
        elif clean_name == "loosened" or arch_id == "truth_serum":
            _add("unusually candid and relaxed in conversation")
        elif arch_id in _ELIXIR_SENSORY_PHRASES:
            _add(_ELIXIR_SENSORY_PHRASES[arch_id])
        elif is_npc and arch_id == "covert_toxin":
            if clean_name == "poisoned":
                _add("pale and visibly unwell")
            elif clean_name == "weakened":
                _add("visibly fatigued and unsteady")

        if thermal in _THERMAL_SENSORY_PHRASES and not is_npc:
            if not (thermal == "warming" and clean_name in ("relaxed & warm", "refreshed") and arch_id in ("herbal_tea", "warming_massage_oil")):
                _add(_THERMAL_SENSORY_PHRASES[thermal])

    return cues


def format_qualitative_consumable_cues(
    char: Mapping[str, Any] | None,
    present_npcs: Sequence[Any] | None = None,
) -> str:
    """Format strictly qualitative, zero-number Narrator sensory cues for active consumable buffs and NPC states.

    Emits zero digits, percentages, DC/HP/MP tokens, or ``[*_JSON]`` tags.
    """
    sections: list[str] = []

    if isinstance(char, Mapping):
        pc_cues = _extract_actor_consumable_cues(char.get("status_effects"), is_npc=False)
        if pc_cues:
            char_label = _sanitize_consumable_cue_text(char.get("name") or "", max_len=48)
            prefix = f"Protagonist ({char_label})" if char_label else "Protagonist"
            sections.append(f"{prefix}: {', '.join(pc_cues)}")

    if present_npcs:
        seen_npcs: set[str] = set()
        for npc in present_npcs:
            if not isinstance(npc, Mapping):
                continue
            npc_name = _sanitize_consumable_cue_text(npc.get("name") or "", max_len=48)
            if not npc_name:
                continue
            low_n = npc_name.lower()
            if low_n in seen_npcs:
                continue
            npc_cues = _extract_actor_consumable_cues(npc.get("status_effects"), is_npc=True)
            if npc_cues:
                seen_npcs.add(low_n)
                sections.append(f"{npc_name}: {', '.join(npc_cues)}")

    if not sections:
        return ""
    joined = _sanitize_consumable_cue_text("; ".join(sections), max_len=600)
    if not joined:
        return ""
    return f"[Consumable Sensory Cues: {joined}]"


def _character_sheet_text(
    char: dict,
    inventory: list | None = None,
    *,
    session: dict | None = None,
    static_only: bool = False,
) -> str:
    inventory_list = inventory if isinstance(inventory, list) else []
    equipment = {
        item["slot"]: item
        for item in inventory_list
        if isinstance(item, dict) and item.get("equipped") and item.get("slot")
    }
    if not equipment and not inventory_list and char.get("user_id"):
        equipment = db.get_equipment(char.get("user_id", 0), char=char)
    eff_scen = (
        session.get("scenario")
        if isinstance(session, dict) and session.get("scenario")
        else char.get("scenario")
    ) or ""
    eff_session_ctx = session if isinstance(session, dict) else {"scenario": eff_scen}
    from content.character_data import EQUIPMENT_SLOTS
    from mechanics.characters.rosters.origin_mode import is_child_player_profile
    from mechanics.items.equipment.slots import (
        _classify_undergarment_kind,
        _collect_tags,
        _resolve_meta,
        is_undergarment_slots_enabled,
    )
    from mechanics.items.tags import is_narrative_item

    is_child_char = is_child_player_profile(eff_session_ctx, char)
    show_undergarments_z2 = is_undergarment_slots_enabled(str(eff_scen or ""), is_child=is_child_char)
    slot_order = {slot_name: idx for idx, slot_name in enumerate(EQUIPMENT_SLOTS)}
    ordered_equipment = sorted(
        ((s, it) for s, it in equipment.items() if it),
        key=lambda pair: (slot_order.get(str(pair[0]), len(EQUIPMENT_SLOTS)), str(pair[0])),
    )
    def _is_hidden_undergarment(slot_val: Any, item_obj: Any) -> bool:
        if show_undergarments_z2:
            return False
        s_low = str(slot_val or "").strip().lower()
        it_meta = _resolve_meta(item_obj) if isinstance(item_obj, dict) else {}
        ug_k = (
            _classify_undergarment_kind(item_obj, it_meta, _collect_tags(item_obj, it_meta))
            if isinstance(item_obj, dict)
            else None
        )
        return (
            s_low in ("bra", "underwear")
            or ug_k in ("bra", "underwear")
            or (s_low == "lingerie" and ug_k != "choker")
        )

    equip_items = []
    for slot, item in ordered_equipment:
        if _is_hidden_undergarment(slot, item):
            continue
        is_narr = is_narrative_item(item)
        n_tag = " [Narrative Item]" if is_narr else ""
        safe_slot = _sanitize_z2_inline(slot, max_len=30) or "Slot"
        safe_item_name = _sanitize_z2_inline(item.get("name"), max_len=80) or "Item"
        sensory_cues = _format_equipped_item_sensory_cues(item, is_narrative=is_narr)
        cue_suffix = f" ({', '.join(sensory_cues)})" if sensory_cues else ""
        equip_items.append(f"{safe_slot}: {safe_item_name}{n_tag}{cue_suffix}")
    equipped_text = "; ".join(equip_items) or "nothing"
    carried = [
        _sanitize_z2_inline(i.get("name"), max_len=80)
        for i in inventory_list
        if isinstance(i, dict)
        and not i.get("equipped")
        and not _is_hidden_undergarment(i.get("slot"), i)
        and _sanitize_z2_inline(i.get("name"), max_len=80)
    ]
    from mechanics.system.input_sanitizer import sanitize_character_name, wrap_custom_lore
    raw_class_name = char.get("char_class") or char.get("class", "Adventurer")
    safe_class_name = sanitize_character_name(raw_class_name, max_len=60, fallback="Adventurer")
    class_line = safe_class_name
    fenced_cls_desc = ""
    if char.get("class_description"):
        fenced_cls_desc = wrap_custom_lore(char["class_description"], max_len=800)
    raw_race = char.get("race") or "human"
    race_display = format_race_display(raw_race)
    if char.get("race_description"):
        fenced_race_desc = wrap_custom_lore(char["race_description"], max_len=600)
        if fenced_race_desc:
            race_display += f" ({fenced_race_desc})"
    race_line = f" | Race: {race_display}"
    
    # Pronoun & Gender Canon
    gender_raw = _sanitize_z2_inline(char.get("gender") or "Male", max_len=40) or "Male"
    is_male = is_male_gender(gender_raw)
    is_female = is_female_gender(gender_raw)
    
    if is_male:
        gender_line = f" | Gender: {gender_raw}"
        pronoun_rule = "Pronouns: he/him/his | MANDATORY: The protagonist is strictly MALE."
    elif is_female:
        gender_line = f" | Gender: {gender_raw}"
        pronoun_rule = "Pronouns: she/her/hers | MANDATORY: The protagonist is strictly FEMALE."
    else:
        gender_line = f" | Gender: {gender_raw}"
        pronoun_rule = f"Pronouns: {gender_raw} | Use canonical pronouns."

    # Intimate Anatomy Tracking
    app = char.get("appearance")
    if not app:
        raw_app = char.get("appearance_json")
        if isinstance(raw_app, str) and raw_app.strip():
            try:
                app = json.loads(raw_app)
            except Exception:
                app = {}
        elif isinstance(raw_app, dict):
            app = raw_app
    app = app or {}

    # Species & Canonical Biology Boundaries
    r_low = str(raw_race).strip().lower()
    is_beast = any(kw in r_low for kw in ("beast", "fur", "half_beast", "hybrid", "kitsune", "neko", "cat", "fox", "wolf", "rabbit", "bunny", "bear", "tiger", "lion", "cheetah", "fennec", "mouse", "reptile", "dragon", "snake", "bird", "avian"))
    scen_tags = {str(t).lower() for t in (scenario_data.get_scenario_tags(eff_scen) or [])}
    scen_raw_low = str(eff_scen).lower() if isinstance(eff_scen, str) else ""
    has_furry_scen = bool(
        (scen_tags & {"furry", "beastfolk", "anthro"})
        or "furry" in scen_raw_low
        or "beastfolk" in scen_raw_low
    )
    if not is_beast:
        if has_furry_scen:
            biology_rule = (
                f"CANONICAL BIOLOGY: 100% {race_display} (Humanoid). Standard humanoid anatomy; "
                f"no animal ears, tail, fur, paws, or beastfolk traits."
            )
        else:
            biology_rule = f"CANONICAL BIOLOGY: 100% {race_display} (Humanoid). Standard humanoid anatomy."
    else:
        feat_clean = (
            _sanitize_z2_inline(app.get("distinctive_features"), max_len=200)
            if isinstance(app, dict)
            else ""
        )
        feat_clause = (
            f" Canonical species traits: {feat_clean}."
            if feat_clean and feat_clean.lower() not in ("none", "unknown")
            else ""
        )
        biology_rule = (
            f"CANONICAL BIOLOGY: {race_display}.{feat_clause} "
            f"Keep exact canonical species ears and tail; never substitute another species' traits."
        )
    
    anatomy_line = ""
    scen_str = str(eff_scen or "").strip()
    raw_tex_val = str(app.get("asset_texture") or "").strip()
    is_nsfw_char = scenario_data.is_nsfw_scenario(scen_str) if scen_str else bool(raw_tex_val or str(app.get("rear_texture") or "").strip())

    has_p = bool(app.get("penis_size") and str(app.get("penis_size")).strip().lower() not in ("none", "unknown", "n/a", ""))
    has_b = bool(app.get("breast_size") and str(app.get("breast_size")).strip().lower() not in ("none", "unknown", "n/a", ""))

    if is_male or (not is_female and has_p and not has_b):
        anat_track = "male"
        raw_sz = str(app.get("penis_size") or "Proportional").strip()
    else:
        anat_track = "female"
        raw_sz = str(app.get("breast_size") or "Proportional").strip()

    if is_male or is_female or has_p or has_b or is_nsfw_char:
        stripped_sz = strip_asset_texture_from_size(raw_sz, gender=anat_track) or raw_sz
        if is_nsfw_char:
            sz_tier = classify_asset_size_tier(raw_sz, gender=anat_track)
            norm_tex = heal_asset_texture_for_context(
                raw_tex_val or normalize_asset_texture(raw_sz, gender=anat_track, size_tier=sz_tier),
                gender=anat_track,
                size_tier=sz_tier,
            )
            fused_desc = fuse_asset_size_and_texture(stripped_sz, norm_tex, gender=anat_track) if norm_tex else stripped_sz
            flair_map = MALE_TEXTURE_NARRATIVE_FLAIR if anat_track == "male" else FEMALE_TEXTURE_NARRATIVE_FLAIR
            flair_txt = flair_map.get(norm_tex, "") if norm_tex else ""
            surf_prof = get_species_surface_profile(race=raw_race, skin_type=str(app.get("skin_type") or ""))
            surf_txt = ""
            if surf_prof.get("key") != "natural" and surf_prof.get("label"):
                surf_prose = surf_prof.get("male_prose" if anat_track == "male" else "female_prose", "")
                if surf_prose:
                    surf_txt = f" Species Surface ({surf_prof['label']}): {surf_prose}"
            tactile_cue = f" Tactile Feel ({norm_tex}): {flair_txt}" if flair_txt else ""
        else:
            fused_desc = stripped_sz
            tactile_cue = ""
            surf_txt = ""

        rear_cue = ""
        if is_nsfw_char and not is_feral_rear_excluded(raw_race):
            raw_rear = str(app.get("rear_size") or "").strip()
            if raw_rear and raw_rear.lower() not in ("none", "unknown", "n/a", ""):
                r_tier = classify_rear_size_tier(raw_rear)
                stripped_r = strip_rear_texture_from_size(raw_rear) or raw_rear
                raw_r_tex = str(app.get("rear_texture") or extract_rear_texture(raw_rear) or "").strip()
                norm_r_tex = heal_rear_texture_for_context(raw_r_tex, size_tier=r_tier) if raw_r_tex else ""
                fused_r = fuse_rear_size_and_texture(stripped_r, norm_r_tex) if norm_r_tex else stripped_r
                r_flair = REAR_TEXTURE_NARRATIVE_FLAIR.get(norm_r_tex, "") if norm_r_tex else ""
                rear_cue = f" Rear: {fused_r}." + (f" Rear Tactile ({norm_r_tex}): {r_flair}" if r_flair else "")

        if is_male:
            anatomy_line = (
                f"Anatomy: Phallus: {fused_desc}.{tactile_cue}{surf_txt}{rear_cue} "
                f"(STRICTLY MALE: Has NO female breasts. NEVER describe him having female breasts or feminine intimate anatomy.)"
            )
        elif is_female:
            anatomy_line = (
                f"Anatomy: Breasts: {fused_desc}.{tactile_cue}{surf_txt}{rear_cue} "
                f"(STRICTLY FEMALE: Has NO phallus. NEVER describe her having a penis.)"
            )
        else:
            anat_word = "Phallus" if anat_track == "male" else "Breasts"
            anatomy_line = f"Anatomy: {anat_word}: {fused_desc}.{tactile_cue}{surf_txt}{rear_cue}".strip()

    status_labels = _coerce_status_labels(char.get("status_effects"))
    clean_statuses = [_sanitize_z2_inline(lbl, max_len=60) for lbl in status_labels]
    status_str = ", ".join(lbl for lbl in clean_statuses if lbl) or "None"

    str_val = char.get("str_", 5)
    hp_line = f"HP: {char.get('hp', 70)}/{char.get('max_hp', 70)}"
    if char.get("temp_hp"):
        hp_line += f" (+{char['temp_hp']} Temp Barrier)"
        
    # Physical Scale & Build Tracking (skip humanoid build/stature directives for feral kitsune:myobu_fox)
    build_line = ""
    if not is_feral_rear_excluded(raw_race):
        raw_stature = app.get("stature") or app.get("height") or "average"
        pl_stature_norm = normalize_stature_tier(str(raw_stature))
        pl_stature = pl_stature_norm.replace("_", " ").title()
        raw_phys = str(app.get("physique") or "").strip()
        pl_physique = (
            heal_physique_for_context(raw_phys, gender=gender_raw, stature=pl_stature_norm, race=raw_race)
            or raw_phys.replace("_", " ").title()
        ).strip()
        build_desc = f"Stature: {pl_stature}"
        if pl_physique:
            build_desc += f" | Physique: {pl_physique}"
        phys_flair = get_physique_narrative_flair(pl_physique or "Average", gender=gender_raw)
        phys_label_disp = pl_physique or "Average"
        spatial_extra = PROTAGONIST_STATURE_SPATIAL_FLAIR.get(pl_stature_norm, "")
        build_extra = f" Build Presence ({phys_label_disp}): {phys_flair['presence']}"
        if spatial_extra:
            build_extra += f" Spatial Scale: {spatial_extra}"
        if is_nsfw_char and phys_flair.get("embrace"):
            build_extra += f" Close-Contact Feel: {phys_flair['embrace']}"
        build_line = (
            f"Physical Build: {build_desc}.{build_extra} "
            f"(Incorporate the protagonist's physical scale, height, and build into scene narration and physical interactions.)"
        )

    age_stage_line = ""
    try:
        from mechanics.characters.rosters.origin_mode import resolve_player_age_profile

        eff_session = session if isinstance(session, dict) else {"scenario": char.get("scenario") or ""}
        age_prof = resolve_player_age_profile(eff_session, char)
        ag_disp = _format_age_group_label(str(age_prof.get("age_group") or ""))
        if ag_disp:
            age_stage_line = f" | Life Stage: {ag_disp}"
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        age_stage_line = ""

    vocation_lens_desc = fenced_cls_desc
    if not vocation_lens_desc:
        preset_cls_desc = _resolve_preset_class_description(safe_class_name, scenario=str(eff_scen or ""))
        if preset_cls_desc:
            vocation_lens_desc = preset_cls_desc
    if vocation_lens_desc:
        vocation_lens_line = f"Vocation Lens: {safe_class_name} — {vocation_lens_desc}"
    else:
        vocation_lens_line = (
            f"Vocation Lens: {safe_class_name} — Draw naturally on {safe_class_name} "
            f"trade instincts, jargon, and professional perception."
        )

    safe_char_name = sanitize_character_name(char.get('name', 'Hero'), max_len=60, fallback='Hero')
    lines = [
        f"Name: {safe_char_name}{race_line} | Class: {class_line} | Level: {char.get('level', 1)}{gender_line}{age_stage_line}",
        pronoun_rule,
        biology_rule,
        vocation_lens_line,
    ]
    if build_line:
        lines.append(build_line)
    if anatomy_line:
        lines.append(anatomy_line)
    if char.get("attribute") and char.get("combat_archetype") and char.get("ability_medium"):
        from mechanics.magic.spells.awakened_kits import (
            ARCHETYPE_META,
            ATTRIBUTE_META,
            MEDIUM_META,
            normalize_anomalous_attribute,
        )
        raw_attr = str(char["attribute"]).strip().lower()
        norm_attr = normalize_anomalous_attribute(raw_attr, fallback="")
        raw_arch = str(char["combat_archetype"]).strip().lower()
        raw_med = str(char["ability_medium"]).strip().lower()
        attr_lbl = (
            ATTRIBUTE_META[norm_attr]["label"]
            if norm_attr in ATTRIBUTE_META
            else raw_attr.replace("_", " ").title()
        )
        arch_lbl = (
            ARCHETYPE_META[raw_arch]["label"]
            if raw_arch in ARCHETYPE_META
            else raw_arch.replace("_", " ").title()
        )
        med_lbl = (
            MEDIUM_META[raw_med]["label"]
            if raw_med in MEDIUM_META
            else raw_med.replace("_", " ").title()
        )
        lines.append(f"[Awakened Resonance: {attr_lbl} | {arch_lbl} | {med_lbl}]")
    if char.get("active_pacts"):
        try:
            from mechanics.magic.pacts import build_actor_pact_tell_phrase
            pact_tell_line = build_actor_pact_tell_phrase(
                char["active_pacts"],
                scenario_or_key=str(char.get("scenario") or "anomalous_incursions"),
            )
            if pact_tell_line:
                lines.append(pact_tell_line)
        except Exception:
            pass
    if not static_only:
        magic_ctx_line = format_magic_context_cues(char, session=eff_session_ctx, inventory=inventory_list)
        if magic_ctx_line:
            lines.append(magic_ctx_line)
        cons_cue_line = format_qualitative_consumable_cues(char, None)
        if cons_cue_line:
            lines.append(cons_cue_line)
    from mechanics.attributes import (
        CORE_ATTRIBUTES,
        STAT_COLUMN_MAP,
        build_qualitative_actor_cue,
        resolve_apex_stat,
    )

    base_attr_vals = {
        stat_k: max(1, int(char.get(STAT_COLUMN_MAP[stat_k], 5) or 5))
        for stat_k in CORE_ATTRIBUTES
    }
    apex_stat_val = resolve_apex_stat(base_attr_vals)
    aptitude_cue = build_qualitative_actor_cue(
        base_attr_vals,
        int(char.get("level") or 1),
        apex_stat=apex_stat_val,
        is_player=True,
    )
    aptitude_cue = re.sub(r"\d+", "", aptitude_cue).strip()
    lines.append(f"Aptitude Profile: {aptitude_cue}")
    if static_only:
        lines.append(
            f"Equipped Loadout (see Live Physical State in Z3 for currently holstered or removed items): {equipped_text}"
        )
    else:
        _inv_cap_val = inventory_capacity(str_val)
        try:
            from content.scenario_data import is_non_combat_scenario
            from mechanics.attributes import evaluate_attribute_passives
            from mechanics.combat.attributes import compute_effective_special_modifiers

            _eq_for_cap = [it for it in inventory_list if isinstance(it, dict) and (it.get("equipped") or it.get("is_equipped"))]
            _uid_cap = char.get("user_id")
            _sid_cap = eff_session_ctx.get("id") if isinstance(eff_session_ctx, dict) else char.get("active_session_id")
            if _uid_cap:
                import db as _db_cap
                _inv_cap_val = _db_cap.get_character_inventory_capacity(int(_uid_cap), char=char, session_id=int(_sid_cap) if _sid_cap else None)
            else:
                _sm_cap = compute_effective_special_modifiers(char, _eq_for_cap)
                _eff_str_cap = max(1, int(str_val) + int((_sm_cap.get("gear_deltas") or {}).get("STR", 0) or 0))
                _is_nc_cap = is_non_combat_scenario(str(char.get("scenario") or ""))
                _ap_cap = evaluate_attribute_passives({"STR": _eff_str_cap}, {"STR": max(1, int(str_val))}, actor_role="player", is_non_combat=_is_nc_cap)
                _bp_carry = int((_ap_cap["non_combat_mods" if _is_nc_cap else "combat_mods"]).get("carry_slots_bonus", 0) or 0)
                _inv_cap_val = inventory_capacity(_eff_str_cap, bonus_slots=_bp_carry)
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            _inv_cap_val = inventory_capacity(str_val)
        lines.extend([
            f"{hp_line} | MP: {char.get('mp', 30)}/{char.get('max_mp', 30)} | Gold: {char.get('gold', 50)}",
            f"Status effects: {status_str}",
            f"Inventory capacity: {len(inventory_list)}/{_inv_cap_val} slots",
            f"Equipped: {equipped_text}",
            f"Carried: {', '.join(carried) or 'nothing'}",
        ])
    return "\n".join(lines)


_AGE_STAGE_LABELS: dict[str, str] = {
    "child": "Child",
    "teen": "Teen",
    "young_adult": "Young Adult",
    "adult": "Adult",
    "middle_aged": "Middle-Aged",
    "elder": "Elder",
}


def _format_age_group_label(ag: str) -> str:
    norm = str(ag or "").strip().lower()
    if not norm:
        return ""
    return _AGE_STAGE_LABELS.get(norm, norm.replace("_", " ").title())


def _resolve_scene_npc_age_group(
    p_ent: dict,
    c_rec: dict | None,
    live_rec: dict | None,
    scen_key: str,
) -> str:
    import mechanics.characters.rosters.roster_tags as _rt_ctx

    race_h = ""
    grade_h = ""
    role_h = ""
    num_age = None
    for src in (live_rec, p_ent, c_rec):
        if not isinstance(src, dict):
            continue
        binfo = src.get("basic_info") if isinstance(src.get("basic_info"), dict) else {}
        for cand in (src.get("age_group"), binfo.get("age_group")):
            norm = _rt_ctx.normalize_age_group(cand)
            if norm:
                return norm
        if not race_h:
            race_h = str(src.get("race") or binfo.get("race") or "")
        if not grade_h:
            grade_h = str(src.get("grade") or binfo.get("grade") or "")
        if not role_h:
            role_h = str(src.get("role") or src.get("occupation") or binfo.get("role") or binfo.get("occupation") or "")
        if num_age is None:
            for a_c in (src.get("age"), binfo.get("age")):
                if a_c not in (None, "", "None", "Unknown"):
                    num_age = a_c
                    break
    if num_age is not None:
        inferred = _rt_ctx.age_group_from_numeric_age(num_age, race=race_h)
        if inferred:
            return inferred
    return _rt_ctx.derive_age_group(grade=grade_h, role=role_h, scen_key=scen_key)


def _party_sheet_text(party: list, *, session: dict | None = None, static_only: bool = False) -> str:
    """party: list of (char, inventory) tuples."""
    kwargs: dict[str, Any] = {}
    if session is not None:
        kwargs["session"] = session
    if static_only:
        kwargs["static_only"] = True
    if len(party) == 1:
        return game_engine._character_sheet_text(*party[0], **kwargs)
    blocks = [
        f"--- {char['name']} ---\n{game_engine._character_sheet_text(char, inventory, **kwargs)}"
        for char, inventory in party
    ]
    return "\n\n".join(blocks)

_UNIFIED_ENEMY_MARKER_KEYS: frozenset[str] = frozenset({
    "species_id",
    "role_id",
    "gear_mode",
    "combat_chassis",
    "appearance_cue",
    "visible_gear",
    "localized_affixes",
    "affixes",
    "cognition",
    "physiology",
    "telegraphed_skill",
    "telegraphed_move_name",
    "supreme_skill_name",
    "npc_identity",
    "anomaly_blueprint",
    "is_supernatural_anomaly",
    "is_anomalous_manifestation",
    "anatomical_profile",
    "carried_consumable_cues",
})

_ENEMY_JSON_TAG_RE: re.Pattern[str] = re.compile(
    r"\[[A-Z0-9_]*_JSON\](?:\s*\{[^}]*\})?",
    re.IGNORECASE,
)
_ENEMY_STAT_TOKEN_RE: re.Pattern[str] = re.compile(
    r"\b(?:ATK|MATK|DT|MDT|M\.?DT|AP|DC|DMG|DEF|EVA|ACC|CRIT|HP|MP)\s*(?:[:=+\-]\s*)?-?\d+(?:\.\d+)?%?(?:\s*/\s*\d+)?"
    r"|\b-?\d+(?:\.\d+)?\s*(?:ATK|MATK|DT|MDT|M\.?DT|AP|DC|HP|MP)\b"
    r"|[+-]?\d+(?:\.\d+)?%",
    re.IGNORECASE,
)

_COMMUNICATION_CUES: dict[str, str] = {
    "direct_speech": "articulate speech",
    "speech": "articulate speech",
    "broken_speech": "broken speech only",
    "telepathy": "telepathic voice only",
    "synthesized_warning": "non-verbal synthesized warning chimes only — no speech",
    "beeps": "non-verbal mechanical beeps only — no speech",
    "static": "non-verbal crackling static only — no speech",
    "chime": "non-verbal resonant chimes only — no speech",
    "hollow_whisper": "fragmented hollow whispers — no normal speech",
    "growls": "non-verbal growls and snarls only — no speech",
    "chittering": "non-verbal chittering clicks only — no speech",
    "screech": "non-verbal screeches only — no speech",
    "snorts": "non-verbal snorts and grunts only — no speech",
    "hiss": "non-verbal hissing only — no speech",
    "groaning_timber": "non-verbal creaking and groaning only — no speech",
    "silent": "silent/non-verbal — never speaks dialogue",
    "none": "silent/non-verbal — never speaks dialogue",
}


def _sanitize_enemy_cue_text(raw: Any, *, taboo_rule: str = "", max_len: int = 220) -> str:
    """Strip internal JSON tags, raw numeric stat/percentage tokens, and taboo text."""
    if not isinstance(raw, str):
        return ""
    text = raw.strip()
    if not text:
        return ""
    if taboo_rule and len(taboo_rule) >= 4:
        text = re.sub(re.escape(taboo_rule), "", text, flags=re.IGNORECASE)
    text = _ENEMY_JSON_TAG_RE.sub("", text)
    text = _ENEMY_STAT_TOKEN_RE.sub("", text)
    text = re.sub(r"\s*,\s*,+", ", ", text)
    text = re.sub(r"\s+", " ", text).strip(" ,;:-—.")
    if max_len > 0 and len(text) > max_len:
        text = text[:max_len].rstrip(" ,;:-—.")
    return text


def _extract_enemy_taboo_rule(entity: Mapping[str, Any]) -> str:
    direct = entity.get("taboo_rule")
    if isinstance(direct, str) and direct.strip():
        return direct.strip()
    taboo = entity.get("taboo")
    if isinstance(taboo, Mapping):
        nested = taboo.get("taboo_rule")
        if isinstance(nested, str) and nested.strip():
            return nested.strip()
    return ""


def _resolve_enemy_communication_cue(entity: Mapping[str, Any]) -> str:
    cognition = entity.get("cognition") if isinstance(entity.get("cognition"), Mapping) else {}
    sapience = str(cognition.get("sapience") or entity.get("sapience") or "").strip().lower()
    comm = str(cognition.get("communication") or "").strip().lower()
    if sapience == "mindless":
        if comm in _COMMUNICATION_CUES and "non-verbal" in _COMMUNICATION_CUES[comm]:
            return _COMMUNICATION_CUES[comm]
        if comm and comm not in ("direct_speech", "speech", "silent", "none"):
            return f"non-verbal {comm.replace('_', ' ')} only — no speech"
        return "silent/non-verbal — never speaks dialogue"
    if comm in _COMMUNICATION_CUES:
        return _COMMUNICATION_CUES[comm]
    if comm:
        clean_comm = _sanitize_enemy_cue_text(comm.replace("_", " "), max_len=60)
        if clean_comm:
            return f"non-verbal {clean_comm} only — no speech" if sapience in ("animal", "instinctual") else clean_comm
    if sapience in ("animal", "instinctual"):
        return "non-verbal instincts only — no speech"
    return ""


def _resolve_enemy_visible_gear_cue(entity: Mapping[str, Any], *, taboo_rule: str = "") -> str:
    gear_mode = str(entity.get("gear_mode") or "").strip().lower()
    vg = entity.get("visible_gear") if isinstance(entity.get("visible_gear"), Mapping) else {}
    weapon = _sanitize_enemy_cue_text(vg.get("weapon"), taboo_rule=taboo_rule, max_len=80)
    offhand = _sanitize_enemy_cue_text(vg.get("offhand"), taboo_rule=taboo_rule, max_len=80)
    armor = _sanitize_enemy_cue_text(vg.get("armor"), taboo_rule=taboo_rule, max_len=80)

    if gear_mode == "anatomical":
        anat = entity.get("anatomical_profile") if isinstance(entity.get("anatomical_profile"), Mapping) else {}
        if not weapon:
            nat_ws = anat.get("natural_weapons")
            if isinstance(nat_ws, (list, tuple)) and nat_ws and isinstance(nat_ws[0], Mapping):
                weapon = _sanitize_enemy_cue_text(nat_ws[0].get("name"), taboo_rule=taboo_rule, max_len=80)
        if not armor:
            nat_arm = anat.get("natural_armor")
            if isinstance(nat_arm, Mapping):
                armor = _sanitize_enemy_cue_text(nat_arm.get("name"), taboo_rule=taboo_rule, max_len=80)
        parts: list[str] = []
        if weapon:
            parts.append(f"natural weapons: {weapon}")
        if armor:
            parts.append(f"hide/shell: {armor}")
        return ", ".join(parts) if parts else "natural weapons/hide"

    parts = []
    if weapon and offhand:
        parts.append(f"wielding {weapon} & {offhand}")
    elif weapon:
        parts.append(f"wielding {weapon}")
    elif offhand:
        parts.append(f"bearing {offhand}")
    if armor:
        parts.append(f"wearing {armor}")
    return ", ".join(parts)


def _resolve_enemy_affix_aura_cues(entity: Mapping[str, Any], *, taboo_rule: str = "") -> list[str]:
    from mechanics.enemies.catalog import get_affix

    raw_affixes = entity.get("affixes") or entity.get("localized_affixes") or ()
    if isinstance(raw_affixes, str):
        raw_affixes = (raw_affixes,)
    cues: list[str] = []
    seen: set[str] = set()
    for raw_a in raw_affixes:
        token = str(raw_a or "").strip()
        if not token:
            continue
        aff_entry = get_affix(token)
        cue = ""
        if isinstance(aff_entry, Mapping):
            cue = _sanitize_enemy_cue_text(aff_entry.get("visual_cue"), taboo_rule=taboo_rule, max_len=120)
        if cue and cue.lower() not in seen:
            seen.add(cue.lower())
            cues.append(cue)
    return cues


def _resolve_enemy_telegraphed_move(entity: Mapping[str, Any], *, taboo_rule: str = "") -> str:
    tel = entity.get("telegraphed_skill")
    cand = ""
    if isinstance(tel, Mapping) and tel:
        cand = str(tel.get("skill_name") or tel.get("name") or "")
    elif isinstance(tel, str) and tel.strip():
        cand = tel
    if not cand:
        tmn = entity.get("telegraphed_move_name")
        if isinstance(tmn, str) and tmn.strip():
            cand = tmn
    if not cand and entity.get("supreme_skill_armed"):
        sup = entity.get("supreme_skill_name")
        if isinstance(sup, str) and sup.strip():
            cand = sup
    return _sanitize_enemy_cue_text(cand, taboo_rule=taboo_rule, max_len=100)


def _describe_tracked_entity(entity, *, is_hostile: bool | None = None) -> str:
    """Turns one npcs_present/nearby_enemies entry into a short plain-text
    description for the KNOWN WORLD prompt section."""
    if not isinstance(entity, dict):
        return ""
    hostile_unified = (
        bool(is_hostile)
        if is_hostile is not None
        else any(k in entity for k in _UNIFIED_ENEMY_MARKER_KEYS)
    )
    taboo_rule = _extract_enemy_taboo_rule(entity) if hostile_unified else ""
    raw_name = str(entity.get("name") or "Unknown")
    if hostile_unified:
        name = _ENEMY_JSON_TAG_RE.sub("", raw_name)
        if taboo_rule and len(taboo_rule) >= 4:
            name = re.sub(re.escape(taboo_rule), "", name, flags=re.IGNORECASE)
        name = " ".join(name.split()).strip() or "Unknown"
    else:
        name = raw_name

    bits = []
    npc_id_block = entity.get("npc_identity") if isinstance(entity.get("npc_identity"), Mapping) else {}
    gen = str(
        entity.get("gender")
        or (npc_id_block.get("gender") if (hostile_unified and entity.get("npc_capable")) else "")
        or ""
    ).strip().lower()
    if gen:
        if any(kw in gen for kw in ("male", "man", "boy")) and "female" not in gen:
            bits.append("Male, he/him")
        elif any(kw in gen for kw in ("female", "woman", "girl")):
            bits.append("Female, she/her")
        elif "non-binary" in gen:
            bits.append("Non-binary, they/them")
    if entity.get("level") is not None:
        bits.append(f"Lvl {entity['level']}")
    if entity.get("hp") is not None and entity.get("max_hp") is not None:
        hp_str = f"HP {entity['hp']}/{entity['max_hp']}"
        if entity.get("temp_hp"):
            hp_str += f" (+{entity['temp_hp']} Temp)"
        bits.append(hp_str)
    if entity.get("mp") is not None and entity.get("max_mp") is not None:
        bits.append(f"MP {entity['mp']}/{entity['max_mp']}")
    tier = entity.get("tier")
    tier_rank = entity.get("tier_rank")
    if tier_rank == 5 or str(tier).lower() == "boss":
        bits.append("Boss")
    elif tier_rank == 4 or str(tier).lower() == "miniboss":
        bits.append("Miniboss")
    elif tier_rank == 3 or str(tier).lower() == "elite":
        bits.append("Elite")

    status = entity.get("status_effects") or []
    if status:
        clean_status = _coerce_status_labels(status)
        if clean_status:
            bits.append("status: " + ", ".join(clean_status))

    basic_e = entity.get("basic_info") if isinstance(entity.get("basic_info"), dict) else {}
    race_e = str(entity.get("race") or basic_e.get("race") or "").strip()
    if race_e:
        from game_engine.text.keywords import format_species_anatomy_guardrail
        app_e = entity.get("appearance") if isinstance(entity.get("appearance"), dict) else {}
        guard_e = format_species_anatomy_guardrail(race_e, desc=str(app_e.get("distinctive_features") or entity.get("description") or ""))
        bits.append(f"{race_e} [{guard_e}]" if guard_e else race_e)

    telegraphed_move = ""
    if hostile_unified:
        appearance_cue = _sanitize_enemy_cue_text(entity.get("appearance_cue"), taboo_rule=taboo_rule, max_len=220)
        if appearance_cue:
            bits.append(f"appearance: {appearance_cue}")
        else:
            sp_label = _sanitize_enemy_cue_text(entity.get("species_label"), taboo_rule=taboo_rule, max_len=60)
            if sp_label:
                bits.append(f"species: {sp_label}")

        comm_cue = _resolve_enemy_communication_cue(entity)
        if comm_cue:
            bits.append(f"communication: {comm_cue}")

        gear_cue = _resolve_enemy_visible_gear_cue(entity, taboo_rule=taboo_rule)
        if gear_cue:
            bits.append(gear_cue)

        aura_cues = _resolve_enemy_affix_aura_cues(entity, taboo_rule=taboo_rule)
        if aura_cues:
            bits.append("aura: " + "; ".join(aura_cues))

        telegraphed_move = _resolve_enemy_telegraphed_move(entity, taboo_rule=taboo_rule)
        if telegraphed_move:
            bits.append(f"telegraphing: {telegraphed_move}")

        if entity.get("npc_capable") and npc_id_block:
            mannerism = _sanitize_enemy_cue_text(npc_id_block.get("mannerism"), taboo_rule=taboo_rule, max_len=140)
            if mannerism:
                bits.append(f"demeanor: {mannerism}")

    intent = entity.get("intent")
    if intent:
        if hostile_unified:
            clean_intent = _sanitize_enemy_cue_text(str(intent), taboo_rule=taboo_rule, max_len=120)
            suppressed_intents: set[str] = set()
            if telegraphed_move:
                tm_low = telegraphed_move.lower()
                suppressed_intents.update((tm_low, f"charging {tm_low}"))
            sup_name_clean = _sanitize_enemy_cue_text(
                str(entity.get("supreme_skill_name") or ""), taboo_rule=taboo_rule, max_len=100
            )
            sup_label_clean = _sanitize_enemy_cue_text(
                str(entity.get("supreme_skill_label") or ""), taboo_rule=taboo_rule, max_len=120
            )
            if not entity.get("supreme_skill_armed"):
                if sup_name_clean:
                    sn_low = sup_name_clean.lower()
                    suppressed_intents.update((sn_low, f"charging {sn_low}"))
                if sup_label_clean:
                    suppressed_intents.add(sup_label_clean.lower())
            elif sup_name_clean and telegraphed_move.lower() == sup_name_clean.lower() and sup_label_clean:
                suppressed_intents.add(sup_label_clean.lower())
            if clean_intent and clean_intent.lower() not in suppressed_intents:
                bits.append(f"intent: {clean_intent}")
        else:
            bits.append(f"intent: {intent}")

    return f"{name} ({', '.join(bits)})" if bits else name

def _sanitize_history_header_token(raw: str, max_len: int = 160, fallback: str = "") -> str:
    """Sanitizes untrusted action labels and actor/title strings inside bracketed history prompt headers."""
    import re as _re
    from mechanics.system.input_sanitizer import sanitize_prompt_lore
    cleaned = sanitize_prompt_lore(raw or "", max_len=max_len * 2)
    cleaned = _re.sub(r"[\[\]<>\r\n\t]+", " ", cleaned)
    cleaned = _re.sub(r"\s+", " ", cleaned).strip()
    if max_len > 0 and len(cleaned) > max_len:
        cleaned = cleaned[:max_len].rstrip()
    return cleaned if cleaned else fallback


def _format_history_prompt_entry(item, is_latest: bool = True) -> str:
    if not item:
        return ""
    import json as _json
    import re as _re
    from mechanics.system.input_sanitizer import sanitize_character_name
    if isinstance(item, dict):
        witnesses = item.get("witnessed_by") or []
        # Defend against DB returning witnessed_by as a JSON string instead of a list
        if isinstance(witnesses, str):
            try:
                witnesses = _json.loads(witnesses)
            except Exception:
                witnesses = [witnesses] if witnesses.strip() else []
        if not isinstance(witnesses, list):
            witnesses = []
        clean_witnesses = [
            sanitize_character_name(str(w), max_len=60, fallback="")
            for w in witnesses
            if str(w or "").strip()
        ]
        clean_witnesses = [w for w in clean_witnesses if w]
        wit_str = f" [Witnessed by: {', '.join(clean_witnesses)}]" if clean_witnesses else ""

        from game_engine.text.pronoun_resolver import strip_pronoun_tags
        if item.get("type") == "scene":
            title = _sanitize_history_header_token(str(item.get("scene_title") or "Opening"), max_len=80, fallback="Opening")
            nar = strip_pronoun_tags(item.get("next_narrative") or item.get("narrative") or "")
            if not is_latest and len(nar) > 160:
                clean_nar = _re.sub(r'"[^"]*"|“[^”]*”', '', nar).strip()
                sentences = [s.strip() for s in _re.split(r'(?<=[.!?])\s+', clean_nar) if s.strip()]
                nar = sentences[0] if sentences else (nar[:157] + "...")
            return f"[{title}] {nar}{wit_str}".strip()

        char_n = sanitize_character_name(str(item.get("character_name") or "Hero"), max_len=60, fallback="Hero")
        lbl = _sanitize_history_header_token(str(item.get("label") or "Action"), max_len=160, fallback="Action")
        tier_s = _sanitize_history_header_token(str(item.get("tier_label") or item.get("tier") or ""), max_len=40, fallback="")
        out_nar = strip_pronoun_tags(item.get("outcome_narrative") or item.get("narrative") or "")
        nxt_nar = strip_pronoun_tags(item.get("next_narrative") or "")

        if is_latest:
            combined = f"{out_nar} {nxt_nar}".strip() if nxt_nar and nxt_nar != out_nar else out_nar
        else:
            # Asymmetric Recency: Compact older turns by stripping quoted dialogue and keeping core resolutions
            parts = []
            if out_nar:
                clean_out = _re.sub(r'"[^"]*"|“[^”]*”', '', out_nar).strip()
                sentences = [s.strip() for s in _re.split(r'(?<=[.!?])\s+', clean_out) if s.strip()]
                parts.append(sentences[0] if sentences else (out_nar[:120] + "..."))
            if nxt_nar and nxt_nar != out_nar:
                clean_nxt = _re.sub(r'"[^"]*"|“[^”]*”', '', nxt_nar).strip()
                nxt_sentences = [s.strip() for s in _re.split(r'(?<=[.!?])\s+', clean_nxt) if s.strip()]
                if nxt_sentences:
                    parts.append(nxt_sentences[0])
            combined = " ".join(parts).strip()
            if not combined:
                combined = f"{out_nar} {nxt_nar}".strip() if nxt_nar and nxt_nar != out_nar else out_nar
                if len(combined) > 160:
                    combined = combined[:157] + "..."
        return f"[{char_n} -> {lbl} ({tier_s})]: {combined}{wit_str}".strip()
    return _sanitize_history_header_token(str(item), max_len=200, fallback="")


def _history_text(
    history: list,
    session_id: int | None = None,
    query_context: str = "",
    budget=None,
    present_npcs: list[str] | None = None,
    current_location: str = "",
    active_quest_ids: list[str] | None = None,
    epistemic_matrix: dict | None = None,
    session: dict | None = None,
) -> str:
    """Build the hierarchical RECENT HISTORY prompt block.

    Tier 2 (top): Past-arc chapter digest bullets — permanent events from
                   earlier arcs, summarised by the deterministic digest pipeline.
                   Uses 2-signal entity/location/quest + FTS5 recall.
    Tier 1 (mid): Last RAW_HISTORY_LIMIT raw turns verbatim.
    Active commitments (bottom): Outstanding promises / pacts / debts / secrets.
    """
    from mechanics.system.memory.digest import RAW_HISTORY_LIMIT
    sections: list[str] = []
    sess_row: dict | None = session if isinstance(session, dict) else None

    if session_id is not None and (present_npcs is None or not current_location):
        if sess_row is None:
            try:
                sess_row = db.get_session_meta(int(session_id))
            except Exception:
                sess_row = None
        if isinstance(sess_row, dict):
            if present_npcs is None:
                raw_curr = sess_row.get("current_npcs") or sess_row.get("npcs") or []
                norm_present: list[str] = []
                for n in (raw_curr if isinstance(raw_curr, (list, tuple)) else ()):
                    if isinstance(n, dict):
                        lbl_n = str(n.get("name") or n.get("person_key") or n.get("npc_id") or "").strip()
                        if lbl_n:
                            norm_present.append(lbl_n)
                    elif isinstance(n, str) and n.strip():
                        norm_present.append(n.strip())
                present_npcs = norm_present
            if not current_location:
                current_location = str(sess_row.get("current_location") or "")

    if present_npcs:
        coerced_present: list[str] = []
        for pn in present_npcs:
            if isinstance(pn, dict):
                lbl_pn = str(pn.get("name") or pn.get("person_key") or pn.get("npc_id") or "").strip()
                if lbl_pn:
                    coerced_present.append(lbl_pn)
            elif str(pn or "").strip():
                coerced_present.append(str(pn).strip())
        present_npcs = coerced_present

    # ---------- Tier 2: Chapter Digest ----------
    if session_id is not None:
        try:
            digest_block = db.format_digest_prompt_block(
                session_id,
                query_context=query_context,
                max_recent=6,
                max_relevant=6,
                present_npcs=present_npcs,
                current_location=current_location,
                active_quest_ids=active_quest_ids,
            )
            if digest_block:
                if budget:
                    digest_block = budget.trim(digest_block, "digest")
                # Prepend a standing perspective caveat so the LLM knows digest events are not universal knowledge
                digest_with_caveat = (
                    "[DIGEST PERSPECTIVE NOTE: Events below are archived history. "
                    "NPCs who were NOT physically present when those events occurred have NO knowledge of them "
                    "unless explicitly told. Apply the same witness-awareness rules as to recent history.]\n"
                    + digest_block
                )
                sections.append(digest_with_caveat)
        except Exception:
            pass

    # ---------- Tier 1: Raw recent turns ----------
    def _format_hist_item(item, is_latest: bool = True) -> str:
        return _format_history_prompt_entry(item, is_latest=is_latest)

    from mechanics.combat.simulation_room import is_session_in_combat_sim as _is_in_sim_ctx
    from mechanics.intimacy.desire_room import is_session_in_desire_room as _is_in_desire_ctx
    _hide_sim_history = not _is_in_sim_ctx(sess_row)
    _hide_desire_history = not _is_in_desire_ctx(sess_row)
    if (_hide_sim_history or _hide_desire_history) and history:
        history = [
            _h for _h in history
            if not (isinstance(_h, dict) and ((_hide_sim_history and _h.get("is_combat_sim")) or (_hide_desire_history and _h.get("is_desire_room"))))
        ]

    displayed_entries: list[Any] = []
    if budget:
        # Dynamic Token Budgeting - Sliding Window
        max_hist_chars = budget.chars_for("history")
        recent = []
        current_len = 0
        if history:
            for idx, h in enumerate(reversed(history)):
                if not h:
                    continue
                is_latest = (idx == 0)
                formatted = _format_hist_item(h, is_latest=is_latest)
                if not formatted:
                    continue
                line = f"- {game_engine.sanitize_comparative_cliches(formatted)}"
                if current_len + len(line) > max_hist_chars and recent:
                    break
                recent.append(line)
                displayed_entries.append(h)
                current_len += len(line)
            recent.reverse()
            displayed_entries.reverse()
    else:
        if history:
            valid_history = [h for h in history if h]
            sliced = valid_history[-RAW_HISTORY_LIMIT:]
            displayed_entries = list(sliced)
            total_items = len(sliced)
            recent = [
                f"- {game_engine.sanitize_comparative_cliches(formatted)}"
                for idx, h in enumerate(sliced)
                for formatted in [_format_hist_item(h, is_latest=(idx == total_items - 1))]
                if formatted
            ]
        else:
            recent = []

    if recent:
        tier1_lines = "\n".join(recent)
        if budget:
            tier1_lines = budget.trim_keep_tail(tier1_lines, "history")
        if present_npcs and displayed_entries:
            cur_loc_norm = str(current_location or "").strip().lower()
            ep_mat: dict[str, Any] = {}
            if epistemic_matrix is not None:
                ep_mat = epistemic_matrix or {}
            elif session_id is not None:
                try:
                    ep_mat = db.preload_epistemic_matrix(int(session_id)) or {}
                except Exception:
                    ep_mat = {}
            present_norm = [
                (str(pn).strip(), str(pn).strip().lower(), str(pn).strip().lower().replace(" ", "_"))
                for pn in present_npcs
                if str(pn or "").strip()
            ]
            unwitnessed_names: list[str] = []
            for _pdisp, _plow, _pkey in present_norm:
                saw_offscreen_turn = False
                for _he in displayed_entries:
                    if not isinstance(_he, dict):
                        continue
                    _h_loc = str(_he.get("location") or _he.get("location_name") or "").strip().lower()
                    _h_wit = _he.get("witnessed_by")
                    if isinstance(_h_wit, str) and _h_wit.strip():
                        try:
                            _parsed_wit = json.loads(_h_wit)
                            _h_wit = _parsed_wit if isinstance(_parsed_wit, list) else ([_parsed_wit] if _parsed_wit else [])
                        except Exception:
                            _h_wit = [_h_wit.strip()]
                    _h_npcs_raw = _he.get("witnesses") or _h_wit or _he.get("npcs_present") or _he.get("npcs") or []
                    _h_npcs = {
                        str(x.get("name") if isinstance(x, dict) else x).strip().lower()
                        for x in (_h_npcs_raw if isinstance(_h_npcs_raw, (list, tuple, set)) else ())
                        if x
                    } | {
                        str(x.get("person_key") or x.get("npc_id") or "").strip().lower()
                        for x in (_h_npcs_raw if isinstance(_h_npcs_raw, (list, tuple, set)) else ())
                        if isinstance(x, dict)
                    }
                    if (
                        (_h_loc and cur_loc_norm and _h_loc != cur_loc_norm)
                        or (_h_npcs and _plow not in _h_npcs and _pkey not in _h_npcs)
                        or ("witnessed_by" in _he and not _h_npcs)
                    ):
                        saw_offscreen_turn = True
                        break
                if not saw_offscreen_turn and ep_mat:
                    _facts_map = ep_mat.get("facts_by_key") or {}
                    _by_fact = ep_mat.get("by_fact") or {}
                    for _fkey, _fobj in _facts_map.items():
                        if not isinstance(_fobj, dict):
                            continue
                        if str(_fobj.get("status") or "active") in ("decayed", "resolved", "exposed_public"):
                            continue
                        _holders_map = _by_fact.get(_fkey) or {}
                        _knows_pkey = (
                            isinstance(_holders_map.get(_pkey), dict)
                            and str(_holders_map[_pkey].get("containment_state") or "active") not in ("wiped", "decayed")
                        )
                        _knows_plow = (
                            isinstance(_holders_map.get(_plow), dict)
                            and str(_holders_map[_plow].get("containment_state") or "active") not in ("wiped", "decayed")
                        )
                        if not (_knows_pkey or _knows_plow):
                            saw_offscreen_turn = True
                            break
                if saw_offscreen_turn:
                    unwitnessed_names.append(_pdisp)
            if unwitnessed_names:
                tier1_lines += (
                    f"\n[EPISTEMIC GUARD — UNWITNESSED BY: {', '.join(unwitnessed_names)}] "
                    "Off-screen turns above occurred out of their sight; never reveal or imply they witnessed them unless listed in their known facts."
                )
        if sections:
            sections.append("[RECENT TURNS (last session moments)]:\n" + tier1_lines)
        else:
            sections.append(tier1_lines)
    else:
        sections.append("(This is the beginning of the adventure.)")

    # ---------- Commitments Block ----------
    if session_id is not None and (not budget or budget.chars_for("commitments") > 0):
        try:
            active_commits = db.get_active_commitments(session_id, limit=8)
            if active_commits:
                c_lines = []
                for c in active_commits:
                    c_meta = c.get("metadata") if isinstance(c.get("metadata"), dict) else {}
                    if not c_meta and isinstance(c.get("metadata_json"), str) and c["metadata_json"].strip():
                        try:
                            _parsed_cm = json.loads(c["metadata_json"])
                            if isinstance(_parsed_cm, dict):
                                c_meta = _parsed_cm
                        except Exception:
                            c_meta = {}
                    is_conf = bool(c.get("is_confidential") or c_meta.get("is_confidential"))
                    if is_conf and present_npcs:
                        allowed_actors = {"player", "you", "party", ""}
                        for _ak in (c.get("source_entity"), c.get("target_entity")):
                            if _ak:
                                _akl = str(_ak).strip().lower()
                                allowed_actors.add(_akl)
                                allowed_actors.add(_akl.replace(" ", "_"))
                                allowed_actors.add(_akl.replace("_", " "))
                        raw_parts = c.get("participants") or c_meta.get("participants") or ()
                        if not raw_parts and isinstance(c.get("participants_json"), str) and c["participants_json"].strip():
                            try:
                                _parsed_pj = json.loads(c["participants_json"])
                                if isinstance(_parsed_pj, (list, tuple)):
                                    raw_parts = _parsed_pj
                            except Exception:
                                raw_parts = ()
                        for _pk in raw_parts:
                            if isinstance(_pk, dict):
                                for _pf in (_pk.get("npc_id"), _pk.get("person_key"), _pk.get("name")):
                                    if _pf:
                                        _pkl = str(_pf).strip().lower()
                                        allowed_actors.add(_pkl)
                                        allowed_actors.add(_pkl.replace(" ", "_"))
                                        allowed_actors.add(_pkl.replace("_", " "))
                            elif _pk:
                                _pkl = str(_pk).strip().lower()
                                allowed_actors.add(_pkl)
                                allowed_actors.add(_pkl.replace(" ", "_"))
                                allowed_actors.add(_pkl.replace("_", " "))
                        outsider_present = any(
                            str(_pn or "").strip().lower() not in allowed_actors
                            and str(_pn or "").strip().lower().replace(" ", "_") not in allowed_actors
                            for _pn in present_npcs
                            if str(_pn or "").strip()
                        )
                        if outsider_present:
                            continue
                    src = c.get("source_entity", "player")
                    tgt = c.get("target_entity", "")
                    ctype = c.get("commitment_type", "promise").upper()
                    desc = c.get("description", "")
                    tgt_str = f" → {tgt}" if tgt else ""
                    c_lines.append(f"• [{ctype}] {src}{tgt_str}: {desc}")
                try:
                    from mechanics.system.commitments_engine import format_commitment_calendar_cues

                    _c_sess = (
                        sess_row
                        if isinstance(sess_row, dict)
                        else (db.get_session_meta(int(session_id)) if session_id is not None else None)
                    )
                    _c_day = int((_c_sess or {}).get("current_day") or 1)
                    _c_min = int(480 if (_c_sess or {}).get("current_minute") is None else (_c_sess or {}).get("current_minute"))
                    _cal_cues = format_commitment_calendar_cues(int(session_id), active_commits, _c_day, _c_min)
                    for _cc_line in _cal_cues:
                        c_lines.append(f"• [CALENDAR NOTE]: {_cc_line}")
                except (NameError, UnboundLocalError, ImportError):
                    raise
                except Exception:
                    pass
                commits_body = "\n".join(c_lines)
                if budget:
                    commits_body = budget.trim(commits_body, "commitments")
                if commits_body:
                    sections.append("[ACTIVE COMMITMENTS & PROMISES]:\n" + commits_body)
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            pass

    return "\n\n".join(sections)

def get_active_enemies(data: dict) -> list[dict]:
    """Returns active hostile entities from nearby_enemies, parsing JSON and filtering defeated enemies (hp <= 0)."""
    if not data or not isinstance(data, dict):
        return []
    enemies = data.get("nearby_enemies") or data.get("nearby_enemies_json") or []
    if isinstance(enemies, str):
        try:
            enemies = json.loads(enemies)
        except Exception:
            enemies = [enemies] if enemies.strip() and enemies.strip() not in ("[]", "none", "null") else []
    if not isinstance(enemies, list):
        return []
    res = []
    for e in enemies:
        if isinstance(e, dict):
            hp = e.get("hp")
            if hp is not None:
                try:
                    if int(hp) <= 0:
                        continue
                except (ValueError, TypeError):
                    pass
            res.append(e)
        elif isinstance(e, str) and e.strip() and e.strip().lower() not in ("none", "null", "[]"):
            res.append({"name": e.strip()})
    return res

def _load_known_world(
    session_id: int,
    *,
    seed_factions: bool = True,
    session: dict | None = None,
) -> dict:
    """Single fetch of everything the KNOWN WORLD builders need.

    Returned bundle is shared by `_world_canon_text`, `_scene_context_text` and
    `_quest_board_parts` so one turn only hits the lorebook/contacts/factions
    tables once.
    """
    world_data = db.get_known_world_data(session_id)
    if session is None:
        session = db.get_session(session_id)
    scen_key = session.get("scenario", "fantasy") if session else "fantasy"
    factions = world_data.get("factions") or []
    if seed_factions and not factions and scenario_data.is_mechanic_enabled(scen_key, "faction_reputation"):
        from mechanics.social.factions.factions_engine import ensure_session_factions_seeded
        factions = ensure_session_factions_seeded(session_id, scen_key) or []
    return {
        "lore": world_data["lore"],
        "contacts": world_data["contacts"],
        "factions": factions,
        "session": session,
        "scen_key": scen_key,
        "party_npcs": db.get_session_party_npcs(session_id),
    }


def _by_name(entries: list) -> list:
    """Deterministic alphabetical ordering (byte-stable across turns and processes)."""
    return sorted(
        (e for e in (entries or []) if isinstance(e, dict) and str(e.get("name") or "").strip()),
        key=lambda e: (str(e.get("name")).strip().lower(), str(e.get("name")).strip()),
    )


def _world_canon_text(session_id: int, world: dict | None = None,
                      max_places: int = 12, max_factions: int = 10) -> str:
    """Slow-changing world facts for the cached Z1b prompt zone.

    CACHE CONTRACT: the output must NOT depend on the current location, present
    NPCs, history, clock, vitals or reputation scores. Everything is ordered
    alphabetically, so the bytes only change when the lorebook / faction roster
    itself changes (a new place discovered, a faction leader replaced, ...).
    """
    world = world or _load_known_world(session_id)
    lore, contacts, factions = world["lore"], world["contacts"], world["factions"]
    scen_key = world["scen_key"]
    lines: list[str] = []

    # World Forge macro-tension (1 concise line - set at adventure start by venues/world_forge_seeder.py)
    macro_entry = next(
        (e for e in (lore.get("world_lore") or []) if e.get("name") == "_macro_world_state"),
        None
    )
    if not macro_entry and "world_lore" not in lore:
        # Also check via direct DB query in case lore batch doesn't include world_lore type
        try:
            macro_entry = db.get_lorebook_entity(session_id, "_macro_world_state")
        except Exception:
            macro_entry = None
    if macro_entry and macro_entry.get("description"):
        lines.append(f"MACRO WORLD TENSION: {macro_entry['description']}")

    places = _by_name(lore.get("place"))
    if places:
        lines.append("Known places: " + "; ".join(
            f"{p['name']} ({p['description']})" if p.get("description") else p["name"]
            for p in places[:max_places]))

    lore_factions = _by_name(lore.get("faction"))
    if lore_factions:
        lines.append("Known factions: " + "; ".join(
            f"{f['name']} [{f.get('disposition') or 'neutral'}]" for f in lore_factions[:max_factions]))

    if lore.get("person") or contacts:
        lines.append(
            "NPC CANON RULE: You MUST strictly depict known characters with their exact stated Gender, Pronouns, Race, "
            "Appearance, and Status. Male characters (he/him) must NEVER be addressed or referred to with feminine pronouns (she/her) "
            "or singular neutral pronouns (they/them/their/themselves) and must NEVER be described as female. Female characters (she/her) "
            "must NEVER be referred to with masculine pronouns (he/him) or singular neutral pronouns (they/them/their/themselves). "
            "Always refer to male characters as he/him/his exclusively and female characters as she/her/hers exclusively. "
            "Human characters have human ears and human features with NO animal traits. "
            "Beastfolk characters with dyed hair have natural biological fur/coat; their hair styling is dyed. "
            "If an NPC is DECEASED, they must NOT appear alive."
        )

    if world.get("party_npcs"):
        lines.append("COMPANION CANON: The party companions listed in the current scene travel everywhere with the player and fight alongside them. Include their distinct spoken dialogue, banter, and reactions.")

    if scenario_data.is_mechanic_enabled(scen_key, "faction_reputation") and factions:
        # Roster only (leaders / officers / rivals); live reputation goes in the scene zone.
        fac_block = format_llm_faction_context(_by_name(factions), max_items=max_factions, include_standing=False)
        if fac_block:
            lines.append(fac_block)
            if any(f.get("leadership_roster") for f in factions):
                lines.append(
                    "CANONICAL FACTION ROSTER DIRECTIVE: Each faction's Leader and Officers listed above are the "
                    "established canonical holders of those titles. When narrating or introducing a faction's "
                    "President, Vice-President, Leader, or Officer, ALWAYS cast the canonical character listed "
                    "for that role rather than inventing a new name for an occupied position."
                )
        aff_chance = int(get_npc_affiliation_chance(scen_key) * 100)
        lines.append(
            f"NPC FACTION AFFILIATION HINT: When generating new NPCs, ~{aff_chance}% should belong to "
            f"one of the known factions. Include their faction membership as part of their character description."
        )

    return "\n".join(lines)


def _scene_context_text(session_id: int, current_location: str,
                        current_npcs: list = None, max_items: int = 4, history_text: str = "",
                        world: dict | None = None, session: dict | None = None,
                        *, ensure_locations_seeded: bool = True) -> str:
    """Per-turn, scene-relevant slice of KNOWN WORLD (volatile Z2 prompt zone).

    Everything that depends on where the party is, who is present, recent
    history, affinity or reputation lives here.
    """
    if not isinstance(max_items, int):
        max_items = 4
    world = world or _load_known_world(session_id)
    lore, contacts, factions = world["lore"], world["contacts"], world["factions"]
    session = session if isinstance(session, dict) else world["session"]
    scen_key = world["scen_key"]
    history_lower = (history_text or "").lower()

    if is_location_engine_enabled(scen_key):
        loc_header = format_llm_location_context(
            session_id,
            current_location,
            scen_key,
            present_npcs=current_npcs,
            ensure_seeded=ensure_locations_seeded,
        )
        lines = [loc_header]
    else:
        lines = [f"Current location: {current_location or '(not yet established)'}"]

    if lore["place"]:
        # Spatial grounding: only the known places that match the current location.
        # The full alphabetical place list lives in the cached WORLD CANON zone.
        loc_lower = (current_location or "").lower().strip()
        def _place_rank(p: dict) -> float:
            n = str(p.get("name", "")).lower()
            d = str(p.get("description", "")).lower()
            score = 0.0
            if loc_lower and (loc_lower in n or n in loc_lower):
                score += 2.0   # exact / contained match
            elif loc_lower and (loc_lower[:6] in n or loc_lower[:6] in d):
                score += 1.0   # partial proximity
            return score
        nearby = [p for p in sorted(lore["place"], key=_place_rank, reverse=True) if _place_rank(p) > 0][:2]
        if nearby:
            lines.append("Nearby known places: " + "; ".join(
                f"{p['name']} ({p['description']})" if p.get("description") else p["name"]
                for p in nearby))

    contacts_by_name: dict = {}
    school_dir: dict = {}
    _h_present_npcs: list = list(current_npcs or [])
    _loaded_lead_char: dict | None = None
    if lore["person"] or contacts or current_npcs:
        scene_npc_names = {e.get("name", "").lower().strip() for e in (current_npcs or []) if isinstance(e, dict)}

        contacts_by_name = {c.get("name", "").lower().strip(): c for c in (contacts or []) if isinstance(c, dict) and c.get("name")}
        bound_ctx = (world.get("_ctx") if isinstance(world, dict) else None) or (session.get("_ctx") if isinstance(session, dict) else None)
        if bound_ctx is not None and hasattr(bound_ctx, "school_directory_map"):
            school_dir = bound_ctx.school_directory_map
        else:
            try:
                school_dir = db.get_school_directory_batch(session_id)
            except Exception:
                school_dir = {}

        combined_persons = []
        seen_names = set()

        for p in (lore["person"] or []):
            p_name = p.get("name", "").strip()
            if not p_name:
                continue
            p_key = p_name.lower()
            seen_names.add(p_key)
            c_data = contacts_by_name.get(p_key, {})
            sd_data = school_dir.get(p_key, {})
            p_copy = dict(p)
            if not p_copy.get("gender"):
                p_copy["gender"] = c_data.get("gender") or sd_data.get("gender") or ""
            if not p_copy.get("race"):
                p_copy["race"] = c_data.get("race") or sd_data.get("race") or ""
            if c_data.get("appearance"):
                p_copy["appearance"] = c_data["appearance"]
            if c_data.get("unlocked_traits"):
                p_copy["traits"] = c_data["unlocked_traits"]
            combined_persons.append(p_copy)

        for c in (contacts or []):
            c_name = c.get("name", "").strip()
            if c_name and c_name.lower() not in seen_names:
                seen_names.add(c_name.lower())
                sd_data = school_dir.get(c_name.lower(), {})
                combined_persons.append({
                    "name": c_name,
                    "gender": c.get("gender") or sd_data.get("gender") or "",
                    "race": c.get("race") or sd_data.get("race") or "",
                    "disposition": "friendly",
                    "appearance": c.get("appearance", {}),
                    "mannerisms": (c.get("basic_info") or {}).get("mannerisms", ""),
                    "traits": c.get("unlocked_traits", []),
                    "basic_info": c.get("basic_info") or {},
                    "description": (c.get("basic_info") or {}).get("description", "") or sd_data.get("role") or ""
                })

        for e in (current_npcs or []):
            if isinstance(e, dict):
                e_name = e.get("name", "").strip()
                if e_name and e_name.lower() not in seen_names:
                    seen_names.add(e_name.lower())
                    c_data = contacts_by_name.get(e_name.lower(), {})
                    sd_data = school_dir.get(e_name.lower(), {})
                    combined_persons.append({
                        "name": e_name,
                        "gender": e.get("gender") or c_data.get("gender") or sd_data.get("gender") or "",
                        "race": e.get("race") or c_data.get("race") or sd_data.get("race") or "",
                        "disposition": e.get("disposition") or "neutral",
                        "appearance": e.get("appearance") or c_data.get("appearance", {}),
                        "mannerisms": e.get("mannerisms") or (c_data.get("basic_info") or {}).get("mannerisms", ""),
                        "traits": e.get("traits") or c_data.get("unlocked_traits", []),
                        "basic_info": e.get("basic_info") or c_data.get("basic_info") or {},
                        "description": e.get("description") or (c_data.get("basic_info") or {}).get("description", "") or sd_data.get("role") or ""
                    })

        _live_npc_by_low = {
            str(e.get("name") or "").strip().lower(): e
            for e in (current_npcs or [])
            if isinstance(e, dict) and str(e.get("name") or "").strip()
        }
        present_persons = [p for p in combined_persons if p.get("name", "").lower().strip() in scene_npc_names]
        for _pp in present_persons:
            _live_src = _live_npc_by_low.get(str(_pp.get("name") or "").strip().lower())
            if isinstance(_live_src, dict):
                for _lk in ("activity_key", "activity_tag", "micro_blocking", "person_key", "npc_id", "age_group", "role", "grade", "social_role_type", "race", "species", "gender"):
                    if _live_src.get(_lk) and not _pp.get(_lk):
                        _pp[_lk] = _live_src[_lk]
                if isinstance(_live_src.get("basic_info"), dict):
                    _pp_bi = _pp.setdefault("basic_info", {}) if isinstance(_pp.get("basic_info"), dict) else {}
                    if isinstance(_pp_bi, dict):
                        for _bk, _bv in _live_src["basic_info"].items():
                            if _bv not in (None, "", "None", "Unknown", [], {}) and not _pp_bi.get(_bk):
                                _pp_bi[_bk] = _bv
                        _pp["basic_info"] = _pp_bi
                if _live_src.get("activity_tag"):
                    _pp["activity_tag"] = _live_src["activity_tag"]
                if _live_src.get("telltale_revealed"):
                    _pp["telltale_revealed"] = True
                    if _live_src.get("visible_tell_text"):
                        _pp["visible_tell_text"] = _live_src["visible_tell_text"]
        absent_persons = [p for p in combined_persons if p.get("name", "").lower().strip() not in scene_npc_names]

        present_names_for_mem = [p["name"] for p in present_persons if p.get("name")]
        if bound_ctx is not None and hasattr(bound_ctx, "npc_memories_by_name"):
            batched_npc_memories = bound_ctx.npc_memories_by_name(present_names_for_mem, per_npc_limit=5)
        else:
            batched_npc_memories = db.get_npc_memories_batch(session_id, present_names_for_mem, per_npc_limit=5)

        # 1. Characters physically present: Spotlight Full Dossiers vs ~20-token Bystander Micro-Cards
        present_entries = []
        bystander_micro_cards = []
        active_dp_lows: set[str] = set()
        if isinstance(session, dict):
            if session.get("dialogue_partner"):
                active_dp_lows.add(str(session["dialogue_partner"]).strip().lower())
            for dp_x in (session.get("dialogue_partners") or ()):
                if dp_x:
                    active_dp_lows.add(str(dp_x).strip().lower())
        party_nm_lows = {
            str(pn.get("name") or "").strip().lower()
            for pn in (world.get("party_npcs") or [])
            if isinstance(pn, dict) and pn.get("name")
        }

        _ctx_standing_cache: dict[str, Any] = {}

        def _get_ctx_standing(src_ent: dict) -> Any:
            s_key = str(src_ent.get("name") or "").strip().lower()
            if s_key and s_key in _ctx_standing_cache:
                return _ctx_standing_cache[s_key]
            from mechanics.social.factions.hierarchy import resolve_social_standing
            st = resolve_social_standing(src_ent, factions=factions, scenario=scen_key, location=current_location)
            if s_key:
                _ctx_standing_cache[s_key] = st
            return st

        def _is_spotlight_person(p_ent: dict, c_rec: dict, live_rec: dict | None) -> bool:
            p_nm_l = str(p_ent.get("name") or "").strip().lower()
            if c_rec or p_nm_l in party_nm_lows or p_nm_l in active_dp_lows:
                return True
            src = live_rec if isinstance(live_rec, dict) else p_ent
            if src.get("is_sovereign") or src.get("is_royal_heir") or p_ent.get("is_sovereign") or p_ent.get("is_royal_heir"):
                return True
            try:
                if _get_ctx_standing(src).authority_tier >= 4:
                    return True
            except Exception:
                pass
            if src.get("presence_tier") in (1, 2, 3) or src.get("stage_role") == "active_partner":
                return True
            if src.get("is_unique_proprietor") or src.get("quest_pinned") or src.get("is_quest_target"):
                return True
            if src.get("met_in_person") or int(src.get("affinity_score") or src.get("affinity") or 0) != 0:
                return True
            if str(p_ent.get("disposition") or src.get("disposition") or "").lower() == "hostile" or src.get("is_hostile"):
                return True
            if src.get("hp") is not None:
                return True
            origin_l = str(src.get("origin") or p_ent.get("origin") or "").strip().lower()
            tier_l = str(src.get("tier_status") or p_ent.get("tier_status") or "").strip().lower()
            if tier_l == "seeded" or origin_l in ("roaming_citizen", "district_merchant", "civic_staff", "campus_seed", "roaming_merchant"):
                return False
            return True

        _h_present_npcs = list(present_persons) if present_persons else list(current_npcs or [])
        for p in present_persons:
            p_name_low = str(p.get("name") or "").lower().strip()
            c_data_chk = contacts_by_name.get(p_name_low, {})
            live_src_chk = _live_npc_by_low.get(p_name_low)
            if not _is_spotlight_person(p, c_data_chk, live_src_chk):
                src_b = live_src_chk if isinstance(live_src_chk, dict) else p
                role_s = str(src_b.get("role") or (src_b.get("basic_info") or {}).get("role") or "Resident").strip()
                gen_s = str(p.get("gender") or src_b.get("gender") or "").strip().lower()
                if any(kw in gen_s for kw in ("male", "man", "boy")) and "female" not in gen_s:
                    gen_explicit = "Male (he/him)"
                elif any(kw in gen_s for kw in ("female", "woman", "girl")):
                    gen_explicit = "Female (she/her)"
                elif any(kw in gen_s for kw in ("non-binary", "enby", "neutral")):
                    gen_explicit = "Non-binary (they/them)"
                else:
                    gen_explicit = gen_s.title() if gen_s else "Unspecified"
                b_age = _resolve_scene_npc_age_group(p, c_data_chk, live_src_chk, scen_key)
                b_age_lbl = _format_age_group_label(b_age)
                race_raw_s = p.get("race") or src_b.get("race") or "Human"
                race_s = format_race_display(race_raw_s)
                app_s = p.get("appearance") or src_b.get("appearance") or {}
                cue_parts = []
                if isinstance(app_s, dict):
                    if is_beast_race(race_raw_s):
                        coat_b = str(app_s.get("coat_color") or app_s.get("fur_color") or "").strip()
                        feat_b = str(app_s.get("distinctive_features") or "").strip()
                        if coat_b and coat_b.lower() not in ("none", "unknown", "n/a"):
                            cue_parts.append(coat_b)
                        if feat_b and feat_b.lower() not in ("none", "unknown", "n/a"):
                            cue_parts.append(feat_b)
                    hair_b = str(app_s.get("hair") or app_s.get("hair_color") or "").strip()
                    if hair_b and hair_b.lower() not in ("none", "unknown"):
                        cue_parts.append(hair_b)
                    eye_b = str(app_s.get("eye_color") or app_s.get("eyes") or "").strip()
                    if eye_b and eye_b.lower() not in ("none", "unknown", "n/a"):
                        eye_fmt = eye_b.replace("_", " ").strip()
                        if "eye" not in eye_fmt.lower():
                            eye_fmt = f"{eye_fmt} eyes"
                        cue_parts.append(eye_fmt)
                    outfit_b = str(app_s.get("outfit_style") or "").strip()
                    if outfit_b and outfit_b.lower() not in ("none", "unknown"):
                        cue_parts.append(outfit_b)
                cue_s = ", ".join(cue_parts)[:128] if cue_parts else "everyday attire"
                act_s = str(src_b.get("activity_tag") or p.get("activity_tag") or "").strip()
                tell_s = ""
                if src_b.get("telltale_revealed") and src_b.get("visible_tell_text"):
                    tell_s = f" | Tell: {str(src_b['visible_tell_text']).strip()}"
                elif (src_b.get("basic_info") or {}).get("hidden_secret_revealed") and (src_b.get("basic_info") or {}).get("hidden_secret"):
                    tell_s = f" | Secret: {str((src_b.get('basic_info') or {})['hidden_secret'])[:60]}"
                rank_tag_s = ""
                try:
                    _b_st = _get_ctx_standing(src_b)
                    if _b_st.authority_tier in (2, 3) and not _b_st.is_incognito:
                        _rt = (_b_st.title or _b_st.domain.replace("_", " ").title())[:18].strip()
                        rank_tag_s = f" [T{_b_st.authority_tier} {_rt}]"
                except Exception:
                    rank_tag_s = ""
                b_mb = src_b.get("micro_blocking") if isinstance(src_b.get("micro_blocking"), dict) else None
                if not b_mb and isinstance(p.get("micro_blocking"), dict):
                    b_mb = p["micro_blocking"]
                if not b_mb and isinstance(session, dict) and isinstance(session.get("scene_stage_state"), dict):
                    _st_b = session["scene_stage_state"].get(str(p.get("name") or "").strip().lower())
                    if isinstance(_st_b, dict) and isinstance(_st_b.get("micro_blocking"), dict):
                        b_mb = _st_b["micro_blocking"]
                anchor_b = str((b_mb or {}).get("anchor_prop_name") or "").strip()
                anchor_part = f" | At: {anchor_b}" if anchor_b else ""
                act_part = f" | Doing: {act_s}" if act_s else ""
                age_part = f"{b_age_lbl}, " if b_age_lbl else ""
                from game_engine.text.keywords import format_species_anatomy_guardrail
                guard_b = format_species_anatomy_guardrail(race_raw_s, desc=str(src_b.get("description") or ""))
                race_disp_s = f"{race_s} [{guard_b}]" if guard_b else race_s
                child_tag_s = " [Child — strictly platonic]" if b_age == "child" else ""
                bystander_micro_cards.append(f"- {p['name']} ({role_s}; {gen_explicit}, {age_part}{race_disp_s}, {cue_s}{anchor_part}{act_part}{tell_s}){rank_tag_s}{child_tag_s}")
                continue

            raw_gen = str(p.get("gender") or "").strip().lower()
            if not raw_gen:
                c_data = contacts_by_name.get(p.get("name", "").lower().strip(), {})
                sd_data = school_dir.get(p.get("name", "").lower().strip(), {})
                raw_gen = str(c_data.get("gender") or sd_data.get("gender") or (p.get("appearance") or {}).get("gender") or "").strip().lower()

            gender_tag = ""
            if raw_gen:
                if any(kw in raw_gen for kw in ("male", "man", "boy")) and "female" not in raw_gen:
                    gender_tag = "Gender: Male (he/him) | "
                elif any(kw in raw_gen for kw in ("female", "woman", "girl")):
                    gender_tag = "Gender: Female (she/her) | "
                elif any(kw in raw_gen for kw in ("non-binary", "enby", "neutral")):
                    gender_tag = "Gender: Non-binary (they/them) | "
                else:
                    gender_tag = f"Gender: {raw_gen.title()} | "

            details = []
            if p.get("appearance"):
                app_str = format_persona_summary(p["appearance"], scen_key=scen_key, mannerisms=p.get("mannerisms"), traits=p.get("traits"), revealed_flags=p["appearance"], gender=raw_gen, include_intimate=False)
                if app_str:
                    details.append("Appearance: " + app_str)
            elif p.get("mannerisms"):
                details.append("Mannerisms: " + str(p["mannerisms"]))
            if p.get("traits") and isinstance(p["traits"], list):
                clean_traits = [str(t.get("name") or t.get("trait") or t) if isinstance(t, dict) else str(t) for t in p["traits"] if t]
                if clean_traits:
                    details.append("Traits: " + ", ".join(clean_traits))
            if p.get("description"):
                details.append(p["description"])
            p_name_low = str(p.get("name") or "").lower().strip()
            p_first_low = (p_name_low.split() or [""])[0]
            mb = p.get("micro_blocking")
            if not mb and isinstance(session, dict):
                st_map = session.get("scene_stage_state", {})
                st_ent = st_map.get(p_name_low) or (st_map.get(p_first_low) if len(p_first_low) >= 3 else None)
                if isinstance(st_ent, dict) and st_ent.get("micro_blocking"):
                    mb = st_ent["micro_blocking"]

            if mb and isinstance(mb, dict) and mb.get("spot_and_posture"):
                spot = str(mb.get("spot_and_posture", "")).strip()
                prop = str(mb.get("active_prop", "")).strip()
                if spot and prop:
                    act_desc = f"{spot} with {prop}"
                elif spot:
                    act_desc = spot
                else:
                    act_desc = ""
            else:
                from mechanics.characters.persona.actor_card import derive_scene_activity
                curr_m = session.get("current_minute", 480) if isinstance(session, dict) else 480
                act_desc = derive_scene_activity(p, location=current_location, current_minute=curr_m, scen_key=scen_key)

            if act_desc:
                details.append("Activity: " + act_desc)
            _act_tag = str(p.get("activity_tag") or "").strip() if isinstance(p, dict) else ""
            if _act_tag and _act_tag != str(act_desc or "").strip():
                details.append("Doing: " + _act_tag)
            if isinstance(p, dict) and p.get("telltale_revealed") and p.get("visible_tell_text"):
                details.append("Visible Tell: " + str(p.get("visible_tell_text") or "").strip())
            c_data_present = contacts_by_name.get(p_name_low, {})
            p_bi = (c_data_present.get("basic_info") if isinstance(c_data_present, dict) else None) or p.get("basic_info") or {}
            if not isinstance(p_bi, dict):
                p_bi = {}
            race_raw = p.get('race') or (c_data_present.get("race") if isinstance(c_data_present, dict) else "") or ""
            race_low_present = str(race_raw).strip().lower()
            if race_low_present == "kitsune:myobu_fox":
                details.append(
                    "Form: Quadruped multi-tailed Myōbu Spirit Fox wreathed in foxfire; speaks clearly in an ethereal spirit-voice, wears no human garments, and remains non-romantic until shifted into humanoid guise"
                )
            elif race_low_present in ("ghoul:canid", "ghoul_canid"):
                canid_sp_label = str(p_bi.get("canid_species") or "striped_hyena").replace("_", " ")
                details.append(
                    f"Form: Quadruped nocturnal Al-Ghūl spirit-canid ({canid_sp_label}) wearing only a pack collar and zero human garments; speaks in a low raspy spirit-voice and remains strictly non-romantic until shifted into humanoid guise"
                )
            elif race_low_present in ("ghoul:humanoid", "ghoul"):
                details.append(
                    "Form & Romance Guardrail: Pale near-human Al-Ghūl with subtle elongated canines, unaffected by daylight, wearing dark-tailored modern attire; keep any romance cleanly dark gothic-vampiric (velvet shadows, silver moonlight, cold night wind, intense devotion) with ZERO corpse, rotting flesh, cannibalism, or morgue-gore imagery"
                )
            elif race_raw:
                from game_engine.text.keywords import format_species_anatomy_guardrail
                spot_guard = format_species_anatomy_guardrail(race_raw, desc=str((p.get("appearance") or {}).get("distinctive_features") or p.get("description") or ""))
                if spot_guard:
                    details.append(f"Species & Anatomy Canon: {race_raw} [{spot_guard}]")
            if p_bi.get("secret_crush_on_pc") and str((c_data_present or {}).get("track") or "platonic").strip().lower() == "platonic":
                details.append(
                    "Demeanor Cue: Harbors a quiet, courtly secret attraction toward the player at first sight—shows warm stolen glances, gentle poise, and shy fascination without acting like an already-confessed lover"
                )
            if p_bi.get("predatory_fascination_on_pc") and str((c_data_present or {}).get("track") or "platonic").strip().lower() == "platonic":
                details.append(
                    "Demeanor Cue: Exhibits a darkly playful, predatory fascination and cool aristocratic curiosity toward the player from first sight—unbothered by the Ossuary Council's cold distrust, without acting like an already-confessed lover"
                )
            if p_bi.get("is_daytime_wanderer") or p_bi.get("is_ghoul_city_wanderer"):
                curr_mod_min = int(session.get("current_minute", 480) if isinstance(session, dict) else 480) % 1440
                loc_str_now = str(current_location or "")
                curr_nid_now = str(session.get("current_node_id") or "") if isinstance(session, dict) else ""
                from mechanics.world.locations.spirit_realm.folklore_spirit_realm import is_node_in_spirit_realm
                from mechanics.world.locations.spirit_realm.folklore_veil import VEILED_INNER_ROOM_IDS
                in_inner_enclave = bool(
                    (curr_nid_now and is_node_in_spirit_realm(session_id, curr_nid_now))
                    or curr_nid_now in (
                        set(VEILED_INNER_ROOM_IDS.get("kitsune", ()))
                        | set(VEILED_INNER_ROOM_IDS.get("bunian", ()))
                        | set(VEILED_INNER_ROOM_IDS.get("ghoul", ()))
                    )
                    or any(
                        tok in loc_str_now
                        for tok in (
                            "Hidden Kitsune Enclave",
                            "Hidden Bunian",
                            "Sato-no-Inari",
                            "Kampung Kayangan",
                            "Starlit Fox-Fire Lantern Plaza",
                            "Celestial Nine-Tail Sovereign Pavilion",
                            "Myōbu Spirit-Fire Curio",
                            "Root-Woven Leyline Fox-Fire Shrine",
                            "Laman Seri Cempaka",
                            "Istana Seri Kayangan",
                            "Pusaka Artisan Hall",
                            "Moonlit Cempaka",
                            "Pale Ossuary",
                            "Ashen Cypress",
                            "Ossuary Court",
                            "Heir's Obsidian",
                            "Formalin & Bone-Relic",
                            "Cold-Slab Embalming",
                            "Black-Velvet Wake",
                            "Ash-Pit Pack",
                            "Silent Columbarium",
                            "Cypress Mausoleum",
                            "Al-Ghūl",
                            "Majlis al-Gh",
                            "Dar al-Kafan",
                            "Al-Qabr",
                            "Al-Maqbara",
                            "Sunken Mausoleum",
                        )
                    )
                )
                _is_ghoul_wanderer = bool(
                    p_bi.get("is_ghoul_city_wanderer")
                    or race_low_present in ("ghoul:humanoid", "ghoul", "ghoul:canid", "ghoul_canid")
                )
                if (_is_ghoul_wanderer or 540 <= curr_mod_min < 1020) and not in_inner_enclave:
                    glamour_tell = str(p_bi.get("glamour_tell") or "a subtle otherworldly tell beneath polite traveller attire").strip()
                    details.append(f"Glamour Disguise: Wearing polite human traveller glamour in public save for a subtle tell ({glamour_tell})")
            s_age = _resolve_scene_npc_age_group(p, c_data_present, live_src_chk, scen_key)
            s_age_lbl = _format_age_group_label(s_age)
            if s_age == "child":
                details.append("Child — strictly platonic only")
            extra = (" (" + "; ".join(details) + ")") if details else ""
            age_tag = f"Age: {s_age_lbl} | " if s_age_lbl else ""
            race_tag = f"Race: {format_race_display(race_raw)} | " if race_raw else ""
            # Binary Stance (Hostile vs Non-Hostile) and Combat Reaction Matrix
            is_non_combat = scenario_data.has_tag(scen_key, "non_combat") or scenario_data.has_tag(scen_key, "high_school_drama") or scenario_data.has_tag(scen_key, "slice_of_life")
            disp_raw = str(p.get("disposition", "neutral")).lower()
            is_hostile = (not is_non_combat) and (disp_raw == "hostile" or p.get("is_hostile") is True)
            stance_tag = "Stance: Hostile" if is_hostile else "Stance: Non-Hostile"

            combat_tag = ""
            nearby_enemies = session.get("nearby_enemies", []) if session else []
            is_combat_active = (not is_non_combat) and bool(game_engine.get_active_enemies({"nearby_enemies": nearby_enemies}))
            if is_combat_active and not is_hostile:
                from mechanics.social.relationships.relationships_engine import is_martial_npc
                c_data = contacts_by_name.get(p.get("name", "").lower().strip(), {})
                affinity = c_data.get("relationship_score", 0) if c_data else 0
                is_martial = is_martial_npc(p, scen_key)
                if affinity >= 100:
                    combat_tag = " | Combat: Allied Defender"
                elif is_martial:
                    p_role = str(p.get("role") or p.get("description") or "").lower()
                    if any(w in p_role for w in ("guard", "knight", "soldier", "watch", "constable", "deputy", "paladin")):
                        combat_tag = " | Combat: Allied Defender"
                    else:
                        combat_tag = " | Combat: Cautious Observer"
                else:
                    combat_tag = " | Combat: Civilian Bystander"

            tag_inner = f"{gender_tag}{age_tag}{race_tag}{stance_tag}{combat_tag}"
            status = str(p.get("status", "active")).strip().lower()
            if status in ("deceased", "dead", "killed"):
                present_entries.append(f"{p['name']} [STATUS: DECEASED / DEAD - DO NOT RESURRECT OR INTRODUCE AS LIVING] [{tag_inner}]" + extra)
            elif status != "active":
                present_entries.append(f"{p['name']} [STATUS: {status.upper()}] [{tag_inner}]" + extra)
            else:
                present_entries.append(f"{p['name']} [{tag_inner}]" + extra)

            # Subsystem 2: Inject Entity-Centric Memory Graph if the NPC is present in the scene
            memories = batched_npc_memories.get(p["name"].strip().lower(), [])
            if memories:
                top_memories = sorted(memories[:5], key=lambda x: x.get('turn_index', 0))
                mem_lines = [f"• {m['memory_fact']}" for m in top_memories]
                if mem_lines:
                    present_entries.append(f"   ↳ [NPC MEMORY — What {p['name']} remembers about you]: " + " | ".join(mem_lines))

        if present_entries:
            lines.append("Characters physically in this room: " + "; ".join(present_entries))
        if bystander_micro_cards:
            lines.append("Nearby bystanders (compact micro-cards):\n" + "\n".join(bystander_micro_cards))

        # 2. Known contacts elsewhere in the world:
        # Only inject if explicitly referenced or inquired about in recent turn / action history (or at adventure start when history is empty)
        from mechanics.characters.rosters.population_seeder import is_population_seeding_supported
        absent_entries = []
        for p in absent_persons[:max(6, max_items)]:
            p_name = p.get("name", "")
            if not p_name:
                continue
            p_low = p_name.lower().strip()
            c_data = contacts_by_name.get(p_low, {})
            if not history_text and is_population_seeding_supported(scen_key):
                if not c_data and not p.get("met_in_person") and int(p.get("affinity_score") or 0) == 0:
                    continue
            if not history_text or p_low in history_lower or (len(p_low.split()) > 1 and p_low.split()[0] in history_lower):
                c_loc = c_data.get("location") or (c_data.get("basic_info") or {}).get("location") or ""
                loc_tag = f" [Stationed at: {c_loc} - NOT in this room]" if c_loc else " [Stationed elsewhere - NOT in this room]"
                role_desc = p.get("description") or (c_data.get("basic_info") or {}).get("role") or ""
                r_str = f" ({role_desc})" if role_desc else ""
                absent_entries.append(f"{p_name}{loc_tag}{r_str}")

        if absent_entries:
            header = "Notable figures & contacts in the world (Stationed elsewhere — NOT physically present in this room): " if not history_text else "Contacts elsewhere in the world referenced by player (Stationed elsewhere — NOT physically present in this room): "
            lines.append(header + "; ".join(absent_entries))

    if current_npcs:
        described_npcs = []
        for e in current_npcs:
            if isinstance(e, dict):
                e_copy = dict(e)
                if not e_copy.get("gender"):
                    e_name = (e_copy.get("name") or "").strip().lower()
                    c_d = contacts_by_name.get(e_name, {})
                    sd_d = school_dir.get(e_name, {})
                    e_copy["gender"] = c_d.get("gender") or sd_d.get("gender") or ""
                described_npcs.append(game_engine._describe_tracked_entity(e_copy, is_hostile=False))
            else:
                described_npcs.append(str(e))
        lines.append("NPCs currently present: " + "; ".join(described_npcs))
    else:
        lines.append("NPCs currently present: none")

    crowd_state_ctx = (session.get("crowd_state") if isinstance(session, dict) else None) or (world.get("crowd_state") if isinstance(world, dict) else None)
    if isinstance(crowd_state_ctx, dict) and crowd_state_ctx.get("flavor") and str(crowd_state_ctx.get("density") or "") not in ("", "empty"):
        lines.append(f"Crowd Context: [Density: {crowd_state_ctx.get('density')}] {crowd_state_ctx.get('flavor')}")

    party_npcs = world.get("party_npcs")
    if party_npcs:
        comp_strs = [f"{c['name']} (Lvl {c.get('level', 1)} {c.get('role', 'Companion')})" for c in party_npcs]
        lines.append("Active Party Companions traveling with party: " + "; ".join(comp_strs))
        _vouch_nid = str((session.get("current_node_id") if isinstance(session, dict) else "") or world.get("current_node_id") or "")
        if session_id and _vouch_nid:
            from mechanics.characters.folklore_ghoul import build_rival_companion_enclave_banter
            _vouch_cue = build_rival_companion_enclave_banter(int(session_id), _vouch_nid, party_npcs)
            if _vouch_cue:
                lines.append(_vouch_cue)

    # Add active contact relationships if mechanic is enabled for this scenario
    if scenario_data.is_mechanic_enabled(scen_key, "contact_list") or scenario_data.is_mechanic_enabled(scen_key, "relationship_meter"):
        if contacts:
            rel_block = format_llm_relationship_context(contacts, scenario=scen_key, scene_npcs=current_npcs, history_text=history_text, max_items=3, only_present_or_mentioned=True)
            if rel_block:
                lines.append(rel_block)

            # Inject Established Relations & Social Pool only when player is NOT in an active private conversation
            has_active_convo = (bool(session.get("dialogue_partner")) or bool(session.get("dialogue_partners"))) if isinstance(session, dict) else False
            if not has_active_convo:
                relation_candidates = []
                seen_rel_names = set()
                for c in contacts[:4]:
                    c_name = c.get("name", "Contact")
                    rels = c.get("relations") or {}
                    if isinstance(rels, dict):
                        # Family
                        for f in (rels.get("family") or []):
                            fn = f.get("name")
                            rel_type = f.get("relation", "Family")
                            f_occ = f.get("occupation") or ""
                            if fn and fn.lower() not in seen_rel_names and fn.lower() != c_name.lower():
                                seen_rel_names.add(fn.lower())
                                occ_str = f" ({f_occ})" if f_occ else ""
                                relation_candidates.append(f"{fn} [{c_name}'s {rel_type}{occ_str}]")
                        # Rivals
                        for r in (rels.get("rivals") or []):
                            rn = r.get("name")
                            r_role = r.get("role") or ""
                            if rn and rn.lower() not in seen_rel_names and rn.lower() != c_name.lower():
                                seen_rel_names.add(rn.lower())
                                role_str = f" ({r_role})" if r_role else ""
                                relation_candidates.append(f"{rn} [{c_name}'s Rival{role_str}]")
                        # Friends
                        for fr in (rels.get("friends") or []):
                            frn = fr.get("name")
                            fr_role = fr.get("role") or ""
                            if frn and frn.lower() not in seen_rel_names and frn.lower() != c_name.lower():
                                seen_rel_names.add(frn.lower())
                                role_str = f" ({fr_role})" if fr_role else ""
                                relation_candidates.append(f"{frn} [{c_name}'s Friend{role_str}]")

                if relation_candidates:
                    cand_str = "; ".join(relation_candidates[:5])
                    lines.append(f"ESTABLISHED RELATIONS POOL (Off-Screen Social Network — NOT in this immediate room unless listed in PRESENT CHARACTERS IN IMMEDIATE SCENE): {cand_str}")
                    lines.append("CASTING DIRECTIVE: These relations are off-screen background connections only. NEVER depict them physically entering, standing in, or speaking in the current room or emit direct dialogue choices unless they are explicitly listed in PRESENT CHARACTERS IN IMMEDIATE SCENE.")

    # Inject campus facility directory characters for high school / academy scenarios
    from mechanics.world.venues.mobility import is_campus_scenario
    if is_campus_scenario(scen_key):
        try:
            from mechanics.characters.rosters.school_roster import ensure_school_directory_exists, get_facility_ambient_characters
            ensure_school_directory_exists(session)
            active_npc_names = set()
            if current_npcs:
                for npc in current_npcs:
                    if isinstance(npc, dict) and npc.get("name"):
                        active_npc_names.add(str(npc["name"]).lower().strip())
            if session and isinstance(session.get("party"), list):
                for pm in session["party"]:
                    if isinstance(pm, dict) and pm.get("name"):
                        active_npc_names.add(str(pm["name"]).lower().strip())

            current_day = int(session.get("current_day") or 1) if session else 1
            current_minute = int(session.get("current_minute") or 480) if session else 480
            ambient_chars = get_facility_ambient_characters(
                session_id,
                current_location,
                limit=2,
                current_day=current_day,
                current_minute=current_minute,
                active_npc_names=active_npc_names,
            )
            if ambient_chars:
                dir_entries = []
                for ac in ambient_chars:
                    name_str = ac.get("name", "Student")
                    grade_str = ac.get("grade", "Student")
                    role_str = ac.get("role", "Student")
                    sib_str = f" (Sibling of {ac['sibling_name']})" if ac.get("sibling_name") else ""
                    club_str = f" [{ac['club']}]" if ac.get("club") and ac["club"] != "None" else ""
                    gen_str = f", {ac['gender'].title()}" if ac.get("gender") else ""
                    race_str = f", {format_race_display(ac['race'])}" if ac.get("race") else ""
                    act_str = f" — Activity: {ac['activity']}" if ac.get("activity") else ""
                    dir_entries.append(f"{name_str} ({grade_str}{gen_str}{race_str} — {role_str}{club_str}{sib_str}{act_str})")
                lines.append("Off-Room Campus Directory Roster (Elsewhere in this facility — NOT in this immediate room unless listed in PRESENT CHARACTERS IN IMMEDIATE SCENE): " + "; ".join(dir_entries))
                lines.append("FACILITY POPULATION DIRECTIVE: Reference only as off-screen school peers in dialogue or rumor; do NOT depict them physically standing, acting, or speaking in the current room or emit direct choices targeting them unless they appear in PRESENT CHARACTERS IN IMMEDIATE SCENE.")
        except Exception:
            pass
    elif scenario_data.is_anomalous_incursions_scenario(scen_key):
        try:
            from mechanics.characters.rosters.agent_roster import get_anomalous_facility_ambient_agents
            active_npc_names = set()
            if current_npcs:
                for npc in current_npcs:
                    if isinstance(npc, dict) and npc.get("name"):
                        active_npc_names.add(str(npc["name"]).lower().strip())
            if session and isinstance(session.get("party"), list):
                for pm in session["party"]:
                    if isinstance(pm, dict) and pm.get("name"):
                        active_npc_names.add(str(pm["name"]).lower().strip())

            current_day = int(session.get("current_day") or 1) if session else 1
            current_minute = int(session.get("current_minute") or 480) if session else 480
            ambient_agents = get_anomalous_facility_ambient_agents(
                session_id,
                current_location,
                limit=2,
                current_day=current_day,
                current_minute=current_minute,
                active_npc_names=active_npc_names,
            )
            if ambient_agents:
                ag_entries = []
                for ag in ambient_agents:
                    name_str = ag.get("name", "Operative")
                    grade_str = ag.get("grade") or f"Tier {ag.get('agent_tier', 1)}"
                    role_str = ag.get("role", "Special Agent")
                    fac_str = f" [{ag['faction_name']}]" if ag.get("faction_name") else ""
                    sib_str = f" (Sibling of {ag['sibling_name']})" if ag.get("sibling_name") else ""
                    gen_str = f", {ag['gender'].title()}" if ag.get("gender") else ""
                    race_str = f", {format_race_display(ag['race'])}" if ag.get("race") else ""
                    act_str = f" — Activity: {ag['activity']}" if ag.get("activity") else ""
                    ag_entries.append(f"{name_str} ({grade_str}{gen_str}{race_str} — {role_str}{fac_str}{sib_str}{act_str})")
                lines.append("Off-Room Metropolitan & Facility Operatives (Elsewhere in this district/site — NOT in this immediate room unless listed in PRESENT CHARACTERS IN IMMEDIATE SCENE): " + "; ".join(ag_entries))
                lines.append("FACILITY POPULATION DIRECTIVE: Reference only as off-screen colleagues in dialogue or dispatch flavor; do NOT depict them physically standing, acting, or speaking in the current room or emit direct choices targeting them unless they appear in PRESENT CHARACTERS IN IMMEDIATE SCENE.")
        except Exception:
            pass

    if scenario_data.is_mechanic_enabled(scen_key, "faction_reputation") and factions:
        # Determine player's current faction membership for context injection
        player_faction_id = ""
        player_rank = 0
        player_title = ""
        # Pull first party member's character data from session
        try:
            member_ids = session.get("turn_order", []) if session else []
            if member_ids:
                char = db.get_character(member_ids[0], session_id=session.get("id"))
                if char:
                    _loaded_lead_char = char
                    player_faction_id = char.get("joined_faction_id", "") or ""
                    player_rank = char.get("faction_rank", 0) or 0
                    player_title = char.get("faction_title", "") or ""
        except Exception:
            pass
        from mechanics.social.factions.factions_engine import format_llm_faction_standings
        standings = format_llm_faction_standings(
            _by_name(factions), max_items=10,
            player_faction_id=player_faction_id,
            player_rank=player_rank,
            player_title=player_title,
        )
        if standings:
            lines.append(standings)
        # If player is in a faction, inject a separate membership block
        if player_faction_id and player_rank > 0:
            joined = next((f for f in factions if f.get("faction_id") == player_faction_id), None)
            if joined:
                mb_block = format_llm_player_faction_block(joined, player_rank, player_title)
                if mb_block:
                    lines.append(mb_block)

        # Faction HQ Grounding: If current location matches a faction HQ, explicitly state the resident roster
        if current_location:
            loc_lower = str(current_location).lower()
            curr_hq_nid = ""
            if session_id:
                try:
                    curr_hq_nid = (session.get("current_node_id") if session else "") or db.resolve_node_id_from_location(session_id, current_location) or ""
                except Exception:
                    curr_hq_nid = ""
            for f in factions:
                hq_raw = str(f.get("hq_location_id") or "").strip()
                hq_name = hq_raw.lower()
                fac_name = str(f.get("name") or "").strip().lower()
                is_hq_node_match = bool(
                    session_id and curr_hq_nid and hq_raw.startswith(("loc_", "zone_", "sub_"))
                    and (curr_hq_nid == hq_raw or db.is_descendant_of(session_id, curr_hq_nid, hq_raw))
                )
                if is_hq_node_match or (hq_name and hq_name in loc_lower) or (fac_name and fac_name in loc_lower):
                    roster = f.get("leadership_roster", [])
                    if roster:
                        roster_parts = [f"{r.get('name')} ({r.get('title')})" for r in roster if r.get('name') and not r.get('is_player')]
                        if roster_parts:
                            if scenario_data.is_anomalous_incursions_scenario(scen_key):
                                lines.append(
                                    f"FACTION TERRITORY ({f['name']}): This facility belongs to {f['name']}. "
                                    f"Known division roster: {', '.join(roster_parts[:6])}. "
                                    f"Only depict operatives in `npcs_present` if they are currently on-shift in this room or actively addressed."
                                )
                            else:
                                lines.append(
                                    f"FACTION TERRITORY RESIDENTS ({f['name']}): This room/area is the official station of {f['name']}. "
                                    f"Resident active leadership present: {', '.join(roster_parts)}. "
                                    f"When writing the scene, portray their presence/observations and report them in `npcs_present` and `entity_audit`."
                                )

    try:
        from mechanics.social.factions.hierarchy import build_room_hierarchy_block, resolve_room_hierarchy
        _h_party = (
            (session.get("party") if isinstance(session, dict) else None)
            or (world.get("party") if isinstance(world, dict) else None)
            or ([_loaded_lead_char] if _loaded_lead_char else [])
        )
        _h_sess = dict(session) if isinstance(session, dict) else {"scenario": scen_key, "current_location": current_location}
        if world.get("party_npcs") and not _h_sess.get("party_npcs"):
            _h_sess["party_npcs"] = world["party_npcs"]
        if isinstance(session, dict) and factions:
            session["_cached_factions"] = factions
        _room_h = resolve_room_hierarchy(
            _h_sess,
            _h_party,
            _h_present_npcs,
            factions=factions,
            lore_people=lore.get("person"),
            relationships=contacts_by_name,
        )
        if isinstance(session, dict):
            session["_room_hierarchy_cache"] = _room_h
        _h_lang = str((_h_sess.get("narration_language") or _h_sess.get("language") or "en"))
        _h_style = str(_h_sess.get("narrative_style") or "")
        _h_block = build_room_hierarchy_block(_room_h, language=_h_lang, narrative_style=_h_style)
        if _h_block:
            lines.append(_h_block)
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        pass

    sid_int = int(session_id or 0)
    if sid_int > 0:
        ctx_obj = world.get("_ctx") if isinstance(world, dict) else None
        if ctx_obj is None and isinstance(session, dict):
            ctx_obj = session.get("_ctx")
        ep_matrix = getattr(ctx_obj, "epistemic_matrix", None) if ctx_obj is not None else None
        if ep_matrix is None:
            ep_matrix = db.preload_epistemic_matrix(sid_int)
        facts_by_key = ep_matrix.get("facts_by_key") or {}
        by_fact = ep_matrix.get("by_fact") or {}
        if facts_by_key:
            present_map: dict[str, str] = {}
            for np_row in (current_npcs or []):
                if isinstance(np_row, dict):
                    disp = str(np_row.get("name") or np_row.get("person_key") or np_row.get("npc_id") or "").strip()
                    pkey = str(np_row.get("person_key") or np_row.get("npc_id") or disp).strip().lower().replace(" ", "_")
                    if pkey:
                        present_map[pkey] = disp or pkey
            ep_lines: list[str] = []
            for fkey, fact in facts_by_key.items():
                if not isinstance(fact, dict):
                    continue
                fstat = str(fact.get("status") or "active")
                if fstat in ("decayed", "resolved"):
                    continue
                holders_dict = by_fact.get(fkey) or {}
                active_holders_present: list[str] = []
                ignorant_present: list[str] = []
                for pk, disp_name in present_map.items():
                    kr = holders_dict.get(pk)
                    if isinstance(kr, dict) and str(kr.get("containment_state") or "active") not in ("wiped", "decayed"):
                        alibi_txt = str(kr.get("alibi_claim") or "").strip()
                        tag = f"{disp_name} [{kr.get('confidence', 'rumor')}/{kr.get('containment_state', 'active')}"
                        if alibi_txt:
                            tag += f", alibi='{alibi_txt}'"
                        tag += "]"
                        active_holders_present.append(tag)
                    elif fstat != "exposed_public":
                        ignorant_present.append(disp_name)
                if active_holders_present or (ignorant_present and "player" in holders_dict):
                    fsum = str(fact.get("summary") or fkey)[:160]
                    fcat = str(fact.get("category") or "secret")
                    if active_holders_present:
                        ep_lines.append(
                            f"  * [{fkey}] ({fcat}, {fstat}): {fsum} | Known to: {'; '.join(active_holders_present)}"
                        )
                    if ignorant_present:
                        ep_lines.append(
                            f"  * [UNWITNESSED — UNKNOWN TO: {', '.join(ignorant_present)}] ({fkey}) -> These NPCs do NOT know this fact; NEVER leak or imply they know it."
                        )
            if ep_lines:
                lines.append("[EPISTEMIC MATRIX — SCENE KNOWLEDGE FILTER (Z2 VOLATILE)]")
                lines.extend(ep_lines)

    return "\n".join(lines)


def _quest_board_parts(session_id: int, current_location: str,
                       destination_location: str = "",
                       session: dict = None) -> tuple[str, str]:
    """(waypoints_block, caseboard_block) - each trimmed by its own budget key.

    These used to sit at the tail of KNOWN WORLD, where the "lore" trim silently
    cut them off in combat / dialogue scenes.
    """
    from mechanics.world.waypoints import build_waypoint_prompt_block
    from mechanics.narrative.quests.clues import format_caseboard_prompt_context
    wp_block = build_waypoint_prompt_block(session_id, current_location or "", destination_location=destination_location, session=session) or ""
    caseboard_ctx = format_caseboard_prompt_context(session_id) or ""
    return wp_block, caseboard_ctx


def _known_world_text(session_id: int, current_location: str,
                       current_npcs: list = None, max_items: int = 4, history_text: str = "",
                       destination_location: str = "", include_canon: bool = True,
                       session: dict = None) -> str:
    """Full KNOWN WORLD block (canon + scene + quest board) for callers that
    don't use the cache-ordered zone layout (e.g. the opening scene)."""
    if not isinstance(max_items, int):
        max_items = 4
    world = _load_known_world(session_id)
    wp_block, caseboard_ctx = _quest_board_parts(session_id, current_location, destination_location, session=session)
    parts = [
        _scene_context_text(session_id, current_location, current_npcs=current_npcs,
                            max_items=max_items, history_text=history_text, world=world, session=session),
    ]
    if include_canon:
        parts.append(_world_canon_text(session_id, world=world))
    parts.extend([wp_block, caseboard_ctx])
    return "\n".join(p for p in parts if p)

def _style_block(session: dict, *, kind: str = "turn") -> str:
    style, pacing, dialogue_mode = resolve_style_and_pacing(session)
    style_text = VERBOSITY_INSTRUCTIONS.get(style, VERBOSITY_INSTRUCTIONS['vivid'])
    if style == "vivid" and pacing == "novelistic":
        style_text = (
            f"{style_text} "
            "NOVELISTIC BLEND: At novelistic pacing, soften vivid directness into richer evocative literary prose and sensory metaphor while keeping physical actions clear and unambiguous."
        )
    if kind == "opening":
        style_text = (
            style_text
            .replace("`@@TITLE`", "`scene_title`")
            .replace("`@@CHOICES`", "`choices[].label`")
        )
        pacing_text = OPENING_PACING_INSTRUCTIONS.get(pacing, OPENING_PACING_INSTRUCTIONS['balanced'])
        choice_note = OPENING_CHOICE_INSTRUCTIONS.get(pacing, OPENING_CHOICE_INSTRUCTIONS['balanced'])
        shield_text = (
            "CANON PERSISTENCE SHIELD: Style and voice directives govern ONLY player-facing story text "
            "(`scene_title`, `narrative`, `choices[].label`). Keep `new_entities.description`, `campaign_end_goals`, "
            "and 3-tier `location` paths (`Zone ➔ Primary Place ➔ Sub-Area`) strictly in clean, grounded canon prose — "
            "NEVER inject internet slang, memes, or archaicisms into entity metadata or location paths."
        )
    else:
        pacing_text = NARRATIVE_PACING_INSTRUCTIONS.get(pacing, NARRATIVE_PACING_INSTRUCTIONS['balanced'])
        choice_note = PACING_CHOICE_INSTRUCTIONS.get(pacing, PACING_CHOICE_INSTRUCTIONS['balanced'])
        shield_text = CANON_PERSISTENCE_SHIELD

    lang_code = (
        str((session or {}).get("narration_language") or (session or {}).get("language") or "en")
        .lower().strip().split("-")[0]
    )
    locale_note = (
        "\nLOCALE NOTE: Apply the active style's cadence, register, and humor strictly in the target language "
        "specified by LANGUAGE DIRECTIVE below (using native target-language phrasing/slang rather than English example words)."
        if lang_code in ("pl", "ms", "zh", "de")
        else ""
    )

    return (
        f"=== ACTIVE NARRATIVE STYLE, PACING & DIALOGUE DIRECTIVES (STRICT SUPREMACY — OVERRIDES ALL OTHER INSTRUCTIONS) ===\n"
        f"STYLE: {style_text}\n"
        f"PACING: {pacing_text}\n"
        f"DIALOGUE: {DIALOGUE_INSTRUCTIONS.get(dialogue_mode, DIALOGUE_INSTRUCTIONS['adaptive'])}\n"
        f"{choice_note}\n"
        f"{shield_text}"
        f"{locale_note}\n"
        f"=== END STYLE & DIALOGUE DIRECTIVES — ALL OTHER INSTRUCTIONS IN THIS PROMPT MUST COMPLY WITH THESE DIRECTIVES ==="
    )

def get_session_scenario(session: dict) -> dict:
    """Load the scenario dict for an adventure session (defaults to fantasy)."""
    return scenario_data.get_scenario(session.get("scenario"))

def _scenario_block(session: dict) -> str:
    return scenario_data.scenario_prompt_block(
        game_engine.get_session_scenario(session),
        session_id=int((session or {}).get("id") or 0),
    )


