# Hikayat Content & Schema Templates (`content/json/`, `mechanics/`)

Minimal valid shapes matching Hikayat's schema loaders (`content/scenario_data.py`, `content/character_data.py`, `mechanics/world/locations/`, `mechanics/items/envelope.py`, `mechanics/items/equipment/metadata.py`).

---

## 1. Genre & Legacy Fallback Hook Entry (`content/json/campaigns/genres.json`)

Every genre/modifier defines `category`, `prompt_instructions`, `allowed_mechanics`, and **6 `starting_hooks`** as legacy fallback hooks (2 `"hub_launchpad"`, 2 `"in_media_res"`, 2 `"delve_threshold"`); the 3-step Embarkation wizard reads the split catalogs in §1b (`content/json/campaigns/starting_hooks/`):

```json
{
  "<scenario_key>": {
    "name": "Display Genre Name",
    "category": "genre",
    "prompt_instructions": [
      "Core tonal and narrative directive 1.",
      "Core mechanic/stakes directive 2."
    ],
    "allowed_mechanics": [
      "merchant_encounters",
      "relationship_meter",
      "contact_list",
      "faction_reputation",
      "tactical_combat"
    ],
    "starting_hooks": [
      {
        "archetype": "hub_launchpad",
        "starting_minute": 540,
        "hook": "at 09:00 AM inside a bustling hub venue as regulars trade rumors",
        "suggested_location": "{session_kingdom} ➔ Hub Facility ➔ Main Hall",
        "directive": "Open Hub Exploration: establish 2-3 NPCs, spatial anchors, and open choices.",
        "focal_point": "Corner booth beside the notice board",
        "scheduled_roles": ["Venue Host", "Local Informant"],
        "initial_physical_state": {
          "posture": "sitting",
          "posture_qualifier": "at the timber table",
          "holding": "warm mug",
          "stance": "Relaxed",
          "composure": "composed",
          "is_wet": 0
        },
        "starting_prop": {
          "name": "Stamped Guild Pass",
          "item_type": "tool",
          "effect": "Grants initial entry credentials inside the hub district."
        },
        "visual_cues": "warm lantern glow, timber rafters, ambient crowd, detailed interior"
      }
    ]
  }
}
```

---

## 1b. Split Starting Hook Entry (`content/json/campaigns/starting_hooks/fantasy.json`)

The 3-step Embarkation wizard reads split per-scenario arrays (or `{ "include": [...], "hooks": [...] }` dicts) with 5-language `locales` (`pl`, `ms`, `de`, `zh` alongside English `title`/`teaser`):

```json
[
  {
    "id": "fantasy_tavern_contract",
    "title": "Tavern Contract",
    "teaser": "Lanterns flicker over oak tables as mercenaries trade rumors and an informant signals from the hearthside.",
    "locales": {
      "pl": { "title": "Zlecenie w Tawernie", "teaser": "..." },
      "ms": { "title": "Kontrak di Kedai Tuak", "teaser": "..." },
      "de": { "title": "Taverne & Aufträge", "teaser": "..." },
      "zh": { "title": "酒馆委托", "teaser": "..." }
    },
    "archetype": "hub_launchpad",
    "starting_minute": 540,
    "hook": "at 09:00 AM in a dimly lit, bustling tavern...",
    "suggested_location": "{session_kingdom} ➔ Adventurers' Guild Hall ➔ Guild Underground Tavern",
    "directive": "Open Hub Exploration: establish 2-3 NPCs, spatial anchors, and open choices.",
    "focal_point": "Hearthside corner table near the roaring stone fireplace",
    "scheduled_roles": ["Tavern Barkeep", "Guild Informant"],
    "initial_physical_state": {
      "posture": "sitting",
      "posture_qualifier": "at the heavy oak table",
      "holding": "clay ale flagon",
      "stance": "Relaxed",
      "composure": "composed",
      "is_wet": 0
    },
    "starting_prop": {
      "name": "Wax-Sealed Guild Contract",
      "item_type": "tool",
      "effect": "A bounty contract from the Adventurers' Guild detailing territorial anomalies"
    },
    "visual_cues": "warm hearth firelight, wooden tavern beams, flickering candles, lively tavern interior"
  }
]
```

---

## 2. Class Template Entry (`content/json/characters/classes/fantasy.json`)

Use canonical v4.5.0 **18-slot `starter_gear` keys** (`Main Weapon`, `Off-Hand Weapon`, `Head`, `Face`, `Armor`, `Outer Top`, `Inner Top`, `Bottom`, `Gloves`, `Shoes`, `Shield`, plus optional `Bra`, `Underwear`, `Accessory 1`–`5`) and per-class `locales`:

```json
{
  "<Class Name>": {
    "description": "Concise one-sentence class archetype description.",
    "starting_items": [
      ["Emblem Focus", "Quest", "Short functional effect text.", 1]
    ],
    "starter_gear": {
      "Main Weapon": ["Iron Broadsword", "Balanced steel blade.", 2],
      "Off-Hand Weapon": null,
      "Head": ["Traveler Hood", "Lightweight hood shielding against rain.", 1],
      "Face": null,
      "Armor": ["Brigandine Jerkin", "Riveted leather coat.", 2],
      "Outer Top": null,
      "Inner Top": ["Woven Linen Tunic", "Breathable tunic worn beneath armor.", 1],
      "Bottom": ["Sturdy Riding Trousers", "Reinforced wool trousers.", 1],
      "Gloves": ["Leather Half-Gloves", "Supple grip gloves.", 1],
      "Shoes": ["Cobbled Leather Boots", "Weatherproof buckled boots.", 1],
      "Shield": ["Oak Buckler", "Light round parrying shield.", 1]
    },
    "locales": {
      "pl": { "display_name": "...", "description": "..." },
      "ms": { "display_name": "...", "description": "..." },
      "de": { "display_name": "...", "description": "..." },
      "zh": { "display_name": "...", "description": "..." }
    }
  }
}
```

---

## 3. Structured SQLite Item Effect Envelopes

- **Consumable / General Item (`mechanics/items/envelope.py`):**
  ```python
  from mechanics.items.envelope import serialize_item

  effect_str = serialize_item({
      "category": "consumable",
      "hp_restore": 50,
      "mp_restore": 25,
      "uses": 1,
  })  # Produces: [ITEM_JSON]{"category":"consumable",...}
  ```

- **Equipment / Gear (`mechanics/items/equipment/metadata.py`):**
  ```python
  from mechanics.items.equipment.metadata import build_equipment_effect_str, normalize_dual_tier_metadata

  meta = normalize_dual_tier_metadata({
      "name": "Balanced Steel Longsword",
      "item_type": "Weapon",
      "archetype": "longsword",
      "quality_tier": "standard",    # crude | standard | fine | masterwork
      "enchantment_tier": "none",    # none | minor | major | mythic
      "tier": 3,                     # legacy integer (3=Standard, 2=Superior, 1=Relic) kept for compatibility
      "base_dt": 0,
      "multiplier": 1.15,
      "stat_modifiers": {},
  })
  effect_str = build_equipment_effect_str(meta)  # Produces: [GEAR_JSON]{...}
  ```

- **Consumable Schema v2 (`mechanics/items/consumables/metadata.py`):**
  ```python
  from mechanics.items.consumables.metadata import serialize_consumable_metadata

  effect_str = serialize_consumable_metadata({
      "schema_version": 2,
      "archetype_id": "hearth_stew",
      "consumable_role": "food",
      "purpose_tags": ["recovery"],
      "effect_tags": ["hp_restore"],
      "taste_tags": ["savory"],
  })  # Produces: [CONSUMABLE_JSON]{"schema_version":2,...}
  ```

---

## 4. Enemy Species Entry (`content/json/enemies/species/fantasy.json`)

Minimal valid species entry (one element of the **top-level JSON array** `[ { ... } ]` in each species file under `content/json/enemies/species/`) consumed by `load_enemies_catalog()` (`content/data_paths.py`) and `mechanics/enemies/catalog.py`:

```json
{
  "species_id": "fantasy_goblin",
  "display_name": "Goblin",
  "genre_family": "fantasy",
  "legacy_template_names": ["Goblin Skirmisher"],
  "locales": {
    "en": { "name": "Goblin", "lore": "Wiry, opportunistic tunnel-raiders..." },
    "pl": { "name": "Goblin", "lore": "..." },
    "ms": { "name": "Goblin", "lore": "..." },
    "de": { "name": "Goblin", "lore": "..." },
    "zh": { "name": "哥布林", "lore": "..." }
  },
  "physiology": { "lineage": "goblinoid", "body_plan": "humanoid", "physicality": "corporeal", "size_class": "small", "locomotion": "bipedal", "essence": "mundane" },
  "nature": { "temperament": "opportunistic", "activity_window": "nocturnal", "biomes": ["wilderness", "dungeon"], "seasonal_tags": ["temperate"], "weather_affinity": ["fog"], "social_structure": "warband", "morale_profile": { "band": "cautious", "can_surrender": true } },
  "cognition": { "sapience": "sapient", "communication": "broken_speech", "tactical_intellect": "cunning" },
  "appearance_profile": { "builds": ["hunched and wiry"], "surfaces": ["mottled moss-green skin"], "features": ["sharp yellow eyes"], "sensory_tells": ["smells of damp iron"] },
  "combat_chassis": {
    "gear_mode": "armed",
    "npc_capable_default": "elite_plus",
    "stat_bias": { "AGI": 1, "LUK": 1, "STR": -1, "END": -1 },
    "hp_scale": 0.9,
    "allowed_roles": { "skirmisher": 40, "marksman": 30, "caster": 10 },
    "weapon_constraints": { "allowed_archetypes": ["dagger", "shortsword", "bow"], "caster_archetypes": ["wand", "staff"], "max_mass": "medium" },
    "armor_constraints": { "allowed_archetypes": ["clothes", "leather"], "allow_shield": true },
    "consumable_policy": { "min_tier": 2, "chance_t2": 0.25, "families": ["healing", "throwable"] },
    "canonical_resistances": [],
    "canonical_weaknesses": ["fire"],
    "canonical_immunities": [],
    "salvage_drops": [],
    "signature_moves": []
  },
  "name_culture": "goblinoid"
}
```
