"""Deterministic tactical combat engine (SPECIAL stats, DT/DR, enemy AI, sparring, loadouts).

Belongs here: combat formulas, turn loops, targeting, status effects, and post-combat loot reconciliation. Does not belong here: item catalog definitions (`mechanics/items/`) or FastAPI UI views (`api/`).
"""
from .formulas import *
from .sparring import *
from .types import *
from .damage import *
from .status_effects import *
from .loadouts import *
from .targeting import *
from .player_spells import *
from .player_turn import *
from .ally_turn import *
from .enemy_turn import *
from .precompute import *
from .reconcile import *
from .post_combat import *
from .enemies import *
from .enemy_profiles import *
from .core import *
from .awakened_resonance import *
from .simulation_room import *
from .formulas import (
    compute_crit_chance,
    compute_hit_chance,
    resolve_attack_roll,
)
from .status_effects import (
    COMBAT_STATUS_CATEGORIES,
    STATUS_REGISTRY,
    clear_combat_statuses,
    compute_hybrid_dot_potency,
    extract_status_effect_modifiers,
    lookup_status_registry_entry,
    tick_dot_damage,
)
from .enemy_profiles import (
    TIER_OFFENSE_BONUS_TABLE,
)
from .vitals_ledger import (
    VitalsLedgerEntry,
    create_vitals_ledger,
    record_vitals_event,
    to_serializable_ledger,
)
from .bridge import (
    CombatContext,
    CombatModifierChip,
    CombatScenarioAdapter,
    StandardCombatAdapter,
    emit_combat_event,
    gather_combat_context,
    get_scenario_adapter,
    register_context_provider,
    register_scenario_adapter,
)
from .adapters import AnomalousCombatAdapter
