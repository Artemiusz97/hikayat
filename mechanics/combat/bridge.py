from __future__ import annotations

"""3-hook Combat Bridge spine isolating core combat from scenario/genre modules.

Provides:
- `CombatModifierChip` & `CombatContext` (including reserved `companion_perks` hook for
  downstream Trusted Synergy / Devoted Guardian Intercept integration in Task 13).
- Idempotent context provider registry with built-in M1 providers for weather/wetness,
  classroom effort fatigue (`Study Fatigue` / `Mental Burnout` / `Refreshed Mind`), and
  stealth ambush/vanish/cover.
- `CombatScenarioAdapter` Protocol, `StandardCombatAdapter` (zero anomalous leakage),
  and scenario adapter registry routing anomalous scenarios exclusively via
  `content.scenario_data.is_anomalous_incursions_scenario`.
- `emit_combat_event` wrapper publishing domain combat events to the scene EventBus.
"""

import logging
import random
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Literal, Mapping, Optional, Protocol, Sequence, Tuple, runtime_checkable

from content import scenario_data
from mechanics.combat.status_effects import (
    STATUS_MENTAL_BURNOUT,
    STATUS_REFRESHED_MIND,
    STATUS_STUDY_FATIGUE,
    extract_status_effect_modifiers,
)

log = logging.getLogger("hikayat.combat.bridge")

ChipTone = Literal["buff", "debuff", "neutral"]


@dataclass
class CombatModifierChip:
    """Structured, JSON-safe modifier badge surfaced in combat reports and UI."""

    id: str
    source: str
    label_key: str
    label_fallback: str
    stat: str
    delta: int | float | str
    tone: ChipTone = "neutral"
    actor_scope: str = "party"

    def to_dict(self) -> Dict[str, Any]:
        """Serialize chip to a plain JSON-compatible dictionary."""
        return {
            "id": str(self.id),
            "source": str(self.source),
            "label_key": str(self.label_key),
            "label_fallback": str(self.label_fallback),
            "stat": str(self.stat),
            "delta": self.delta,
            "tone": str(self.tone),
            "actor_scope": str(self.actor_scope),
        }


@dataclass
class CombatContext:
    """Aggregated pre-round context gathered from domain providers for combat resolution.

    `companion_perks` is intentionally included as a first-class dictionary hook so
    downstream companion affinity features (Task 13: *Trusted* Synergy / *Devoted*
    Guardian Intercept) can attach per-companion combat perks cleanly without altering
    the bridge signature.
    """

    modifier_chips: List[CombatModifierChip] = field(default_factory=list)
    actor_stat_deltas: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    target_intel: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    cover_by_actor: Dict[str, Any] = field(default_factory=dict)
    companion_perks: Dict[str, Any] = field(default_factory=dict)
    weather_state: Dict[str, Any] = field(default_factory=dict)
    session: Optional[Dict[str, Any]] = None
    combatants: List[Dict[str, Any]] = field(default_factory=list)
    enemies: List[Dict[str, Any]] = field(default_factory=list)
    scenario_key: str = ""
    rng: Optional[random.Random] = None
    round_number: int = 1
    combat_log: List[str] = field(default_factory=list)
    extra: Dict[str, Any] = field(default_factory=dict)

    def add_chip(self, chip: CombatModifierChip) -> None:
        """Append chip idempotently keyed by `(chip.id, chip.actor_scope)`."""
        key = (chip.id, chip.actor_scope)
        for existing in self.modifier_chips:
            if (existing.id, existing.actor_scope) == key:
                return
        self.modifier_chips.append(chip)

    def record_stat_delta(self, actor_scope: str, stat_key: str, amount: int | float) -> None:
        """Accumulate a numeric stat delta for an actor scope."""
        bucket = self.actor_stat_deltas.setdefault(actor_scope, {})
        bucket[stat_key] = bucket.get(stat_key, 0) + amount

    def serialized_modifier_chips(self) -> List[Dict[str, Any]]:
        """Return plain JSON-serializable dictionaries for all modifier chips."""
        return [chip.to_dict() for chip in self.modifier_chips]


@runtime_checkable
class CombatScenarioAdapter(Protocol):
    """Scenario-specific combat hook contract isolating genre extensions from core math."""

    def on_round_start(self, ctx: CombatContext) -> None: ...

    def on_attack_hit(
        self,
        ctx: CombatContext,
        attacker: Dict[str, Any],
        target: Dict[str, Any],
        result: Dict[str, Any],
    ) -> None: ...

    def on_defeat_extraction(
        self,
        ctx: CombatContext,
        session: Dict[str, Any],
        party: List[Any],
    ) -> Optional[Dict[str, Any]]: ...

    def on_combat_end(self, ctx: CombatContext, report: Dict[str, Any]) -> None: ...

    def enrich_combat_report(self, ctx: CombatContext, report: Dict[str, Any]) -> Dict[str, Any]: ...


class StandardCombatAdapter:
    """Default zero-leak combat adapter for non-anomalous scenarios."""

    def on_round_start(self, ctx: CombatContext) -> None:
        return None

    def on_attack_hit(
        self,
        ctx: CombatContext,
        attacker: Dict[str, Any],
        target: Dict[str, Any],
        result: Dict[str, Any],
    ) -> None:
        return None

    def on_defeat_extraction(
        self,
        ctx: CombatContext,
        session: Dict[str, Any],
        party: List[Any],
    ) -> Optional[Dict[str, Any]]:
        return None

    def on_combat_end(self, ctx: CombatContext, report: Dict[str, Any]) -> None:
        return None

    def enrich_combat_report(self, ctx: CombatContext, report: Dict[str, Any]) -> Dict[str, Any]:
        if isinstance(report, dict) and ctx.modifier_chips and "modifiers_applied" not in report:
            report["modifiers_applied"] = ctx.serialized_modifier_chips()
        return report


_CONTEXT_PROVIDERS: Dict[str, Callable[..., None]] = {}
_SCENARIO_ADAPTERS: Dict[str, CombatScenarioAdapter] = {}
_SCENARIO_ADAPTER_PREDICATES: List[Tuple[str, Callable[[str], bool], CombatScenarioAdapter]] = []
_DEFAULT_ADAPTER: CombatScenarioAdapter = StandardCombatAdapter()
_BUILTIN_ADAPTERS_REGISTERED: bool = False
_BUILTIN_BRIDGES_REGISTERED: bool = False


def _ensure_builtin_bridges_registered() -> None:
    global _BUILTIN_BRIDGES_REGISTERED
    if _BUILTIN_BRIDGES_REGISTERED:
        return
    _BUILTIN_BRIDGES_REGISTERED = True
    from mechanics.combat.bridges import register_all_combat_bridges

    register_all_combat_bridges()


def _normalize_actor_list(items: Sequence[Any]) -> List[Dict[str, Any]]:
    normalized: List[Dict[str, Any]] = []
    for entry in items or ():
        if isinstance(entry, dict):
            normalized.append(entry)
        elif isinstance(entry, (tuple, list)) and entry and isinstance(entry[0], dict):
            normalized.append(entry[0])
    return normalized


def _actor_scope_label(actor: Mapping[str, Any], fallback: str = "party") -> str:
    name = str(actor.get("name") or actor.get("character_name") or "").strip()
    if name:
        return name
    uid = actor.get("user_id") or actor.get("id")
    if uid is not None and str(uid).strip():
        return f"uid:{uid}"
    return fallback


def _actor_has_wet_state(actor: Mapping[str, Any]) -> bool:
    if actor.get("is_wet") is True:
        return True
    phys = actor.get("physical_state")
    if isinstance(phys, Mapping):
        actors_map = phys.get("actors")
        if isinstance(actors_map, Mapping):
            a_name = str(actor.get("name") or actor.get("character_name") or "").strip()
            if a_name:
                direct = actors_map.get(a_name)
                if isinstance(direct, Mapping) and direct.get("is_wet") is True:
                    return True
                low_name = a_name.lower()
                for k, val in actors_map.items():
                    if str(k).strip().lower() == low_name and isinstance(val, Mapping) and val.get("is_wet") is True:
                        return True
    for raw_eff in actor.get("status_effects") or ():
        eff_name = extract_status_effect_modifiers(raw_eff)["name"]
        if eff_name in ("wet", "soaked", "drenched"):
            return True
    return False


def _weather_wetness_provider(
    session: Any,
    combatants: Sequence[Dict[str, Any]],
    enemies: Sequence[Dict[str, Any]],
    ctx: CombatContext,
    *,
    scenario_key: str = "",
    rng: Optional[random.Random] = None,
) -> None:
    """Built-in M1 provider surfacing active weather conditions and wet actor modifiers."""
    sess = session if isinstance(session, Mapping) else {}
    weather_payload: Dict[str, Any] = {}
    combat_mods: Dict[str, Any] = {}

    raw_weather = sess.get("weather")
    raw_seasonal = sess.get("seasonal_weather_context") or sess.get("weather_context")
    if isinstance(raw_seasonal, Mapping):
        weather_payload = dict(raw_seasonal)
        if isinstance(raw_seasonal.get("combat_modifiers"), Mapping):
            combat_mods = dict(raw_seasonal["combat_modifiers"])
    elif isinstance(raw_weather, Mapping):
        weather_payload = dict(raw_weather)
        if isinstance(raw_weather.get("combat_modifiers"), Mapping):
            combat_mods = dict(raw_weather["combat_modifiers"])
        elif raw_weather.get("is_active") is not None or raw_weather.get("weather_applies_wet") is not None:
            combat_mods = dict(raw_weather)

    sess_id = int(sess.get("id") or sess.get("session_id") or 0)
    if not weather_payload and sess_id > 0:
        from mechanics.system.calendar_context import resolve_session_seasonal_mechanics_context

        resolved = resolve_session_seasonal_mechanics_context(
            sess_id,
            dict(sess),
            party=list(combatants),
            actor_char=combatants[0] if combatants else None,
            in_combat=True,
        )
        if isinstance(resolved, Mapping):
            weather_payload = dict(resolved)
            combat_mods = dict(resolved.get("combat_modifiers") or {})

    arch = str(
        weather_payload.get("archetype")
        or weather_payload.get("weather_archetype")
        or combat_mods.get("weather_archetype")
        or ""
    ).strip().lower()
    label = str(
        weather_payload.get("label")
        or weather_payload.get("weather_label")
        or arch.replace("_", " ").title()
        or ""
    ).strip()
    applies_wet = bool(
        combat_mods.get("weather_applies_wet")
        or weather_payload.get("weather_applies_wet")
        or arch in ("rain", "light_rain", "heavy_rain", "thunderstorm", "monsoon", "drizzle")
    )
    wet_actors: List[str] = []
    for actor in list(combatants) + list(enemies):
        if _actor_has_wet_state(actor):
            scope = _actor_scope_label(actor)
            if scope not in wet_actors:
                wet_actors.append(scope)

    ctx.weather_state = {
        "archetype": arch,
        "label": label,
        "weather_applies_wet": applies_wet,
        "combat_modifiers": combat_mods,
        "wet_actors": wet_actors,
    }

    if arch or label or applies_wet:
        chip_label = label or ("Rain" if applies_wet else "Weather")
        chip_stat = "WET" if applies_wet else "WEATHER"
        chip_delta: int | float | str = "wet" if applies_wet else (arch or "active")
        ctx.add_chip(
            CombatModifierChip(
                id=f"weather_{arch or 'active'}",
                source="weather",
                label_key=f"combat.mod.weather_{arch or 'active'}",
                label_fallback=chip_label,
                stat=chip_stat,
                delta=chip_delta,
                tone="neutral",
                actor_scope="all",
            )
        )

    for scope in wet_actors:
        ctx.add_chip(
            CombatModifierChip(
                id=f"status_wet_{scope.lower().replace(' ', '_')}",
                source="weather_wetness",
                label_key="combat.mod.wet",
                label_fallback="Wet",
                stat="ELEM_RES",
                delta="electric_vuln",
                tone="debuff",
                actor_scope=scope,
            )
        )
        ctx.record_stat_delta(scope, "is_wet", 1)


def _classroom_effort_fatigue_provider(
    session: Any,
    combatants: Sequence[Dict[str, Any]],
    enemies: Sequence[Dict[str, Any]],
    ctx: CombatContext,
    *,
    scenario_key: str = "",
    rng: Optional[random.Random] = None,
) -> None:
    """Built-in M1 provider surfacing Study Fatigue, Mental Burnout, and Refreshed Mind."""
    fatigue_low = STATUS_STUDY_FATIGUE.lower()
    burnout_low = STATUS_MENTAL_BURNOUT.lower()
    refreshed_low = STATUS_REFRESHED_MIND.lower()

    for actor in combatants:
        scope = _actor_scope_label(actor)
        scope_slug = scope.lower().replace(" ", "_")
        seen_fatigue = False
        seen_refreshed = False
        for raw_eff in actor.get("status_effects") or ():
            parsed = extract_status_effect_modifiers(raw_eff)
            eff_name = parsed["name"]
            if eff_name in (fatigue_low, burnout_low) and not seen_fatigue:
                seen_fatigue = True
                is_burnout = eff_name == burnout_low
                label = STATUS_MENTAL_BURNOUT if is_burnout else STATUS_STUDY_FATIGUE
                key_slug = "mental_burnout" if is_burnout else "study_fatigue"
                acc_pen = int(parsed["acc_flat"] or -10)
                ctx.add_chip(
                    CombatModifierChip(
                        id=f"status_{key_slug}_{scope_slug}",
                        source="classroom_effort",
                        label_key=f"combat.mod.{key_slug}",
                        label_fallback=label,
                        stat="ACC",
                        delta=acc_pen,
                        tone="debuff",
                        actor_scope=scope,
                    )
                )
                ctx.add_chip(
                    CombatModifierChip(
                        id=f"status_{key_slug}_mp_{scope_slug}",
                        source="classroom_effort",
                        label_key=f"combat.mod.{key_slug}_mp",
                        label_fallback=f"{label} (MP Cost)",
                        stat="MP_COST",
                        delta=2,
                        tone="debuff",
                        actor_scope=scope,
                    )
                )
                ctx.record_stat_delta(scope, "acc_flat", acc_pen)
                ctx.record_stat_delta(scope, "mp_cost_add", 2)
            elif eff_name == refreshed_low and not seen_refreshed:
                seen_refreshed = True
                eva_bonus = int(parsed["eva_flat"] or 10)
                ctx.add_chip(
                    CombatModifierChip(
                        id=f"status_refreshed_mind_{scope_slug}",
                        source="classroom_effort",
                        label_key="combat.mod.refreshed_mind",
                        label_fallback=STATUS_REFRESHED_MIND,
                        stat="EVA",
                        delta=eva_bonus,
                        tone="buff",
                        actor_scope=scope,
                    )
                )
                ctx.record_stat_delta(scope, "eva_flat", eva_bonus)


def _stealth_ambush_vanish_provider(
    session: Any,
    combatants: Sequence[Dict[str, Any]],
    enemies: Sequence[Dict[str, Any]],
    ctx: CombatContext,
    *,
    scenario_key: str = "",
    rng: Optional[random.Random] = None,
) -> None:
    """Built-in M1 provider surfacing ambush opener, hidden/vanished state, and active cover."""
    if not isinstance(session, dict):
        return
    from mechanics.stealth import is_actor_combat_vanished, is_actor_hidden, resolve_actor_cover_bonus

    is_ambush = bool(session.get("is_ambush"))
    if is_ambush:
        ctx.add_chip(
            CombatModifierChip(
                id="stealth_ambush",
                source="stealth",
                label_key="combat.mod.ambush",
                label_fallback="Ambush Surprise",
                stat="INIT",
                delta="surprise_round",
                tone="buff",
                actor_scope="party",
            )
        )

    for actor in combatants:
        scope = _actor_scope_label(actor)
        scope_slug = scope.lower().replace(" ", "_")
        raw_uid = actor.get("user_id")
        uid: Optional[int] = int(raw_uid) if isinstance(raw_uid, (int, float)) else None
        if is_actor_combat_vanished(session, uid):
            ctx.add_chip(
                CombatModifierChip(
                    id=f"stealth_vanished_{scope_slug}",
                    source="stealth",
                    label_key="combat.mod.combat_vanished",
                    label_fallback="Vanished",
                    stat="CRIT",
                    delta="backstab",
                    tone="buff",
                    actor_scope=scope,
                )
            )
            ctx.record_stat_delta(scope, "combat_vanished", 1)
        elif is_actor_hidden(session, uid):
            ctx.add_chip(
                CombatModifierChip(
                    id=f"stealth_hidden_{scope_slug}",
                    source="stealth",
                    label_key="combat.mod.hidden",
                    label_fallback="Hidden Ambush",
                    stat="AMBUSH",
                    delta="hidden",
                    tone="buff",
                    actor_scope=scope,
                )
            )
            ctx.record_stat_delta(scope, "is_hidden", 1)
            if not is_ambush:
                ctx.add_chip(
                    CombatModifierChip(
                        id="stealth_ambush",
                        source="stealth",
                        label_key="combat.mod.ambush",
                        label_fallback="Ambush Surprise",
                        stat="INIT",
                        delta="surprise_round",
                        tone="buff",
                        actor_scope="party",
                    )
                )
                is_ambush = True

        cover_bonus = resolve_actor_cover_bonus(session, user_id=uid, is_stealth_action=False)
        if cover_bonus > 0:
            ctx.cover_by_actor[scope] = cover_bonus
            ctx.add_chip(
                CombatModifierChip(
                    id=f"stealth_cover_{scope_slug}",
                    source="stealth",
                    label_key="combat.mod.cover",
                    label_fallback="Cover",
                    stat="COVER",
                    delta=cover_bonus,
                    tone="buff",
                    actor_scope=scope,
                )
            )


def register_context_provider(provider_id: str, fn: Callable[..., None]) -> None:
    """Register or replace a combat context provider idempotently by `provider_id`."""
    key = str(provider_id or "").strip()
    if not key:
        raise ValueError("provider_id must be a non-empty string")
    if not callable(fn):
        raise TypeError(f"Context provider '{key}' must be callable")
    _CONTEXT_PROVIDERS[key] = fn


def _register_builtin_providers() -> None:
    register_context_provider("weather_wetness", _weather_wetness_provider)
    register_context_provider("classroom_effort_fatigue", _classroom_effort_fatigue_provider)
    register_context_provider("stealth_ambush_vanish", _stealth_ambush_vanish_provider)


_register_builtin_providers()


def gather_combat_context(
    session: Any,
    combatants: Sequence[Any],
    enemies: Sequence[Any],
    *,
    scenario_key: str,
    rng: Optional[random.Random] = None,
) -> CombatContext:
    """Run all registered context providers and return the aggregated `CombatContext`."""
    _ensure_builtin_bridges_registered()
    norm_combatants = _normalize_actor_list(combatants)
    norm_enemies = _normalize_actor_list(enemies)
    ctx = CombatContext(
        session=session if isinstance(session, dict) else None,
        combatants=norm_combatants,
        enemies=norm_enemies,
        scenario_key=str(scenario_key or ""),
        rng=rng,
    )
    for provider_id, provider_fn in list(_CONTEXT_PROVIDERS.items()):
        try:
            provider_fn(
                session,
                norm_combatants,
                norm_enemies,
                ctx,
                scenario_key=ctx.scenario_key,
                rng=rng,
            )
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception as err:
            log.warning("Combat context provider '%s' failed: %s", provider_id, err)
    return ctx


def register_scenario_adapter(
    scenario_key_or_predicate: str | Callable[[str], bool],
    adapter: CombatScenarioAdapter,
    *,
    key: str = "",
) -> None:
    """Register a scenario adapter by exact scenario key or predicate function."""
    if isinstance(scenario_key_or_predicate, str):
        norm_key = scenario_key_or_predicate.strip().lower()
        if not norm_key:
            raise ValueError("Scenario key must be non-empty")
        _SCENARIO_ADAPTERS[norm_key] = adapter
        return
    if callable(scenario_key_or_predicate):
        pred_key = str(key or getattr(scenario_key_or_predicate, "__qualname__", "predicate")).strip()
        for idx, (existing_key, _, _) in enumerate(_SCENARIO_ADAPTER_PREDICATES):
            if existing_key == pred_key:
                _SCENARIO_ADAPTER_PREDICATES[idx] = (pred_key, scenario_key_or_predicate, adapter)
                return
        _SCENARIO_ADAPTER_PREDICATES.append((pred_key, scenario_key_or_predicate, adapter))
        return
    raise TypeError("scenario_key_or_predicate must be a scenario key string or callable predicate")


def _ensure_builtin_adapters_registered() -> None:
    global _BUILTIN_ADAPTERS_REGISTERED
    if _BUILTIN_ADAPTERS_REGISTERED:
        return
    _BUILTIN_ADAPTERS_REGISTERED = True
    from mechanics.combat.adapters.anomalous import AnomalousCombatAdapter

    register_scenario_adapter(
        scenario_data.is_anomalous_incursions_scenario,
        AnomalousCombatAdapter(),
        key="anomalous_incursions",
    )


def get_scenario_adapter(scenario_key: str) -> CombatScenarioAdapter:
    """Return the registered scenario adapter for `scenario_key`, defaulting to `StandardCombatAdapter`."""
    _ensure_builtin_adapters_registered()
    norm_key = str(scenario_key or "").strip().lower()
    if norm_key in _SCENARIO_ADAPTERS:
        return _SCENARIO_ADAPTERS[norm_key]
    for _, predicate, adapter in _SCENARIO_ADAPTER_PREDICATES:
        if predicate(norm_key):
            return adapter
    return _DEFAULT_ADAPTER


def emit_combat_event(event: Any) -> None:
    """Publish a combat domain event via the scene EventBus (ensuring default handlers are wired)."""
    _ensure_builtin_bridges_registered()
    import mechanics.narrative.scene.event_handlers as _combat_event_handlers  # noqa: F401
    from mechanics.narrative.scene.events import bus

    _ = _combat_event_handlers
    bus.publish(event)


__all__ = [
    "CombatModifierChip",
    "CombatContext",
    "CombatScenarioAdapter",
    "StandardCombatAdapter",
    "register_context_provider",
    "gather_combat_context",
    "register_scenario_adapter",
    "get_scenario_adapter",
    "emit_combat_event",
]
