from __future__ import annotations
"""
Canonical Global Folklore Encyclopedia & Procedural Pool Loader (`mechanics/world/folklore/folklore_codex.py`).

Manages:
- Layer-1 catalog loading & caching (`content/json/lore/folklore_codex/`, `content/json/lore/anomaly_procedural_pools.json`)
- Track B (~40%) Canonical Folklore selection with strict non-mutating filtering (Type, Disposition,
  Temperament, Sapience, Threat Tier Band, Biome/Time, Active Breach Deduplication, Singular Retirement,
  Species Multi-Day Cooldown, Unseen 3.5x Priority, and Gore/Furry Variant Weighting)
- Deterministic `AnomalyBlueprint` construction (100% consistent stats, elements, behavior & taboos across playthroughs)
- Headless Encyclopedia payload builder (`build_encyclopedia_payload`) served by FastAPI.
"""

import hashlib
import json
import logging
import random
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from content.data_paths import (
    ANOMALY_PROCEDURAL_POOLS_PATH as _PROCEDURAL_POOLS_PATH,
    FOLKLORE_CODEX_DIR as _FOLKLORE_CODEX_DIR,
    load_folklore_codex_catalog,
    register_catalog_cache_clear_hook,
)
import db
from content import scenario_data

_log = logging.getLogger(__name__)

_POOLS_CACHE: Optional[Dict[str, Any]] = None
_CODEX_CACHE: Optional[Dict[str, Any]] = None


def _clear_folklore_codex_caches() -> None:
    global _POOLS_CACHE, _CODEX_CACHE
    _POOLS_CACHE = None
    _CODEX_CACHE = None


register_catalog_cache_clear_hook(_clear_folklore_codex_caches)


def load_procedural_pools(reload: bool = False) -> Dict[str, Any]:
    """Loads and caches `content/json/lore/anomaly_procedural_pools.json`."""
    global _POOLS_CACHE
    if _POOLS_CACHE is None or reload:
        with _PROCEDURAL_POOLS_PATH.open("r", encoding="utf-8") as fh:
            _POOLS_CACHE = json.load(fh)
    return _POOLS_CACHE


def load_folklore_codex_data(reload: bool = False) -> Dict[str, Any]:
    """Loads and caches `content/json/lore/folklore_codex/`."""
    global _CODEX_CACHE
    if reload:
        load_folklore_codex_catalog.cache_clear()
        _CODEX_CACHE = None
    if _CODEX_CACHE is None:
        if not _FOLKLORE_CODEX_DIR.is_dir():
            _log.warning("Folklore codex directory not found at %s", _FOLKLORE_CODEX_DIR)
            return {}
        _CODEX_CACHE = load_folklore_codex_catalog()
    return _CODEX_CACHE


def get_folklore_codex_entries() -> List[Dict[str, Any]]:
    data = load_folklore_codex_data()
    return list(data.get("entries") or [])


def get_folklore_traditions() -> List[Dict[str, str]]:
    data = load_folklore_codex_data()
    return list(data.get("traditions") or [])


def get_folklore_entry_by_id(codex_id: str) -> Optional[Dict[str, Any]]:
    cid = str(codex_id or "").strip()
    if not cid:
        return None
    for entry in get_folklore_codex_entries():
        if entry.get("codex_id") == cid:
            return dict(entry)
    return None


def _resolve_type_anchor_phrase(anom_type: str, lang: str = "en") -> str:
    t = str(anom_type or "entity").strip().lower()
    code = _normalize_codex_lang(lang)
    if code == "ms":
        if t == "object":
            return "relik anomali tersebut"
        if t == "phenomenon":
            return "pusat herotan tersebut"
        return "siluet terasnya"
    if code == "pl":
        if t == "object":
            return "anomalny relikt"
        if t == "phenomenon":
            return "ognisko zniekształcenia"
        return "rdzeń jej sylwetki"
    if code == "zh":
        if t == "object":
            return "该异常遗物"
        if t == "phenomenon":
            return "该扭曲源核"
        return "其核心轮廓"
    if code == "de":
        if t == "object":
            return "das anomale Relikt"
        if t == "phenomenon":
            return "das Verzerrungszentrum"
        return "ihre Kernsilhouette"
    if t == "object":
        return "the anomalous relic"
    if t == "phenomenon":
        return "the distortion locus"
    return "its core silhouette"


def _normalize_codex_lang(lang: Optional[str]) -> str:
    code = str(lang or "en").strip().lower()
    if code in ("pl", "polish", "polski"):
        return "pl"
    if code in ("ms", "my", "malay", "melayu", "bm"):
        return "ms"
    if code in ("zh", "cn", "zh-cn", "zh_cn"):
        return "zh"
    if code in ("de", "german", "deutsch"):
        return "de"
    return code[:2] if len(code) >= 2 else "en"


def localize_folklore_tradition(tr: Dict[str, Any], lang: Optional[str] = None) -> Dict[str, Any]:
    out = dict(tr)
    code = _normalize_codex_lang(lang)
    if code == "en":
        return out
    loc = (tr.get("locales") or {}).get(code)
    if isinstance(loc, dict) and loc.get("label"):
        out["label"] = loc["label"]
    return out


_CODEX_FORM_LABELS: Dict[str, Dict[str, str]] = {
    "zh": {
        "spectral_apparition": "灵体幽影",
        "humanoid_doppelganger": "人形拟态 / 替身怪",
        "parasitic_colony": "寄生群落",
        "anatomical_amalgam": "解剖拼合体",
        "shadow_silhouette": "二维暗影剪影",
        "cryptid_therian": "神秘生物 / 兽化异兽",
        "mimic_flora": "食肉 / 拟态妖植",
        "skeletal_leviathan": "骨化巨兽",
        "threshold_warden": "阈限守门灵",
        "impossible_weapon_relic": "异常兵刃 / 仪式遗物",
        "illusory_market_mirage": "幻市 / 蜃景领域",
        "folklore_chimera": "民俗奇美拉",
        "origami_effigy": "纸人 / 式神偶",
        "acoustic_predator": "声学共振捕食体",
        "haunted_furniture": "附灵古物 / 器物",
        "spatial_geometry_loop": "非欧几何回廊",
        "cursed_vehicle": "受咒载具 / 幽灵列车",
        "porcelain_automaton": "瓷偶 / 球形关节机关人",
        "sealed_apothecary_vessel": "封缄药瓮 / 灵壶",
        "phantom_procession": "百鬼夜行幻列",
    },
    "de": {
        "spectral_apparition": "Spektrale Erscheinung",
        "humanoid_doppelganger": "Humanoider / Doppelgänger",
        "parasitic_colony": "Parasitärer Schwarm / Kolonie",
        "anatomical_amalgam": "Anatomisches Amalgam",
        "shadow_silhouette": "Zweidimensionale Schattensilhouette",
        "cryptid_therian": "Kryptid / Therian-Bestie",
        "mimic_flora": "Fleischfressende / Mimik-Flora",
        "skeletal_leviathan": "Verknöcherter / Skelett-Leviathan",
        "threshold_warden": "Liminaler Schwellenwächter",
        "impossible_weapon_relic": "Anomale Waffe / Ritualrelikt",
        "illusory_market_mirage": "Illusorischer Basar / Trugbildzone",
        "folklore_chimera": "Folklore-Chimäre",
        "origami_effigy": "Papier- / Shikigami-Bildnis",
        "acoustic_predator": "Akustischer / Resonanz-Jäger",
        "haunted_furniture": "Spuk-Erbstück / Mobiliar",
        "spatial_geometry_loop": "Nichteuklidische Raumschleife",
        "cursed_vehicle": "Verfluchtes Transitfahrzeug",
        "porcelain_automaton": "Porzellan- / Kugelgelenk-Automat",
        "sealed_apothecary_vessel": "Versiegeltes Apothekergefäß / Geisterurne",
        "phantom_procession": "Geisterhafte Nachtprozession",
    },
}


def localize_folklore_entry(entry: Dict[str, Any], lang: Optional[str] = None) -> Dict[str, Any]:
    out = dict(entry)
    code = _normalize_codex_lang(lang)
    if code == "en":
        return out
    loc = (entry.get("locales") or {}).get(code)
    if isinstance(loc, dict):
        for field in (
            "subtitle",
            "form_label",
            "appearance",
            "furry_appearance_override",
            "sensory_omen",
            "gore_omen_override",
            "lore_summary",
            "custom_taboo_rule",
            "custom_protocol",
        ):
            if loc.get(field):
                out[field] = loc[field]
        if loc.get("display_name"):
            out["display_name"] = loc["display_name"]
        if loc.get("disguise_alias") and isinstance(out.get("disguise_profile"), dict):
            out["disguise_profile"] = {**out["disguise_profile"], "disguise_alias": loc["disguise_alias"]}
        if loc.get("tether_vessel") and isinstance(out.get("tether_profile"), dict):
            out["tether_profile"] = {**out["tether_profile"], "vessel_name": loc["tether_vessel"]}
        if loc.get("omen_paradox_rule") and isinstance(out.get("omen_paradox"), dict):
            out["omen_paradox"] = {**out["omen_paradox"], "rule_summary": loc["omen_paradox_rule"]}
        if loc.get("relic_gear_name") and isinstance(out.get("relic_gear_profile"), dict):
            out["relic_gear_profile"] = {**out["relic_gear_profile"], "display_name": loc["relic_gear_name"]}
    if not (isinstance(loc, dict) and loc.get("form_label")):
        form_key = str(entry.get("form") or "").strip()
        if form_key and code in _CODEX_FORM_LABELS and form_key in _CODEX_FORM_LABELS[code]:
            out["form_label"] = _CODEX_FORM_LABELS[code][form_key]
    return out


def format_taboo_entry_for_type(taboo_entry: Dict[str, Any], anom_type: str, lang: str = "en") -> Dict[str, Any]:
    """Formats `{anchor_fixture}` placeholders in taboo rules/protocols cleanly for entity/object/phenomenon."""
    anchor = _resolve_type_anchor_phrase(anom_type, lang=lang)
    out = dict(taboo_entry)
    for field in ("taboo_rule", "containment_protocol", "clue_hint", "backlash_note"):
        if field in out and isinstance(out[field], str) and "{anchor_fixture}" in out[field]:
            out[field] = out[field].replace("{anchor_fixture}", anchor)
    return out


def _collect_session_folklore_exclusions(session_id: Optional[int]) -> Tuple[Set[str], Set[str], Set[str], Set[str]]:
    """
    Returns `(active_ids, retired_ids, cooldown_ids, already_seen_ids)` for `session_id` + host/party accounts.
    """
    active_ids: Set[str] = set()
    retired_ids: Set[str] = set()
    cooldown_ids: Set[str] = set()
    seen_ids: Set[str] = set()

    if not session_id:
        return active_ids, retired_ids, cooldown_ids, seen_ids

    try:
        sess = db.get_session(int(session_id))
    except Exception as exc:
        _log.debug("get_session skipped in folklore state lookup: %s", exc)
        return active_ids, retired_ids, cooldown_ids, seen_ids
    if not sess:
        return active_ids, retired_ids, cooldown_ids, seen_ids

    cur_day = int(sess.get("current_day") or 1)

    for inc in (sess.get("daily_incursions") or sess.get("daily_breaches") or []):
        if isinstance(inc, dict) and not inc.get("resolved"):
            bp = inc.get("anomaly_blueprint")
            cid = str((bp or {}).get("codex_id") or inc.get("codex_id") or "").strip()
            if cid:
                active_ids.add(cid)

    try:
        open_quests = db.get_session_quests(int(session_id)) or []
        for q in open_quests:
            st = str(q.get("status") or "").strip().lower()
            if st in ("completed", "failed", "abandoned", "turned_in"):
                continue
            q_bp = q.get("anomaly_blueprint")
            if isinstance(q_bp, dict) and q_bp.get("codex_id"):
                active_ids.add(str(q_bp["codex_id"]).strip())
            q_notes = str(q.get("quest_notes") or "")
            if "codex_id:" in q_notes:
                for part in q_notes.split("|"):
                    if part.strip().startswith("codex_id:"):
                        cid_q = part.strip().split(":", 1)[1].strip()
                        if cid_q:
                            active_ids.add(cid_q)
    except Exception as exc:
        _log.debug("get_session_quests skipped in folklore state lookup: %s", exc)

    for r in (sess.get("retired_folklore_ids") or []):
        if isinstance(r, dict) and r.get("codex_id"):
            retired_ids.add(str(r["codex_id"]))
        elif isinstance(r, str) and r.strip():
            retired_ids.add(r.strip())

    cooldowns = sess.get("folklore_cooldowns")
    if isinstance(cooldowns, dict):
        for cid, meta in cooldowns.items():
            avail_day = int(meta.get("available_day", 0)) if isinstance(meta, dict) else int(meta or 0)
            if cur_day < avail_day:
                cooldown_ids.add(str(cid))

    for f_item in (sess.get("anomaly_field_log") or []):
        if isinstance(f_item, dict) and f_item.get("codex_id"):
            seen_ids.add(str(f_item["codex_id"]))

    try:
        uids = db.get_session_participant_user_ids(int(session_id))
        for u_map in db.get_users_folklore_codex_batch(uids).values():
            seen_ids.update(u_map.keys())
    except Exception as exc:
        _log.debug("get_users_folklore_codex_batch skipped in folklore state lookup: %s", exc)

    return active_ids, retired_ids, cooldown_ids, seen_ids


def _entry_matches_forced_constraints(
    entry: Dict[str, Any],
    *,
    force_type: Optional[str] = None,
    force_disposition: Optional[str] = None,
    force_temperament: Optional[str] = None,
    force_sapience: Optional[str] = None,
    force_physicality: Optional[str] = None,
    force_element: Optional[str] = None,
) -> bool:
    """Strictly checks whether a Canonical Folklore entry satisfies caller constraints WITHOUT mutating it."""
    if force_type and str(entry.get("type") or "") != str(force_type).strip().lower():
        return False

    if force_physicality and str(entry.get("physicality") or "") != str(force_physicality).strip().lower():
        return False

    if force_sapience and str(entry.get("sapience") or "") != str(force_sapience).strip().lower():
        return False

    if force_element and str(entry.get("primary_element") or "") != str(force_element).strip().lower():
        return False

    if force_temperament:
        ft = str(force_temperament).strip().lower()
        if ft in ("timid", "volatile", "mischievous", "spook"):
            if str(entry.get("disposition") or "") == "hostile":
                return False
            if str(entry.get("non_hostile_temperament") or "") != ft:
                return False

    if force_disposition:
        fd = str(force_disposition).strip().lower()
        e_disp = str(entry.get("disposition") or "hostile").strip().lower()
        e_temp = str(entry.get("non_hostile_temperament") or "").strip().lower()
        if fd in ("hostile", "combat", "elimination"):
            if e_disp != "hostile":
                return False
        elif fd in ("non_hostile", "non-hostile"):
            if e_disp == "hostile":
                return False
        elif fd == "passive":
            if e_disp != "passive":
                return False
        elif fd in ("reactive", "volatile"):
            if e_disp != "reactive" and e_temp != "volatile":
                return False
        elif fd in ("timid", "mischievous", "spook"):
            if e_disp == "hostile" or e_temp != fd:
                return False

    return True


def _resolve_session_season_weather_festivals(
    session_id: Optional[int],
    *,
    season: Optional[str] = None,
    weather_archetype: Optional[str] = None,
    active_festival_ids: Optional[Sequence[str]] = None,
) -> Tuple[Optional[str], str, Tuple[str, ...]]:
    """Resolve optional seasonal spawn weights from explicit inputs or active session state."""
    if season is not None and str(season).strip():
        from mechanics.world.calendar import normalize_season_key

        eff_w = str(weather_archetype or "clear").strip().lower() or "clear"
        eff_f = tuple(str(f).strip() for f in (active_festival_ids or ()) if str(f).strip())
        return normalize_season_key(season), eff_w, eff_f

    if not session_id:
        return None, "clear", ()

    try:
        sess = db.get_session_meta(int(session_id)) or db.get_session(int(session_id))
        if not isinstance(sess, dict) or not sess:
            return None, "clear", ()
        from mechanics.system.calendar_context import resolve_session_festival_context
        from mechanics.world.calendar import normalize_season_length, resolve_current_weather

        f_ctx = resolve_session_festival_context(int(session_id), session=sess, include_birthdays=False)
        if f_ctx.get("is_temporal_stasis"):
            return None, "clear", ()
        cal_date = f_ctx.get("calendar_date") or {}
        eff_season = str(cal_date.get("season") or "spring").strip().lower()
        bundle = f_ctx.get("festival_bundle") or {}
        eff_fests = tuple(
            str(ev["id"]).strip()
            for ev in (bundle.get("all_events") or ())
            if isinstance(ev, dict) and ev.get("id") and not ev.get("is_masked_omen")
        )
        eff_w = weather_archetype
        if not eff_w:
            w_res = resolve_current_weather(
                int(session_id),
                int(sess.get("current_day") or 1),
                int(480 if sess.get("current_minute") is None else sess.get("current_minute")),
                season_length=normalize_season_length(sess.get("season_length")),
                calendar_state=sess.get("calendar_state") or sess.get("calendar_state_json"),
                scenario_key=str(sess.get("scenario") or "anomalous_incursions"),
            )
            eff_w = str(((w_res.get("active") if isinstance(w_res.get("active"), dict) else {}) or {}).get("archetype") or "clear")
        return eff_season, str(eff_w or "clear").strip().lower(), eff_fests
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        return None, "clear", ()


def select_canonical_folklore_entry(
    rng: random.Random,
    *,
    biome: str = "urban",
    t_bucket: str = "night",
    tier_rank: int = 3,
    session_id: Optional[int] = None,
    is_gore: bool = False,
    is_furry: bool = False,
    force_codex_id: Optional[str] = None,
    force_procedural: bool = False,
    folklore_spawn_chance: float = 0.40,
    force_type: Optional[str] = None,
    force_disposition: Optional[str] = None,
    force_temperament: Optional[str] = None,
    force_sapience: Optional[str] = None,
    force_physicality: Optional[str] = None,
    force_element: Optional[str] = None,
    sapient_weight_mult: float = 1.0,
    season: Optional[str] = None,
    weather_archetype: Optional[str] = None,
    active_festival_ids: Optional[Sequence[str]] = None,
) -> Optional[Dict[str, Any]]:
    """
    Hybrid router for Track B (Canonical Folklore Codex):
    - If `force_codex_id` is passed, returns that exact canonical entry unconditionally.
    - If `force_procedural` is True, returns `None` (Track A).
    - Otherwise rolls `folklore_spawn_chance` (~40%) and selects a weighted match respecting
      tier band, biome/time, active deduplication, singular retirement, species cooldown, and unseen boost.
    """
    if force_procedural and not force_codex_id:
        return None

    if force_codex_id:
        explicit = get_folklore_entry_by_id(force_codex_id)
        if explicit:
            return explicit

    if rng.random() >= float(folklore_spawn_chance):
        return None

    all_entries = get_folklore_codex_entries()
    if not all_entries:
        return None

    active_ids, retired_ids, cooldown_ids, seen_ids = _collect_session_folklore_exclusions(session_id)
    excluded = active_ids | retired_ids | cooldown_ids
    eff_tier = max(1, min(5, int(tier_rank or 3)))

    strict_candidates: List[Dict[str, Any]] = []
    for e in all_entries:
        cid = str(e.get("codex_id") or "")
        if cid in excluded:
            continue
        if not _entry_matches_forced_constraints(
            e,
            force_type=force_type,
            force_disposition=force_disposition,
            force_temperament=force_temperament,
            force_sapience=force_sapience,
            force_physicality=force_physicality,
            force_element=force_element,
        ):
            continue
        min_t = int(e.get("min_tier", 1) or 1)
        max_t = int(e.get("max_tier", 5) or 5)
        if min_t <= eff_tier <= max_t:
            strict_candidates.append(e)

    if not strict_candidates:
        return None

    biome_time_pool = [
        e for e in strict_candidates
        if biome in (e.get("biomes") or []) and ("any" in (e.get("times") or []) or t_bucket in (e.get("times") or []))
    ]
    if not biome_time_pool:
        biome_time_pool = [e for e in strict_candidates if biome in (e.get("biomes") or [])]

    pool = biome_time_pool if (biome_time_pool and rng.random() < 0.80) else strict_candidates

    eff_season, eff_weather_arch, eff_fests = _resolve_session_season_weather_festivals(
        session_id,
        season=season,
        weather_archetype=weather_archetype,
        active_festival_ids=active_festival_ids,
    )
    seasonal_weight_by_cid: Dict[str, float] = {}
    if eff_season:
        from mechanics.world.calendar import weight_folklore_codex_candidates

        for ranked_entry, s_w in weight_folklore_codex_candidates(
            pool,
            season=eff_season,
            weather_archetype=eff_weather_arch,
            active_festival_ids=eff_fests,
        ):
            r_cid = str(ranked_entry.get("codex_id") or "")
            if r_cid:
                seasonal_weight_by_cid[r_cid] = float(s_w or 1.0)

    weights: List[float] = []
    for e in pool:
        w = 1.0
        cid = str(e.get("codex_id") or "")
        if cid not in seen_ids:
            w *= 3.5
        if biome in (e.get("biomes") or []):
            w *= 1.5
        if is_gore and e.get("is_visceral_horror"):
            w *= 2.2
        if is_furry and e.get("is_therian_native"):
            w *= 2.5
        if sapient_weight_mult != 1.0 and str(e.get("sapience") or "").lower() == "sapient":
            w *= float(sapient_weight_mult or 1.0)
        if cid and cid in seasonal_weight_by_cid:
            w *= seasonal_weight_by_cid[cid]
        weights.append(w)

    chosen = rng.choices(pool, weights=weights, k=1)[0]
    return dict(chosen)


def build_blueprint_from_codex_entry(
    entry: Dict[str, Any],
    *,
    biome: str = "urban",
    t_bucket: str = "night",
    tier_rank: int = 3,
    is_gore: bool = False,
    is_furry: bool = False,
) -> Dict[str, Any]:
    """
    Constructs a 100% deterministic `AnomalyBlueprint` from a Canonical Folklore Codex entry.
    Stats, elements, behavior, disposition, sapience, and taboos remain identical across all playthroughs.
    """
    pools = load_procedural_pools()
    taboos_by_id = {t["taboo_id"]: t for t in (pools.get("taboo_rules_catalog") or [])}

    cid = str(entry.get("codex_id") or "UNKNOWN")
    canon_name = str(entry.get("canonical_name") or "Unknown Anomaly")
    anom_type = str(entry.get("type") or "entity")
    anom_form = str(entry.get("form") or "spectral")
    form_label = str(entry.get("form_label") or anom_form.replace("_", " ").title())
    from mechanics.enemies.taxonomy import is_incorporeal_combatant

    physicality = "non_corporeal" if is_incorporeal_combatant(entry) else "corporeal"
    sapience = str(entry.get("sapience") or "instinctive")
    disposition = str(entry.get("disposition") or "hostile")
    nh_temp = str(entry.get("non_hostile_temperament") or "")
    prim_elem = str(entry.get("primary_element") or "physical")
    off_elem = entry.get("offensive_element")
    weaknesses = list(entry.get("weaknesses") or [])
    resistances = list(entry.get("resistances") or [])
    immunities = list(entry.get("immunities") or [])

    default_taboo = next(iter(taboos_by_id.values())) if taboos_by_id else {
        "taboo_id": "default_silence",
        "taboo_rule": "Do not speak aloud in its presence.",
        "containment_protocol": "Maintain absolute silence and avert gaze.",
        "violate_actions": ["speak", "shout", "call"],
        "appease_actions": ["silence", "bow"],
    }
    taboo_key = entry.get("taboo_id")
    base_taboo = format_taboo_entry_for_type(
        taboos_by_id.get(taboo_key, default_taboo) if taboo_key else default_taboo,
        anom_type,
    )
    taboo_rule = format_taboo_entry_for_type(
        {"taboo_rule": str(entry.get("custom_taboo_rule") or base_taboo.get("taboo_rule", ""))},
        anom_type,
    )["taboo_rule"]
    protocol = format_taboo_entry_for_type(
        {"containment_protocol": str(entry.get("custom_protocol") or base_taboo.get("containment_protocol", ""))},
        anom_type,
    )["containment_protocol"]

    taboo_dict = {
        "key": base_taboo.get("taboo_id", "default_silence"),
        "taboo_id": base_taboo.get("taboo_id", "default_silence"),
        "name": base_taboo.get("name", "Silence Taboo"),
        "taboo_rule": taboo_rule,
        "containment_protocol": protocol,
        "exploit_stats": list(base_taboo.get("exploit_stats") or ["INT", "PER"]),
        "violate_stats": list(base_taboo.get("violate_stats") or []),
        # A canonical weakness must never simultaneously be a taboo violation (exploiting it would heal the entity)
        "violate_elements": [e for e in (base_taboo.get("violate_elements") or []) if e not in weaknesses],
        "exploit_keywords": list(base_taboo.get("exploit_keywords") or []),
        "clue_hint": base_taboo.get("clue_hint", ""),
        "backlash_note": base_taboo.get("backlash_note", ""),
    }

    appearance = (
        str(entry.get("furry_appearance_override") or entry.get("appearance") or "")
        if (is_furry and anom_type == "entity")
        else str(entry.get("appearance") or "")
    )
    sensory_omen = (
        str(entry.get("gore_omen_override") or entry.get("sensory_omen") or "")
        if is_gore
        else str(entry.get("sensory_omen") or "")
    )

    disguise_profile = entry.get("disguise_profile")
    disguise_state = None
    if isinstance(disguise_profile, dict) and disguise_profile.get("disguise_alias"):
        disguise_state = {
            "is_disguised": True,
            "disguise_alias": str(disguise_profile["disguise_alias"]),
            "cover_desc": str(disguise_profile.get("cover_desc") or ""),
            "unmask_cue": str(
                disguise_profile.get("unmask_cue")
                or f"The mundane guise shatters, unmasking {canon_name} ({entry.get('subtitle', form_label)})!"
            ),
        }

    tether_profile = entry.get("tether_profile")
    tether_state = None
    if isinstance(tether_profile, dict) and tether_profile.get("vessel_name"):
        tether_state = {
            "has_tether": True,
            "vessel_name": str(tether_profile["vessel_name"]),
            "sever_stat": str(tether_profile.get("sever_stat") or "INT"),
            "tether_hint": str(tether_profile.get("tether_hint") or ""),
            "reformed_once": False,
            "sealed": False,
        }

    from mechanics.world.folklore.folklore_mechanics import deduce_anomaly_category_tag
    category_tag = deduce_anomaly_category_tag(anom_type, sapience, physicality, prim_elem)

    blueprint_id = f"FCX-{hashlib.md5(cid.encode('utf-8')).hexdigest()[:8].upper()}"

    return {
        "blueprint_id": blueprint_id,
        "codex_id": cid,
        "is_canonical_folklore": True,
        "uniqueness": str(entry.get("uniqueness") or "species"),
        "cooldown_days": int(entry.get("cooldown_days", 4) or 4),
        "min_tier": int(entry.get("min_tier", 1) or 1),
        "max_tier": int(entry.get("max_tier", 5) or 5),
        "canonical_name": canon_name,
        "subtitle": str(entry.get("subtitle") or ""),
        "name": canon_name,
        "entity_name": canon_name,
        "type": anom_type,
        "form": anom_form,
        "form_label": form_label,
        "physicality": physicality,
        "disposition": disposition,
        "temperament": nh_temp or ("volatile" if disposition == "hostile" else "timid"),
        "non_hostile_temperament": nh_temp,
        "sapience": sapience,
        "element": prim_elem,
        "primary_element": prim_elem,
        "offensive_element": off_elem,
        "resistances": resistances,
        "immunities": immunities,
        "weaknesses": weaknesses,
        "motif_id": cid,
        "tradition_key": str(entry.get("tradition_key") or "global"),
        "folklore_tradition": str(entry.get("tradition") or "Global Folklore"),
        "appearance": appearance,
        "lore_summary": str(entry.get("lore_summary") or ""),
        "sensory_omen": sensory_omen,
        "description": f"{canon_name} ({entry.get('subtitle', form_label)}) — {entry.get('tradition', 'Folklore')}. {appearance}".strip(),
        "preferred_stat": (taboo_dict.get("exploit_stats") or ["INT"])[0],
        "containment_note": protocol,
        "taboo": taboo_dict,
        "taboo_id": taboo_dict["taboo_id"],
        "taboo_name": taboo_dict["name"],
        "taboo_rule": taboo_rule,
        "containment_protocol": protocol,
        "exploit_stats": list(taboo_dict["exploit_stats"]),
        "violate_stats": list(taboo_dict["violate_stats"]),
        "violate_elements": list(taboo_dict["violate_elements"]),
        "exploit_keywords": list(taboo_dict["exploit_keywords"]),
        "clue_hint": taboo_dict["clue_hint"],
        "backlash_note": taboo_dict["backlash_note"],
        "combat_profile": dict(entry.get("combat_profile") or {}),
        "relic_gear_profile": dict(entry["relic_gear_profile"]) if isinstance(entry.get("relic_gear_profile"), dict) else None,
        "disguise_state": disguise_state,
        "tether_state": tether_state,
        "dialogue_trap": dict(entry["dialogue_trap"]) if isinstance(entry.get("dialogue_trap"), dict) else None,
        "omen_paradox": dict(entry["omen_paradox"]) if isinstance(entry.get("omen_paradox"), dict) else None,
        "appeasement_tags": list(entry.get("appeasement_tags") or []),
        "category_tag": category_tag,
        "biome": biome,
        "time_bucket": t_bucket,
        "biome_weighted": biome in (entry.get("biomes") or []),
        "tier_rank": int(tier_rank or 3),
        "tier": int(tier_rank or 3),
        "dossier_revealed": False,
        "variant_tags": [t for t, flag in (("gore", is_gore), ("furry", is_furry)) if flag],
    }


_CODEX_BIOME_LABELS: Dict[str, Dict[str, str]] = {
    "ms": {
        "urban": "bandar", "nature": "alam semula jadi", "hospital": "hospital",
        "shrine": "kuil", "school": "sekolah", "industrial": "perindustrian",
        "subway": "transit bawah tanah", "commercial": "komersial", "residential": "kediaman",
        "waterfront": "pesisir air",
    },
    "pl": {
        "urban": "miejskich", "nature": "przyrodniczych", "hospital": "szpitalnych",
        "shrine": "świątynnych", "school": "szkolnych", "industrial": "przemysłowych",
        "subway": "metra", "commercial": "handlowych", "residential": "mieszkalnych",
        "waterfront": "nadwodnych",
    },
    "zh": {
        "urban": "城市", "nature": "自然郊野", "hospital": "医院",
        "shrine": "神社祠堂", "school": "校园", "industrial": "工业区",
        "subway": "地下轨道", "commercial": "商业街", "residential": "住宅区",
        "waterfront": "滨水岸线",
    },
    "de": {
        "urban": "Stadtgebieten", "nature": "Naturgebieten", "hospital": "Krankenhäusern",
        "shrine": "Schreinen", "school": "Schulen", "industrial": "Industriegebieten",
        "subway": "U-Bahn-Stationen", "commercial": "Geschäftsvierteln", "residential": "Wohnvierteln",
        "waterfront": "Uferzonen",
    },
}

_CODEX_TIME_LABELS: Dict[str, Dict[str, str]] = {
    "ms": {"night": "malam", "day": "siang", "dusk": "senja", "dawn": "subuh", "any": "bila-bila masa"},
    "pl": {"night": "noc", "day": "dzień", "dusk": "zmierzch", "dawn": "świt", "any": "każda pora"},
    "zh": {"night": "夜晚", "day": "白昼", "dusk": "黄昏", "dawn": "黎明", "any": "全时段"},
    "de": {"night": "Nacht", "day": "Tag", "dusk": "Abenddämmerung", "dawn": "Morgengrauen", "any": "jederzeit"},
}

_FOLKLORE_STAGE_RANK: Dict[str, int] = {
    "undiscovered": 0,
    "sighted": 1,
    "verified": 2,
    "contained": 3,
}

_VEILED_SUBTITLE: Dict[str, str] = {
    "en": "Unverified Sighting",
    "ms": "Penampakan Belum Disahkan",
    "pl": "Niezweryfikowana Obserwacja",
    "zh": "未核实目击",
    "de": "Unbestätigte Sichtung",
}
_VEILED_FORM_LABEL: Dict[str, str] = {
    "en": "Unidentified Silhouette",
    "ms": "Siluet Tidak Dikenali",
    "pl": "Niezidentyfikowana Sylwetka",
    "zh": "未识别轮廓",
    "de": "Unbekannte Silhouette",
}
_VEILED_TRADITION_LABEL: Dict[str, str] = {
    "en": "Unknown Origin",
    "ms": "Asal Usul Tidak Diketahui",
    "pl": "Nieznane Pochodzenie",
    "zh": "来源不明",
    "de": "Unbekannte Herkunft",
}
_VEILED_APPEARANCE: Dict[str, str] = {
    "en": "A mundane facade masking an unverified silhouette.",
    "ms": "Rupa biasa yang menyembunyikan siluet yang belum disahkan.",
    "pl": "Zwykły pozór skrywający niezweryfikowaną sylwetkę.",
    "zh": "掩盖着未核实轮廓的寻常伪装。",
    "de": "Eine unauffällige Fassade, die eine unbestätigte Silhouette verbirgt.",
}
_VEILED_NAME_FALLBACK: Dict[str, str] = {
    "en": "Uncanny Presence",
    "ms": "Kehadiran Ganjil",
    "pl": "Niesamowita Obecność",
    "zh": "诡异存在",
    "de": "Unheimliche Präsenz",
}


def _canonicalize_element(raw: Any) -> str:
    from mechanics.system.elements import resolve_canonical_element

    raw_str = str(raw).strip().lower() if raw is not None else ""
    if raw_str == "kinetic":
        return "physical"
    return resolve_canonical_element(raw_str or None)


def _canonicalize_element_list(items: Any) -> List[str]:
    if not isinstance(items, (list, tuple, set)):
        return []
    out: List[str] = []
    seen: Set[str] = set()
    for item in items:
        raw_str = str(item or "").strip()
        if not raw_str:
            continue
        canon = _canonicalize_element(raw_str)
        if canon not in seen:
            seen.add(canon)
            out.append(canon)
    return out


def _merge_observed_moves(existing: Any, additions: Any) -> List[str]:
    out: List[str] = []
    seen: Set[str] = set()
    for source in (existing, additions):
        if not isinstance(source, (list, tuple, set)):
            continue
        for item in source:
            if isinstance(item, dict):
                label = str(item.get("name") or item.get("id") or "").strip()
            else:
                label = str(item or "").strip()
            key = label.lower()
            if label and key not in seen:
                seen.add(key)
                out.append(label)
    return out


def _get_folklore_canonical_move_and_weapon(cid: str, anom_form: str) -> Tuple[Optional[str], Optional[Dict[str, Any]]]:
    try:
        from mechanics.enemies.anomalous_bridge import (
            _FOLKLORE_SIGNATURE_MOVES,
            _FOLKLORE_WEAPON_PROFILES,
            _FORM_SIGNATURE_MOVES,
        )
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        return None, None
    sig = _FOLKLORE_SIGNATURE_MOVES.get(cid) or _FORM_SIGNATURE_MOVES.get(anom_form)
    sig_name = str(sig.get("name") or "").strip() if isinstance(sig, dict) else ""
    wp = _FOLKLORE_WEAPON_PROFILES.get(cid)
    wp_copy = dict(wp) if isinstance(wp, dict) else None
    return (sig_name or None), wp_copy


def _aggregate_session_folklore_unlocks(session_id: int) -> Dict[str, Dict[str, Any]]:
    """Aggregates strictly current-session `session_anomaly_records` keyed by `codex_id`."""
    unlocks: Dict[str, Dict[str, Any]] = {}
    contained_keys_by_cid: Dict[str, Set[str]] = {}

    field_rows = db.get_session_anomaly_records(int(session_id), record_type="field_log") or []
    for idx, row in enumerate(field_rows):
        if not isinstance(row, dict):
            continue
        cid = str(row.get("codex_id") or "").strip()
        if not cid:
            continue
        stg = str(row.get("stage") or row.get("status") or "sighted").strip().lower()
        if stg not in ("sighted", "verified", "contained"):
            stg = "sighted"
        rec = unlocks.setdefault(
            cid,
            {"codex_id": cid, "unlock_stage": "undiscovered", "times_sighted": 0, "times_contained": 0, "observed_moves": []},
        )
        if _FOLKLORE_STAGE_RANK[stg] > _FOLKLORE_STAGE_RANK.get(rec["unlock_stage"], 0):
            rec["unlock_stage"] = stg
        rec["times_sighted"] += 1
        rec["observed_moves"] = _merge_observed_moves(rec["observed_moves"], row.get("observed_moves"))
        if stg == "contained":
            bp_key = str(row.get("blueprint_id") or f"field_{idx}").strip()
            contained_keys_by_cid.setdefault(cid, set()).add(bp_key)

    contained_rows = db.get_session_anomaly_records(int(session_id), record_type="contained_log") or []
    for idx, row in enumerate(contained_rows):
        if not isinstance(row, dict):
            continue
        cid = str(row.get("codex_id") or "").strip()
        if not cid:
            continue
        rec = unlocks.setdefault(
            cid,
            {"codex_id": cid, "unlock_stage": "contained", "times_sighted": 0, "times_contained": 0, "observed_moves": []},
        )
        rec["unlock_stage"] = "contained"
        rec["observed_moves"] = _merge_observed_moves(rec["observed_moves"], row.get("observed_moves"))
        bp_key = str(row.get("blueprint_id") or f"contained_{idx}").strip()
        contained_keys_by_cid.setdefault(cid, set()).add(bp_key)

    for cid, rec in unlocks.items():
        c_count = len(contained_keys_by_cid.get(cid) or ())
        rec["times_contained"] = c_count
        if c_count > rec["times_sighted"]:
            rec["times_sighted"] = c_count

    return unlocks


def _aggregate_session_contracted_codex_map(session_id: int) -> Dict[str, Dict[str, Any]]:
    """Aggregates `codex_id -> contract summary` strictly for player pacts signed inside `session_id`."""
    try:
        pacts_by_holder = db.get_session_pacts_batch(int(session_id), holder_type="player", active_only=False) or {}
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        return {}
    out: Dict[str, Dict[str, Any]] = {}
    for pacts in pacts_by_holder.values():
        for pact in pacts or ():
            if not isinstance(pact, dict):
                continue
            if str(pact.get("holder_type") or "").strip().lower() != "player":
                continue
            cid = str(pact.get("codex_id") or "").strip()
            if not cid:
                continue
            tier = int(pact.get("tier") or 1)
            is_active = str(pact.get("status") or "").strip().lower() == "active"
            prev = out.get(cid)
            if prev is None:
                out[cid] = {
                    "codex_id": cid,
                    "patron_id": str(pact.get("patron_id") or ""),
                    "contracted_ever": True,
                    "max_pact_tier": tier,
                    "is_currently_contracted": is_active,
                }
            else:
                prev["max_pact_tier"] = max(int(prev["max_pact_tier"]), tier)
                prev["is_currently_contracted"] = bool(prev["is_currently_contracted"] or is_active)
    return out


def user_has_folklore_recognition(
    user_id: Optional[int | Sequence[int]],
    codex_id: str,
    *,
    session_id: Optional[int] = None,
    conn: Any = None,
) -> bool:
    """Checks folklore recognition scoped strictly to `session_id` when provided.

    When `session_id` is passed (`> 0`), checks ONLY current-session `session_anomaly_records`
    (`field_log` at `verified`/`contained`, or any `contained_log`) with zero carryover from
    account-wide `user_folklore_codex`. When `session_id` is `None`, delegates to the
    account-wide `db.user_has_folklore_recognition` lookup for backward compatibility.
    """
    cid = str(codex_id or "").strip()
    if not cid:
        return False

    if session_id is not None and int(session_id) > 0:
        sid = int(session_id)
        for row in (db.get_session_anomaly_records(sid, record_type="contained_log", conn=conn) or ()):
            if isinstance(row, dict) and str(row.get("codex_id") or "").strip() == cid:
                return True
        for row in (db.get_session_anomaly_records(sid, record_type="field_log", conn=conn) or ()):
            if not isinstance(row, dict):
                continue
            if str(row.get("codex_id") or "").strip() != cid:
                continue
            stg = str(row.get("stage") or row.get("status") or "").strip().lower()
            if stg in ("verified", "contained"):
                return True
        return False

    if not user_id:
        return False
    return bool(db.user_has_folklore_recognition(user_id, cid, session_id=None, conn=conn))


def build_encyclopedia_payload(
    session_id: Optional[int] = None,
    user_id: Optional[int] = None,
    lang: Optional[str] = None,
    *,
    archive_mode: str = "session",
    debug_reveal_all: bool = False,
) -> Dict[str, Any]:
    """
    Builds the Model 1 progressive Folklore Encyclopedia & Session Field Log payload
    served via Web (`GET /api/codex/encyclopedia`).

    - `archive_mode="session"` (default): aggregates strictly current-session
      `session_anomaly_records` and current-session contracts (zero account carryover).
    - `archive_mode="account"`: reads lifetime `user_folklore_codex` and `user_patron_compendium`.
    - `debug_reveal_all`: strictly trusts the caller-passed operator flag (never reads raw
      `user_settings["debug_reveal_all_info"]`). Marks non-contained cards `debug_revealed: True`
      while preserving true `unlock_stage` (never falsifying `"contained"`).
    """
    sess = db.get_session(int(session_id)) if session_id else {}
    sess = sess or {}
    scen_key = str(sess.get("scenario") or "anomalous_incursions").lower()
    is_furry = "furry" in scen_key
    is_gore = "gore" in scen_key

    eff_uid = int(user_id or sess.get("host_user_id") or 0)
    settings = db.get_settings(eff_uid) if eff_uid > 0 else {}
    eff_mode = "account" if (str(archive_mode or "").strip().lower() == "account" or not (session_id and int(session_id) > 0)) else "session"
    eff_debug_reveal = bool(debug_reveal_all)
    eff_lang = _normalize_codex_lang(
        lang or (settings or {}).get("ui_language") or sess.get("narration_language") or sess.get("language") or "en"
    )

    user_unlocks: Dict[str, Dict[str, Any]] = {}
    contracted_codex_map: Dict[str, Dict[str, Any]] = {}
    part_uids: list = []

    if eff_mode == "session":
        if session_id and int(session_id) > 0:
            user_unlocks = _aggregate_session_folklore_unlocks(int(session_id))
            contracted_codex_map = _aggregate_session_contracted_codex_map(int(session_id))
    else:
        if session_id and int(session_id) > 0:
            part_uids = db.get_session_participant_user_ids(int(session_id), extra_user_id=eff_uid)
            for u_map in db.get_users_folklore_codex_batch(part_uids).values():
                for cid, row in u_map.items():
                    prev = user_unlocks.get(cid)
                    if not prev or _FOLKLORE_STAGE_RANK.get(str(row.get("unlock_stage")), 0) > _FOLKLORE_STAGE_RANK.get(
                        str(prev.get("unlock_stage")), 0
                    ):
                        user_unlocks[cid] = dict(row)
                    elif prev:
                        prev["times_sighted"] = max(int(prev.get("times_sighted") or 0), int(row.get("times_sighted") or 0))
                        prev["times_contained"] = max(int(prev.get("times_contained") or 0), int(row.get("times_contained") or 0))
                        prev["observed_moves"] = _merge_observed_moves(prev.get("observed_moves"), row.get("observed_moves"))
        elif eff_uid > 0:
            user_unlocks = db.get_user_folklore_codex(eff_uid)

        try:
            lookup_uids = list(part_uids) if part_uids else ([eff_uid] if eff_uid > 0 else [])
            if lookup_uids:
                contracted_codex_map = db.get_users_contracted_codex_map(lookup_uids)
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            contracted_codex_map = {}

    pools = load_procedural_pools()
    taboos_by_id = {t["taboo_id"]: t for t in (pools.get("taboo_rules_catalog") or [])}
    codex_raw_data = load_folklore_codex_data()
    taboo_locales_catalog = codex_raw_data.get("taboo_locales") or {}
    all_entries = get_folklore_codex_entries()
    traditions = [localize_folklore_tradition(tr, eff_lang) for tr in get_folklore_traditions()]
    tradition_label_by_key = {str(tr.get("key") or ""): str(tr.get("label") or "") for tr in traditions}

    undisc_subtitle = {
        "ms": "Rekod Cerita Rakyat Belum Ditemui",
        "pl": "Nieodkryty Wpis Folkloru",
        "zh": "未遭遇的民俗档案记录",
        "de": "Unentdeckter Folklore-Eintrag",
    }.get(eff_lang, "Unencountered Folklore Record")
    unver_lore_msg = {
        "ms": "[BELUM DISAHKAN — Lengkapkan Siasatan Peringkat 1 atau Imbasan untuk membuka Arkib Cerita Rakyat penuh]",
        "pl": "[NIEZWERYFIKOWANO — Ukończ Śledztwo Etapu 1 lub Skanowanie, aby odblokować pełne Archiwum Folkloru]",
        "zh": "[未核实 —— 完成第1阶段调查或扫描以解锁完整民俗档案]",
        "de": "[UNBESTÄTIGT — Schließe Untersuchung Stufe 1 oder Scan ab, um das vollständige Folklore-Archiv freizuschalten]",
    }.get(eff_lang, "[UNVERIFIED — Complete Stage 1 Investigation or Scan to unlock full Folklore Archive]")
    unver_short = {
        "ms": "[BELUM DISAHKAN]",
        "pl": "[NIEZWERYFIKOWANO]",
        "zh": "[未核实]",
        "de": "[UNBESTÄTIGT]",
    }.get(eff_lang, "[UNVERIFIED]")
    veiled_subtitle = _VEILED_SUBTITLE.get(eff_lang, _VEILED_SUBTITLE["en"])
    veiled_form_label = _VEILED_FORM_LABEL.get(eff_lang, _VEILED_FORM_LABEL["en"])
    veiled_tradition = _VEILED_TRADITION_LABEL.get(eff_lang, _VEILED_TRADITION_LABEL["en"])
    veiled_appearance = _VEILED_APPEARANCE.get(eff_lang, _VEILED_APPEARANCE["en"])
    veiled_name_fallback = _VEILED_NAME_FALLBACK.get(eff_lang, _VEILED_NAME_FALLBACK["en"])

    from mechanics.enemies.catalog import map_legacy_archetype_to_role

    codex_cards: List[Dict[str, Any]] = []
    discovered_count = 0
    verified_count = 0
    contained_count = 0

    for raw_entry in all_entries:
        entry = localize_folklore_entry(raw_entry, eff_lang)
        cid = str(entry["codex_id"])
        t_key_entry = str(entry["tradition_key"])
        loc_trad_label = tradition_label_by_key.get(t_key_entry) or str(entry["tradition"])
        u_row = user_unlocks.get(cid)
        c_pact_info = contracted_codex_map.get(cid) or {}
        is_contracted_ever = bool(c_pact_info.get("contracted_ever"))
        is_curr_contracted = bool(c_pact_info.get("is_currently_contracted"))
        max_pact_tier = int(c_pact_info.get("max_pact_tier") or 0)

        real_stage = str((u_row or {}).get("unlock_stage") or "undiscovered").strip().lower()
        if real_stage not in _FOLKLORE_STAGE_RANK:
            real_stage = "undiscovered"
        stage = "verified" if (is_contracted_ever and real_stage in ("undiscovered", "sighted")) else real_stage
        is_debug_revealed = bool(eff_debug_reveal and stage != "contained")

        if stage != "undiscovered":
            discovered_count += 1
        if stage in ("verified", "contained"):
            verified_count += 1
        if stage == "contained":
            contained_count += 1

        if stage == "undiscovered" and not eff_debug_reveal:
            raw_biomes = list(entry.get("biomes") or ["urban"])
            raw_times = list(entry.get("times") or ["night"])
            if eff_lang == "ms":
                b_str = ", ".join(_CODEX_BIOME_LABELS["ms"].get(b, b) for b in raw_biomes)
                tm_str = ", ".join(_CODEX_TIME_LABELS["ms"].get(tm, tm) for tm in raw_times)
                hint_str = f"Dikhabarkan di sektor {b_str} ({tm_str})."
            elif eff_lang == "pl":
                b_str = ", ".join(_CODEX_BIOME_LABELS["pl"].get(b, b) for b in raw_biomes)
                tm_str = ", ".join(_CODEX_TIME_LABELS["pl"].get(tm, tm) for tm in raw_times)
                hint_str = f"Pogłoski w sektorach {b_str} ({tm_str})."
            elif eff_lang == "zh":
                b_str = "、".join(_CODEX_BIOME_LABELS["zh"].get(b, b) for b in raw_biomes)
                tm_str = "、".join(_CODEX_TIME_LABELS["zh"].get(tm, tm) for tm in raw_times)
                hint_str = f"传闻出没于{b_str}区域（{tm_str}）。"
            elif eff_lang == "de":
                b_str = ", ".join(_CODEX_BIOME_LABELS["de"].get(b, b) for b in raw_biomes)
                tm_str = ", ".join(_CODEX_TIME_LABELS["de"].get(tm, tm) for tm in raw_times)
                hint_str = f"Gerüchten zufolge aktiv in: {b_str} ({tm_str})."
            else:
                hint_str = f"Rumored in {', '.join(raw_biomes)} sectors ({', '.join(raw_times)})."

            codex_cards.append({
                "codex_id": cid,
                "unlock_stage": "undiscovered",
                "debug_revealed": False,
                "is_discovered": False,
                "is_verified": False,
                "is_contained": False,
                "folklore_recognition_active": False,
                "name": "???",
                "canonical_name": "???",
                "subtitle": undisc_subtitle,
                "tradition_key": t_key_entry,
                "tradition": entry["tradition"],
                "tradition_label": loc_trad_label,
                "type": entry["type"],
                "form_label": "???",
                "min_tier": entry.get("min_tier", 1),
                "max_tier": entry.get("max_tier", 5),
                "biomes": list(entry.get("biomes") or []),
                "times": list(entry.get("times") or []),
                "hint": hint_str,
                "observed_moves": [],
                "contracted_ever": False,
                "is_currently_contracted": False,
                "max_pact_tier": 0,
            })
            continue

        appearance = (
            str(entry.get("furry_appearance_override") or entry.get("appearance") or "")
            if (is_furry and entry.get("type") == "entity")
            else str(entry.get("appearance") or "")
        )
        omen = (
            str(entry.get("gore_omen_override") or entry.get("sensory_omen") or "")
            if is_gore
            else str(entry.get("sensory_omen") or "")
        )
        anom_type_str = str(entry.get("type") or "entity")
        raw_base_taboo = dict(taboos_by_id.get(entry["taboo_id"], {}))
        has_localized_base_taboo = False
        if eff_lang in ("ms", "pl", "zh", "de"):
            tb_loc = ((taboo_locales_catalog.get(entry["taboo_id"]) or {}).get(eff_lang)) or {}
            if isinstance(tb_loc, dict):
                for tb_f in ("name", "taboo_rule", "containment_protocol"):
                    if tb_loc.get(tb_f):
                        raw_base_taboo[tb_f] = tb_loc[tb_f]
                        has_localized_base_taboo = True

        anchor_phrase = _resolve_type_anchor_phrase(anom_type_str, eff_lang)
        base_taboo = dict(raw_base_taboo)
        for tb_f in ("taboo_rule", "containment_protocol", "clue_hint", "backlash_note"):
            if isinstance(base_taboo.get(tb_f), str) and "{anchor_fixture}" in base_taboo[tb_f]:
                base_taboo[tb_f] = base_taboo[tb_f].replace("{anchor_fixture}", anchor_phrase)

        entry_loc_for_lang = (raw_entry.get("locales") or {}).get(eff_lang) or {}
        use_custom_rule = eff_lang == "en" or bool(entry_loc_for_lang.get("custom_taboo_rule")) or not has_localized_base_taboo
        use_custom_proto = eff_lang == "en" or bool(entry_loc_for_lang.get("custom_protocol")) or not has_localized_base_taboo
        t_rule = str((entry.get("custom_taboo_rule") if use_custom_rule else "") or base_taboo.get("taboo_rule") or "").replace(
            "{anchor_fixture}", anchor_phrase
        )
        t_proto = str((entry.get("custom_protocol") if use_custom_proto else "") or base_taboo.get("containment_protocol") or "").replace(
            "{anchor_fixture}", anchor_phrase
        )

        is_ver = stage in ("verified", "contained")
        show_full = is_ver or eff_debug_reveal
        disguise_prof = entry.get("disguise_profile") if isinstance(entry.get("disguise_profile"), dict) else {}
        is_disguised_entry = bool(disguise_prof)
        mask_disguised = (not show_full) and is_disguised_entry

        t_sighted = int((u_row or {}).get("times_sighted") or (1 if stage != "undiscovered" else 0))
        t_contained = int((u_row or {}).get("times_contained") or (1 if stage == "contained" else 0))
        omen_rule_str = (entry.get("omen_paradox") or {}).get("rule_summary", "") if show_full else ""
        relic_prof = entry.get("relic_gear_profile") if isinstance(entry.get("relic_gear_profile"), dict) else {}
        disp_name = entry.get("display_name") or entry["canonical_name"]

        if mask_disguised:
            cover_alias = str(disguise_prof.get("disguise_alias") or veiled_name_fallback).strip()
            card_name = cover_alias
            card_canonical_name = cover_alias
            card_subtitle = veiled_subtitle
            card_trad_key = "unknown"
            card_tradition = veiled_tradition
            card_trad_label = veiled_tradition
            card_form = "unknown"
            card_form_label = veiled_form_label
            card_appearance = str(disguise_prof.get("cover_desc") or veiled_appearance) if eff_lang == "en" else veiled_appearance
        else:
            card_name = disp_name
            card_canonical_name = entry["canonical_name"]
            card_subtitle = entry["subtitle"]
            card_trad_key = t_key_entry
            card_tradition = entry["tradition"]
            card_trad_label = loc_trad_label
            card_form = entry["form"]
            card_form_label = entry["form_label"]
            card_appearance = appearance

        if show_full:
            combat_arch = str((entry.get("combat_profile") or {}).get("archetype") or "Stalker")
            combat_role = map_legacy_archetype_to_role(combat_arch)
            sig_move_name, fallback_wp = _get_folklore_canonical_move_and_weapon(cid, str(entry.get("form") or ""))
            obs_moves = _merge_observed_moves(
                (u_row or {}).get("observed_moves"),
                [sig_move_name] if sig_move_name else [],
            )
            wp_profile = dict(relic_prof) if relic_prof else (dict(fallback_wp) if fallback_wp else None)
            relic_name = str(relic_prof.get("display_name") or relic_prof.get("name") or (fallback_wp or {}).get("name") or "")
            prim_elem_out = _canonicalize_element(entry.get("primary_element"))
            weak_out = _canonicalize_element_list(entry.get("weaknesses"))
            res_out = _canonicalize_element_list(entry.get("resistances"))
            imm_out = _canonicalize_element_list(entry.get("immunities"))
        else:
            combat_arch = "???"
            combat_role = "unknown"
            obs_moves = []
            wp_profile = None
            relic_name = ""
            prim_elem_out = "unknown"
            weak_out = []
            res_out = []
            imm_out = []

        card_codex_id = (
            f"veiled-{hashlib.sha256(cid.encode('utf-8')).hexdigest()[:10]}"
            if mask_disguised
            else cid
        )

        card = {
            "codex_id": card_codex_id,
            "unlock_stage": stage,
            "debug_revealed": is_debug_revealed,
            "is_discovered": stage != "undiscovered",
            "is_verified": is_ver,
            "is_contained": stage == "contained",
            "folklore_recognition_active": is_ver,
            "times_sighted": t_sighted,
            "sightings_count": t_sighted,
            "times_contained": t_contained,
            "contained_count": t_contained,
            "name": card_name,
            "canonical_name": card_canonical_name,
            "subtitle": card_subtitle,
            "tradition_key": card_trad_key,
            "tradition": card_tradition,
            "tradition_label": card_trad_label,
            "uniqueness": entry.get("uniqueness", "species") if show_full else "unknown",
            "type": "unknown" if mask_disguised else entry["type"],
            "form": card_form,
            "form_label": card_form_label,
            "disposition": entry["disposition"] if show_full else "unknown",
            "temperament": entry.get("non_hostile_temperament", "") if show_full else "unknown",
            "non_hostile_temperament": entry.get("non_hostile_temperament", "") if show_full else "",
            "min_tier": 0 if mask_disguised else entry.get("min_tier", 1),
            "max_tier": 0 if mask_disguised else entry.get("max_tier", 5),
            "biomes": [] if mask_disguised else list(entry.get("biomes") or []),
            "times": [] if mask_disguised else list(entry.get("times") or []),
            "appearance": card_appearance,
            "sensory_omen": omen,
            "lore_summary": entry["lore_summary"] if show_full else unver_lore_msg,
            "physicality": entry["physicality"] if show_full else "unknown",
            "sapience": entry["sapience"] if show_full else "unknown",
            "primary_element": prim_elem_out,
            "weaknesses": weak_out,
            "resistances": res_out,
            "immunities": imm_out,
            "combat_archetype": combat_arch,
            "combat_role": combat_role,
            "observed_moves": obs_moves,
            "taboo_name": base_taboo.get("name", "Folklore Taboo") if show_full else unver_short,
            "taboo_rule": t_rule if show_full else unver_short,
            "containment_protocol": t_proto if show_full else unver_short,
            "appeasement_tags": list(entry.get("appeasement_tags") or []) if show_full else [],
            "has_disguise": is_disguised_entry if show_full else False,
            "disguise_alias": str(disguise_prof.get("disguise_alias") or "") if show_full else "",
            "has_tether": bool(entry.get("tether_profile")) if show_full else False,
            "tether_vessel": (entry.get("tether_profile") or {}).get("vessel_name", "") if show_full else "",
            "has_dialogue_trap": bool(entry.get("dialogue_trap")) if show_full else False,
            "has_omen_paradox": bool(entry.get("omen_paradox")) if show_full else False,
            "omen_paradox_summary": omen_rule_str if show_full else "",
            "omen_paradox_rule": omen_rule_str if show_full else "",
            "relic_gear_name": relic_name,
            "weapon_relic_profile": wp_profile,
            "contracted_ever": is_contracted_ever,
            "is_currently_contracted": is_curr_contracted,
            "max_pact_tier": max_pact_tier,
        }
        codex_cards.append(card)

    true_totals_by_tradition: Dict[str, int] = {}
    disguised_codex_ids: Set[str] = set()
    for raw_e in all_entries:
        tk = str(raw_e.get("tradition_key") or "")
        true_totals_by_tradition[tk] = true_totals_by_tradition.get(tk, 0) + 1
        if isinstance(raw_e.get("disguise_profile"), dict) and raw_e.get("disguise_profile"):
            disguised_codex_ids.add(str(raw_e.get("codex_id") or "").strip())

    enriched_traditions: List[Dict[str, Any]] = []
    for tr in traditions:
        t_key = str(tr.get("key") or "")
        t_cards = [c for c in codex_cards if c.get("tradition_key") == t_key]
        enriched_traditions.append({
            **tr,
            "total": true_totals_by_tradition.get(t_key, 0),
            "discovered": sum(1 for c in t_cards if c.get("unlock_stage") != "undiscovered"),
            "contained": sum(1 for c in t_cards if c.get("unlock_stage") == "contained"),
        })

    field_log: List[Dict[str, Any]] = []
    for fl_row in reversed(list(sess.get("anomaly_field_log") or [])):
        if not isinstance(fl_row, dict):
            continue
        stg = str(fl_row.get("stage") or fl_row.get("status") or "sighted").strip().lower()
        is_fl_ver = (stg in ("verified", "contained")) or eff_debug_reveal
        fl_entry = dict(fl_row)
        fl_cid = str(fl_entry.get("codex_id") or "").strip()
        is_fl_disguised = bool(fl_entry.get("is_disguised")) or (not is_fl_ver and fl_cid in disguised_codex_ids)
        if is_fl_disguised and not eff_debug_reveal:
            # Disguised sightings must not leak canonical identity, origin flags, slug IDs, or elements
            raw_bp_id = str(fl_entry.get("blueprint_id") or "")
            opaque_bp_id = (
                f"veiled-{hashlib.sha256(raw_bp_id.encode('utf-8')).hexdigest()[:10]}"
                if raw_bp_id
                else ""
            )
            fl_entry = {
                k: v for k, v in fl_entry.items()
                if k not in (
                    "codex_id", "true_name", "canonical_name", "form", "form_label", "tradition",
                    "taboo_rule", "containment_protocol", "weaknesses", "resistances", "immunities",
                    "primary_element", "is_canonical_folklore", "observed_moves", "blueprint_id",
                )
            }
            fl_entry["codex_id"] = ""
            fl_entry["blueprint_id"] = opaque_bp_id
            fl_entry["primary_element"] = "unknown"
            fl_entry["weaknesses"] = []
            fl_entry["resistances"] = []
            fl_entry["immunities"] = []
            fl_entry["taboo_rule"] = unver_short
            fl_entry["containment_protocol"] = unver_short
            fl_entry["name"] = str(fl_entry.get("public_name") or fl_entry.get("name") or veiled_name_fallback)
        elif not is_fl_ver:
            # Sighted / rewound unverified encounters must not leak taboo rules, protocols, or elemental charts
            fl_entry["primary_element"] = "unknown"
            fl_entry["taboo_rule"] = unver_short
            fl_entry["containment_protocol"] = unver_short
            fl_entry["weaknesses"] = []
            fl_entry["resistances"] = []
            fl_entry["immunities"] = []
        else:
            if "primary_element" in fl_entry and fl_entry["primary_element"] is not None:
                fl_entry["primary_element"] = _canonicalize_element(fl_entry["primary_element"])
            fl_entry["weaknesses"] = _canonicalize_element_list(fl_entry.get("weaknesses"))
            fl_entry["resistances"] = _canonicalize_element_list(fl_entry.get("resistances"))
            fl_entry["immunities"] = _canonicalize_element_list(fl_entry.get("immunities"))
        field_log.append(fl_entry)
    vault_log = list(reversed(list(sess.get("contained_anomalies_log") or sess.get("anomalous_vault_log") or [])))
    requisitions = list(sess.get("anomalous_vault_requisitions") or [])
    site_registry: Dict[str, Any] = {}
    if scenario_data.is_anomalous_incursions_scenario(scen_key) or scenario_data.is_anomalous_high_school_scenario(scen_key):
        try:
            from mechanics.world.anomalies.sites.domain_rules import build_site_registry_payload
            site_registry = build_site_registry_payload(
                session_id=session_id,
                lang=eff_lang,
                debug_reveal_all=eff_debug_reveal,
            )
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            site_registry = {}

    return {
        "scenario": scen_key,
        "archive_mode": eff_mode,
        "total_folklore_count": len(all_entries),
        "discovered_count": discovered_count,
        "codex_discovered_count": discovered_count,
        "verified_count": verified_count,
        "contained_count": contained_count,
        "traditions": enriched_traditions,
        "folklore_codex": codex_cards,
        "codex_entries": codex_cards,
        "field_log": field_log,
        "vault_log": vault_log,
        "vault_requisitions": requisitions,
        "site_registry": site_registry,
    }
