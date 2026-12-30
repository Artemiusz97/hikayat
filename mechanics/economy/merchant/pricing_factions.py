"""Merchant pricing math, resale arbitrage guards, and anomalous faction shop contexts.

Belongs here: dual-axis balanced pricing, charisma/haggle/faction discounts, resale payout rules, and quartermaster validation. Does not belong here: full shop generation or rumor persistence.
"""
from __future__ import annotations

import json
import threading
from typing import Any, Dict, Mapping, Optional, Sequence, Tuple

import db
from content import scenario_data

from .folklore_stock import _apply_world_event_shop_multiplier

SCHOOL_MART_STUDENT_DISCOUNT_PCT = 20
ONLINE_GENERAL_DELIVERY_MULT = 1.20
_HAGGLE_RNG_LOCK = threading.Lock()

CURSED_RELIC_FENCE_ARCHETYPES: frozenset[str] = frozenset({
    "black_market", "smuggler", "syndicate_fence", "cult_apotheca", "spirit_curio",
    "bazaar_ghoul_curio_stall", "crossroads_bazaar_merchant", "kitsune_spirit_merchant", "bunian_pusaka_merchant",
})
_CURSED_RELIC_FENCE_FACTIONS: frozenset[str] = frozenset({"clandestine_faction", "cult_faction"})

_SPECIALIST_WEAPON_ARCHETYPES: frozenset[str] = frozenset({"weapon_merchant", "black_market", "bazaar_empu_pusaka_stall", "bunian_pusaka_merchant"})
_SPECIALIST_ARMOR_ARCHETYPES: frozenset[str] = frozenset({"armor_merchant", "black_market", "ranger_station_outfitter"})
_SPECIALIST_CLOTHES_ARCHETYPES: frozenset[str] = frozenset({"clothes_merchant", "brand_clothes_merchant", "adult_store_merchant", "bazaar_songket_silk_stall"})
_SPECIALIST_GIFT_ARCHETYPES: frozenset[str] = frozenset({"accessories_merchant", "gift_merchant", "bazaar_kagura_mask_stall", "bazaar_ghoul_curio_stall", "night_market_merchant"})
_SPECIALIST_CONSUMABLE_ARCHETYPES: frozenset[str] = frozenset({"potion_merchant", "food_merchant", "cafe_merchant", "restaurant_merchant", "tavern_merchant", "convenience_merchant", "bazaar_foxfire_tea_stall", "bazaar_cempaka_kuih_stall"})
_SPECIALIST_ARCANE_ARCHETYPES: frozenset[str] = frozenset({"spellbook_merchant", "magic_merchant", "kitsune_spirit_merchant", "bazaar_inari_ofuda_stall", "crossroads_bazaar_merchant"})

_ITEM_TYPE_ALIASES: dict[str, str] = {
    "weapon": "main weapon", "headwear": "head", "facewear": "face", "eyewear": "face",
    "mask": "face", "top": "outer top", "outerwear": "outer top", "tactical": "consumable",
}

_CRAFT_BUYER_GROUPS: tuple[tuple[str, frozenset[str], frozenset[str], tuple[str, ...], dict[str, str]], ...] = (
    ("weapon", frozenset({"main weapon", "off-hand weapon", "shield"}), _SPECIALIST_WEAPON_ARCHETYPES, ("weapon", "smith", "armory", "forge", "pusaka"), {
        "en": "Weaponsmith pays +20%", "pl": "Płatnerz / Kowal płaci +20%", "ms": "Tukang Senjata bayar +20%",
        "de": "Waffenschmied zahlt +20%", "zh": "武器匠收购价 +20%",
    }),
    ("armor", frozenset({"armor", "head", "face", "gloves", "shoes", "shield"}), _SPECIALIST_ARMOR_ARCHETYPES, ("armor", "armory", "outfitter", "aegis", "shield"), {
        "en": "Armorer pays +20%", "pl": "Zbrojmistrz płaci +20%", "ms": "Pembuat Perisai bayar +20%",
        "de": "Rüstungsschmied zahlt +20%", "zh": "防具商收购价 +20%",
    }),
    ("clothes", frozenset({"outer top", "inner top", "bottom", "clothing", "bra", "underwear", "lingerie"}), _SPECIALIST_CLOTHES_ARCHETYPES, ("cloth", "boutique", "tailor", "apparel", "silk", "fashion", "songket"), {
        "en": "Clothier / Boutique pays +20%", "pl": "Krawiec / Butik płaci +20%", "ms": "Butik Pakaian bayar +20%",
        "de": "Schneider / Boutique zahlt +20%", "zh": "服饰店收购价 +20%",
    }),
    ("gifts", frozenset({"accessory", "gift", "novelty"}), _SPECIALIST_GIFT_ARCHETYPES, ("accessor", "gift", "curio", "bijoux", "mask", "market"), {
        "en": "Gift / Curio Shop pays +20%", "pl": "Sklep z prezentami / osobliwościami płaci +20%", "ms": "Kedai Cenderahati / Kurio bayar +20%",
        "de": "Geschenk- / Kuriositätenladen zahlt +20%", "zh": "礼品/奇物店收购价 +20%",
    }),
    ("consumable", frozenset({"potion", "remedy", "elixir", "coating", "throwable", "food", "drink", "consumable"}), _SPECIALIST_CONSUMABLE_ARCHETYPES, ("apothecary", "alchemist", "potion", "bakery", "cafe", "restaurant", "tavern", "tea", "kuih", "konbini", "convenience"), {
        "en": "Apothecary / Provisioner pays +20%", "pl": "Aptekarz / Zaopatrzeniowiec płaci +20%", "ms": "Apotek / Kedai Makan bayar +20%",
        "de": "Apotheker / Proviantladen zahlt +20%", "zh": "药剂/补给店收购价 +20%",
    }),
    ("arcane", frozenset({"spellbook"}), _SPECIALIST_ARCANE_ARCHETYPES, ("scribe", "magic", "arcane", "ofuda", "kitsune", "mystic"), {
        "en": "Arcane Scribe / Mystic Shop pays +20%", "pl": "Skryba / Sklep mistyczny płaci +20%", "ms": "Penulis Arkana / Kedai Mistik bayar +20%",
        "de": "Arkaner Schreiber / Mystikladen zahlt +20%", "zh": "奥术抄写师/神秘商店收购价 +20%",
    }),
)

_CURSED_RELIC_REFUSAL_MSGS: dict[str, str] = {
    "en": "Ordinary shops refuse unpurified cursed relics. Purify it at a Workshop or Shrine, or fence it at a Black Market, Cult, or Spirit Curio stall.",
    "pl": "Zwykłe sklepy odmawiają skupu nieoczyszczonych przeklętych reliktów. Oczyść go w warsztacie lub świątyni albo sprzedaj na czarnym rynku, w kulcie lub na stoisku duchowych osobliwości.",
    "ms": "Kedai biasa menolak relik terkutuk yang belum disucikan. Sucikan di Bengkel atau Tokong, atau jual di Pasaran Gelap, Kultus, atau gerai Kurio Roh.",
    "de": "Normale Läden lehnen ungereinigte verfluchte Relikte ab. Reinige es in einer Werkstatt oder an einem Schrein oder verkaufe es auf dem Schwarzmarkt, bei einem Kult oder an einem Geist-Kuriositätenstand.",
    "zh": "普通商店拒收未净化的诅咒遗物。请前往工坊或神龛净化，或在黑市、教团或灵异奇物摊出手。",
}

_HAGGLE_MESSAGES: dict[str, dict[str, str]] = {
    "blocked_locked": {"en": "The merchant already gave their final offer for today.", "pl": "Kupiec podał już dziś swoją ostateczną ofertę.", "ms": "Pedagang sudah memberi tawaran terakhir untuk hari ini.", "de": "Der Händler hat sein letztes Angebot für heute bereits abgegeben.", "zh": "商人今天已经给出了最终报价。"},
    "blocked_exhausted": {"en": "No haggle attempts remain for today.", "pl": "Nie masz już dziś prób targowania.", "ms": "Tiada percubaan tawar-menawar yang tinggal hari ini.", "de": "Für heute sind keine Feilschversuche mehr übrig.", "zh": "今天的议价次数已用完。"},
    "crit_success": {"en": "{name} drives a masterwork bargain! Discount rose to -{disc}% (+5 Patronage).", "pl": "{name} dobija świetnego targu! Rabat wzrósł do -{disc}% (+5 Patronatu).", "ms": "{name} berjaya tawar-menawar dengan hebat! Diskaun naik ke -{disc}% (+5 Patronage).", "de": "{name} handelt meisterhaft! Rabatt auf -{disc}% erhöht (+5 Kundschaft).", "zh": "{name}议价大获成功！折扣提升至 -{disc}%（声望 +5）。"},
    "success": {"en": "{name} haggles skillfully! Discount rose to -{disc}% (+3 Patronage).", "pl": "{name} zręcznie się targuje! Rabat wzrósł do -{disc}% (+3 Patronatu).", "ms": "{name} tawar-menawar dengan cekap! Diskaun naik ke -{disc}% (+3 Patronage).", "de": "{name} feilscht geschickt! Rabatt auf -{disc}% erhöht (+3 Kundschaft).", "zh": "{name}成功压低了价格！折扣提升至 -{disc}%（声望 +3）。"},
    "partial_success": {"en": "{name} edges out -{disc}%, but the merchant calls it the final offer for today.", "pl": "{name} wywalczył -{disc}%, ale kupiec uznaje to za ostateczną ofertę na dziś.", "ms": "{name} memperoleh -{disc}%, tetapi pedagang menganggapnya tawaran terakhir hari ini.", "de": "{name} erzielt -{disc}%, doch der Händler nennt es das letzte Angebot für heute.", "zh": "{name}争到了 -{disc}% 折扣，但商人表示这是今天的最终报价。"},
    "fail": {"en": "{name}'s haggling falls flat. Prices stay unchanged.", "pl": "Targowanie {name} nie przyniosło efektu. Ceny bez zmian.", "ms": "Tawar-menawar {name} tidak berjaya. Harga kekal sama.", "de": "{name}s Feilschen scheitert. Die Preise bleiben unverändert.", "zh": "{name}的议价未能奏效，价格保持不变。"},
    "crit_fail": {"en": "{name} offends the merchant! Haggling is locked for today (-2 Patronage).", "pl": "{name} uraził kupca! Targowanie zablokowane do jutra (-2 Patronatu).", "ms": "{name} menyinggung pedagang! Tawar-menawar dikunci hari ini (-2 Patronage).", "de": "{name} verärgert den Händler! Feilschen für heute gesperrt (-2 Kundschaft).", "zh": "{name}惹怒了商人！今日议价已锁定（声望 -2）。"},
}


def _norm_lang(lang: str) -> str:
    low = str(lang or "en").strip().lower()
    return low if low in ("en", "pl", "ms", "de", "zh") else "en"


def _norm_item_type_for_specialty(item: Mapping[str, Any]) -> str:
    meta = item.get("metadata") if isinstance(item.get("metadata"), Mapping) else {}
    raw = str(item.get("item_type") or meta.get("item_type") or "").strip().lower()
    return _ITEM_TYPE_ALIASES.get(raw, raw)


def _is_enchanted_or_relic_item(item: Mapping[str, Any]) -> bool:
    meta = item.get("metadata") if isinstance(item.get("metadata"), Mapping) else {}
    e_tier = str(item.get("enchantment_tier") or meta.get("enchantment_tier") or "").strip().lower()
    if e_tier in ("minor", "major", "mythic"):
        return True
    return bool(
        item.get("is_cursed_relic")
        or item.get("is_purified_relic")
        or meta.get("is_cursed_relic")
        or meta.get("is_purified_relic")
        or meta.get("relic_gear_profile")
        or meta.get("codex_id")
    )


def _is_unpurified_cursed_relic(item: Mapping[str, Any]) -> bool:
    from mechanics.items.equipment import parse_equipment_metadata

    meta = parse_equipment_metadata(dict(item)) or {}
    if not meta and isinstance(item.get("metadata"), Mapping):
        meta = dict(item["metadata"])
    has_top_flag = "is_cursed_relic" in item and item["is_cursed_relic"] is not None
    is_cursed_flag = bool(item["is_cursed_relic"]) if has_top_flag else bool(meta.get("is_cursed_relic"))
    top_drawback = bool(item.get("cursed_drawback") or item.get("anomalous_curse"))
    meta_drawback = bool(meta.get("cursed_drawback") or meta.get("anomalous_curse"))
    if item.get("is_purified_relic") and not is_cursed_flag and not top_drawback:
        return False
    return is_cursed_flag or top_drawback or meta_drawback


def is_cursed_relic_fence(
    vendor_archetypes: Sequence[str],
    *,
    faction_archetype: str = "",
) -> bool:
    """Return True if a vendor accepts unpurified cursed relics."""
    fac_low = str(faction_archetype or "").strip().lower()
    if fac_low in _CURSED_RELIC_FENCE_FACTIONS:
        return True
    for arch in vendor_archetypes or ():
        if str(arch or "").strip().lower() in CURSED_RELIC_FENCE_ARCHETYPES:
            return True
    return False


def is_specialist_buyer(
    vendor_archetypes: Sequence[str],
    item: Mapping[str, Any],
) -> bool:
    """Return True when any vendor archetype matches the item's +20% specialist resale category."""
    if not vendor_archetypes or not isinstance(item, Mapping):
        return False
    v_set = {str(a or "").strip().lower() for a in vendor_archetypes if str(a or "").strip()}
    if not v_set:
        return False
    itype = _norm_item_type_for_specialty(item)
    is_relic = _is_enchanted_or_relic_item(item)
    for group_key, item_types, buyer_archs, _kws, _labels in _CRAFT_BUYER_GROUPS:
        if itype in item_types or (group_key == "arcane" and is_relic):
            if v_set & buyer_archs:
                return True
    return False


def resolve_best_buyer_hint(
    item: Mapping[str, Any],
    nearby_shops: Sequence[Mapping[str, Any]],
    *,
    lang: str = "en",
) -> Optional[Dict[str, str]]:
    """Return a Fog-of-War-safe +20% specialist buyer hint naming an open discovered sibling shop if any."""
    if not isinstance(item, Mapping):
        return None
    itype = _norm_item_type_for_specialty(item)
    is_relic = _is_enchanted_or_relic_item(item)
    matched_group = None
    for group in _CRAFT_BUYER_GROUPS:
        group_key, item_types, _buyer_archs, _kws, _labels = group
        if itype in item_types or (group_key == "arcane" and is_relic):
            matched_group = group
            break
    if matched_group is None:
        return None
    _gk, _itypes, buyer_archs, craft_kws, labels = matched_group
    lang_key = _norm_lang(lang)
    hint: Dict[str, str] = {"preferred_craft_label": labels[lang_key]}

    for shop in nearby_shops or ():
        if not isinstance(shop, Mapping):
            continue
        if not shop.get("is_open") or shop.get("is_hidden") or shop.get("discovered") is False:
            continue
        shop_name = str(shop.get("name") or "").strip()
        if not shop_name:
            continue
        s_archs: set[str] = set()
        raw_mts = shop.get("merchant_types")
        if isinstance(raw_mts, Sequence) and not isinstance(raw_mts, (str, bytes)):
            s_archs.update(str(m or "").strip().lower() for m in raw_mts if str(m or "").strip())
        if shop.get("merchant_type"):
            s_archs.add(str(shop["merchant_type"]).strip().lower())
        text_blob = f"{shop.get('specialty_label') or ''} {shop_name}".lower()
        if (s_archs & buyer_archs) or any(kw in text_blob for kw in craft_kws):
            hint["nearby_open_shop_name"] = shop_name
            break
    return hint


def resolve_pyrrhic_haggle(
    char: Mapping[str, Any] | None,
    *,
    haggle_attempts: int = 0,
    current_discount_pct: int = 0,
    haggle_locked_today: bool = False,
    equipped_items: Sequence[Any] | None = None,
    check_mode: str = "off",
    rng: Any = None,
    lang: str = "en",
) -> Dict[str, Any]:
    """Run the 5-tier Pyrrhic fail-forward haggle check via `skill_check.resolve_check`."""
    from mechanics.attributes import evaluate_attribute_passives
    from mechanics.combat.attributes import compute_effective_special_modifiers
    from mechanics.system import skill_check

    attempts = max(0, int(haggle_attempts or 0))
    cur_disc = max(0, min(30, int(current_discount_pct or 0)))
    lang_key = _norm_lang(lang)
    char_d = dict(char) if isinstance(char, Mapping) else {}
    char_name = str(char_d.get("name") or "You").strip() or "You"

    if haggle_locked_today or attempts >= 3:
        reason = "locked_today" if haggle_locked_today else "attempts_exhausted"
        msg_key = "blocked_locked" if haggle_locked_today else "blocked_exhausted"
        return {
            "blocked": True,
            "reason": reason,
            "outcome_tier": "blocked",
            "haggle_succeeded": False,
            "pyrrhic": False,
            "haggle_attempts": attempts,
            "haggle_attempts_left": 0 if haggle_locked_today else max(0, 3 - attempts),
            "haggle_discount_pct": cur_disc,
            "haggle_locked_today": bool(haggle_locked_today),
            "patronage_delta": 0,
            "check": None,
            "message": _HAGGLE_MESSAGES[msg_key][lang_key],
        }

    requirement = 4 + attempts * 2
    eq_items = [dict(v) for v in (equipped_items or ()) if isinstance(v, Mapping)]
    spec = compute_effective_special_modifiers(char_d, eq_items)
    eff_stats = spec.get("effective") or {}
    base_stats = char_d.get("_base_stats") if isinstance(char_d.get("_base_stats"), Mapping) else (spec.get("base") or {})
    passives = evaluate_attribute_passives(eff_stats, base_stats, actor_role="player", is_non_combat=True)
    barter_edge = int((passives.get("check_edges") or {}).get("barter", 0) or 0)
    nc_mods = passives.get("non_combat_mods") or {}
    eff_cha = max(1, int(eff_stats.get("CHA", char_d.get("cha", char_d.get("CHA", 1))) or 1)) + barter_edge
    eff_luk = max(1, int(eff_stats.get("LUK", char_d.get("luk", char_d.get("LUK", 1))) or 1))

    def _run_check() -> Any:
        return skill_check.resolve_check(
            eff_cha,
            requirement,
            eff_luk,
            check_mode=check_mode,
            allow_pyrrhic=True,
            zero_crit_fail_at_50=bool(nc_mods.get("zero_crit_fail_at_50_pct_odds")),
            crit_fail_soften_chance=float(nc_mods.get("non_combat_crit_fail_soften", 0.0) or 0.0),
        )

    check: Any = None
    if rng is not None:
        with _HAGGLE_RNG_LOCK:
            prev_random = skill_check.random
            skill_check.random = rng
            try:
                check = _run_check()
            finally:
                skill_check.random = prev_random
    else:
        check = _run_check()

    new_attempts = attempts + 1
    tier = str(check.tier or "fail").lower()
    if tier == "crit_success":
        new_disc = min(30, cur_disc + 15)
        patronage_delta = 5
        new_locked = False
        succeeded = True
        pyrrhic = False
    elif tier == "success":
        new_disc = min(30, cur_disc + 10)
        patronage_delta = 3
        new_locked = False
        succeeded = True
        pyrrhic = False
    elif tier == "partial_success":
        new_disc = min(30, cur_disc + 5)
        patronage_delta = 0
        new_locked = True
        succeeded = True
        pyrrhic = True
    elif tier == "crit_fail":
        new_disc = cur_disc
        patronage_delta = -2
        new_locked = True
        succeeded = False
        pyrrhic = False
    else:
        tier = "fail"
        new_disc = cur_disc
        patronage_delta = 0
        new_locked = False
        succeeded = False
        pyrrhic = False

    return {
        "blocked": False,
        "reason": "",
        "outcome_tier": tier,
        "haggle_succeeded": succeeded,
        "pyrrhic": pyrrhic,
        "haggle_attempts": new_attempts,
        "haggle_attempts_left": 0 if new_locked else max(0, 3 - new_attempts),
        "haggle_discount_pct": new_disc,
        "haggle_locked_today": new_locked,
        "patronage_delta": patronage_delta,
        "check": check,
        "message": _HAGGLE_MESSAGES[tier][lang_key].format(name=char_name, disc=new_disc),
    }


def stamp_discounted_purchase_metadata(
    item_eff: str,
    price_paid: int,
    *,
    shrine_sacred_grant: bool = False,
    public_requisition_item: bool = False,
) -> str:
    """Embeds purchase_price_paid and faction grant markers into item metadata/effect to block resale arbitrage."""
    eff_str = str(item_eff or "")
    paid_int = max(0, int(price_paid))
    for prefix in ("[ITEM_JSON]", "[GEAR_JSON]", "[CONSUMABLE_JSON]", "[SPELLBOOK_JSON]"):
        if eff_str.startswith(prefix):
            try:
                meta_obj = json.loads(eff_str[len(prefix):])
                if isinstance(meta_obj, dict):
                    if shrine_sacred_grant:
                        meta_obj["shrine_sacred_grant"] = True
                        meta_obj["purchase_price_paid"] = 0
                    else:
                        meta_obj["purchase_price_paid"] = paid_int
                    if public_requisition_item:
                        meta_obj["public_requisition_item"] = True
                    comps = meta_obj.get("components")
                    mods_list = comps.get("mods") if isinstance(comps, dict) else None
                    if isinstance(mods_list, list) and mods_list:
                        if shrine_sacred_grant or paid_int == 0:
                            for m_rec in mods_list:
                                if isinstance(m_rec, dict):
                                    m_rec["installed_cost"] = 0
                        else:
                            from mechanics.items.mods import resolve_item_mod_bonuses

                            mod_b = resolve_item_mod_bonuses(meta_obj)
                            mod_base_total = int(mod_b.get("total_base_cost", 0) or 0)
                            unmodded_meta = {
                                k: v for k, v in meta_obj.items() if k != "components"
                            }
                            unmodded_val = calculate_balanced_price(
                                str(meta_obj.get("item_type") or "Item"),
                                str(meta_obj.get("name") or "Item"),
                                tier=int(meta_obj.get("tier") or 3),
                                scen_key=str(meta_obj.get("scenario") or "fantasy"),
                                metadata=unmodded_meta,
                            )
                            total_val = unmodded_val + mod_base_total
                            if total_val > 0 and mod_base_total > 0:
                                mod_paid_pool = min(
                                    paid_int,
                                    int(round(paid_int * (mod_base_total / total_val))),
                                )
                                per_mod_bases: list[int] = []
                                from mechanics.items.mods import MOD_CATALOG

                                for m_rec in mods_list:
                                    if isinstance(m_rec, dict):
                                        mid = str(m_rec.get("mod_id") or "")
                                        cat_m = MOD_CATALOG.get(mid)
                                        t_m = int(m_rec.get("tier") or (cat_m["tier"] if cat_m else 1) or 1)
                                        per_mod_bases.append(
                                            int(cat_m["base_cost"]) if cat_m else {1: 110, 2: 200, 3: 420}.get(t_m, 100)
                                        )
                                    else:
                                        per_mod_bases.append(0)
                                allocated = 0
                                valid_indices = [idx for idx, m_rec in enumerate(mods_list) if isinstance(m_rec, dict)]
                                for pos, idx in enumerate(valid_indices):
                                    if pos == len(valid_indices) - 1:
                                        share = max(0, mod_paid_pool - allocated)
                                    else:
                                        share = max(0, int(round(mod_paid_pool * (per_mod_bases[idx] / mod_base_total))))
                                        allocated += share
                                    mods_list[idx]["installed_cost"] = share
                    return f"{prefix}{json.dumps(meta_obj)}"
            except Exception:
                pass
            return eff_str
    payload: Dict[str, Any] = {"description": eff_str}
    if shrine_sacred_grant:
        payload["shrine_sacred_grant"] = True
        payload["purchase_price_paid"] = 0
    else:
        payload["purchase_price_paid"] = paid_int
    if public_requisition_item:
        payload["public_requisition_item"] = True
    return f"[CONSUMABLE_JSON]{json.dumps(payload)}"


def validate_or_clear_faction_quartermaster(
    session_id: int,
    loc: str,
    merchant: Optional[Dict[str, Any]],
) -> tuple[bool, Dict[str, Any]]:
    """Verify `is_faction_quartermaster` is anchored to a Faction HQ; clear stale flags if not."""
    if not isinstance(merchant, dict) or not merchant.get("is_faction_quartermaster"):
        return False, dict(merchant) if isinstance(merchant, dict) else {}
    sid = int(session_id or 0)
    from mechanics.world.locations import location_has_faction_hq
    at_hq = bool(
        sid
        and (
            location_has_faction_hq(loc or "", session_id=sid)
            or db.get_faction_by_hq(sid, loc or "")
        )
    )
    if at_hq:
        return True, merchant
    updated = dict(merchant)
    updated["is_faction_quartermaster"] = False
    updated.pop("quartermaster_faction_arch", None)
    if sid:
        db.save_merchant_state(sid, updated)
    return False, updated


def get_anomalous_shop_faction_context(
    session: dict | None,
    location: str = "",
    is_phone_shop: bool = False,
    user_id: int | None = None,
) -> dict:
    """
    Resolves Faction Merchant pricing, quality bias, access gates, and daily free stock rules
    for the Anomalous Incursions scenario.
    """
    ctx = {
        "is_anomalous": False,
        "allowed": True,
        "access_denied_reason": "",
        "shop_faction_archetype": None,
        "player_faction_archetype": "freelancer",
        "price_multiplier": 1.0,
        "private_agency_bonus": False,
        "is_monastic_free_shop": False,
        "is_monastic_free_ration": False,
        "shrine_free_remaining": 0,
        "is_public_discounted_shop": False,
        "is_cult_discounted_shop": False,
        "faction_element_bias": (),
        "faction_trait_bias": (),
        "pricing_badge": None,
    }
    if not session or is_phone_shop:
        return _apply_world_event_shop_multiplier(ctx, session, is_phone_shop=is_phone_shop)
    scen_key = session.get("scenario", "")
    if not scenario_data.is_anomalous_incursions_scenario(scen_key):
        return _apply_world_event_shop_multiplier(ctx, session, is_phone_shop=is_phone_shop)


    ctx["is_anomalous"] = True
    session_id = session.get("id")
    loc_str = str(location or session.get("current_location") or "").lower().strip()
    loc_id = str(session.get("current_node_id") or session.get("current_location_id") or "").lower().strip()
    if location and (location.startswith("loc_") or location.startswith("sub_")):
        loc_id = location.lower().strip()

    from mechanics.social.factions.factions_engine import get_anomalous_faction_state
    a_state = get_anomalous_faction_state(session_id, user_id=user_id) if session_id else {}
    player_arch = str(
        a_state.get("faction_archetype_key")
        or a_state.get("primary_faction_archetype")
        or "freelancer"
    )
    ctx["player_faction_archetype"] = player_arch
    suspended = bool(a_state.get("salary_ration_suspended", False))

    # Determine which faction owns the current shop location (or active Quartermaster shop)
    merch_state = session.get("merchant") or {}
    qm_arch = (
        str(merch_state.get("quartermaster_faction_arch") or "").strip().lower()
        if isinstance(merch_state, dict) and merch_state.get("is_faction_quartermaster") and not location
        else ""
    )
    shop_arch = qm_arch or None
    if not shop_arch and isinstance(merch_state, dict) and merch_state.get("is_faction_quartermaster") and merch_state.get("quartermaster_faction_arch"):
        # If player opened a Quartermaster catalogue explicitly, honor its faction archetype
        active_vk = str(merch_state.get("active_vendor_key") or "")
        active_sk = str(merch_state.get("active_store_key") or "")
        if active_vk.startswith(("faction:", "faction_")) or active_sk.startswith(("faction:", "faction_")):
            shop_arch = str(merch_state.get("quartermaster_faction_arch")).strip().lower()

    priv1_hq_name = ""
    priv2_hq_name = ""
    cult_hq_name = ""
    synd_hq_name = ""
    if session_id:
        try:
            for fac in (db.get_factions(session_id) or []):
                f_arch = str(fac.get("category") or fac.get("archetype_key") or "").lower()
                if f_arch == "private_agency_1":
                    priv1_hq_name = str(fac.get("name") or "").lower()
                elif f_arch == "private_agency_2":
                    priv2_hq_name = str(fac.get("name") or "").lower()
                elif f_arch == "cult_faction":
                    cult_hq_name = str(fac.get("name") or "").lower()
                elif f_arch == "clandestine_faction":
                    synd_hq_name = str(fac.get("name") or "").lower()
        except Exception:
            pass

    from mechanics.world.anomalies.sites import is_outlaw_hq_subnode

    if shop_arch:
        pass
    elif (
        is_outlaw_hq_subnode(loc_id) == "cult_faction"
        or loc_id == "loc_cult_sanctum_hq"
        or "hidden sanctum" in loc_str
        or "cult sanctum" in loc_str
        or any(k in loc_str for k in (
            "ward-sealed threshold", "acolyte cloister", "resonant fracture altar",
            "sacrificial entity holding", "forbidden apocrypha", "ritual athame",
            "ossuary armory", "covenant vestment", "warded silk loom",
            "ichor distillation", "blood-letting apotheca", "initiate refectory",
            "abyssal conduit inner sanctum", "sanctum reliquary", "sanctum apotheca",
        ))
        or (cult_hq_name and cult_hq_name in loc_str)
    ):
        shop_arch = "cult_faction"
    elif (
        is_outlaw_hq_subnode(loc_id) == "clandestine_faction"
        or loc_id == "loc_clandestine_syndicate_hq"
        or "shadow exchange" in loc_str
        or any(k in loc_str for k in (
            "biometric vault door", "mercenary security guardroom", "black-budget brokerage",
            "contraband entity auction", "weaponized cognitohazard", "black-bag ballistics",
            "suppressed ordnance", "faraday-weave", "counter-surveillance tailor",
            "dead-drop espresso", "broker commissary", "soundproof standby safehouse",
            "directorate black-ledger",
        ))
        or (synd_hq_name and synd_hq_name in loc_str)
    ):
        shop_arch = "clandestine_faction"
    elif (
        loc_id.startswith("sub_priv1_")
        or loc_id in ("loc_private_hq_1_armory", "loc_private_hq_1", "loc_private_hq_1_lobby")
        or "regional tower hq" in loc_str
        or "corporate tower hq" in loc_str
        or "tower hq" in loc_str
        or any(k in loc_str for k in (
            "in-house r&d ordnance", "exo-weave & ballistic atelier",
            "neural-cleanse suite", "skyline executive espresso",
            "special ordnance", "ballistic tailoring", "exo-weave atelier",
            "neural recovery suite", "skyline lounge",
        ))
        or (priv1_hq_name and priv1_hq_name in loc_str)
    ):
        shop_arch = "private_agency_1"
    elif (
        loc_id.startswith("sub_priv2_")
        or loc_id in ("loc_private_hq_2_armory", "loc_private_hq_2", "loc_private_hq_2_lobby")
        or "field office hq" in loc_str
        or "office hq" in loc_str
        or "operations spire hq" in loc_str
        or "operations hq" in loc_str
        or any(k in loc_str for k in (
            "back-room gun cage", "surplus locker", "patching corner",
            "first-aid cot", "drip-coffee kitchenette",
            "vaulted armory", "gunsmithing bench", "fitted armor",
            "field infirmary", "pour-over kitchenette",
        ))
        or (priv2_hq_name and priv2_hq_name in loc_str)
    ):
        shop_arch = "private_agency_2"
    elif any(k in loc_str for k in (
        "syndicate anomalous armory", "syndicate tactical armory", "requisition shop",
        "requisition depot", "bespoke ballistic outfitter", "corporate trauma", "skyline executive espresso",
    )):
        shop_arch = player_arch if player_arch in ("private_agency_1", "private_agency_2") else "private_agency_1"
    elif (
        loc_id in ("loc_et_omikuji_shop", "loc_et_torii_approach", "loc_et_main_sanctuary", "loc_eastern_temple", "zone_eastern_temple")
        or any(k in loc_str for k in ("omikuji", "talisman stand", "grand shrine", "eastern temple", "eastern grand temple"))
    ):
        shop_arch = "monastic_order"
    elif (
        loc_id in (
            "loc_hq_tactical_armory", "loc_hq_field_outfitter", "loc_hq_cleansing_bay", "loc_hq_canteen_cafe",
            "loc_hq_armory", "loc_hq_outfitter", "loc_hq_medical_bay", "loc_hq_cafe", "zone_agency_hq",
        )
        or (
            any(k in loc_str for k in (
                "tactical armory", "ordnance depot", "field outfitter", "ballistic tailor",
                "psychic cleansing bay", "bureau canteen", "containment armory", "agents' breakroom",
                "agency hq", "headquarters",
            ))
            and "shadow exchange" not in loc_str
        )
    ):
        shop_arch = "public_agency"

    elif (
        loc_id == "sub_custodian_boiler_locker"
        or any(k in loc_str for k in ("custodian's boiler-room locker", "boiler-room locker", "custodian's boiler"))
    ):
        shop_arch = "student_boiler_locker"

    ctx["shop_faction_archetype"] = shop_arch

    if shop_arch == "public_agency":
        from mechanics.social.factions.factions_engine import ANOMALOUS_OUTLAW_ARCHETYPES
        if player_arch == "public_agency":
            ctx["price_multiplier"] = 0.50
            ctx["is_public_discounted_shop"] = True
            ctx["pricing_badge"] = "🏛️ Public Agency Requisition (-50% Official Discount)"
        elif player_arch in ANOMALOUS_OUTLAW_ARCHETYPES:
            ctx["allowed"] = False
            ctx["access_denied_reason"] = (
                "Public Agency Bureau requisitions are blacklisted for Occult Cult and Clandestine Syndicate operatives."
            )
            ctx["price_multiplier"] = 1.0
            ctx["pricing_badge"] = "🚫 Public Agency Bureau Blacklist (Outlaw Operatives Barred)"
        else:
            ctx["price_multiplier"] = 1.0
            ctx["pricing_badge"] = "🏛️ Public Agency Storefront (1.0x Standard Price for External Operatives)"
    elif shop_arch == "cult_faction":
        ctx["faction_element_bias"] = ("aether", "bio")
        if player_arch == "cult_faction":
            if not suspended:
                ctx["price_multiplier"] = 0.85
                ctx["is_cult_discounted_shop"] = True
                ctx["pricing_badge"] = "👁️ Sanctum Tithe Discount (0.85x • 24/7 • +25% Aether/Bio Gear)"
            else:
                ctx["price_multiplier"] = 1.0
                ctx["pricing_badge"] = "⚠️ Sanctum Tithe Discount Suspended (0 Rep — Complete Mandatory Rite to Restore 0.85x)"
        else:
            ctx["allowed"] = False
            ctx["access_denied_reason"] = (
                "Sanctum armory, reliquary vests, and ichor apotheca trade strictly with initiated Occult Cult members."
            )
            ctx["price_multiplier"] = 1.0
            ctx["pricing_badge"] = "🔒 Sanctum Vault Store (Occult Cult Initiates Only)"
    elif shop_arch == "clandestine_faction":
        ctx["private_agency_bonus"] = True
        ctx["faction_element_bias"] = ("electric", "physical")
        ctx["faction_trait_bias"] = ("stealth", "faraday")
        if player_arch == "clandestine_faction":
            ctx["price_multiplier"] = 1.15
            ctx["pricing_badge"] = "🕶️ Black-Bag Syndicate Armory (1.15x • 24/7 • +25% Electric/Physical & Stealth/Faraday Stock)"
        else:
            ctx["allowed"] = False
            ctx["access_denied_reason"] = (
                "Syndicate ordnance cages and Faraday tailors trade strictly with cleared Syndicate operatives."
            )
            ctx["price_multiplier"] = 1.15
            ctx["pricing_badge"] = "🔒 Syndicate Black-Bag Armory (Syndicate Operatives Only)"
    elif shop_arch == "private_agency_1":
        ctx["private_agency_bonus"] = True
        if player_arch == shop_arch:
            ctx["price_multiplier"] = 1.35
            ctx["pricing_badge"] = "🏢 Special Ordnance Vault (1.35x Specialty Markup • +20% Anomalous & Experimental Stock)"
        else:
            ctx["allowed"] = False
            ctx["access_denied_reason"] = (
                "Special Ordnance Vault requisition is restricted exclusively to operatives under conglomerate contract."
            )
            ctx["price_multiplier"] = 1.35
            ctx["pricing_badge"] = "🔒 Special Ordnance Vault (Conglomerate Operatives Only)"
    elif shop_arch == "private_agency_2":
        ctx["private_agency_bonus"] = True
        if player_arch == shop_arch:
            ctx["price_multiplier"] = 1.35
            ctx["pricing_badge"] = "🏪 Custom Gunsmith & Specialty Broker Armory (1.35x Broker Rate • +20% Anomalous & Custom-Tuned Stock)"
        else:
            ctx["allowed"] = False
            ctx["access_denied_reason"] = (
                "The vaulted armory and gunsmithing bench are restricted to licensed specialists of this private firm."
            )
            ctx["price_multiplier"] = 1.35
            ctx["pricing_badge"] = "🔒 Custom Gunsmith & Broker Armory (Agency Specialists Only)"
    elif shop_arch == "monastic_order":
        if player_arch == "monastic_order":
            max_daily = int(a_state.get("shrine_free_max_daily", 3) or 3)
            claimed = int(a_state.get("shrine_free_claims_today", a_state.get("shrine_free_claimed_today", 0)) or 0)
            rem = 0 if suspended else max(0, max_daily - claimed)
            ctx["shrine_free_remaining"] = rem
            if not suspended and rem > 0:
                ctx["is_monastic_free_shop"] = True
                ctx["is_monastic_free_ration"] = True
                ctx["price_multiplier"] = 0.0
                ctx["pricing_badge"] = f"⛩️ Sacred Shrine Provision (FREE 0G • {rem}/{max_daily} Daily Grants Left)"
            elif suspended:
                ctx["price_multiplier"] = 1.0
                ctx["pricing_badge"] = "⚠️ Sacred Rations Suspended (0 Rep — Complete Mandatory Rite to Restore Free Grants)"
            else:
                ctx["shrine_daily_exhausted"] = True
                ctx["price_multiplier"] = 0.0
                ctx["pricing_badge"] = f"⛩️ Daily Sacred Grants Exhausted ({claimed}/{max_daily} Claimed Today — Refreshes Tomorrow)"
        else:
            ctx["price_multiplier"] = 1.0
            ctx["pricing_badge"] = "⛩️ Shrine Talisman & Curio Stand (Standard Visitor Pricing)"
    elif shop_arch == "student_boiler_locker":
        from mechanics.characters.rosters.origin_mode import is_student_operative
        from mechanics.social.factions.factions_engine import is_school_club_faction
        if is_student_operative(session):
            ctx["allowed"] = True
            ctx["private_agency_bonus"] = True
            max_club_rep = 0
            if session_id:
                try:
                    for fac in (db.get_factions(session_id) or []):
                        if is_school_club_faction(fac):
                            max_club_rep = max(max_club_rep, int(fac.get("reputation_score") or 0))
                except Exception:
                    pass
            club_disc_pct = min(25, max(0, int(round(max_club_rep * 25 / 85)))) if max_club_rep > 0 else 0
            ctx["price_multiplier"] = round(max(0.75, 1.0 - (club_disc_pct / 100.0)), 2)
            disc_str = f" • -{club_disc_pct}% Club Standing Discount" if club_disc_pct > 0 else " • 1.0x Base Price"
            ctx["pricing_badge"] = f"🗝️ Custodian's Boiler-Room Locker (+20% Anomalous & Prototype Stock{disc_str})"
        else:
            ctx["allowed"] = False
            ctx["access_denied_reason"] = (
                "The Custodian's Boiler-Room Locker is an underground student-operative drop-box; adult agents are turned away at the boiler door."
            )
            ctx["price_multiplier"] = 1.0
            ctx["pricing_badge"] = "🔒 Custodian's Boiler-Room Locker (Student Operatives Only)"

    return _apply_world_event_shop_multiplier(ctx, session)


def _extract_purchase_price_and_grant(item_dict: dict) -> Tuple[Optional[int], bool]:
    """Extracts `(purchase_price_paid, is_shrine_sacred_grant)` across item dict, parsed metadata, and effect JSON."""
    if not item_dict or not isinstance(item_dict, dict):
        return None, False

    from mechanics.items.equipment import parse_equipment_metadata
    from mechanics.items import parse_consumable_metadata

    eq_meta = parse_equipment_metadata(item_dict) or {}
    cons_meta = parse_consumable_metadata(item_dict) or {}
    raw_eff = str(item_dict.get("effect") or "")

    is_grant = bool(
        item_dict.get("shrine_sacred_grant")
        or item_dict.get("is_birthday_treat")
        or item_dict.get("is_birthday_gift")
        or eq_meta.get("shrine_sacred_grant")
        or eq_meta.get("is_birthday_treat")
        or eq_meta.get("is_birthday_gift")
        or cons_meta.get("shrine_sacred_grant")
        or cons_meta.get("is_birthday_treat")
        or cons_meta.get("is_birthday_gift")
        or '"shrine_sacred_grant": true' in raw_eff.lower()
        or '"shrine_sacred_grant":true' in raw_eff.lower()
        or '"is_birthday_treat": true' in raw_eff.lower()
        or '"is_birthday_treat":true' in raw_eff.lower()
        or '"is_birthday_gift": true' in raw_eff.lower()
        or '"is_birthday_gift":true' in raw_eff.lower()
    )
    paid = (
        item_dict.get("purchase_price_paid")
        if item_dict.get("purchase_price_paid") is not None
        else (
            eq_meta.get("purchase_price_paid")
            if eq_meta.get("purchase_price_paid") is not None
            else cons_meta.get("purchase_price_paid")
        )
    )
    paid_int: Optional[int] = None
    if paid is not None:
        try:
            paid_int = max(0, int(paid))
        except (TypeError, ValueError):
            paid_int = None
    return paid_int, is_grant


def compute_anomalous_resale_price(item_dict: dict, default_sell_price: int) -> int:
    """
    Enforces Anti-Exploit Resale Rules in Anomalous Incursions:
    - Monastic Shrine free items (`shrine_sacred_grant: True`) -> 0G resale value.
    - Discounted faction items (`purchase_price_paid`) -> capped at <= 50% of price paid.
    """
    paid_int, is_grant = _extract_purchase_price_and_grant(item_dict)
    if is_grant:
        return 0
    if paid_int is not None:
        return min(default_sell_price, max(0, int(paid_int * 0.50)))
    return default_sell_price


def compute_charisma_discount(
    char: Optional[Dict[str, Any]],
    merchant: Optional[Dict[str, Any]],
    *,
    equipped_items: Optional[Sequence[Any]] = None,
) -> int:
    """Computes total buy/sell effective-CHA, CHA 4/10/Sovereign breakpoint, and haggle discount (capped at 40%)."""
    from mechanics.attributes import evaluate_attribute_passives
    from mechanics.combat.attributes import compute_effective_special_modifiers

    cha = 1
    bp_disc = 0
    if isinstance(char, Mapping):
        spec_mods = compute_effective_special_modifiers(char, equipped_items)
        eff_stats = spec_mods.get("effective") or {}
        base_stats = char.get("_base_stats") if isinstance(char.get("_base_stats"), Mapping) else (spec_mods.get("base") or {})
        cha = max(1, int(eff_stats.get("CHA", char.get("cha", char.get("CHA", 1))) or 1))
        bp_passives = evaluate_attribute_passives(eff_stats, base_stats, actor_role="player", is_non_combat=True)
        bp_disc = int((bp_passives.get("non_combat_mods") or {}).get("store_discount_pct", 0) or 0)
    cha_bonus = max(0, (cha - 2) * 3)
    haggle_disc = int((merchant or {}).get("discount_pct", 0) or 0) if isinstance(merchant, dict) else 0
    return min(40, cha_bonus + bp_disc + haggle_disc)


def compute_item_resale_payout(
    item: Dict[str, Any],
    session: Optional[Dict[str, Any]],
    char: Optional[Dict[str, Any]],
    llm_base_val: Optional[int] = None,
    *,
    vendor_archetypes: Sequence[str] = (),
    patronage_sell_bonus_pct: int = 0,
    faction_archetype: str = "",
    lang: str = "en",
    return_meta: bool = False,
) -> Tuple[int, str] | Tuple[int, str, Dict[str, Any]]:
    """
    Deterministic single source of truth for player item resale eligibility and payout.

    Returns `(sell_price, rejection_reason)` by default (`return_meta=False`), or
    `(sell_price, rejection_reason, meta)` when `return_meta=True`.
    """
    def _reject(reason: str, code: str) -> Tuple[int, str] | Tuple[int, str, Dict[str, Any]]:
        if return_meta:
            return 0, reason, {
                "is_specialist": False,
                "specialty_bonus_applied": False,
                "anti_arbitrage_capped": False,
                "patronage_sell_bonus_pct": max(0, int(patronage_sell_bonus_pct or 0)),
                "syndicate_fence_applied": False,
                "rejection_code": code,
                "best_buyer_hint": None,
            }
        return 0, reason

    if not item or not isinstance(item, dict):
        return _reject("Item not found in inventory", "not_found")
    if item.get("equipped"):
        return _reject("Unequip this item before selling it", "equipped")
    if item.get("is_quest_locked"):
        return _reject("Quest-locked items cannot be sold", "quest_locked")
    if item.get("is_pact_locked"):
        return _reject("Pact-bound items cannot be sold", "pact_locked")

    from mechanics.items import is_digital_item, is_key_item, parse_item_tier

    if is_key_item(item):
        return _reject("Key narrative items cannot be sold", "key_item")
    if is_digital_item(item):
        return _reject("Digital items cannot be sold", "digital_item")

    if _is_unpurified_cursed_relic(item) and not is_cursed_relic_fence(
        vendor_archetypes, faction_archetype=faction_archetype
    ):
        return _reject(_CURSED_RELIC_REFUSAL_MSGS[_norm_lang(lang)], "cursed_relic")

    sess = session if isinstance(session, dict) else {}
    scen_key = str(sess.get("scenario") or "fantasy")
    merchant = dict(sess.get("merchant") or {})
    discount_pct = compute_charisma_discount(char, merchant)
    pat_bonus = max(0, int(patronage_sell_bonus_pct or 0))

    if llm_base_val is not None:
        base_val = max(2, int(llm_base_val))
    else:
        tier = parse_item_tier(item)
        base_val = max(
            2,
            calculate_balanced_price(
                item.get("item_type", "Item"),
                item.get("name", "Item"),
                tier=tier,
                scen_key=scen_key,
                metadata=item.get("metadata"),
            ) // 3,
        )

    sell_price = sell_bonus_price(base_val, (discount_pct // 2) + pat_bonus)
    is_spec = is_specialist_buyer(vendor_archetypes, item)
    specialty_bonus_applied = False
    if is_spec:
        sell_price = max(1, int(round(sell_price * 1.20)))
        specialty_bonus_applied = True

    syndicate_fence_applied = False
    paid_int, is_grant = _extract_purchase_price_and_grant(item)
    if not is_grant and paid_int is None and sess.get("id"):
        from mechanics.social.factions.factions_engine import faction_bonus_active, get_anomalous_faction_state
        f_state = get_anomalous_faction_state(int(sess["id"]))
        if faction_bonus_active("clandestine_faction", f_state):
            sell_price = max(1, int(round(sell_price * 1.40)))
            syndicate_fence_applied = True

    pre_cap = sell_price
    sell_price = compute_anomalous_resale_price(item, sell_price)
    anti_arb_capped = sell_price < pre_cap

    if return_meta:
        meta = {
            "is_specialist": is_spec,
            "specialty_bonus_applied": specialty_bonus_applied,
            "anti_arbitrage_capped": anti_arb_capped,
            "patronage_sell_bonus_pct": pat_bonus,
            "syndicate_fence_applied": syndicate_fence_applied,
            "rejection_code": "",
            "best_buyer_hint": None if is_spec else resolve_best_buyer_hint(item, (), lang=lang),
        }
        return sell_price, "", meta
    return sell_price, ""


def mark_vault_requisition_claimed(session: dict | None, item_name: str) -> list[dict] | None:
    """Marks a one-time Containment Vault requisition item as claimed in `session['anomalous_vault_requisitions']`."""
    if not isinstance(session, dict):
        return None
    req_list = [dict(r) for r in (session.get("anomalous_vault_requisitions") or []) if isinstance(r, dict)]
    bought_low = str(item_name or "").strip().lower()
    if not bought_low:
        return None
    for r_item in req_list:
        if str(r_item.get("name") or "").strip().lower() == bought_low and not r_item.get("requisitioned"):
            r_item["requisitioned"] = True
            session["anomalous_vault_requisitions"] = req_list
            return req_list
    return None


def calculate_balanced_price(
    item_type: str,
    item_name: str,
    tier: int = 3,
    scen_key: str = "fantasy",
    quality_tier: Optional[str] = None,
    enchantment_tier: Optional[str] = None,
    metadata: Optional[dict] = None
) -> int:
    """
    Calculates balanced base price according to item category and compound dual-axis tiers:
    Price = round(base_price * Quality_Multiplier) + Enchantment_Flat_Premium.
    Maintains 100% backward compatibility when only legacy `tier: int` is provided.
    """
    from mechanics.items.equipment.tables import (
        QUALITY_PRICE_MULTIPLIERS,
        ENCHANTMENT_PREMIUMS,
        LEGACY_TIER_TO_DUAL_AXIS,
    )
    from mechanics.items.equipment.metadata import (
        canonicalize_enchantment_tier,
        canonicalize_quality_tier,
    )
    from mechanics.items import parse_item_tier

    t = tier or parse_item_tier({"name": item_name, "item_type": item_type})
    q_tier = quality_tier
    e_tier = enchantment_tier

    if isinstance(metadata, str):
        try:
            metadata = json.loads(metadata)
        except Exception:
            metadata = None

    if metadata and isinstance(metadata, dict):
        q_tier = q_tier or metadata.get("quality_tier")
        e_tier = e_tier or metadata.get("enchantment_tier")

    if not q_tier or not e_tier:
        def_q, def_e = LEGACY_TIER_TO_DUAL_AXIS.get(t, ("standard", "none"))
        q_tier = q_tier or def_q
        e_tier = e_tier or def_e

    q_tier = canonicalize_quality_tier(q_tier)
    e_tier = canonicalize_enchantment_tier(e_tier)

    item_type_lower = (item_type or "").lower().strip()
    meta_dict = metadata if isinstance(metadata, Mapping) else {}
    consumable_role = str(meta_dict.get("consumable_role") or "").strip().lower()
    is_consumable_cat = (
        item_type_lower
        in (
            "potion",
            "food",
            "drink",
            "consumable",
            "remedy",
            "elixir",
            "coating",
            "throwable",
            "tactical",
        )
        or bool(consumable_role)
    ) and not meta_dict.get("slot")

    if is_consumable_cat:
        clean_t = max(1, min(3, int(t or 3)))
        eff_role = consumable_role
        if not eff_role:
            if item_type_lower in ("food", "drink", "throwable", "coating", "remedy", "elixir", "tactical"):
                eff_role = item_type_lower
            elif int(meta_dict.get("damage") or 0) > 0 or str(meta_dict.get("tactical_kind") or "").lower() in ("smoke_bomb", "flashbang"):
                eff_role = "throwable"
            elif meta_dict.get("weapon_coating") or str(meta_dict.get("tactical_kind") or "").lower() == "weapon_coating":
                eff_role = "coating"
            else:
                eff_role = "potion"

        if eff_role in ("food", "drink"):
            consumable_price = {3: 16, 2: 75, 1: 200}[clean_t]
        else:
            consumable_price = {3: 32, 2: 90, 1: 250}[clean_t]

        covert_nsfw_effects = {
            "blade_venom",
            "covert_toxin",
            "sleeping_draught",
            "truth_serum",
            "aphrodisiac_elixir",
            "pheromone_perfume",
            "warming_massage_oil",
        }
        name_low = str(item_name or "").lower()
        narr_eff = str(meta_dict.get("narrative_effect") or "").strip().lower()
        arch_id = str(meta_dict.get("archetype_id") or "").strip().lower()
        is_covert_or_nsfw = (
            eff_role in ("covert", "narrative")
            or bool(meta_dict.get("requires_nsfw"))
            or narr_eff in covert_nsfw_effects
            or arch_id in covert_nsfw_effects
            or any(
                kw in name_low
                for kw in (
                    "aphrodisiac",
                    "pheromone",
                    "massage oil",
                    "truth serum",
                    "sleeping draught",
                    "covert toxin",
                    "blade venom",
                )
            )
        )
        if is_covert_or_nsfw:
            consumable_price = int(round(consumable_price * 1.4))
        if clean_t in (1, 2) and meta_dict.get("secondary_trait"):
            consumable_price = int(round(consumable_price * 1.15))
        return max(1, int(consumable_price))

    if item_type_lower != "spellbook" and not scenario_data.is_magic_enabled_scenario(scen_key):
        e_tier = "none"

    if item_type_lower in (
        "weapon",
        "main weapon",
        "off-hand weapon",
        "shield",
        "armor",
        "head",
        "headwear",
        "face",
        "facewear",
        "eyewear",
        "mask",
        "top",
        "outer top",
        "inner top",
        "bottom",
        "gloves",
        "shoes",
        "accessory",
        "clothing",
        "lingerie",
        "bra",
        "underwear",
        "outerwear",
    ):
        base_p = 40
    elif item_type_lower == "spellbook":
        base_p = 80
    elif item_type_lower in ("gift", "novelty"):
        base_p = 20
    else:
        base_p = 18

    # Compound scale: base price scaled by quality multiplier + flat enchantment premium + installed mod tier value
    q_mult = QUALITY_PRICE_MULTIPLIERS.get(q_tier, 1.0)
    e_prem = ENCHANTMENT_PREMIUMS.get(e_tier, 0)
    mod_value = 0
    if isinstance(metadata, Mapping):
        from mechanics.items.mods import resolve_item_mod_bonuses

        mod_value = int(resolve_item_mod_bonuses(metadata).get("total_base_cost", 0) or 0)
    final_price = int(round(base_p * q_mult)) + e_prem + mod_value
    return max(1, final_price)


SELL_EVALUATION_SCHEMA = """{
  "prices": [{"name": "string, exact item name from the list given", "price": integer}]
}"""

SELL_EVALUATION_SYSTEM_PROMPT = """Evaluate items a player wants to sell deterministically using balanced item pricing and modest merchant buy rates.
Respond with ONLY a single valid JSON object matching the schema exactly, no prose or code fences."""


async def evaluate_items_for_sale(
    items: list,
    session: Optional[Dict[str, Any]] = None,
    *,
    vendor_archetypes: Sequence[str] = (),
    patronage_sell_bonus_pct: int = 0,
) -> dict:
    """Deterministically price items for player selling with specialty, patronage, fence, and anti-arbitrage rules."""
    if not items:
        return {}
    fence_active = False
    sess = session if isinstance(session, dict) else {}
    scen_key = str(sess.get("scenario") or "fantasy")
    pat_bonus = max(0, int(patronage_sell_bonus_pct or 0))
    if sess.get("id"):
        from mechanics.social.factions.factions_engine import faction_bonus_active, get_anomalous_faction_state
        f_state = get_anomalous_faction_state(int(sess["id"]))
        fence_active = faction_bonus_active("clandestine_faction", f_state)

    from mechanics.items import parse_item_tier

    prices: dict[str, int] = {}
    for item_obj in items:
        if not isinstance(item_obj, dict) or not item_obj.get("name"):
            continue
        t = parse_item_tier(item_obj)
        p = calculate_balanced_price(
            item_obj.get("item_type", "Item"),
            item_obj.get("name", ""),
            tier=t,
            scen_key=scen_key,
            metadata=item_obj.get("metadata"),
        )
        sell_p = sell_bonus_price(max(1, p // 3), pat_bonus)
        if is_specialist_buyer(vendor_archetypes, item_obj):
            sell_p = max(1, int(round(sell_p * 1.20)))
        if fence_active:
            paid_int, is_grant = _extract_purchase_price_and_grant(item_obj)
            if not is_grant and paid_int is None:
                sell_p = max(1, int(round(sell_p * 1.40)))
        sell_p = compute_anomalous_resale_price(item_obj, sell_p)
        prices[str(item_obj["name"])] = sell_p
    return prices


def discounted_price(base_price: int, discount_pct: int) -> int:
    return max(1, round(base_price * (1 - discount_pct / 100)))


def compute_combined_shop_multiplier(
    shop_ctx: Optional[Mapping[str, Any]] = None,
    *,
    include_spirit_court: bool = True,
) -> float:
    """Combine Faction x World-Event x Festival x Clerk x Spirit Court multipliers, clamped to [0.50, 2.00]."""
    ctx = shop_ctx or {}
    raw_base = float(ctx.get("unclamped_price_multiplier", ctx.get("price_multiplier", 1.0)) or 1.0)
    fest_mult = float(ctx.get("festival_discount_multiplier", 1.0) or 1.0)
    clerk_mult = float(ctx.get("friend_clerk_multiplier", 1.0) or 1.0)
    spirit_mult = float(ctx.get("spirit_court_multiplier", 1.0) or 1.0) if include_spirit_court else 1.0
    if raw_base <= 0.0:
        raw_base = 1.0
    if fest_mult <= 0.0:
        fest_mult = 1.0
    if clerk_mult <= 0.0:
        clerk_mult = 1.0
    if spirit_mult <= 0.0:
        spirit_mult = 1.0
    combined = raw_base * fest_mult * clerk_mult * spirit_mult
    return round(max(0.50, min(2.00, combined)), 4)


def _cap_discount_breakdown(
    components: Sequence[tuple[str, int]],
    cap_pct: int = 40,
) -> tuple[int, list[dict[str, Any]]]:
    remaining = max(0, int(cap_pct))
    total = 0
    breakdown: list[dict[str, Any]] = []
    for source, raw_pct in components:
        val = max(0, int(raw_pct or 0))
        if val <= 0 or remaining <= 0:
            continue
        applied = min(val, remaining)
        breakdown.append({"source": source, "pct": applied})
        total += applied
        remaining -= applied
    return total, breakdown


def compute_shop_item_pricing_detail(
    item: Dict[str, Any],
    shop_ctx: Optional[Mapping[str, Any]] = None,
    discount_pct: int = 0,
    *,
    cha_discount_pct: Optional[int] = None,
    haggle_discount_pct: int = 0,
    loyalty_discount_pct: int = 0,
) -> Dict[str, Any]:
    """Single source of truth for the 7-step merchant pricing stack and UI discount breakdown."""
    ctx = shop_ctx or {}
    base_price = max(1, int(item.get("price", 15) or 15)) if isinstance(item, dict) else 15
    safe_disc = max(0, min(100, int(discount_pct or 0)))
    hard_floor = max(1, int(round(base_price * 0.35)))
    store_mode = str(ctx.get("store_mode") or "").strip().lower()
    raw_delivery_mult = ctx.get("delivery_markup_mult")
    is_school_mart = store_mode == "school_mart" or bool(ctx.get("is_school_mart"))
    is_online_general = (
        not is_school_mart
        and (
            store_mode == "online_general"
            or bool(ctx.get("is_online_general"))
            or (bool(ctx.get("is_phone_shop")) and store_mode != "school_mart")
            or (raw_delivery_mult is not None and float(raw_delivery_mult or 1.0) > 1.0)
        )
    )

    meta = item.get("metadata") if isinstance(item, dict) and isinstance(item.get("metadata"), Mapping) else {}
    is_birthday_treat = bool(isinstance(item, dict) and (item.get("is_birthday_treat") or meta.get("is_birthday_treat")))
    is_fest_limited = bool(isinstance(item, dict) and (item.get("festival_limited") or meta.get("festival_limited")))
    is_perm = False
    is_seasonal_ess = False
    if isinstance(item, dict):
        from mechanics.world.locations.spirit_realm.folklore_veil import is_folklore_permission_token_name

        is_perm = bool(
            item.get("is_permission_token")
            or meta.get("is_permission_token")
            or is_folklore_permission_token_name(str(item.get("name") or ""))
        )
        is_seasonal_ess = bool((item.get("seasonal_tag") or meta.get("seasonal_tag")) and not is_fest_limited)

    # Step 1: Birthday Treat (0G early return)
    if is_birthday_treat:
        return {
            "final_price": 0,
            "applied_discount_pct": 0,
            "discount_breakdown": [{"source": "birthday_treat", "pct": 100}],
            "delivery_markup_pct": 0,
            "is_protected_price": True,
        }

    # Step 2: Festival-Limited (exact base_price; no markup, no discount)
    if is_fest_limited:
        return {
            "final_price": base_price,
            "applied_discount_pct": 0,
            "discount_breakdown": [],
            "delivery_markup_pct": 0,
            "is_protected_price": True,
        }

    # Step 3: Permission Token / Seasonal Essential (no shop multiplier, no online markup, no monastic 0G)
    if is_perm or is_seasonal_ess:
        if is_online_general:
            return {
                "final_price": base_price,
                "applied_discount_pct": 0,
                "discount_breakdown": [],
                "delivery_markup_pct": 0,
                "is_protected_price": True,
            }
        if cha_discount_pct is not None or haggle_discount_pct or loyalty_discount_pct:
            step3_disc, step3_bd = _cap_discount_breakdown(
                [("charisma", cha_discount_pct or 0), ("haggle", haggle_discount_pct), ("loyalty", loyalty_discount_pct)],
                40,
            )
            final_p = max(hard_floor, discounted_price(base_price, step3_disc))
            applied_pct = max(0, int(round((1.0 - (final_p / base_price)) * 100))) if final_p < base_price else 0
            return {
                "final_price": final_p,
                "applied_discount_pct": applied_pct,
                "discount_breakdown": step3_bd,
                "delivery_markup_pct": 0,
                "is_protected_price": final_p == base_price,
            }
        final_p = max(hard_floor, discounted_price(base_price, safe_disc))
        applied_pct = max(0, int(round((1.0 - (final_p / base_price)) * 100))) if final_p < base_price else 0
        breakdown = [{"source": "discount", "pct": applied_pct}] if applied_pct > 0 else []
        return {
            "final_price": final_p,
            "applied_discount_pct": applied_pct,
            "discount_breakdown": breakdown,
            "delivery_markup_pct": 0,
            "is_protected_price": final_p == base_price,
        }

    # Step 1b: Monastic 0G Grant (after protected catalog classes)
    if ctx.get("is_monastic_free_shop"):
        return {
            "final_price": 0,
            "applied_discount_pct": 0,
            "discount_breakdown": [{"source": "monastic_grant", "pct": 100}],
            "delivery_markup_pct": 0,
            "is_protected_price": True,
        }

    # Step 4: Fixed-rate anomalous faction & vault early returns (no CHA/haggle/loyalty/event stacking)
    if isinstance(item, dict) and item.get("is_vault_requisition"):
        req_p = item.get("requisition_price")
        final_p = max(1, int(req_p)) if req_p is not None else max(1, int(round(base_price * 0.50)))
        fixed_pct = max(0, int(round((1.0 - (final_p / base_price)) * 100))) if final_p < base_price else 0
        return {
            "final_price": final_p,
            "applied_discount_pct": 0,
            "discount_breakdown": [{"source": "vault_requisition", "pct": fixed_pct}] if fixed_pct > 0 else [],
            "delivery_markup_pct": 0,
            "is_protected_price": True,
        }
    if ctx.get("is_public_discounted_shop"):
        final_p = max(1, int(round(base_price * 0.50)))
        return {
            "final_price": final_p,
            "applied_discount_pct": 0,
            "discount_breakdown": [{"source": "public_agency", "pct": 50}],
            "delivery_markup_pct": 0,
            "is_protected_price": True,
        }
    if ctx.get("is_cult_discounted_shop"):
        final_p = max(1, int(round(base_price * 0.85)))
        return {
            "final_price": final_p,
            "applied_discount_pct": 0,
            "discount_breakdown": [{"source": "cult_tithe", "pct": 15}],
            "delivery_markup_pct": 0,
            "is_protected_price": True,
        }

    # Step 5: online_general delivery branch (discount_pct=0, post-clamp 1.20x, festival fair <= 1.0 only)
    if is_online_general:
        delivery_mult = float(raw_delivery_mult if raw_delivery_mult is not None else ONLINE_GENERAL_DELIVERY_MULT)
        if delivery_mult <= 0.0:
            delivery_mult = ONLINE_GENERAL_DELIVERY_MULT
        fest_only_mult = float(ctx.get("festival_discount_multiplier", 1.0) or 1.0)
        if fest_only_mult <= 0.0 or fest_only_mult > 1.0:
            fest_only_mult = 1.0
        pre_delivery_mult = compute_combined_shop_multiplier(
            {"festival_discount_multiplier": fest_only_mult}, include_spirit_court=False
        )
        eff_mult = round(pre_delivery_mult * delivery_mult, 4)
        final_p = max(1, int(round(base_price * eff_mult)))
        delivery_pct = max(0, int(round((delivery_mult - 1.0) * 100)))
        applied_pct = max(0, int(round((1.0 - (final_p / base_price)) * 100))) if final_p < base_price else 0
        return {
            "final_price": final_p,
            "applied_discount_pct": applied_pct,
            "discount_breakdown": [],
            "delivery_markup_pct": delivery_pct,
            "is_protected_price": False,
        }

    # Step 6: school_mart branch (0% delivery markup, -20% student discount + CHA capped at 40%)
    if is_school_mart:
        student_pct = max(0, int(ctx.get("student_discount_pct", SCHOOL_MART_STUDENT_DISCOUNT_PCT) or 0))
        if ctx.get("student_discount_applied") and cha_discount_pct is None:
            total_disc_pct, breakdown = _cap_discount_breakdown([("student_bundle", safe_disc)], 40)
        else:
            cha_val = safe_disc if cha_discount_pct is None else max(0, int(cha_discount_pct or 0))
            total_disc_pct, breakdown = _cap_discount_breakdown(
                [("student", student_pct), ("charisma", cha_val)], 40
            )
        final_p = max(hard_floor, discounted_price(base_price, total_disc_pct))
        applied_pct = max(0, int(round((1.0 - (final_p / base_price)) * 100))) if final_p < base_price else 0
        return {
            "final_price": final_p,
            "applied_discount_pct": applied_pct,
            "discount_breakdown": breakdown,
            "delivery_markup_pct": 0,
            "is_protected_price": False,
        }

    # Step 7: Standard / Physical / Spirit Court shops (unbaked Spirit Court guard prevents double-discount)
    is_unbaked = bool(isinstance(item, dict) and (item.get("unbaked_pricing") or meta.get("unbaked_pricing")))
    shop_mult = compute_combined_shop_multiplier(ctx, include_spirit_court=is_unbaked)
    after_shop = max(1, int(round(base_price * shop_mult)))
    if cha_discount_pct is not None or haggle_discount_pct or loyalty_discount_pct:
        total_disc_pct, breakdown = _cap_discount_breakdown(
            [
                ("charisma", cha_discount_pct or 0),
                ("haggle", haggle_discount_pct),
                ("loyalty", loyalty_discount_pct),
            ],
            40,
        )
    else:
        total_disc_pct, breakdown = _cap_discount_breakdown([("discount", safe_disc)], 40)
    final_p = max(hard_floor, discounted_price(after_shop, total_disc_pct))
    applied_pct = max(0, int(round((1.0 - (final_p / base_price)) * 100))) if final_p < base_price else 0
    return {
        "final_price": final_p,
        "applied_discount_pct": applied_pct,
        "discount_breakdown": breakdown,
        "delivery_markup_pct": 0,
        "is_protected_price": False,
    }


def compute_effective_shop_item_price(
    item: Dict[str, Any],
    shop_ctx: Optional[Dict[str, Any]] = None,
    discount_pct: int = 0,
    *,
    cha_discount_pct: Optional[int] = None,
    haggle_discount_pct: int = 0,
    loyalty_discount_pct: int = 0,
) -> int:
    """Single source of truth for effective shop item purchase price."""
    detail = compute_shop_item_pricing_detail(
        item,
        shop_ctx=shop_ctx,
        discount_pct=discount_pct,
        cha_discount_pct=cha_discount_pct,
        haggle_discount_pct=haggle_discount_pct,
        loyalty_discount_pct=loyalty_discount_pct,
    )
    return int(detail["final_price"])


def sell_bonus_price(base_price: int, discount_pct: int) -> int:
    return max(1, round(base_price * (1 + discount_pct / 100)))


def get_total_buy_discount(haggle_discount_pct: int, faction_discount_pct: int) -> int:
    """Return cumulative buy discount (capped at 40%) from haggling + faction standing."""
    return min(40, haggle_discount_pct + faction_discount_pct)
