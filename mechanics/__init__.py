"""Layer-2 deterministic simulation mechanics root package and compatibility aliases.

Belongs here: domain-scoped simulation subpackages and legacy submodule aliases (`sys.modules`). Does not belong here: raw SQLite queries (`db/`) or Discord/FastAPI delivery handlers (`cogs/`, `api/`).
"""
import sys
from .combat import enemies, attributes
from . import items
from .items import equipment
from .economy import merchant
from .magic import spells, traits
from .characters import persona, genealogy, races, physical_state
from .characters.rosters import school_roster, town_roster
from .social.relationships import relationships_engine as relationships
from .social.factions import factions_engine as factions
from .world import locations, waypoints
from .world.venues import world_forge_seeder as world_forge, mobility
from .narrative.scene import events, event_handlers, intent, choice_generator
from .narrative.quests import clues, bounty
from . import phone
from .system import memory, save_system, time_engine, concurrency

_MODS = [
    ("equipment", equipment), ("items", items), ("spells", spells), ("traits", traits),
    ("enemies", enemies), ("merchant", merchant),
    ("persona", persona), ("relationships", relationships), ("genealogy", genealogy),
    ("school_roster", school_roster), ("town_roster", town_roster), ("factions", factions), ("races", races),
    ("physical_state", physical_state), ("attributes", attributes),
    ("locations", locations), ("waypoints", waypoints), ("world_forge", world_forge),
    ("mobility", mobility),
    ("events", events), ("event_handlers", event_handlers), ("clues", clues),
    ("bounty", bounty), ("intent", intent), ("choice_generator", choice_generator),
    ("memory", memory), ("phone", phone), ("save_system", save_system),
    ("time_engine", time_engine), ("concurrency", concurrency),
]

for name, mod in _MODS:
    sys.modules[f"mechanics.{name}"] = mod
