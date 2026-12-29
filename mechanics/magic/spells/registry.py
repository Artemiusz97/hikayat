from __future__ import annotations

import contextvars
import copy
import logging
from typing import Any, Dict, Optional

from mechanics.system.elements import resolve_canonical_element

from .arts import canonicalize_art
from .catalog import (
    ANOMALOUS_LEGACY_SPELLS,
    CORE_SPELLS,
    canonicalize_spell_id,
)
from .procedural import DND_DAMAGE_TYPES, DND_SCHOOLS, DND_SHAPES

log = logging.getLogger(__name__)

_ACTIVE_EMPOWERED_SPELLS_CTX: contextvars.ContextVar[frozenset[str]] = contextvars.ContextVar(
    "_ACTIVE_EMPOWERED_SPELLS_CTX", default=frozenset()
)


def set_active_empowered_spells_context(spell_ids: Any) -> None:
    _ACTIVE_EMPOWERED_SPELLS_CTX.set(
        frozenset(canonicalize_spell_id(str(s)) for s in (spell_ids or []) if s)
    )


SPELL_REGISTRY: Dict[str, Dict[str, Any]] = {
    **{sid: copy.deepcopy(sp) for sid, sp in CORE_SPELLS.items()},
    **{sid: copy.deepcopy(sp) for sid, sp in ANOMALOUS_LEGACY_SPELLS.items()},
}


def _default_spell_init_priority(spell: Dict[str, Any]) -> int:
    """Resolve canonical initiative priority (-25 heavy/AoE, 0 standard, 20 snap) for a spell."""
    raw = spell.get("init_priority")
    if raw in (-25, 0, 20):
        return int(raw)
    tt = str(spell.get("target_type") or "single").strip().lower()
    disc = str(spell.get("discipline") or "attack").strip().lower()
    tier = int(spell.get("tier") or 3)
    if (tt == "aoe" and disc != "support" and not bool(spell.get("aoe_party"))) or bool(spell.get("is_ultimate")):
        return -25
    if tier == 1 and disc in ("attack", "summon"):
        return -25
    return 0


def get_spell_canonical_element(spell_or_id: Any) -> str:
    """Resolve a spell dict or spell ID onto its canonical element/damage channel."""
    spell_obj: Optional[Dict[str, Any]]
    if isinstance(spell_or_id, dict):
        spell_obj = spell_or_id
    elif isinstance(spell_or_id, str):
        spell_obj = get_spell(spell_or_id)
    else:
        spell_obj = None
    raw_dt = (spell_obj or {}).get("damage_type") or "magical"
    return resolve_canonical_element(str(raw_dt))


def _hydrate_spell_metadata(spell: Dict[str, Any]) -> None:
    if "init_priority" not in spell or spell.get("init_priority") not in (-25, 0, 20):
        spell["init_priority"] = _default_spell_init_priority(spell)
    if "art" not in spell:
        spell["art"] = canonicalize_art(spell.get("school"))
    if "is_silent" not in spell:
        spell["is_silent"] = False
    if "tags" not in spell:
        spell["tags"] = {
            "discipline": spell.get("discipline", "attack"),
            "art": spell.get("art", "conduit"),
            "school": spell.get("school", "Evocation"),
            "element": spell.get("damage_type", "magical"),
            "canonical_element": resolve_canonical_element(spell.get("damage_type") or "magical"),
            "target_type": spell.get("target_type", "single"),
            "tier": spell.get("tier", 3),
            "delivery": "ranged_projectile" if spell.get("target_type") == "single" else "ranged_aoe",
            "status_infliction": [spell["status_ailment"]] if spell.get("status_ailment") else [],
        }
    elif isinstance(spell.get("tags"), dict):
        spell["tags"].setdefault(
            "canonical_element",
            resolve_canonical_element(spell.get("damage_type") or "magical"),
        )
        spell["tags"].setdefault("art", spell.get("art", "conduit"))

    tt = spell.get("target_type", "single")
    if "acc_mod" not in spell:
        if tt == "chain":
            spell["acc_mod"] = 10
        elif tt == "aoe":
            spell["acc_mod"] = -5
        elif tt in ("support", "summon"):
            spell["acc_mod"] = 100
        else:
            spell["acc_mod"] = 0
    if tt == "support" and "auto_hit" not in spell:
        spell["auto_hit"] = True
    if "crit_bonus" not in spell:
        spell["crit_bonus"] = 0.0
    if tt == "aoe" and "glance_floor" not in spell:
        spell["glance_floor"] = 0.35
    if tt == "chain":
        if "max_bounces" not in spell:
            spell["max_bounces"] = 3
        if "decay_rate" not in spell:
            spell["decay_rate"] = 0.25


for _spell_id, _spell_entry in SPELL_REGISTRY.items():
    _hydrate_spell_metadata(_spell_entry)


try:
    from .procedural import SUMMON_TEMPLATES as _SUMMON_TEMPLATES_REF
    from .spirit_court_perks import register_spirit_court_summons as _register_spirit_court_summons

    _register_spirit_court_summons(SPELL_REGISTRY, _SUMMON_TEMPLATES_REF)
    for _sp_after in SPELL_REGISTRY.values():
        _hydrate_spell_metadata(_sp_after)
except Exception:
    pass


def register_spell(spell_def: Dict[str, Any]) -> None:
    if "id" in spell_def:
        _hydrate_spell_metadata(spell_def)
        SPELL_REGISTRY[spell_def["id"]] = spell_def

        # Persist procedural spells into SQLite so they survive bot restarts
        if str(spell_def["id"]).startswith("proc_"):
            try:
                import db

                db.save_procedural_spell(spell_def)
            except Exception as e:
                log.error(
                    "Failed to persist procedural spell %s to SQLite: %s",
                    spell_def.get("id"),
                    e,
                    exc_info=True,
                )


def get_spell(spell_id: str) -> Optional[Dict[str, Any]]:
    if not spell_id:
        return None
    canon_id = canonicalize_spell_id(spell_id)
    if not canon_id:
        return None
    if canon_id not in SPELL_REGISTRY and canon_id.startswith("awk_"):
        try:
            from .awakened_kits import ensure_awakened_kits_registered

            ensure_awakened_kits_registered()
        except Exception:
            pass
    if canon_id not in SPELL_REGISTRY and canon_id.startswith("pact_"):
        try:
            from mechanics.magic.pacts.catalog import ensure_pact_spells_registered

            ensure_pact_spells_registered()
        except Exception:
            pass
    if canon_id not in SPELL_REGISTRY and canon_id.startswith("spirit_summon_"):
        try:
            from .procedural import SUMMON_TEMPLATES as _SUMMON_TEMPLATES_LAZY
            from .spirit_court_perks import register_spirit_court_summons

            register_spirit_court_summons(SPELL_REGISTRY, _SUMMON_TEMPLATES_LAZY)
        except Exception:
            pass
    sp = SPELL_REGISTRY.get(canon_id)
    if sp is None:
        # Lazy fallback 1: attempt to re-hydrate from procedural_spells table
        try:
            import db

            proc_spell = db.get_procedural_spell(canon_id)
            if proc_spell:
                register_spell(proc_spell)
                sp = SPELL_REGISTRY.get(canon_id) or proc_spell
        except Exception as e:
            log.warning("Failed reading procedural spell %s from SQLite: %s", canon_id, e)
    if sp is None and canon_id.startswith("proc_"):
        # Lazy fallback 2: hydrate from equipped/carried [GEAR_JSON] granted_spell metadata
        try:
            from db.core import get_conn
            from mechanics.items.equipment import parse_equipment_metadata

            with get_conn() as conn:
                inv_rows = conn.execute(
                    "SELECT name, item_type, effect, slot FROM inventory WHERE effect LIKE ?",
                    (f"%{canon_id}%",),
                ).fetchall()
            for r in inv_rows:
                meta = parse_equipment_metadata(dict(r)) or {}
                g_sp = meta.get("granted_spell")
                if isinstance(g_sp, dict) and str(g_sp.get("id") or "") == canon_id:
                    sp_copy = copy.deepcopy(g_sp)
                    sp_copy["duplicate_empowered"] = False
                    register_spell(sp_copy)
                    sp = SPELL_REGISTRY.get(canon_id)
                    break
        except Exception as e:
            log.warning("Failed lazy [GEAR_JSON] hydration for procedural spell %s: %s", canon_id, e)
    if sp is None:
        return None
    if "init_priority" not in sp or sp.get("init_priority") not in (-25, 0, 20):
        sp["init_priority"] = _default_spell_init_priority(sp)
    emp = _ACTIVE_EMPOWERED_SPELLS_CTX.get()
    if emp and canon_id in emp:
        return {**sp, "duplicate_empowered": True}
    return sp


def get_all_spells() -> Dict[str, Dict[str, Any]]:
    return SPELL_REGISTRY


def load_all_procedural_spells() -> int:
    """Loads all saved procedural spells from database into memory."""
    try:
        import db

        saved_spells = db.get_all_procedural_spells()
        for sp in saved_spells:
            register_spell(sp)
        return len(saved_spells)
    except Exception:
        return 0


__all__ = [
    "DND_DAMAGE_TYPES",
    "DND_SCHOOLS",
    "DND_SHAPES",
    "SPELL_REGISTRY",
    "_default_spell_init_priority",
    "get_all_spells",
    "get_spell",
    "get_spell_canonical_element",
    "load_all_procedural_spells",
    "register_spell",
    "set_active_empowered_spells_context",
]
