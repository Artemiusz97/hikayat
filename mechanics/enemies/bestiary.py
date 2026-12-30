"""Cross-genre Bestiary progression and Model 1 dual-layer payload builder (5 locales).

Pure Layer-2 module: zero direct imports from `db/`, `services/`, `api/`, or `fastapi`.
"""
from __future__ import annotations

import json
from typing import Any, Mapping

from content.data_paths import load_enemies_catalog
from mechanics.enemies.catalog import list_species_for_genre, resolve_enemy_genre_family

_SUPPORTED_LOCALES: tuple[str, ...] = ("en", "pl", "ms", "de", "zh")

BESTIARY_STAGE_RANK: dict[str, int] = {
    "undiscovered": 0,
    "sighted": 1,
    "analyzed": 2,
    "mastered": 3,
}

BESTIARY_TAB_LABELS: dict[str, dict[str, str]] = {
    "bestiary": {
        "en": "Bestiary",
        "pl": "Bestiariusz",
        "ms": "Bestiari",
        "de": "Bestiarium",
        "zh": "怪物图鉴",
    },
    "threat_dossier": {
        "en": "Threat Dossier",
        "pl": "Akta Zagrożeń",
        "ms": "Dosier Ancaman",
        "de": "Bedrohungsdossier",
        "zh": "威胁档案",
    },
    "hostile_factions": {
        "en": "Hostile Factions",
        "pl": "Wrogie Frakcje",
        "ms": "Puak Bermusuhan",
        "de": "Feindliche Fraktionen",
        "zh": "敌对势力",
    },
    "adversaries": {
        "en": "Adversaries",
        "pl": "Przeciwnicy",
        "ms": "Lawan",
        "de": "Widersacher",
        "zh": "对手名录",
    },
}

BESTIARY_STAGE_LABELS: dict[str, dict[str, str]] = {
    "undiscovered": {"en": "Undiscovered", "pl": "Nieodkryty", "ms": "Belum Ditemui", "de": "Unentdeckt", "zh": "未发现"},
    "sighted": {"en": "Sighted", "pl": "Zauważony", "ms": "Dikesan", "de": "Gesichtet", "zh": "已目击"},
    "analyzed": {"en": "Analyzed", "pl": "Przeanalizowany", "ms": "Dianalisis", "de": "Analysiert", "zh": "已解析"},
    "mastered": {"en": "Mastered", "pl": "Opanowany", "ms": "Dikuasai", "de": "Gemeistert", "zh": "已精通"},
}

BESTIARY_ARCHIVE_MODE_LABELS: dict[str, dict[str, str]] = {
    "session": {"en": "This Campaign", "pl": "Ta Kampania", "ms": "Kempen Ini", "de": "Diese Kampagne", "zh": "本次战役"},
    "account": {"en": "Account Archive", "pl": "Archiwum Konta", "ms": "Arkib Akaun", "de": "Konto-Archiv", "zh": "账号档案"},
}

BESTIARY_ELEMENT_LABELS: dict[str, dict[str, str]] = {
    "physical": {"en": "Physical", "pl": "Fizyczne", "ms": "Fizikal", "de": "Physisch", "zh": "物理"},
    "ballistic": {"en": "Ballistic", "pl": "Balistyczne", "ms": "Balistik", "de": "Ballistisch", "zh": "实弹"},
    "explosive": {"en": "Explosive", "pl": "Wybuchowe", "ms": "Letupan", "de": "Explosiv", "zh": "爆炸"},
    "energy": {"en": "Energy", "pl": "Energia", "ms": "Tenaga", "de": "Energie", "zh": "能量"},
    "fire": {"en": "Fire", "pl": "Ogień", "ms": "Api", "de": "Feuer", "zh": "火"},
    "water": {"en": "Water", "pl": "Woda", "ms": "Air", "de": "Wasser", "zh": "水"},
    "wind": {"en": "Wind", "pl": "Wiatr", "ms": "Angin", "de": "Wind", "zh": "风"},
    "earth": {"en": "Earth", "pl": "Ziemia", "ms": "Tanah", "de": "Erde", "zh": "土"},
    "ice": {"en": "Ice", "pl": "Lód", "ms": "Ais", "de": "Eis", "zh": "冰"},
    "electric": {"en": "Electric", "pl": "Elektryczność", "ms": "Elektrik", "de": "Elektro", "zh": "雷电"},
    "bio": {"en": "Bio", "pl": "Bio", "ms": "Bio", "de": "Bio", "zh": "生化"},
    "arcane": {"en": "Arcane", "pl": "Tajemne", "ms": "Arkan", "de": "Arkan", "zh": "奥术"},
    "holy": {"en": "Holy", "pl": "Święte", "ms": "Suci", "de": "Heilig", "zh": "神圣"},
    "dark": {"en": "Dark", "pl": "Mrok", "ms": "Gelap", "de": "Dunkel", "zh": "暗影"},
    "psychic": {"en": "Psychic", "pl": "Psychiczne", "ms": "Psikik", "de": "Psionisch", "zh": "灵能"},
}


def _norm_lang(lang: str) -> str:
    code = str(lang or "en").lower().strip().split("-")[0][:2]
    return code if code in _SUPPORTED_LOCALES else "en"


def _parse_list_field(record: Mapping[str, Any], primary_key: str, json_key: str) -> list[str]:
    raw = record.get(primary_key)
    if raw is None:
        raw_json = record.get(json_key)
        if isinstance(raw_json, str) and raw_json.strip():
            try:
                raw = json.loads(raw_json)
            except ValueError:
                raw = []
    if not isinstance(raw, (list, tuple, set)):
        return []
    out: list[str] = []
    seen: set[str] = set()
    for item in raw:
        val = str(item or "").strip()
        if val and val not in seen:
            seen.add(val)
            out.append(val)
    return out


def compute_bestiary_stage(record: Mapping[str, Any] | None) -> str:
    """Compute canonical Bestiary progression stage (`undiscovered`..`mastered`).

    Promotes to `mastered` when `times_defeated + times_pacified >= 3` OR
    (`highest_tier_seen >= 3` and `times_defeated + times_pacified >= 1` and `rank >= 2`).
    """
    if not isinstance(record, Mapping) or not record:
        return "undiscovered"

    times_sighted = max(0, int(record.get("times_sighted", 0) or 0))
    times_defeated = max(0, int(record.get("times_defeated", 0) or 0))
    times_pacified = max(0, int(record.get("times_pacified", 0) or 0))
    highest_tier = max(0, int(record.get("highest_tier_seen", 0) or 0))
    unlock_stage = str(record.get("unlock_stage") or "").strip().lower()
    rank = BESTIARY_STAGE_RANK.get(unlock_stage, 0)
    total_resolved = times_defeated + times_pacified

    if rank >= 3 or total_resolved >= 3 or (highest_tier >= 3 and total_resolved >= 1 and rank >= 2):
        return "mastered"
    if rank >= 2:
        return "analyzed"
    if rank >= 1 or times_sighted > 0 or total_resolved > 0:
        return "sighted"
    return "undiscovered"


def _localize_species_meta(sp: Mapping[str, Any], lang: str) -> tuple[str, str]:
    locales = sp.get("locales") if isinstance(sp.get("locales"), Mapping) else {}
    entry = locales.get(lang) or locales.get("en")
    if isinstance(entry, Mapping):
        name = str(entry.get("name") or sp.get("display_name") or sp.get("species_id") or "Unknown").strip()
        lore = str(entry.get("lore") or "").strip()
        return name, lore
    return str(sp.get("display_name") or sp.get("species_id") or "Unknown").strip(), ""


def _localize_salvage_names(sp: Mapping[str, Any], lang: str) -> list[str]:
    cc = sp.get("combat_chassis") if isinstance(sp.get("combat_chassis"), Mapping) else {}
    out: list[str] = []
    for drop in cc.get("salvage_drops") or ():
        if not isinstance(drop, Mapping):
            continue
        loc = drop.get("locales") if isinstance(drop.get("locales"), Mapping) else {}
        label = str(loc.get(lang) or loc.get("en") or drop.get("name") or "").strip()
        if label:
            out.append(label)
    return out


def _localize_elements(elements: list[str], lang: str) -> list[str]:
    return [
        BESTIARY_ELEMENT_LABELS.get(e.lower(), {}).get(lang, e.title())
        for e in elements
    ]


def build_bestiary_payload(
    scenario: str,
    records_by_species: Mapping[str, Mapping[str, Any]],
    *,
    archive_mode: str = "session",
    include_all_genres: bool = False,
    lang: str = "en",
) -> dict[str, Any]:
    """Build a Fog-of-War-safe Bestiary payload supporting `session` vs `account` modes and 5 locales."""
    eff_lang = _norm_lang(lang)
    eff_mode = "account" if str(archive_mode or "session").strip().lower() == "account" else "session"
    genre_family = resolve_enemy_genre_family(scenario)

    catalog = load_enemies_catalog()
    meta = catalog.get("meta") if isinstance(catalog.get("meta"), Mapping) else {}
    tab_keys = meta.get("bestiary_tab_keys") if isinstance(meta.get("bestiary_tab_keys"), Mapping) else {}
    tab_key = str(tab_keys.get(genre_family) or "bestiary")
    tab_label = BESTIARY_TAB_LABELS.get(tab_key, BESTIARY_TAB_LABELS["bestiary"]).get(eff_lang, "Bestiary")
    stage_labels = {k: v[eff_lang] for k, v in BESTIARY_STAGE_LABELS.items()}
    archive_label = BESTIARY_ARCHIVE_MODE_LABELS[eff_mode][eff_lang]
    element_labels = {k: v[eff_lang] for k, v in BESTIARY_ELEMENT_LABELS.items()}

    if include_all_genres:
        species_by_id = catalog.get("species_by_id") if isinstance(catalog.get("species_by_id"), Mapping) else {}
        species_pool = [dict(sp) for sp in species_by_id.values() if isinstance(sp, Mapping)]
        species_pool.sort(key=lambda s: (str(s.get("genre_family") or ""), str(s.get("species_id") or "")))
    else:
        species_pool = list_species_for_genre(genre_family)

    entries: list[dict[str, Any]] = []
    discovered_count = 0
    sighted_count = 0
    analyzed_count = 0
    mastered_count = 0

    for sp in species_pool:
        sid = str(sp.get("species_id") or "").strip()
        if not sid:
            continue
        rec = records_by_species.get(sid) if isinstance(records_by_species, Mapping) else None
        stage = compute_bestiary_stage(rec)
        phys = sp.get("physiology") if isinstance(sp.get("physiology"), Mapping) else {}
        nature = sp.get("nature") if isinstance(sp.get("nature"), Mapping) else {}
        cc = sp.get("combat_chassis") if isinstance(sp.get("combat_chassis"), Mapping) else {}
        biomes = [str(b) for b in (nature.get("biomes") or ())]

        if stage == "undiscovered":
            entries.append({
                "species_id": sid,
                "genre_family": str(sp.get("genre_family") or genre_family),
                "unlock_stage": "undiscovered",
                "stage_label": stage_labels["undiscovered"],
                "is_discovered": False,
                "name": "???",
                "lore": "",
                "biomes": biomes,
                "body_plan": "unknown",
                "gear_mode": "unknown",
                "size_class": "unknown",
                "locomotion": "unknown",
                "times_sighted": 0,
                "times_defeated": 0,
                "times_pacified": 0,
                "highest_tier_seen": 0,
                "weaknesses": [],
                "resistances": [],
                "immunities": [],
                "weakness_labels": [],
                "resistance_labels": [],
                "immunity_labels": [],
                "allowed_roles": [],
                "observed_moves": [],
                "salvage_drops": [],
                "mastery_perk_active": False,
            })
            continue

        discovered_count += 1
        if stage == "sighted":
            sighted_count += 1
        elif stage == "analyzed":
            analyzed_count += 1
        else:
            mastered_count += 1

        sp_name, sp_lore = _localize_species_meta(sp, eff_lang)
        rec_map: Mapping[str, Any] = rec if isinstance(rec, Mapping) else {}
        t_sighted = max(0, int(rec_map.get("times_sighted", 0) or 0))
        t_defeated = max(0, int(rec_map.get("times_defeated", 0) or 0))
        t_pacified = max(0, int(rec_map.get("times_pacified", 0) or 0))
        h_tier = max(0, int(rec_map.get("highest_tier_seen", 0) or 0))

        is_analyzed = stage in ("analyzed", "mastered")
        is_mastered = stage == "mastered"

        weaknesses = _parse_list_field(rec_map, "discovered_weaknesses", "discovered_weaknesses_json") if is_analyzed else []
        resistances = _parse_list_field(rec_map, "discovered_resistances", "discovered_resistances_json") if is_analyzed else []
        immunities = _parse_list_field(rec_map, "discovered_immunities", "discovered_immunities_json") if is_analyzed else []
        observed_moves = _parse_list_field(rec_map, "discovered_moves", "discovered_moves_json") if is_analyzed else []

        allowed_roles = (
            sorted(str(r) for r in (cc.get("allowed_roles") or {}).keys())
            if (is_analyzed and isinstance(cc.get("allowed_roles"), Mapping))
            else []
        )
        salvage_names = _localize_salvage_names(sp, eff_lang) if is_mastered else []

        entries.append({
            "species_id": sid,
            "genre_family": str(sp.get("genre_family") or genre_family),
            "unlock_stage": stage,
            "stage_label": stage_labels[stage],
            "is_discovered": True,
            "name": sp_name,
            "lore": sp_lore,
            "biomes": biomes,
            "body_plan": str(phys.get("body_plan") or "humanoid"),
            "gear_mode": str(cc.get("gear_mode") or "armed"),
            "size_class": str(phys.get("size_class") or "medium"),
            "locomotion": str(phys.get("locomotion") or "bipedal"),
            "times_sighted": t_sighted,
            "times_defeated": t_defeated,
            "times_pacified": t_pacified,
            "highest_tier_seen": h_tier,
            "weaknesses": weaknesses,
            "resistances": resistances,
            "immunities": immunities,
            "weakness_labels": _localize_elements(weaknesses, eff_lang),
            "resistance_labels": _localize_elements(resistances, eff_lang),
            "immunity_labels": _localize_elements(immunities, eff_lang),
            "allowed_roles": allowed_roles,
            "observed_moves": observed_moves,
            "salvage_drops": salvage_names,
            # Mastery combat recognition perk is strictly current-session only (zero account carryover).
            "mastery_perk_active": bool(is_mastered and eff_mode == "session"),
        })

    return {
        "archive_mode": eff_mode,
        "archive_mode_label": archive_label,
        "genre_family": genre_family,
        "include_all_genres": bool(include_all_genres),
        "lang": eff_lang,
        "tab_key": tab_key,
        "tab_label": tab_label,
        "stage_labels": stage_labels,
        "element_labels": element_labels,
        "total_count": len(entries),
        "discovered_count": discovered_count,
        "sighted_count": sighted_count,
        "analyzed_count": analyzed_count,
        "mastered_count": mastered_count,
        "entries": entries,
    }


__all__ = [
    "BESTIARY_ARCHIVE_MODE_LABELS",
    "BESTIARY_ELEMENT_LABELS",
    "BESTIARY_STAGE_LABELS",
    "BESTIARY_STAGE_RANK",
    "BESTIARY_TAB_LABELS",
    "build_bestiary_payload",
    "compute_bestiary_stage",
]
